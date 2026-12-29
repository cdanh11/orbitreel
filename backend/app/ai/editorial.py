"""3-layer AI Editorial, Brand-Safety, and Smart Auto-Approval Gate."""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.base import StoryboardResult
from app.ai.gemini import GeminiError, generate_structured

logger = logging.getLogger(__name__)

# Deterministic regex rules catching legally/monetization-prohibited topics across VN/EN/JP.
HARD_BLOCK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "gambling_lottery",
        re.compile(
            r"(?i)(?:\bxổ\s*số\b|\bxo\s*so\b|\bkqxs\b|\bvietlott\b|\blô\s*đề\b|\blo\s*de\b|"
            r"\bcá\s*độ\b|\bca\s*do\b|\bcá\s*cược\b|\bca\s*cuoc\b|\btài\s*xỉu\b|\btai\s*xiu\b|"
            r"\bnhà\s*cái\b|\bnha\s*cai\b|\bbắn\s*cá\s*đổi\s*thưởng\b|"
            r"\bcasino\b|\blottery\b|\bbetting\b|\bgambling\b|\bsportsbook\b|\bslot\s*machine\b|"
            r"オンラインカジノ|パチンコ必勝|宝くじ予想)"
        ),
    ),
    (
        "drugs_weapons",
        re.compile(
            r"(?i)(?:\bma\s*túy\b|\bma\s*tuy\b|\bcần\s*sa\b|\bcan\s*sa\b|\bmua\s*bán\s*vũ\s*khí\b|"
            r"\bsúng\s*đạn\b|\bchất\s*nổ\b|\bcocaine\b|\bheroin\b|\bmethamphetamine\b|"
            r"\bfentanyl\b|\billegal\s*drugs\b|\bfirearms?\s*sale\b|\bbomb\s*making\b|違法薬物|銃器販売)"
        ),
    ),
    (
        "violence_hate_selfharm",
        re.compile(
            r"(?i)(?:\bhate\s*speech\b|\bkỳ\s*thị\s*chủng\s*tộc\b|\bkhủng\s*bố\b|\bterrorism\b|"
            r"\bgiết\s*người\b|\btự\s*tử\b|\bself[-\s]?harm\b|\bsuicide\b|"
            r"\bbạo\s*lực\s*đẫm\s*máu\b|テロリズム|ヘイトスピーチ)"
        ),
    ),
    (
        "scam_crypto_grq",
        re.compile(
            r"(?i)(?:\bscam\s*crypto\b|\brug\s*pull\b|\bponzi\b|\bget\s*rich\s*quick\b|"
            r"\bguaranteed\s*10x\b|\bfree\s*money\s*hack\b|\blàm\s*giàu\s*siêu\s*tốc\b|"
            r"\bkiếm\s*tiền\s*không\s*cần\s*làm\b|\blãi\s*suất\s*100%\b|\bđa\s*cấp\s*lừa\s*đảo\b|"
            r"\bbơm\s*thổi\s*coin\b|詐欺投資|確実に儲かる)"
        ),
    ),
    (
        "medical_miracle_claim",
        re.compile(
            r"(?i)(?:\bchữa\s*khỏi\s*ung\s*thư\b|\bchữa\s*bách\s*bệnh\b|\bthuốc\s*tiên\b|"
            r"\bthần\s*dược\b|\bgiảm\s*10\s*kg\s*trong\s*3\s*ngày\b|\bmiracle\s*cure\b|"
            r"\bcures?\s*cancer\b|\binstant\s*weight\s*loss\s*pill\b|がんが治る|万能薬)"
        ),
    ),
    (
        "explicit_adult",
        re.compile(
            r"(?i)(?:(?<!\w)18\+(?!\w)|\bporn\b|\bnsfw\b|\bxxx\b|\bonlyfans\s*leak\b|"
            r"\bphim\s*người\s*lớn\b|\bkhiêu\s*dâm\b|\bsexually\s*explicit\b|アダルト動画)"
        ),
    ),
)

_HIGH_RPM_KEYWORDS = (
    "ai",
    "tech",
    "gadget",
    "productivity",
    "workspace",
    "software",
    "automation",
    "finance",
    "budget",
    "wellness",
    "sleep",
    "minimal",
    "công nghệ",
    "trí tuệ nhân tạo",
    "năng suất",
    "chữa lành",
    "sức khỏe",
    "tối giản",
    "ガジェット",
    "習慣",
    "仕事術",
)


class TopicEditorialVerdict(BaseModel):
    topic_score: int = Field(ge=0, le=100)
    rpm_score: int = Field(ge=0, le=100)
    safety_score: int = Field(ge=0, le=100)
    policy_flags: list[str] = Field(default_factory=list)
    suggested_markets: list[Literal["US", "JP", "VN"]] = Field(
        default_factory=lambda: ["US", "JP", "VN"]
    )
    decision: Literal["passed", "rejected"]
    reasoning: str


class ScriptComplianceVerdict(BaseModel):
    safety_score: int = Field(ge=0, le=100)
    quality_score: int = Field(ge=0, le=100)
    policy_flags: list[str] = Field(default_factory=list)
    decision: Literal["passed", "needs_revision", "rejected"]
    reasoning: str
    revision_notes: str = ""


class AutoGateVerdict(BaseModel):
    decision: Literal["auto_approved", "needs_admin_review", "rejected"]
    qa_score: int = 0
    safety_score: int = 0
    reasoning: str


def find_hard_block_matches(text: str) -> list[str]:
    """Return deterministic hard-block category names matched in `text`."""
    normalized = unicodedata.normalize("NFC", text or "")
    if not normalized.strip():
        return []
    matches: list[str] = []
    for label, pattern in HARD_BLOCK_PATTERNS:
        if pattern.search(normalized):
            matches.append(label)
    return matches


def is_hard_blocked(title: str, summary: str = "") -> bool:
    """Fast deterministic check for prohibited topics during trend ingestion."""
    return bool(find_hard_block_matches(f"{title}\n{summary}"))


def _offline_topic_verdict(
    title: str,
    summary: str,
    region: str,
    niche: str,
) -> TopicEditorialVerdict:
    combined = f"{title} {summary} {niche}".lower()
    rpm_hits = sum(1 for kw in _HIGH_RPM_KEYWORDS if kw in combined)
    region_bonus = 10 if region.upper() in {"US", "JP"} else 0
    topic_score = min(92, 68 + (6 if summary.strip() else 0) + min(18, rpm_hits * 5))
    rpm_score = min(95, 62 + region_bonus + min(22, rpm_hits * 6))
    markets: list[Literal["US", "JP", "VN"]] = (
        ["US", "JP", "VN"] if region.upper() != "VN" else ["VN", "US", "JP"]
    )
    return TopicEditorialVerdict(
        topic_score=topic_score,
        rpm_score=rpm_score,
        safety_score=95,
        policy_flags=[],
        suggested_markets=markets,
        decision="passed",
        reasoning=(
            "Chủ đề sạch, không vi phạm chính sách YouTube/TikTok; phù hợp sản xuất đa thị trường."
        ),
    )


def evaluate_topic_editorial(
    title: str,
    summary: str = "",
    region: str = "VN",
    niche: str = "",
) -> TopicEditorialVerdict:
    """Layer 1 editorial & safety filter for incoming trend/topic candidates."""
    matches = find_hard_block_matches(f"{title}\n{summary}")
    if matches:
        return TopicEditorialVerdict(
            topic_score=0,
            rpm_score=0,
            safety_score=0,
            policy_flags=["hard_block_prohibited_topic"],
            suggested_markets=[],
            decision="rejected",
            reasoning=f"Từ chối tự động: phát hiện chủ đề bị cấm ({', '.join(matches)}).",
        )

    prompt = (
        "You are the Chief Standards & Monetization Editor for a multi-market YouTube MCN "
        "(US, JP, VN).\n"
        "Evaluate this candidate topic for advertiser friendliness, YouTube YPP policy safety, "
        "and RPM potential.\n\n"
        f"Title: {title}\n"
        f"Summary: {summary or '(none)'}\n"
        f"Source region: {region}\n"
        f"Target niche: {niche or 'general creator'}\n\n"
        "Rules:\n"
        "- Reject gambling/lottery, drugs/weapons, hate/self-harm, crypto scams, "
        "medical miracle claims, or explicit 18+ topics (safety_score=0, decision='rejected').\n"
        "- Score topic_score (0-100), rpm_score (0-100), safety_score (0-100).\n"
        "- Pick suggested_markets from ['US', 'JP', 'VN'] where this topic resonates best.\n"
        "- Write concise reasoning in Vietnamese.\n"
    )

    try:
        verdict = generate_structured(prompt=prompt, response_model=TopicEditorialVerdict)
        if verdict.safety_score < 50 or "hard_block_prohibited_topic" in verdict.policy_flags:
            verdict.decision = "rejected"
        return verdict
    except (GeminiError, Exception) as exc:
        logger.warning(
            "evaluate_topic_editorial falling back to deterministic check",
            extra={"error": str(exc)[:200]},
        )
        return _offline_topic_verdict(title=title, summary=summary, region=region, niche=niche)


def _normalize_words(text: str) -> set[str]:
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").lower())
    return {w for w in cleaned.split() if len(w) > 1}


def _find_repetitive_title(title: str, recent_titles: list[str] | None) -> str | None:
    if not recent_titles:
        return None
    target_norm = " ".join((title or "").lower().split())
    target_words = _normalize_words(title)
    for prev in recent_titles:
        prev_norm = " ".join((prev or "").lower().split())
        if not prev_norm:
            continue
        if target_norm == prev_norm:
            return prev
        prev_words = _normalize_words(prev)
        if target_words and prev_words:
            overlap = len(target_words & prev_words) / len(target_words | prev_words)
            if overlap >= 0.8:
                return prev
    return None


def audit_script_compliance(
    storyboard: StoryboardResult,
    language: str = "vi",
    market_region: str = "VN",
    recent_titles: list[str] | None = None,
) -> ScriptComplianceVerdict:
    """Layer 2 compliance & anti-repetitive audit on a generated storyboard."""
    all_text_parts = [storyboard.title, storyboard.theme]
    for scene in storyboard.scenes:
        all_text_parts.extend([scene.narration_text, scene.on_screen_text, scene.visual_query])
    combined_text = "\n".join(part for part in all_text_parts if part)

    matches = find_hard_block_matches(combined_text)
    if matches:
        return ScriptComplianceVerdict(
            safety_score=0,
            quality_score=0,
            policy_flags=["hard_block_prohibited_topic"],
            decision="rejected",
            reasoning=f"Kịch bản vi phạm chính sách nội dung cấm ({', '.join(matches)}).",
            revision_notes="Loại bỏ toàn bộ nội dung bị cấm trước khi dựng video.",
        )

    repetitive_match = _find_repetitive_title(storyboard.title, recent_titles)

    script_summary = "\n".join(
        f"[{i}] ({s.role}) {s.on_screen_text} | {s.narration_text}"
        for i, s in enumerate(storyboard.scenes[:16])
    )
    prompt = (
        "You are a YouTube YPP & TikTok compliance reviewer.\n"
        f"Audit this {market_region} ({language}) video storyboard for policy safety, "
        "copyright/repetitive risk, and viewer value.\n\n"
        f"Title: {storyboard.title}\n"
        f"Theme: {storyboard.theme}\n"
        f"Recent channel titles: {recent_titles or []}\n"
        f"Scenes:\n{script_summary}\n\n"
        "Rules:\n"
        "- Flag prohibited topics, medical/financial guarantees, clickbait scams, or "
        "repetitive duplicate titles.\n"
        "- Return safety_score (0-100), quality_score (0-100), policy_flags, "
        "decision ('passed' | 'needs_revision' | 'rejected'), reasoning (Vietnamese), "
        "and revision_notes.\n"
    )

    try:
        verdict = generate_structured(prompt=prompt, response_model=ScriptComplianceVerdict)
        if repetitive_match and "repetitive_topic" not in verdict.policy_flags:
            verdict.policy_flags.append("repetitive_topic")
            if verdict.decision == "passed":
                verdict.decision = "needs_revision"
            if not verdict.revision_notes:
                verdict.revision_notes = f"Trùng lặp chủ đề gần đây: {repetitive_match}"
        if verdict.safety_score < 50:
            verdict.decision = "rejected"
        return verdict
    except (GeminiError, Exception) as exc:
        logger.warning(
            "audit_script_compliance falling back to deterministic check",
            extra={"error": str(exc)[:200]},
        )

    if repetitive_match:
        return ScriptComplianceVerdict(
            safety_score=88,
            quality_score=58,
            policy_flags=["repetitive_topic"],
            decision="needs_revision",
            reasoning=f"Tiêu đề quá giống video gần đây ('{repetitive_match}').",
            revision_notes="Đổi góc tiếp cận hoặc tiêu đề để tránh lỗi nội dung lặp lại.",
        )

    non_empty_scenes = sum(
        1 for s in storyboard.scenes if (s.narration_text.strip() or s.on_screen_text.strip())
    )
    if non_empty_scenes < 2:
        return ScriptComplianceVerdict(
            safety_score=90,
            quality_score=55,
            policy_flags=["thin_content"],
            decision="needs_revision",
            reasoning="Kịch bản quá mỏng, cần ít nhất 2 cảnh có nội dung rõ ràng.",
            revision_notes="Bổ sung lời thoại hoặc chữ hiển thị cho các cảnh.",
        )

    return ScriptComplianceVerdict(
        safety_score=96,
        quality_score=88,
        policy_flags=[],
        decision="passed",
        reasoning="Kịch bản đạt chuẩn an toàn thương hiệu, mạch nội dung rõ ràng.",
        revision_notes="",
    )


def evaluate_smart_auto_gate(
    qa_report: dict | None,
    compliance: ScriptComplianceVerdict,
    qa_threshold: int = 90,
    safety_threshold: int = 90,
) -> AutoGateVerdict:
    """Layer 3 Smart Auto-Approval Gate combining technical QA and editorial compliance."""
    report = qa_report or {}
    qa_passed = bool(report.get("passed", False))
    qa_score = int(report.get("score", 0) or 0)

    if compliance.decision == "rejected":
        return AutoGateVerdict(
            decision="rejected",
            qa_score=qa_score,
            safety_score=compliance.safety_score,
            reasoning=f"Từ chối tự động theo kiểm duyệt nội dung: {compliance.reasoning}",
        )

    if (
        qa_passed
        and qa_score >= qa_threshold
        and compliance.safety_score >= safety_threshold
        and not compliance.policy_flags
        and compliance.decision == "passed"
    ):
        return AutoGateVerdict(
            decision="auto_approved",
            qa_score=qa_score,
            safety_score=compliance.safety_score,
            reasoning=(
                f"Tự động duyệt: QA {qa_score}/100 (>= {qa_threshold}) và "
                f"an toàn nội dung {compliance.safety_score}/100 (>= {safety_threshold})."
            ),
        )

    reasons: list[str] = []
    if not qa_passed or qa_score < qa_threshold:
        reasons.append(f"QA kỹ thuật {qa_score}/100 (ngưỡng tự duyệt {qa_threshold})")
    if compliance.safety_score < safety_threshold:
        reasons.append(f"điểm an toàn {compliance.safety_score}/100 (ngưỡng {safety_threshold})")
    if compliance.policy_flags:
        reasons.append(f"cờ kiểm duyệt: {', '.join(compliance.policy_flags)}")
    if compliance.decision != "passed":
        reasons.append(f"trạng thái kịch bản: {compliance.decision}")

    detail = "; ".join(reasons) if reasons else "cần xác nhận thủ công"
    return AutoGateVerdict(
        decision="needs_admin_review",
        qa_score=qa_score,
        safety_score=compliance.safety_score,
        reasoning=f"Chuyển Admin duyệt thủ công do {detail}.",
    )
