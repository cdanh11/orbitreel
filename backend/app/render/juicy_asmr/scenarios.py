"""Native 1080x1920@60fps Juicy Physics ASMR scenarios with 6-gate QA verification."""

from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymunk
from PIL import Image, ImageDraw

from app.render.juicy_asmr.juice_fx import (
    JuiceFXSystem,
    JuicyPalette,
    ShockwaveRing,
    apply_camera_shake,
    blit_additive_sprite,
    create_obsidian_backdrop,
    get_palette,
    make_neon_ball_sprite,
)
from app.render.juicy_asmr.melody_synth import mux_juicy_audio, synthesize_melody_audio
from app.render.satisfying_core import (
    CollisionEvent,
    FFmpegStreamWriter,
    attach_collision_recorder,
    create_space,
    step_space,
)
from app.services.physics_qa import PhysicsQAReport, PhysicsSimStats, run_physics_qa

JUICY_SCENARIOS: tuple[str, ...] = (
    "shrinking_ring_escape",
    "growing_ball_confinement",
    "melodic_polygon_bounce",
    "gravity_shatter_cascade",
    "nested_ring_multiply_escape",
    "dueling_balls_overdrive",
)


@dataclass(slots=True)
class _DynamicBall:
    body: pymunk.Body
    shape: pymunk.Circle
    color: tuple[int, int, int]
    glow: tuple[int, int, int]
    radius: float
    low_speed_time: float = 0.0


@dataclass(slots=True)
class _CrystalBar:
    body: pymunk.Body
    shape: pymunk.Segment
    p0_local: tuple[float, float]
    p1_local: tuple[float, float]
    color: tuple[int, int, int]
    hp: int = 1
    alive: bool = True


@dataclass(slots=True)
class _PolygonLayer:
    body: pymunk.Body
    shapes: list[pymunk.Segment]
    radius: float
    sides: int
    omega: float
    color: tuple[int, int, int]
    hp: int
    alive: bool = True


@dataclass(slots=True)
class _ConcentricRing:
    body: pymunk.Body
    shapes: list[pymunk.Segment]
    radius: float
    base_omega: float
    phase: float
    color: tuple[int, int, int]
    alive: bool = True


def _add_outer_walls(
    space: pymunk.Space,
    width: int,
    height: int,
    margin: float,
    elasticity: float = 0.94,
) -> list[pymunk.Segment]:
    """Add invisible/subtle outer playfield walls so balls stay conserved."""
    w = float(width)
    h = float(height)
    corners = [
        (margin, margin),
        (w - margin, margin),
        (w - margin, h - margin),
        (margin, h - margin),
    ]
    walls: list[pymunk.Segment] = []
    for i in range(4):
        a = corners[i]
        b = corners[(i + 1) % 4]
        seg = pymunk.Segment(space.static_body, a, b, 4.0)
        seg.elasticity = elasticity
        seg.friction = 0.05
        seg.collision_type = 1
        space.add(seg)
        walls.append(seg)
    return walls


def _build_ring_segments(
    space: pymunk.Space,
    body: pymunk.Body,
    radius: float,
    n_segs: int,
    gap_count: int,
    thickness: float,
    elasticity: float = 0.97,
) -> list[pymunk.Segment]:
    """Create a ring of kinematic segments with an angular gap."""
    segs: list[pymunk.Segment] = []
    step_a = 2.0 * math.pi / float(n_segs)
    for i in range(n_segs - gap_count):
        a0 = i * step_a
        a1 = (i + 1) * step_a
        p0 = (math.cos(a0) * radius, math.sin(a0) * radius)
        p1 = (math.cos(a1) * radius, math.sin(a1) * radius)
        seg = pymunk.Segment(body, p0, p1, thickness)
        seg.elasticity = elasticity
        seg.friction = 0.02
        seg.collision_type = 2
        space.add(seg)
        segs.append(seg)
    return segs


def _build_polygon_segments(
    space: pymunk.Space,
    body: pymunk.Body,
    radius: float,
    sides: int,
    thickness: float,
    elasticity: float = 0.97,
) -> list[pymunk.Segment]:
    """Create a closed regular polygon of kinematic segments."""
    segs: list[pymunk.Segment] = []
    step_a = 2.0 * math.pi / float(sides)
    for i in range(sides):
        a0 = i * step_a
        a1 = ((i + 1) % sides) * step_a
        p0 = (math.cos(a0) * radius, math.sin(a0) * radius)
        p1 = (math.cos(a1) * radius, math.sin(a1) * radius)
        seg = pymunk.Segment(body, p0, p1, thickness)
        seg.elasticity = elasticity
        seg.friction = 0.02
        seg.collision_type = 2
        space.add(seg)
        segs.append(seg)
    return segs


def _spawn_ball(
    space: pymunk.Space,
    x: float,
    y: float,
    vx: float,
    vy: float,
    radius: float,
    color: tuple[int, int, int],
    glow: tuple[int, int, int],
    elasticity: float = 0.96,
) -> _DynamicBall:
    mass = max(1.0, (radius / 15.0) ** 2)
    moment = pymunk.moment_for_circle(mass, 0.0, radius)
    body = pymunk.Body(mass, moment)
    body.position = (x, y)
    body.velocity = (vx, vy)
    shape = pymunk.Circle(body, radius)
    shape.elasticity = elasticity
    shape.friction = 0.02
    shape.collision_type = 10
    space.add(body, shape)
    return _DynamicBall(body=body, shape=shape, color=color, glow=glow, radius=radius)


def _compute_max_overlap(balls: list[_DynamicBall]) -> float:
    max_ov = 0.0
    n = len(balls)
    for i in range(n):
        b1 = balls[i]
        p1 = b1.body.position
        for j in range(i + 1, n):
            b2 = balls[j]
            p2 = b2.body.position
            dx = float(p1.x - p2.x)
            dy = float(p1.y - p2.y)
            dist = math.hypot(dx, dy)
            r_sum = b1.radius + b2.radius
            if dist < r_sum:
                ov = (r_sum - dist) / max(1.0, min(b1.radius, b2.radius))
                if ov > max_ov:
                    max_ov = ov
    return max_ov


def _draw_glowing_segment(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color: tuple[int, int, int],
    width: int,
) -> None:
    glow = (color[0] // 3, color[1] // 3, color[2] // 3)
    draw.line([p0, p1], fill=glow, width=width + 6)
    draw.line([p0, p1], fill=color, width=width)


def _render_segments_world(
    draw: ImageDraw.ImageDraw,
    segments: list[pymunk.Segment],
    color: tuple[int, int, int],
    width: int,
) -> None:
    for seg in segments:
        body = seg.body
        p0 = body.local_to_world(seg.a)
        p1 = body.local_to_world(seg.b)
        _draw_glowing_segment(draw, (p0.x, p0.y), (p1.x, p1.y), color, width)


def _boost_ball_speed(
    ball: _DynamicBall,
    boost_factor: float,
    min_speed: float,
    max_speed: float,
) -> None:
    vx, vy = ball.body.velocity
    spd = math.hypot(vx, vy)
    if spd < 1e-3:
        ball.body.velocity = (min_speed * 0.7, -min_speed * 0.7)
        return
    new_spd = min(max_speed, max(min_speed, spd * boost_factor))
    scale_v = new_spd / spd
    ball.body.velocity = (vx * scale_v, vy * scale_v)


def _shatter_body_segments(
    space: pymunk.Space,
    body: pymunk.Body,
    segments: list[pymunk.Segment],
    fx: JuiceFXSystem,
    impulse: float,
    color: tuple[int, int, int],
    sparks: int = 3,
    shatter_shards: int = 4,
) -> None:
    for seg in segments:
        p_w = body.local_to_world((seg.a + seg.b) * 0.5)
        fx.emit_collision(
            p_w.x,
            p_w.y,
            impulse,
            color,
            sparks=sparks,
            shatter_shards=shatter_shards,
        )
        space.remove(seg)
    segments.clear()


def _try_multiply_balls(
    space: pymunk.Space,
    balls: list[_DynamicBall],
    rings: list[_ConcentricRing],
    cx: float,
    cy: float,
    width: int,
    height: int,
    margin: float,
    seg_thick: float,
    ball_colors: list[tuple[int, int, int]],
    max_balls: int = 16,
) -> int:
    """Split/multiply existing balls (1 -> 2 -> 4 -> 8 -> 16) without overlap."""
    target_total = min(max_balls, len(balls) * 2)
    spawned_now = 0
    snapshot = list(balls)
    for src in snapshot:
        if len(balls) >= target_total:
            break
        sx, sy = float(src.body.position.x), float(src.body.position.y)
        svx, svy = float(src.body.velocity.x), float(src.body.velocity.y)
        offset_dist = src.radius * 2.55
        chosen_pos: tuple[float, float] | None = None
        for k in range(12):
            ang = k * (2.0 * math.pi / 12.0) + 0.35
            nx = sx + math.cos(ang) * offset_dist
            ny = sy + math.sin(ang) * offset_dist
            if (
                nx < margin + src.radius + 4.0
                or nx > width - margin - src.radius - 4.0
                or ny < margin + src.radius + 4.0
                or ny > height - margin - src.radius - 4.0
            ):
                continue
            if any(
                math.hypot(nx - other.body.position.x, ny - other.body.position.y)
                < (src.radius + other.radius) * 1.22
                for other in balls
            ):
                continue
            dist_c = math.hypot(nx - cx, ny - cy)
            if any(
                ring.alive and abs(dist_c - ring.radius) < src.radius + seg_thick + 3.0
                for ring in rings
            ):
                continue
            chosen_pos = (nx, ny)
            break
        if chosen_pos is None:
            continue
        col = ball_colors[len(balls) % len(ball_colors)]
        rot_ang = 0.55 if len(balls) % 2 == 0 else -0.55
        cos_a, sin_a = math.cos(rot_ang), math.sin(rot_ang)
        nvx = svx * cos_a - svy * sin_a
        nvy = svx * sin_a + svy * cos_a
        balls.append(
            _spawn_ball(
                space,
                x=chosen_pos[0],
                y=chosen_pos[1],
                vx=nvx,
                vy=nvy,
                radius=src.radius,
                color=col,
                glow=col,
                elasticity=0.96,
            )
        )
        spawned_now += 1
    return spawned_now


def render_juicy_scenario(
    scenario: str,
    *,
    seed: int = 42,
    out_path: str | Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
    melody: str = "pentatonic_arpeggio",
    palette: str = "obsidian_neon",
) -> tuple[Path, PhysicsSimStats, PhysicsQAReport]:
    """Simulate and render a native-resolution Juicy Physics ASMR scenario with 6-gate QA."""
    if scenario not in JUICY_SCENARIOS:
        raise ValueError(f"Unknown scenario {scenario!r}; expected one of {JUICY_SCENARIOS}")

    out_mp4 = Path(out_path)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    pal: JuicyPalette = get_palette(palette)
    scale = min(float(width) / 1080.0, float(height) / 1920.0)
    rng = np.random.default_rng(seed)
    total_frames = max(1, int(round(float(duration_s) * int(fps))))
    dt_frame = 1.0 / float(fps)
    substeps = max(4, int(math.ceil(240.0 / float(fps))))
    if scenario == "nested_ring_multiply_escape":
        substeps = max(substeps, 12)

    gravity_y = 900.0 * scale if scenario == "gravity_shatter_cascade" else 520.0 * scale
    space = create_space(gravity=(0.0, gravity_y), iterations=35, damping=0.999)

    t_sec = 0.0
    events: list[CollisionEvent] = attach_collision_recorder(
        space, width, height, lambda: t_sec, min_impulse=4.0
    )

    margin = max(6.0, 14.0 * scale)
    outer_walls = _add_outer_walls(space, width, height, margin=margin, elasticity=0.94)

    cx = float(width) * 0.5
    cy = float(height) * 0.48
    seg_thick = max(3.0, 7.0 * scale)
    line_w = max(2, int(round(5.0 * scale)))

    balls: list[_DynamicBall] = []
    ring_body: pymunk.Body | None = None
    ring_segs: list[pymunk.Segment] = []
    ring_r = float(width) * 0.37
    ring_shattered = False

    cage_body: pymunk.Body | None = None
    cage_segs: list[pymunk.Segment] = []
    cage_r = float(width) * 0.34
    cage_shattered = False

    layers: list[_PolygonLayer] = []
    crystal_bars: list[_CrystalBar] = []
    bumper_segs: list[pymunk.Segment] = []
    nested_rings: list[_ConcentricRing] = []
    arena_body: pymunk.Body | None = None
    arena_segs: list[pymunk.Segment] = []
    arena_r = float(width) * 0.39
    arena_shattered = False
    next_pulse_t = 1.4
    pulse_interval = 1.4
    pulse_glow_age = -1.0
    impact_energy = 0.0
    energy_threshold = 28.0
    rival_collisions = 0
    climax_triggered = False

    ball_colors = [pal.primary, pal.secondary, pal.accent, pal.crystal, pal.primary]

    if scenario == "shrinking_ring_escape":
        ring_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        ring_body.position = (cx, cy)
        ring_body.angular_velocity = 1.45
        space.add(ring_body)
        ring_segs = _build_ring_segments(
            space, ring_body, ring_r, n_segs=32, gap_count=4, thickness=seg_thick
        )
        for idx in range(3):
            ang = idx * (2.0 * math.pi / 3.0) + 0.4
            col = ball_colors[idx]
            balls.append(
                _spawn_ball(
                    space,
                    x=cx + math.cos(ang) * ring_r * 0.32,
                    y=cy + math.sin(ang) * ring_r * 0.32,
                    vx=float(rng.uniform(-240.0, 240.0)) * scale,
                    vy=float(rng.uniform(-280.0, -120.0)) * scale,
                    radius=max(6.0, 22.0 * scale),
                    color=col,
                    glow=col,
                    elasticity=0.97,
                )
            )

    elif scenario == "growing_ball_confinement":
        cage_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        cage_body.position = (cx, cy)
        cage_body.angular_velocity = 1.15
        space.add(cage_body)
        cage_segs = _build_polygon_segments(
            space, cage_body, cage_r, sides=16, thickness=seg_thick, elasticity=0.98
        )
        # Hero growing ball inside crystal cage
        balls.append(
            _spawn_ball(
                space,
                x=cx - 25.0 * scale,
                y=cy - 30.0 * scale,
                vx=310.0 * scale,
                vy=-260.0 * scale,
                radius=max(8.0, 24.0 * scale),
                color=pal.primary,
                glow=pal.primary,
                elasticity=0.98,
            )
        )

    elif scenario == "melodic_polygon_bounce":
        layer_specs = [
            (width * 0.19, 6, 1.45, pal.primary, 4),
            (width * 0.30, 8, -1.10, pal.secondary, 5),
            (width * 0.41, 10, 0.85, pal.accent, 6),
        ]
        for rad, sides, omega, col, hp in layer_specs:
            pbody = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
            pbody.position = (cx, cy)
            pbody.angular_velocity = omega
            space.add(pbody)
            psegs = _build_polygon_segments(space, pbody, rad, sides, seg_thick, elasticity=0.97)
            layers.append(
                _PolygonLayer(
                    body=pbody,
                    shapes=psegs,
                    radius=rad,
                    sides=sides,
                    omega=omega,
                    color=col,
                    hp=hp,
                )
            )
        for idx in range(2):
            col = ball_colors[idx]
            balls.append(
                _spawn_ball(
                    space,
                    x=cx + (-22.0 if idx == 0 else 22.0) * scale,
                    y=cy - 15.0 * scale,
                    vx=(260.0 if idx == 0 else -250.0) * scale,
                    vy=-220.0 * scale,
                    radius=max(6.0, 17.0 * scale),
                    color=col,
                    glow=col,
                    elasticity=0.97,
                )
            )

    elif scenario == "gravity_shatter_cascade":
        # 4 tiers of crystal lattice bars
        tier_ys = [height * 0.28, height * 0.40, height * 0.52, height * 0.64]
        for t_idx, ty in enumerate(tier_ys):
            cols_in_tier = 3 if t_idx % 2 == 0 else 2
            span = width * 0.68
            bar_w = width * 0.17
            for b_idx in range(cols_in_tier):
                bx = cx + (b_idx - (cols_in_tier - 1) * 0.5) * (span / max(1, cols_in_tier))
                tilt = 0.16 if (t_idx + b_idx) % 2 == 0 else -0.16
                dx = math.cos(tilt) * bar_w * 0.5
                dy = math.sin(tilt) * bar_w * 0.5
                seg = pymunk.Segment(
                    space.static_body, (bx - dx, ty - dy), (bx + dx, ty + dy), seg_thick
                )
                seg.elasticity = 0.92
                seg.friction = 0.04
                seg.collision_type = 3
                space.add(seg)
                crystal_bars.append(
                    _CrystalBar(
                        body=space.static_body,
                        shape=seg,
                        p0_local=(bx - dx, ty - dy),
                        p1_local=(bx + dx, ty + dy),
                        color=pal.crystal if t_idx % 2 == 0 else pal.primary,
                        hp=1,
                    )
                )

        # Angled bottom neon rebounders so spheres cascade continuously
        rebound_pts = [
            ((margin, height * 0.80), (cx - width * 0.06, height * 0.90)),
            ((width - margin, height * 0.80), (cx + width * 0.06, height * 0.90)),
        ]
        for p0, p1 in rebound_pts:
            bseg = pymunk.Segment(space.static_body, p0, p1, seg_thick)
            bseg.elasticity = 1.02
            bseg.friction = 0.02
            space.add(bseg)
            bumper_segs.append(bseg)

        for idx in range(5):
            col = ball_colors[idx % len(ball_colors)]
            balls.append(
                _spawn_ball(
                    space,
                    x=cx + (idx - 2) * 110.0 * scale,
                    y=height * (0.10 + (idx % 2) * 0.04),
                    vx=float(rng.uniform(-160.0, 160.0)) * scale,
                    vy=float(rng.uniform(40.0, 140.0)) * scale,
                    radius=max(6.0, 19.0 * scale),
                    color=col,
                    glow=col,
                    elasticity=0.95,
                )
            )

    elif scenario == "nested_ring_multiply_escape":
        ring_radii = [
            width * 0.13,
            width * 0.20,
            width * 0.27,
            width * 0.34,
            width * 0.41,
        ]
        ring_omegas = [1.85, -1.50, 1.25, -1.00, 0.80]
        for idx, (r_val, omega_val) in enumerate(zip(ring_radii, ring_omegas, strict=True)):
            r_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
            r_body.position = (cx, cy)
            r_body.angle = idx * 1.25
            r_body.angular_velocity = omega_val
            space.add(r_body)
            r_segs = _build_ring_segments(
                space,
                r_body,
                r_val,
                n_segs=32,
                gap_count=5,
                thickness=seg_thick,
                elasticity=0.98,
            )
            nested_rings.append(
                _ConcentricRing(
                    body=r_body,
                    shapes=r_segs,
                    radius=r_val,
                    base_omega=omega_val,
                    phase=idx * 0.9,
                    color=ball_colors[idx % len(ball_colors)],
                )
            )
        balls.append(
            _spawn_ball(
                space,
                x=cx,
                y=cy - 8.0 * scale,
                vx=210.0 * scale,
                vy=-240.0 * scale,
                radius=max(6.0, 14.0 * scale),
                color=pal.primary,
                glow=pal.primary,
                elasticity=0.96,
            )
        )

    elif scenario == "dueling_balls_overdrive":
        arena_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        arena_body.position = (cx, cy)
        arena_body.angular_velocity = 0.95
        space.add(arena_body)
        arena_segs = _build_polygon_segments(
            space,
            arena_body,
            arena_r,
            sides=8,
            thickness=seg_thick,
            elasticity=0.98,
        )
        # 2 rival neon balls: Cyan (pal.primary) vs Magenta (pal.secondary)
        balls.append(
            _spawn_ball(
                space,
                x=cx - arena_r * 0.30,
                y=cy,
                vx=320.0 * scale,
                vy=-160.0 * scale,
                radius=max(7.0, 20.0 * scale),
                color=pal.primary,
                glow=pal.primary,
                elasticity=0.98,
            )
        )
        balls.append(
            _spawn_ball(
                space,
                x=cx + arena_r * 0.30,
                y=cy,
                vx=-320.0 * scale,
                vy=-152.0 * scale,
                radius=max(7.0, 20.0 * scale),
                color=pal.secondary,
                glow=pal.secondary,
                elasticity=0.98,
            )
        )

    fx = JuiceFXSystem(seed=seed)
    backdrop = create_obsidian_backdrop(width, height, pal)
    sprite_cache: dict[tuple[int, tuple[int, int, int]], np.ndarray] = {}

    def _get_sprite(r_float: float, col: tuple[int, int, int]) -> np.ndarray:
        r_int = max(4, int(round(r_float)))
        key = (r_int, col)
        sp = sprite_cache.get(key)
        if sp is None:
            sp = make_neon_ball_sprite(r_int, core_rgb=col, glow_rgb=col)
            sprite_cache[key] = sp
        return sp

    max_overlap_ratio = 0.0
    stuck_count = 0

    with tempfile.TemporaryDirectory(prefix="juicy_asmr_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        raw_mp4 = tmp_path / "raw_video.mp4"
        wav_path = tmp_path / "audio.wav"

        with FFmpegStreamWriter(
            raw_mp4, width=width, height=height, fps=fps, crf=18, preset="fast"
        ) as writer:
            for frame_idx in range(total_frames):
                t_sec = frame_idx * dt_frame
                prev_ev_count = len(events)

                step_space(space, fps=fps, substeps=substeps)

                # Shrinking ring geometry update prior to shatter
                if (
                    scenario == "shrinking_ring_escape"
                    and not ring_shattered
                    and ring_body is not None
                ):
                    prog = min(1.0, t_sec / max(1.0, duration_s * 0.65))
                    new_r = float(width) * (0.37 - 0.12 * prog)
                    if abs(new_r - ring_r) > 1.5 * scale:
                        ring_r = new_r
                        for seg in ring_segs:
                            space.remove(seg)
                        ring_segs = _build_ring_segments(
                            space, ring_body, ring_r, n_segs=32, gap_count=4, thickness=seg_thick
                        )

                # Process real pymunk collisions recorded in this frame
                new_events = events[prev_ev_count:]
                for ev_offset, ev in enumerate(new_events):
                    ex = ev.x_norm * width
                    ey = ev.y_norm * height
                    ev_idx = prev_ev_count + ev_offset

                    if scenario == "shrinking_ring_escape":
                        fx.emit_collision(
                            ex, ey, ev.impulse, pal.primary, sparks=7, crack=not ring_shattered
                        )
                        if (
                            not ring_shattered
                            and t_sec >= duration_s * 0.62
                            and ring_body is not None
                        ):
                            ring_shattered = True
                            climax_triggered = True
                            for seg in ring_segs:
                                p_w = ring_body.local_to_world((seg.a + seg.b) * 0.5)
                                fx.emit_collision(
                                    p_w.x,
                                    p_w.y,
                                    ev.impulse * 1.4,
                                    pal.accent,
                                    sparks=2,
                                    shatter_shards=3,
                                )
                                space.remove(seg)
                            ring_segs.clear()
                            events[ev_idx] = CollisionEvent(
                                t_sec=ev.t_sec,
                                x_norm=ev.x_norm,
                                y_norm=ev.y_norm,
                                impulse=ev.impulse * 1.6,
                                kind="shatter",
                            )

                    elif scenario == "growing_ball_confinement":
                        hero = balls[0]
                        fx.emit_collision(
                            ex, ey, ev.impulse, pal.secondary, sparks=8, crack=not cage_shattered
                        )
                        if not cage_shattered:
                            new_r = min(cage_r * 0.44, hero.radius * 1.018)
                            can_grow = all(
                                math.hypot(
                                    float(hero.body.position.x - other.body.position.x),
                                    float(hero.body.position.y - other.body.position.y),
                                )
                                >= (new_r + other.radius) * 1.04
                                for other in balls[1:]
                            )
                            if hero.radius < cage_r * 0.42 and can_grow:
                                hero.radius = new_r
                                hero.shape.unsafe_set_radius(hero.radius)
                            # Slight tempo acceleration on each bounce
                            vx, vy = hero.body.velocity
                            spd = math.hypot(vx, vy)
                            max_spd = 1150.0 * scale
                            if 10.0 < spd < max_spd:
                                boost = min(1.025, max_spd / spd)
                                hero.body.velocity = (vx * boost, vy * boost)

                            should_shatter = (
                                hero.radius >= cage_r * 0.44 or t_sec >= duration_s * 0.65
                            )
                            if should_shatter and cage_body is not None:
                                cage_shattered = True
                                climax_triggered = True
                                for seg in cage_segs:
                                    p_w = cage_body.local_to_world((seg.a + seg.b) * 0.5)
                                    fx.emit_collision(
                                        p_w.x,
                                        p_w.y,
                                        ev.impulse * 1.5,
                                        pal.crystal,
                                        sparks=3,
                                        shatter_shards=4,
                                    )
                                    space.remove(seg)
                                cage_segs.clear()
                                events[ev_idx] = CollisionEvent(
                                    t_sec=ev.t_sec,
                                    x_norm=ev.x_norm,
                                    y_norm=ev.y_norm,
                                    impulse=ev.impulse * 1.7,
                                    kind="shatter",
                                )

                    elif scenario == "melodic_polygon_bounce":
                        # Damage the innermost alive polygon layer near the contact
                        dist_c = math.hypot(ex - cx, ey - cy)
                        hit_layer: _PolygonLayer | None = None
                        for lay in layers:
                            if lay.alive and abs(dist_c - lay.radius) <= 0.14 * width:
                                hit_layer = lay
                                break
                        if hit_layer is None:
                            for lay in layers:
                                if lay.alive:
                                    hit_layer = lay
                                    break
                        col = hit_layer.color if hit_layer is not None else pal.primary
                        fx.emit_collision(ex, ey, ev.impulse, col, sparks=8, crack=True)
                        if hit_layer is not None:
                            hit_layer.hp -= 1
                            if hit_layer.hp <= 0:
                                hit_layer.alive = False
                                for seg in hit_layer.shapes:
                                    p_w = hit_layer.body.local_to_world((seg.a + seg.b) * 0.5)
                                    fx.emit_collision(
                                        p_w.x,
                                        p_w.y,
                                        ev.impulse * 1.4,
                                        hit_layer.color,
                                        sparks=3,
                                        shatter_shards=4,
                                    )
                                    space.remove(seg)
                                hit_layer.shapes.clear()
                                events[ev_idx] = CollisionEvent(
                                    t_sec=ev.t_sec,
                                    x_norm=ev.x_norm,
                                    y_norm=ev.y_norm,
                                    impulse=ev.impulse * 1.5,
                                    kind="shatter",
                                )
                                if not any(lay.alive for lay in layers):
                                    climax_triggered = True

                    elif scenario == "gravity_shatter_cascade":
                        fx.emit_collision(ex, ey, ev.impulse, pal.crystal, sparks=7, crack=True)
                        # Fracture closest alive crystal bar within hit radius
                        best_bar: _CrystalBar | None = None
                        best_d = 90.0 * scale
                        for bar in crystal_bars:
                            if not bar.alive:
                                continue
                            mx = 0.5 * (bar.p0_local[0] + bar.p1_local[0])
                            my = 0.5 * (bar.p0_local[1] + bar.p1_local[1])
                            d = math.hypot(ex - mx, ey - my)
                            if d < best_d:
                                best_d = d
                                best_bar = bar
                        if best_bar is not None:
                            best_bar.alive = False
                            space.remove(best_bar.shape)
                            mx = 0.5 * (best_bar.p0_local[0] + best_bar.p1_local[0])
                            my = 0.5 * (best_bar.p0_local[1] + best_bar.p1_local[1])
                            fx.emit_collision(
                                mx,
                                my,
                                ev.impulse * 1.4,
                                best_bar.color,
                                sparks=10,
                                shatter_shards=16,
                            )
                            events[ev_idx] = CollisionEvent(
                                t_sec=ev.t_sec,
                                x_norm=ev.x_norm,
                                y_norm=ev.y_norm,
                                impulse=ev.impulse * 1.5,
                                kind="shatter",
                            )
                            shattered_n = sum(1 for b in crystal_bars if not b.alive)
                            if shattered_n >= max(3, len(crystal_bars) // 2):
                                climax_triggered = True

                    elif scenario == "nested_ring_multiply_escape":
                        fx.emit_collision(
                            ex, ey, ev.impulse, pal.primary, sparks=7, crack=True
                        )
                        for b in balls:
                            _boost_ball_speed(
                                b,
                                boost_factor=1.015,
                                min_speed=200.0 * scale,
                                max_speed=580.0 * scale,
                            )

                    elif scenario == "dueling_balls_overdrive":
                        if ev.kind == "ball_ball":
                            rival_collisions += 1
                            fx.emit_collision(
                                ex, ey, ev.impulse * 1.25, pal.primary, sparks=8, crack=False
                            )
                            fx.emit_collision(
                                ex, ey, ev.impulse * 1.25, pal.secondary, sparks=8, crack=False
                            )
                            events[ev_idx] = CollisionEvent(
                                t_sec=ev.t_sec,
                                x_norm=ev.x_norm,
                                y_norm=ev.y_norm,
                                impulse=ev.impulse * 1.35,
                                kind="shatter",
                            )
                            impact_energy += 2.5 + min(3.0, ev.impulse / max(1.0, 120.0 * scale))
                        else:
                            fx.emit_collision(
                                ex,
                                ey,
                                ev.impulse,
                                pal.accent,
                                sparks=6,
                                crack=not arena_shattered,
                            )
                            impact_energy += 0.8 + min(2.0, ev.impulse / max(1.0, 140.0 * scale))
                            if not arena_shattered:
                                max_r = min(arena_r * 0.28, 44.0 * scale)
                                for b_idx, b in enumerate(balls):
                                    new_r = min(max_r, b.radius * 1.012)
                                    other = balls[1 - b_idx]
                                    dist_other = math.hypot(
                                        float(b.body.position.x - other.body.position.x),
                                        float(b.body.position.y - other.body.position.y),
                                    )
                                    dist_c = math.hypot(
                                        float(b.body.position.x - cx),
                                        float(b.body.position.y - cy),
                                    )
                                    if (
                                        new_r > b.radius
                                        and dist_other >= (new_r + other.radius) * 1.08
                                        and dist_c + new_r < arena_r - seg_thick - 4.0 * scale
                                    ):
                                        b.radius = new_r
                                        b.shape.unsafe_set_radius(b.radius)
                                    _boost_ball_speed(
                                        b,
                                        boost_factor=1.015,
                                        min_speed=240.0 * scale,
                                        max_speed=1020.0 * scale,
                                    )

                        if (
                            not arena_shattered
                            and arena_body is not None
                            and (impact_energy >= energy_threshold or t_sec >= duration_s * 0.70)
                        ):
                            arena_shattered = True
                            climax_triggered = True
                            _shatter_body_segments(
                                space,
                                arena_body,
                                arena_segs,
                                fx,
                                impulse=max(ev.impulse * 1.5, 420.0),
                                color=pal.accent,
                                sparks=3,
                                shatter_shards=4,
                            )
                            events[ev_idx] = CollisionEvent(
                                t_sec=ev.t_sec,
                                x_norm=ev.x_norm,
                                y_norm=ev.y_norm,
                                impulse=ev.impulse * 1.7,
                                kind="shatter",
                            )

                # Per-frame scenario dynamics
                if scenario == "nested_ring_multiply_escape":
                    for ring in nested_rings:
                        if ring.alive:
                            ring.body.angular_velocity = ring.base_omega * (
                                1.0 + 0.28 * math.sin(t_sec * 1.8 + ring.phase)
                            )
                    shattered_any = False
                    for ring in nested_rings:
                        if not ring.alive:
                            continue
                        escaped = any(
                            math.hypot(
                                float(b.body.position.x - cx),
                                float(b.body.position.y - cy),
                            )
                            > ring.radius + b.radius * 0.55
                            for b in balls
                        )
                        # Time fallback ensures all 5 rings break for a guaranteed climax
                        fallback_break = t_sec >= duration_s * 0.72
                        if escaped or fallback_break:
                            ring.alive = False
                            shattered_any = True
                            _shatter_body_segments(
                                space,
                                ring.body,
                                ring.shapes,
                                fx,
                                impulse=480.0,
                                color=ring.color,
                                sparks=3,
                                shatter_shards=4,
                            )
                            events.append(
                                CollisionEvent(
                                    t_sec=t_sec,
                                    x_norm=0.5,
                                    y_norm=0.48,
                                    impulse=520.0,
                                    kind="shatter",
                                )
                            )
                            _try_multiply_balls(
                                space,
                                balls,
                                nested_rings,
                                cx=cx,
                                cy=cy,
                                width=width,
                                height=height,
                                margin=margin,
                                seg_thick=seg_thick,
                                ball_colors=ball_colors,
                                max_balls=16,
                            )
                            if fallback_break:
                                break
                    if shattered_any and not any(r.alive for r in nested_rings):
                        climax_triggered = True

                elif scenario == "dueling_balls_overdrive":
                    if pulse_glow_age >= 0.0:
                        pulse_glow_age += dt_frame
                        if pulse_glow_age >= 0.55:
                            pulse_glow_age = -1.0
                    if not arena_shattered and t_sec >= next_pulse_t:
                        next_pulse_t += pulse_interval
                        space.gravity = (0.0, -space.gravity[1])
                        pulse_glow_age = 0.0
                        for b in balls:
                            _boost_ball_speed(
                                b,
                                boost_factor=1.18,
                                min_speed=260.0 * scale,
                                max_speed=1050.0 * scale,
                            )
                        fx.rings.append(
                            ShockwaveRing(
                                x=cx,
                                y=cy,
                                start_radius=arena_r * 0.82,
                                end_radius=arena_r * 1.22,
                                color=pal.accent,
                                max_age_s=0.55,
                                thickness=max(3, int(6 * scale)),
                            )
                        )

                # Track overlap & ball motion
                ov = _compute_max_overlap(balls)
                if ov > max_overlap_ratio:
                    max_overlap_ratio = ov

                for b_idx, b in enumerate(balls):
                    pos = b.body.position
                    fx.push_trail(b_idx, float(pos.x), float(pos.y), max_points=16)
                    spd = float(b.body.velocity.length)
                    if spd < 2.0 * scale:
                        b.low_speed_time += dt_frame
                    else:
                        b.low_speed_time = 0.0

                shake_dx, shake_dy = fx.step(dt_frame, gravity_y=gravity_y)

                # Render frame (zero text on playfield)
                frame = backdrop.copy()
                img = Image.fromarray(frame, mode="RGB")
                draw = ImageDraw.Draw(img)

                # Outer neon boundary frame
                _render_segments_world(draw, outer_walls, pal.wall_rgb, max(1, line_w // 2))

                if ring_segs:
                    _render_segments_world(draw, ring_segs, pal.primary, line_w)
                if cage_segs:
                    _render_segments_world(draw, cage_segs, pal.crystal, line_w)
                for lay in layers:
                    if lay.alive and lay.shapes:
                        _render_segments_world(draw, lay.shapes, lay.color, line_w)
                for bar in crystal_bars:
                    if bar.alive:
                        _draw_glowing_segment(draw, bar.p0_local, bar.p1_local, bar.color, line_w)
                if bumper_segs:
                    _render_segments_world(draw, bumper_segs, pal.secondary, line_w)
                for ring in nested_rings:
                    if ring.alive and ring.shapes:
                        _render_segments_world(draw, ring.shapes, ring.color, line_w)
                if arena_segs:
                    _render_segments_world(draw, arena_segs, pal.crystal, line_w)
                    if 0.0 <= pulse_glow_age < 0.55:
                        glow_p = pulse_glow_age / 0.55
                        glow_r = arena_r * (1.02 + 0.14 * glow_p)
                        fade = 1.0 - glow_p
                        g_col = (
                            min(255, int(pal.accent[0] * fade)),
                            min(255, int(pal.accent[1] * fade)),
                            min(255, int(pal.accent[2] * fade)),
                        )
                        draw.ellipse(
                            (cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r),
                            outline=g_col,
                            width=max(2, line_w),
                        )

                # Comet trails
                for b_idx, b in enumerate(balls):
                    trail = fx.trails.get(b_idx)
                    if trail is not None:
                        trail.render(draw, b.color, b.radius)

                # Causal FX (cracks, shockwaves, sparks, shatter shards)
                fx.render_on_draw(draw)

                frame = np.asarray(img, dtype=np.uint8).copy()

                # Additive neon ball sprites
                for b in balls:
                    pos = b.body.position
                    sp = _get_sprite(b.radius, b.color)
                    blit_additive_sprite(frame, sp, int(round(pos.x)), int(round(pos.y)))

                frame = apply_camera_shake(frame, shake_dx, shake_dy)
                writer.write_frame(frame)

        stuck_count = sum(1 for b in balls if b.low_speed_time >= 1.5)

        synthesize_melody_audio(
            events,
            duration_s=duration_s,
            melody=melody,
            sample_rate=44100,
            out_wav=wav_path,
            seed=seed,
        )
        mux_juicy_audio(raw_mp4, wav_path, out_mp4, duration_s=duration_s)

    sim_stats = PhysicsSimStats(
        total_spawned=len(balls),
        in_bins=0,
        active=len(balls),
        exited_trapdoor=0,
        max_overlap_ratio=round(max_overlap_ratio, 4),
        stuck_count=stuck_count,
        collision_count=len(events),
        extra={
            "scenario": scenario,
            "melody": melody,
            "palette": palette,
            "climax_triggered": climax_triggered,
            "rival_collisions": rival_collisions,
        },
    )
    qa_report = run_physics_qa(
        out_mp4,
        sim_stats,
        expected_width=width,
        expected_height=height,
        expected_fps=fps,
    )
    return out_mp4, sim_stats, qa_report
