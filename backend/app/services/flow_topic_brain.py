"""Live Research Synthesizer for Google Flow 3D Series (zero hardcoded topics)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai.gemini import GeminiError, collect_api_keys, generate_structured
from app.services.flow_research_sources import (
    LiveResearchBundle,
    ResearchSignal,
    gather_live_research,
)
from app.services.flow_topic_evaluator import (
    EvaluatedTopicCandidate,
    RawTopicProposal,
    TopicEvaluationUnavailableError,
    evaluate_custom_topic_proposal,
    evaluate_topic_proposals,
)

MarketRegion = Literal["US", "JP"]
FormatMode = Literal["short_3d", "hybrid_longform"]


class FlowArchetypeInfo(BaseModel):
    id: str
    label: str
    description: str
    ideal_for: str


class FlowTopicResearchReport(BaseModel):
    status: Literal["ok", "unavailable"]
    status_message: str
    market_region: MarketRegion
    researched_at: str
    evaluator_unit: str
    source_status: dict[str, str] = Field(default_factory=dict)
    raw_signals: list[ResearchSignal] = Field(default_factory=list)
    approved_candidates: list[EvaluatedTopicCandidate] = Field(default_factory=list)
    rejected_candidates: list[EvaluatedTopicCandidate] = Field(default_factory=list)
    archetypes: list[FlowArchetypeInfo] = Field(default_factory=list)


FLOW_ARCHETYPES: list[FlowArchetypeInfo] = [
    FlowArchetypeInfo(
        id="what_if_physics",
        label='Vật lý "Nếu như..." (What-If)',
        description="Đảo ngược 1 quy luật vật lý quen thuộc trong không gian phòng lab sạch sẽ.",
        ideal_for="Tệp US thích tò mò nhanh, giữ chân 3 giây đầu cực cao",
    ),
    FlowArchetypeInfo(
        id="impossible_craft_asmr",
        label="Chế tác & Macro ASMR 3D",
        description="Cắt gọt, đánh bóng, lắp ráp vật liệu siêu thực (thủy tinh, đồng, băng, ngọc).",
        ideal_for="Tệp JP & khán giả thích sự tỉ mỉ, thư giãn nhưng có điểm nhấn",
    ),
    FlowArchetypeInfo(
        id="sci_fi_micro_story",
        label="Phim ngắn Sci-Fi 3D có nút thắt",
        description="Nhân vật đối mặt 1 hiện tượng giả tưởng nhỏ gọn, có twist ở cảnh 4.",
        ideal_for="Kéo Subscribe mạnh nhờ cốt truyện liền mạch nhiều tập",
    ),
    FlowArchetypeInfo(
        id="nature_scale_wonder",
        label="Kỳ quan Tự nhiên & Phóng đại",
        description=(
            "Thu nhỏ nhân vật hoặc phóng đại cấu trúc tự nhiên (tổ ong, tinh thể, hạt cát)."
        ),
        ideal_for="Hình ảnh Veo 3D choáng ngợp, dễ làm Video Dài 16:9 cuối tuần",
    ),
    FlowArchetypeInfo(
        id="everyday_hidden_world",
        label="Thế giới Ẩn giấu Quanh ta",
        description=(
            "Khám phá cơ chế bí mật bên trong đồ vật quen thuộc (đồng hồ, ổ khóa, đàn piano)."
        ),
        ideal_for="Tỷ lệ xem hết (APV) cao vì ai cũng từng nhìn thấy đồ vật đó",
    ),
    FlowArchetypeInfo(
        id="paradox_mind_bender",
        label="Nghịch lý & Tư duy Trực quan",
        description="Thử thách trực giác người xem bằng nghịch lý toán/hình học nhìn thấy tận mắt.",
        ideal_for="Bình luận tranh luận sôi nổi, kéo đề xuất tự nhiên cả US & JP",
    ),
]

_ARCHETYPE_LABELS: dict[str, str] = {a.id: a.label for a in FLOW_ARCHETYPES}


def list_flow_archetypes() -> list[FlowArchetypeInfo]:
    return list(FLOW_ARCHETYPES)


def _norm_title(text: str) -> str:
    return re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", text.lower()).strip()


def is_too_similar(
    candidate_title: str,
    used_titles: list[str],
    threshold: float = 0.58,
) -> bool:
    """Return True if candidate_title overlaps too closely with any previously used title."""
    norm_cand = _norm_title(candidate_title)
    if not norm_cand:
        return True
    for prev in used_titles:
        norm_prev = _norm_title(prev)
        if not norm_prev:
            continue
        if norm_cand == norm_prev:
            return True
        if SequenceMatcher(None, norm_cand, norm_prev).ratio() >= threshold:
            return True
    return False


class _CreatorProposalItem(BaseModel):
    archetype: str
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
    evidence_refs: list[str] = Field(default_factory=list)


class _CreatorProposalBatch(BaseModel):
    proposals: list[_CreatorProposalItem]


def _synthesize_proposals_from_research(
    bundle: LiveResearchBundle,
    *,
    archetype: str | None,
    format_mode: FormatMode,
    keyword: str,
    limit: int,
    used_titles: list[str],
) -> list[RawTopicProposal]:
    """Use Gemini Creator pass to synthesize blind proposals from live research (NO scores)."""
    lang = "English (US)" if bundle.market_region == "US" else "Japanese (natural native)"
    arch_hint = archetype or ", ".join(_ARCHETYPE_LABELS.keys())
    target_count = max(limit + 1, 5)

    sig_lines = [
        f"- [{s.source}] {s.title} (views={s.views}, outlier={s.outlier_ratio}x, url={s.url})"
        for s in bundle.signals[:14]
    ]
    signals_block = "\n".join(sig_lines) or "- (No live external signals returned; focus on niche)"
    avoid_block = "\n".join(f"- {t}" for t in used_titles[:25]) or "- (none)"

    prompt = (
        f"You are a Creative Research Synthesizer for a 3D Google Flow YouTube channel "
        f"(market={bundle.market_region}, language={lang}, format={format_mode}).\n"
        f"Archetype focus: {arch_hint}.\n"
        f"Optional user keyword: {keyword.strip() or 'open to strongest research signal'}.\n\n"
        "TASK:\n"
        f"Synthesize {target_count} distinct, high-curiosity 3D video series proposals inspired by "
        "the LIVE RESEARCH SIGNALS below. Do NOT output any scores or self-ratings.\n"
        "STRICT RULES:\n"
        "1) Each proposal MUST define 1 recurring character (detailed immutable 3D CGI visual) "
        "and EXACTLY 2 contrasting locations.\n"
        "2) Write title, hook_question, logline, sequel_hook in natural "
        f"{lang}.\n"
        "3) Cite the signal titles/URLs that inspired each idea in evidence_refs.\n"
        "4) 100% advertiser-safe (science, craft, cozy sci-fi, optical wonder; NO politics, "
        "violence, or copyrighted IP).\n"
        f"5) NEVER repeat or closely resemble any past title:\n{avoid_block}\n\n"
        f"LIVE RESEARCH SIGNALS:\n{signals_block}"
    )

    batch = generate_structured(prompt, _CreatorProposalBatch, timeout_s=45.0)
    proposals: list[RawTopicProposal] = []
    for item in batch.proposals:
        if is_too_similar(item.title, used_titles):
            continue
        arch_id = item.archetype if item.archetype in _ARCHETYPE_LABELS else "what_if_physics"
        proposals.append(
            RawTopicProposal(
                topic_id=f"prop_{uuid.uuid4().hex[:8]}",
                market_region=bundle.market_region,
                archetype=arch_id,
                archetype_label=_ARCHETYPE_LABELS[arch_id],
                title=item.title.strip(),
                hook_question=item.hook_question.strip(),
                logline=item.logline.strip(),
                character_name=item.character_name.strip(),
                character_role=item.character_role.strip(),
                character_visual=item.character_visual.strip(),
                location_1_name=item.location_1_name.strip(),
                location_1_lighting=item.location_1_lighting.strip(),
                location_2_name=item.location_2_name.strip(),
                location_2_lighting=item.location_2_lighting.strip(),
                sequel_hook=item.sequel_hook.strip(),
                recommended_format=format_mode,
                evidence_refs=item.evidence_refs,
            )
        )
    return proposals


def research_and_evaluate_flow_topics(
    *,
    market_region: MarketRegion = "US",
    archetype: str | None = None,
    format_mode: FormatMode = "short_3d",
    keyword: str = "",
    limit: int = 6,
    used_titles: list[str] | None = None,
) -> FlowTopicResearchReport:
    """Run live multi-source research -> Creator synthesis -> Independent AI Critic audit."""
    bundle = gather_live_research(
        market_region,
        keyword=keyword,
        archetype=archetype or None,
    )
    merged_used = list(
        dict.fromkeys([*(used_titles or []), *bundle.channel_memory.recent_titles])
    )
    now_iso = datetime.now(UTC).isoformat()

    if not collect_api_keys():
        return FlowTopicResearchReport(
            status="unavailable",
            status_message=(
                "Chưa cấu hình GEMINI_API_KEY: không thể chạy Research AI & Đơn vị Thẩm định "
                "độc lập (hệ thống từ chối dùng danh sách chủ đề cứng hoặc chấm điểm giả bằng "
                "code). Tín hiệu thô từ YouTube/Trends/Reddit vẫn được hiển thị bên dưới."
            ),
            market_region=market_region,
            researched_at=now_iso,
            evaluator_unit="Chưa khả dụng (thiếu GEMINI_API_KEY)",
            source_status=bundle.source_status,
            raw_signals=bundle.signals,
            approved_candidates=[],
            rejected_candidates=[],
            archetypes=list_flow_archetypes(),
        )

    try:
        proposals = _synthesize_proposals_from_research(
            bundle,
            archetype=archetype or None,
            format_mode=format_mode,
            keyword=keyword,
            limit=limit,
            used_titles=merged_used,
        )
        approved, rejected, evaluator_unit = evaluate_topic_proposals(
            proposals,
            bundle,
            used_titles=merged_used,
        )
        return FlowTopicResearchReport(
            status="ok",
            status_message=(
                f"Đã quét {len(bundle.signals)} tín hiệu thực tế và thẩm định độc lập "
                f"{len(approved) + len(rejected)} đề xuất."
            ),
            market_region=market_region,
            researched_at=now_iso,
            evaluator_unit=evaluator_unit,
            source_status=bundle.source_status,
            raw_signals=bundle.signals,
            approved_candidates=approved[: max(1, min(limit, 12))],
            rejected_candidates=rejected,
            archetypes=list_flow_archetypes(),
        )
    except (TopicEvaluationUnavailableError, GeminiError) as exc:
        return FlowTopicResearchReport(
            status="unavailable",
            status_message=str(exc),
            market_region=market_region,
            researched_at=now_iso,
            evaluator_unit="Independent AI Critic Judge (tạm gián đoạn)",
            source_status=bundle.source_status,
            raw_signals=bundle.signals,
            approved_candidates=[],
            rejected_candidates=[],
            archetypes=list_flow_archetypes(),
        )


def propose_and_evaluate_custom_idea(
    *,
    title: str,
    market_region: MarketRegion,
    format_mode: FormatMode,
    notes: str = "",
    used_titles: list[str] | None = None,
) -> EvaluatedTopicCandidate:
    """Evaluate a user-submitted topic idea through live research + Independent Critic."""
    bundle = gather_live_research(market_region, keyword=title)
    merged_used = list(
        dict.fromkeys([*(used_titles or []), *bundle.channel_memory.recent_titles])
    )
    return evaluate_custom_topic_proposal(
        title=title,
        market_region=market_region,
        format_mode=format_mode,
        bundle=bundle,
        notes=notes,
        used_titles=merged_used,
    )


def build_blueprint_from_topic(topic: EvaluatedTopicCandidate) -> dict[str, Any]:
    """Convert any EvaluatedTopicCandidate into a full Continuity Blueprint for Flow Studio."""
    slug_base = re.sub(r"[^a-z0-9]+", "-", topic.title.lower()).strip("-")[:32]
    series_slug = f"{topic.market_region.lower()}-{topic.archetype}-{slug_base or topic.topic_id}"
    ref_slug = re.sub(r"[^A-Z0-9]+", "_", topic.character_name.split("(")[0].upper()).strip("_")
    char_tag = f"@CHAR_{ref_slug[:10] or 'MAIN'}"

    is_jp = topic.market_region == "JP"
    character = {
        "name": topic.character_name,
        "role": topic.character_role,
        "ref_tag": char_tag,
        "immutable_descriptor": f"{topic.character_name}, {topic.character_visual}",
        "image_prompt": (
            f"Character turnaround reference sheet, front, 3/4 and profile views on neutral "
            f"studio backdrop, {topic.character_name}, {topic.character_visual}, crisp 85mm "
            f"cinematic 3D CGI lighting, consistent anatomy, no text, no watermark"
        ),
        "negative_prompt": (
            "changing outfit, changing hair, extra fingers, distorted face, anime flat 2D, "
            "watermark, text overlay"
        ),
    }
    locations = [
        {
            "id": "loc_1",
            "name": topic.location_1_name,
            "ref_tag": "@LOC_1",
            "lighting_palette": topic.location_1_lighting,
            "image_prompt": (
                f"Empty establishing 3D CGI scene of {topic.location_1_name}, "
                f"{topic.location_1_lighting}, clean architectural depth, cinematic film still, "
                f"no people, no text, no watermark"
            ),
        },
        {
            "id": "loc_2",
            "name": topic.location_2_name,
            "ref_tag": "@LOC_2",
            "lighting_palette": topic.location_2_lighting,
            "image_prompt": (
                f"Empty establishing 3D CGI scene of {topic.location_2_name}, "
                f"{topic.location_2_lighting}, clean architectural depth, cinematic film still, "
                f"no people, no text, no watermark"
            ),
        },
    ]

    if is_jp:
        scripts = [
            topic.hook_question,
            f"まずは{topic.location_1_name}で条件を正確に揃えて準備します。",
            f"{topic.location_2_name}へ移り、変化の瞬間を間近で観測します。",
            "ここで予想外の現象が起きます。細部の動きに注目してください。",
            f"実験完了です。{topic.sequel_hook}",
            "より精密な測定のため、角度と条件を微調整します。",
            "条件を2倍に引き上げても同じ法則が成り立つか確認します。",
            f"本日の検証はここまでです。{topic.sequel_hook}",
        ]
    else:
        scripts = [
            topic.hook_question,
            f"First, let's lock the baseline inside {topic.location_1_name}.",
            f"Now watch closely from {topic.location_2_name} as the core reaction begins.",
            "Here is the twist nobody expects—look right at the center boundary.",
            f"Clean result in seconds. {topic.sequel_hook}",
            "Before scaling up, let's calibrate every angle for a second run.",
            "Now we double the intensity to see if the exact same pattern holds.",
            f"That settles the experiment. Subscribe for {topic.sequel_hook}",
        ]

    beats = [
        {
            "chapter": "01 · Hook",
            "title": "The 2-Second Visual Hook",
            "loc_id": "loc_1",
            "action": (
                f"introduces the focal apparatus for '{topic.title}' with focused anticipation "
                f"as the initial anomaly begins"
            ),
            "camera": "Tight medium close-up with slow dramatic push-in",
            "keyframe": (
                f"inside {topic.location_1_name}, centered framing on the key experiment "
                f"subject with clear facial expression"
            ),
            "script": scripts[0],
        },
        {
            "chapter": "02 · Setup",
            "title": "Locking the Baseline",
            "loc_id": "loc_1",
            "action": (
                f"carefully aligns the primary mechanism in {topic.location_1_name} before "
                f"triggering the sequence"
            ),
            "camera": "Smooth lateral slider shot across the apparatus",
            "keyframe": (
                f"adjusting the precision setup in {topic.location_1_name}, clean depth of field"
            ),
            "script": scripts[1],
        },
        {
            "chapter": "03 · Escalation",
            "title": "Shifting Perspective & Reaction",
            "loc_id": "loc_2",
            "action": (
                f"observes the escalating physical transformation from {topic.location_2_name} "
                f"as light and motion intensify"
            ),
            "camera": "Over-the-shoulder tracking shot into the reaction",
            "keyframe": (
                f"standing inside {topic.location_2_name} observing the mid-experiment reaction"
            ),
            "script": scripts[2],
        },
        {
            "chapter": "04 · Twist",
            "title": "The Counter-Intuitive Peak",
            "loc_id": "loc_1",
            "action": (
                "leans in as the central phenomenon hits its unexpected peak twist with crisp "
                "physical detail"
            ),
            "camera": "Slow 30-degree orbital arc around subject",
            "keyframe": (
                f"close-up inside {topic.location_1_name} capturing the peak visual twist"
            ),
            "script": scripts[3],
        },
        {
            "chapter": "05 · Payoff",
            "title": "Clean Resolution & Sequel Hook",
            "loc_id": "loc_1",
            "action": (
                "steps back calmly as the system settles into clean symmetry, glancing toward "
                "camera for the closing beat"
            ),
            "camera": "Balanced wide pull-back framing character and result",
            "keyframe": (
                f"standing calmly in {topic.location_1_name} with the completed result in frame"
            ),
            "script": scripts[4],
        },
    ]

    longform_extra_beats = [
        {
            "chapter": "06 · Calibration",
            "title": "Precision Angle Check",
            "loc_id": "loc_2",
            "action": (
                f"checks measurements in {topic.location_2_name} before running the scaled test"
            ),
            "camera": "Steady medium close-up with subtle dolly",
            "keyframe": f"checking calibration instruments in {topic.location_2_name}",
            "script": scripts[5],
        },
        {
            "chapter": "07 · Scaled Run",
            "title": "Double-Scale Verification",
            "loc_id": "loc_1",
            "action": (
                f"triggers the doubled-scale test inside {topic.location_1_name} with heightened "
                f"visual contrast"
            ),
            "camera": "Low-angle tracking shot capturing full scale",
            "keyframe": f"observing the larger-scale reaction inside {topic.location_1_name}",
            "script": scripts[6],
        },
        {
            "chapter": "08 · Closing",
            "title": "Final Takeaway & Next Episode",
            "loc_id": "loc_2",
            "action": (
                f"powers down the console in {topic.location_2_name} with a calm closing gesture"
            ),
            "camera": "Gentle static medium portrait",
            "keyframe": f"calm closing portrait inside {topic.location_2_name}",
            "script": scripts[7],
        },
    ]

    return {
        "series_slug": series_slug,
        "title": topic.title,
        "logline": topic.logline,
        "archetype": topic.archetype,
        "topic_score": topic.overall_score,
        "sequel_hook": topic.sequel_hook,
        "character": character,
        "locations": locations,
        "beats": beats,
        "longform_extra_beats": longform_extra_beats,
    }
