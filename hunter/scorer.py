"""5-axis scorer, fail-closed brand-safety gatekeeper, and dual-engine router."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from hunter.curiosity import generate_5w1h_angle
from hunter.schema import ContentBrief, RawSignal, ScoreBreakdown, compute_fingerprint

JUICY_ASMR_TEMPLATES: tuple[str, ...] = (
    "shrinking_ring_escape",
    "growing_ball_confinement",
    "melodic_polygon_bounce",
    "gravity_shatter_cascade",
    "nested_ring_multiply_escape",
    "dueling_balls_overdrive",
)

DEFAULT_CLICHE_TERMS: tuple[str, ...] = (
    "black hole",
    "elon musk",
    "bitcoin",
    "titanic",
    "bermuda triangle",
    "chatgpt basics",
)

DEFAULT_STYLES_DIR = (
    Path(__file__).resolve().parent.parent / "engines" / "explainer-video" / "styles"
)

_BLOCKED_PATTERNS: dict[str, tuple[str, ...]] = {
    "politics": (
        r"\belection\b",
        r"\bpresidential\b",
        r"\bparliament\b",
        r"\bcongress\b",
        r"\bdemocrat\b",
        r"\brepublican\b",
        r"\btrump\b",
        r"\bbiden\b",
        r"\bpartisan\b",
        r"\bpolitical\b",
    ),
    "gore_violence": (
        r"\bgore\b",
        r"\bblood\b",
        r"\bmurder\b",
        r"\bshooting\b",
        r"\bterroris[mt]\b",
        r"\bsuicide\b",
        r"\bself[- ]harm\b",
        r"\bbeheading\b",
        r"\bfatal crash\b",
    ),
    "medical_misinfo": (
        r"\bmiracle cure\b",
        r"\banti[- ]vax\b",
        r"\bdoctors hate\b",
        r"\bcancer cure\b",
        r"\bvaccine microchip\b",
        r"\bfake diagnosis\b",
        r"\bbleach cure\b",
    ),
    "copyrighted_ip": (
        r"\bdisney\b",
        r"\bmarvel\b",
        r"\bnintendo\b",
        r"\bpok[eé]mon\b",
        r"\bmario\b",
        r"\bharry potter\b",
        r"\bstar wars\b",
        r"\bpixar\b",
        r"\bnetflix\b",
        r"\banime leak\b",
    ),
}

_JUICY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "shrinking_ring_escape": ("ring", "escape", "shrinking", "circle", "orbit"),
    "growing_ball_confinement": ("grow", "growing", "confinement", "cage", "expand", "ball"),
    "melodic_polygon_bounce": ("polygon", "melodic", "chime", "note", "bounce", "hexagon"),
    "gravity_shatter_cascade": ("shatter", "crystal", "glass", "cascade", "domino", "gravity"),
    "nested_ring_multiply_escape": ("nested", "multiply", "concentric", "multi-ring", "clone"),
    "dueling_balls_overdrive": ("dueling", "vs", "race", "overdrive", "battle", "two balls"),
}

_EXPLAINER_STYLE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("blackhole-glsl", ("black hole", "event horizon", "relativity", "astrophysics")),
    ("llm-transformer-3d", ("llm", "transformer", "neural", "gpt", "attention")),
    ("system-arch-iso", ("system design", "cache", "cloud", "architecture", "microservice")),
    ("algorithm-manim-canvas", ("algorithm", "dijkstra", "sorting", "graph", "math")),
    ("stat-chart-race", ("chart race", "ranking", "over time", "historical data")),
    ("3d-globe-network", ("subsea", "cable", "satellite", "global network", "internet")),
    ("geopolitics-chokepoint", ("chokepoint", "strait", "maritime", "trade route")),
    ("wealth-compounding", ("compound", "wealth", "finance", "dividend", "invest")),
    ("wealth-scale-skyscraper", ("billion", "million", "scale comparison", "size comparison")),
    ("branch-hardware-3d", ("cpu", "microchip", "transistor", "silicon", "processor")),
    ("kurzgesagt-cosmos", ("quantum", "cosmos", "space", "planet", "universe", "science")),
)


def list_available_explainer_styles(styles_dir: Path | None = None) -> list[str]:
    """Return sorted explainer-video style slugs present on disk."""
    target = styles_dir or DEFAULT_STYLES_DIR
    if not target.is_dir():
        return []
    return sorted(
        p.name
        for p in target.iterdir()
        if p.is_dir() and ((p / "style.json").is_file() or (p / "STYLE.md").is_file())
    )


def check_brand_safety(signal: RawSignal) -> tuple[bool, float, list[str]]:
    """Fail-closed brand-safety gatekeeper. Returns (is_safe, score, reasons)."""
    text = " ".join(
        [signal.title, signal.summary, " ".join(signal.tags), signal.url or ""]
    ).lower()
    if not signal.title.strip():
        return False, 0.0, ["empty_title"]

    reasons: list[str] = []
    for category, patterns in _BLOCKED_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, text):
                reasons.append(f"blocked:{category}")
                break

    if reasons:
        return False, 0.0, reasons
    return True, 95.0, []


def compute_cliche_penalty(
    signal: RawSignal, extra_cliches: list[str] | None = None
) -> tuple[float, list[str]]:
    """Return (penalty, matched_terms) for overused/cliche topics."""
    text = f"{signal.title} {signal.summary} {' '.join(signal.tags)}".lower()
    terms: list[str] = list(DEFAULT_CLICHE_TERMS)
    if extra_cliches:
        for term in extra_cliches:
            clean = term.strip().lower()
            if clean and clean not in terms:
                terms.append(clean)

    matched = [term for term in terms if term in text]
    if not matched:
        return 0.0, []
    penalty = min(45.0, 25.0 + (len(matched) - 1) * 10.0)
    return penalty, matched


def _compute_topic_delta(signal: RawSignal, topic_deltas: dict[str, float] | None) -> float:
    if not topic_deltas:
        return 0.0
    text = f"{signal.title} {signal.summary}".lower()
    signal_tags = {t.strip().lower() for t in signal.tags if t.strip()}
    total_delta = 0.0
    for term, delta in topic_deltas.items():
        clean = term.strip().lower()
        if not clean:
            continue
        if clean in signal_tags or clean in text:
            total_delta += delta
    return max(-25.0, min(12.0, total_delta))


def score_signal(
    signal: RawSignal,
    *,
    topic_deltas: dict[str, float] | None = None,
    extra_cliches: list[str] | None = None,
) -> tuple[ScoreBreakdown, list[str]]:
    """Compute 5-axis ScoreBreakdown (fail-closed if brand_safety fails)."""
    is_safe, safety_score, reasons = check_brand_safety(signal)
    if not is_safe:
        return (
            ScoreBreakdown(
                outlier_signal=0.0,
                visual_hook_2s=0.0,
                escalation_climax=0.0,
                zero_cost_render_fit=0.0,
                brand_safety=0.0,
            ),
            reasons,
        )

    text = f"{signal.title} {signal.summary} {' '.join(signal.tags)}".lower()

    # 1. Outlier signal (0..100)
    outlier = 45.0
    if signal.outlier_ratio is not None:
        outlier = min(100.0, 50.0 + signal.outlier_ratio * 5.0)
    elif signal.upvotes is not None:
        outlier = min(100.0, 45.0 + (signal.upvotes / 100.0))
    elif signal.source == "curated_social_drop":
        outlier = 75.0
    elif signal.source in {"google_trends", "hacker_news"}:
        outlier = 68.0

    # 2. Visual hook within 2s (0..100)
    hook_hits = sum(
        1
        for kw in (
            "simulation",
            "physics",
            "3d",
            "visual",
            "shatter",
            "ring",
            "ball",
            "timelapse",
            "inside",
            "scale",
            "loop",
            "satisfying",
            "weird",
            "secret",
            "hidden",
        )
        if kw in text
    )
    visual_hook = min(100.0, 45.0 + hook_hits * 12.0)

    # 3. Escalation & climax arc (0..100)
    arc_hits = sum(
        1
        for kw in (
            "escape",
            "grow",
            "shrinking",
            "cascade",
            "escalat",
            "until",
            "faster",
            "collapse",
            "breakthrough",
            "vs",
            "how",
            "why",
            "what if",
            "?",
        )
        if kw in text
    )
    escalation = min(100.0, 40.0 + arc_hits * 14.0)

    # 4. Zero-cost render fit (0..100)
    asmr_hits = sum(1 for kws in _JUICY_KEYWORDS.values() for kw in kws if kw in text)
    explainer_hits = sum(
        1 for _, kws in _EXPLAINER_STYLE_KEYWORDS for kw in kws if kw in text
    )
    render_fit = min(100.0, 55.0 + max(asmr_hits, explainer_hits) * 12.0)

    cliche_penalty, _ = compute_cliche_penalty(signal, extra_cliches=extra_cliches)
    topic_delta = _compute_topic_delta(signal, topic_deltas)
    net_adjustment = topic_delta - cliche_penalty

    def _clamp(val: float) -> float:
        return round(max(0.0, min(100.0, val + net_adjustment)), 2)

    return (
        ScoreBreakdown(
            outlier_signal=_clamp(outlier),
            visual_hook_2s=_clamp(visual_hook),
            escalation_climax=_clamp(escalation),
            zero_cost_render_fit=_clamp(render_fit),
            brand_safety=safety_score,
        ),
        [],
    )


def route_signal(
    signal: RawSignal, *, styles_dir: Path | None = None
) -> tuple[Literal["juicy_asmr", "explainer_3d"], str]:
    """Route a safe RawSignal to either juicy_asmr or explainer_3d with a valid template_id."""
    text = f"{signal.title} {signal.summary} {' '.join(signal.tags)}".lower()

    best_juicy: tuple[str, int] = ("shrinking_ring_escape", 0)
    for tpl, kws in _JUICY_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in text)
        if hits > best_juicy[1]:
            best_juicy = (tpl, hits)

    is_asmr_source = any(
        tag in signal.source.lower() for tag in ("simulated", "oddlysatisfying")
    ) or ("asmr" in text or "satisfying" in text)

    available_styles = list_available_explainer_styles(styles_dir)
    best_explainer: tuple[str, int] = (
        "kurzgesagt-cosmos" if "kurzgesagt-cosmos" in available_styles else (
            available_styles[0] if available_styles else "kurzgesagt-cosmos"
        ),
        0,
    )
    for slug, kws in _EXPLAINER_STYLE_KEYWORDS:
        if available_styles and slug not in available_styles:
            continue
        hits = sum(1 for kw in kws if kw in text)
        if hits > best_explainer[1]:
            best_explainer = (slug, hits)

    if best_juicy[1] > best_explainer[1] or (is_asmr_source and best_explainer[1] == 0):
        return "juicy_asmr", best_juicy[0]
    return "explainer_3d", best_explainer[0]


def build_brief(
    signal: RawSignal,
    *,
    min_score: float = 50.0,
    styles_dir: Path | None = None,
    topic_deltas: dict[str, float] | None = None,
    extra_cliches: list[str] | None = None,
    use_llm: bool = True,
) -> ContentBrief | None:
    """Score, gatekeep, route, and package a RawSignal into a ContentBrief."""
    score, reasons = score_signal(
        signal, topic_deltas=topic_deltas, extra_cliches=extra_cliches
    )
    if reasons or score.brand_safety <= 0.0 or score.total < min_score:
        return None

    cliche_penalty, _ = compute_cliche_penalty(signal, extra_cliches=extra_cliches)
    target_engine, template_id = route_signal(signal, styles_dir=styles_dir)
    fp = compute_fingerprint(signal.title, target_engine, template_id)
    angle = generate_5w1h_angle(signal, use_llm=use_llm)

    if target_engine == "juicy_asmr":
        audio_spec = {"melody": "pentatonic_arpeggio", "target_lufs": -14.0}
        render_params = {"width": 1080, "height": 1920, "fps": 60, "duration_s": 20.0}
    else:
        audio_spec = {"voice": "neural_tts", "target_lufs": -14.0}
        render_params = {"aspect": "9:16", "fps": 60, "style_id": template_id}

    return ContentBrief(
        target_engine=target_engine,
        template_id=template_id,
        market=signal.market,
        hook_concept=angle["hook_concept"],
        escalation_arc=angle["escalation_arc"],
        climax_payoff=angle["climax_payoff"],
        curiosity_question=angle["curiosity_question"],
        angle_type=angle["angle_type"],
        script_beats=angle["script_beats"],
        cliche_penalty=cliche_penalty,
        audio_spec=audio_spec,
        render_params=render_params,
        sources=[signal],
        score=score,
        fingerprint=fp,
    )
