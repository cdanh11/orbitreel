"""Tests for satisfying_core (240 Hz pymunk + streaming ffmpeg + audio) and physics_qa."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from app.render.satisfying_core import (
    CollisionEvent,
    FFmpegStreamWriter,
    HitFlash,
    SimConfig,
    add_beveled_divider,
    attach_collision_recorder,
    blit_sprite,
    create_playfield_frame,
    create_space,
    make_ball_sprite,
    mux_audio_loudnorm,
    render_hit_flashes,
    step_space,
    synthesize_collision_audio,
)
from app.services.physics_qa import (
    PhysicsQAReport,
    PhysicsSimStats,
    run_physics_qa,
)


def test_beveled_divider_prevents_ball_balancing() -> None:
    """Balls dropped directly onto divider apexes must roll off and never stick."""
    space = create_space(gravity=(0.0, 980.0), iterations=30, damping=0.998)
    assert space.iterations == 30
    assert space.damping == pytest.approx(0.998)

    divider_x = 540.0
    y_top = 800.0
    y_bot = 1500.0
    half_w = 18.0
    shapes = add_beveled_divider(
        space, x=divider_x, y_top=y_top, y_bot=y_bot, half_w=half_w, elasticity=0.35, friction=0.15
    )
    assert len(shapes) >= 1

    balls = []
    for dx in (-2.0, 0.0, 2.0):
        body = space.add_body if hasattr(space, "add_body") else None
        _ = body
        import pymunk

        b = pymunk.Body(1.0, pymunk.moment_for_circle(1.0, 0.0, 14.0))
        b.position = (divider_x + dx, 650.0)
        s = pymunk.Circle(b, 14.0)
        s.elasticity = 0.5
        s.friction = 0.15
        space.add(b, s)
        balls.append(b)

    # Step 3 seconds at 60 fps (240 Hz sub-stepped: substeps=4)
    for _ in range(180):
        step_space(space, fps=60, substeps=4)

    for b in balls:
        # Every ball must have fallen past the top of the divider and moved away from center
        assert b.position.y > y_top + 50.0, f"Ball stuck near divider top: {b.position}"
        assert abs(b.position.x - divider_x) > half_w, f"Ball balanced on divider: {b.position}"


def test_collision_recorder_captures_causal_events() -> None:
    """CollisionEvent records are generated ONLY from real pymunk post_solve impacts."""
    import pymunk

    space = create_space()
    sim_time = [0.0]
    events = attach_collision_recorder(
        space, width=1080, height=1920, get_time_fn=lambda: sim_time[0], min_impulse=1.0
    )

    floor = pymunk.Segment(space.static_body, (0.0, 1000.0), (1080.0, 1000.0), 10.0)
    floor.elasticity = 0.7
    space.add(floor)

    b = pymunk.Body(1.0, pymunk.moment_for_circle(1.0, 0.0, 15.0))
    b.position = (540.0, 800.0)
    s = pymunk.Circle(b, 15.0)
    s.elasticity = 0.7
    space.add(b, s)

    for frame in range(120):
        sim_time[0] = frame / 60.0
        step_space(space, fps=60, substeps=4)

    assert len(events) >= 1
    ev = events[0]
    assert isinstance(ev, CollisionEvent)
    assert 0.0 <= ev.x_norm <= 1.0
    assert 0.0 <= ev.y_norm <= 1.0
    assert ev.impulse > 0.0
    assert ev.t_sec > 0.0


def test_synthesize_collision_audio_creates_stereo_wav(tmp_path: Path) -> None:
    """synthesize_collision_audio produces a valid 44.1kHz stereo WAV with non-zero signal."""
    events = [
        CollisionEvent(t_sec=0.15, x_norm=0.2, y_norm=0.4, impulse=120.0, kind="ball_peg"),
        CollisionEvent(t_sec=0.55, x_norm=0.8, y_norm=0.6, impulse=240.0, kind="ball_divider"),
        CollisionEvent(t_sec=1.05, x_norm=0.5, y_norm=0.8, impulse=300.0, kind="ball_wall"),
    ]
    wav_path = synthesize_collision_audio(
        events, duration_s=1.5, sample_rate=44100, out_wav=tmp_path / "hits.wav"
    )
    assert wav_path.exists()
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 44100
        frames = wf.getnframes()
        assert frames == int(1.5 * 44100)
        pcm = np.frombuffer(wf.readframes(frames), dtype=np.int16)
        assert np.max(np.abs(pcm)) > 500


def test_end_to_end_render_and_physics_qa_pass_and_fail(tmp_path: Path) -> None:
    """Full streaming encode + 2-pass loudnorm mux passes all 6 QA gates, and catches failures."""
    cfg = SimConfig(width=360, height=640, fps=60, substeps=4, duration_s=2.0)
    raw_mp4 = tmp_path / "raw.mp4"
    final_mp4 = tmp_path / "final.mp4"

    # Stream moving frames (no list[Image] buffering)
    with FFmpegStreamWriter(raw_mp4, width=cfg.width, height=cfg.height, fps=cfg.fps) as writer:
        total_frames = int(cfg.duration_s * cfg.fps)
        for idx in range(total_frames):
            frame = np.full((cfg.height, cfg.width, 3), 16, dtype=np.uint8)
            cx = int(60 + (cfg.width - 120) * (idx / max(1, total_frames - 1)))
            cy = int(120 + 300 * abs(np.sin(idx * 0.1)))
            frame[cy - 24 : cy + 24, cx - 24 : cx + 24] = (60, 220, 255)
            writer.write_frame(frame)

    events = [
        CollisionEvent(t_sec=0.2 + i * 0.35, x_norm=0.2 + (i % 4) * 0.2, y_norm=0.5, impulse=220.0)
        for i in range(5)
    ]
    wav_path = synthesize_collision_audio(
        events, duration_s=cfg.duration_s, sample_rate=44100, out_wav=tmp_path / "audio.wav"
    )
    mux_audio_loudnorm(raw_mp4, wav_path, final_mp4, duration_s=cfg.duration_s)
    assert final_mp4.exists()

    good_stats = PhysicsSimStats(
        total_spawned=20,
        in_bins=18,
        active=2,
        exited_trapdoor=0,
        max_overlap_ratio=0.05,
        stuck_count=0,
        collision_count=len(events),
        extra={"seed": 42},
    )
    report = run_physics_qa(
        final_mp4,
        good_stats,
        expected_width=cfg.width,
        expected_height=cfg.height,
        expected_fps=cfg.fps,
    )
    assert isinstance(report, PhysicsQAReport)
    assert report.passed, f"Expected QA pass, got failures: {report.failures}"

    # Verify conservation & overlap & stuck & resolution failure detection
    bad_stats = PhysicsSimStats(
        total_spawned=20,
        in_bins=15,
        active=2,
        exited_trapdoor=0,
        max_overlap_ratio=0.25,
        stuck_count=1,
        collision_count=5,
    )
    bad_report = run_physics_qa(
        final_mp4,
        bad_stats,
        expected_width=1080,
        expected_height=1920,
        expected_fps=60,
    )
    assert not bad_report.passed
    assert not bad_report.checks["ball_conservation"]
    assert not bad_report.checks["no_interpenetration"]
    assert not bad_report.checks["no_stuck_bodies"]
    assert not bad_report.checks["native_resolution_fps"]


def test_numpy_sprite_compositor_and_hit_flashes() -> None:
    """Sprite compositor and causal hit flashes draw cleanly onto RGB playfield buffer."""
    frame = create_playfield_frame(160, 160, bg_rgb=(10, 14, 24))
    assert frame.shape == (160, 160, 3)
    sprite = make_ball_sprite(12, color_rgb=(255, 100, 50), glow_rgb=(255, 150, 80))
    blit_sprite(frame, sprite, cx=80, cy=80)
    assert int(frame[80, 80, 0]) > 200

    flashes = [HitFlash(x=40.0, y=40.0, age_s=0.05, max_age_s=0.22)]
    render_hit_flashes(frame, flashes)
    assert int(frame[40, 40, 0]) > 10


def test_physics_qa_catches_frozen_screen(tmp_path: Path) -> None:
    """A static/frozen video must fail the no_frozen_screen MAD >= 0.15 check."""
    frozen_mp4 = tmp_path / "frozen.mp4"
    static_frame = np.full((640, 360, 3), 40, dtype=np.uint8)
    with FFmpegStreamWriter(frozen_mp4, width=360, height=640, fps=60) as writer:
        for _ in range(120):
            writer.write_frame(static_frame)

    wav_path = synthesize_collision_audio(
        [CollisionEvent(t_sec=0.5, x_norm=0.5, y_norm=0.5, impulse=250.0)],
        duration_s=2.0,
        out_wav=tmp_path / "tone.wav",
    )
    final_frozen = tmp_path / "frozen_muxed.mp4"
    mux_audio_loudnorm(frozen_mp4, wav_path, final_frozen, duration_s=2.0)

    stats = PhysicsSimStats(
        total_spawned=10,
        in_bins=10,
        active=0,
        exited_trapdoor=0,
        max_overlap_ratio=0.0,
        stuck_count=0,
        collision_count=1,
    )
    report = run_physics_qa(
        final_frozen, stats, expected_width=360, expected_height=640, expected_fps=60
    )
    assert not report.passed
    assert not report.checks["no_frozen_screen"]
