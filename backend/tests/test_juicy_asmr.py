"""Tests for the native 1080x1920@60fps Juicy Physics ASMR engine."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from app.render.juicy_asmr import (
    JUICY_SCENARIOS,
    MELODY_PRESETS,
    render_juicy_scenario,
)
from app.render.juicy_asmr.juice_fx import (
    CameraShake,
    CometTrail,
    CrackLine,
    GlassShard,
    ShockwaveRing,
    SparkParticle,
    make_neon_ball_sprite,
)
from app.render.juicy_asmr.melody_synth import synthesize_melody_audio
from app.render.satisfying_core import CollisionEvent


def test_default_resolution_is_native_1080x1920_60fps_no_720p_cap() -> None:
    """render_juicy_scenario defaults to native 1080x1920 @ 60fps with no 720p downscale."""
    sig = inspect.signature(render_juicy_scenario)
    assert sig.parameters["width"].default == 1080
    assert sig.parameters["height"].default == 1920
    assert sig.parameters["fps"].default == 60
    assert sig.parameters["duration_s"].default == 20.0
    assert sig.parameters["melody"].default == "pentatonic_arpeggio"
    assert sig.parameters["palette"].default == "obsidian_neon"
    assert set(JUICY_SCENARIOS) == {
        "shrinking_ring_escape",
        "growing_ball_confinement",
        "melodic_polygon_bounce",
        "gravity_shatter_cascade",
        "nested_ring_multiply_escape",
        "dueling_balls_overdrive",
    }
    assert set(MELODY_PRESETS) >= {
        "pentatonic_arpeggio",
        "bell_cascade",
        "harmonic_minor",
        "lofi_chimes",
    }


def test_juice_fx_primitives_and_neon_sprite() -> None:
    """Verify additive neon sprite & FX dataclasses exist and work."""
    sprite = make_neon_ball_sprite(radius=16, core_rgb=(0, 245, 255), glow_rgb=(0, 140, 255))
    assert sprite.ndim == 3 and sprite.shape[2] == 4
    assert sprite.shape[0] == sprite.shape[1]
    assert sprite.max() > 0

    shake = CameraShake()
    shake.add_impulse(400.0)
    dx, dy = shake.sample(0.016)
    assert isinstance(dx, int) and isinstance(dy, int)

    trail = CometTrail(max_points=12)
    trail.push(100.0, 200.0)
    assert len(trail.points) == 1

    ring = ShockwaveRing(x=100.0, y=200.0, color=(0, 245, 255))
    spark = SparkParticle(x=100.0, y=200.0, vx=50.0, vy=-50.0, color=(255, 220, 120))
    crack = CrackLine(x0=10.0, y0=10.0, x1=40.0, y1=50.0, color=(200, 240, 255))
    shard = GlassShard(
        x=100.0,
        y=200.0,
        vx=80.0,
        vy=-120.0,
        angle=0.2,
        omega=3.0,
        size=10.0,
        color=(0, 245, 255),
    )
    assert ring.max_age_s > 0
    assert spark.max_age_s > 0
    assert crack.max_age_s > 0
    assert shard.max_age_s > 0


@pytest.mark.parametrize("melody_name", list(MELODY_PRESETS.keys()))
def test_melody_synth_generates_stereo_wav_for_all_presets(
    tmp_path: Path, melody_name: str
) -> None:
    """Note-per-bounce sequencer generates valid stereo PCM WAV for all 4 presets."""
    events = [
        CollisionEvent(
            t_sec=0.2 * i,
            x_norm=0.1 + 0.1 * i,
            y_norm=0.5,
            impulse=220.0,
            kind="ball_wall",
        )
        for i in range(8)
    ]
    wav_path = synthesize_melody_audio(
        events,
        duration_s=2.5,
        melody=melody_name,
        out_wav=tmp_path / f"{melody_name}.wav",
    )
    assert wav_path.exists()
    assert wav_path.stat().st_size > 44100


@pytest.mark.parametrize("scenario", list(JUICY_SCENARIOS))
def test_render_juicy_scenario_passes_all_6_qa_gates(
    tmp_path: Path, scenario: str
) -> None:
    """All 4 juicy ASMR scenarios pass 6/6 physics QA gates and trigger climax."""
    out_mp4 = tmp_path / f"{scenario}.mp4"
    video_path, stats, qa = render_juicy_scenario(
        scenario,
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
        melody="pentatonic_arpeggio",
        palette="obsidian_neon",
    )

    assert video_path == out_mp4
    assert video_path.exists()
    assert stats.collision_count >= 6
    assert stats.extra.get("climax_triggered") is True
    assert qa.passed, f"{scenario} failed QA: {qa.failures} | metrics={qa.metrics}"
    assert all(qa.checks.values())
    assert qa.metrics["width"] == 360
    assert qa.metrics["height"] == 640
    assert abs(qa.metrics["fps"] - 30.0) <= 0.5
    assert -15.0 <= qa.metrics["lufs"] <= -13.0
    assert qa.metrics["true_peak_dbtp"] <= -1.0


def test_nested_ring_multiply_escape_multiplies_and_conserves_balls(tmp_path: Path) -> None:
    """nested_ring_multiply_escape multiplies balls, breaks all 5 rings, and passes 6 QA gates."""
    out_mp4 = tmp_path / "nested_ring_multiply_escape.mp4"
    video_path, stats, qa = render_juicy_scenario(
        "nested_ring_multiply_escape",
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
        melody="pentatonic_arpeggio",
        palette="obsidian_neon",
    )
    assert video_path.exists()
    assert stats.total_spawned > 1
    assert stats.total_spawned <= 16
    assert stats.active == stats.total_spawned
    assert stats.max_overlap_ratio <= 0.18
    assert stats.stuck_count == 0
    assert stats.extra.get("climax_triggered") is True
    assert qa.passed, f"nested_ring_multiply_escape failed QA: {qa.failures} | {qa.metrics}"
    assert all(qa.checks.values())
    assert -15.0 <= qa.metrics["lufs"] <= -13.0
    assert qa.metrics["true_peak_dbtp"] <= -1.0


def test_dueling_balls_overdrive_rival_collisions_and_climax(tmp_path: Path) -> None:
    """dueling_balls_overdrive triggers rival hits, arena shatter climax, and passes 6 QA gates."""
    out_mp4 = tmp_path / "dueling_balls_overdrive.mp4"
    video_path, stats, qa = render_juicy_scenario(
        "dueling_balls_overdrive",
        seed=42,
        out_path=out_mp4,
        width=360,
        height=640,
        fps=30,
        duration_s=8.0,
        melody="bell_cascade",
        palette="obsidian_neon",
    )
    assert video_path.exists()
    assert stats.total_spawned == 2
    assert stats.active == 2
    assert stats.extra.get("rival_collisions", 0) >= 1
    assert stats.extra.get("climax_triggered") is True
    assert qa.passed, f"dueling_balls_overdrive failed QA: {qa.failures} | {qa.metrics}"
    assert all(qa.checks.values())
    assert -15.0 <= qa.metrics["lufs"] <= -13.0
    assert qa.metrics["true_peak_dbtp"] <= -1.0
