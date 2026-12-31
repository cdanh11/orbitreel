"""4-layer Research & Brand-Safety Brain ('Simulation Experiments with a Question')."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Channel,
    CreativeFingerprint,
    CreativeIdea,
    ProductionProject,
    PublishRecord,
)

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
        "role": "primary_jp",
        "direction": "precision_math_calm",
        "language": "ja",
        "shorts_per_week": 7,
        "shorts_mix": {
            "physics_asmr_challenge": 4,
            "experiment_deep": 3,
        },
        "longform_per_week": 1,
        "longform_duration_min_s": 300,
        "longform_duration_max_s": 480,
        "escalating_longform": True,
        "focus_pillars": ["probability_visual", "algorithm_race", "what_if_physics"],
    },
    "US": {
        "role": "primary_us",
        "direction": "what_if_challenge_fast",
        "language": "en",
        "shorts_per_week": 7,
        "shorts_mix": {
            "physics_asmr_challenge": 4,
            "experiment_deep": 3,
        },
        "longform_per_week": 1,
        "longform_duration_min_s": 300,
        "longform_duration_max_s": 480,
        "escalating_longform": True,
        "hook_start_s": 0.0,
        "native_hook_required": True,
        "focus_pillars": ["what_if_physics", "algorithm_race", "probability_visual"],
    },
}

CHANNEL_COLLECTIONS: dict[str, dict[str, Any]] = {
    "physics_asmr_lab": {
        "title_en": "Physics ASMR Lab",
        "title_ja": "物理ASMRラボ",
        "pillar": "what_if_physics",
        "recommended_provider": "pymunk_physics",
        "fallback_provider": "local_simulation",
        "weekly_target_per_channel": 4,
        "format": "short",
        "styles": ["elastic_bounce", "galton_pegs", "domino_chain", "pendulum_chaos"],
    },
    "math_probability_visuals": {
        "title_en": "Visual Probability & Paradoxes",
        "title_ja": "確率・パラドックス可視化",
        "pillar": "probability_visual",
        "recommended_provider": "explainer_video",
        "fallback_provider": "manim",
        "weekly_target_per_channel": 2,
        "format": "short",
        "styles": ["algorithm-manim-canvas", "3b1b-math-proof", "kurzgesagt-cosmos"],
    },
    "algorithm_data_races": {
        "title_en": "Algorithm & Data Races",
        "title_ja": "アルゴリズム・データ競争",
        "pillar": "algorithm_race",
        "recommended_provider": "explainer_video",
        "fallback_provider": "remotion",
        "weekly_target_per_channel": 1,
        "format": "short",
        "styles": [
            "stat-chart-race",
            "domino-chain-3d",
            "crash-physics-3d",
            "wealth-scale-skyscraper",
        ],
    },
    "deep_explainer_longform": {
        "title_en": "Escalating Experiments (5–8 min)",
        "title_ja": "深掘り実験シリーズ (5〜8分)",
        "pillar": "what_if_physics",
        "recommended_provider": "explainer_video",
        "fallback_provider": "local_simulation",
        "weekly_target_per_channel": 1,
        "format": "longform",
        "styles": [
            "3d-globe-network",
            "astrum-space-odyssey",
            "kurzgesagt-cosmos",
            "lemmino-noir-dossier",
        ],
    },
}


def get_channel_collections_overview() -> dict[str, Any]:
    """Return multi-collection programming matrix paired with live provider capabilities."""
    from app.providers.video_gen import get_provider_capabilities

    return {
        "umbrella_promise": CHANNEL_PROMISE,
        "cadence": CHANNEL_CADENCE_LOCK,
        "collections": CHANNEL_COLLECTIONS,
        "provider_capabilities": get_provider_capabilities(),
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
    """Validate 5-beat contract (question, guess_prompt, sim_spec, result_summary, explanation)."""
    errors: list[str] = []
    if not isinstance(beats, dict):
        return False, ["5-beat contract must be an object"]

    for key in FIVE_BEAT_CONTRACT:
        val = beats.get(key)
        if (
            val is None
            or (isinstance(val, str) and not val.strip())
            or (isinstance(val, dict) and not val)
        ):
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
# Layer 3: Anti-Repetition & Structural Video DNA
# ---------------------------------------------------------------------------

_STRUCTURAL_DNA_RULES: tuple[tuple[tuple[str, ...], dict[str, Any]], ...] = (
    (
        ("quicksort", "mergesort", "radixsort", "sorting"),
        {
            "concept_key": "sorting_algorithm_race",
            "mode": "sorting_race",
            "map_variant": "3way_bar_race",
            "layout_structure": "3_lane_stacked_bar_race",
            "mechanics": [
                "quicksort_partition",
                "mergesort_divide_conquer",
                "radixsort_lsd_buckets",
                "live_ops_counter",
                "pitch_mapped_synth",
            ],
            "provider": "algorithm_race",
            "topic_summary": "Synchronized 3-way sorting algorithm race with live op counters.",
        },
    ),
    (
        ("elastic collision", "digits of pi", "mass ratio", "円周率"),
        {
            "concept_key": "elastic_collision_pi",
            "mode": "elastic_collision_pi",
            "map_variant": "1d_wall_blocks",
            "layout_structure": "1d_wall_collision_track",
            "mechanics": ["elastic_1d_collision", "wall_rebound", "live_collision_counter"],
            "provider": "pymunk_physics",
            "topic_summary": "Frictionless 1D wall-block elastic collisions counting digits of Pi.",
        },
    ),
    (
        ("monty hall", "switching doors", "モンティ"),
        {
            "concept_key": "monty_hall_sim",
            "mode": "monty_hall_sim",
            "map_variant": "three_doors",
            "layout_structure": "3_door_monte_carlo_chart",
            "mechanics": ["door_reveal", "stay_vs_switch_counters", "convergence_curve"],
            "provider": "local_simulation",
            "topic_summary": "Monte Carlo Monty Hall door-switching probability simulation.",
        },
    ),
    (
        ("dijkstra", "bfs", "pathfinding", "迷路"),
        {
            "concept_key": "maze_pathfinding_race",
            "mode": "maze_pathfinding_race",
            "map_variant": "grid_maze",
            "layout_structure": "3_panel_maze_solver",
            "mechanics": ["astar_heuristic", "dijkstra_wave", "bfs_flood"],
            "provider": "local_simulation",
            "topic_summary": "Grid maze shortest-path race comparing A*, Dijkstra, and BFS.",
        },
    ),
    (
        ("double pendulum", "radian", "二重振り子"),
        {
            "concept_key": "double_pendulum_chaos",
            "mode": "double_pendulum_chaos",
            "map_variant": "dual_rk4",
            "layout_structure": "dual_pendulum_phase_trail",
            "mechanics": ["rk4_integration", "sensitivity_divergence", "glowing_trails"],
            "provider": "local_simulation",
            "topic_summary": "Chaotic double-pendulum divergence from tiny initial offset.",
        },
    ),
    (
        ("multiplies", "doubles", "1024", "2048", "multiplier", "ball escapes", "分裂", "増殖"),
        {
            "concept_key": "ball_multiply_gates",
            "mode": "ball_multiply",
            "map_variant": "multiplier_gates",
            "layout_structure": "vertical_hopper_with_gates",
            "mechanics": [
                "gravity_drop",
                "ball_multiplication",
                "multiplier_gates",
                "polygon_container",
            ],
            "provider": "physics_asmr",
            "topic_summary": "Falling balls trigger multiplier gates inside a polygon hopper.",
        },
    ),
    (
        ("rotating", "neon rings", "リング", "脱出"),
        {
            "concept_key": "rotating_rings_escape",
            "mode": "ring_escape",
            "map_variant": "concentric_rings",
            "layout_structure": "concentric_rotating_rings",
            "mechanics": ["central_bounce", "rotating_ring_gaps", "ring_shatter_audio"],
            "provider": "physics_asmr",
            "topic_summary": "Bouncing ball escapes concentric rotating neon rings via gaps.",
        },
    ),
    (
        ("domino", "ドミノ"),
        {
            "concept_key": "domino_spiral_chain",
            "mode": "domino_spiral",
            "map_variant": "spiral_chain",
            "layout_structure": "spiral_domino_arena",
            "mechanics": ["chain_reaction", "spiral_path", "tempo_acceleration"],
            "provider": "physics_asmr",
            "topic_summary": "Spiral neon domino topple chain reaction with accelerating tempo.",
        },
    ),
    (
        ("xylophone", "perfect pitch", "木琴"),
        {
            "concept_key": "neon_xylophone_bounce",
            "mode": "xylophone_bounce",
            "map_variant": "stepped_bars",
            "layout_structure": "vertical_xylophone_chute",
            "mechanics": ["gravity_bounce", "harmonic_bars", "melody_progression"],
            "provider": "physics_asmr",
            "topic_summary": "Bouncing ball strikes stepped neon xylophone bars playing a melody.",
        },
    ),
    (
        ("marble", "elimination race", "マーブル"),
        {
            "concept_key": "marble_elimination_race",
            "mode": "marble_race",
            "map_variant": "obstacle_chute",
            "layout_structure": "multi_lane_marble_track",
            "mechanics": ["multi_racer_physics", "obstacle_pegs", "elimination_finish"],
            "provider": "physics_asmr",
            "topic_summary": "Multi-marble obstacle chute elimination race.",
        },
    ),
    (
        ("galton", "bell curve", "glowing beads", "正規分布", "ガルトン"),
        {
            "concept_key": "galton_bell_curve",
            "mode": "galton_board",
            "map_variant": "triangle_pegs",
            "layout_structure": "vertical_peg_funnel",
            "mechanics": ["bernoulli_peg_deflection", "histogram_bins", "normal_distribution"],
            "provider": "physics_asmr",
            "topic_summary": "Galton board peg lattice showing normal bell-curve convergence.",
        },
    ),
    (
        ("tungsten", "2,000", "10 materials", "タングステン"),
        {
            "concept_key": "tungsten_material_melt",
            "mode": "material_melt",
            "map_variant": "layered_blocks",
            "layout_structure": "vertical_material_stack",
            "mechanics": ["thermal_penetration", "layered_materials", "sizzle_foley"],
            "provider": "physics_asmr",
            "topic_summary": "Superheated sphere melting through stacked material layers.",
        },
    ),
    (
        ("prism", "white light", "プリズム"),
        {
            "concept_key": "prism_light_refraction",
            "mode": "prism_optics",
            "map_variant": "single_prism",
            "layout_structure": "optical_beam_chamber",
            "mechanics": ["ray_refraction", "spectrum_dispersion"],
            "provider": "local_simulation",
            "topic_summary": "White light beam refracting through a prism into spectrum bands.",
        },
    ),
)


def _slugify_concept(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "").strip().lower()
    tokens = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
    filtered = [t for t in tokens if any(ord(ch) > 127 for ch in t) or len(t) >= 2][:6]
    if filtered:
        return ("story_" + "_".join(filtered))[:72]
    if normalized:
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:10]
        return f"story_{digest}"
    return "story_short_clip"


class DuplicateConceptError(ValueError):
    """Raised when a concept_key or title duplicates recent channel Video DNA."""


def check_creative_duplicate(
    session: Session,
    channel_id: int,
    *,
    title: str = "",
    concept_key: str = "",
    mode: str = "",
    lookback: int = 30,
    raise_on_duplicate: bool = False,
) -> CreativeFingerprint | None:
    """Check recent CreativeFingerprint memory for a channel before rendering."""
    inferred = infer_structural_dna_from_title(title, mode=mode)
    target_key = (concept_key or inferred["concept_key"]).strip()
    norm_title = unicodedata.normalize("NFKC", title or "").strip().lower()

    recent = session.scalars(
        select(CreativeFingerprint)
        .where(CreativeFingerprint.channel_id == channel_id)
        .order_by(CreativeFingerprint.id.desc())
        .limit(max(1, int(lookback)))
    ).all()
    for fp in recent:
        fp_key = (fp.concept_key or "").strip()
        fp_title = unicodedata.normalize("NFKC", fp.title or "").strip().lower()
        if (target_key and fp_key == target_key) or (norm_title and fp_title == norm_title):
            if raise_on_duplicate:
                raise DuplicateConceptError(
                    f"Trùng Video DNA gần đây trên kênh {channel_id}: "
                    f"concept_key={target_key!r}, title={title!r}"
                )
            return fp
    return None


def infer_structural_dna_from_title(
    title: str,
    *,
    mode: str = "",
    hook: str = "",
) -> dict[str, Any]:
    """Infer structured Video DNA (concept, layout, mechanics) from title/mode/hook."""
    haystack = f"{title or ''} {mode or ''} {hook or ''}".lower()
    for keywords, dna in _STRUCTURAL_DNA_RULES:
        if any(kw in haystack for kw in keywords):
            return {
                "concept_key": dna["concept_key"],
                "mode": dna["mode"],
                "map_variant": dna["map_variant"],
                "layout_structure": dna["layout_structure"],
                "mechanics_json": list(dna["mechanics"]),
                "provider": dna["provider"],
                "topic_summary": dna["topic_summary"],
                "composition_json": {
                    "layout_structure": dna["layout_structure"],
                    "map_variant": dna["map_variant"],
                },
            }

    norm_mode = (mode or "").strip().lower()
    concept = norm_mode or _slugify_concept(title)
    return {
        "concept_key": concept,
        "mode": norm_mode or "ai_narrative_short",
        "map_variant": "story_sequence",
        "layout_structure": "cinematic_story_scenes",
        "mechanics_json": ["narrative_arc", "cinematic_shots"],
        "provider": "flow_3d" if "story_" in concept else "local_simulation",
        "topic_summary": (title or "").strip()[:240],
        "composition_json": {
            "layout_structure": "cinematic_story_scenes",
            "map_variant": "story_sequence",
        },
    }


def _mechanics_jaccard(a: list[str] | set[str], b: list[str] | set[str]) -> tuple[float, list[str]]:
    sa = {str(x).strip().lower() for x in a if str(x).strip()}
    sb = {str(x).strip().lower() for x in b if str(x).strip()}
    if not sa or not sb:
        return 0.0, []
    overlap = sorted(sa & sb)
    score = len(overlap) / len(sa | sb)
    return round(score, 4), overlap


def check_similarity_against_recent(
    session: Session,
    channel_id: int,
    title: str,
    hook: str,
    mode: str,
    limit: int = 30,
    *,
    concept_key: str = "",
    map_variant: str = "",
    layout_structure: str = "",
    mechanics: list[str] | None = None,
    structural_cooldown: int = 15,
) -> dict[str, Any]:
    """Query CreativeFingerprint to block textual AND structural/layout/mechanics repeats."""
    recent = session.scalars(
        select(CreativeFingerprint)
        .where(CreativeFingerprint.channel_id == channel_id)
        .order_by(CreativeFingerprint.id.desc())
        .limit(max(1, int(limit)))
    ).all()

    max_title_sim = 0.0
    max_hook_sim = 0.0
    max_mech_sim = 0.0
    matched_id: int | None = None
    matched_title: str | None = None
    matched_concept_key: str | None = None
    matched_layout_structure: str | None = None
    overlapping_mechanics: list[str] = []
    blocked_reason = ""

    norm_mode = (mode or "").strip().lower()
    norm_concept = (concept_key or "").strip().lower()
    norm_variant = (map_variant or "").strip().lower()
    norm_layout = (layout_structure or "").strip().lower()
    cand_mechanics = [str(m).strip().lower() for m in (mechanics or []) if str(m).strip()]

    for idx, fp in enumerate(recent):
        t_sim = _similarity_score(title, fp.title)
        h_sim = _similarity_score(hook, fp.hook)
        if t_sim > max_title_sim:
            max_title_sim = t_sim
        if h_sim > max_hook_sim:
            max_hook_sim = h_sim

        fp_mode = (fp.mode or "").strip().lower()
        fp_concept = (fp.concept_key or "").strip().lower()
        fp_variant = (fp.map_variant or "").strip().lower()
        fp_layout = (fp.layout_structure or "").strip().lower()
        fp_mechs = fp.mechanics_json if isinstance(fp.mechanics_json, list) else []

        mech_sim, overlap = _mechanics_jaccard(cand_mechanics, fp_mechs)
        if mech_sim > max_mech_sim:
            max_mech_sim = mech_sim

        same_mode = bool(norm_mode and fp_mode == norm_mode)
        in_cooldown = idx < max(1, int(structural_cooldown))

        if t_sim >= 0.80 or h_sim >= 0.80 or (same_mode and t_sim >= 0.65):
            matched_id = fp.id
            matched_title = fp.title
            blocked_reason = (
                f"Near-duplicate detected against fingerprint #{fp.id} "
                f"(title_sim={t_sim:.2f}, hook_sim={h_sim:.2f}, same_mode={same_mode})"
            )
            break

        if in_cooldown and norm_concept and fp_concept and norm_concept == fp_concept:
            matched_id = fp.id
            matched_title = fp.title
            matched_concept_key = fp_concept
            blocked_reason = (
                f"Structural duplicate: concept_key '{norm_concept}' already used in "
                f"fingerprint #{fp.id} ('{fp.title}')"
            )
            break

        if (
            in_cooldown
            and norm_layout
            and norm_layout != "cinematic_story_scenes"
            and fp_layout == norm_layout
            and (same_mode or (norm_variant and fp_variant == norm_variant) or not norm_mode)
        ):
            matched_id = fp.id
            matched_title = fp.title
            matched_layout_structure = fp_layout
            blocked_reason = (
                f"Layout duplicate: layout_structure '{norm_layout}' already used in "
                f"fingerprint #{fp.id} ('{fp.title}')"
            )
            break

        if (
            in_cooldown
            and len(cand_mechanics) >= 2
            and len(fp_mechs) >= 2
            and mech_sim >= 0.70
        ):
            matched_id = fp.id
            matched_title = fp.title
            overlapping_mechanics = overlap
            blocked_reason = (
                f"Mechanics overlap ({mech_sim:.2f}) with fingerprint #{fp.id} "
                f"('{fp.title}'): {', '.join(overlap)}"
            )
            break

    is_duplicate = matched_id is not None
    return {
        "is_duplicate": is_duplicate,
        "blocked": is_duplicate,
        "max_title_similarity": max_title_sim,
        "max_hook_similarity": max_hook_sim,
        "max_mechanics_similarity": max_mech_sim,
        "matched_fingerprint_id": matched_id,
        "matched_title": matched_title,
        "matched_concept_key": matched_concept_key,
        "matched_layout_structure": matched_layout_structure,
        "overlapping_mechanics": overlapping_mechanics,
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
    """Block political/violent/shock/IP/misleading content and verify title matches spec."""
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
        raise ValueError(f"Invalid pillar '{pillar}'. Must be one of: {', '.join(ALLOWED_PILLARS)}")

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
    concept_key = str(spec.get("concept_key") or "")
    map_variant = str(spec.get("map_variant") or "")
    layout_structure = str(spec.get("layout_structure") or "")
    raw_mechs = spec.get("mechanics")
    mechanics = [str(m) for m in raw_mechs] if isinstance(raw_mechs, list) else None

    if not concept_key and not layout_structure and mechanics is None:
        inferred = infer_structural_dna_from_title(title, mode=mode, hook=hook_question)
        concept_key = str(inferred.get("concept_key") or "")
        map_variant = str(inferred.get("map_variant") or "")
        layout_structure = str(inferred.get("layout_structure") or "")
        mechanics = list(inferred.get("mechanics_json") or [])

    sim_check = check_similarity_against_recent(
        session=session,
        channel_id=channel_id,
        title=title,
        hook=hook_question,
        mode=mode,
        limit=30,
        concept_key=concept_key,
        map_variant=map_variant,
        layout_structure=layout_structure,
        mechanics=mechanics,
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


def seed_initial_experiment_ideas(session: Session) -> dict[str, Any]:
    """Idempotently seed 8 grounded CreativeIdea rows (4 JP + 4 US)."""
    jp_channel = session.scalar(
        select(Channel)
        .where(Channel.active.is_(True), Channel.market_region == "JP")
        .order_by(Channel.id.asc())
        .limit(1)
    )
    us_channel = session.scalar(
        select(Channel)
        .where(Channel.active.is_(True), Channel.market_region == "US")
        .order_by(Channel.id.asc())
        .limit(1)
    )
    fallback_channel = session.scalar(
        select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc()).limit(1)
    ) or session.scalar(select(Channel).order_by(Channel.id.asc()).limit(1))

    if jp_channel is None:
        jp_channel = fallback_channel
    if us_channel is None:
        us_channel = fallback_channel
    if jp_channel is None or us_channel is None:
        return {"seeded": 0, "skipped": 0, "total": 0, "ideas": []}

    seeds: list[dict[str, Any]] = [
        # 4 JP Primary
        {
            "channel": jp_channel,
            "market_region": "JP",
            "pillar": "probability_visual",
            "title": "Galton Board 1,024 Balls: Normal Distribution Convergence",
            "hook_question": "1,024個の玉を落とすと、なぜ中心だけに集まるのか？",
            "hypothesis": (
                "Independent Bernoulli peg deflections converge to a "
                "binomial/normal bell curve."
            ),
            "simulation_spec_json": {
                "mode": "galton_board",
                "arena_shape": "triangle_pegs",
                "palette": "neon_cyan",
                "scale": "1024_balls",
                "beats": {
                    "question": "1,024個の玉を落とすと、どのビンが一番多くなる？",
                    "guess_prompt": "端か中央か、1秒で予想してみてください。",
                    "simulation_spec": "12-row Galton peg lattice with 1,024 elastic spheres",
                    "result_summary": "中央のビンに約22%の玉が集中し、美しい正規分布を形成。",
                    "explanation": (
                        "中心極限定理により、独立した左右分岐の和は"
                        "正規分布へ収束します。"
                    ),
                },
            },
            "sources_json": [
                {
                    "title": "Galton board — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Galton_board",
                },
                {
                    "title": "Central Limit Theorem — Wolfram MathWorld",
                    "url": "https://mathworld.wolfram.com/CentralLimitTheorem.html",
                },
            ],
        },
        {
            "channel": jp_channel,
            "market_region": "JP",
            "pillar": "algorithm_race",
            "title": "A* vs Dijkstra vs BFS Maze Pathfinding Race",
            "hook_question": "迷路を最速で解くアルゴリズムはどれだ？",
            "hypothesis": "Heuristic-guided A* visits far fewer nodes than Dijkstra and BFS.",
            "simulation_spec_json": {
                "mode": "maze_pathfinding_race",
                "arena_shape": "grid_maze",
                "palette": "cyber_amber",
                "scale": "64x64_grid",
                "beats": {
                    "question": "A*・ダイクストラ・BFS、迷路脱出が一番速いのは？",
                    "guess_prompt": "ゴールへ最短で到達する探索線を予想しよう。",
                    "simulation_spec": "64x64 procedural maze comparing A*, Dijkstra, and BFS",
                    "result_summary": "A*が探索ノード数を約65%削減して1位でゴール。",
                    "explanation": (
                        "マンハッタン距離ヒューリスティックが"
                        "不要な探索枝を刈り取ります。"
                    ),
                },
            },
            "sources_json": [
                {
                    "title": "A* search algorithm — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/A*_search_algorithm",
                },
                {
                    "title": "Dijkstra's algorithm — MIT OpenCourseWare",
                    "url": "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/",
                },
            ],
        },
        {
            "channel": jp_channel,
            "market_region": "JP",
            "pillar": "what_if_physics",
            "title": "Double Pendulum Chaos: 0.001 Radian Divergence Test",
            "hook_question": "初期角度が0.001度違うだけで、軌道はどこまで変わる？",
            "hypothesis": (
                "Chaotic systems exhibit exponential divergence from tiny "
                "initial perturbations."
            ),
            "simulation_spec_json": {
                "mode": "double_pendulum_chaos",
                "arena_shape": "circular_arc",
                "palette": "solar_flare",
                "scale": "2_pendulums",
                "beats": {
                    "question": "0.001ラジアンだけズレた二重振り子は同じ動きをする？",
                    "guess_prompt": "何秒目で2本の軌道が完全に分離するか予想しよう。",
                    "simulation_spec": "RK4 double pendulum pair with 0.001 rad initial offset",
                    "result_summary": "開始6秒で完全に別のカオス軌道へ分岐。",
                    "explanation": "正のリャプノフ指数により微小誤差が指数関数的に増幅されます。",
                },
            },
            "sources_json": [
                {
                    "title": "Double pendulum — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Double_pendulum",
                },
                {
                    "title": "Chaos Theory — Stanford Encyclopedia of Philosophy",
                    "url": "https://plato.stanford.edu/entries/chaos/",
                },
            ],
        },
        {
            "channel": jp_channel,
            "market_region": "JP",
            "pillar": "probability_visual",
            "title": "Monty Hall 1,000-Trial Switch vs Stay Simulation",
            "hook_question": "ドアを変えると確率は本当に2倍になるのか？",
            "hypothesis": "Switching doors wins 2/3 of trials while staying wins only 1/3.",
            "simulation_spec_json": {
                "mode": "monty_hall_sim",
                "arena_shape": "three_gates",
                "palette": "emerald_gold",
                "scale": "1000_trials",
                "beats": {
                    "question": "3つのドアで選択を変えると勝率は上がる？",
                    "guess_prompt": "変える派？変えない派？1,000回検証します。",
                    "simulation_spec": "1,000 Monte Carlo trials comparing stay vs switch strategy",
                    "result_summary": "変更あり約66.7%、変更なし約33.3%に収束。",
                    "explanation": "司会者がハズレを開けることで残り1枚に2/3の確率が凝縮されます。",
                },
            },
            "sources_json": [
                {
                    "title": "Monty Hall problem — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Monty_Hall_problem",
                },
                {
                    "title": "Conditional Probability — Khan Academy",
                    "url": "https://www.khanacademy.org/math/statistics-probability/probability-library",
                },
            ],
        },
        # 2 US Secondary
        {
            "channel": us_channel,
            "market_region": "US",
            "pillar": "algorithm_race",
            "title": "QuickSort vs MergeSort vs RadixSort 500-Bar Race",
            "hook_question": "Which sorting algorithm finishes 500 shuffled bars first?",
            "hypothesis": (
                "Non-comparative RadixSort beats O(n log n) comparison "
                "sorts on integer keys."
            ),
            "simulation_spec_json": {
                "mode": "sorting_race",
                "arena_shape": "bar_spectrum",
                "palette": "rainbow_neon",
                "scale": "500_elements",
                "beats": {
                    "question": "Which algorithm sorts 500 bars fastest at 0.0s?",
                    "guess_prompt": (
                        "Pick QuickSort, MergeSort, or RadixSort before "
                        "the race starts."
                    ),
                    "simulation_spec": (
                        "500-element synchronized step race: QuickSort vs "
                        "MergeSort vs RadixSort"
                    ),
                    "result_summary": (
                        "RadixSort finishes first in O(nk) passes "
                        "without element swaps."
                    ),
                    "explanation": (
                        "Comparison sorts are lower-bounded by Omega(n log n), "
                        "while RadixSort buckets digits directly."
                    ),
                    "hook_start_s": 0.0,
                },
            },
            "sources_json": [
                {
                    "title": "Radix sort — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Radix_sort",
                },
                {
                    "title": "Quicksort — NIST Dictionary of Algorithms and Data Structures",
                    "url": "https://xlinux.nist.gov/dads/HTML/quicksort.html",
                },
            ],
        },
        {
            "channel": us_channel,
            "market_region": "US",
            "pillar": "what_if_physics",
            "title": "Elastic Collision Pi Estimator: 100:1 Mass Ratio",
            "hook_question": "Can two colliding blocks actually compute the digits of Pi?",
            "hypothesis": "A 100^k mass ratio produces floor(pi * 10^k) elastic collisions.",
            "simulation_spec_json": {
                "mode": "elastic_collision_pi",
                "arena_shape": "wall_track",
                "palette": "ice_cobalt",
                "scale": "100_to_1_mass",
                "beats": {
                    "question": "Can 100:1 colliding blocks count the digits of Pi?",
                    "guess_prompt": (
                        "Guess the exact collision count before the heavy "
                        "block reverses."
                    ),
                    "simulation_spec": (
                        "Frictionless 1D wall-block elastic collision with "
                        "100:1 mass ratio"
                    ),
                    "result_summary": (
                        "Total collisions equal exactly 31 — the first "
                        "two digits of Pi."
                    ),
                    "explanation": (
                        "Energy and momentum conservation map phase-space "
                        "bounces to arctan angles totaling pi."
                    ),
                    "hook_start_s": 0.0,
                },
            },
            "sources_json": [
                {
                    "title": "Galperin's billiard Pi estimator — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Galperin%27s_billiard_system",
                },
                {
                    "title": "Elastic Collision — HyperPhysics (Georgia State University)",
                    "url": "http://hyperphysics.phy-astr.gsu.edu/hbase/elacol.html",
                },
            ],
        },
        {
            "channel": us_channel,
            "market_region": "US",
            "pillar": "probability_visual",
            "title": "Monty Hall 10,000 Trials: Why Switching Wins 66.7%",
            "hook_question": "Why does switching doors double your win odds in 10,000 runs?",
            "hypothesis": (
                "Switching doors transfers the 2/3 initial miss probability into "
                "a guaranteed win once the host reveals a goat."
            ),
            "simulation_spec_json": {
                "mode": "monty_hall_sim",
                "arena_shape": "three_doors_counters",
                "palette": "emerald_amber",
                "scale": "10000_trials",
                "beats": {
                    "question": "Should you switch doors after one losing door opens?",
                    "guess_prompt": "Comment 50/50 or 66.7% before trial 1,000!",
                    "simulation_spec": (
                        "10,000-trial Monte Carlo door simulation comparing Stay vs Switch"
                    ),
                    "result_summary": (
                        "Switch wins 66.7% while Stay remains pinned at 33.3%."
                    ),
                    "explanation": (
                        "Your first pick only has a 1/3 chance; the host's reveal "
                        "concentrates the remaining 2/3 into the single unopened door."
                    ),
                    "hook_start_s": 0.0,
                },
            },
            "sources_json": [
                {
                    "title": "Monty Hall problem — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Monty_Hall_problem",
                },
                {
                    "title": "Monty Hall Problem — Brilliant Math & Science Wiki",
                    "url": "https://brilliant.org/wiki/monty-hall-problem/",
                },
            ],
        },
        {
            "channel": us_channel,
            "market_region": "US",
            "pillar": "what_if_physics",
            "title": "5-Stage Gravity Gauntlet: 0.1g to 10g Escape Challenge (Long-Form)",
            "hook_question": "Can any bouncing sphere escape as gravity jumps 100x?",
            "hypothesis": (
                "Escalating gravity from 0.1g to 10g forces a sharp phase transition "
                "from orbital drift to hyper-speed wall collapse."
            ),
            "simulation_spec_json": {
                "mode": "gravity_gauntlet_longform",
                "arena_shape": "nested_polygon_stages",
                "palette": "solar_crimson",
                "scale": "5_stages_6min",
                "format": "longform",
                "beats": {
                    "question": "Which gravity level traps 100% of bouncing spheres at 0.0s?",
                    "guess_prompt": (
                        "Pick Stage 3 (1g), Stage 4 (3g), or Stage 5 (10g) before launch."
                    ),
                    "simulation_spec": (
                        "6-minute 5-stage escalating gravity experiment (0.1g -> 0.5g -> "
                        "1g -> 3g -> 10g) with live kinetic energy readout"
                    ),
                    "result_summary": (
                        "Only 12% escape 3g and 0% clear 10g before structural lockup."
                    ),
                    "explanation": (
                        "Terminal impact velocity scales with sqrt(g*h), turning elastic "
                        "rebound into rapid energy dissipation under 10g."
                    ),
                    "hook_start_s": 0.0,
                },
            },
            "sources_json": [
                {
                    "title": "Equations for a falling body — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Equations_for_a_falling_body",
                },
                {
                    "title": "Gravitational Acceleration — NASA Glenn Research Center",
                    "url": "https://www.grc.nasa.gov/www/k-12/airplane/ffall.html",
                },
            ],
        },
    ]

    seeded = 0
    skipped = 0
    created_ids: list[int] = []
    for item in seeds:
        ch = item["channel"]
        existing = session.scalar(
            select(CreativeIdea)
            .where(CreativeIdea.channel_id == ch.id, CreativeIdea.title == item["title"])
            .limit(1)
        )
        if existing is not None:
            skipped += 1
            continue

        beats = item["simulation_spec_json"].get("beats")
        idea = create_grounded_idea(
            session,
            channel_id=ch.id,
            pillar=item["pillar"],
            title=item["title"],
            hook_question=item["hook_question"],
            hypothesis=item["hypothesis"],
            simulation_spec_json=item["simulation_spec_json"],
            sources_json=item["sources_json"],
            beats=beats,
            market_region=item["market_region"],
        )
        seeded += 1
        created_ids.append(idea.id)

    return {
        "seeded": seeded,
        "skipped": skipped,
        "total": seeded + skipped,
        "created_ids": created_ids,
    }


def record_creative_fingerprint(
    session: Session,
    *,
    channel_id: int,
    title: str,
    pillar: str = "general",
    mode: str = "",
    concept_key: str = "",
    map_variant: str = "",
    layout_structure: str = "",
    topic_summary: str = "",
    mechanics: list[str] | None = None,
    composition: dict[str, Any] | None = None,
    arena_shape: str = "",
    palette: str = "",
    scale: str = "",
    seed: int | None = None,
    hook: str = "",
    provider: str = "",
    project_id: int | None = None,
    output_id: int | None = None,
    content_sha256: str | None = None,
) -> CreativeFingerprint:
    """Persist a full Structural Video DNA record in CreativeFingerprint."""
    inferred = infer_structural_dna_from_title(title, mode=mode, hook=hook)
    fp = CreativeFingerprint(
        channel_id=channel_id,
        project_id=project_id,
        output_id=output_id,
        pillar=pillar or "general",
        mode=(mode or inferred["mode"])[:60],
        arena_shape=(arena_shape or "")[:60],
        palette=(palette or "")[:60],
        scale=(scale or "")[:60],
        seed=seed,
        title=title.strip()[:300],
        hook=hook.strip(),
        content_sha256=content_sha256,
        concept_key=(concept_key or inferred["concept_key"])[:80],
        map_variant=(map_variant or inferred["map_variant"])[:80],
        layout_structure=(layout_structure or inferred["layout_structure"])[:100],
        topic_summary=(topic_summary or inferred["topic_summary"]).strip(),
        mechanics_json=list(mechanics if mechanics is not None else inferred["mechanics_json"]),
        composition_json=dict(
            composition if composition is not None else inferred["composition_json"]
        ),
        provider=(provider or inferred["provider"])[:60],
    )
    session.add(fp)
    session.commit()
    session.refresh(fp)
    return fp


def list_channel_creative_memory(
    session: Session,
    channel_id: int | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Return structured Video DNA memory records (newest first)."""
    stmt = select(CreativeFingerprint).order_by(CreativeFingerprint.id.desc())
    if channel_id is not None:
        stmt = stmt.where(CreativeFingerprint.channel_id == channel_id)
    rows = session.scalars(stmt.limit(max(1, int(limit)))).all()
    return [
        {
            "id": fp.id,
            "channel_id": fp.channel_id,
            "project_id": fp.project_id,
            "output_id": fp.output_id,
            "pillar": fp.pillar,
            "concept_key": fp.concept_key,
            "mode": fp.mode,
            "map_variant": fp.map_variant,
            "layout_structure": fp.layout_structure,
            "topic_summary": fp.topic_summary,
            "mechanics": fp.mechanics_json if isinstance(fp.mechanics_json, list) else [],
            "composition": fp.composition_json if isinstance(fp.composition_json, dict) else {},
            "provider": fp.provider,
            "arena_shape": fp.arena_shape,
            "palette": fp.palette,
            "scale": fp.scale,
            "seed": fp.seed,
            "title": fp.title,
            "hook": fp.hook,
            "content_sha256": fp.content_sha256,
            "created_at": fp.created_at.isoformat() if fp.created_at else None,
        }
        for fp in rows
    ]


def backfill_fingerprints_from_publish_records(session: Session) -> int:
    """Idempotently populate & enrich CreativeFingerprint DNA from PublishRecord rows."""
    records = session.scalars(select(PublishRecord).order_by(PublishRecord.id.asc())).all()
    changed = 0
    for pr in records:
        title = (pr.title or "").strip()
        sha = (pr.content_sha256 or "").strip() or None
        if not title and not sha:
            continue

        if sha is not None:
            existing = session.scalar(
                select(CreativeFingerprint)
                .where(
                    CreativeFingerprint.channel_id == pr.channel_id,
                    CreativeFingerprint.content_sha256 == sha,
                )
                .limit(1)
            )
        else:
            existing = session.scalar(
                select(CreativeFingerprint)
                .where(
                    CreativeFingerprint.channel_id == pr.channel_id,
                    CreativeFingerprint.title == title[:300],
                )
                .limit(1)
            )

        pillar = "general"
        mode = ""
        hook = ""
        if pr.project_id is not None:
            proj = session.get(ProductionProject, pr.project_id)
            if proj is not None:
                pillar = proj.pillar or "general"
                brief = proj.brief_json if isinstance(proj.brief_json, dict) else {}
                hook = str(brief.get("hook_question") or "")
                sim_spec = brief.get("simulation_spec")
                if isinstance(sim_spec, dict):
                    mode = str(sim_spec.get("mode") or "")

        dna = infer_structural_dna_from_title(title, mode=mode, hook=hook)

        if existing is not None:
            needs_enrich = (
                not (existing.concept_key or "").strip()
                or not (existing.layout_structure or "").strip()
                or not (
                    isinstance(existing.mechanics_json, list) and len(existing.mechanics_json) > 0
                )
            )
            if needs_enrich:
                existing.concept_key = existing.concept_key or dna["concept_key"]
                existing.mode = existing.mode or dna["mode"]
                existing.map_variant = existing.map_variant or dna["map_variant"]
                existing.layout_structure = existing.layout_structure or dna["layout_structure"]
                existing.topic_summary = existing.topic_summary or dna["topic_summary"]
                if not existing.mechanics_json:
                    existing.mechanics_json = dna["mechanics_json"]
                if not existing.composition_json:
                    existing.composition_json = dna["composition_json"]
                existing.provider = existing.provider or dna["provider"]
                changed += 1
            continue

        session.add(
            CreativeFingerprint(
                channel_id=pr.channel_id,
                project_id=pr.project_id,
                output_id=pr.output_id,
                pillar=pillar,
                mode=(mode or dna["mode"])[:60],
                title=title[:300],
                hook=hook,
                content_sha256=sha,
                concept_key=dna["concept_key"][:80],
                map_variant=dna["map_variant"][:80],
                layout_structure=dna["layout_structure"][:100],
                topic_summary=dna["topic_summary"],
                mechanics_json=dna["mechanics_json"],
                composition_json=dna["composition_json"],
                provider=dna["provider"][:60],
            )
        )
        changed += 1

    if changed > 0:
        session.commit()
    return changed
