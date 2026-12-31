"""Fail-before -> pass-after tests for unified satisfying physics engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.render.satisfying_engine import SATISFYING_VARIANTS, render_satisfying_video
from app.services.physics_qa import PhysicsQAReport, PhysicsSimStats


def test_satisfying_variants_exported_and_rejects_unknown(tmp_path: Path) -> None:
    """All 6 satisfying variants are exported and unknown names raise ValueError."""
    assert SATISFYING_VARIANTS == (
        "galton_classic_pins",
        "galton_rotating_windmills",
        "marble_plinko_funnels",
        "marble_rotating_gears",
        "sand_hourglass_strata",
        "sand_twin_vortex_chambers",
    )
    with pytest.raises(ValueError, match="Unknown satisfying variant"):
        render_satisfying_video(
            "unknown_satisfying_variant",
            seed=42,
            out_path=tmp_path / "bad.mp4",
            width=360,
            height=640,
            fps=30,
            duration_s=8.0,
        )


@pytest.mark.parametrize(
    ("variant", "renderer_attr"),
    [
        ("galton_classic_pins", "render_galton_variant"),
        ("galton_rotating_windmills", "render_galton_variant"),
        ("marble_plinko_funnels", "render_marble_variant"),
        ("marble_rotating_gears", "render_marble_variant"),
        ("sand_hourglass_strata", "render_sand_variant"),
        ("sand_twin_vortex_chambers", "render_sand_variant"),
    ],
)
def test_render_satisfying_video_dispatches_and_runs_qa(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    variant: str,
    renderer_attr: str,
) -> None:
    """Each variant dispatches to its sim module and automatically runs physics QA."""
    import app.render.satisfying_engine as engine

    out_mp4 = tmp_path / f"{variant}.mp4"
    dummy_stats = PhysicsSimStats(
        total_spawned=10,
        in_bins=0,
        active=0,
        exited_trapdoor=10,
        max_overlap_ratio=0.05,
        stuck_count=0,
        collision_count=25,
    )
    dummy_report = PhysicsQAReport(
        passed=True,
        checks={
            "ball_conservation": True,
            "no_interpenetration": True,
            "no_stuck_bodies": True,
            "no_frozen_screen": True,
            "audio_lufs_and_peak": True,
            "native_resolution_fps": True,
        },
        metrics={"width": 360, "height": 640, "fps": 30.0},
    )
    recorded_calls: list[dict[str, object]] = []

    def fake_renderer(
        v: str,
        *,
        seed: int = 42,
        out_path: Path,
        width: int = 1080,
        height: int = 1920,
        fps: int = 60,
        duration_s: float = 20.0,
    ) -> tuple[Path, PhysicsSimStats]:
        recorded_calls.append(
            {
                "renderer": renderer_attr,
                "variant": v,
                "seed": seed,
                "out_path": out_path,
                "width": width,
                "height": height,
                "fps": fps,
                "duration_s": duration_s,
            }
        )
        return out_path, dummy_stats

    def fake_qa(
        video_path: Path,
        sim_stats: PhysicsSimStats,
        expected_width: int = 1080,
        expected_height: int = 1920,
        expected_fps: int = 60,
    ) -> PhysicsQAReport:
        assert video_path == out_mp4
        assert sim_stats is dummy_stats
        assert expected_width == 360
        assert expected_height == 640
        assert expected_fps == 30
        return dummy_report

    monkeypatch.setattr(engine, renderer_attr, fake_renderer)
    monkeypatch.setattr(engine, "run_physics_qa", fake_qa)

    video_path, stats, report = render_satisfying_video(
        variant,
        seed=77,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
    )

    assert len(recorded_calls) == 1
    assert recorded_calls[0]["variant"] == variant
    assert recorded_calls[0]["seed"] == 77
    assert video_path == out_mp4
    assert stats is dummy_stats
    assert report is dummy_report


def test_render_satisfying_video_end_to_end(tmp_path: Path) -> None:
    """End-to-end smoke test rendering a real MP4 and passing all 6 QA gates."""
    out_mp4 = tmp_path / "e2e_galton.mp4"
    video_path, stats, report = render_satisfying_video(
        "galton_classic_pins",
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
    )
    assert video_path == out_mp4
    assert video_path.exists()
    assert isinstance(stats, PhysicsSimStats)
    assert isinstance(report, PhysicsQAReport)
    assert report.passed is True, f"QA failed: {report.failures} | {report.metrics}"
