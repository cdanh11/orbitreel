"""Fail-before -> pass-after tests for FormatRegistry, refactored engine, and new 240Hz sims."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from app.render.formats import (
    FormatRegistry,
    SatisfyingFormat,
    clear_custom_formats,
    get_format,
    list_formats,
    register_format,
)
from app.render.satisfying_engine import SATISFYING_VARIANTS, render_satisfying_video
from app.render.sim_pendulum_domino import PENDULUM_DOMINO_VARIANTS, render_pendulum_domino_variant
from app.services.physics_qa import PhysicsQAReport, PhysicsSimStats, run_physics_qa

EXPECTED_BUILTIN_FORMATS: tuple[str, ...] = (
    "galton_classic_pins",
    "galton_rotating_windmills",
    "marble_plinko_funnels",
    "marble_rotating_gears",
    "sand_hourglass_strata",
    "sand_twin_vortex_chambers",
    "pendulum_wave_chimes",
    "domino_chain_cascade",
)


def test_registry_has_all_8_builtin_formats() -> None:
    """All 8 built-in formats are auto-registered with valid metadata."""
    clear_custom_formats()
    formats = list_formats()
    names = tuple(fmt.name for fmt in formats)
    assert len(names) == 8
    assert names == EXPECTED_BUILTIN_FORMATS
    assert SATISFYING_VARIANTS == EXPECTED_BUILTIN_FORMATS
    assert PENDULUM_DOMINO_VARIANTS == ("pendulum_wave_chimes", "domino_chain_cascade")

    for name in EXPECTED_BUILTIN_FORMATS:
        fmt = get_format(name)
        assert isinstance(fmt, SatisfyingFormat)
        assert fmt.name == name
        assert fmt.family
        assert fmt.description
        assert len(fmt.default_palette) >= 2
        assert callable(fmt.render)


def test_register_9th_custom_format_zero_core_edits(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Registering a 9th custom format dispatches through satisfying_engine with zero core edits."""
    import app.render.satisfying_engine as engine

    clear_custom_formats()
    assert len(list_formats()) == 8

    @dataclass(frozen=True)
    class _CustomRingFormat:
        name: str = "custom_orbital_rings"
        family: str = "custom"
        description: str = "Custom 9th format for zero-edit plugin verification"
        default_palette: tuple[tuple[int, int, int], ...] = ((120, 220, 255), (255, 180, 90))

        def render(
            self,
            variant: str,
            *,
            seed: int = 42,
            out_path: Path,
            width: int = 1080,
            height: int = 1920,
            fps: int = 60,
            duration_s: float = 20.0,
        ) -> tuple[Path, PhysicsSimStats]:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(b"fake-mp4")
            return out_path, PhysicsSimStats(
                total_spawned=5,
                in_bins=0,
                active=0,
                exited_trapdoor=5,
                max_overlap_ratio=0.01,
                stuck_count=0,
                collision_count=12,
            )

    try:
        register_format(_CustomRingFormat())
        assert len(list_formats()) == 9
        assert get_format("custom_orbital_rings").family == "custom"

        fake_report = PhysicsQAReport(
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
        monkeypatch.setattr(engine, "run_physics_qa", lambda *a, **kw: fake_report)

        out_mp4 = tmp_path / "custom_9th.mp4"
        video_path, stats, report = render_satisfying_video(
            "custom_orbital_rings",
            seed=9,
            out_path=out_mp4,
            width=360,
            height=640,
            fps=30,
            duration_s=8.0,
        )
        assert video_path == out_mp4
        assert out_mp4.exists()
        assert stats.total_spawned == 5
        assert report.passed is True
    finally:
        clear_custom_formats()

    assert len(list_formats()) == 8
    with pytest.raises(ValueError, match="Unknown satisfying variant"):
        FormatRegistry.get_format("custom_orbital_rings")


@pytest.mark.parametrize("variant", PENDULUM_DOMINO_VARIANTS)
def test_new_pendulum_domino_variants_pass_6_gate_physics_qa(
    tmp_path: Path,
    variant: str,
) -> None:
    """Both pendulum_wave_chimes and domino_chain_cascade pass all 6 QA gates at 360x640@30fps."""
    out_mp4 = tmp_path / f"{variant}.mp4"
    video_path, stats, report = render_satisfying_video(
        variant,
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
    assert stats.collision_count > 0
    assert report.passed is True, f"{variant} QA failed: {report.failures} | {report.metrics}"


def test_pendulum_domino_rejects_unknown_variant(tmp_path: Path) -> None:
    """Direct sim_pendulum_domino entrypoint rejects unknown variant names."""
    with pytest.raises(ValueError, match="Unknown pendulum/domino variant"):
        render_pendulum_domino_variant(
            "nonexistent_variant",
            seed=42,
            out_path=tmp_path / "bad.mp4",
            width=360,
            height=640,
            fps=30,
            duration_s=8.0,
        )
    # Also verify run_physics_qa symbol is importable and callable
    assert callable(run_physics_qa)
