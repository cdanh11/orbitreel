"""LLM + deterministic scene visual director for animated explainer scenes."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from app.ai.gemini import collect_api_keys, generate_structured

logger = logging.getLogger(__name__)

VALID_ARCHETYPES: tuple[str, ...] = (
    "dramatic_scale_compare",
    "anatomy_xray_callout",
    "physics_fulcrum_balance",
    "energy_tradeoff_bars",
    "pack_action_diagram",
    "timeline_evolution",
    "split_myth_vs_fact",
    "micro_zoom_lens",
    "world_map_radar",
    "step_process_pipeline",
    "kinetic_stat_spotlight",
    "epic_payoff_horizon",
)

VALID_PALETTES: tuple[str, ...] = (
    "sunset_amber",
    "blueprint_cyan",
    "cosmos_indigo",
    "emerald_forest",
    "crimson_alert",
    "warm_parchment",
    "deep_ocean",
    "royal_violet",
)

VALID_ICONS: tuple[str, ...] = (
    "trex",
    "skull",
    "brain",
    "gear",
    "wave",
    "rocket",
    "globe",
    "dna",
    "prism",
    "train",
    "castle",
    "bolt",
)

_NUMBER_UNIT_RE = re.compile(
    r"(\d[\d,\.]*)\s*(%|percent|kg|g|mg|tons?|tonnes?|km/h|mph|m/s|km|cm|mm|m|ft|"
    r"yrs?|years?|million|billion|thousand|x|°c|°f|psi|n|kw|mw|gw|w|hz|khz|ghz|"
    r"hours?|hrs?|min|sec|s)?\b",
    re.IGNORECASE,
)


class SceneVisualSpec(BaseModel):
    """Structured visual direction spec for a single cartoon/explainer scene."""

    scene_index: int
    visual_archetype: str
    palette_mood: str
    subject_icon: str
    hero_title: str = ""
    left_label: str = ""
    left_value: str = ""
    right_label: str = ""
    right_value: str = ""
    callout_items: list[str] = Field(default_factory=list)
    stat_number: str = ""
    stat_unit: str = ""
    timeline_steps: list[str] = Field(default_factory=list)
    myth_text: str = ""
    fact_text: str = ""


class _BatchedSceneVisuals(BaseModel):
    scenes: list[SceneVisualSpec] = Field(default_factory=list)


def _scene_field(scene: Any, name: str, default: Any = "") -> Any:
    if isinstance(scene, dict):
        return scene.get(name, default)
    return getattr(scene, name, default)


def _has_gemini_key() -> bool:
    if collect_api_keys():
        return True
    return bool(
        os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("GEMINI_API_KEYS", "").strip()
    )


def _clean_phrase(text: str, max_words: int = 5, max_chars: int = 44) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip()).strip(" .,:;!?\"'")
    if not cleaned or cleaned.lower() == "paradox":
        return ""
    words = cleaned.split()
    if len(words) > max_words:
        cleaned = " ".join(words[:max_words])
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rsplit(" ", 1)[0].strip() or cleaned[:max_chars]
    return cleaned


def _split_clauses(narration: str) -> list[str]:
    raw_parts = re.split(r"[.!?;:—–]+|,\s+", narration or "")
    parts = [_clean_phrase(p, max_words=6, max_chars=48) for p in raw_parts]
    return [p for p in parts if p]


def _extract_numbers(text: str) -> list[tuple[str, str]]:
    matches: list[tuple[str, str]] = []
    for num, unit in _NUMBER_UNIT_RE.findall(text or ""):
        clean_num = num.strip().rstrip(".")
        if not clean_num:
            continue
        clean_unit = (unit or "").strip()
        matches.append((clean_num, clean_unit))
    return matches


def _infer_icon(text: str) -> str:
    lower = text.lower()
    keyword_map: tuple[tuple[str, tuple[str, ...]], ...] = (
        (
            "trex",
            (
                "t-rex",
                "trex",
                "tyrannosaur",
                "dinosaur",
                "dino",
                "raptor",
                "jurassic",
                "cretaceous",
            ),
        ),
        ("skull", ("skull", "bone", "skeleton", "jaw", "fossil", "bite", "teeth", "extinct")),
        (
            "brain",
            ("brain", "neuron", "mind", "memory", "cognitive", "think", "smart", "psychology"),
        ),
        ("rocket", ("rocket", "space", "orbit", "mars", "moon", "launch", "thrust", "jet", "mach")),
        (
            "dna",
            ("dna", "gene", "cell", "bacteria", "virus", "genome", "micro", "evolution", "protein"),
        ),
        (
            "gear",
            ("gear", "engine", "machine", "lever", "fulcrum", "torque", "pulley", "robot", "clock"),
        ),
        (
            "wave",
            ("wave", "ocean", "sound", "frequency", "tsunami", "tide", "vibration", "acoustic"),
        ),
        (
            "globe",
            ("earth", "world", "planet", "continent", "global", "map", "climate", "migration"),
        ),
        ("prism", ("light", "prism", "laser", "spectrum", "optics", "photon", "lens", "mirror")),
        ("train", ("train", "rail", "locomotive", "track", "steam", "subway")),
        ("castle", ("castle", "empire", "medieval", "ancient", "fortress", "king", "pyramid")),
        ("bolt", ("energy", "electric", "lightning", "power", "watt", "volt", "battery", "plasma")),
    )
    for icon, keywords in keyword_map:
        if any(kw in lower for kw in keywords):
            return icon
    return "bolt"


def _infer_archetype(act: str, text: str, index: int) -> str:
    lower = text.lower()
    act_lower = act.lower()

    if any(kw in act_lower for kw in ("payoff", "outro", "conclusion", "finale")):
        return "epic_payoff_horizon"
    if any(
        kw in lower for kw in ("myth", "misconception", "actually", "truth is", "not true", "wrong")
    ):
        return "split_myth_vs_fact"
    if any(
        kw in lower
        for kw in ("skull", "bone", "muscle", "anatomy", "inside", "organ", "xray", "x-ray")
    ):
        return "anatomy_xray_callout"
    if any(
        kw in lower
        for kw in ("fulcrum", "balance", "lever", "torque", "gravity", "center of mass", "weight")
    ):
        return "physics_fulcrum_balance"
    if any(
        kw in lower
        for kw in ("energy", "calorie", "burn", "fuel", "tradeoff", "trade-off", "watt", "cost")
    ):
        return "energy_tradeoff_bars"
    if any(
        kw in lower for kw in ("pack", "hunt", "team", "flock", "swarm", "coordinate", "together")
    ):
        return "pack_action_diagram"
    if any(
        kw in lower
        for kw in ("million years", "century", "era", "timeline", "evolved", "ago", "history")
    ):
        return "timeline_evolution"
    if any(
        kw in lower for kw in ("micro", "cell", "atom", "nanometer", "zoom", "tiny", "microscope")
    ):
        return "micro_zoom_lens"
    if any(
        kw in lower
        for kw in ("world", "continent", "radar", "region", "global", "across the", "map")
    ):
        return "world_map_radar"
    if any(
        kw in lower for kw in ("step", "stage", "process", "first", "then", "finally", "mechanism")
    ):
        return "step_process_pipeline"
    if any(
        kw in lower
        for kw in ("bigger", "larger", "smaller", "versus", " vs ", "compared", "times", "scale")
    ):
        return "dramatic_scale_compare"
    if _extract_numbers(text):
        return "kinetic_stat_spotlight"
    if any(kw in act_lower for kw in ("hook", "intro")):
        return "dramatic_scale_compare"
    return VALID_ARCHETYPES[index % len(VALID_ARCHETYPES)]


def _infer_palette(act: str, text: str, index: int) -> str:
    lower = text.lower()
    if any(
        kw in lower
        for kw in ("danger", "bite", "predator", "blood", "fire", "warning", "alert", "kill")
    ):
        return "crimson_alert"
    if any(
        kw in lower
        for kw in ("lever", "gear", "physics", "blueprint", "formula", "diagram", "engineering")
    ):
        return "blueprint_cyan"
    if any(
        kw in lower for kw in ("space", "star", "cosmos", "universe", "quantum", "night", "orbit")
    ):
        return "cosmos_indigo"
    if any(
        kw in lower for kw in ("forest", "jungle", "plant", "dna", "evolution", "ecology", "leaf")
    ):
        return "emerald_forest"
    if any(kw in lower for kw in ("ocean", "sea", "deep", "whale", "water", "tide", "marine")):
        return "deep_ocean"
    if any(
        kw in lower
        for kw in ("ancient", "fossil", "history", "museum", "parchment", "bone", "sand")
    ):
        return "warm_parchment"
    if any(kw in lower for kw in ("brain", "mind", "mystery", "secret", "prism", "illusion")):
        return "royal_violet"
    if "payoff" in act.lower() or "outro" in act.lower():
        return "sunset_amber"
    return VALID_PALETTES[index % len(VALID_PALETTES)]


def _fallback_spec_for_scene(scene: Any, idx: int, title: str) -> SceneVisualSpec:
    scene_index = int(_scene_field(scene, "scene_index", idx))
    act = str(_scene_field(scene, "act", "deep_dive") or "deep_dive")
    narration = str(_scene_field(scene, "narration", "") or "")
    caption_label = str(_scene_field(scene, "caption_label", "") or "")
    callout_note = str(_scene_field(scene, "callout_note", "") or "")

    combined = f"{title} {act} {caption_label} {callout_note} {narration}".strip()
    clauses = _split_clauses(narration)
    numbers = _extract_numbers(f"{callout_note} {narration}")

    hero_title = (
        _clean_phrase(caption_label, max_words=5, max_chars=36)
        or (clauses[0] if clauses else "")
        or _clean_phrase(title, max_words=5, max_chars=36)
        or f"Scene {scene_index + 1}"
    )

    if numbers:
        stat_number, stat_unit = numbers[0]
        if not stat_unit:
            stat_unit = _clean_phrase(callout_note, max_words=2, max_chars=18) or "key metric"
    else:
        stat_number = str(scene_index + 1)
        stat_unit = _clean_phrase(callout_note, max_words=2, max_chars=18) or "key insight"

    callout_items: list[str] = []
    if _clean_phrase(callout_note, max_words=4, max_chars=32):
        callout_items.append(_clean_phrase(callout_note, max_words=4, max_chars=32))
    for clause in clauses:
        if clause not in callout_items:
            callout_items.append(clause)
        if len(callout_items) >= 3:
            break
    while len(callout_items) < 3:
        callout_items.append(f"{hero_title} #{len(callout_items) + 1}")

    left_label = clauses[0] if len(clauses) >= 1 else hero_title
    right_label = (
        clauses[1] if len(clauses) >= 2 else (clauses[0] if clauses else f"{hero_title} detail")
    )
    left_value = (
        f"{numbers[0][0]} {numbers[0][1]}".strip()
        if len(numbers) >= 1
        else (_clean_phrase(callout_note, max_words=3, max_chars=20) or "Baseline")
    )
    right_value = (
        f"{numbers[1][0]} {numbers[1][1]}".strip()
        if len(numbers) >= 2
        else f"{stat_number} {stat_unit}".strip()
    )

    timeline_steps = list(clauses[:4])
    if len(timeline_steps) < 3:
        defaults = [
            _clean_phrase(hero_title, max_words=4, max_chars=30) or f"Stage {scene_index + 1}A",
            _clean_phrase(callout_note, max_words=4, max_chars=30) or "Core Mechanism",
            _clean_phrase(right_label, max_words=4, max_chars=30) or "Measured Outcome",
        ]
        for item in defaults:
            if item and item not in timeline_steps:
                timeline_steps.append(item)
            if len(timeline_steps) >= 3:
                break

    myth_text = clauses[0] if clauses else f"Initial view of {hero_title}"
    fact_text = clauses[1] if len(clauses) >= 2 else f"Evidence: {stat_number} {stat_unit}".strip()

    return SceneVisualSpec(
        scene_index=scene_index,
        visual_archetype=_infer_archetype(act, combined, idx),
        palette_mood=_infer_palette(act, combined, idx),
        subject_icon=_infer_icon(combined),
        hero_title=hero_title,
        left_label=left_label,
        left_value=left_value,
        right_label=right_label,
        right_value=right_value,
        callout_items=callout_items[:3],
        stat_number=stat_number,
        stat_unit=stat_unit,
        timeline_steps=timeline_steps[:4],
        myth_text=myth_text,
        fact_text=fact_text,
    )


def _normalize_spec(
    raw: SceneVisualSpec | None,
    fallback: SceneVisualSpec,
) -> SceneVisualSpec:
    if raw is None:
        return fallback

    archetype = (
        raw.visual_archetype
        if raw.visual_archetype in VALID_ARCHETYPES
        else fallback.visual_archetype
    )
    palette = raw.palette_mood if raw.palette_mood in VALID_PALETTES else fallback.palette_mood
    icon = raw.subject_icon if raw.subject_icon in VALID_ICONS else fallback.subject_icon

    hero_title = _clean_phrase(raw.hero_title, max_words=6, max_chars=44) or fallback.hero_title
    left_label = _clean_phrase(raw.left_label, max_words=5, max_chars=36) or fallback.left_label
    left_value = _clean_phrase(raw.left_value, max_words=4, max_chars=24) or fallback.left_value
    right_label = _clean_phrase(raw.right_label, max_words=5, max_chars=36) or fallback.right_label
    right_value = _clean_phrase(raw.right_value, max_words=4, max_chars=24) or fallback.right_value
    stat_number = _clean_phrase(raw.stat_number, max_words=3, max_chars=18) or fallback.stat_number
    stat_unit = _clean_phrase(raw.stat_unit, max_words=3, max_chars=24) or fallback.stat_unit
    myth_text = _clean_phrase(raw.myth_text, max_words=7, max_chars=54) or fallback.myth_text
    fact_text = _clean_phrase(raw.fact_text, max_words=7, max_chars=54) or fallback.fact_text

    callout_items = [
        c for c in (_clean_phrase(x, max_words=5, max_chars=36) for x in raw.callout_items) if c
    ] or fallback.callout_items
    timeline_steps = [
        s for s in (_clean_phrase(x, max_words=5, max_chars=36) for x in raw.timeline_steps) if s
    ] or fallback.timeline_steps

    return SceneVisualSpec(
        scene_index=fallback.scene_index,
        visual_archetype=archetype,
        palette_mood=palette,
        subject_icon=icon,
        hero_title=hero_title,
        left_label=left_label,
        left_value=left_value,
        right_label=right_label,
        right_value=right_value,
        callout_items=callout_items[:4],
        stat_number=stat_number,
        stat_unit=stat_unit,
        timeline_steps=timeline_steps[:5],
        myth_text=myth_text,
        fact_text=fact_text,
    )


def _enforce_diversity(specs: list[SceneVisualSpec]) -> list[SceneVisualSpec]:
    if not specs:
        return specs

    # 1. Guarantee at least min(len(specs), 5) distinct archetypes when len(specs) >= 4.
    target_distinct = min(len(specs), 5) if len(specs) >= 4 else len(specs)
    used_archetypes = {s.visual_archetype for s in specs}
    if len(used_archetypes) < target_distinct:
        unused = [a for a in VALID_ARCHETYPES if a not in used_archetypes]
        counts: dict[str, int] = {}
        for s in specs:
            counts[s.visual_archetype] = counts.get(s.visual_archetype, 0) + 1

        for idx in range(len(specs)):
            if len(used_archetypes) >= target_distinct or not unused:
                break
            cur = specs[idx].visual_archetype
            if counts.get(cur, 0) > 1:
                prev_a = specs[idx - 1].visual_archetype if idx > 0 else None
                next_a = specs[idx + 1].visual_archetype if idx + 1 < len(specs) else None
                pick = next((a for a in unused if a != prev_a and a != next_a), unused[0])
                unused.remove(pick)
                counts[cur] -= 1
                counts[pick] = counts.get(pick, 0) + 1
                used_archetypes.add(pick)
                specs[idx] = specs[idx].model_copy(update={"visual_archetype": pick})

    # 2. Guarantee NO two consecutive scenes share the same visual_archetype or palette_mood.
    for idx in range(1, len(specs)):
        prev_a = specs[idx - 1].visual_archetype
        next_a = specs[idx + 1].visual_archetype if idx + 1 < len(specs) else None
        if specs[idx].visual_archetype == prev_a:
            candidates = [a for a in VALID_ARCHETYPES if a != prev_a and a != next_a]
            if not candidates:
                candidates = [a for a in VALID_ARCHETYPES if a != prev_a]
            used_set = {s.visual_archetype for s in specs}
            preferred = next((a for a in candidates if a not in used_set), candidates[0])
            specs[idx] = specs[idx].model_copy(update={"visual_archetype": preferred})

        prev_p = specs[idx - 1].palette_mood
        next_p = specs[idx + 1].palette_mood if idx + 1 < len(specs) else None
        if specs[idx].palette_mood == prev_p:
            p_candidates = [p for p in VALID_PALETTES if p != prev_p and p != next_p]
            if not p_candidates:
                p_candidates = [p for p in VALID_PALETTES if p != prev_p]
            specs[idx] = specs[idx].model_copy(
                update={"palette_mood": p_candidates[idx % len(p_candidates)]}
            )

    return specs


def direct_scene_visuals(
    scenes: list[Any],
    *,
    title: str,
    language: str = "en",
) -> list[dict[str, Any]]:
    """Assign a diverse, narration-grounded SceneVisualSpec dict to each scene beat."""
    if not scenes:
        return []

    fallbacks = [_fallback_spec_for_scene(scene, idx, title) for idx, scene in enumerate(scenes)]
    raw_by_index: dict[int, SceneVisualSpec] = {}

    if _has_gemini_key():
        scene_lines = []
        for idx, scene in enumerate(scenes):
            scene_index = int(_scene_field(scene, "scene_index", idx))
            act = str(_scene_field(scene, "act", "deep_dive") or "deep_dive")
            caption_label = str(_scene_field(scene, "caption_label", "") or "")
            callout_note = str(_scene_field(scene, "callout_note", "") or "")
            narration = str(_scene_field(scene, "narration", "") or "")
            scene_lines.append(
                f"- scene_index={scene_index} | act={act} | caption={caption_label} "
                f"| note={callout_note} | narration={narration}"
            )

        prompt = (
            "You are an animation visual director designing distinct infographic/cartoon "
            f"visual specs for a video titled '{title}' (language={language}).\n"
            f"Choose visual_archetype ONLY from: {', '.join(VALID_ARCHETYPES)}.\n"
            f"Choose palette_mood ONLY from: {', '.join(VALID_PALETTES)}.\n"
            f"Choose subject_icon ONLY from: {', '.join(VALID_ICONS)}.\n"
            "Rules:\n"
            "1. Never repeat visual_archetype or palette_mood on consecutive scenes.\n"
            "2. Use concrete short labels, real numbers/units, and steps extracted from "
            "each beat's narration.\n"
            "3. Never use generic placeholders like 'Paradox' or empty strings.\n\n"
            "Scenes:\n" + "\n".join(scene_lines)
        )
        try:
            batched = generate_structured(prompt, _BatchedSceneVisuals, timeout_s=25.0)
            for item in batched.scenes:
                raw_by_index[item.scene_index] = item
        except Exception as exc:
            logger.warning("Gemini scene director failed, using deterministic fallback: %s", exc)

    normalized = [_normalize_spec(raw_by_index.get(fb.scene_index), fb) for fb in fallbacks]
    diversified = _enforce_diversity(normalized)
    return [spec.model_dump() for spec in diversified]
