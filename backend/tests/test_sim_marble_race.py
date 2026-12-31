"""Tests for obstacle marble race variants (240Hz pymunk + 6-gate physics QA)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.render.sim_marble_race import MARBLE_VARIANTS, render_marble_variant
from app.services.physics_qa import run_physics_qa


def test_marble_variants_exported_and_rejects_unknown(tmp_path: Path) -> None:
    assert MARBLE_VARIANTS == ("marble_plinko_funnels", "marble_rotating_gears")
    with pytest.raises(ValueError, match="Unknown marble variant"):
        render_marble_variant(
            "unknown_variant",
            out_path=tmp_path / "bad.mp4",
            width=360,
            height=640,
            fps=30,
            duration_s=2.0,
        )


@pytest.mark.parametrize(
    ("variant", "seed"),
    [
        ("marble_plinko_funnels", 42),
        ("marble_rotating_gears", 77),
    ],
)
def test_marble_variant_passes_6_gate_physics_qa(
    tmp_path: Path, variant: str, seed: int
) -> None:
    out_mp4 = tmp_path / f"{variant}.mp4"
    result_path, stats = render_marble_variant(
        variant,
        seed=seed,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
    )

    assert result_path == out_mp4
    assert out_mp4.exists()
    assert stats.total_spawned == 8
    assert stats.stuck_count == 0
    assert stats.max_overlap_ratio <= 0.18
    assert stats.in_bins + stats.active + stats.exited_trapdoor == stats.total_spawned
    assert stats.collision_count > 10
    assert stats.exited_trapdoor == 8

    report = run_physics_qa(
        out_mp4,
        stats,
        expected_width=360,
        expected_height=640,
        expected_fps=30,
    )
    assert report.passed is True, f"{variant} failed QA: {report.failures} | {report.metrics}"
