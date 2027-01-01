"""Two mechanically distinct 240Hz pymunk obstacle marble race variants."""

from __future__ import annotations

import math
import random
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pymunk
from PIL import Image, ImageDraw

from app.render.satisfying_core import (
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

type _StaticLine = tuple[tuple[float, float], tuple[float, float], float, tuple[int, int, int]]

MARBLE_VARIANTS: tuple[str, ...] = (
    "marble_plinko_funnels",
    "marble_rotating_gears",
)

# 8 distinct, high-contrast glowing marble palettes: (core_rgb, glow_rgb)
_MARBLE_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((255, 95, 109), (255, 140, 150)),   # Coral
    ((56, 224, 255), (120, 240, 255)),   # Cyan
    ((255, 208, 64), (255, 230, 130)),   # Gold
    ((110, 245, 130), (160, 255, 175)),  # Lime
    ((195, 115, 255), (220, 165, 255)),  # Violet
    ((255, 145, 55), (255, 185, 110)),   # Tangerine
    ((255, 105, 195), (255, 160, 220)),  # Rose
    ((95, 165, 255), (150, 200, 255)),   # Sky
)


@dataclass
class _MarbleEntity:
    index: int
    body: pymunk.Body
    shape: pymunk.Circle
    sprite: np.ndarray
    color: tuple[int, int, int]
    trail: list[tuple[float, float]] = field(default_factory=list)
    exited: bool = False
    last_check_pos: tuple[float, float] = (0.0, 0.0)
    immobile_time_s: float = 0.0


@dataclass
class _OscillatingGate:
    body: pymunk.Body
    base_x: float
    y: float
    amp_x: float
    omega: float
    phase: float
    half_len: float
    thickness: float
    color: tuple[int, int, int]


@dataclass
class _RotatingGear:
    body: pymunk.Body
    cx: float
    cy: float
    hub_r: float
    outer_r: float
    n_teeth: int
    angular_vel: float
    color: tuple[int, int, int]


@dataclass
class _SeesawFlipper:
    body: pymunk.Body
    pivot: tuple[float, float]
    half_len: float
    thickness: float
    color: tuple[int, int, int]


@dataclass
class _SwingingPaddle:
    body: pymunk.Body
    pivot: tuple[float, float]
    length: float
    thickness: float
    amp_rad: float
    omega: float
    color: tuple[int, int, int]


def _add_wall_segment(
    space: pymunk.Space,
    p0: tuple[float, float],
    p1: tuple[float, float],
    radius: float,
    elasticity: float = 0.55,
    friction: float = 0.08,
    collision_type: int = 1,
) -> pymunk.Segment:
    seg = pymunk.Segment(space.static_body, p0, p1, radius)
    seg.elasticity = elasticity
    seg.friction = friction
    seg.collision_type = collision_type
    space.add(seg)
    return seg


def _add_bumper(
    space: pymunk.Space,
    pos: tuple[float, float],
    radius: float,
    elasticity: float = 0.92,
) -> pymunk.Circle:
    circ = pymunk.Circle(space.static_body, radius, offset=pos)
    circ.elasticity = elasticity
    circ.friction = 0.05
    circ.collision_type = 3  # ball_peg -> glass harmonic audio
    space.add(circ)
    return circ


def _add_gear(
    space: pymunk.Space,
    cx: float,
    cy: float,
    hub_r: float,
    outer_r: float,
    n_teeth: int,
    angular_vel: float,
    tooth_thick: float,
    color: tuple[int, int, int],
) -> _RotatingGear:
    body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    body.position = (cx, cy)
    body.angular_velocity = angular_vel
    space.add(body)

    hub = pymunk.Circle(body, hub_r)
    hub.elasticity = 0.65
    hub.friction = 0.12
    hub.collision_type = 3
    space.add(hub)

    for i in range(n_teeth):
        ang = (2.0 * math.pi * i) / float(n_teeth)
        p_in = (math.cos(ang) * (hub_r * 0.8), math.sin(ang) * (hub_r * 0.8))
        p_out = (math.cos(ang) * outer_r, math.sin(ang) * outer_r)
        seg = pymunk.Segment(body, p_in, p_out, tooth_thick)
        seg.elasticity = 0.68
        seg.friction = 0.12
        seg.collision_type = 2
        space.add(seg)

    return _RotatingGear(
        body=body,
        cx=cx,
        cy=cy,
        hub_r=hub_r,
        outer_r=outer_r,
        n_teeth=n_teeth,
        angular_vel=angular_vel,
        color=color,
    )


def _add_seesaw_flipper(
    space: pymunk.Space,
    pivot: tuple[float, float],
    half_len: float,
    thickness: float,
    rest_angle: float,
    stiffness: float,
    damping: float,
    color: tuple[int, int, int],
) -> _SeesawFlipper:
    mass = 4.0
    moment = pymunk.moment_for_segment(mass, (-half_len, 0.0), (half_len, 0.0), thickness)
    body = pymunk.Body(mass, moment)
    body.position = pivot
    body.angle = rest_angle
    space.add(body)

    seg = pymunk.Segment(body, (-half_len, 0.0), (half_len, 0.0), thickness)
    seg.elasticity = 0.65
    seg.friction = 0.10
    seg.collision_type = 2
    space.add(seg)

    pin = pymunk.PinJoint(space.static_body, body, pivot, (0.0, 0.0))
    spring = pymunk.DampedRotarySpring(
        space.static_body, body, -rest_angle, stiffness, damping
    )
    limit = pymunk.RotaryLimitJoint(
        space.static_body, body, -rest_angle - 0.55, -rest_angle + 0.55
    )
    space.add(pin, spring, limit)

    return _SeesawFlipper(
        body=body,
        pivot=pivot,
        half_len=half_len,
        thickness=thickness,
        color=color,
    )


def _build_plinko_funnels(
    space: pymunk.Space,
    width: int,
    height: int,
    ball_r: float,
    time_scale: float,
) -> dict[str, Any]:
    """Build alternating angled funnels, oscillating gates, pinball bumpers, and finish paddle."""
    w, h = float(width), float(height)
    wall_r = max(3.0, ball_r * 0.42)
    static_lines: list[_StaticLine] = []
    bumpers: list[tuple[tuple[float, float], float, tuple[int, int, int]]] = []
    gates: list[_OscillatingGate] = []
    paddles: list[_SwingingPaddle] = []

    # Outer boundary rails
    rail_color = (70, 145, 220)
    for p0, p1 in [
        ((0.04 * w, 0.02 * h), (0.04 * w, 0.86 * h)),
        ((0.96 * w, 0.02 * h), (0.96 * w, 0.86 * h)),
    ]:
        _add_wall_segment(space, p0, p1, wall_r, elasticity=0.6)
        static_lines.append((p0, p1, wall_r, rail_color))

    # Stage 1 (Sparse): Alternating angled funnels + top oscillating gate
    funnel_color = (56, 210, 245)
    funnels_1 = [
        ((0.04 * w, 0.14 * h), (0.40 * w, 0.24 * h)),
        ((0.96 * w, 0.14 * h), (0.60 * w, 0.24 * h)),
        ((0.20 * w, 0.30 * h), (0.45 * w, 0.37 * h)),
        ((0.80 * w, 0.30 * h), (0.55 * w, 0.37 * h)),
    ]
    for p0, p1 in funnels_1:
        _add_wall_segment(space, p0, p1, wall_r, elasticity=0.45)
        static_lines.append((p0, p1, wall_r, funnel_color))

    # Oscillating gate 1 (y = 0.245 H)
    g1_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    g1_y = 0.245 * h
    g1_half = 0.11 * w
    g1_thick = max(3.5, ball_r * 0.48)
    g1_body.position = (0.50 * w, g1_y)
    space.add(g1_body)
    g1_seg = pymunk.Segment(g1_body, (-g1_half, 0.0), (g1_half, 0.0), g1_thick)
    g1_seg.elasticity = 0.78
    g1_seg.friction = 0.05
    g1_seg.collision_type = 2
    space.add(g1_seg)
    gates.append(
        _OscillatingGate(
            body=g1_body,
            base_x=0.50 * w,
            y=g1_y,
            amp_x=0.18 * w,
            omega=2.6 * time_scale,
            phase=0.0,
            half_len=g1_half,
            thickness=g1_thick,
            color=(255, 195, 75),
        )
    )

    # Stage 2 (Dense): Pinball bumper field + beveled divider + second oscillating gate
    bumper_r = max(6.0, ball_r * 1.15)
    bumper_rows = [
        (0.43 * h, (0.25, 0.50, 0.75)),
        (0.50 * h, (0.16, 0.38, 0.62, 0.84)),
        (0.57 * h, (0.26, 0.50, 0.74)),
    ]
    for y_pos, xs in bumper_rows:
        for xn in xs:
            pos = (xn * w, y_pos)
            _add_bumper(space, pos, bumper_r, elasticity=0.92)
            bumpers.append((pos, bumper_r, (255, 110, 185)))

    # Central beveled divider below bumpers (prevents balancing)
    div_half_w = max(4.0, ball_r * 0.45)
    add_beveled_divider(
        space,
        x=0.50 * w,
        y_top=0.63 * h,
        y_bot=0.71 * h,
        half_w=div_half_w,
        elasticity=0.55,
    )
    div_p0 = (0.50 * w, 0.63 * h - max(div_half_w * 1.5, 8.0))
    div_p1 = (0.50 * w, 0.71 * h)
    static_lines.append((div_p0, div_p1, div_half_w, (130, 195, 255)))

    # Oscillating gate 2 (y = 0.62 H, opposite phase)
    g2_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    g2_y = 0.615 * h
    g2_half = 0.12 * w
    g2_body.position = (0.50 * w, g2_y)
    space.add(g2_body)
    g2_seg = pymunk.Segment(g2_body, (-g2_half, 0.0), (g2_half, 0.0), g1_thick)
    g2_seg.elasticity = 0.78
    g2_seg.friction = 0.05
    g2_seg.collision_type = 2
    space.add(g2_seg)
    gates.append(
        _OscillatingGate(
            body=g2_body,
            base_x=0.50 * w,
            y=g2_y,
            amp_x=0.22 * w,
            omega=3.1 * time_scale,
            phase=math.pi,
            half_len=g2_half,
            thickness=g1_thick,
            color=(110, 245, 165),
        )
    )

    # Stage 3 (Climax -> Clean Finish Chute -> Bottom Exit Drain)
    chute_color = (90, 225, 255)
    chute_segs = [
        ((0.04 * w, 0.70 * h), (0.37 * w, 0.85 * h)),
        ((0.96 * w, 0.70 * h), (0.63 * w, 0.85 * h)),
        ((0.37 * w, 0.85 * h), (0.41 * w, 0.99 * h)),
        ((0.63 * w, 0.85 * h), (0.59 * w, 0.99 * h)),
    ]
    for p0, p1 in chute_segs:
        _add_wall_segment(space, p0, p1, wall_r, elasticity=0.52)
        static_lines.append((p0, p1, wall_r, chute_color))

    # Swinging finish paddle at (0.50 W, 0.72 H)
    pad_pivot = (0.50 * w, 0.72 * h)
    pad_len = 0.11 * w
    pad_thick = max(3.5, ball_r * 0.48)
    pad_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    pad_body.position = pad_pivot
    space.add(pad_body)
    pad_seg = pymunk.Segment(pad_body, (0.0, 0.0), (0.0, pad_len), pad_thick)
    pad_seg.elasticity = 0.62
    pad_seg.friction = 0.05
    pad_seg.collision_type = 2
    space.add(pad_seg)
    paddles.append(
        _SwingingPaddle(
            body=pad_body,
            pivot=pad_pivot,
            length=pad_len,
            thickness=pad_thick,
            amp_rad=0.65,
            omega=3.8 * time_scale,
            color=(255, 110, 145),
        )
    )

    return {
        "bg_rgb": (10, 14, 24),
        "static_lines": static_lines,
        "bumpers": bumpers,
        "gates": gates,
        "gears": [],
        "flippers": [],
        "paddles": paddles,
    }


def _build_rotating_gears(
    space: pymunk.Space,
    width: int,
    height: int,
    ball_r: float,
    time_scale: float,
) -> dict[str, Any]:
    """Build interlocking counter-rotating notched gears + spring-damped seesaw flippers."""
    w, h = float(width), float(height)
    wall_r = max(3.0, ball_r * 0.42)
    static_lines: list[_StaticLine] = []
    gears: list[_RotatingGear] = []
    flippers: list[_SeesawFlipper] = []

    rail_color = (145, 115, 245)
    # Outer walls + top entry funnels
    for p0, p1 in [
        ((0.04 * w, 0.02 * h), (0.04 * w, 0.85 * h)),
        ((0.96 * w, 0.02 * h), (0.96 * w, 0.85 * h)),
        ((0.04 * w, 0.11 * h), (0.28 * w, 0.19 * h)),
        ((0.96 * w, 0.11 * h), (0.72 * w, 0.19 * h)),
    ]:
        _add_wall_segment(space, p0, p1, wall_r, elasticity=0.55)
        static_lines.append((p0, p1, wall_r, rail_color))

    tooth_thick = max(3.0, ball_r * 0.38)
    # Stage 1 (Sparse -> Dense): Upper counter-rotating interlocking gear pair
    gears.append(
        _add_gear(
            space,
            cx=0.31 * w,
            cy=0.28 * h,
            hub_r=0.05 * w,
            outer_r=0.145 * w,
            n_teeth=6,
            angular_vel=2.1 * time_scale,
            tooth_thick=tooth_thick,
            color=(255, 200, 75),
        )
    )
    gears.append(
        _add_gear(
            space,
            cx=0.69 * w,
            cy=0.28 * h,
            hub_r=0.05 * w,
            outer_r=0.145 * w,
            n_teeth=6,
            angular_vel=-2.1 * time_scale,
            tooth_thick=tooth_thick,
            color=(75, 235, 215),
        )
    )

    # Stage 2 (Dense): Central giant notched wheel + two spring-damped seesaw flippers
    gears.append(
        _add_gear(
            space,
            cx=0.50 * w,
            cy=0.46 * h,
            hub_r=0.06 * w,
            outer_r=0.165 * w,
            n_teeth=8,
            angular_vel=2.3 * time_scale,
            tooth_thick=tooth_thick,
            color=(255, 115, 175),
        )
    )

    # Spring-damped seesaw flippers angled inward with wide wall clearance
    flip_half = 0.12 * w
    flip_thick = max(3.5, ball_r * 0.45)
    flippers.append(
        _add_seesaw_flipper(
            space,
            pivot=(0.25 * w, 0.58 * h),
            half_len=flip_half,
            thickness=flip_thick,
            rest_angle=0.26,
            stiffness=3200.0 * (time_scale ** 1.2),
            damping=180.0 * time_scale,
            color=(120, 245, 145),
        )
    )
    flippers.append(
        _add_seesaw_flipper(
            space,
            pivot=(0.75 * w, 0.58 * h),
            half_len=flip_half,
            thickness=flip_thick,
            rest_angle=-0.26,
            stiffness=3200.0 * (time_scale ** 1.2),
            damping=180.0 * time_scale,
            color=(120, 245, 145),
        )
    )

    # Stage 3 (Climax): Lower fast counter-rotating gear pair above chute
    gears.append(
        _add_gear(
            space,
            cx=0.33 * w,
            cy=0.69 * h,
            hub_r=0.045 * w,
            outer_r=0.125 * w,
            n_teeth=6,
            angular_vel=-2.6 * time_scale,
            tooth_thick=tooth_thick,
            color=(95, 195, 255),
        )
    )
    gears.append(
        _add_gear(
            space,
            cx=0.67 * w,
            cy=0.69 * h,
            hub_r=0.045 * w,
            outer_r=0.125 * w,
            n_teeth=6,
            angular_vel=2.6 * time_scale,
            tooth_thick=tooth_thick,
            color=(255, 165, 85),
        )
    )

    # Stage 4 (Burst finish chute -> bottom exit drain)
    chute_color = (180, 145, 255)
    for p0, p1 in [
        ((0.04 * w, 0.74 * h), (0.39 * w, 0.87 * h)),
        ((0.96 * w, 0.74 * h), (0.61 * w, 0.87 * h)),
        ((0.39 * w, 0.87 * h), (0.42 * w, 0.99 * h)),
        ((0.61 * w, 0.87 * h), (0.58 * w, 0.99 * h)),
    ]:
        _add_wall_segment(space, p0, p1, wall_r, elasticity=0.52)
        static_lines.append((p0, p1, wall_r, chute_color))

    return {
        "bg_rgb": (12, 10, 22),
        "static_lines": static_lines,
        "bumpers": [],
        "gates": [],
        "gears": gears,
        "flippers": flippers,
        "paddles": [],
    }


def _bake_static_background(
    width: int,
    height: int,
    bg_rgb: tuple[int, int, int],
    static_lines: list[_StaticLine],
    bumpers: list[tuple[tuple[float, float], float, tuple[int, int, int]]],
) -> np.ndarray:
    """Pre-render static playfield background with zero text."""
    base = create_playfield_frame(width, height, bg_rgb=bg_rgb)
    img = Image.fromarray(base, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Subtle vertical guide lanes (purely geometric, zero text)
    grid_col = (bg_rgb[0] + 10, bg_rgb[1] + 12, bg_rgb[2] + 18)
    for frac in (0.2, 0.4, 0.6, 0.8):
        gx = int(round(width * frac))
        draw.line([(gx, 0), (gx, height)], fill=grid_col, width=1)

    for p0, p1, thick, col in static_lines:
        lw = max(2, int(round(thick * 2.0)))
        draw.line([(p0[0], p0[1]), (p1[0], p1[1])], fill=col, width=lw)
        r_cap = max(1, lw // 2)
        for px, py in (p0, p1):
            draw.ellipse((px - r_cap, py - r_cap, px + r_cap, py + r_cap), fill=col)

    for (bx, by), br, col in bumpers:
        draw.ellipse(
            (bx - br, by - br, bx + br, by + br),
            fill=col,
            outline=(255, 220, 240),
            width=2,
        )

    return np.array(img, dtype=np.uint8)


def _draw_kinetic_obstacles(
    frame_rgb: np.ndarray,
    gates: list[_OscillatingGate],
    gears: list[_RotatingGear],
    flippers: list[_SeesawFlipper],
    paddles: list[_SwingingPaddle],
) -> np.ndarray:
    """Draw moving gears, gates, flippers, and paddles onto frame_rgb."""
    if not (gates or gears or flippers or paddles):
        return frame_rgb
    img = Image.fromarray(frame_rgb, mode="RGB")
    draw = ImageDraw.Draw(img)

    for gate in gates:
        gx, gy = gate.body.position
        lw = max(2, int(round(gate.thickness * 2.0)))
        x0, x1 = gx - gate.half_len, gx + gate.half_len
        draw.line([(x0, gy), (x1, gy)], fill=gate.color, width=lw)
        cap = max(2, lw // 2)
        draw.ellipse((x0 - cap, gy - cap, x0 + cap, gy + cap), fill=(255, 245, 210))
        draw.ellipse((x1 - cap, gy - cap, x1 + cap, gy + cap), fill=(255, 245, 210))

    for gear in gears:
        cx, cy = gear.body.position
        ang0 = gear.body.angle
        lw = max(2, int(round(gear.hub_r * 0.28)))
        for i in range(gear.n_teeth):
            ang = ang0 + (2.0 * math.pi * i) / float(gear.n_teeth)
            x1 = cx + math.cos(ang) * gear.outer_r
            y1 = cy + math.sin(ang) * gear.outer_r
            draw.line([(cx, cy), (x1, y1)], fill=gear.color, width=lw)
            cap = max(2, lw // 2)
            draw.ellipse((x1 - cap, y1 - cap, x1 + cap, y1 + cap), fill=(255, 255, 255))
        hr = gear.hub_r
        draw.ellipse(
            (cx - hr, cy - hr, cx + hr, cy + hr),
            fill=gear.color,
            outline=(255, 255, 255),
            width=2,
        )

    for flp in flippers:
        px, py = flp.body.position
        ang = flp.body.angle
        dx = math.cos(ang) * flp.half_len
        dy = math.sin(ang) * flp.half_len
        lw = max(2, int(round(flp.thickness * 2.0)))
        draw.line([(px - dx, py - dy), (px + dx, py + dy)], fill=flp.color, width=lw)
        pr = max(3, lw // 2 + 1)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(255, 255, 255))

    for pad in paddles:
        px, py = pad.body.position
        ang = pad.body.angle
        # Segment goes from (0, 0) to (0, length) in local coords
        ex = px - math.sin(ang) * pad.length
        ey = py + math.cos(ang) * pad.length
        lw = max(2, int(round(pad.thickness * 2.0)))
        draw.line([(px, py), (ex, ey)], fill=pad.color, width=lw)
        pr = max(3, lw // 2 + 1)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(255, 255, 255))

    return np.array(img, dtype=np.uint8)


def render_marble_variant(
    variant: str,
    *,
    seed: int = 42,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> tuple[Path, PhysicsSimStats]:
    """Render one of the two obstacle marble race variants with 240Hz physics and -14 LUFS audio."""
    if variant not in MARBLE_VARIANTS:
        raise ValueError(f"Unknown marble variant {variant!r}; expected one of {MARBLE_VARIANTS}")

    out_path = Path(out_path)
    rng = random.Random(seed)

    scale = float(height) / 1920.0
    time_scale = 20.0 / max(4.0, float(duration_s))
    base_g = 1100.0 if variant == "marble_plinko_funnels" else 1040.0
    gravity_y = base_g * scale * (time_scale ** 1.15)
    substeps = max(4, int(round(240.0 / float(fps))))

    space = create_space(gravity=(0.0, gravity_y), iterations=30, damping=0.998)
    ball_r = float(max(7, int(round(width * 0.021))))

    if variant == "marble_plinko_funnels":
        scene = _build_plinko_funnels(space, width, height, ball_r, time_scale)
    else:
        scene = _build_rotating_gears(space, width, height, ball_r, time_scale)

    base_bg = _bake_static_background(
        width,
        height,
        scene["bg_rgb"],
        scene["static_lines"],
        scene["bumpers"],
    )

    sim_time_s = 0.0
    events = attach_collision_recorder(
        space,
        width=width,
        height=height,
        get_time_fn=lambda: sim_time_s,
        min_impulse=max(2.0, 8.0 * scale),
    )

    # Pre-render 8 glowing marble sprites
    sprites = [
        make_ball_sprite(int(round(ball_r)), core, glow)
        for core, glow in _MARBLE_PALETTES
    ]

    # Staggered spawn schedule starting after frame 0 so frame 0 is clean & empty
    n_marbles = 8
    spawn_times = [
        (0.03 + 0.018 * i) * float(duration_s) for i in range(n_marbles)
    ]
    spawn_xs = [
        float(width) * (0.18 + 0.09 * i + rng.uniform(-0.02, 0.02))
        for i in range(n_marbles)
    ]
    rng.shuffle(spawn_xs)

    marbles: list[_MarbleEntity] = []
    spawned_idx = 0
    flashes: list[HitFlash] = []
    last_event_idx = 0
    max_overlap_ratio = 0.0
    stuck_count = 0

    total_frames = max(1, int(round(float(duration_s) * float(fps))))
    dt_frame = 1.0 / float(fps)

    with tempfile.TemporaryDirectory() as tmp_dir:
        raw_mp4 = Path(tmp_dir) / "raw_video.mp4"
        wav_path = Path(tmp_dir) / "collisions.wav"

        with FFmpegStreamWriter(raw_mp4, width=width, height=height, fps=fps) as writer:
            for frame_idx in range(total_frames):
                sim_time_s = float(frame_idx) * dt_frame

                # Spawn marbles on schedule
                while spawned_idx < n_marbles and sim_time_s >= spawn_times[spawned_idx]:
                    core_col, _ = _MARBLE_PALETTES[spawned_idx]
                    mass = 1.0
                    moment = pymunk.moment_for_circle(mass, 0.0, ball_r)
                    body = pymunk.Body(mass, moment)
                    sx = spawn_xs[spawned_idx]
                    sy = float(height) * 0.03
                    body.position = (sx, sy)
                    body.velocity = (rng.uniform(-25.0, 25.0) * scale, 20.0 * scale)
                    shape = pymunk.Circle(body, ball_r)
                    shape.elasticity = 0.72
                    shape.friction = 0.06
                    shape.collision_type = 1
                    space.add(body, shape)
                    marbles.append(
                        _MarbleEntity(
                            index=spawned_idx,
                            body=body,
                            shape=shape,
                            sprite=sprites[spawned_idx],
                            color=core_col,
                            last_check_pos=(sx, sy),
                        )
                    )
                    spawned_idx += 1

                # Update kinematic obstacles
                for gate in scene["gates"]:
                    new_x = gate.base_x + gate.amp_x * math.sin(
                        gate.omega * sim_time_s + gate.phase
                    )
                    vx = gate.amp_x * gate.omega * math.cos(
                        gate.omega * sim_time_s + gate.phase
                    )
                    gate.body.position = (new_x, gate.y)
                    gate.body.velocity = (vx, 0.0)

                for pad in scene["paddles"]:
                    ang = pad.amp_rad * math.sin(pad.omega * sim_time_s)
                    avel = pad.amp_rad * pad.omega * math.cos(pad.omega * sim_time_s)
                    pad.body.angle = ang
                    pad.body.angular_velocity = avel

                # Step physics at >= 240Hz
                step_space(space, fps=fps, substeps=substeps)

                # Spawn causal hit-flashes for newly recorded CollisionEvents
                while last_event_idx < len(events):
                    ev = events[last_event_idx]
                    last_event_idx += 1
                    flash_col = (140, 235, 255) if ev.kind == "ball_peg" else (255, 235, 165)
                    flashes.append(
                        HitFlash(
                            x=ev.x_norm * float(width),
                            y=ev.y_norm * float(height),
                            age_s=0.0,
                            max_age_s=0.20,
                            color=flash_col,
                            max_radius=max(12.0, ball_r * 2.2),
                        )
                    )

                # Age flashes & prune expired
                for fl in flashes:
                    fl.age_s += dt_frame
                flashes = [fl for fl in flashes if fl.age_s < fl.max_age_s]

                # Check interpenetration, trails, and bottom exit drain
                active_marbles: list[_MarbleEntity] = []
                for m in marbles:
                    if m.exited:
                        continue
                    px, py = float(m.body.position.x), float(m.body.position.y)
                    if py > float(height) + 2.2 * ball_r:
                        m.exited = True
                        space.remove(m.shape, m.body)
                        continue
                    m.trail.append((px, py))
                    if len(m.trail) > 5:
                        m.trail.pop(0)

                    # Track stuckness
                    dist_moved = math.hypot(px - m.last_check_pos[0], py - m.last_check_pos[1])
                    if dist_moved < 0.35 * ball_r:
                        m.immobile_time_s += dt_frame
                    else:
                        m.immobile_time_s = 0.0
                        m.last_check_pos = (px, py)
                    active_marbles.append(m)

                for i in range(len(active_marbles)):
                    p1 = active_marbles[i].body.position
                    for j in range(i + 1, len(active_marbles)):
                        p2 = active_marbles[j].body.position
                        dist = math.hypot(p1.x - p2.x, p1.y - p2.y)
                        overlap = max(0.0, (2.0 * ball_r - dist) / (2.0 * ball_r))
                        if overlap > max_overlap_ratio:
                            max_overlap_ratio = overlap

                # Compose frame
                frame = base_bg.copy()
                frame = _draw_kinetic_obstacles(
                    frame,
                    scene["gates"],
                    scene["gears"],
                    scene["flippers"],
                    scene["paddles"],
                )
                if flashes:
                    render_hit_flashes(frame, flashes)

                # Subtle motion trails + glowing marble sprites
                for m in active_marbles:
                    for t_idx, (tx, ty) in enumerate(m.trail[:-1]):
                        tr_r = max(1, int(round(ball_r * 0.25 * (t_idx + 1) / len(m.trail))))
                        ix, iy = int(round(tx)), int(round(ty))
                        x0, x1 = max(0, ix - tr_r), min(width, ix + tr_r + 1)
                        y0, y1 = max(0, iy - tr_r), min(height, iy + tr_r + 1)
                        if x0 < x1 and y0 < y1:
                            frame[y0:y1, x0:x1] = (
                                frame[y0:y1, x0:x1].astype(np.uint16) * 2
                                + np.array(m.color, dtype=np.uint16)
                            ) // 3
                    blit_sprite(
                        frame,
                        m.sprite,
                        int(round(m.body.position.x)),
                        int(round(m.body.position.y)),
                    )

                writer.write_frame(frame)

        # Count any marble still immobile at end
        for m in marbles:
            if not m.exited and m.immobile_time_s > 0.8:
                stuck_count += 1

        synthesize_collision_audio(events, duration_s=duration_s, out_wav=wav_path)
        mux_audio_loudnorm(raw_mp4, wav_path, out_path, duration_s=duration_s)

    exited_count = sum(1 for m in marbles if m.exited)
    active_count = sum(1 for m in marbles if not m.exited)
    stats = PhysicsSimStats(
        total_spawned=n_marbles,
        in_bins=0,
        active=active_count,
        exited_trapdoor=exited_count,
        max_overlap_ratio=float(max_overlap_ratio),
        stuck_count=stuck_count,
        collision_count=len(events),
        extra={"variant": variant, "seed": seed, "substeps": substeps},
    )
    return out_path, stats
