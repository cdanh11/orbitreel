"""Mechanically distinct 240 Hz pymunk Galton board simulations with causal audio & QA."""

from __future__ import annotations

import math
import random
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymunk
from PIL import Image, ImageDraw

from app.render.satisfying_core import (
    CollisionEvent,
    FFmpegStreamWriter,
    HitFlash,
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
from app.services.physics_qa import PhysicsSimStats

GALTON_VARIANTS: tuple[str, str] = (
    "galton_classic_pins",
    "galton_rotating_windmills",
)

_BALL_PALETTE: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((64, 214, 255), (30, 140, 220)),
    ((255, 118, 168), (200, 60, 120)),
    ((255, 212, 82), (210, 150, 30)),
    ((118, 255, 178), (40, 180, 110)),
    ((186, 134, 255), (120, 70, 210)),
)


@dataclass(slots=True)
class _BallRecord:
    body: pymunk.Body
    radius: float
    color_idx: int
    low_speed_s: float = 0.0
    exited: bool = False


@dataclass(slots=True)
class _Windmill:
    body: pymunk.Body
    arm_len: float
    thickness: float
    color: tuple[int, int, int]


@dataclass(slots=True)
class _TrapdoorFlap:
    body: pymunk.Body
    hinge: tuple[float, float]
    length: float
    direction: float  # +1.0 for left flap (rotates +angle), -1.0 for right flap
    thickness: float


def _add_static_segment(
    space: pymunk.Space,
    p0: tuple[float, float],
    p1: tuple[float, float],
    radius: float,
    elasticity: float = 0.45,
    friction: float = 0.15,
    collision_type: int = 1,
) -> pymunk.Segment:
    seg = pymunk.Segment(space.static_body, p0, p1, radius)
    seg.elasticity = elasticity
    seg.friction = friction
    seg.collision_type = collision_type
    space.add(seg)
    return seg


def _build_trapdoors(
    space: pymunk.Space,
    left_x: float,
    right_x: float,
    y_floor: float,
    thickness: float,
) -> list[_TrapdoorFlap]:
    mid_x = 0.5 * (left_x + right_x)
    half_span = mid_x - left_x
    flaps: list[_TrapdoorFlap] = []

    for hinge_x, direction in ((left_x, 1.0), (right_x, -1.0)):
        body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        body.position = (hinge_x, y_floor)
        end_local = (direction * half_span, 0.0)
        seg = pymunk.Segment(body, (0.0, 0.0), end_local, thickness)
        seg.elasticity = 0.25
        seg.friction = 0.20
        seg.collision_type = 1
        space.add(body, seg)
        flaps.append(
            _TrapdoorFlap(
                body=body,
                hinge=(hinge_x, y_floor),
                length=half_span,
                direction=direction,
                thickness=thickness,
            )
        )
    return flaps


def _update_trapdoors(
    flaps: list[_TrapdoorFlap],
    t_sec: float,
    t_open: float,
    t_close: float,
    duration_s: float,
    dt_frame: float,
) -> None:
    max_angle = 1.28  # ~73 deg downward opening
    open_dur = max(0.25, 0.045 * duration_s)
    close_dur = max(0.20, duration_s - t_close)

    if t_sec < t_open:
        target_frac = 0.0
    elif t_sec < t_open + open_dur:
        u = (t_sec - t_open) / open_dur
        target_frac = 0.5 - 0.5 * math.cos(math.pi * min(1.0, max(0.0, u)))
    elif t_sec < t_close:
        target_frac = 1.0
    else:
        u = (t_sec - t_close) / close_dur
        target_frac = 0.5 + 0.5 * math.cos(math.pi * min(1.0, max(0.0, u)))

    for flap in flaps:
        target_angle = flap.direction * max_angle * target_frac
        flap.body.angular_velocity = (target_angle - flap.body.angle) / max(1e-4, dt_frame)


def _build_classic_pins_scene(
    space: pymunk.Space,
    width: int,
    height: int,
    ball_radius: float,
) -> tuple[
    np.ndarray,
    list[_TrapdoorFlap],
    list[_Windmill],
    float,
    float,
    float,
]:
    w, h = float(width), float(height)
    left_x = 0.06 * w
    right_x = 0.94 * w
    wall_r = max(2.0, 0.006 * w)
    bin_y_top = 0.72 * h
    bin_y_bot = 0.91 * h

    # Side walls & top corner deflectors
    _add_static_segment(space, (left_x, 0.02 * h), (left_x, h + 40.0), wall_r, elasticity=0.4)
    _add_static_segment(space, (right_x, 0.02 * h), (right_x, h + 40.0), wall_r, elasticity=0.4)
    _add_static_segment(space, (left_x, 0.02 * h), (0.34 * w, 0.08 * h), wall_r, elasticity=0.4)
    _add_static_segment(space, (right_x, 0.02 * h), (0.66 * w, 0.08 * h), wall_r, elasticity=0.4)

    # 12-row staggered pins
    pin_radius = max(2.5, 0.0085 * w)
    pin_y0 = 0.135 * h
    pin_y1 = 0.645 * h
    n_rows = 12
    row_dy = (pin_y1 - pin_y0) / float(n_rows - 1)
    span_x = right_x - left_x - 7.5 * ball_radius - 2.0 * wall_r
    n_cols_even = 9
    dx = span_x / float(n_cols_even - 1)
    start_x = 0.5 * (left_x + right_x) - 0.5 * span_x

    pin_coords: list[tuple[float, float]] = []
    for row in range(n_rows):
        y = pin_y0 + row * row_dy
        is_odd = row % 2 == 1
        cols = n_cols_even - 1 if is_odd else n_cols_even
        offset_x = 0.5 * dx if is_odd else 0.0
        for col in range(cols):
            x = start_x + offset_x + col * dx + (0.03 if (row + col) % 2 == 0 else -0.03)
            body = space.static_body
            shape = pymunk.Circle(body, pin_radius, offset=(x, y))
            shape.elasticity = 0.52
            shape.friction = 0.10
            shape.collision_type = 3  # ball_peg
            space.add(shape)
            pin_coords.append((x, y))

    # 8 collector bins -> 7 beveled dividers
    n_bins = 8
    bin_w = (right_x - left_x) / float(n_bins)
    div_half_w = max(2.0, 0.007 * w)
    div_xs: list[float] = []
    for idx in range(1, n_bins):
        div_x = left_x + idx * bin_w
        add_beveled_divider(
            space,
            x=div_x,
            y_top=bin_y_top,
            y_bot=bin_y_bot,
            half_w=div_half_w,
            elasticity=0.35,
            friction=0.12,
        )
        div_xs.append(div_x)

    flaps = _build_trapdoors(space, left_x, right_x, bin_y_bot, thickness=max(2.5, 0.007 * w))

    # Pre-render static background (zero text)
    bg = create_playfield_frame(width, height, bg_rgb=(10, 14, 24))
    img = Image.fromarray(bg)
    draw = ImageDraw.Draw(img)

    # Subtle background grid lines for depth (no text)
    for gx in range(1, 8):
        x_line = int(round(w * gx / 8.0))
        draw.line([(x_line, 0), (x_line, height)], fill=(16, 22, 38), width=1)

    wall_w = max(2, int(round(wall_r * 2)))
    draw.line([(left_x, 0.02 * h), (left_x, h)], fill=(70, 95, 140), width=wall_w)
    draw.line([(right_x, 0.02 * h), (right_x, h)], fill=(70, 95, 140), width=wall_w)
    draw.line([(left_x, 0.02 * h), (0.34 * w, 0.08 * h)], fill=(70, 95, 140), width=wall_w)
    draw.line([(right_x, 0.02 * h), (0.66 * w, 0.08 * h)], fill=(70, 95, 140), width=wall_w)

    pr = max(2, int(round(pin_radius)))
    for px, py in pin_coords:
        draw.ellipse((px - pr - 2, py - pr - 2, px + pr + 2, py + pr + 2), fill=(35, 65, 110))
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(185, 220, 255))

    bevel_h = max(div_half_w * 1.5, 8.0)
    for dx_pos in div_xs:
        poly = [
            (dx_pos, bin_y_top - bevel_h),
            (dx_pos + div_half_w, bin_y_top),
            (dx_pos + div_half_w, bin_y_bot),
            (dx_pos - div_half_w, bin_y_bot),
            (dx_pos - div_half_w, bin_y_top),
        ]
        draw.polygon(poly, fill=(80, 112, 165), outline=(140, 180, 235))

    return np.asarray(img, dtype=np.uint8), flaps, [], bin_y_top, left_x, right_x


def _build_rotating_windmills_scene(
    space: pymunk.Space,
    width: int,
    height: int,
    ball_radius: float,
) -> tuple[
    np.ndarray,
    list[_TrapdoorFlap],
    list[_Windmill],
    float,
    float,
    float,
]:
    w, h = float(width), float(height)
    left_x = 0.06 * w
    right_x = 0.94 * w
    wall_r = max(2.0, 0.006 * w)
    bin_y_top = 0.73 * h
    bin_y_bot = 0.91 * h

    # Outer walls + angled deflector walls
    deflectors: list[tuple[tuple[float, float], tuple[float, float]]] = [
        ((left_x, 0.02 * h), (left_x, h + 40.0)),
        ((right_x, 0.02 * h), (right_x, h + 40.0)),
        ((left_x, 0.08 * h), (0.28 * w, 0.16 * h)),
        ((right_x, 0.08 * h), (0.72 * w, 0.16 * h)),
        ((left_x, 0.34 * h), (0.24 * w, 0.43 * h)),
        ((right_x, 0.34 * h), (0.76 * w, 0.43 * h)),
        ((left_x, 0.56 * h), (0.22 * w, 0.65 * h)),
        ((right_x, 0.56 * h), (0.78 * w, 0.65 * h)),
    ]
    for p0, p1 in deflectors:
        _add_static_segment(space, p0, p1, wall_r, elasticity=0.50, friction=0.10)

    # 5 counter-rotating kinematic cross-paddles
    paddle_thick = max(2.5, 0.0065 * w)
    arm_len = 0.115 * w
    windmill_specs = (
        (0.30 * w, 0.25 * h, 2.7, (95, 225, 255)),
        (0.70 * w, 0.25 * h, -2.7, (255, 135, 190)),
        (0.50 * w, 0.41 * h, 3.1, (255, 215, 95)),
        (0.30 * w, 0.57 * h, -2.8, (130, 255, 185)),
        (0.70 * w, 0.57 * h, 2.8, (190, 150, 255)),
    )
    windmills: list[_Windmill] = []
    for wx, wy, omega, color in windmill_specs:
        body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        body.position = (wx, wy)
        body.angular_velocity = omega
        seg_h = pymunk.Segment(body, (-arm_len, 0.0), (arm_len, 0.0), paddle_thick)
        seg_v = pymunk.Segment(body, (0.0, -arm_len), (0.0, arm_len), paddle_thick)
        for seg in (seg_h, seg_v):
            seg.elasticity = 0.55
            seg.friction = 0.12
            seg.collision_type = 3  # glass-like harmonic chime on paddle strike
        space.add(body, seg_h, seg_v)
        windmills.append(_Windmill(body=body, arm_len=arm_len, thickness=paddle_thick, color=color))

    # 6 collector bins -> 5 beveled dividers
    n_bins = 6
    bin_w = (right_x - left_x) / float(n_bins)
    div_half_w = max(2.0, 0.007 * w)
    div_xs: list[float] = []
    for idx in range(1, n_bins):
        div_x = left_x + idx * bin_w
        add_beveled_divider(
            space,
            x=div_x,
            y_top=bin_y_top,
            y_bot=bin_y_bot,
            half_w=div_half_w,
            elasticity=0.35,
            friction=0.12,
        )
        div_xs.append(div_x)

    flaps = _build_trapdoors(space, left_x, right_x, bin_y_bot, thickness=max(2.5, 0.007 * w))

    # Pre-render static background (zero text)
    bg = create_playfield_frame(width, height, bg_rgb=(12, 11, 24))
    img = Image.fromarray(bg)
    draw = ImageDraw.Draw(img)

    for gx in range(1, 6):
        x_line = int(round(w * gx / 6.0))
        draw.line([(x_line, 0), (x_line, height)], fill=(20, 18, 40), width=1)

    wall_w = max(2, int(round(wall_r * 2)))
    for p0, p1 in deflectors:
        draw.line([p0, p1], fill=(110, 130, 200), width=wall_w)

    bevel_h = max(div_half_w * 1.5, 8.0)
    for dx_pos in div_xs:
        poly = [
            (dx_pos, bin_y_top - bevel_h),
            (dx_pos + div_half_w, bin_y_top),
            (dx_pos + div_half_w, bin_y_bot),
            (dx_pos - div_half_w, bin_y_bot),
            (dx_pos - div_half_w, bin_y_top),
        ]
        draw.polygon(poly, fill=(95, 115, 185), outline=(165, 190, 250))

    return np.asarray(img, dtype=np.uint8), flaps, windmills, bin_y_top, left_x, right_x


def _build_spawn_schedule(
    duration_s: float,
    rng: random.Random,
    width: int,
    variant: str,
) -> list[tuple[float, float]]:
    """Build sparse -> dense -> climax spawn schedule ending cleanly before settle."""
    w = float(width)
    center = 0.50 * w
    schedule: list[tuple[float, float]] = []

    t_sparse_end = 0.26 * duration_s
    t_dense_end = 0.58 * duration_s
    t_climax_end = 0.78 * duration_s

    # Sparse: rhythmic single-ball drops
    t = 0.02 * duration_s
    sparse_dt = max(0.24, 0.035 * duration_s)
    while t < t_sparse_end:
        span = 0.025 if variant == "galton_classic_pins" else 0.18
        jitter = rng.uniform(-span, span) * w
        schedule.append((t, center + jitter))
        t += sparse_dt

    # Dense: accelerating cascade
    dense_dt = max(0.15, 0.020 * duration_s)
    while t < t_dense_end:
        span = 0.04 if variant == "galton_classic_pins" else 0.24
        jitter = rng.uniform(-span, span) * w
        schedule.append((t, center + jitter))
        t += dense_dt

    # Climax: peak cascade
    climax_dt = (
        max(0.13, 0.016 * duration_s)
        if variant == "galton_classic_pins"
        else max(0.18, 0.022 * duration_s)
    )
    while t < t_climax_end:
        if variant == "galton_classic_pins":
            x_off = rng.uniform(-0.05, 0.05) * w
            schedule.append((t, center + x_off))
        else:
            schedule.append((t, center - 0.18 * w + rng.uniform(-0.06, 0.06) * w))
            if t + 0.05 < t_climax_end:
                schedule.append((t + 0.05, center + 0.18 * w + rng.uniform(-0.06, 0.06) * w))
        t += climax_dt

    return schedule


def _compute_max_overlap_ratio(balls: list[_BallRecord]) -> float:
    active = [b for b in balls if not b.exited]
    n = len(active)
    if n < 2:
        return 0.0
    max_ratio = 0.0
    for i in range(n):
        bi = active[i]
        xi, yi = bi.body.position.x, bi.body.position.y
        ri = bi.radius
        for j in range(i + 1, n):
            bj = active[j]
            min_d = ri + bj.radius
            dx = xi - bj.body.position.x
            dy = yi - bj.body.position.y
            dist2 = dx * dx + dy * dy
            if dist2 < min_d * min_d:
                dist = math.sqrt(dist2)
                ratio = (min_d - dist) / min_d
                if ratio > max_ratio:
                    max_ratio = ratio
    return max_ratio


def _draw_dynamic_mechanics(
    frame: np.ndarray,
    flaps: list[_TrapdoorFlap],
    windmills: list[_Windmill],
) -> None:
    if not flaps and not windmills:
        return
    img = Image.fromarray(frame)
    draw = ImageDraw.Draw(img)

    for wm in windmills:
        cx, cy = wm.body.position.x, wm.body.position.y
        ang = wm.body.angle
        ca, sa = math.cos(ang), math.sin(ang)
        w_px = max(2, int(round(wm.thickness * 2.0)))
        for ux, uy in ((ca, sa), (-sa, ca)):
            p0 = (cx - ux * wm.arm_len, cy - uy * wm.arm_len)
            p1 = (cx + ux * wm.arm_len, cy + uy * wm.arm_len)
            draw.line([p0, p1], fill=wm.color, width=w_px)
        hub_r = max(3, int(round(wm.thickness * 1.8)))
        draw.ellipse((cx - hub_r, cy - hub_r, cx + hub_r, cy + hub_r), fill=(245, 250, 255))

    for flap in flaps:
        hx, hy = flap.hinge
        ang = flap.body.angle
        ex = hx + flap.direction * flap.length * math.cos(ang)
        ey = hy + flap.direction * flap.length * math.sin(ang)
        w_px = max(3, int(round(flap.thickness * 2.0)))
        draw.line([(hx, hy), (ex, ey)], fill=(235, 195, 110), width=w_px)
        hr = max(3, int(round(flap.thickness * 1.4)))
        draw.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=(255, 230, 165))

    frame[:] = np.asarray(img, dtype=np.uint8)


def render_galton_variant(
    variant: str,
    *,
    seed: int = 42,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> tuple[Path, PhysicsSimStats]:
    """Simulate and render a 240 Hz pymunk Galton variant with causal audio & trapdoor loop."""
    if variant not in GALTON_VARIANTS:
        raise ValueError(f"Unknown Galton variant {variant!r}; expected one of {GALTON_VARIANTS}")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    scale = float(height) / 1920.0
    substeps = max(4, round(240.0 / float(fps)))
    dt_frame = 1.0 / float(fps)
    total_frames = max(1, int(round(duration_s * float(fps))))

    space = create_space(gravity=(0.0, 1450.0 * scale), iterations=30, damping=0.998)
    sim_time = [0.0]
    min_impulse = max(1.2, 4.0 * scale)
    events: list[CollisionEvent] = attach_collision_recorder(
        space,
        width=width,
        height=height,
        get_time_fn=lambda: sim_time[0],
        min_impulse=min_impulse,
    )

    ball_radius = max(5.0, 0.015 * float(width))
    if variant == "galton_classic_pins":
        base_bg, flaps, windmills, bin_y_top, left_x, right_x = _build_classic_pins_scene(
            space, width, height, ball_radius
        )
    else:
        base_bg, flaps, windmills, bin_y_top, left_x, right_x = _build_rotating_windmills_scene(
            space, width, height, ball_radius
        )

    sprites = [
        make_ball_sprite(int(round(ball_radius)), col, glow) for col, glow in _BALL_PALETTE
    ]
    spawn_schedule = _build_spawn_schedule(duration_s, rng, width, variant)
    spawn_idx = 0
    spawn_y = 0.04 * float(height)

    t_open = 0.85 * duration_s
    t_close = 0.97 * duration_s

    balls: list[_BallRecord] = []
    flashes: list[HitFlash] = []
    max_overlap_ratio = 0.0
    stuck_count = 0

    with tempfile.TemporaryDirectory(prefix="galton_sim_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        raw_mp4 = tmp_path / "raw_video.mp4"
        wav_path = tmp_path / "audio.wav"

        with FFmpegStreamWriter(raw_mp4, width=width, height=height, fps=fps) as writer:
            for frame_idx in range(total_frames):
                t_sec = frame_idx * dt_frame
                sim_time[0] = t_sec

                # Spawn scheduled balls only when spawn point has full clearance
                while spawn_idx < len(spawn_schedule) and spawn_schedule[spawn_idx][0] <= t_sec:
                    _, sx = spawn_schedule[spawn_idx]
                    min_x = left_x + 2.2 * ball_radius
                    max_x = right_x - 2.2 * ball_radius
                    candidates = [
                        min(max_x, max(min_x, sx + off * ball_radius))
                        for off in (0.0, -2.6, 2.6, -5.2, 5.2)
                    ]
                    chosen_sx: float | None = None
                    for cand in candidates:
                        if all(
                            (b.body.position.x - cand) ** 2 + (b.body.position.y - spawn_y) ** 2
                            >= (2.5 * ball_radius) ** 2
                            for b in balls
                            if not b.exited
                        ):
                            chosen_sx = cand
                            break
                    if chosen_sx is None:
                        break
                    spawn_idx += 1
                    body = pymunk.Body(1.0, pymunk.moment_for_circle(1.0, 0.0, ball_radius))
                    body.position = (chosen_sx, spawn_y)
                    body.velocity = (rng.uniform(-12.0, 12.0) * scale, 0.0)
                    shape = pymunk.Circle(body, ball_radius)
                    shape.elasticity = 0.52
                    shape.friction = 0.12
                    shape.collision_type = 4
                    space.add(body, shape)
                    balls.append(
                        _BallRecord(
                            body=body,
                            radius=ball_radius,
                            color_idx=len(balls) % len(sprites),
                        )
                    )

                _update_trapdoors(flaps, t_sec, t_open, t_close, duration_s, dt_frame)

                prev_ev_count = len(events)
                step_space(space, fps=fps, substeps=substeps)

                # Spawn causal hit-flashes strictly from new CollisionEvents
                new_events = events[prev_ev_count:]
                for ev in new_events[:6]:
                    flash_color = (160, 235, 255) if ev.kind == "ball_peg" else (255, 230, 165)
                    flashes.append(
                        HitFlash(
                            x=ev.x_norm * float(width),
                            y=ev.y_norm * float(height),
                            age_s=0.0,
                            max_age_s=0.18,
                            color=flash_color,
                            max_radius=max(12.0, 28.0 * scale),
                        )
                    )

                # Age and prune flashes
                for fl in flashes:
                    fl.age_s += dt_frame
                flashes = [fl for fl in flashes if fl.age_s < fl.max_age_s]

                # Track ball exits, overlap, and stuck detection
                exit_y = float(height) + ball_radius * 3.0
                for b in balls:
                    if b.exited:
                        continue
                    bx, by = b.body.position.x, b.body.position.y
                    if by > exit_y:
                        b.exited = True
                        for s in list(b.body.shapes):
                            space.remove(s)
                        space.remove(b.body)
                        continue
                    in_bin_zone = by >= bin_y_top and left_x <= bx <= right_x and t_sec < t_open
                    if not in_bin_zone and b.body.velocity.length < 5.0 * scale:
                        b.low_speed_s += dt_frame
                    else:
                        b.low_speed_s = 0.0

                overlap = _compute_max_overlap_ratio(balls)
                if overlap > max_overlap_ratio:
                    max_overlap_ratio = overlap

                # Compose frame (zero text on playfield)
                frame = base_bg.copy()
                _draw_dynamic_mechanics(frame, flaps, windmills)
                render_hit_flashes(frame, flashes)
                for b in balls:
                    if not b.exited:
                        blit_sprite(
                            frame,
                            sprites[b.color_idx],
                            int(round(b.body.position.x)),
                            int(round(b.body.position.y)),
                        )
                writer.write_frame(frame)

        stuck_count = sum(1 for b in balls if not b.exited and b.low_speed_s > 1.2)
        in_bins = sum(
            1
            for b in balls
            if not b.exited
            and b.body.position.y >= bin_y_top
            and left_x <= b.body.position.x <= right_x
        )
        exited_trapdoor = sum(1 for b in balls if b.exited)
        active = len(balls) - in_bins - exited_trapdoor

        synthesize_collision_audio(events, duration_s=duration_s, out_wav=wav_path)
        mux_audio_loudnorm(raw_mp4, wav_path, out_path, duration_s=duration_s)

    stats = PhysicsSimStats(
        total_spawned=len(balls),
        in_bins=in_bins,
        active=active,
        exited_trapdoor=exited_trapdoor,
        max_overlap_ratio=max_overlap_ratio,
        stuck_count=stuck_count,
        collision_count=len(events),
        extra={"variant": variant, "seed": seed, "substeps": substeps},
    )
    return out_path, stats
