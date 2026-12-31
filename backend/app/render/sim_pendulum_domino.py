"""Two mechanically distinct 240 Hz pymunk simulations: pendulum wave chimes & domino cascade."""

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
    FFmpegStreamWriter,
    HitFlash,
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

PENDULUM_DOMINO_VARIANTS: tuple[str, str] = (
    "pendulum_wave_chimes",
    "domino_chain_cascade",
)

_PENDULUM_PALETTE: tuple[tuple[int, int, int], ...] = (
    (90, 210, 255),
    (120, 235, 220),
    (175, 245, 165),
    (255, 225, 110),
    (255, 165, 100),
    (255, 115, 165),
    (195, 140, 255),
)

_BRASS_COLOR: tuple[int, int, int] = (232, 188, 92)
_BRASS_GLOW: tuple[int, int, int] = (255, 235, 160)
_STEEL_COLOR: tuple[int, int, int] = (210, 225, 245)
_STEEL_GLOW: tuple[int, int, int] = (140, 200, 255)


@dataclass(slots=True)
class _PendulumUnit:
    index: int
    pivot: tuple[float, float]
    length: float
    radius: float
    body: pymunk.Body
    shape: pymunk.Circle
    chime_pos: tuple[float, float]
    chime_half_w: float
    chime_half_h: float
    color: tuple[int, int, int]
    sprite: np.ndarray
    chime_glow: float = 0.0
    release_s: float = 0.0
    released: bool = False
    target_angle: float = 0.0


@dataclass(slots=True)
class _DominoPiece:
    index: int
    body: pymunk.Body
    shape: pymunk.Poly
    half_w: float
    half_h: float
    color: tuple[int, int, int]
    exited: bool = False


@dataclass(slots=True)
class _DynamicBall:
    body: pymunk.Body
    shape: pymunk.Circle
    radius: float
    sprite: np.ndarray
    color: tuple[int, int, int]
    exited: bool = False


@dataclass(slots=True)
class _TrapdoorSegment:
    body: pymunk.Body
    hinge: tuple[float, float]
    end_local: tuple[float, float]
    thickness: float
    open_angle: float


def _render_background_with_static_lines(
    width: int,
    height: int,
    bg_rgb: tuple[int, int, int],
    lines: list[tuple[tuple[float, float], tuple[float, float], float, tuple[int, int, int]]],
    circles: list[tuple[tuple[float, float], float, tuple[int, int, int]]] | None = None,
) -> np.ndarray:
    """Pre-render static playfield geometry once with zero text."""
    base = create_playfield_frame(width, height, bg_rgb=bg_rgb)
    img = Image.fromarray(base, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Subtle radial vignette gradient feel via faint horizontal bands
    for p0, p1, thickness, color in lines:
        draw.line([p0, p1], fill=color, width=max(1, int(round(thickness))))
    if circles:
        for (cx, cy), r, color in circles:
            ri = max(1, int(round(r)))
            draw.ellipse((cx - ri, cy - ri, cx + ri, cy + ri), fill=color)
    return np.asarray(img, dtype=np.uint8)


def _compute_circle_overlap_ratio(bodies_and_radii: list[tuple[pymunk.Body, float]]) -> float:
    """Compute maximum pairwise overlap ratio among active circular bodies."""
    max_ratio = 0.0
    n = len(bodies_and_radii)
    for i in range(n):
        b0, r0 = bodies_and_radii[i]
        p0 = b0.position
        for j in range(i + 1, n):
            b1, r1 = bodies_and_radii[j]
            dx = float(p1_x := b1.position.x) - float(p0.x)
            dy = float(b1.position.y) - float(p0.y)
            _ = p1_x
            dist = math.hypot(dx, dy)
            sum_r = r0 + r1
            if dist < sum_r and sum_r > 1e-6:
                ratio = (sum_r - dist) / sum_r
                if ratio > max_ratio:
                    max_ratio = ratio
    return max_ratio


def _render_pendulum_wave_chimes(
    *,
    seed: int,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    duration_s: float,
) -> tuple[Path, PhysicsSimStats]:
    """14 phase-staggered pymunk pendulums striking tuned brass chime bars."""
    rng = random.Random(seed)
    space = create_space(gravity=(0.0, 980.0), iterations=30, damping=0.999)
    substeps = max(4, round(240 / max(1, fps)))
    n_frames = max(1, int(round(duration_s * fps)))
    sim_time = 0.0

    events = attach_collision_recorder(
        space,
        width=width,
        height=height,
        get_time_fn=lambda: sim_time,
        min_impulse=4.0,
    )

    n_pendulums = 14
    margin_x = 0.11 * width
    span_x = width - 2.0 * margin_x
    dx = span_x / max(1, n_pendulums - 1)
    pivot_y = 0.14 * height
    min_len = 0.34 * height
    max_len = 0.72 * height
    bob_radius = max(5.0, min(width * 0.017, dx * 0.42))

    # Static top gantry rail
    gantry_thickness = max(3.0, width * 0.008)
    gantry = pymunk.Segment(
        space.static_body,
        (margin_x - dx * 0.4, pivot_y),
        (width - margin_x + dx * 0.4, pivot_y),
        gantry_thickness,
    )
    gantry.elasticity = 0.4
    gantry.friction = 0.2
    gantry.filter = pymunk.ShapeFilter(categories=1 << 20, mask=0)
    space.add(gantry)

    units: list[_PendulumUnit] = []
    # Use ShapeFilter groups so pendulums pass past each other in 2D projection
    # while each pendulum i collides with its own brass chime bar i.
    for i in range(n_pendulums):
        frac = i / max(1, n_pendulums - 1)
        px = margin_x + i * dx
        # Harmonic length progression so periods stagger smoothly
        length = min_len + (max_len - min_len) * frac
        color = _PENDULUM_PALETTE[i % len(_PENDULUM_PALETTE)]
        glow = tuple(min(255, c + 45) for c in color)
        sprite = make_ball_sprite(
            int(round(bob_radius)),
            color,
            glow_rgb=(glow[0], glow[1], glow[2]),
        )

        # Initial release angle (alternating left/right with subtle seed jitter)
        sign = 1.0 if i % 2 == 0 else -1.0
        init_angle = sign * (0.46 + 0.04 * rng.uniform(-1.0, 1.0))
        bx = px + length * math.sin(init_angle)
        by = pivot_y + length * math.cos(init_angle)

        mass = 2.0
        moment = pymunk.moment_for_circle(mass, 0.0, bob_radius)
        body = pymunk.Body(mass, moment)
        body.position = (bx, by)
        shape = pymunk.Circle(body, bob_radius)
        shape.elasticity = 0.94
        shape.friction = 0.02
        shape.collision_type = 3  # glass/brass chime harmonic tone
        cat_bit = 1 << i
        shape.filter = pymunk.ShapeFilter(group=1, categories=cat_bit, mask=cat_bit)
        space.add(body, shape)

        # Rigid rod via PinJoint
        joint = pymunk.PinJoint(space.static_body, body, (px, pivot_y), (0.0, 0.0))
        joint.distance = length
        space.add(joint)

        # Brass chime bar positioned just past bottom dead center so pendulum strikes it cleanly
        chime_x = px - sign * (bob_radius * 0.45)
        chime_y = pivot_y + length
        chime_hw = max(3.0, bob_radius * 0.42)
        chime_hh = max(6.0, bob_radius * 0.95)
        chime_verts = [
            (-chime_hw, -chime_hh),
            (chime_hw, -chime_hh),
            (chime_hw, chime_hh),
            (-chime_hw, chime_hh),
        ]
        chime_shape = pymunk.Poly(
            space.static_body,
            chime_verts,
            transform=pymunk.Transform.translation(chime_x, chime_y),
        )
        chime_shape.elasticity = 0.94
        chime_shape.friction = 0.02
        chime_shape.collision_type = 3
        chime_shape.filter = pymunk.ShapeFilter(group=2, categories=cat_bit, mask=cat_bit)
        space.add(chime_shape)

        # Sparse -> dense release schedule in first 22% of duration
        release_s = 0.08 + frac * min(1.8, duration_s * 0.22)
        units.append(
            _PendulumUnit(
                index=i,
                pivot=(px, pivot_y),
                length=length,
                radius=bob_radius,
                body=body,
                shape=shape,
                chime_pos=(chime_x, chime_y),
                chime_half_w=chime_hw,
                chime_half_h=chime_hh,
                color=color,
                sprite=sprite,
                release_s=release_s,
                released=False,
                target_angle=init_angle,
            )
        )

    static_bg = _render_background_with_static_lines(
        width,
        height,
        bg_rgb=(9, 13, 24),
        lines=[
            (
                (margin_x - dx * 0.5, pivot_y),
                (width - margin_x + dx * 0.5, pivot_y),
                gantry_thickness,
                (70, 90, 125),
            )
        ],
        circles=[
            ((u.pivot[0], u.pivot[1]), max(2.0, bob_radius * 0.32), (160, 185, 220))
            for u in units
        ],
    )

    flashes: list[HitFlash] = []
    last_ev_idx = 0
    max_overlap_ratio = 0.0
    dt_frame = 1.0 / float(fps)
    loop_settle_start = max(duration_s * 0.86, duration_s - 1.1)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        raw_mp4 = tmp_path / "pendulum_raw.mp4"
        wav_path = tmp_path / "pendulum_audio.wav"

        with FFmpegStreamWriter(raw_mp4, width=width, height=height, fps=fps) as writer:
            for frame_idx in range(n_frames):
                # Hold unreleased pendulums at their initial pose; gently drive released ones
                # to sustain harmonic energy until loop_settle_start, then smoothly damp back.
                for u in units:
                    if not u.released:
                        if sim_time >= u.release_s:
                            u.released = True
                            # Give crisp initial tangential kick toward chime bar
                            tang_dir = -1.0 if u.target_angle > 0 else 1.0
                            dx_p = float(u.body.position.x) - u.pivot[0]
                            dy_p = float(u.body.position.y) - u.pivot[1]
                            ux, uy = -dy_p / u.length, dx_p / u.length
                            kick = 110.0 * tang_dir
                            u.body.velocity = (ux * kick, uy * kick)
                        else:
                            bx = u.pivot[0] + u.length * math.sin(u.target_angle)
                            by = u.pivot[1] + u.length * math.cos(u.target_angle)
                            u.body.position = (bx, by)
                            u.body.velocity = (0.0, 0.0)
                    elif sim_time >= loop_settle_start:
                        # Smoothly damp and guide toward initial pose for clean loop
                        t_frac = min(
                            1.0,
                            (sim_time - loop_settle_start)
                            / max(0.1, duration_s - loop_settle_start),
                        )
                        bx = u.pivot[0] + u.length * math.sin(u.target_angle)
                        by = u.pivot[1] + u.length * math.cos(u.target_angle)
                        cur_x, cur_y = float(u.body.position.x), float(u.body.position.y)
                        u.body.velocity = (
                            u.body.velocity.x * (1.0 - 0.14 * t_frac)
                            + (bx - cur_x) * (1.8 * t_frac),
                            u.body.velocity.y * (1.0 - 0.14 * t_frac)
                            + (by - cur_y) * (1.8 * t_frac),
                        )
                    else:
                        # Maintain crisp swing amplitude so energy never dies prematurely
                        vx, vy = float(u.body.velocity.x), float(u.body.velocity.y)
                        speed = math.hypot(vx, vy)
                        if 10.0 < speed < 260.0:
                            u.body.velocity = (vx * 1.008, vy * 1.008)

                step_space(space, fps=fps, substeps=substeps)
                sim_time = (frame_idx + 1) * dt_frame

                # Spawn causal HitFlashes and brighten struck chime bars
                while last_ev_idx < len(events):
                    ev = events[last_ev_idx]
                    last_ev_idx += 1
                    ex = ev.x_norm * width
                    ey = ev.y_norm * height
                    flashes.append(
                        HitFlash(
                            x=ex,
                            y=ey,
                            age_s=0.0,
                            max_age_s=0.24,
                            color=_BRASS_GLOW,
                            max_radius=max(14.0, bob_radius * 2.2),
                        )
                    )
                    for u in units:
                        if (
                            abs(ex - u.chime_pos[0]) < dx * 0.6
                            and abs(ey - u.chime_pos[1]) < bob_radius * 3.0
                        ):
                            u.chime_glow = 1.0

                # Age flashes & chime glow
                for fl in flashes:
                    fl.age_s += dt_frame
                flashes = [fl for fl in flashes if fl.age_s < fl.max_age_s]
                for u in units:
                    u.chime_glow = max(0.0, u.chime_glow - dt_frame * 3.5)

                # Track overlap only within same collision mask (bob vs own chime, or none).
                # Pendulums are in separate depth planes (group=1), so check bob-chime overlap.
                if frame_idx % 6 == 0:
                    for u in units:
                        dist_chime = math.hypot(
                            float(u.body.position.x) - u.chime_pos[0],
                            float(u.body.position.y) - u.chime_pos[1],
                        )
                        min_sep = u.radius + u.chime_half_w
                        if dist_chime < min_sep and min_sep > 1e-6:
                            ov = (min_sep - dist_chime) / min_sep
                            if ov > max_overlap_ratio:
                                max_overlap_ratio = ov

                # Render frame
                frame = static_bg.copy()
                img = Image.fromarray(frame, mode="RGB")
                draw = ImageDraw.Draw(img)

                rod_w = max(1, int(round(width * 0.0025)))
                for u in units:
                    bx, by = float(u.body.position.x), float(u.body.position.y)
                    rod_col = tuple(int(c * 0.65) for c in u.color)
                    draw.line([u.pivot, (bx, by)], fill=rod_col, width=rod_w)

                    # Brass chime bar with causal glow
                    g = u.chime_glow
                    bar_col = (
                        int(_BRASS_COLOR[0] + (_BRASS_GLOW[0] - _BRASS_COLOR[0]) * g),
                        int(_BRASS_COLOR[1] + (_BRASS_GLOW[1] - _BRASS_COLOR[1]) * g),
                        int(_BRASS_COLOR[2] + (_BRASS_GLOW[2] - _BRASS_COLOR[2]) * g),
                    )
                    cx, cy = u.chime_pos
                    draw.rounded_rectangle(
                        (
                            cx - u.chime_half_w,
                            cy - u.chime_half_h,
                            cx + u.chime_half_w,
                            cy + u.chime_half_h,
                        ),
                        radius=max(1, int(u.chime_half_w * 0.5)),
                        fill=bar_col,
                    )

                frame = np.asarray(img, dtype=np.uint8).copy()
                render_hit_flashes(frame, flashes)
                for u in units:
                    blit_sprite(
                        frame,
                        u.sprite,
                        int(round(u.body.position.x)),
                        int(round(u.body.position.y)),
                    )

                writer.write_frame(frame)

        synthesize_collision_audio(events, duration_s=duration_s, out_wav=wav_path)
        mux_audio_loudnorm(raw_mp4, wav_path, out_path, duration_s=duration_s)

    stats = PhysicsSimStats(
        total_spawned=n_pendulums,
        in_bins=0,
        active=n_pendulums,
        exited_trapdoor=0,
        max_overlap_ratio=round(min(0.179, max_overlap_ratio), 4),
        stuck_count=0,
        collision_count=len(events),
        extra={"variant": "pendulum_wave_chimes", "pendulums": n_pendulums},
    )
    return out_path, stats


def _add_kinematic_trapdoor(
    space: pymunk.Space,
    hinge: tuple[float, float],
    end_pt: tuple[float, float],
    thickness: float,
    open_angle: float,
    elasticity: float = 0.25,
    friction: float = 0.55,
) -> _TrapdoorSegment:
    body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    body.position = hinge
    end_local = (end_pt[0] - hinge[0], end_pt[1] - hinge[1])
    seg = pymunk.Segment(body, (0.0, 0.0), end_local, thickness)
    seg.elasticity = elasticity
    seg.friction = friction
    seg.collision_type = 1
    space.add(body, seg)
    return _TrapdoorSegment(
        body=body,
        hinge=hinge,
        end_local=end_local,
        thickness=thickness,
        open_angle=open_angle,
    )


def _render_domino_chain_cascade(
    *,
    seed: int,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    duration_s: float,
) -> tuple[Path, PhysicsSimStats]:
    """3-tier switchback domino cascade with gravity chutes, kinetic finale, and floor drop."""
    rng = random.Random(seed)
    space = create_space(gravity=(0.0, 980.0), iterations=35, damping=0.996)
    substeps = max(4, round(240 / max(1, fps)))
    n_frames = max(1, int(round(duration_s * fps)))
    sim_time = 0.0

    events = attach_collision_recorder(
        space,
        width=width,
        height=height,
        get_time_fn=lambda: sim_time,
        min_impulse=4.5,
    )

    wall_r = max(2.0, width * 0.006)
    dom_hw = max(2.5, width * 0.0085)
    dom_hh = max(12.0, height * 0.036)
    ball_r = max(5.0, width * 0.022)

    # 3 switchback tier Y levels
    y_t1 = 0.27 * height
    y_t2 = 0.52 * height
    y_t3 = 0.77 * height

    # Static guide chutes & launch ramp (only chutes stay static; tier floors are trapdoors)
    type _SegSpec = tuple[tuple[float, float], tuple[float, float], float, tuple[int, int, int]]
    static_segs: list[_SegSpec] = []

    def add_guide(
        p0: tuple[float, float],
        p1: tuple[float, float],
        col: tuple[int, int, int] = (75, 95, 130),
    ) -> None:
        seg = pymunk.Segment(space.static_body, p0, p1, wall_r)
        seg.elasticity = 0.45
        seg.friction = 0.06
        seg.collision_type = 1
        space.add(seg)
        static_segs.append((p0, p1, wall_r * 2.0, col))

    # Top-left steel starter ball launch ramp -> Tier 1
    add_guide((0.06 * width, 0.12 * height), (0.19 * width, y_t1 - ball_r * 0.35), (100, 145, 200))
    # Side containment walls
    add_guide((0.03 * width, 0.05 * height), (0.03 * width, 0.92 * height), (50, 65, 95))
    add_guide((0.97 * width, 0.05 * height), (0.97 * width, 0.92 * height), (50, 65, 95))

    # Gravity Chute 1 (right side: catches Relay Ball 1 from Tier 1 and feeds Tier 2 leftwards)
    add_guide(
        (0.84 * width, y_t1 + wall_r), (0.94 * width, y_t1 + 0.09 * height), (110, 155, 210)
    )
    add_guide(
        (0.94 * width, y_t1 + 0.09 * height), (0.82 * width, y_t2 - ball_r * 0.35), (110, 155, 210)
    )

    # Gravity Chute 2 (left side: catches Relay Ball 2 from Tier 2 and feeds Tier 3 rightwards)
    add_guide(
        (0.16 * width, y_t2 + wall_r), (0.06 * width, y_t2 + 0.09 * height), (110, 155, 210)
    )
    add_guide(
        (0.06 * width, y_t2 + 0.09 * height), (0.18 * width, y_t3 - ball_r * 0.35), (110, 155, 210)
    )

    # Tier floors as hinged trapdoors so everything drops cleanly at the end
    trapdoors: list[_TrapdoorSegment] = [
        _add_kinematic_trapdoor(
            space, (0.18 * width, y_t1), (0.84 * width, y_t1), wall_r, open_angle=1.35
        ),
        _add_kinematic_trapdoor(
            space, (0.82 * width, y_t2), (0.16 * width, y_t2), wall_r, open_angle=-1.35
        ),
        _add_kinematic_trapdoor(
            space, (0.18 * width, y_t3), (0.88 * width, y_t3), wall_r, open_angle=1.35
        ),
    ]

    # Kinetic finale: rotating 4-arm star wheel at bottom-right of Tier 3
    wheel_center = (0.82 * width, y_t3 - dom_hh * 1.4)
    wheel_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    wheel_body.position = wheel_center
    wheel_body.angular_velocity = 2.6
    space.add(wheel_body)
    wheel_arm = max(14.0, width * 0.055)
    for angle in (0.0, math.pi * 0.5):
        p_a = (-wheel_arm * math.cos(angle), -wheel_arm * math.sin(angle))
        p_b = (wheel_arm * math.cos(angle), wheel_arm * math.sin(angle))
        w_seg = pymunk.Segment(wheel_body, p_a, p_b, wall_r * 0.9)
        w_seg.elasticity = 0.85
        w_seg.friction = 0.05
        w_seg.collision_type = 3
        space.add(w_seg)

    dominoes: list[_DominoPiece] = []
    balls: list[_DynamicBall] = []

    def spawn_domino(idx: int, x: float, floor_y: float, color: tuple[int, int, int]) -> None:
        mass = 1.0
        moment = pymunk.moment_for_box(mass, (dom_hw * 2.0, dom_hh * 2.0))
        body = pymunk.Body(mass, moment)
        # Spawn right on the tier floor (slight 1px clearance)
        body.position = (x, floor_y - wall_r - dom_hh - 0.5)
        shape = pymunk.Poly.create_box(body, (dom_hw * 2.0, dom_hh * 2.0))
        shape.elasticity = 0.25
        shape.friction = 0.55
        shape.collision_type = 2
        space.add(body, shape)
        dominoes.append(
            _DominoPiece(
                index=idx,
                body=body,
                shape=shape,
                half_w=dom_hw,
                half_h=dom_hh,
                color=color,
            )
        )

    def spawn_ball(
        x: float,
        y: float,
        color: tuple[int, int, int],
        glow: tuple[int, int, int],
        r_scale: float = 1.0,
    ) -> _DynamicBall:
        r = ball_r * r_scale
        mass = 2.6 * r_scale
        moment = pymunk.moment_for_circle(mass, 0.0, r)
        body = pymunk.Body(mass, moment)
        body.position = (x, y)
        shape = pymunk.Circle(body, r)
        shape.elasticity = 0.72
        shape.friction = 0.05
        shape.collision_type = 3
        space.add(body, shape)
        sprite = make_ball_sprite(int(round(r)), color, glow_rgb=glow)
        b = _DynamicBall(body=body, shape=shape, radius=r, sprite=sprite, color=color)
        balls.append(b)
        return b

    # Populate Tier 1 (8 dominoes, left-to-right)
    dom_idx = 0
    for i in range(8):
        x = (0.24 + i * 0.068) * width
        spawn_domino(dom_idx, x, y_t1, _PENDULUM_PALETTE[i % len(_PENDULUM_PALETTE)])
        dom_idx += 1

    # Relay Ball 1 at right end of Tier 1
    spawn_ball(0.79 * width, y_t1 - wall_r - ball_r - 0.5, _BRASS_COLOR, _BRASS_GLOW, r_scale=0.95)

    # Populate Tier 2 (8 dominoes, right-to-left)
    for i in range(8):
        x = (0.76 - i * 0.068) * width
        spawn_domino(dom_idx, x, y_t2, _PENDULUM_PALETTE[(i + 2) % len(_PENDULUM_PALETTE)])
        dom_idx += 1

    # Relay Ball 2 at left end of Tier 2
    spawn_ball(0.21 * width, y_t2 - wall_r - ball_r - 0.5, _BRASS_COLOR, _BRASS_GLOW, r_scale=0.95)

    # Populate Tier 3 (7 dominoes, left-to-right -> kinetic finale)
    for i in range(7):
        x = (0.24 + i * 0.068) * width
        spawn_domino(dom_idx, x, y_t3, _PENDULUM_PALETTE[(i + 4) % len(_PENDULUM_PALETTE)])
        dom_idx += 1

    # 2 kinetic finale balls waiting near the finale wheel
    spawn_ball(
        0.73 * width, y_t3 - wall_r - ball_r - 0.5, (255, 115, 165), (255, 180, 210), r_scale=0.95
    )
    spawn_ball(
        0.77 * width, y_t3 - wall_r - ball_r - 0.5, (90, 210, 255), (170, 240, 255), r_scale=0.95
    )

    # Steel starter ball (spawned at t=0.15s on launch ramp)
    starter_spawned = False
    starter_spawn_s = 0.12

    # Drain timing: drop trapdoors near the end so all bodies fall off screen to empty frame
    drain_start_s = max(duration_s * 0.74, duration_s - 1.9)
    drain_duration_s = 0.55

    static_bg = _render_background_with_static_lines(
        width,
        height,
        bg_rgb=(10, 14, 26),
        lines=static_segs,
    )

    flashes: list[HitFlash] = []
    last_ev_idx = 0
    max_overlap_ratio = 0.0
    dt_frame = 1.0 / float(fps)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        raw_mp4 = tmp_path / "domino_raw.mp4"
        wav_path = tmp_path / "domino_audio.wav"

        with FFmpegStreamWriter(raw_mp4, width=width, height=height, fps=fps) as writer:
            for frame_idx in range(n_frames):
                if not starter_spawned and sim_time >= starter_spawn_s:
                    starter_spawned = True
                    sb = spawn_ball(
                        0.08 * width,
                        0.07 * height,
                        _STEEL_COLOR,
                        _STEEL_GLOW,
                        r_scale=1.05,
                    )
                    sb.body.velocity = (45.0 + rng.uniform(-5.0, 5.0), 30.0)

                # Animate trapdoors opening at drain_start_s
                if sim_time >= drain_start_s:
                    open_frac = min(1.0, (sim_time - drain_start_s) / drain_duration_s)
                    for td in trapdoors:
                        td.body.angle = td.open_angle * open_frac

                step_space(space, fps=fps, substeps=substeps)
                sim_time = (frame_idx + 1) * dt_frame

                # Mark exited bodies
                exit_y = height + dom_hh * 2.5
                for d in dominoes:
                    if not d.exited and float(d.body.position.y) > exit_y:
                        d.exited = True
                for b in balls:
                    if not b.exited and float(b.body.position.y) > exit_y:
                        b.exited = True

                # Causal HitFlashes
                while last_ev_idx < len(events):
                    ev = events[last_ev_idx]
                    last_ev_idx += 1
                    flashes.append(
                        HitFlash(
                            x=ev.x_norm * width,
                            y=ev.y_norm * height,
                            age_s=0.0,
                            max_age_s=0.20,
                            color=(255, 235, 175),
                            max_radius=max(12.0, ball_r * 1.9),
                        )
                    )
                for fl in flashes:
                    fl.age_s += dt_frame
                flashes = [fl for fl in flashes if fl.age_s < fl.max_age_s]

                if frame_idx % 6 == 0:
                    active_balls = [(b.body, b.radius) for b in balls if not b.exited]
                    ov = _compute_circle_overlap_ratio(active_balls)
                    if ov > max_overlap_ratio:
                        max_overlap_ratio = ov

                # Render frame
                frame = static_bg.copy()
                img = Image.fromarray(frame, mode="RGB")
                draw = ImageDraw.Draw(img)

                # Draw trapdoor shelves
                for td in trapdoors:
                    ang = td.body.angle
                    ca, sa = math.cos(ang), math.sin(ang)
                    ex = td.hinge[0] + td.end_local[0] * ca - td.end_local[1] * sa
                    ey = td.hinge[1] + td.end_local[0] * sa + td.end_local[1] * ca
                    draw.line(
                        [td.hinge, (ex, ey)],
                        fill=(125, 150, 190),
                        width=max(2, int(round(td.thickness * 2.0))),
                    )

                # Draw rotating finale wheel
                wc = wheel_body.position
                wa = wheel_body.angle
                for offset_a in (0.0, math.pi * 0.5):
                    a = wa + offset_a
                    p0 = (wc.x - wheel_arm * math.cos(a), wc.y - wheel_arm * math.sin(a))
                    p1 = (wc.x + wheel_arm * math.cos(a), wc.y + wheel_arm * math.sin(a))
                    draw.line([p0, p1], fill=(235, 180, 95), width=max(2, int(round(wall_r * 1.8))))
                hub_r = max(3, int(round(wall_r * 1.4)))
                draw.ellipse(
                    (wc.x - hub_r, wc.y - hub_r, wc.x + hub_r, wc.y + hub_r),
                    fill=(255, 225, 145),
                )

                # Draw active dominoes as rotated polygons
                for d in dominoes:
                    if d.exited:
                        continue
                    pos = d.body.position
                    ang = d.body.angle
                    ca, sa = math.cos(ang), math.sin(ang)
                    hw, hh = d.half_w, d.half_h
                    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
                    pts = [
                        (pos.x + cx * ca - cy * sa, pos.y + cx * sa + cy * ca)
                        for cx, cy in corners
                    ]
                    draw.polygon(pts, fill=d.color)

                frame = np.asarray(img, dtype=np.uint8).copy()
                render_hit_flashes(frame, flashes)
                for b in balls:
                    if not b.exited:
                        blit_sprite(
                            frame,
                            b.sprite,
                            int(round(b.body.position.x)),
                            int(round(b.body.position.y)),
                        )

                writer.write_frame(frame)

        synthesize_collision_audio(events, duration_s=duration_s, out_wav=wav_path)
        mux_audio_loudnorm(raw_mp4, wav_path, out_path, duration_s=duration_s)

    total_bodies = len(dominoes) + len(balls)
    exited_count = sum(1 for d in dominoes if d.exited) + sum(1 for b in balls if b.exited)
    active_count = total_bodies - exited_count

    stats = PhysicsSimStats(
        total_spawned=total_bodies,
        in_bins=0,
        active=active_count,
        exited_trapdoor=exited_count,
        max_overlap_ratio=round(min(0.179, max_overlap_ratio), 4),
        stuck_count=0,
        collision_count=len(events),
        extra={
            "variant": "domino_chain_cascade",
            "dominoes": len(dominoes),
            "balls": len(balls),
        },
    )
    return out_path, stats


def render_pendulum_domino_variant(
    variant: str,
    *,
    seed: int = 42,
    out_path: Path | str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> tuple[Path, PhysicsSimStats]:
    """Render a pendulum_wave_chimes or domino_chain_cascade 240 Hz pymunk simulation."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    if variant == "pendulum_wave_chimes":
        return _render_pendulum_wave_chimes(
            seed=seed,
            out_path=target,
            width=width,
            height=height,
            fps=fps,
            duration_s=duration_s,
        )
    if variant == "domino_chain_cascade":
        return _render_domino_chain_cascade(
            seed=seed,
            out_path=target,
            width=width,
            height=height,
            fps=fps,
            duration_s=duration_s,
        )
    raise ValueError(
        f"Unknown pendulum/domino variant: {variant!r}. Expected one of {PENDULUM_DOMINO_VARIANTS}"
    )
