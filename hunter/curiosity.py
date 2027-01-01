"""5W1H curiosity angle transformer & 4-beat script generator (Gemini + offline fallback)."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

from hunter.schema import RawSignal

logger = logging.getLogger(__name__)

VALID_ANGLE_TYPES = ("why", "where", "how", "what_if", "weird_fact")
REQUIRED_BEAT_IDS = ("hook", "mystery", "twist", "payoff")

_GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
)


def _detect_angle_type(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("what if", "what happens if", "without ")):
        return "what_if"
    if any(k in lower for k in ("why ", "reason ", "because ", "causes ")):
        return "why"
    if any(k in lower for k in ("where ", "deepest", "ocean", "inside ", "hidden place")):
        return "where"
    if any(k in lower for k in ("how ", "works", "mechanism", "process", "escapes")):
        return "how"
    return "weird_fact"


def _build_curiosity_question(title: str, angle_type: str) -> str:
    clean = re.sub(r"\s+", " ", title).strip().rstrip(".")
    if not clean:
        return "Why does this hidden physical phenomenon happen?"
    if clean.endswith("?"):
        return clean
    if angle_type == "why":
        return f"Why does this actually happen: {clean}?"
    if angle_type == "where":
        return f"Where does this strange phenomenon hide: {clean}?"
    if angle_type == "how":
        return f"How does this actually work: {clean}?"
    if angle_type == "what_if":
        return f"What happens if {clean[0].lower() + clean[1:]}?"
    return f"Wait—is it really true that {clean[0].lower() + clean[1:]}?"


def _deterministic_5w1h(signal: RawSignal) -> dict[str, Any]:
    combined = f"{signal.title} {signal.summary}".strip()
    angle_type = _detect_angle_type(combined)
    question = _build_curiosity_question(signal.title, angle_type)
    summary_snippet = (signal.summary or signal.title).strip()[:160]

    hook_concept = f"0-2s pattern interrupt: {question}"
    escalation_arc = (
        f"Peel back the {angle_type.replace('_', ' ')} mechanism behind '{signal.title}' "
        "from surface intuition to counter-intuitive physics."
    )
    climax_payoff = (
        f"Reveal the decisive twist behind {signal.title} with a crisp 3D/kinetic visual payoff."
    )

    script_beats = [
        {
            "id": "hook",
            "title": "2s Curiosity Hook",
            "narration": question,
            "visual": f"High-contrast 3D/kinetic close-up illustrating: {signal.title}",
            "duration_s": 3.0,
        },
        {
            "id": "mystery",
            "title": "The Hidden Setup",
            "narration": f"At first glance it looks simple, yet {summary_snippet}",
            "visual": "Slow-motion cross-section or trajectory zoom revealing internal forces",
            "duration_s": 6.0,
        },
        {
            "id": "twist",
            "title": "Counter-Intuitive Twist",
            "narration": (
                "Here is the part most people miss: the boundary condition flips the outcome."
            ),
            "visual": "Split-screen comparison or escalating particle/geometry simulation",
            "duration_s": 6.0,
        },
        {
            "id": "payoff",
            "title": "Visual Climax & Takeaway",
            "narration": (
                f"Once you see the {angle_type.replace('_', ' ')} rule, the whole system clicks."
            ),
            "visual": "Full-frame climax reveal with clean loopable end state",
            "duration_s": 5.0,
        },
    ]

    return {
        "curiosity_question": question,
        "angle_type": angle_type,
        "hook_concept": hook_concept,
        "escalation_arc": escalation_arc,
        "climax_payoff": climax_payoff,
        "script_beats": script_beats,
    }


def _validate_llm_payload(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    question = str(payload.get("curiosity_question", "")).strip()
    angle_type = str(payload.get("angle_type", "")).strip()
    hook_concept = str(payload.get("hook_concept", "")).strip()
    escalation_arc = str(payload.get("escalation_arc", "")).strip()
    climax_payoff = str(payload.get("climax_payoff", "")).strip()
    beats = payload.get("script_beats")

    if not (question and hook_concept and escalation_arc and climax_payoff):
        return None
    if angle_type not in VALID_ANGLE_TYPES:
        return None
    if not isinstance(beats, list) or len(beats) != 4:
        return None

    normalized_beats: list[dict[str, Any]] = []
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            return None
        expected_id = REQUIRED_BEAT_IDS[idx]
        beat_id = str(beat.get("id", expected_id)).strip() or expected_id
        if beat_id != expected_id:
            return None
        title = str(beat.get("title", "")).strip()
        narration = str(beat.get("narration", "")).strip()
        visual = str(beat.get("visual", "")).strip()
        try:
            duration_s = float(beat.get("duration_s", 0))
        except (TypeError, ValueError):
            return None
        if not (title and narration and visual and duration_s > 0):
            return None
        normalized_beats.append(
            {
                "id": beat_id,
                "title": title,
                "narration": narration,
                "visual": visual,
                "duration_s": duration_s,
            }
        )

    return {
        "curiosity_question": question,
        "angle_type": angle_type,
        "hook_concept": hook_concept,
        "escalation_arc": escalation_arc,
        "climax_payoff": climax_payoff,
        "script_beats": normalized_beats,
    }


def _call_gemini_5w1h(signal: RawSignal, api_key: str) -> dict[str, Any] | None:
    prompt = (
        "Transform this topic into a 5W1H curiosity-gap short video angle and 4-beat script.\n"
        f"Title: {signal.title}\n"
        f"Summary: {signal.summary}\n"
        f"Tags: {', '.join(signal.tags)}\n\n"
        "Return strict JSON with keys:\n"
        "- curiosity_question (string ending in '?')\n"
        "- angle_type (one of: why, where, how, what_if, weird_fact)\n"
        "- hook_concept (string)\n"
        "- escalation_arc (string)\n"
        "- climax_payoff (string)\n"
        "- script_beats (array of exactly 4 objects with id in "
        "['hook','mystery','twist','payoff'], title, narration, visual, duration_s)\n"
    )
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            _GEMINI_ENDPOINT,
            params={"key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
        )
        resp.raise_for_status()
        data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        return None
    parts = candidates[0].get("content", {}).get("parts") or []
    if not parts:
        return None
    raw_text = str(parts[0].get("text", "")).strip()
    if not raw_text:
        return None
    parsed = json.loads(raw_text)
    return _validate_llm_payload(parsed)


def generate_5w1h_angle(signal: RawSignal, *, use_llm: bool = True) -> dict[str, Any]:
    """Generate a 5W1H curiosity angle and 4-beat script, failing closed to deterministic mode."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if use_llm and api_key:
        try:
            llm_result = _call_gemini_5w1h(signal, api_key)
            if llm_result is not None:
                return llm_result
        except Exception as exc:  # noqa: BLE001 - fail-closed to deterministic fallback
            logger.warning("Gemini 5W1H call failed, falling back to deterministic mode: %s", exc)

    return _deterministic_5w1h(signal)
