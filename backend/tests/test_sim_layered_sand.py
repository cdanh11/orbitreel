"""Fail-before -> pass-after tests for layered colored sand physics simulations."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.render.sim_layered_sand import SAND_VARIANTS, render_sand_variant
from app.services.physics_qa import run_physics_qa


def test_sand_variants_exported() -> None:
    assert SAND_VARIANTS == ("sand_hourglass_strata", "sand_twin_vortex_chambers")


def test_invalid_variant_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown sand variant"):
        render_sand_variant(
            "nonexistent_sand",
            out_path=tmp_path / "invalid.mp4",
            width=360,
            height=640,
            fps=30,
            duration_s=8.0,
        )


@pytest.mark.parametrize("variant", SAND_VARIANTS)
@pytest.mark.parametrize("duration_s", [8.0, 20.0])
def test_sand_variant_passes_physics_qa(
    variant: str, duration_s: float, tmp_path: Path
) -> None:
    out_mp4 = tmp_path / f"{variant}_{int(duration_s)}s.mp4"
    result_path, stats = render_sand_variant(
        variant,
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=duration_s,
    )
    assert result_path == out_mp4
    assert result_path.exists()

    # 400+ real pymunk micro-grains, all accounted for and drained clean
    assert stats.total_spawned >= 400
    assert stats.stuck_count == 0
    assert stats.max_overlap_ratio <= 0.18
    assert stats.collision_count > 0
    assert stats.in_bins + stats.active + stats.exited_trapdoor == stats.total_spawned
    assert stats.exited_trapdoor == stats.total_spawned

    report = run_physics_qa(
        result_path,
        stats,
        expected_width=360,
        expected_height=640,
        expected_fps=30,
    )
    assert report.passed is True, f"QA failed for {variant}: {report.failures} | {report.metrics}"
    assert report.checks["ball_conservation"] is True
    assert report.checks["no_interpenetration"] is True
    assert report.checks["no_stuck_bodies"] is True
    assert report.checks["no_frozen_screen"] is True
    assert report.checks["audio_lufs_and_peak"] is True
    assert report.checks["native_resolution_fps"] is True
