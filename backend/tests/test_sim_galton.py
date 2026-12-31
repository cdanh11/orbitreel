"""Fail-before -> pass-after tests for Galton physics simulation variants."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.render.sim_galton import GALTON_VARIANTS, render_galton_variant
from app.services.physics_qa import PhysicsSimStats, run_physics_qa


def test_galton_variants_exported(tmp_path: Path) -> None:
    """Both mechanically distinct Galton variants are exported and invalid names fail."""
    assert GALTON_VARIANTS == ("galton_classic_pins", "galton_rotating_windmills")
    with pytest.raises(ValueError):
        render_galton_variant(
            "unknown_variant",
            seed=42,
            out_path=tmp_path / "bad.mp4",
            width=360,
            height=640,
            fps=30,
            duration_s=8.0,
        )


@pytest.mark.parametrize("variant", GALTON_VARIANTS)
def test_galton_variant_passes_physics_qa(tmp_path: Path, variant: str) -> None:
    """Each Galton variant renders a valid MP4 passing all 6 physics_qa gates."""
    out_mp4 = tmp_path / f"{variant}.mp4"
    result_path, stats = render_galton_variant(
        variant,
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
    )

    assert result_path == out_mp4
    assert result_path.exists()
    assert isinstance(stats, PhysicsSimStats)
    assert stats.total_spawned > 0
    assert stats.stuck_count == 0
    assert stats.max_overlap_ratio <= 0.18
    assert stats.collision_count > 0
    assert stats.exited_trapdoor > 0
    assert stats.in_bins + stats.active + stats.exited_trapdoor == stats.total_spawned

    report = run_physics_qa(
        result_path,
        stats,
        expected_width=360,
        expected_height=640,
        expected_fps=30,
    )
    assert report.passed is True, (
        f"{variant} failed physics_qa: {report.failures} | {report.metrics}"
    )
