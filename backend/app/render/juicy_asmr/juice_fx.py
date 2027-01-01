"""Additive neon bloom sprites, causal FX particles, cracks, shards, and camera shake."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from PIL import ImageDraw


@dataclass(frozen=True, slots=True)
class JuicyPalette:
    """Color palette for Juicy Physics ASMR scenes (zero text on playfield)."""

    name: str
    bg_top: tuple[int, int, int]
    bg_bot: tuple[int, int, int]
    primary: tuple[int, int, int]
    secondary: tuple[int, int, int]
    accent: tuple[int, int, int]
    crystal: tuple[int, int, int]
    wall_rgb: tuple[int, int, int]


PALETTES: dict[str, JuicyPalette] = {
    "obsidian_neon": JuicyPalette(
        name="obsidian_neon",
        bg_top=(7, 9, 18),
        bg_bot=(14, 10, 28),
        primary=(0, 245, 255),
        secondary=(255, 45, 175),
        accent=(255, 215, 65),
        crystal=(185, 245, 255),
        wall_rgb=(70, 95, 145),
    ),
    "cyber_gold": JuicyPalette(
        name="cyber_gold",
        bg_top=(10, 8, 16),
        bg_bot=(22, 12, 24),
        primary=(255, 205, 45),
        secondary=(255, 95, 40),
        accent=(60, 235, 255),
        crystal=(255, 240, 185),
        wall_rgb=(120, 90, 60),
    ),
    "emerald_prism": JuicyPalette(
        name="emerald_prism",
        bg_top=(6, 14, 14),
        bg_bot=(10, 22, 26),
        primary=(45, 255, 175),
        secondary=(185, 90, 255),
        accent=(255, 230, 90),
        crystal=(205, 255, 240),
        wall_rgb=(60, 125, 115),
    ),
}


def get_palette(name: str) -> JuicyPalette:
    """Return a named JuicyPalette, defaulting to obsidian_neon if unknown."""
    return PALETTES.get(name, PALETTES["obsidian_neon"])


def make_neon_ball_sprite(
    radius: int,
    core_rgb: tuple[int, int, int],
    glow_rgb: tuple[int, int, int] | None = None,
) -> np.ndarray:
    """Pre-render an antialiased RGBA uint8 neon bloom ball sprite."""
    r = max(3, int(radius))
    glow = glow_rgb if glow_rgb is not None else core_rgb
    pad = max(6, int(round(r * 0.95)))
    size = (r + pad) * 2
    cx = cy = size // 2

    yy, xx = np.ogrid[:size, :size]
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2).astype(np.float32)

    rgba = np.zeros((size, size, 4), dtype=np.float32)

    # Soft radial neon bloom
    sigma = max(2.0, float(r) * 0.72)
    bloom = np.exp(-np.maximum(0.0, dist - r * 0.65) ** 2 / (2.0 * sigma * sigma))
    bloom_mask = dist <= (r + pad)
    bloom = np.where(bloom_mask, bloom, 0.0)

    rgba[:, :, 0] = glow[0] * bloom * 0.85
    rgba[:, :, 1] = glow[1] * bloom * 0.85
    rgba[:, :, 2] = glow[2] * bloom * 0.85
    rgba[:, :, 3] = np.clip(bloom * 155.0, 0.0, 255.0)

    # Crisp saturated core with smooth edge AA
    edge = np.clip((float(r) + 0.7 - dist) / 1.4, 0.0, 1.0)
    core_factor = edge
    for ch in range(3):
        rgba[:, :, ch] = rgba[:, :, ch] * (1.0 - core_factor) + float(core_rgb[ch]) * core_factor
    rgba[:, :, 3] = np.maximum(rgba[:, :, 3], core_factor * 255.0)

    # Inner white-hot center + specular highlight
    hot = np.exp(-(dist ** 2) / (2.0 * max(1.5, r * 0.36) ** 2)) * core_factor
    for ch in range(3):
        rgba[:, :, ch] = np.clip(rgba[:, :, ch] + 150.0 * hot, 0.0, 255.0)

    hx = cx - r * 0.32
    hy = cy - r * 0.32
    h_dist = np.sqrt((xx - hx) ** 2 + (yy - hy) ** 2).astype(np.float32)
    spec = np.exp(-(h_dist ** 2) / (2.0 * max(1.0, r * 0.18) ** 2)) * core_factor
    for ch in range(3):
        rgba[:, :, ch] = np.clip(rgba[:, :, ch] + 140.0 * spec, 0.0, 255.0)

    return np.clip(rgba, 0.0, 255.0).astype(np.uint8)


def blit_additive_sprite(
    canvas_rgb: np.ndarray,
    sprite_rgba: np.ndarray,
    cx: int,
    cy: int,
) -> None:
    """Composite an RGBA neon sprite onto canvas_rgb using additive bloom + core blend."""
    sh, sw, _ = sprite_rgba.shape
    ch, cw, _ = canvas_rgb.shape
    x0 = int(cx) - sw // 2
    y0 = int(cy) - sh // 2
    x1 = x0 + sw
    y1 = y0 + sh

    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(cw, x1)
    dy1 = min(ch, y1)
    if dx0 >= dx1 or dy0 >= dy1:
        return

    sx1 = sx0 + (dx1 - dx0)
    sy1 = sy0 + (dy1 - dy0)

    src = sprite_rgba[sy0:sy1, sx0:sx1]
    dst = canvas_rgb[dy0:dy1, dx0:dx1].astype(np.uint16)
    alpha = src[:, :, 3:4].astype(np.uint16)
    src_rgb = src[:, :, :3].astype(np.uint16)

    # Additive glow where alpha < 230, crisp blend on solid core
    glow_add = (src_rgb * alpha) // 255
    core_blend = (src_rgb * alpha + dst * (255 - alpha)) // 255
    is_core = alpha > 215
    out = np.where(is_core, core_blend, np.minimum(255, dst + glow_add))
    canvas_rgb[dy0:dy1, dx0:dx1] = out.astype(np.uint8)


def create_obsidian_backdrop(width: int, height: int, palette: JuicyPalette) -> np.ndarray:
    """Create a vertical gradient backdrop with subtle radial center glow (zero text)."""
    y_t = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top = np.array(palette.bg_top, dtype=np.float32)[None, None, :]
    bot = np.array(palette.bg_bot, dtype=np.float32)[None, None, :]
    bg = top * (1.0 - y_t) + bot * y_t

    # Subtle ambient radial glow in center
    yy, xx = np.ogrid[:height, :width]
    nx = (xx - width * 0.5) / max(1.0, width * 0.5)
    ny = (yy - height * 0.48) / max(1.0, height * 0.45)
    radial = np.exp(-(nx * nx + ny * ny) * 1.8).astype(np.float32)[:, :, None]
    glow_tint = np.array(palette.primary, dtype=np.float32)[None, None, :] * 0.06
    bg = np.clip(bg + radial * glow_tint, 0.0, 255.0)
    return bg.astype(np.uint8)


@dataclass(slots=True)
class CometTrail:
    """Glowing comet motion trail for a moving body."""

    max_points: int = 16
    points: deque[tuple[float, float]] = field(init=False)

    def __post_init__(self) -> None:
        self.points = deque(maxlen=max(2, int(self.max_points)))

    def push(self, x: float, y: float) -> None:
        self.points.append((float(x), float(y)))

    def render(
        self,
        draw: ImageDraw.ImageDraw,
        color: tuple[int, int, int],
        base_radius: float,
    ) -> None:
        n = len(self.points)
        if n < 2:
            return
        pts = list(self.points)
        for i in range(1, n):
            frac = i / float(n)
            w = max(1, int(round(base_radius * 0.9 * frac)))
            c = (
                int(color[0] * frac * 0.75),
                int(color[1] * frac * 0.75),
                int(color[2] * frac * 0.75),
            )
            draw.line([pts[i - 1], pts[i]], fill=c, width=w)


@dataclass(slots=True)
class ShockwaveRing:
    """Causal expanding shockwave ring triggered by a real pymunk collision."""

    x: float
    y: float
    color: tuple[int, int, int]
    age_s: float = 0.0
    max_age_s: float = 0.36
    start_radius: float = 10.0
    end_radius: float = 135.0
    thickness: int = 4


@dataclass(slots=True)
class SparkParticle:
    """Causal spark particle emitted by a real pymunk collision."""

    x: float
    y: float
    vx: float
    vy: float
    color: tuple[int, int, int]
    age_s: float = 0.0
    max_age_s: float = 0.42
    size: float = 3.2


@dataclass(slots=True)
class CrackLine:
    """Causal fracture/crack line spawned on a real wall/ring collision."""

    x0: float
    y0: float
    x1: float
    y1: float
    color: tuple[int, int, int]
    age_s: float = 0.0
    max_age_s: float = 3.0
    width: int = 2


@dataclass(slots=True)
class GlassShard:
    """Act-3 glass shatter shard triggered by a real pymunk fracture/climax collision."""

    x: float
    y: float
    vx: float
    vy: float
    angle: float
    omega: float
    size: float
    color: tuple[int, int, int]
    age_s: float = 0.0
    max_age_s: float = 1.6


@dataclass(slots=True)
class CameraShake:
    """Micro camera-shake proportional to real collision impulse."""

    amplitude: float = 0.0
    decay: float = 16.0
    seed: int = 42
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)

    def add_impulse(self, impulse: float, scale: float = 0.024, max_amp: float = 14.0) -> None:
        boost = min(max_amp, max(0.0, float(impulse)) * scale)
        self.amplitude = min(max_amp, max(self.amplitude, boost))

    def sample(self, dt: float) -> tuple[int, int]:
        if self.amplitude < 0.25:
            self.amplitude = 0.0
            return 0, 0
        dx = int(round(self._rng.uniform(-self.amplitude, self.amplitude)))
        dy = int(round(self._rng.uniform(-self.amplitude, self.amplitude)))
        self.amplitude *= math.exp(-self.decay * max(0.0, dt))
        return dx, dy


class JuiceFXSystem:
    """Manages all causal visual FX spawned strictly by pymunk CollisionEvents."""

    def __init__(self, seed: int = 42) -> None:
        self.rng = np.random.default_rng(seed)
        self.rings: list[ShockwaveRing] = []
        self.sparks: list[SparkParticle] = []
        self.cracks: list[CrackLine] = []
        self.shards: list[GlassShard] = []
        self.shake = CameraShake(seed=seed + 7)
        self.trails: dict[int, CometTrail] = {}

    def push_trail(self, body_id: int, x: float, y: float, max_points: int = 16) -> None:
        trail = self.trails.get(body_id)
        if trail is None:
            trail = CometTrail(max_points=max_points)
            self.trails[body_id] = trail
        trail.push(x, y)

    def emit_collision(
        self,
        x: float,
        y: float,
        impulse: float,
        color: tuple[int, int, int],
        *,
        sparks: int = 8,
        crack: bool = False,
        shatter_shards: int = 0,
        ring_scale: float = 1.0,
    ) -> None:
        """Spawn causal FX from a real pymunk collision."""
        self.shake.add_impulse(impulse)

        end_r = min(220.0, max(55.0, 55.0 + impulse * 0.18)) * ring_scale
        self.rings.append(
            ShockwaveRing(
                x=x,
                y=y,
                color=color,
                max_age_s=0.34,
                start_radius=8.0,
                end_radius=end_r,
                thickness=max(2, int(round(3.5 * ring_scale))),
            )
        )

        for _ in range(max(0, sparks)):
            ang = float(self.rng.uniform(0.0, 2.0 * math.pi))
            spd = float(self.rng.uniform(90.0, 340.0)) * min(1.8, max(0.7, impulse / 240.0))
            self.sparks.append(
                SparkParticle(
                    x=x,
                    y=y,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    color=color,
                    max_age_s=float(self.rng.uniform(0.24, 0.48)),
                    size=float(self.rng.uniform(2.0, 4.2)),
                )
            )

        if crack:
            for _ in range(2):
                ang = float(self.rng.uniform(0.0, 2.0 * math.pi))
                length = float(self.rng.uniform(18.0, 46.0))
                self.cracks.append(
                    CrackLine(
                        x0=x,
                        y0=y,
                        x1=x + math.cos(ang) * length,
                        y1=y + math.sin(ang) * length,
                        color=(220, 248, 255),
                        max_age_s=2.8,
                        width=2,
                    )
                )

        for _ in range(max(0, shatter_shards)):
            ang = float(self.rng.uniform(0.0, 2.0 * math.pi))
            spd = float(self.rng.uniform(140.0, 520.0))
            self.shards.append(
                GlassShard(
                    x=x,
                    y=y,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - float(self.rng.uniform(40.0, 180.0)),
                    angle=float(self.rng.uniform(0.0, 2.0 * math.pi)),
                    omega=float(self.rng.uniform(-9.0, 9.0)),
                    size=float(self.rng.uniform(7.0, 18.0)),
                    color=color,
                    max_age_s=float(self.rng.uniform(1.0, 1.8)),
                )
            )

    def step(self, dt: float, gravity_y: float = 520.0) -> tuple[int, int]:
        """Advance all active FX particles and return camera shake (dx, dy)."""
        dt = max(0.0, float(dt))

        alive_rings: list[ShockwaveRing] = []
        for r in self.rings:
            r.age_s += dt
            if r.age_s < r.max_age_s:
                alive_rings.append(r)
        self.rings = alive_rings

        alive_sparks: list[SparkParticle] = []
        for s in self.sparks:
            s.age_s += dt
            if s.age_s < s.max_age_s:
                s.x += s.vx * dt
                s.y += s.vy * dt
                s.vx *= 0.96
                s.vy = s.vy * 0.96 + gravity_y * 0.35 * dt
                alive_sparks.append(s)
        self.sparks = alive_sparks

        alive_cracks: list[CrackLine] = []
        for c in self.cracks:
            c.age_s += dt
            if c.age_s < c.max_age_s:
                alive_cracks.append(c)
        self.cracks = alive_cracks

        alive_shards: list[GlassShard] = []
        for sh in self.shards:
            sh.age_s += dt
            if sh.age_s < sh.max_age_s:
                sh.x += sh.vx * dt
                sh.y += sh.vy * dt
                sh.vy += gravity_y * 0.85 * dt
                sh.angle += sh.omega * dt
                alive_shards.append(sh)
        self.shards = alive_shards

        return self.shake.sample(dt)

    def render_on_draw(self, draw: ImageDraw.ImageDraw) -> None:
        """Draw cracks, shockwave rings, sparks, and glass shards onto a PIL ImageDraw."""
        for c in self.cracks:
            alpha = max(0.0, 1.0 - c.age_s / c.max_age_s)
            col = (
                int(c.color[0] * alpha),
                int(c.color[1] * alpha),
                int(c.color[2] * alpha),
            )
            draw.line([(c.x0, c.y0), (c.x1, c.y1)], fill=col, width=c.width)

        for r in self.rings:
            t = min(1.0, r.age_s / max(1e-4, r.max_age_s))
            ease = 1.0 - (1.0 - t) ** 2
            rad = r.start_radius + (r.end_radius - r.start_radius) * ease
            fade = 1.0 - t
            col = (
                min(255, int(r.color[0] * fade)),
                min(255, int(r.color[1] * fade)),
                min(255, int(r.color[2] * fade)),
            )
            w = max(1, int(round(r.thickness * fade)))
            draw.ellipse((r.x - rad, r.y - rad, r.x + rad, r.y + rad), outline=col, width=w)

        for s in self.sparks:
            fade = max(0.0, 1.0 - s.age_s / max(1e-4, s.max_age_s))
            rad = max(1.0, s.size * fade)
            col = (
                min(255, int(s.color[0] * fade + 60 * fade)),
                min(255, int(s.color[1] * fade + 60 * fade)),
                min(255, int(s.color[2] * fade + 60 * fade)),
            )
            draw.ellipse((s.x - rad, s.y - rad, s.x + rad, s.y + rad), fill=col)

        for sh in self.shards:
            fade = max(0.0, 1.0 - sh.age_s / max(1e-4, sh.max_age_s))
            col = (
                min(255, int(sh.color[0] * (0.4 + 0.6 * fade))),
                min(255, int(sh.color[1] * (0.4 + 0.6 * fade))),
                min(255, int(sh.color[2] * (0.4 + 0.6 * fade))),
            )
            pts = []
            for k in range(3):
                a = sh.angle + k * (2.0 * math.pi / 3.0) + (0.25 if k == 1 else 0.0)
                pts.append((sh.x + math.cos(a) * sh.size, sh.y + math.sin(a) * sh.size))
            draw.polygon(pts, fill=col, outline=(255, 255, 255))


def apply_camera_shake(canvas_rgb: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """Shift canvas_rgb by (dx, dy) pixels for causal micro camera-shake."""
    if dx == 0 and dy == 0:
        return canvas_rgb
    h, w, _ = canvas_rgb.shape
    out = np.zeros_like(canvas_rgb)
    sx0 = max(0, -dx)
    sy0 = max(0, -dy)
    dx0 = max(0, dx)
    dy0 = max(0, dy)
    copy_w = min(w - sx0, w - dx0)
    copy_h = min(h - sy0, h - dy0)
    if copy_w > 0 and copy_h > 0:
        out[dy0 : dy0 + copy_h, dx0 : dx0 + copy_w] = canvas_rgb[
            sy0 : sy0 + copy_h, sx0 : sx0 + copy_w
        ]
    return out
