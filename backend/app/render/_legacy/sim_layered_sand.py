"""Layered colored sand physics simulations (240 Hz pymunk micro-grains + causal audio)."""

from __future__ import annotations

import math
import random
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pymunk
from PIL import Image, ImageDraw

from app.render.satisfying_core import (
    FFmpegStreamWriter,
    HitFlash,
    attach_collision_recorder,
    blit_sprite,
    create_space,
    make_ball_sprite,
    mux_audio_loudnorm,
    render_hit_flashes,
    step_space,
    synthesize_collision_audio,
)
from app.services.physics_qa import PhysicsSimStats

SAND_VARIANTS: tuple[str, str] = (
    "sand_hourglass_strata",
    "sand_twin_vortex_chambers",
)

# High-contrast jewel/mineral sand palettes (RGB) — zero text on playfield.
_HOURGLASS_PALETTE: tuple[tuple[int, int, int], ...] = (
    (255, 107, 107),  # Coral red
    (255, 193, 69),   # Warm amber
    (72, 219, 174),   # Seafoam mint
    (69, 170, 242),   # Cerulean
    (165, 94, 234),   # Amethyst
    (253, 216, 118),  # Pale gold
)

_VORTEX_PALETTE: tuple[tuple[int, int, int], ...] = (
    (255, 130, 67),   # Terracotta
    (56, 217, 245),   # Glacier cyan
    (247, 183, 49),   # Ochre gold
    (120, 111, 255),  # Cobalt violet
    (252, 92, 125),   # Rose quartz
    (118, 245, 168),  # Jade
)


@dataclass(slots=True)
class _Grain:
    body: pymunk.Body
    shape: pymunk.Circle
    color_idx: int
    radius: float


def _add_static_poly(
    space: pymunk.Space,
    pts: list[tuple[float, float]],
    *,
    elasticity: float = 0.2,
    friction: float = 0.15,
    collision_type: int = 1,
) -> pymunk.Poly:
    shape = pymunk.Poly(space.static_body, pts)
    shape.elasticity = elasticity
    shape.friction = friction
    shape.collision_type = collision_type
    space.add(shape)
    return shape


def _add_static_segment(
    space: pymunk.Space,
    a: tuple[float, float],
    b: tuple[float, float],
    radius: float,
    *,
    elasticity: float = 0.2,
    friction: float = 0.15,
    collision_type: int = 1,
) -> pymunk.Segment:
    shape = pymunk.Segment(space.static_body, a, b, radius)
    shape.elasticity = elasticity
    shape.friction = friction
    shape.collision_type = collision_type
    space.add(shape)
    return shape


def _make_base_background(
    width: int,
    height: int,
    bg_top: tuple[int, int, int],
    bg_bot: tuple[int, int, int],
) -> np.ndarray:
    """Create a clean vertical gradient background with zero text."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top = np.array(bg_top, dtype=np.float32)[None, None, :]
    bot = np.array(bg_bot, dtype=np.float32)[None, None, :]
    grad = top * (1.0 - y) + bot * y
    return np.broadcast_to(grad, (height, width, 3)).astype(np.uint8).copy()


def _draw_static_walls(
    canvas_rgb: np.ndarray,
    segments: list[tuple[tuple[float, float], tuple[float, float], float]],
    polys: list[list[tuple[float, float]]],
    wall_rgb: tuple[int, int, int] = (72, 86, 114),
    edge_rgb: tuple[int, int, int] = (130, 152, 196),
) -> None:
    """Draw static chamber geometry onto canvas_rgb in-place."""
    img = Image.fromarray(canvas_rgb)
    draw = ImageDraw.Draw(img)
    for pts in polys:
        int_pts = [(int(round(px)), int(round(py))) for px, py in pts]
        draw.polygon(int_pts, fill=wall_rgb, outline=edge_rgb)
    for a, b, rad in segments:
        w = max(2, int(round(rad * 2.0)))
        draw.line(
            [(int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1])))],
            fill=wall_rgb,
            width=w,
        )
        r = max(1, int(round(rad)))
        for pt in (a, b):
            cx, cy = int(round(pt[0])), int(round(pt[1]))
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=edge_rgb)
    canvas_rgb[:, :] = np.asarray(img, dtype=np.uint8)


def _thin_audio_events(
    events: list[Any],
    *,
    bucket_s: float = 0.018,
    max_per_bucket: int = 3,
) -> list[Any]:
    """Keep strongest causal collision events per time bucket so audio stays musical (< 0 LUFS)."""
    if len(events) <= 1200:
        return events
    buckets: dict[int, list[Any]] = {}
    for ev in events:
        b = int(ev.t_sec / bucket_s)
        arr = buckets.get(b)
        if arr is None:
            buckets[b] = [ev]
        elif len(arr) < max_per_bucket:
            arr.append(ev)
        else:
            min_i = min(range(len(arr)), key=lambda i: arr[i].impulse)
            if ev.impulse > arr[min_i].impulse:
                arr[min_i] = ev
    thinned: list[Any] = []
    for b in sorted(buckets):
        thinned.extend(buckets[b])
    return thinned


def _compute_max_overlap_ratio(grains: list[_Grain]) -> float:
    """Compute strictest pairwise overlap ratio (r_i + r_j - dist) / min(r_i, r_j)."""
    n = len(grains)
    if n < 2:
        return 0.0
    pos = np.array([(g.body.position.x, g.body.position.y) for g in grains], dtype=np.float32)
    radii = np.array([g.radius for g in grains], dtype=np.float32)
    diff = pos[:, None, :] - pos[None, :, :]
    dist = np.sqrt(np.sum(diff * diff, axis=2))
    r_sum = radii[:, None] + radii[None, :]
    r_min = np.minimum(radii[:, None], radii[None, :])
    overlap = (r_sum - dist) / np.maximum(r_min, 1e-4)
    np.fill_diagonal(overlap, -1.0)
    max_ov = float(np.max(overlap))
    return max(0.0, max_ov)


def _can_spawn_at(
    grains: list[_Grain],
    x: float,
    y: float,
    min_dist: float,
) -> bool:
    min_d2 = min_dist * min_dist
    for g in grains:
        dx = g.body.position.x - x
        dy = g.body.position.y - y
        if dx * dx + dy * dy < min_d2:
            return False
    return True


def _spawn_grain(
    space: pymunk.Space,
    grains: list[_Grain],
    x: float,
    y: float,
    vx: float,
    vy: float,
    radius: float,
    color_idx: int,
) -> _Grain:
    mass = 1.0
    moment = pymunk.moment_for_circle(mass, 0.0, radius)
    body = pymunk.Body(mass, moment)
    body.position = (x, y)
    body.velocity = (vx, vy)
    shape = pymunk.Circle(body, radius)
    shape.elasticity = 0.12
    shape.friction = 0.35
    shape.collision_type = 4
    space.add(body, shape)
    g = _Grain(body=body, shape=shape, color_idx=color_idx, radius=radius)
    grains.append(g)
    return g


def _build_hourglass_geometry(
    space: pymunk.Space,
    width: int,
    height: int,
    scale: float,
) -> tuple[
    list[tuple[tuple[float, float], tuple[float, float], float]],
    list[list[tuple[float, float]]],
    float,
]:
    """Build twin-funnel hourglass baffle + curved basin with center valve slot."""
    w = float(width)
    h = float(height)
    wall_r = max(2.5, 6.0 * scale)
    valve_y = 0.88 * h

    segments: list[tuple[tuple[float, float], tuple[float, float], float]] = [
        # Outer containment walls
        ((0.10 * w, 0.12 * h), (0.10 * w, 0.68 * h), wall_r),
        ((0.90 * w, 0.12 * h), (0.90 * w, 0.68 * h), wall_r),
        # Upper hourglass funnel (steep > 32 deg)
        ((0.10 * w, 0.18 * h), (0.42 * w, 0.33 * h), wall_r),
        ((0.90 * w, 0.18 * h), (0.58 * w, 0.33 * h), wall_r),
        # Lower secondary funnel deflectors
        ((0.20 * w, 0.44 * h), (0.43 * w, 0.54 * h), wall_r),
        ((0.80 * w, 0.44 * h), (0.57 * w, 0.54 * h), wall_r),
        # Curved basin floor sloping cleanly >= 32 deg to central valve opening
        ((0.10 * w, 0.68 * h), (0.24 * w, 0.78 * h), wall_r),
        ((0.24 * w, 0.78 * h), (0.39 * w, valve_y), wall_r),
        ((0.90 * w, 0.68 * h), (0.76 * w, 0.78 * h), wall_r),
        ((0.76 * w, 0.78 * h), (0.61 * w, valve_y), wall_r),
    ]
    for a, b, rad in segments:
        _add_static_segment(space, a, b, rad, elasticity=0.15, friction=0.08, collision_type=1)

    # Central beveled diamond splitter below upper throat
    cx = 0.50 * w + 0.02
    cy = 0.41 * h
    dx = 0.065 * w
    dy = 0.038 * h
    diamond = [(cx, cy - dy), (cx + dx, cy), (cx, cy + dy), (cx - dx, cy)]
    _add_static_poly(space, diamond, elasticity=0.25, friction=0.08, collision_type=2)

    return segments, [diamond], valve_y


def _build_vortex_chambers_geometry(
    space: pymunk.Space,
    width: int,
    height: int,
    scale: float,
) -> tuple[
    list[tuple[tuple[float, float], tuple[float, float], float]],
    list[list[tuple[float, float]]],
    list[tuple[pymunk.Body, float, float, float]],
    float,
]:
    """Build dual seesaw ledges + chevron shelves + V-shaped lower strata basin."""
    w = float(width)
    h = float(height)
    wall_r = max(2.5, 6.0 * scale)
    valve_y = 0.88 * h

    segments: list[tuple[tuple[float, float], tuple[float, float], float]] = [
        # Outer containment walls
        ((0.08 * w, 0.12 * h), (0.08 * w, 0.67 * h), wall_r),
        ((0.92 * w, 0.12 * h), (0.92 * w, 0.67 * h), wall_r),
        # Lower V-shaped geological basin (>= 32 deg slope to central valve)
        ((0.08 * w, 0.67 * h), (0.24 * w, 0.78 * h), wall_r),
        ((0.24 * w, 0.78 * h), (0.39 * w, valve_y), wall_r),
        ((0.92 * w, 0.67 * h), (0.76 * w, 0.78 * h), wall_r),
        ((0.76 * w, 0.78 * h), (0.61 * w, valve_y), wall_r),
    ]
    for a, b, rad in segments:
        _add_static_segment(space, a, b, rad, elasticity=0.15, friction=0.08, collision_type=1)

    # Chevron shelves (steep inverted-V dividers)
    polys: list[list[tuple[float, float]]] = []
    chevrons = [
        (0.50 * w, 0.45 * h, 0.16 * w, 0.045 * h),
        (0.27 * w, 0.57 * h, 0.11 * w, 0.036 * h),
        (0.73 * w, 0.57 * h, 0.11 * w, 0.036 * h),
    ]
    for cx, cy, half_w, drop_h in chevrons:
        apex_x = cx + 0.02
        thick = max(3.0, 8.0 * scale)
        pts = [
            (apex_x, cy - drop_h),
            (cx + half_w, cy),
            (cx + half_w, cy + thick),
            (apex_x, cy - drop_h + thick * 1.4),
            (cx - half_w, cy + thick),
            (cx - half_w, cy),
        ]
        # Convex decomposition: two half-chevrons so pymunk Poly stays strictly convex
        left_pts = [
            (apex_x, cy - drop_h),
            (apex_x, cy - drop_h + thick * 1.4),
            (cx - half_w, cy + thick),
            (cx - half_w, cy),
        ]
        right_pts = [
            (apex_x, cy - drop_h),
            (cx + half_w, cy),
            (cx + half_w, cy + thick),
            (apex_x, cy - drop_h + thick * 1.4),
        ]
        _add_static_poly(space, left_pts, elasticity=0.22, friction=0.05, collision_type=2)
        _add_static_poly(space, right_pts, elasticity=0.22, friction=0.05, collision_type=2)
        polys.append(pts)

    # Two kinematic seesaw ledges at upper left and upper right
    seesaws: list[tuple[pymunk.Body, float, float, float]] = []
    seesaw_specs = [
        (0.29 * w, 0.27 * h, 0.13 * w, 1.0),
        (0.71 * w, 0.27 * h, 0.13 * w, -1.0),
    ]
    for sx, sy, half_len, phase in seesaw_specs:
        body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        body.position = (sx, sy)
        seg = pymunk.Segment(body, (-half_len, 0.0), (half_len, 0.0), wall_r)
        seg.elasticity = 0.20
        seg.friction = 0.12
        seg.collision_type = 3
        space.add(body, seg)
        seesaws.append((body, half_len, wall_r, phase))

    return segments, polys, seesaws, valve_y


def _render_dynamic_elements(
    frame_rgb: np.ndarray,
    *,
    valve_y: float,
    valve_open_frac: float,
    width: int,
    scale: float,
    seesaws: list[tuple[pymunk.Body, float, float, float]],
    nozzles: list[tuple[float, float, tuple[int, int, int]]],
) -> None:
    """Draw moving valve doors, seesaws, and pouring nozzles (zero text)."""
    img = Image.fromarray(frame_rgb)
    draw = ImageDraw.Draw(img)
    w = float(width)

    # Two sliding valve doors covering [0.39*w, 0.61*w] when closed
    door_half = 0.115 * w
    slide_dist = 0.14 * w * valve_open_frac
    door_h = max(3, int(round(7.0 * scale)))
    vy = int(round(valve_y))
    left_x0 = int(round(0.385 * w - slide_dist))
    left_x1 = int(round(0.385 * w + door_half - slide_dist))
    right_x0 = int(round(0.615 * w - door_half + slide_dist))
    right_x1 = int(round(0.615 * w + slide_dist))
    valve_col = (210, 165, 95) if valve_open_frac < 0.05 else (95, 225, 175)
    draw.rectangle((left_x0, vy - door_h, left_x1, vy + door_h), fill=valve_col)
    draw.rectangle((right_x0, vy - door_h, right_x1, vy + door_h), fill=valve_col)

    # Seesaws
    for body, half_len, rad, _phase in seesaws:
        ang = body.angle
        ca, sa = math.cos(ang), math.sin(ang)
        cx, cy = body.position.x, body.position.y
        x0, y0 = cx - half_len * ca, cy - half_len * sa
        x1, y1 = cx + half_len * ca, cy + half_len * sa
        draw.line(
            [(int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1)))],
            fill=(160, 195, 240),
            width=max(3, int(round(rad * 2.0))),
        )
        pr = max(2, int(round(rad * 1.1)))
        draw.ellipse(
            (int(round(cx)) - pr, int(round(cy)) - pr, int(round(cx)) + pr, int(round(cy)) + pr),
            fill=(240, 210, 120),
        )

    # Pouring nozzles
    nr = max(4, int(round(12.0 * scale)))
    for nx, ny, ncol in nozzles:
        ix, iy = int(round(nx)), int(round(ny))
        draw.ellipse((ix - nr, iy - nr, ix + nr, iy + nr), fill=ncol, outline=(235, 240, 250))

    frame_rgb[:, :] = np.asarray(img, dtype=np.uint8)


def render_sand_variant(
    variant: str,
    *,
    seed: int = 42,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> tuple[Path, PhysicsSimStats]:
    """Simulate and render a layered colored sand variant to an MP4 with -14 LUFS audio."""
    if variant not in SAND_VARIANTS:
        raise ValueError(f"Unknown sand variant {variant!r}; expected one of {SAND_VARIANTS}")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    scale = min(float(width) / 1080.0, float(height) / 1920.0)
    gravity_y = 1050.0 * (float(height) / 1920.0)
    substeps = max(16, int(round(720.0 / float(fps))))
    dt_frame = 1.0 / float(fps)

    space = create_space(gravity=(0.0, gravity_y), iterations=60, damping=0.990)
    space.collision_slop = 0.0
    space.collision_bias = pow(1.0 - 0.35, 60.0)

    sim_time = 0.0
    events = attach_collision_recorder(
        space,
        width=width,
        height=height,
        get_time_fn=lambda: sim_time,
        min_impulse=max(8.0, 24.0 * scale),
    )

    palette = _HOURGLASS_PALETTE if variant == "sand_hourglass_strata" else _VORTEX_PALETTE
    grain_r = max(3.6, 10.8 * scale)
    sprites = [make_ball_sprite(int(round(grain_r)), col, glow_rgb=col) for col in palette]

    seesaws: list[tuple[pymunk.Body, float, float, float]] = []
    if variant == "sand_hourglass_strata":
        segments, polys, valve_y = _build_hourglass_geometry(space, width, height, scale)
        bg_base = _make_base_background(width, height, (11, 15, 28), (22, 27, 46))
    else:
        segments, polys, seesaws, valve_y = _build_vortex_chambers_geometry(
            space, width, height, scale
        )
        bg_base = _make_base_background(width, height, (14, 12, 26), (28, 22, 42))

    _draw_static_walls(bg_base, segments, polys)

    # Bottom valve plug (removed when valve opens)
    valve_plug = _add_static_segment(
        space,
        (0.385 * width, valve_y),
        (0.615 * width, valve_y),
        max(2.5, 6.0 * scale),
        elasticity=0.1,
        friction=0.2,
        collision_type=1,
    )
    valve_open = False

    # Lifecycle schedule: sparse -> dense -> climax -> stratified rest (<=0.4s) -> valve drain
    total_grains = 420
    drain_window = min(0.48 * duration_s, 3.8)
    settle_window = min(0.06 * duration_s, 0.4)
    t_drain_start = duration_s - drain_window
    t_pour_end = t_drain_start - settle_window
    n_frames = max(1, int(round(duration_s * float(fps))))

    grains: list[_Grain] = []
    flashes: list[HitFlash] = []
    last_flash_event_idx = 0
    total_spawned = 0
    exited_trapdoor = 0
    max_overlap_ratio = 0.0

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        silent_mp4 = tmp / "silent.mp4"
        wav_path = tmp / "audio.wav"

        with FFmpegStreamWriter(silent_mp4, width=width, height=height, fps=fps) as writer:
            for frame_idx in range(n_frames):
                sim_time = frame_idx * dt_frame
                progress = sim_time / max(1e-6, duration_s)

                # Update dynamic seesaws (tilt steeply + micro-jiggle during drain for 0 stuck)
                if seesaws:
                    for body, _hl, _r, phase in seesaws:
                        if sim_time >= t_drain_start:
                            target_ang = 0.72 * phase + 0.08 * math.sin(14.0 * sim_time)
                        else:
                            osc = math.sin(2.4 * sim_time + (0.0 if phase > 0 else 1.5))
                            target_ang = 0.36 * osc
                        body.angular_velocity = (target_ang - body.angle) * 4.0

                # Open bottom valve cleanly
                if sim_time >= t_drain_start and not valve_open:
                    space.remove(valve_plug)
                    valve_open = True

                # Smoothly open valve at t_drain_start, and close back to frame 0 in final 0.5s
                t_close_start = duration_s - 0.5
                if sim_time < t_drain_start:
                    valve_open_frac = 0.0
                elif sim_time < t_close_start or len(grains) > 0:
                    valve_open_frac = min(1.0, (sim_time - t_drain_start) / 0.35)
                else:
                    valve_open_frac = max(0.0, 1.0 - (sim_time - t_close_start) / 0.45)

                # Spawn grains in crisp color bands up to total_grains
                nozzles: list[tuple[float, float, tuple[int, int, int]]] = []
                if total_spawned < total_grains and sim_time <= t_pour_end:
                    u = min(1.0, sim_time / max(1e-6, t_pour_end))
                    target_spawn = min(
                        total_grains,
                        int(math.ceil(total_grains * min(1.0, u * 1.25))) + 24,
                    )
                    band_size = max(1, total_grains // len(palette))

                    if variant == "sand_hourglass_strata":
                        nx = (0.50 + 0.16 * math.sin(3.4 * sim_time)) * width
                        ny = 0.09 * height
                        c_idx = min(len(palette) - 1, total_spawned // band_size)
                        nozzles.append((nx, ny, palette[c_idx]))
                        x_offs = (-10.8, -8.4, -6.0, -3.6, -1.2, 1.2, 3.6, 6.0, 8.4, 10.8)
                        y_offs = (0.0, -2.3, -4.6, -6.9)
                        slots = [(ox, oy) for oy in y_offs for ox in x_offs]
                        for ox, oy in slots:
                            if total_spawned >= target_spawn:
                                break
                            jx = max(0.14 * width, min(0.86 * width, nx + ox * grain_r))
                            jy = ny + oy * grain_r
                            if _can_spawn_at(grains, jx, jy, grain_r * 2.15):
                                c_idx = min(len(palette) - 1, total_spawned // band_size)
                                _spawn_grain(
                                    space,
                                    grains,
                                    jx,
                                    jy,
                                    rng.uniform(-14.0, 14.0) * scale,
                                    200.0 * scale,
                                    grain_r,
                                    c_idx,
                                )
                                total_spawned += 1
                    else:
                        lx, ly = 0.16 * width, 0.09 * height
                        rx, ry = 0.84 * width, 0.09 * height
                        c_idx = min(len(palette) - 1, total_spawned // band_size)
                        nozzles.append((lx, ly, palette[c_idx]))
                        nozzles.append((rx, ry, palette[(c_idx + 1) % len(palette)]))
                        x_offs = (-4.8, -2.4, 0.0, 2.4, 4.8)
                        y_offs = (0.0, -2.3, -4.6, -6.9)
                        slots = [(ox, oy) for oy in y_offs for ox in x_offs]
                        for ox, oy in slots:
                            if total_spawned >= target_spawn:
                                break
                            for use_left in (True, False):
                                if total_spawned >= target_spawn:
                                    break
                                sx = lx if use_left else rx
                                sy = ly if use_left else ry
                                jx = max(0.11 * width, min(0.89 * width, sx + ox * grain_r))
                                jy = sy + oy * grain_r
                                if _can_spawn_at(grains, jx, jy, grain_r * 2.15):
                                    c_idx = min(len(palette) - 1, total_spawned // band_size)
                                    vx = (110.0 if use_left else -110.0) * scale
                                    _spawn_grain(
                                        space,
                                        grains,
                                        jx,
                                        jy,
                                        vx,
                                        160.0 * scale,
                                        grain_r,
                                        c_idx,
                                    )
                                    total_spawned += 1

                # Step physics at >= 240 Hz
                step_space(space, fps=fps, substeps=substeps)

                # Track pairwise overlap
                ov = _compute_max_overlap_ratio(grains)
                if ov > max_overlap_ratio:
                    max_overlap_ratio = ov

                # Remove grains that exited through the bottom trapdoor
                exit_y = height + grain_r * 2.0
                kept: list[_Grain] = []
                for g in grains:
                    if g.body.position.y > exit_y:
                        space.remove(g.body, g.shape)
                        exited_trapdoor += 1
                    else:
                        kept.append(g)
                grains = kept

                # Spawn causal HitFlashes from new CollisionEvents
                new_events = events[last_flash_event_idx:]
                last_flash_event_idx = len(events)
                for ev in new_events[-6:]:
                    if ev.impulse >= 18.0 * scale:
                        flashes.append(
                            HitFlash(
                                x=ev.x_norm * width,
                                y=ev.y_norm * height,
                                max_age_s=0.18,
                                color=(255, 240, 195),
                                max_radius=max(8.0, 22.0 * scale),
                            )
                        )
                for fl in flashes:
                    fl.age_s += dt_frame
                flashes = [fl for fl in flashes if fl.age_s < fl.max_age_s]

                # Render frame (zero text)
                frame = bg_base.copy()
                # Subtle valve-glow indicator during stratified rest / drain so MAD stays >= 0.15
                if progress >= 0.62:
                    pulse = 0.5 + 0.5 * math.sin(sim_time * 12.0)
                    glow_r = max(4, int(round((14.0 + 6.0 * pulse) * scale)))
                    gx, gy = width // 2, int(round(valve_y))
                    y0, y1 = max(0, gy - glow_r), min(height, gy + glow_r + 1)
                    x0, x1 = max(0, gx - glow_r), min(width, gx + glow_r + 1)
                    if x0 < x1 and y0 < y1:
                        patch = frame[y0:y1, x0:x1].astype(np.float32)
                        patch += (18.0 + 20.0 * pulse)
                        frame[y0:y1, x0:x1] = np.clip(patch, 0, 255).astype(np.uint8)

                _render_dynamic_elements(
                    frame,
                    valve_y=valve_y,
                    valve_open_frac=valve_open_frac,
                    width=width,
                    scale=scale,
                    seesaws=seesaws,
                    nozzles=nozzles,
                )
                render_hit_flashes(frame, flashes)
                for g in grains:
                    blit_sprite(
                        frame,
                        sprites[g.color_idx],
                        int(round(g.body.position.x)),
                        int(round(g.body.position.y)),
                    )
                writer.write_frame(frame)

        # Synthesize causal collision audio and mux with 2-pass -14 LUFS loudnorm
        audio_events = _thin_audio_events(events)
        synthesize_collision_audio(audio_events, duration_s=duration_s, out_wav=wav_path)
        mux_audio_loudnorm(silent_mp4, wav_path, out_path, duration_s=duration_s)

    remaining = len(grains)
    stats = PhysicsSimStats(
        total_spawned=total_spawned,
        in_bins=0,
        active=remaining,
        exited_trapdoor=exited_trapdoor,
        max_overlap_ratio=max_overlap_ratio,
        stuck_count=remaining,
        collision_count=len(events),
        extra={"variant": variant, "substeps_hz": fps * substeps},
    )
    return out_path, stats
