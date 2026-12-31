"""Fail-before -> pass-after tests for satisfying_brain."""

from __future__ import annotations

import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.content import Channel
from app.models.production import Output, OutputStatus
from app.models.project import ProductionProject, ProjectStatus
from app.render.satisfying_engine import SATISFYING_VARIANTS
from app.services.physics_qa import PhysicsSimStats
from app.services.satisfying_brain import (
    HARMONIC_SCALES,
    PALETTES,
    SatisfyingPlan,
    build_weekly_format_report,
    check_brand_safety,
    generate_packaging_options,
    select_next_satisfying_plan,
)


def _create_channel(session: Session, name: str = "Test Satisfying") -> Channel:
    slug = name.lower().replace(" ", "-")
    ch = Channel(name=name, slug=slug, language="en", niche="satisfying")
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def _make_dummy_mp4(path: Path, duration_s: float = 3.0) -> Path:
    """Create a tiny valid MP4 with FFmpeg for thumbnail extraction tests."""
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration_s}:size=360x640:rate=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"ffmpeg failed: {proc.stderr}"
    return path


def test_select_next_plan_anti_repetition_and_insufficient_data(
    session: Session,
) -> None:
    """Enforces no back-to-back variant, no duplicate (variant, seed), and <1000 views flag."""
    ch = _create_channel(session)

    # Seed 3 recent outputs with low views (< 1000 total)
    recent_variants = [
        ("galton_classic_pins", 42, 120, 0.55),
        ("marble_plinko_funnels", 77, 150, 0.60),
        ("sand_hourglass_strata", 99, 200, 0.65),
    ]
    base_time = datetime.utcnow() - timedelta(hours=10)
    for idx, (variant, seed_val, views, retention) in enumerate(recent_variants):
        out = Output(
            channel_id=ch.id,
            path=f"out/{variant}_{seed_val}.mp4",
            status=OutputStatus.DRAFT.value,
            seed=seed_val,
            social_package={
                "variant": variant,
                "palette": "obsidian_neon",
                "harmonic_scale": "pentatonic",
                "analytics": {"views": views, "retention": retention},
            },
            created_at=base_time + timedelta(hours=idx),
        )
        session.add(out)
    session.commit()

    plan = select_next_satisfying_plan(session, ch.id)
    assert isinstance(plan, SatisfyingPlan)
    assert plan.variant in SATISFYING_VARIANTS
    assert plan.variant != "sand_hourglass_strata"  # No back-to-back identical variant
    assert plan.palette in PALETTES
    assert plan.harmonic_scale in HARMONIC_SCALES
    assert plan.analytics_status == "insufficient_data"
    assert plan.reason

    # Requesting a preferred_variant with an already-used seed must avoid duplicate (variant, seed)
    plan_dup_seed = select_next_satisfying_plan(
        session,
        ch.id,
        preferred_variant="galton_classic_pins",
        seed=42,
    )
    assert plan_dup_seed.variant == "galton_classic_pins"
    assert plan_dup_seed.seed != 42


def test_select_next_plan_data_driven_ucb_bandit(session: Session) -> None:
    """When views >= 1000, analytics_status is data_driven and UCB prefers top performers."""
    ch = _create_channel(session, name="Data Driven Channel")
    base_time = datetime.utcnow() - timedelta(days=2)

    # Create history with >= 1000 views where marble_rotating_gears has highest views & retention
    # and sand_twin_vortex_chambers was the very last one used (so it's excluded back-to-back).
    rows = [
        ("galton_classic_pins", 11, 200, 0.30),
        ("galton_rotating_windmills", 12, 220, 0.32),
        ("marble_plinko_funnels", 13, 250, 0.35),
        ("marble_rotating_gears", 14, 1500, 0.88),
        ("sand_hourglass_strata", 15, 180, 0.28),
        ("sand_twin_vortex_chambers", 16, 190, 0.29),
    ]
    for idx, (variant, seed_val, views, retention) in enumerate(rows):
        proj = ProductionProject(
            channel_id=ch.id,
            title=f"Proj {variant}",
            status=ProjectStatus.APPROVED.value,
            brief_json={"variant": variant, "seed": seed_val},
            social_package={
                "variant": variant,
                "analytics": {"views": views, "retention": retention},
            },
            created_at=base_time + timedelta(hours=idx),
        )
        session.add(proj)
    session.commit()

    plan = select_next_satisfying_plan(session, ch.id)
    assert plan.analytics_status == "data_driven"
    assert plan.variant != "sand_twin_vortex_chambers"
    assert plan.variant == "marble_rotating_gears"


def test_generate_packaging_options_en_and_ja_and_brand_safety(tmp_path: Path) -> None:
    """Extracts 3 FFmpeg thumbnails and generates 3 brand-safe EN/JA packaging options."""
    video_path = _make_dummy_mp4(tmp_path / "sim.mp4", duration_s=3.0)
    stats = PhysicsSimStats(
        total_spawned=36,
        in_bins=36,
        active=0,
        exited_trapdoor=36,
        max_overlap_ratio=0.05,
        stuck_count=0,
        collision_count=1240,
    )

    for lang in ("en", "ja"):
        out_dir = tmp_path / f"pkg_{lang}"
        pkg = generate_packaging_options(
            video_path=video_path,
            variant="galton_classic_pins",
            language=lang,
            sim_stats=stats,
            out_dir=out_dir,
        )
        assert pkg["brand_safety_passed"] is True
        thumbs = pkg["thumbnails"]
        assert set(thumbs.keys()) == {"sparse", "climax", "finale"}
        for key, thumb_str in thumbs.items():
            thumb_p = Path(thumb_str)
            assert thumb_p.exists(), f"Missing {key} thumbnail"
            assert thumb_p.parent == out_dir / "thumbs"
            assert thumb_p.stat().st_size > 0

        candidates = pkg["candidates"]
        assert len(candidates) == 3
        for cand in candidates:
            assert cand["title"]
            assert cand["description"]
            assert len(cand["hashtags"]) >= 3
            assert check_brand_safety(cand["title"]) is True
            assert check_brand_safety(cand["description"]) is True

    # Fail-closed brand safety check rejects quiz/clickbait wording
    with pytest.raises(ValueError, match="Brand-safety"):
        check_brand_safety(
            "99% FAIL this IQ test quiz! You won't believe what happens!",
            raise_on_fail=True,
        )
    assert check_brand_safety("Can you guess which marble wins? Quiz time!") is False


def test_build_weekly_format_report_insufficient_and_data_driven(
    session: Session,
) -> None:
    """Aggregates 7-day per-variant stats and emits insufficient_data or keep/explore/pause."""
    ch_low = _create_channel(session, name="Low Views")
    session.add(
        Output(
            channel_id=ch_low.id,
            path="out/g1.mp4",
            seed=1,
            social_package={
                "variant": "galton_classic_pins",
                "analytics": {"views": 400, "retention": 0.6},
            },
        )
    )
    session.commit()

    low_report = build_weekly_format_report(session, ch_low.id)
    assert low_report["total_views"] == 400
    assert low_report["recommendation"] == "insufficient_data"
    assert low_report["variants"]["galton_classic_pins"]["recommendation"] == "insufficient_data"

    ch_high = _create_channel(session, name="High Views")
    samples = [
        ("galton_classic_pins", 1, 2000, 0.72),
        ("galton_classic_pins", 2, 2200, 0.76),
        ("sand_hourglass_strata", 3, 200, 0.22),
        ("sand_hourglass_strata", 4, 210, 0.25),
        ("sand_hourglass_strata", 5, 190, 0.24),
        ("marble_plinko_funnels", 6, 1100, 0.45),
    ]
    for variant, seed_val, views, retention in samples:
        session.add(
            Output(
                channel_id=ch_high.id,
                path=f"out/{variant}_{seed_val}.mp4",
                seed=seed_val,
                social_package={
                    "variant": variant,
                    "analytics": {"views": views, "retention": retention},
                },
            )
        )
    session.commit()

    high_report = build_weekly_format_report(session, ch_high.id)
    assert high_report["total_views"] == 5900
    assert high_report["total_videos"] == 6
    assert high_report["analytics_status"] == "data_driven"
    assert high_report["variants"]["galton_classic_pins"]["recommendation"] == "keep"
    assert high_report["variants"]["sand_hourglass_strata"]["recommendation"] == "pause"
    assert high_report["variants"]["marble_plinko_funnels"]["recommendation"] == "explore"
