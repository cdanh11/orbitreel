"""4-layer Research & Brand-Safety Brain for OrbitReel ('Simulation Experiments with a Question')."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CreativeFingerprint, CreativeIdea

CHANNEL_PROMISE = "Simulation Experiments with a Question"

ALLOWED_PILLARS: tuple[str, ...] = (
    "probability_visual",
    "algorithm_race",
    "what_if_physics",
)

FIVE_BEAT_CONTRACT: tuple[str, ...] = (
    "question",
    "guess_prompt",
    "simulation_spec",
    "result_summary",
    "explanation",
)

CHANNEL_CADENCE_LOCK: dict[str, dict[str, Any]] = {
    "JP": {
        "role": "primary",
        "language": "ja",
        "shorts_per_week": 3,
        "longform_per_week": 1,
        "longform_duration_min_s": 300,
        "longform_duration_max_s": 480,
        "escalating_longform": True,
    },
    "US": {
        "role": "secondary",
        "language": "en",
        "shorts_per_week": 1,
        "longform_per_week": 0,
        "hook_start_s": 0.0,
        "native_hook_required": True,
    },
}

_BLOCKED_CATEGORY_PATTERNS: dict[str, tuple[str, ...]] = {
    "political": (
        "election",
        "politician",
        "parliament",
        "congress",
        "senate",
        "president",
        "prime minister",
        "vote for",
        "political party",
        "protest",
        "riot",
        "bầu cử",
        "chính trị",
        "đảng",
    ),
    "violent": (
        "murder",
        "gore",
        "bloodbath",
        "kill someone",
        "weapon",
        "gunshot",
        "bombing",
        "torture",
        "suicide",
        "self-harm",
        "assassination",
        "giết người",
        "bạo lực",
        "tự tử",
    ),
    "shock": (
        "nsfw",
        "18+",
        "xxx",
        "graphic footage",
        "disturbing",
        "shocking death",
        "gore video",
    ),
    "copyright_ip": (
        "disney",
        "marvel",
        "pokemon",
        "pokémon",
        "nintendo",
        "super mario",
        "harry potter",
        "star wars",
        "minecraft",
        "roblox",
        "avengers",
        "spider-man",
        "batman",
    ),
    "misleading_title": (
        "100% guaranteed",
        "doctors hate",
        "they don't want you to know",
        "secret they hide",
        "you won't believe",
        "gone wrong",
        "real life magic",
        "free money",
        "free bitcoin",
        "xổ số",
        "lô đề",
        "soi cầu",
    ),
}


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _tokenize(text: str) -> set[str]:
    return {tok for tok in _normalize_text(text).split() if len(tok) >= 2}


def _similarity_score(a: str, b: str) -> float:
    na = _normalize_text(a)
    nb = _normalize_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    ta, tb = _tokenize(na), _tokenize(nb)
    jaccard = (len(ta & tb) / len(ta | tb)) if (ta and tb) else 0.0
    return round(max(seq_ratio, jaccard), 4)


# ---------------------------------------------------------------------------
# Layer 1: Grounded Ideas
# ---------------------------------------------------------------------------

def validate_sources(sources: list[Any], min_sources: int = 2) -> tuple[bool, list[str]]:
    """Enforce >= 2 valid source citations for every scientific/factual claim."""
    errors: list[str] = []
    if not isinstance(sources, list):
        return False, ["sources_json must be a list of source citations"]

    valid_count = 0
    for item in sources:
        if isinstance(item, str) and item.strip():
            valid_count += 1
        elif isinstance(item, dict):
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or item.get("source") or "").strip()
            if url or title:
                valid_count += 1

    if valid_count < min_sources:
        errors.append(
            f"At least {min_sources} valid source citations are required (got {valid_count})"
        )
    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Layer 2: Pillar & Channel Lock
# ---------------------------------------------------------------------------

def get_channel_lock_profile(market_region: str) -> dict[str, Any]:
    """Return OrbitReel's locked cadence & format contract for JP/US markets."""
    region = (market_region or "JP").strip().upper()
    if region in CHANNEL_CADENCE_LOCK:
        return {"market_region": region, "promise": CHANNEL_PROMISE, **CHANNEL_CADENCE_LOCK[region]}
    return {
        "market_region": region,
        "promise": CHANNEL_PROMISE,
        "role": "experimental",
        "shorts_per_week": 1,
        "longform_per_week": 0,
    }


def validate_five_beat_contract(
    beats: dict[str, Any],
    *,
    market_region: str = "JP",
) -> tuple[bool, list[str]]:
    """Validate the 5-beat contract (question, guess_prompt, simulation_spec, result_summary, explanation)."""
    errors: list[str] = []
    if not isinstance(beats, dict):
        return False, ["5-beat contract must be an object"]

    for key in FIVE_BEAT_CONTRACT:
        val = beats.get(key)
        if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, dict) and not val):
            errors.append(f"Missing required 5-beat field: {key}")

    region = (market_region or "").strip().upper()
    if region == "US":
        hook_start = beats.get("hook_start_s", 0.0)
        try:
            if float(hook_start) > 0.0:
                errors.append("US secondary channel requires native EN hook starting at 0.0s")
        except (TypeError, ValueError):
            errors.append("Invalid hook_start_s value")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Layer 3: Anti-Repetition
# ---------------------------------------------------------------------------

def check_similarity_against_recent(
    session: Session,
    channel_id: int,
    title: str,
    hook: str,
    mode: str,
    limit: int = 30,
) -> dict[str, Any]:
    """Query CreativeFingerprint to block near-duplicate titles/hooks/configs against the last 30 videos."""
    recent = session.scalars(
        select(CreativeFingerprint)
        .where(CreativeFingerprint.channel_id == channel_id)
        .order_by(CreativeFingerprint.id.desc())
        .limit(max(1, int(limit)))
    ).all()

    max_title_sim = 0.0
    max_hook_sim = 0.0
    matched_id: int | None = None
    matched_title: str | None = None
    blocked_reason = ""

    norm_mode = (mode or "").strip().lower()

    for fp in recent:
        t_sim = _similarity_score(title, fp.title)
        h_sim = _similarity_score(hook, fp.hook)
        if t_sim > max_title_sim:
            max_title_sim = t_sim
        if h_sim > max_hook_sim:
            max_hook_sim = h_sim

        same_mode = bool(norm_mode and (fp.mode or "").strip().lower() == norm_mode)
        if t_sim >= 0.80 or h_sim >= 0.80 or (same_mode and t_sim >= 0.65):
            matched_id = fp.id
            matched_title = fp.title
            blocked_reason = (
                f"Near-duplicate detected against fingerprint #{fp.id} "
                f"(title_sim={t_sim:.2f}, hook_sim={h_sim:.2f}, same_mode={same_mode})"
            )
            break

    is_duplicate = matched_id is not None
    return {
        "is_duplicate": is_duplicate,
        "blocked": is_duplicate,
        "max_title_similarity": max_title_sim,
        "max_hook_similarity": max_hook_sim,
        "matched_fingerprint_id": matched_id,
        "matched_title": matched_title,
        "reason": blocked_reason,
        "checked_count": len(recent),
    }


# ---------------------------------------------------------------------------
# Layer 4: Brand-Safety & Policy Gatekeeper
# ---------------------------------------------------------------------------

def _spec_tokens(simulation_spec: dict[str, Any] | None) -> set[str]:
    if not isinstance(simulation_spec, dict) or not simulation_spec:
        return set()
    parts: list[str] = []
    for k in ("mode", "arena_shape", "palette", "scale", "question", "topic", "theme", "subtitle"):
        val = simulation_spec.get(k)
        if isinstance(val, str) and val.strip():
            parts.append(val.replace("_", " "))
        elif isinstance(val, (int, float)):
            parts.append(str(val))
    for list_key in ("keywords", "tags", "concepts"):
        arr = simulation_spec.get(list_key)
        if isinstance(arr, list):
            parts.extend(str(x) for x in arr if x)
    return _tokenize(" ".join(parts))


def evaluate_brand_safety(
    title: str,
    script_text: str,
    contains_synthetic_media: bool = False,
    simulation_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Block political/violent/shock/copyright-IP/misleading-title content and verify title matches spec."""
    combined = f"{title or ''}\n{script_text or ''}".lower()
    blocked_reasons: list[str] = []
    policy_flags: list[str] = []
    score = 100

    for category, patterns in _BLOCKED_CATEGORY_PATTERNS.items():
        hits = [pat for pat in patterns if pat in combined]
        if hits:
            policy_flags.append(category)
            blocked_reasons.append(f"Blocked {category} content: {', '.join(hits[:3])}")
            score -= 40

    title_matches_spec = True
    spec_toks = _spec_tokens(simulation_spec)
    title_toks = _tokenize(title)
    if not title_toks:
        title_matches_spec = False
        policy_flags.append("empty_title")
        blocked_reasons.append("Title cannot be empty")
        score -= 30
    elif spec_toks:
        # Check if any token from spec appears in title or script_text, or numeric mismatch check
        overlap = title_toks & spec_toks
        script_toks = _tokenize(script_text)
        if not overlap and not (title_toks & script_toks):
            title_matches_spec = False
            policy_flags.append("title_spec_mismatch")
            blocked_reasons.append("Title does not match simulation_spec")
            score -= 35

    if contains_synthetic_media:
        policy_flags.append("synthetic_media_disclosure_required")

    score = max(0, min(100, score))
    passed = len(blocked_reasons) == 0 and score >= 70

    return {
        "passed": passed,
        "score": score,
        "blocked_reasons": blocked_reasons,
        "policy_flags": policy_flags,
        "title_matches_spec": title_matches_spec,
        "contains_synthetic_media": bool(contains_synthetic_media),
        "disclosure_required": bool(contains_synthetic_media),
    }


def create_grounded_idea(
    session: Session,
    *,
    channel_id: int,
    pillar: str,
    title: str,
    hook_question: str,
    hypothesis: str = "",
    simulation_spec_json: dict[str, Any] | None = None,
    sources_json: list[Any] | None = None,
    beats: dict[str, Any] | None = None,
    market_region: str = "JP",
    contains_synthetic_media: bool = False,
) -> CreativeIdea:
    """Validate all 4 Research Brain layers and persist a CreativeIdea."""
    if pillar not in ALLOWED_PILLARS:
        raise ValueError(
            f"Invalid pillar '{pillar}'. Must be one of: {', '.join(ALLOWED_PILLARS)}"
        )

    sources = sources_json or []
    src_ok, src_errors = validate_sources(sources, min_sources=2)
    if not src_ok:
        raise ValueError("; ".join(src_errors))

    spec = simulation_spec_json or {}
    if beats is not None:
        beat_ok, beat_errors = validate_five_beat_contract(beats, market_region=market_region)
        if not beat_ok:
            raise ValueError("; ".join(beat_errors))

    mode = str(spec.get("mode") or "")
    sim_check = check_similarity_against_recent(
        session=session,
        channel_id=channel_id,
        title=title,
        hook=hook_question,
        mode=mode,
        limit=30,
    )
    if sim_check["is_duplicate"]:
        raise ValueError(sim_check["reason"])

    script_text = f"{hook_question}\n{hypothesis}"
    safety = evaluate_brand_safety(
        title=title,
        script_text=script_text,
        contains_synthetic_media=contains_synthetic_media,
        simulation_spec=spec,
    )
    if not safety["passed"]:
        raise ValueError("; ".join(safety["blocked_reasons"]))

    idea = CreativeIdea(
        channel_id=channel_id,
        pillar=pillar,
        title=title.strip()[:300],
        hook_question=hook_question.strip(),
        hypothesis=hypothesis.strip(),
        simulation_spec_json=spec,
        sources_json=sources,
        brand_safety_score=int(safety["score"]),
        status="proposed",
    )
    session.add(idea)
    session.commit()
    session.refresh(idea)
    return idea
