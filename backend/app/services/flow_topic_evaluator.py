"""Independent Adversarial AI Critic Unit for evaluating Flow 3D topic potential."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.gemini import GeminiError, collect_api_keys, collect_models, generate_structured
from app.services.flow_research_sources import LiveResearchBundle
from app.services.research_brain import evaluate_brand_safety

MarketRegion = Literal["US", "JP"]
FormatMode = Literal["short_3d", "hybrid_longform"]
Verdict = Literal["STRONG_GO", "REVISE", "REJECT"]


class TopicEvaluationUnavailableError(RuntimeError):
    """Raised when the independent AI Critic unit cannot run (refuses fake code scores)."""


class RawTopicProposal(BaseModel):
    """Blind topic proposal synthesized from research — strictly ZERO score fields."""

    topic_id: str
    market_region: MarketRegion
    archetype: str
    archetype_label: str
    title: str
    hook_question: str
    logline: str
    character_name: str
    character_role: str
    character_visual: str
    location_1_name: str
    location_1_lighting: str
    location_2_name: str
    location_2_lighting: str
    sequel_hook: str
    recommended_format: FormatMode = "short_3d"
    evidence_refs: list[str] = Field(default_factory=list)


class TopicCriticEvaluation(BaseModel):
    """Structured rubric judgment returned by the Independent AI Critic Judge."""

    topic_id: str
    verdict: Verdict
    hook_2s_score: int = Field(ge=0, le=100)
    retention_replay_score: int = Field(ge=0, le=100)
    veo_feasibility_score: int = Field(ge=0, le=100)
    series_potential_score: int = Field(ge=0, le=100)
    audience_fit_score: int = Field(ge=0, le=100)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    veo_risks: list[str] = Field(default_factory=list)
    improvement_tip: str
    evidence_alignment: str
    verdict_rationale: str


class _CriticBatchResponse(BaseModel):
    evaluations: list[TopicCriticEvaluation]


class EvaluatedTopicCandidate(RawTopicProposal):
    """Proposal combined with independent AI Critic verdict, breakdown, and policy gate."""

    verdict: Verdict
    overall_score: int = Field(ge=0, le=100)
    hook_2s_score: int = Field(ge=0, le=100)
    retention_replay_score: int = Field(ge=0, le=100)
    veo_feasibility_score: int = Field(ge=0, le=100)
    series_potential_score: int = Field(ge=0, le=100)
    audience_fit_score: int = Field(ge=0, le=100)
    brand_safety_score: int = Field(ge=0, le=100)
    policy_flags: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    veo_risks: list[str] = Field(default_factory=list)
    improvement_tip: str = ""
    evidence_alignment: str = ""
    verdict_rationale: str = ""
    evaluator_unit: str = ""
    evaluated_at: str = ""
    why_it_works: str = ""


def _build_critic_prompt(
    proposals: list[RawTopicProposal],
    bundle: LiveResearchBundle,
    used_titles: list[str],
) -> str:
    signal_lines = [
        f"- [{s.source}] {s.title} (views={s.views}, outlier={s.outlier_ratio}x)"
        for s in bundle.signals[:12]
    ]
    signals_block = "\n".join(signal_lines) or "- (Không có tín hiệu ngoài; đánh giá chặt chẽ hơn)"
    used_block = "\n".join(f"- {t}" for t in used_titles[:20]) or "- (Chưa có lịch sử)"
    proposals_json = json.dumps(
        [p.model_dump() for p in proposals],
        ensure_ascii=False,
        indent=2,
    )
    mem = bundle.channel_memory
    mem_summary = (
        f"Channel {mem.market_region} (subs={mem.subscribers}, views={mem.total_views}). "
        + ("; ".join(mem.top_performing_notes) or "")
    )
    return (
        "You are an INDEPENDENT ADVERSARIAL CONTENT CRITIC & YPP GROWTH JUDGE.\n"
        "You did NOT invent these proposals. Your job is to PROTECT the creator's limited "
        "Google Flow Veo credits by ruthlessly filtering weak, generic, clickbait-empty, or "
        "Veo-unfriendly ideas.\n\n"
        "STRICT GRADING RULES:\n"
        "1) DO NOT inflate scores. A mediocre idea MUST score 50-68 and get REVISE or REJECT.\n"
        "2) Penalize heavily (-15 to -30) if: hook takes > 2s to show visual payoff, relies on "
        "readable on-screen text (Veo garbles text), needs 3+ characters or complex finger "
        "sleight-of-hand, or overlaps closely with past titles.\n"
        "3) Score each proposal across 5 rubrics (0-100):\n"
        "   - hook_2s_score: visual curiosity in first 2 seconds.\n"
        "   - retention_replay_score: payoff & loop/replay value.\n"
        "   - veo_feasibility_score: 1 clear character, <=2 clean locations, physical clarity.\n"
        "   - series_potential_score: natural sequel/episode expansion without repeating.\n"
        "   - audience_fit_score: fit for target market ("
        f"{bundle.market_region}: US fast what-if curiosity vs JP calm precision craft).\n"
        "4) Verdict rule: STRONG_GO only if genuinely strong (>=80); REVISE for 65-79; "
        "REJECT for <65 or fatal Veo/originality flaw.\n"
        "5) Write strengths, weaknesses, veo_risks, improvement_tip, evidence_alignment, and "
        "verdict_rationale in concise, direct Vietnamese.\n\n"
        f"CHANNEL MEMORY:\n{mem_summary}\n\n"
        f"LIVE RESEARCH SIGNALS:\n{signals_block}\n\n"
        f"PAST TITLES (penalize similarity):\n{used_block}\n\n"
        f"BLIND PROPOSALS TO AUDIT:\n{proposals_json}"
    )


def _calibrate_verdict(score: int, critic_verdict: Verdict, policy_passed: bool) -> Verdict:
    if not policy_passed:
        return "REJECT"
    if critic_verdict == "REJECT" or score < 65:
        return "REJECT"
    if critic_verdict == "REVISE" or score < 80:
        return "REVISE"
    return "STRONG_GO"


def evaluate_topic_proposals(
    proposals: list[RawTopicProposal],
    bundle: LiveResearchBundle,
    *,
    used_titles: list[str] | None = None,
) -> tuple[list[EvaluatedTopicCandidate], list[EvaluatedTopicCandidate], str]:
    """Audit blind proposals using an independent AI Critic Judge + policy veto."""
    if not proposals:
        return [], [], "Independent AI Critic Judge"

    if not collect_api_keys():
        raise TopicEvaluationUnavailableError(
            "Chưa cấu hình GEMINI_API_KEY: Đơn vị Thẩm định AI độc lập không thể chạy "
            "(hệ thống từ chối chấm điểm giả bằng code cứng)."
        )

    models = collect_models()
    critic_model = models[0] if models else "gemini"
    evaluator_unit = f"Independent AI Critic Judge ({critic_model})"
    prompt = _build_critic_prompt(proposals, bundle, used_titles or [])

    try:
        critic_batch = generate_structured(prompt, _CriticBatchResponse, timeout_s=45.0)
    except GeminiError as exc:
        raise TopicEvaluationUnavailableError(
            f"Đơn vị Thẩm định AI độc lập tạm thời không phản hồi: {exc}"
        ) from exc

    eval_by_id = {ev.topic_id: ev for ev in critic_batch.evaluations}
    now_iso = datetime.now(UTC).isoformat()
    approved: list[EvaluatedTopicCandidate] = []
    rejected: list[EvaluatedTopicCandidate] = []

    for prop in proposals:
        ev = eval_by_id.get(prop.topic_id)
        if ev is None:
            continue

        weighted = round(
            (ev.hook_2s_score * 0.28)
            + (ev.retention_replay_score * 0.22)
            + (ev.veo_feasibility_score * 0.20)
            + (ev.series_potential_score * 0.15)
            + (ev.audience_fit_score * 0.15)
        )

        safety = evaluate_brand_safety(
            title=prop.title,
            script_text=f"{prop.hook_question} {prop.logline}",
            contains_synthetic_media=True,
        )
        policy_passed = bool(safety.get("passed", False)) and int(safety.get("score", 0)) >= 80
        policy_flags = [str(f) for f in safety.get("policy_flags", [])]
        weaknesses = list(ev.weaknesses)
        if not policy_passed:
            weighted = min(weighted, 45)
            weaknesses.append("Vi phạm bộ lọc Brand-Safety / Chính sách quảng cáo.")

        final_verdict = _calibrate_verdict(weighted, ev.verdict, policy_passed)
        why_summary = ev.verdict_rationale or (ev.strengths[0] if ev.strengths else "")
        candidate = EvaluatedTopicCandidate(
            **prop.model_dump(),
            verdict=final_verdict,
            overall_score=weighted,
            hook_2s_score=ev.hook_2s_score,
            retention_replay_score=ev.retention_replay_score,
            veo_feasibility_score=ev.veo_feasibility_score,
            series_potential_score=ev.series_potential_score,
            audience_fit_score=ev.audience_fit_score,
            brand_safety_score=int(safety.get("score", 100)),
            policy_flags=policy_flags,
            strengths=ev.strengths,
            weaknesses=weaknesses,
            veo_risks=ev.veo_risks,
            improvement_tip=ev.improvement_tip,
            evidence_alignment=ev.evidence_alignment,
            verdict_rationale=ev.verdict_rationale,
            evaluator_unit=evaluator_unit,
            evaluated_at=now_iso,
            why_it_works=why_summary,
        )
        if final_verdict == "REJECT":
            rejected.append(candidate)
        else:
            approved.append(candidate)

    approved.sort(
        key=lambda c: (1 if c.verdict == "STRONG_GO" else 0, c.overall_score),
        reverse=True,
    )
    rejected.sort(key=lambda c: c.overall_score, reverse=True)
    return approved, rejected, evaluator_unit


def evaluate_custom_topic_proposal(
    *,
    title: str,
    market_region: MarketRegion,
    format_mode: FormatMode,
    bundle: LiveResearchBundle,
    notes: str = "",
    used_titles: list[str] | None = None,
) -> EvaluatedTopicCandidate:
    """Structure a user-submitted idea if needed, then audit via the Independent Critic Unit."""
    if not collect_api_keys():
        raise TopicEvaluationUnavailableError(
            "Chưa cấu hình GEMINI_API_KEY: không thể thẩm định ý tưởng bằng AI độc lập."
        )

    char_default = (
        ("Dr. Maya Vance", "Experimental Physicist", "28yo woman, chestnut bun, lab coat")
        if market_region == "US"
        else ("Kaito Sato (佐藤カイト)", "Precision Craftsman", "30yo man, indigo linen jacket")
    )
    proposal = RawTopicProposal(
        topic_id=f"custom_{uuid.uuid4().hex[:8]}",
        market_region=market_region,
        archetype="what_if_physics",
        archetype_label="Ý tưởng tùy chọn",
        title=title.strip(),
        hook_question=notes.strip() or title.strip(),
        logline=notes.strip() or f"3D visual exploration of: {title.strip()}",
        character_name=char_default[0],
        character_role=char_default[1],
        character_visual=f"{char_default[2]}, stylized 3D CGI realism",
        location_1_name="Primary 3D Studio Lab",
        location_1_lighting="Crisp directional key light + soft rim glow",
        location_2_name="Secondary Inspection Stand",
        location_2_lighting="Clean dark slate backdrop + focused spotlight",
        sequel_hook="Mở rộng sang biến thể tiếp theo nếu tập này giữ chân tốt.",
        recommended_format=format_mode,
        evidence_refs=["User custom idea"],
    )
    approved, rejected, _ = evaluate_topic_proposals(
        [proposal],
        bundle,
        used_titles=used_titles,
    )
    if approved:
        return approved[0]
    if rejected:
        return rejected[0]
    raise TopicEvaluationUnavailableError("Đơn vị Thẩm định AI không trả về kết quả hợp lệ.")
