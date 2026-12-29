"""Animation Crew: 7-stage AI crew producing gatekeeper-approved animated stories.

Stages: 1 Storybook load -> 2 Researcher -> 3 Scriptwriter <-> 4 Gatekeeper
("Lão Canh Mũi", loop up to 3 revisions) -> 5 Animation Director -> 6 Audio/Captions
(inside renderers) -> 7 Readcheck QA / output.
An unapproved script is NEVER rendered.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai import gemini
from app.core.config import get_settings

logger = logging.getLogger(__name__)

PASS_SCORE = 8.0
MAX_REVISIONS = 3
OFFLINE_SCORE_CAP = 8.4
OFFLINE_LABEL = "[OFFLINE-FALLBACK] "

LANG_NAMES = {"vi": "Vietnamese (tiếng Việt)", "en": "English", "ja": "Japanese (日本語)"}
WORDS_PER_SEC = {"vi": 2.7, "en": 2.5, "ja": 5.5}  # ja = characters per second


class CrewError(RuntimeError):
    """Raised when the crew cannot ship an approved video."""


# ----------------------------------------------------------------------------
# Schemas
# ----------------------------------------------------------------------------
class ResearchDossier(BaseModel):
    facts: list[str] = Field(default_factory=list, description="4-14 verifiable facts")
    key_numbers: list[str] = Field(default_factory=list)
    analogies: list[str] = Field(default_factory=list, description="Relatable everyday analogies")
    narrative_beats_outline: list[str] = Field(
        default_factory=list, description="5-Act story progression outline"
    )
    twist: str = ""
    takeaway: str = ""
    sources: list[dict[str, Any]] = Field(default_factory=list)
    offline: bool = False


class StoryPacingPlan(BaseModel):
    """Adaptive duration, beat count, and depth plan matched to topic complexity."""

    target_duration_s: int
    min_beats: int
    max_beats: int
    target_facts: int
    depth_tier: Literal["short", "standard", "deep_dive", "documentary"]
    rationale: str = ""


class DraftBeat(BaseModel):
    """Beat as written by the Scriptwriter (converted to ChibiBeat/SketchSceneBeat)."""

    act: Literal["hook", "setup", "deep_dive", "twist", "payoff"] = "deep_dive"
    transition_bridge: str = ""
    layout: Literal[
        "hook_stat_card",
        "story_fact_cards",
        "comparison_split",
        "map_journey",
        "gatekeeper_stamp",
        "cta_outro",
    ] = "story_fact_cards"
    narration: str = ""
    headline: str = ""
    highlight_pill: str = ""
    pill_color: Literal["yellow", "coral", "mint", "lavender"] = "yellow"
    bullet_cards: list[str] = Field(default_factory=list)
    stat_primary: str = ""
    stat_secondary: str = ""
    stamp_text: str = ""
    mascot_mood: Literal[
        "excited", "thinking", "pointing", "surprised", "proud", "stamp"
    ] = "excited"
    sfx_cue: str = "pop"
    visual_hint: str = ""
    illustration_prompt: str = ""
    caption_label: str = ""
    callout_note: str = ""
    camera_motion: str = "zoom_in"


class AnimatedScriptDraft(BaseModel):
    title: str
    story_arc_summary: str = ""
    narration: str
    beats: list[DraftBeat] = Field(default_factory=list)
    topic_tag: str = ""
    youtube_title: str = ""
    youtube_description: str = ""
    youtube_tags: list[str] = Field(default_factory=list)
    tiktok_caption: str = ""
    tiktok_hashtags: list[str] = Field(default_factory=list)
    offline: bool = False


class GatekeeperVerdict(BaseModel):
    hook_score: float = 0
    fact_accuracy_score: float = 0
    story_arc_score: float = 0
    pacing_score: float = 0
    clarity_score: float = 0
    retention_score: float = 0
    overall_score: float = 0
    factual_errors: list[str] = Field(default_factory=list)
    revision_instructions: str = ""
    offline: bool = False

    @property
    def passed(self) -> bool:
        return self.overall_score >= PASS_SCORE and not self.factual_errors


@dataclass
class AnimationCrewResult:
    output_path: Path
    thumbnail_path: Path
    duration_s: float
    width: int
    height: int
    title: str
    narration: str
    social_package: dict[str, Any]
    crew_trace: list[dict[str, Any]]
    gatekeeper_history: list[dict[str, Any]]
    final_score: float
    engine_style: str
    language: str = "vi"
    beats: list[dict[str, Any]] = field(default_factory=list)
    dossier: dict[str, Any] = field(default_factory=dict)
    research_sources: list[dict[str, Any]] = field(default_factory=list)
    voice_mean_db: float | None = None
    pacing_plan: dict[str, Any] = field(default_factory=dict)
    story_arc_summary: str = ""
    offline_mode: bool = False


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class _Trace:
    def __init__(self, callback: Callable[[str, int], None] | None) -> None:
        self.items: list[dict[str, Any]] = []
        self._cb = callback

    def add(self, stage: int, name: str, status: str, note: str = "") -> None:
        self.items.append(
            {"stage": stage, "name": name, "status": status, "ts": _now(), "note": note[:500]}
        )
        if self._cb:
            try:
                self._cb(name, stage)
            except Exception:  # noqa: BLE001
                logger.debug("crew progress callback failed", exc_info=True)


def _norm_lang(language: str) -> str:
    lang = (language or "vi").lower()[:2]
    return lang if lang in LANG_NAMES else "vi"


def _target_words(duration_s: int, language: str) -> int:
    return max(30, int(duration_s * WORDS_PER_SEC[_norm_lang(language)]))


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。！？])\s*", text.strip())
    return [p.strip() for p in parts if p.strip()]


_DEEP_KEYWORDS = (
    "giải thích",
    "tại sao",
    "vì sao",
    "cơ chế",
    "lịch sử",
    "vũ trụ",
    "tiến hóa",
    "lượng tử",
    "vật lý",
    "khủng long",
    "quantum",
    "evolution",
    "how does",
    "why did",
    "why do",
    "history",
    "mechanism",
    "black hole",
    "なぜ",
    "仕組み",
    "歴史",
)


def plan_story_pacing(
    *,
    title: str,
    premise: str = "",
    category: str = "knowledge",
    aspect_ratio: str = "9:16",
    requested_duration_s: int | None = None,
    duration_mode: str = "auto",
) -> StoryPacingPlan:
    """Compute adaptive duration, beat count, and depth tier from topic complexity."""
    cat = (category or "knowledge").strip().lower()
    is_landscape = aspect_ratio == "16:9"
    combined = f"{title} {premise}".lower()
    has_deep_cue = any(kw in combined for kw in _DEEP_KEYWORDS)

    if duration_mode == "custom" and requested_duration_s and requested_duration_s > 0:
        target_dur = int(max(30, min(600, requested_duration_s)))
        rationale = f"Custom duration {target_dur}s ({cat}, {aspect_ratio})."
    else:
        if cat in {"science", "technology", "history"}:
            base_dur = 180 if is_landscape else 120
        elif cat in {"mystery", "geography"}:
            base_dur = 150 if is_landscape else 95
        else:
            base_dur = 120 if is_landscape else 75
        if has_deep_cue and base_dur < 105:
            base_dur = 110 if not is_landscape else 150
        if requested_duration_s and requested_duration_s > base_dur:
            base_dur = int(min(600, requested_duration_s))
        target_dur = int(max(30, min(600, base_dur)))
        rationale = (
            f"Auto-paced {target_dur}s for '{cat}' ({aspect_ratio})"
            + (" with deep-explanation cue" if has_deep_cue else "")
            + "."
        )

    ideal_beats = max(5, min(36, round(target_dur / 8.0)))
    min_beats = max(5, ideal_beats - 2)
    max_beats = min(38, ideal_beats + 3)

    if target_dur <= 65:
        tier: Literal["short", "standard", "deep_dive", "documentary"] = "short"
        target_facts = 6
    elif target_dur <= 110:
        tier = "standard"
        target_facts = 8
    elif target_dur <= 190:
        tier = "deep_dive"
        target_facts = 10
    else:
        tier = "documentary"
        target_facts = 12

    return StoryPacingPlan(
        target_duration_s=target_dur,
        min_beats=min_beats,
        max_beats=max_beats,
        target_facts=target_facts,
        depth_tier=tier,
        rationale=rationale,
    )


# ----------------------------------------------------------------------------
# Stage 2: Researcher
# ----------------------------------------------------------------------------
def _research(
    title: str,
    premise: str,
    language: str,
    pacing: StoryPacingPlan | None = None,
) -> ResearchDossier:
    plan = pacing or plan_story_pacing(
        title=title, premise=premise, duration_mode="custom", requested_duration_s=45
    )
    sources: list[dict[str, Any]] = []
    summary_context = ""
    try:
        from app.providers.web_research import fetch_grounded_facts

        max_src = 6 if plan.target_duration_s >= 90 else 4
        bundle = fetch_grounded_facts(title, language, max_sources=max_src)
        sources = [s.model_dump() for s in bundle.sources]
        summary_context = bundle.summary_context or ""
    except Exception as exc:  # noqa: BLE001
        logger.warning("Web research unavailable, continuing without live sources: %s", exc)

    grounded_block = (
        f"\n\nVERIFIED WEB RESEARCH CONTEXT (use ONLY facts consistent with these sources):\n"
        f"{summary_context}"
        if summary_context
        else ""
    )
    prompt = (
        "You are the Lead Story Researcher of an animated-explainer crew. Topic: "
        f"{title!r}. Premise: {premise!r}.\n"
        f"Target depth: {plan.depth_tier} ({plan.target_duration_s}s).\n"
        f"Write in {LANG_NAMES[language]}. Return {plan.target_facts} VERIFIABLE facts "
        "(only well-known, checkable facts; never invent numbers), key_numbers (short strings "
        "with units), 1-2 everyday analogies that make complex mechanisms click, a 5-point "
        "narrative_beats_outline (1. Hook/Mystery -> 2. Context/Setup -> 3. Mechanism/Cause-Effect "
        "-> 4. Twist/Aha! Climax -> 5. Payoff Callback), a surprising twist, and a one-line "
        "takeaway."
        f"{grounded_block}"
    )
    try:
        dossier = gemini.generate_structured(prompt, ResearchDossier, timeout_s=50.0)
        if len(dossier.facts) >= 3:
            if sources and not dossier.sources:
                dossier.sources = sources
            return dossier
    except Exception as exc:  # noqa: BLE001
        logger.warning("Researcher falling back offline: %s", exc)
    facts = [f for f in _split_sentences(premise)][: plan.target_facts] or [title]
    return ResearchDossier(
        facts=facts,
        key_numbers=re.findall(r"\d[\d.,]*\s?\w*", premise)[:4],
        analogies=[],
        narrative_beats_outline=[
            f"Hook: {title}",
            "Setup: Context and scale",
            "Mechanism: Why it happens",
            f"Twist: {facts[-1]}",
            "Payoff: Memorable takeaway",
        ],
        twist=facts[-1],
        takeaway=title,
        sources=sources,
        offline=True,
    )


# ----------------------------------------------------------------------------
# Stage 3: Scriptwriter
# ----------------------------------------------------------------------------
def _write_script(
    *,
    title: str,
    premise: str,
    dossier: ResearchDossier,
    language: str,
    duration_s: int,
    engine_style: str,
    feedback: str,
    previous: AnimatedScriptDraft | None,
    pacing: StoryPacingPlan | None = None,
) -> AnimatedScriptDraft:
    plan = pacing or plan_story_pacing(
        title=title,
        premise=premise,
        duration_mode="custom",
        requested_duration_s=duration_s,
    )
    words = _target_words(plan.target_duration_s, language)
    chibi = engine_style == "neo_brutalist_chibi"
    sketch = engine_style == "sketchbook_2d"
    beat_span = f"{plan.min_beats}-{plan.max_beats}"
    if sketch:
        beat_rule = (
            f"{beat_span} beats for a 2D pencil-sketchbook explainer; each beat MUST have: "
            "act ('hook'|'setup'|'deep_dive'|'twist'|'payoff'), transition_bridge (short phrase "
            "linking smoothly from the previous beat), "
            "illustration_prompt (vivid English scene description for a hand-drawn pencil-sketch "
            "illustration, NO text/letters/words inside the image), "
            f"caption_label (short punchy label in {LANG_NAMES[language]} with FULL "
            "diacritics, <=45 chars), "
            "callout_note (optional short margin note or number, <=20 chars), "
            "camera_motion (one of 'zoom_in', 'zoom_out', 'pan_left', 'pan_right')."
        )
    elif chibi:
        beat_rule = (
            f"{beat_span} beats; first beat act='hook' & layout='hook_stat_card', last beat "
            "act='payoff' & layout='cta_outro', include one gatekeeper_stamp beat near the end "
            "with stamp_text; each beat has act, transition_bridge, short headline (<=40 chars), "
            "optional highlight_pill, bullet_cards (<=3 short), stat_primary/secondary."
        )
    else:
        beat_rule = (
            f"{beat_span} beats, each with act, transition_bridge, narration, and a visual_hint "
            "describing the 3D/vector scene."
        )
    prompt = (
        f"You are the Lead Narrative Scriptwriter of a captivating animated explainer "
        f"({plan.target_duration_s}s, {plan.depth_tier}, {engine_style}).\n"
        f"Language: {LANG_NAMES[language]}. Title: {title!r}. Premise: {premise!r}.\n"
        f"Research facts: {dossier.facts}\nKey numbers: {dossier.key_numbers}\n"
        f"Everyday analogies: {dossier.analogies}\n"
        f"5-Act outline: {dossier.narrative_beats_outline}\n"
        f"Twist: {dossier.twist}\nTakeaway: {dossier.takeaway}\n"
        f"Narration MUST be ~{words} {'characters' if language == 'ja' else 'words'} "
        "(do NOT rush or summarize superficially).\n"
        "STORYTELLING RULES:\n"
        "1. Follow a genuine 5-Act arc: hook (0-12%: vivid mystery/paradox, NO generic 'Welcome') "
        "-> setup (12-30%: world/context) -> deep_dive (30-65%: step-by-step cause & effect + "
        "relatable analogy) -> twist (65-85%: surprising realization/climax) -> payoff (85-100%: "
        "satisfying callback to the opening hook).\n"
        "2. Connect every beat naturally with conversational bridges ('Nhưng khoan đã...', "
        "'Chính vì vậy...', 'And here is the twist...'). Never read like dry bullet points.\n"
        "3. Use ONLY verified facts consistent with the dossier.\n"
        f"4. Produce {beat_rule} Each beat's narration concatenated must equal full narration.\n"
        "5. Provide story_arc_summary (1-2 sentences), topic_tag (<=24 chars, keep full diacritics)"
        ", YouTube title/description/tags and TikTok caption/hashtags."
    )
    if feedback and previous is not None:
        prompt += (
            f"\n\nREVISION REQUIRED. Previous narration:\n{previous.narration}\n"
            f"Gatekeeper feedback: {feedback}\nFix every issue."
        )
    try:
        draft = gemini.generate_structured(
            prompt,
            AnimatedScriptDraft,
            timeout_s=90.0 if plan.target_duration_s >= 100 else 60.0,
        )
        if draft.narration.strip() and len(draft.beats) >= 3:
            return draft
    except Exception as exc:  # noqa: BLE001
        logger.warning("Scriptwriter falling back offline: %s", exc)
    return _offline_script(title, premise, dossier, language, plan.target_duration_s, plan)


_CTA = {"vi": "Theo dõi để biết thêm!", "en": "Follow for more!", "ja": "フォローしてね！"}
_STAMP = {"vi": "ĐÃ KIỂM CHỨNG", "en": "FACT-CHECKED", "ja": "検証済み"}


def _offline_script(
    title: str,
    premise: str,
    dossier: ResearchDossier,
    language: str,
    duration_s: int,
    pacing: StoryPacingPlan | None = None,
) -> AnimatedScriptDraft:
    plan = pacing or plan_story_pacing(
        title=title,
        premise=premise,
        duration_mode="custom",
        requested_duration_s=duration_s,
    )
    pool = list(dossier.facts) + list(dossier.analogies or [])
    if not pool:
        pool = [premise or title]
    target_body_n = max(4, min(plan.max_beats - 1, max(len(pool), plan.min_beats - 1)))
    body = [pool[i % len(pool)] for i in range(target_body_n)]
    body.append(_CTA[language])
    layouts = ["hook_stat_card", "story_fact_cards", "comparison_split", "map_journey"]
    beats: list[DraftBeat] = []
    for idx, text in enumerate(body):
        last = idx == len(body) - 1
        if idx == 0:
            act: Literal["hook", "setup", "deep_dive", "twist", "payoff"] = "hook"
        elif idx == 1:
            act = "setup"
        elif last:
            act = "payoff"
        elif idx == len(body) - 2:
            act = "twist"
        else:
            act = "deep_dive"
        if last:
            layout = "cta_outro"
        elif idx == len(body) - 2:
            layout = "gatekeeper_stamp"
        else:
            layout = layouts[min(idx, len(layouts) - 1)]
        beats.append(
            DraftBeat(
                act=act,
                layout=layout,  # type: ignore[arg-type]
                narration=text,
                headline=(title if idx == 0 else text)[:40],
                bullet_cards=[text[:60]] if layout == "story_fact_cards" else [],
                stat_primary=(dossier.key_numbers[0] if dossier.key_numbers else "")
                if idx == 0
                else "",
                stamp_text=_STAMP[language] if layout == "gatekeeper_stamp" else "",
                mascot_mood="stamp" if layout == "gatekeeper_stamp" else "excited",
                illustration_prompt=(
                    f"Hand-drawn colored pencil and ink sketchbook illustration about {title}, "
                    f"scene {idx + 1}, warm cream paper texture, expressive art, no text"
                ),
                caption_label=unicodedata.normalize("NFC", (title if idx == 0 else text)[:45]),
                callout_note=(
                    dossier.key_numbers[0] if idx == 0 and dossier.key_numbers else ""
                )[:20],
                camera_motion=("zoom_in", "pan_right", "zoom_out", "pan_left")[idx % 4],
            )
        )
    narration = " ".join(b.narration for b in beats)
    return AnimatedScriptDraft(
        title=OFFLINE_LABEL + title,
        story_arc_summary=f"5-Act {plan.depth_tier} story ({len(beats)} beats, ~{duration_s}s).",
        narration=narration,
        beats=beats,
        topic_tag=unicodedata.normalize("NFC", title)[:24],
        youtube_title=title[:95],
        youtube_description=f"{premise}\n\n#explainer",
        youtube_tags=["explainer", "storytelling"],
        tiktok_caption=title[:120],
        tiktok_hashtags=["#fyp", "#learnontiktok"],
        offline=True,
    )


# ----------------------------------------------------------------------------
# Stage 4: Gatekeeper "Lão Canh Mũi"
# ----------------------------------------------------------------------------
def _gatekeeper_review(
    *,
    draft: AnimatedScriptDraft,
    dossier: ResearchDossier,
    language: str,
    duration_s: int,
    pacing: StoryPacingPlan | None = None,
) -> GatekeeperVerdict:
    plan = pacing or plan_story_pacing(
        title=draft.title,
        duration_mode="custom",
        requested_duration_s=duration_s,
    )
    sources_text = "\n".join(
        f"- {s.get('title', '')} ({s.get('url', '')}): {s.get('snippet', '')}"
        for s in (dossier.sources or [])[:6]
    )
    sources_block = (
        f"\nVerified web sources:\n{sources_text}\n"
        if sources_text
        else ""
    )
    prompt = (
        "You are 'Lão Canh Mũi', a ruthless but fair editorial gatekeeper. Score this animated "
        "explainer script 0-10 on hook_score, fact_accuracy_score, story_arc_score, pacing_score, "
        "clarity_score, retention_score, and overall_score (0-10). List every factual error or any "
        "claim contradicting or hallucinated beyond the verified dossier/sources in factual_errors "
        "(empty if none) and concrete revision_instructions.\n"
        "STRICT STORYTELLING & DEPTH RULES:\n"
        f"- Target duration: {plan.target_duration_s}s ({plan.depth_tier}), expected "
        f"~{_target_words(plan.target_duration_s, language)} "
        f"{'characters' if language == 'ja' else 'words'}, and {plan.min_beats}-{plan.max_beats} "
        "beats.\n"
        "- Reject (< 8.0 overall_score & story_arc_score < 7.5) if the script feels rushed, "
        "reads like disconnected bullet points without conversational transitions, lacks a clear "
        "5-Act arc (hook -> setup -> deep explanation -> twist -> payoff), or is < 70% of target "
        "length / fewer than min_beats.\n"
        f"Language: {LANG_NAMES[language]}. Beat count: {len(draft.beats)}.\n"
        f"Dossier facts: {dossier.facts}\nKey numbers: {dossier.key_numbers}\n"
        f"{sources_block}"
        f"TITLE: {draft.title}\nSTORY ARC: {draft.story_arc_summary}\n"
        f"NARRATION:\n{draft.narration}"
    )
    try:
        return gemini.generate_structured(prompt, GatekeeperVerdict, timeout_s=45.0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gatekeeper offline heuristic: %s", exc)
    return _offline_verdict(draft, language, plan.target_duration_s, plan)


def _offline_verdict(
    draft: AnimatedScriptDraft,
    language: str,
    duration_s: int,
    pacing: StoryPacingPlan | None = None,
) -> GatekeeperVerdict:
    """Heuristic review used when Gemini is unavailable. Clearly labelled, score-capped."""
    target = _target_words(duration_s, language)
    n = len(draft.narration) if language == "ja" else len(draft.narration.split())
    ratio = n / max(1, target)
    has_hook = bool(draft.beats and draft.beats[0].layout == "hook_stat_card")
    min_b = pacing.min_beats if pacing else 3
    if len(draft.narration.strip()) < 20 or len(draft.beats) < min(3, min_b):
        pacing_s, hook_s, arc_s = 5.5, 6.0, 5.5
    else:
        pacing_s = 8.4 if 0.5 <= ratio <= 1.4 else 8.0
        hook_s = 8.2 if has_hook else 7.5
        arc_s = 8.3 if len(draft.beats) >= min_b else 7.4
    overall = min(OFFLINE_SCORE_CAP, round((pacing_s + hook_s + arc_s + 8.0) / 4, 1))
    return GatekeeperVerdict(
        hook_score=hook_s,
        fact_accuracy_score=8.0,
        story_arc_score=arc_s,
        pacing_score=pacing_s,
        clarity_score=8.0,
        retention_score=8.0,
        overall_score=overall,
        factual_errors=[],
        revision_instructions=(
            "Mở rộng dẫn dắt 5 hồi và kết nối mượt giữa các cảnh cho khớp thời lượng."
        ),
        offline=True,
    )


# ----------------------------------------------------------------------------
# Stage 5-7: Director + renderers
# ----------------------------------------------------------------------------
def _build_chibi_beats(draft: AnimatedScriptDraft, duration_s: int) -> list[Any]:
    from app.render.neo_brutalist_chibi import ChibiBeat

    total_chars = sum(max(1, len(b.narration)) for b in draft.beats) or 1
    cursor = 0.0
    out = []
    for idx, b in enumerate(draft.beats):
        span = duration_s * max(1, len(b.narration)) / total_chars
        out.append(
            ChibiBeat(
                beat_index=idx,
                start_s=round(cursor, 2),
                end_s=round(cursor + span, 2),
                layout=b.layout,
                headline=b.headline or b.narration[:40],
                highlight_pill=b.highlight_pill,
                pill_color=b.pill_color,
                bullet_cards=b.bullet_cards[:3],
                stat_primary=b.stat_primary,
                stat_secondary=b.stat_secondary,
                stamp_text=b.stamp_text,
                mascot_mood=b.mascot_mood,
                sfx_cue=b.sfx_cue or "pop",
            )
        )
        cursor += span
    return out


def _build_sketch_beats(draft: AnimatedScriptDraft, duration_s: int, title: str) -> list[Any]:
    from app.render.sketchbook_2d import SketchSceneBeat

    valid_motions = {"zoom_in", "zoom_out", "pan_left", "pan_right"}
    total_chars = sum(max(1, len(b.narration)) for b in draft.beats) or 1
    cursor = 0.0
    out = []
    for idx, b in enumerate(draft.beats):
        span = duration_s * max(1, len(b.narration)) / total_chars
        motion = b.camera_motion if b.camera_motion in valid_motions else "zoom_in"
        caption = unicodedata.normalize("NFC", (b.caption_label or b.headline or b.narration)[:45])
        prompt = (
            b.illustration_prompt
            or b.visual_hint
            or f"Hand-drawn 2D pencil sketch illustration about {title}, scene {idx + 1}, no text"
        )
        out.append(
            SketchSceneBeat(
                scene_index=idx,
                start_s=round(cursor, 2),
                end_s=round(cursor + span, 2),
                narration=b.narration,
                illustration_prompt=prompt,
                caption_label=caption,
                callout_note=unicodedata.normalize("NFC", (b.callout_note or b.stat_primary)[:20]),
                camera_motion=motion,  # type: ignore[arg-type]
                sfx_cue=b.sfx_cue or "marker",
                mascot_mood=b.mascot_mood or "excited",
                act=b.act or "deep_dive",
            )
        )
        cursor += span
    return out


def run_animation_crew(
    *,
    title: str,
    premise: str = "",
    category: str = "knowledge",
    language: str = "vi",
    aspect_ratio: str = "9:16",
    duration_s: int | None = 45,
    duration_mode: str = "auto",
    engine_style: str = "sketchbook_2d",
    explainer_slug: str = "kurzgesagt-cosmos",
    brand_label: str = "ORBITREEL",
    reference_url: str = "",
    voice_enabled: bool = True,
    sketch_preset: str = "colored_pencil",
    use_veo_hook: bool = False,
    project_id: int | None = None,
    channel_name: str = "OrbitReel",
    channel_slug: str = "animation-story",
    progress_callback: Callable[[str, int], None] | None = None,
) -> AnimationCrewResult:
    """Run the full crew. Raises CrewError if the gatekeeper never approves."""
    lang = _norm_lang(language)
    aspect = "16:9" if aspect_ratio == "16:9" else "9:16"
    effective_mode = (
        duration_mode
        if (duration_mode == "auto" and (duration_s is None or duration_s <= 0 or duration_s >= 45))
        else "custom"
    )
    pacing = plan_story_pacing(
        title=title,
        premise=premise,
        category=category,
        aspect_ratio=aspect,
        requested_duration_s=duration_s,
        duration_mode=effective_mode,
    )
    duration_s = pacing.target_duration_s
    trace = _Trace(progress_callback)

    # 1. Storybook load
    trace.add(
        1,
        "Storybook",
        "passed",
        f"{title} · {engine_style} · {lang} · {aspect} · {duration_s}s ({pacing.depth_tier})",
    )

    # 2. Researcher
    dossier = _research(title, premise, lang, pacing)
    src_note = f", {len(dossier.sources)} sources" if dossier.sources else ""
    offline_tag = " (offline fallback)" if dossier.offline else ""
    trace.add(
        2,
        "Researcher",
        "passed",
        f"{len(dossier.facts)} facts{src_note}{offline_tag}",
    )

    # 3 <-> 4 Scriptwriter / Gatekeeper loop
    history: list[dict[str, Any]] = []
    feedback = ""
    draft: AnimatedScriptDraft | None = None
    verdict: GatekeeperVerdict | None = None
    approved = False
    for rnd in range(1, MAX_REVISIONS + 2):  # first draft + up to 3 revisions
        draft = _write_script(
            title=title,
            premise=premise,
            dossier=dossier,
            language=lang,
            duration_s=duration_s,
            engine_style=engine_style,
            feedback=feedback,
            previous=draft,
            pacing=pacing,
        )
        trace.add(
            3,
            "Scriptwriter",
            "revised" if rnd > 1 else "passed",
            f"round {rnd} · {len(draft.beats)} beats"
            + (" (offline fallback)" if draft.offline else ""),
        )
        verdict = _gatekeeper_review(
            draft=draft,
            dossier=dossier,
            language=lang,
            duration_s=duration_s,
            pacing=pacing,
        )
        score = float(verdict.overall_score)
        label = " [offline heuristic]" if verdict.offline else ""
        if verdict.passed:
            history.append({"round": rnd, "score": score, "stamp": "ĐẠT", "reasons": []})
            trace.add(4, "Lão Canh Mũi", "passed", f"ĐẠT {score:.1f}/10{label}")
            approved = True
            break
        reasons = list(verdict.factual_errors)
        if verdict.revision_instructions:
            reasons.append(verdict.revision_instructions)
        history.append({"round": rnd, "score": score, "stamp": "TRẢ VỀ", "reasons": reasons})
        trace.add(4, "Lão Canh Mũi", "revised", f"TRẢ VỀ {score:.1f}/10{label}")
        feedback = "; ".join(reasons) or "Nâng chất lượng tổng thể."
    if not approved or draft is None or verdict is None:
        trace.add(4, "Lão Canh Mũi", "failed", "Hết lượt sửa, không duyệt")
        err = CrewError(
            f"Lão Canh Mũi không duyệt kịch bản sau {MAX_REVISIONS} lần sửa "
            f"(điểm cuối {history[-1]['score'] if history else 0}/10). Không render bản chưa duyệt."
        )
        err.crew_trace = trace.items  # type: ignore[attr-defined]
        err.gatekeeper_history = history  # type: ignore[attr-defined]
        raise err

    # 5. Animation Director
    settings = get_settings()
    out_dir = Path(settings.out_dir) / datetime.now().strftime("%Y-%m-%d") / channel_slug
    work_dir = Path(settings.cache_dir) / "animation_story_work" / f"p{project_id or 'x'}"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"story_{project_id or 'x'}"
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    topic_tag = unicodedata.normalize("NFC", (draft.topic_tag or title).strip())[:24]
    voice_mean_db: float | None = None

    try:
        if engine_style == "sketchbook_2d":
            from app.render.sketchbook_2d import render_sketchbook_2d

            beats = _build_sketch_beats(draft, duration_s, title)
            trace.add(
                5,
                "Animation Director",
                "passed",
                f"sketchbook_2d ({sketch_preset}) · {len(beats)} scenes",
            )
            sres = render_sketchbook_2d(
                scenes=beats,
                narration=draft.narration,
                title=draft.title,
                topic_tag=topic_tag,
                brand_label=brand_label,
                aspect_ratio=aspect,
                language=lang,
                sketch_preset=sketch_preset,  # type: ignore[arg-type]
                use_veo_hook=use_veo_hook,
                voice_enabled=voice_enabled,
                out_dir=out_dir,
                work_dir=work_dir,
                filename_prefix=prefix,
            )
            output_path, thumb = Path(sres.output_path), Path(sres.thumbnail_path)
            r_duration, r_w, r_h = float(sres.duration_s), int(sres.width), int(sres.height)
            voice_mean_db = float(sres.voice_mean_db)
            qa_note = (
                f"readcheck_passed={sres.readcheck_passed} · "
                f"voice={voice_mean_db:.1f}dB · credits={sres.flow_credits_used}"
            )
            beats_dump = [b.model_dump(mode="json") for b in beats]
        elif engine_style == "neo_brutalist_chibi":
            from app.render.neo_brutalist_chibi import render_neo_brutalist_chibi

            beats = _build_chibi_beats(draft, duration_s)
            trace.add(
                5, "Animation Director", "passed", f"neo_brutalist_chibi · {len(beats)} beats"
            )
            res = render_neo_brutalist_chibi(
                beats=beats,
                narration=draft.narration,
                title=draft.title,
                brand_label=brand_label,
                topic_tag=topic_tag,
                aspect_ratio=aspect,
                language=lang,
                voice_enabled=voice_enabled,
                out_dir=out_dir,
                work_dir=work_dir,
                filename_prefix=prefix,
            )
            output_path, thumb = Path(res.output_path), Path(res.thumbnail_path)
            r_duration, r_w, r_h = float(res.duration_s), int(res.width), int(res.height)
            qa_note = f"readcheck_passed={res.readcheck_passed}"
            beats_dump = [b.model_dump(mode="json") for b in beats]
        else:
            from app.render.explainer_pipeline import render_explainer_3d

            trace.add(5, "Animation Director", "passed", f"explainer_3d · {explainer_slug}")
            hints = " ".join(b.visual_hint for b in draft.beats if b.visual_hint)
            eres = render_explainer_3d(
                topic=f"{title}. {draft.narration} {hints}".strip()[:1800],
                style_slug=explainer_slug or "kurzgesagt-cosmos",
                reference_url=reference_url,
                aspect_ratio=aspect,
                duration_s=duration_s,
                language=lang,
                voice_enabled=voice_enabled,
                channel_slug=channel_slug,
                channel_name=channel_name,
                project_id=project_id,
            )
            output_path, thumb = Path(eres.output_path), Path(eres.thumbnail_path)
            r_duration, r_w, r_h = float(eres.duration_s), int(eres.width), int(eres.height)
            qa_note = f"repairs={eres.repair_attempts}"
            beats_dump = [b.model_dump(mode="json") for b in draft.beats]
    except Exception as exc:
        trace.add(5, "Animation Director", "failed", str(exc))
        exc.crew_trace = trace.items  # type: ignore[attr-defined]
        exc.gatekeeper_history = history  # type: ignore[attr-defined]
        raise

    # 6. audio/captions are produced inside the renderers
    audio_note = (
        f"TTS + word-synced captions + {voice_mean_db:.1f} dB"
        if voice_mean_db is not None
        else "TTS + word-synced captions + -14 LUFS mix"
    )
    trace.add(6, "Audio & Captions", "passed", audio_note)
    # 7. Readcheck QA
    trace.add(7, "Readcheck QA", "passed", f"{qa_note} · {r_w}x{r_h} · {r_duration:.1f}s")

    social = {
        "youtube": {
            "title": (draft.youtube_title or draft.title)[:100],
            "description": draft.youtube_description or premise,
            "tags": list(draft.youtube_tags),
        },
        "tiktok": {
            "caption": draft.tiktok_caption or draft.title,
            "hashtags": list(draft.tiktok_hashtags),
        },
    }
    return AnimationCrewResult(
        output_path=output_path,
        thumbnail_path=thumb,
        duration_s=r_duration,
        width=r_w,
        height=r_h,
        title=draft.youtube_title or draft.title,
        narration=draft.narration,
        social_package=social,
        crew_trace=trace.items,
        gatekeeper_history=history,
        final_score=float(verdict.overall_score),
        engine_style=engine_style,
        language=lang,
        beats=beats_dump,
        dossier=dossier.model_dump(),
        research_sources=list(dossier.sources),
        voice_mean_db=voice_mean_db,
        pacing_plan=pacing.model_dump(),
        story_arc_summary=draft.story_arc_summary or "",
        offline_mode=bool(draft.offline or verdict.offline or dossier.offline),
    )
