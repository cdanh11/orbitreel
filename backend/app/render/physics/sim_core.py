"""Shared simulation, particle, audio, and procedural fracture helpers for Physics ASMR."""

from __future__ import annotations

import math
import random
from pathlib import Path

from app.render.asmr_audio import AudioEvent, synthesize_hybrid_asmr_audio
from app.render.physics.config import _Particle, _Shockwave


def synthesize_asmr_audio(
    events: list[AudioEvent],
    duration_s: float,
    scale_name: str,
    sample_rate: int = 48000,
    wav_path: Path | None = None,
    melody_name: str = "canon_in_d",
) -> Path:
    """Delegate to the Hybrid MIDI + Foley synthesizer in app.render.asmr_audio."""
    return synthesize_hybrid_asmr_audio(
        events=events,
        duration_s=duration_s,
        scale_name=scale_name,
        melody_name=melody_name,
        sample_rate=sample_rate,
        wav_path=wav_path,
    )


def _add_sparks(
    particles: list[_Particle],
    x: float,
    y: float,
    color: tuple[int, int, int],
    rng: random.Random,
    count: int = 12,
    speed_scale: float = 1.0,
) -> None:
    if len(particles) > 750:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(95.0, 420.0) * speed_scale
        life = rng.uniform(0.24, 0.65)
        particles.append(
            _Particle(
                x=x,
                y=y,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(2.5, 5.5) * speed_scale,
                color=color,
            )
        )


def _trigger_finale_explosion(
    cx: float,
    cy: float,
    colors: list[tuple[int, int, int]],
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
    events: list[AudioEvent],
    t_now: float,
    s: float,
    w_img: int,
    rng: random.Random,
    foley: str = "",
) -> float:
    """Spawn Act 3 Grand Finale particles, triple shockwaves, and Sub-Bass Boom."""
    events.append(
        AudioEvent(
            time_s=t_now,
            note_idx=0,
            x_norm=cx / max(1, w_img),
            intensity=1.0,
            is_chord=True,
            event_type="boom",
            foley=foley,
        )
    )
    for k in range(160):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(160.0, 680.0) * s
        life = rng.uniform(0.55, 1.35)
        particles.append(
            _Particle(
                x=cx + rng.uniform(-16, 16) * s,
                y=cy + rng.uniform(-16, 16) * s,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(3.2, 7.2) * s,
                color=colors[k % len(colors)],
            )
        )
    for idx_sw in range(3):
        shockwaves.append(
            _Shockwave(
                x=cx,
                y=cy,
                r=(24.0 + idx_sw * 42.0) * s,
                max_r=(480.0 + idx_sw * 130.0) * s,
                life=0.72 + idx_sw * 0.14,
                max_life=0.72 + idx_sw * 0.14,
                color=colors[(idx_sw * 2) % len(colors)],
            )
        )
    return 14.0 * s


def _angle_in_gap(angle: float, gap_center: float, gap_half: float) -> bool:
    diff = (angle - gap_center + math.pi) % math.tau - math.pi
    return abs(diff) <= gap_half


def _generate_ring_cracks(
    cx: float, cy: float, arena_r: float, s: float, seed: int
) -> list[list[tuple[float, float]]]:
    """Pre-compute 16 deterministic glowing fracture crack polylines on the ring wall."""
    rng = random.Random(seed + 401)
    cracks: list[list[tuple[float, float]]] = []
    for k in range(16):
        base_ang = (k / 16.0) * math.tau + rng.uniform(-0.14, 0.14)
        pts: list[tuple[float, float]] = []
        cur_r = arena_r + 6.0 * s
        cur_a = base_ang
        for seg in range(5):
            pts.append((cx + math.cos(cur_a) * cur_r, cy + math.sin(cur_a) * cur_r))
            cur_r -= rng.uniform(8.0, 16.0) * s * (1.0 if seg < 3 else -0.6)
            cur_a += rng.uniform(-0.08, 0.08)
        cracks.append(pts)
    return cracks


def _generate_floor_cracks(
    hop_l: float, hop_r: float, hop_b: float, s: float, seed: int
) -> list[list[tuple[float, float]]]:
    """Pre-compute 14 deterministic zigzag fracture cracks across the glass hopper floor."""
    rng = random.Random(seed + 509)
    cracks: list[list[tuple[float, float]]] = []
    span = hop_r - hop_l
    for k in range(14):
        frac = (k + 0.5) / 14.0
        x_cur = hop_l + span * (0.08 + 0.84 * frac) + rng.uniform(-10, 10) * s
        y_cur = hop_b - 6.0 * s
        pts: list[tuple[float, float]] = [(x_cur, y_cur)]
        for _ in range(4):
            x_cur += rng.uniform(-22, 22) * s
            y_cur += rng.uniform(5.0, 11.0) * s
            pts.append((max(hop_l + 6 * s, min(hop_r - 6 * s, x_cur)), y_cur))
        cracks.append(pts)
    return cracks
