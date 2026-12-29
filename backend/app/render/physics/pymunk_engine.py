"""Deterministic Chipmunk2D (pymunk) rigid-body simulation core for OrbitReel."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

import pymunk

PYMUNK_MODES: tuple[str, ...] = (
    "elastic_bounce",
    "galton_pegs",
    "domino_chain",
    "pendulum_chaos",
)


@dataclass
class PymunkSimSpec:
    """Configuration for a deterministic 2D rigid-body simulation."""

    mode: str = "elastic_bounce"
    seed: int = 42
    width: int = 1080
    height: int = 1920
    fps: int = 60
    duration_s: float = 5.0
    gravity: float = 980.0
    substeps: int = 4
    body_count: int = 18
    restitution: float = 0.88
    friction: float = 0.15


@dataclass
class PymunkSimSummary:
    """Deterministic simulation metrics and sampled frame snapshots."""

    mode: str
    seed: int
    total_frames: int
    body_count: int
    collision_count: int
    out_of_bounds_count: int
    final_positions: list[tuple[float, float]] = field(default_factory=list)
    sample_frames: list[list[tuple[float, float]]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "seed": self.seed,
            "total_frames": self.total_frames,
            "body_count": self.body_count,
            "collision_count": self.collision_count,
            "out_of_bounds_count": self.out_of_bounds_count,
            "final_positions": [
                [round(x, 3), round(y, 3)] for x, y in self.final_positions
            ],
            "sample_frame_count": len(self.sample_frames),
        }


def _add_arena_walls(
    space: pymunk.Space,
    width: float,
    height: float,
    margin: float = 40.0,
) -> None:
    static = space.static_body
    walls = [
        pymunk.Segment(static, (margin, margin), (width - margin, margin), 8.0),
        pymunk.Segment(
            static, (margin, height - margin), (width - margin, height - margin), 8.0
        ),
        pymunk.Segment(static, (margin, margin), (margin, height - margin), 8.0),
        pymunk.Segment(
            static, (width - margin, margin), (width - margin, height - margin), 8.0
        ),
    ]
    for wall in walls:
        wall.elasticity = 0.92
        wall.friction = 0.2
    space.add(*walls)


def run_pymunk_simulation(spec: PymunkSimSpec) -> dict[str, Any]:
    """Run a deterministic Chipmunk2D simulation with sub-stepping and collision counting."""
    mode = spec.mode if spec.mode in PYMUNK_MODES else "elastic_bounce"
    rng = random.Random(int(spec.seed))

    space = pymunk.Space()
    space.gravity = (0.0, float(spec.gravity))
    space.damping = 0.999

    margin = 40.0
    _add_arena_walls(space, float(spec.width), float(spec.height), margin=margin)

    collision_counter = {"count": 0}

    def _on_begin(_arbiter: pymunk.Arbiter, _space: pymunk.Space, _data: Any) -> None:
        collision_counter["count"] += 1

    space.on_collision(0, 0, begin=_on_begin)

    dynamic_bodies: list[pymunk.Body] = []
    radius = 16.0

    if mode == "galton_pegs":
        rows = 8
        start_y = spec.height * 0.28
        row_gap = 78.0
        col_gap = 82.0
        for r in range(rows):
            cols = r + 3
            row_w = (cols - 1) * col_gap
            x0 = (spec.width - row_w) * 0.5
            for c in range(cols):
                peg_pos = (x0 + c * col_gap, start_y + r * row_gap)
                peg = pymunk.Circle(space.static_body, 9.0, peg_pos)
                peg.elasticity = 0.75
                peg.friction = 0.1
                space.add(peg)

    if mode == "domino_chain":
        count = max(4, min(24, int(spec.body_count)))
        floor_y = spec.height - margin - 12.0
        spacing = min(44.0, (spec.width - 2.0 * margin - 120.0) / max(1, count))
        for i in range(count):
            mass = 1.5
            w, h = 14.0, 96.0
            moment = pymunk.moment_for_box(mass, (w, h))
            body = pymunk.Body(mass, moment)
            body.position = (margin + 80.0 + i * spacing, floor_y - h * 0.5)
            shape = pymunk.Poly.create_box(body, (w, h))
            shape.elasticity = 0.35
            shape.friction = 0.6
            if i == 0:
                body.angular_velocity = 3.2
            space.add(body, shape)
            dynamic_bodies.append(body)
    elif mode == "pendulum_chaos":
        pivot = (spec.width * 0.5, spec.height * 0.35)
        b1 = pymunk.Body(2.0, pymunk.moment_for_circle(2.0, 0, radius))
        b1.position = (pivot[0] + 180.0, pivot[1] + rng.uniform(-15.0, 15.0))
        s1 = pymunk.Circle(b1, radius)
        s1.elasticity = spec.restitution
        j1 = pymunk.PinJoint(space.static_body, b1, pivot, (0, 0))
        b2 = pymunk.Body(1.5, pymunk.moment_for_circle(1.5, 0, radius))
        b2.position = (b1.position.x + 150.0, b1.position.y + rng.uniform(-10.0, 10.0))
        s2 = pymunk.Circle(b2, radius)
        s2.elasticity = spec.restitution
        j2 = pymunk.PinJoint(b1, b2, (0, 0), (0, 0))
        space.add(b1, s1, j1, b2, s2, j2)
        dynamic_bodies.extend([b1, b2])
    else:
        count = max(1, int(spec.body_count))
        for _i in range(count):
            mass = 1.0
            moment = pymunk.moment_for_circle(mass, 0, radius)
            body = pymunk.Body(mass, moment)
            bx = rng.uniform(margin + 60.0, spec.width - margin - 60.0)
            by = rng.uniform(margin + 60.0, spec.height * 0.45)
            body.position = (bx, by)
            body.velocity = (rng.uniform(-220.0, 220.0), rng.uniform(-60.0, 120.0))
            shape = pymunk.Circle(body, radius)
            shape.elasticity = spec.restitution
            shape.friction = spec.friction
            space.add(body, shape)
            dynamic_bodies.append(body)

    total_frames = max(1, int(round(spec.duration_s * spec.fps)))
    substeps = max(1, int(spec.substeps))
    dt = 1.0 / float(max(1, spec.fps) * substeps)

    sample_frames: list[list[tuple[float, float]]] = []
    sample_stride = max(1, total_frames // 10)
    out_of_bounds = 0

    for frame_idx in range(total_frames):
        for _ in range(substeps):
            space.step(dt)
        if frame_idx % sample_stride == 0:
            sample_frames.append(
                [(float(b.position.x), float(b.position.y)) for b in dynamic_bodies]
            )

    final_positions: list[tuple[float, float]] = []
    for b in dynamic_bodies:
        x, y = float(b.position.x), float(b.position.y)
        if (
            math.isnan(x)
            or math.isnan(y)
            or x < 0
            or x > spec.width
            or y < 0
            or y > spec.height
        ):
            out_of_bounds += 1
        final_positions.append((x, y))

    summary = PymunkSimSummary(
        mode=mode,
        seed=int(spec.seed),
        total_frames=total_frames,
        body_count=len(dynamic_bodies),
        collision_count=int(collision_counter["count"]),
        out_of_bounds_count=out_of_bounds,
        final_positions=final_positions,
        sample_frames=sample_frames,
    )
    return summary.to_dict()
