"""Creative, Anti-Repetition & Analytics Brain for satisfying physics videos."""

from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models.production import Output
from app.models.project import ProductionProject
from app.render.formats import list_formats
from app.render.satisfying_engine import SATISFYING_VARIANTS

VARIANT_FAMILIES: dict[str, str] = {
    fmt.name: fmt.family for fmt in list_formats()
}

PALETTES: tuple[str, ...] = (
    "obsidian_neon",
    "amber_brass",
    "arctic_glass",
    "sunset_terracotta",
)

HARMONIC_SCALES: tuple[str, ...] = (
    "pentatonic",
    "lydian",
    "dorian",
)

_COHESIVE_SCALES: dict[str, tuple[str, ...]] = {
    "obsidian_neon": ("dorian", "pentatonic", "lydian"),
    "amber_brass": ("lydian", "pentatonic", "dorian"),
    "arctic_glass": ("lydian", "dorian", "pentatonic"),
    "sunset_terracotta": ("pentatonic", "lydian", "dorian"),
}

_MIN_ANALYTICS_VIEWS = 1000
_HISTORY_LIMIT = 30
_UCB_EXPLORATION_C = 0.35

_FORBIDDEN_BRAND_SAFETY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(quiz|iq\s*test|only\s*1%|99%\s*fail|bet\s*you\s*can'?t)\b", re.IGNORECASE),
    re.compile(
        r"\b(can\s*you\s*guess|you\s*won'?t\s*believe|shocking|impossible)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(クイズ|99%が間違える|IQテスト|衝撃|信じられない)"),
    re.compile(r"\b(fuck|shit|bitch|porn|nsfw|suicide|kill\s*yourself)\b", re.IGNORECASE),
)


class SatisfyingPlan(BaseModel):
    """Creative and analytics-informed plan for the next satisfying physics render."""

    variant: str
    family: str
    seed: int
    palette: str
    harmonic_scale: str
    reason: str
    analytics_status: Literal["insufficient_data", "data_driven"]


@dataclass(frozen=True)
class _HistoryEntry:
    variant: str
    seed: int | None
    palette: str | None
    harmonic_scale: str | None
    views: int
    retention: float | None
    created_at: datetime


def check_brand_safety(text: str, *, raise_on_fail: bool = False) -> bool:
    """Fail-closed check rejecting quiz, clickbait, or unsafe wording."""
    cleaned = (text or "").strip()
    if not cleaned:
        if raise_on_fail:
            raise ValueError("Brand-safety check failed: empty text")
        return False
    for pattern in _FORBIDDEN_BRAND_SAFETY_PATTERNS:
        if pattern.search(cleaned):
            if raise_on_fail:
                raise ValueError(f"Brand-safety check failed: matched {pattern.pattern!r}")
            return False
    return True


def _extract_variant_from_meta(
    social_package: dict[str, Any] | None,
    brief_json: dict[str, Any] | None = None,
    qa_report: dict[str, Any] | None = None,
    fallback_text: str = "",
) -> str | None:
    for source in (social_package or {}, brief_json or {}, qa_report or {}):
        for key in ("variant", "satisfying_variant", "format_variant", "physics_mode"):
            val = source.get(key)
            if isinstance(val, str) and val in VARIANT_FAMILIES:
                return val
    lower_text = (fallback_text or "").lower()
    for variant in SATISFYING_VARIANTS:
        if variant in lower_text:
            return variant
    return None


def _normalize_retention(raw_val: Any) -> float | None:
    if raw_val is None:
        return None
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return None
    if val < 0.0:
        return None
    if val > 1.0:
        val = min(val / 100.0, 1.0)
    return val


def _extract_analytics(
    social_package: dict[str, Any] | None,
    qa_report: dict[str, Any] | None = None,
) -> tuple[int, float | None]:
    views = 0
    retention: float | None = None
    for source in (social_package or {}, qa_report or {}):
        analytics = source.get("analytics")
        candidates = [analytics] if isinstance(analytics, dict) else []
        candidates.append(source)
        for cand in candidates:
            if views == 0:
                for v_key in ("views", "view_count", "total_views"):
                    if v_key in cand and cand[v_key] is not None:
                        try:
                            views = max(0, int(cand[v_key]))
                            break
                        except (TypeError, ValueError):
                            pass
            if retention is None:
                for r_key in ("retention", "avg_retention", "retention_rate", "completion_rate"):
                    if r_key in cand:
                        retention = _normalize_retention(cand[r_key])
                        if retention is not None:
                            break
    return views, retention


def _load_recent_history(
    session: Session,
    channel_id: int,
    *,
    limit: int = _HISTORY_LIMIT,
    since: datetime | None = None,
) -> list[_HistoryEntry]:
    out_stmt = (
        select(Output)
        .where(Output.channel_id == channel_id)
        .order_by(Output.created_at.desc(), Output.id.desc())
        .limit(limit)
    )
    proj_stmt = (
        select(ProductionProject)
        .where(ProductionProject.channel_id == channel_id)
        .order_by(ProductionProject.created_at.desc(), ProductionProject.id.desc())
        .limit(limit)
    )
    if since is not None:
        out_stmt = out_stmt.where(Output.created_at >= since)
        proj_stmt = proj_stmt.where(ProductionProject.created_at >= since)

    outputs = list(session.scalars(out_stmt).all())
    projects = list(session.scalars(proj_stmt).all())

    seen_output_ids: set[int] = set()
    entries: list[_HistoryEntry] = []

    for out in outputs:
        seen_output_ids.add(out.id)
        pkg = out.social_package if isinstance(out.social_package, dict) else {}
        variant = _extract_variant_from_meta(pkg, fallback_text=out.path)
        if not variant:
            continue
        views, retention = _extract_analytics(pkg)
        entries.append(
            _HistoryEntry(
                variant=variant,
                seed=out.seed,
                palette=pkg.get("palette") if isinstance(pkg.get("palette"), str) else None,
                harmonic_scale=(
                    pkg.get("harmonic_scale")
                    if isinstance(pkg.get("harmonic_scale"), str)
                    else None
                ),
                views=views,
                retention=retention,
                created_at=out.created_at or datetime.utcnow(),
            )
        )

    for proj in projects:
        if proj.output_id is not None and proj.output_id in seen_output_ids:
            continue
        pkg = proj.social_package if isinstance(proj.social_package, dict) else {}
        brief = proj.brief_json if isinstance(proj.brief_json, dict) else {}
        qa = proj.qa_report if isinstance(proj.qa_report, dict) else {}
        variant = _extract_variant_from_meta(pkg, brief, qa, fallback_text=proj.series_slug)
        if not variant:
            continue
        raw_seed = brief.get("seed") if brief.get("seed") is not None else pkg.get("seed")
        try:
            proj_seed = int(raw_seed) if raw_seed is not None else None
        except (TypeError, ValueError):
            proj_seed = None
        views, retention = _extract_analytics(pkg, qa)
        entries.append(
            _HistoryEntry(
                variant=variant,
                seed=proj_seed,
                palette=pkg.get("palette") if isinstance(pkg.get("palette"), str) else None,
                harmonic_scale=(
                    pkg.get("harmonic_scale")
                    if isinstance(pkg.get("harmonic_scale"), str)
                    else None
                ),
                views=views,
                retention=retention,
                created_at=proj.created_at or datetime.utcnow(),
            )
        )

    entries.sort(key=lambda e: e.created_at, reverse=True)
    return entries[:limit]


def _pick_unique_seed(
    variant: str,
    requested_seed: int | None,
    used_pairs: set[tuple[str, int]],
    history_len: int,
) -> int:
    candidate = requested_seed if requested_seed is not None else (42 + history_len * 17)
    while (variant, candidate) in used_pairs:
        candidate += 1
    return candidate


def _pick_palette_and_scale(
    last_palette: str | None,
    last_scale: str | None,
    history_len: int,
) -> tuple[str, str]:
    rotated = [PALETTES[(i + history_len) % len(PALETTES)] for i in range(len(PALETTES))]
    palette = next((p for p in rotated if p != last_palette), rotated[0])
    scale_choices = _COHESIVE_SCALES.get(palette, HARMONIC_SCALES)
    scale = next((s for s in scale_choices if s != last_scale), scale_choices[0])
    return palette, scale


def select_next_satisfying_plan(
    session: Session,
    channel_id: int,
    *,
    preferred_variant: str | None = None,
    seed: int | None = None,
) -> SatisfyingPlan:
    """Select the next satisfying variant, seed, palette, and scale with anti-repetition."""
    if preferred_variant is not None and preferred_variant not in VARIANT_FAMILIES:
        raise ValueError(
            f"Unknown satisfying variant: {preferred_variant!r}. "
            f"Expected one of {SATISFYING_VARIANTS}"
        )

    history = _load_recent_history(session, channel_id, limit=_HISTORY_LIMIT)
    total_views = sum(item.views for item in history)
    analytics_status: Literal["insufficient_data", "data_driven"] = (
        "insufficient_data" if total_views < _MIN_ANALYTICS_VIEWS else "data_driven"
    )

    used_pairs = {
        (item.variant, item.seed) for item in history if item.seed is not None
    }
    last_variant = history[0].variant if history else None
    last_family = VARIANT_FAMILIES[last_variant] if last_variant else None
    last_palette = history[0].palette if history else None
    last_scale = history[0].harmonic_scale if history else None
    recent_window = {item.variant for item in history[:3]}

    if preferred_variant is not None:
        chosen_variant = preferred_variant
        reason = f"preferred_variant={preferred_variant} ({analytics_status})"
    else:
        candidates = [v for v in SATISFYING_VARIANTS if v != last_variant]
        counts: dict[str, int] = {v: 0 for v in SATISFYING_VARIANTS}
        views_by_var: dict[str, int] = {v: 0 for v in SATISFYING_VARIANTS}
        ret_by_var: dict[str, list[float]] = {v: [] for v in SATISFYING_VARIANTS}
        for item in history:
            counts[item.variant] = counts.get(item.variant, 0) + 1
            views_by_var[item.variant] = views_by_var.get(item.variant, 0) + item.views
            if item.retention is not None:
                ret_by_var.setdefault(item.variant, []).append(item.retention)

        if analytics_status == "insufficient_data":
            def _explore_key(v: str) -> tuple[int, int, int, int]:
                in_recent = 1 if v in recent_window else 0
                same_fam = 1 if VARIANT_FAMILIES[v] == last_family else 0
                return (in_recent, counts[v], same_fam, SATISFYING_VARIANTS.index(v))

            chosen_variant = min(candidates, key=_explore_key)
            reason = (
                f"anti_repetition_exploration: total_views={total_views} < {_MIN_ANALYTICS_VIEWS}; "
                f"avoided last_variant={last_variant}"
            )
        else:
            total_runs = max(1, len(history))
            avg_views_map = {
                v: (views_by_var[v] / counts[v] if counts[v] > 0 else 0.0)
                for v in SATISFYING_VARIANTS
            }
            max_log_views = max((math.log1p(val) for val in avg_views_map.values()), default=1.0)
            if max_log_views <= 0.0:
                max_log_views = 1.0

            scores: dict[str, float] = {}
            for v in candidates:
                n_v = counts[v]
                rets = ret_by_var.get(v, [])
                avg_ret = sum(rets) / len(rets) if rets else 0.5
                norm_views = math.log1p(avg_views_map[v]) / max_log_views
                reward = 0.6 * avg_ret + 0.4 * norm_views
                ucb_bonus = _UCB_EXPLORATION_C * math.sqrt(math.log(total_runs + 1.0) / (n_v + 1.0))
                recency_penalty = 0.15 if v in recent_window else 0.0
                scores[v] = reward + ucb_bonus - recency_penalty

            chosen_variant = max(
                candidates,
                key=lambda v: (scores[v], -SATISFYING_VARIANTS.index(v)),
            )
            reason = (
                f"ucb_bandit_top_score={scores[chosen_variant]:.3f} "
                f"(total_views={total_views}, avoided={last_variant})"
            )

    chosen_seed = _pick_unique_seed(chosen_variant, seed, used_pairs, len(history))
    palette, harmonic_scale = _pick_palette_and_scale(last_palette, last_scale, len(history))

    return SatisfyingPlan(
        variant=chosen_variant,
        family=VARIANT_FAMILIES[chosen_variant],
        seed=chosen_seed,
        palette=palette,
        harmonic_scale=harmonic_scale,
        reason=reason,
        analytics_status=analytics_status,
    )


def _resolve_ffmpeg_bin() -> str:
    try:
        return str(get_settings().resolve_ffmpeg())
    except Exception:
        return "ffmpeg"


def _extract_keyframes(video_path: Path, variant: str, thumbs_dir: Path) -> dict[str, str]:
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    try:
        duration_s = float(ff.probe(video_path).duration)
    except Exception:
        duration_s = 10.0
    if duration_s <= 0.0:
        duration_s = 10.0

    t_sparse = max(0.1, round(duration_s * 0.15, 3))
    t_climax = max(t_sparse + 0.2, round(duration_s * 0.55, 3))
    t_finale = max(t_climax + 0.2, round(duration_s * 0.90, 3))
    if duration_s > 0.6:
        t_finale = min(t_finale, round(duration_s - 0.1, 3))

    ffmpeg_bin = _resolve_ffmpeg_bin()
    timestamps = {
        "sparse": t_sparse,
        "climax": t_climax,
        "finale": t_finale,
    }
    out_paths: dict[str, str] = {}
    for key, ts in timestamps.items():
        thumb_path = thumbs_dir / f"{variant}_{key}.png"
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(thumb_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not thumb_path.exists() or thumb_path.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg thumbnail extraction failed for {key}: {proc.stderr}")
        out_paths[key] = str(thumb_path)
    return out_paths


def _stat_int(sim_stats: Any, attr: str, default: int) -> int:
    if sim_stats is None:
        return default
    if isinstance(sim_stats, dict):
        val = sim_stats.get(attr, default)
    else:
        val = getattr(sim_stats, attr, default)
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _build_packaging_candidates(
    variant: str,
    lang: str,
    sim_stats: Any,
    thumbnails: dict[str, str],
) -> list[dict[str, Any]]:
    spawned = _stat_int(sim_stats, "total_spawned", 36)
    collisions = _stat_int(sim_stats, "collision_count", 250)
    in_bins = _stat_int(sim_stats, "in_bins", spawned)

    en_specs: dict[str, dict[str, Any]] = {
        "galton_classic_pins": {
            "noun": "Galton Pin Cascade",
            "mech": "bell-curve distribution across beveled pins",
            "tags": ["#galtonboard", "#physicssimulation", "#satisfying", "#asmr"],
        },
        "galton_rotating_windmills": {
            "noun": "Rotating Windmill Galton Board",
            "mech": "spinning blades deflecting falling spheres into symmetry",
            "tags": ["#windmillphysics", "#physicssimulation", "#satisfying", "#asmr"],
        },
        "marble_plinko_funnels": {
            "noun": "Plinko Funnel Marble Run",
            "mech": "tiered funnels guiding marbles through rhythmic drops",
            "tags": ["#marblerun", "#plinko", "#satisfying", "#asmr"],
        },
        "marble_rotating_gears": {
            "noun": "Interlocking Gear Marble Track",
            "mech": "synchronized rotating gears carrying marbles to the finish",
            "tags": ["#gears", "#marblerun", "#satisfying", "#asmr"],
        },
        "sand_hourglass_strata": {
            "noun": "Layered Sand Hourglass Strata",
            "mech": "mineral grains settling into crisp geological bands",
            "tags": ["#sandart", "#hourglass", "#satisfying", "#asmr"],
        },
        "sand_twin_vortex_chambers": {
            "noun": "Twin Vortex Sand Chambers",
            "mech": "dual swirling chambers draining into balanced strata",
            "tags": ["#sandphysics", "#vortex", "#satisfying", "#asmr"],
        },
        "pendulum_wave_chimes": {
            "noun": "Harmonic Pendulum Wave Chimes",
            "mech": "phase-shifted pendulums syncing into geometric waves",
            "tags": ["#pendulumwave", "#physicssimulation", "#satisfying", "#asmr"],
        },
        "domino_chain_cascade": {
            "noun": "Precision Domino Chain Cascade",
            "mech": "curved dominoes toppling in a continuous acoustic wave",
            "tags": ["#dominoes", "#chainreaction", "#satisfying", "#asmr"],
        },
    }
    ja_specs: dict[str, dict[str, Any]] = {
        "galton_classic_pins": {
            "noun": "ゴルトンボード物理シミュレーション",
            "mech": "ピンを弾きながら正規分布へと収束する球の動き",
            "tags": ["#ゴルトンボード", "#物理演算", "#癒やし", "#ASMR"],
        },
        "galton_rotating_windmills": {
            "noun": "回転風車ゴルトンボード",
            "mech": "回転する羽根が球の軌道をリズミカルに導く構造",
            "tags": ["#物理シミュレーション", "#回転風車", "#癒やし", "#ASMR"],
        },
        "marble_plinko_funnels": {
            "noun": "多段ファンネル・マーブルラン",
            "mech": "漏斗と傾斜レールを滑らかに通り抜けるビー玉の連続軌道",
            "tags": ["#マーブルラン", "#物理演算", "#心地よい", "#ASMR"],
        },
        "marble_rotating_gears": {
            "noun": "連動ギア・マーブルトラック",
            "mech": "噛み合う歯車に乗って運ばれるビー玉の精密な流れ",
            "tags": ["#歯車", "#マーブルラン", "#物理演算", "#ASMR"],
        },
        "sand_hourglass_strata": {
            "noun": "砂時計の地層シミュレーション",
            "mech": "色とりどりの砂粒が美しい水平の縞模様を積み上げる様子",
            "tags": ["#砂時計", "#サンドアート", "#癒やし", "#ASMR"],
        },
        "sand_twin_vortex_chambers": {
            "noun": "ツイン渦巻き砂チャンバー",
            "mech": "2つの渦巻き室から流れ落ちる砂が静かに層を作る過程",
            "tags": ["#砂の物理", "#サンドアート", "#心地よい", "#ASMR"],
        },
        "pendulum_wave_chimes": {
            "noun": "ハーモニック・ペンデュラムウェーブ",
            "mech": "位相のずれた振り子が幾何学的な波を描きシンクロする瞬間",
            "tags": ["#振り子の波", "#物理演算", "#心地よい", "#ASMR"],
        },
        "domino_chain_cascade": {
            "noun": "精密ドミノ連鎖カスケード",
            "mech": "曲線状に並んだドミノが連続的な音色とともに倒れていく様子",
            "tags": ["#ドミノ倒し", "#連鎖反応", "#物理演算", "#ASMR"],
        },
    }

    if lang == "ja":
        spec = ja_specs.get(
            variant,
            {
                "noun": variant.replace("_", " ").title(),
                "mech": "滑らかな60fps物理シミュレーション",
                "tags": ["#物理演算", "#癒やし", "#ASMR"],
            },
        )
        raw_candidates = [
            {
                "angle": "mechanics",
                "title": f"{spec['noun']}｜{spawned}個の粒子が描く精密な軌道",
                "description": (
                    f"{spec['mech']}を60fps物理演算で再現。"
                    f"{collisions}回の衝突音が心地よく響きます。"
                ),
                "hashtags": spec["tags"],
                "thumbnail_key": "sparse",
            },
            {
                "angle": "sensory",
                "title": f"【物理ASMR】{spec['noun']}の連続衝突ハーモニー",
                "description": (
                    f"{spawned}個すべてが着地するまでの穏やかなリズムと"
                    "視覚的な秩序をお楽しみください。"
                ),
                "hashtags": spec["tags"],
                "thumbnail_key": "climax",
            },
            {
                "angle": "precision",
                "title": f"{spec['noun']}・{in_bins}個収束のフィナーレ",
                "description": (
                    "開始から完結まで途切れない物理シミュレーション。"
                    f"{spec['mech']}を記録。"
                ),
                "hashtags": spec["tags"],
                "thumbnail_key": "finale",
            },
        ]
    else:
        spec = en_specs.get(
            variant,
            {
                "noun": variant.replace("_", " ").title(),
                "mech": "smooth 60fps physics motion and harmonic collisions",
                "tags": ["#physicssimulation", "#satisfying", "#asmr"],
            },
        )
        raw_candidates = [
            {
                "angle": "mechanics",
                "title": f"{spec['noun']} · {spawned} Bodies in 60fps Physics",
                "description": f"Watch {spec['mech']} across {collisions} tuned collisions.",
                "hashtags": spec["tags"],
                "thumbnail_key": "sparse",
            },
            {
                "angle": "sensory",
                "title": f"Harmonic {spec['noun']} · Clean Physics ASMR",
                "description": (
                    f"Smooth 60fps motion and pitched collision audio as all "
                    f"{spawned} bodies settle."
                ),
                "hashtags": spec["tags"],
                "thumbnail_key": "climax",
            },
            {
                "angle": "precision",
                "title": f"{spec['noun']} · Full {in_bins}-Body Convergence",
                "description": f"From sparse release to balanced finale: {spec['mech']}.",
                "hashtags": spec["tags"],
                "thumbnail_key": "finale",
            },
        ]

    candidates: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_candidates):
        check_brand_safety(item["title"], raise_on_fail=True)
        check_brand_safety(item["description"], raise_on_fail=True)
        for tag in item["hashtags"]:
            check_brand_safety(tag, raise_on_fail=True)
        t_key = item["thumbnail_key"]
        candidates.append(
            {
                "index": idx,
                "angle": item["angle"],
                "title": item["title"],
                "description": item["description"],
                "hashtags": item["hashtags"],
                "thumbnail_key": t_key,
                "thumbnail_path": thumbnails[t_key],
            }
        )
    return candidates


def generate_packaging_options(
    video_path: Path,
    variant: str,
    language: str,
    sim_stats: Any,
    out_dir: Path,
) -> dict[str, Any]:
    """Extract 3 FFmpeg thumbnails and generate 3 brand-safe EN/JA packaging candidates."""
    if variant not in VARIANT_FAMILIES:
        raise ValueError(f"Unknown satisfying variant: {variant!r}")

    lang = (language or "en").strip().lower()[:2]
    if lang not in ("en", "ja"):
        lang = "en"

    src_video = Path(video_path)
    target_dir = Path(out_dir)
    thumbnails = _extract_keyframes(src_video, variant, target_dir / "thumbs")
    candidates = _build_packaging_candidates(variant, lang, sim_stats, thumbnails)

    return {
        "variant": variant,
        "family": VARIANT_FAMILIES[variant],
        "language": lang,
        "thumbnails": thumbnails,
        "candidates": candidates,
        "brand_safety_passed": True,
    }


def build_weekly_format_report(session: Session, channel_id: int) -> dict[str, Any]:
    """Aggregate 7-day per-variant performance and emit keep/explore/pause/insufficient_data."""
    since = datetime.utcnow() - timedelta(days=7)
    history = _load_recent_history(session, channel_id, limit=500, since=since)

    grouped: dict[str, list[_HistoryEntry]] = {}
    for item in history:
        grouped.setdefault(item.variant, []).append(item)

    total_videos = len(history)
    total_views = sum(item.views for item in history)
    all_rets = [item.retention for item in history if item.retention is not None]
    overall_avg_ret = (sum(all_rets) / len(all_rets)) if all_rets else 0.0
    channel_avg_views = (total_views / total_videos) if total_videos > 0 else 0.0

    variants_report: dict[str, dict[str, Any]] = {}
    for variant, items in grouped.items():
        v_count = len(items)
        v_views = sum(i.views for i in items)
        v_rets = [i.retention for i in items if i.retention is not None]
        v_avg_ret = (sum(v_rets) / len(v_rets)) if v_rets else 0.0
        v_avg_views = v_views / v_count if v_count > 0 else 0.0

        if total_views < _MIN_ANALYTICS_VIEWS:
            rec = "insufficient_data"
        elif v_avg_ret >= 0.55 and v_avg_views >= channel_avg_views:
            rec = "keep"
        elif v_count >= 3 and v_avg_ret < 0.35 and v_avg_views < channel_avg_views * 0.6:
            rec = "pause"
        else:
            rec = "explore"

        variants_report[variant] = {
            "family": VARIANT_FAMILIES[variant],
            "video_count": v_count,
            "total_views": v_views,
            "avg_retention": round(v_avg_ret, 4),
            "recommendation": rec,
        }

    if total_views < _MIN_ANALYTICS_VIEWS:
        overall_rec = "insufficient_data"
    elif overall_avg_ret >= 0.55:
        overall_rec = "keep"
    elif overall_avg_ret < 0.35 and total_videos >= 3:
        overall_rec = "pause"
    else:
        overall_rec = "explore"

    return {
        "channel_id": channel_id,
        "window_days": 7,
        "total_videos": total_videos,
        "total_views": total_views,
        "avg_retention": round(overall_avg_ret, 4),
        "analytics_status": (
            "insufficient_data" if total_views < _MIN_ANALYTICS_VIEWS else "data_driven"
        ),
        "recommendation": overall_rec,
        "variants": variants_report,
    }
