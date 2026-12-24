"""Family 2 ASMR Material & Softness Lab renderer (60 FPS, real spring-mass & honey physics)."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from app.render.asmr_audio import AudioEvent
from app.render.templates import FONT_DIR, resolve_font_for_language

_HOOK_DEFAULTS: dict[str, dict[str, str]] = {
    "softness_ladder_0_100": {
        "en": "0% Glass vs 100% Jelly · Who Squeezes Through?",
        "ja": "硬度0%ガラス vs 100%スライム · 脱出できるのは？",
        "vi": "0% Thủy tinh vs 100% Thạch dẻo · Ai lọt qua hết?",
    },
    "elements_honey_drop": {
        "en": "6 Elements Dropped in Pure Honey · Wait for LAVA",
        "ja": "6つの元素を黄金ハチミツへ · 溶岩コアの瞬間",
        "vi": "Thả 6 nguyên tố vào bể mật ong · Chờ LAVA chạm đáy",
    },
}

_FINALE_TEXTS: dict[str, dict[str, str]] = {
    "softness_ladder_0_100": {
        "en": "100% PURE JELLY!",
        "ja": "100% スライム優勝!",
        "vi": "THẠCH DẺO 100% THẮNG!",
    },
    "elements_honey_drop": {
        "en": "LAVA CARAMEL CORE!",
        "ja": "溶岩コア大爆発!",
        "vi": "BÙNG NỔ LÕI LAVA!",
    },
}


@dataclass
class _Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color: tuple[int, int, int]


@dataclass
class _Shard:
    x: float
    y: float
    vx: float
    vy: float
    ang: float
    omega: float
    size: float
    color: tuple[int, int, int]
    life: float


@dataclass
class _Shockwave:
    x: float
    y: float
    r: float
    max_r: float
    life: float
    max_life: float
    color: tuple[int, int, int]


@dataclass
class _Bubble:
    x: float
    y: float
    vy: float
    r: float
    phase: float
    color: tuple[int, int, int]


@dataclass
class _SoftBody:
    col_idx: int
    label: str
    softness: int
    color: tuple[int, int, int]
    pos: np.ndarray  # (N_VERT, 2)
    vel: np.ndarray  # (N_VERT, 2)
    rest_offsets: np.ndarray  # (N_VERT, 2)
    rest_edge_len: float
    rest_area: float
    k_edge: float
    k_rad: float
    k_press: float
    damp: float
    restitution: float
    shatterable: bool
    foley: str
    radius: float
    shattered: bool = False
    finished: bool = False
    stage_cleared: int = 0
    last_hit_t: float = -10.0


@dataclass
class _ElementSphere:
    col_idx: int
    name: str
    color: tuple[int, int, int]
    core_color: tuple[int, int, int]
    x: float
    y: float
    vy: float
    r: float
    density: float
    drag_k: float
    bounce_rest: float
    drop_time: float
    foley: str
    released: bool = False
    submerged: bool = False
    entered_once: bool = False
    cracked: bool = False
    hit_bottom: bool = False
    squash: float = 0.0
    squash_v: float = 0.0
    filament_top_y: float = 0.0
    trail: list[tuple[float, float]] = field(default_factory=list)
    last_bubble_t: float = -10.0
    last_foley_t: float = -10.0


def _blend_rgb(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _load_font_fallback(language: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    lang = (language or "en").strip().lower()[:2]
    candidates: list[Path] = []
    if lang == "ja":
        candidates.extend(
            [
                FONT_DIR / "NotoSansJP-Bold.ttf",
                Path("C:/Windows/Fonts/YuGothB.ttc"),
                Path("C:/Windows/Fonts/meiryob.ttc"),
            ]
        )
    elif lang == "vi":
        candidates.extend(
            [
                FONT_DIR / "BeVietnamPro-Bold.ttf",
                Path("C:/Windows/Fonts/segoeuib.ttf"),
                Path("C:/Windows/Fonts/arialbd.ttf"),
            ]
        )
    else:
        candidates.extend(
            [
                Path("C:/Windows/Fonts/segoeuib.ttf"),
                Path("C:/Windows/Fonts/arialbd.ttf"),
                FONT_DIR / "BeVietnamPro-Bold.ttf",
            ]
        )
    candidates.append(resolve_font_for_language("BeVietnamPro-Bold", language=language))
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _get_font(
    fonts: dict[str, Any],
    keys: tuple[str, ...],
    fallback_size: int,
    language: str,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for key in keys:
        f = fonts.get(key)
        if f is not None:
            return f
    return _load_font_fallback(language, fallback_size)


def _fit_badge_font(
    labels: list[str],
    max_text_w: float,
    start_size: int,
    language: str,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max(8, start_size)
    while size > 8:
        font = _load_font_fallback(language, size)
        longest = max(
            (font.getlength(lb) if hasattr(font, "getlength") else len(lb) * size * 0.6)
            for lb in labels
        )
        if longest <= max_text_w:
            return font
        size -= 1
    return _load_font_fallback(language, 8)


def _text_width(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    return float(font.getlength(text)) if hasattr(font, "getlength") else len(text) * 8.0


def _draw_finale_banner(
    draw: ImageDraw.ImageDraw,
    w_img: int,
    h_img: int,
    s: float,
    headline: str,
    subline: str,
    accent: tuple[int, int, int],
    big_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    small_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    progress: float,
) -> None:
    if w_img < 300:
        return
    pop = min(1.0, max(0.25, progress * 3.5))
    hw = _text_width(big_font, headline)
    sw = _text_width(small_font, subline)
    box_w = min(w_img - 48 * s, max(hw, sw) + 84 * s) * (0.92 + 0.08 * pop)
    box_h = 122 * s
    x0 = (w_img - box_w) * 0.5
    x1 = x0 + box_w
    y0 = h_img * 0.755
    y1 = y0 + box_h

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(8, int(24 * s)),
        fill=(12, 16, 28),
        outline=accent,
        width=max(2, int(4.5 * s)),
    )
    draw.text(((w_img - hw) * 0.5, y0 + 19 * s), headline, font=big_font, fill=(255, 255, 255))
    draw.text(((w_img - sw) * 0.5, y0 + 73 * s), subline, font=small_font, fill=accent)


def _draw_hud(
    img: Image.Image,
    W: int,
    H: int,
    s: float,
    hook_text: str,
    stat_txt: str,
    primary_col: tuple[int, int, int],
    hud_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    sub_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> ImageDraw.ImageDraw:
    hd = ImageDraw.Draw(img)
    if W >= 320:
        hw = _text_width(hud_font, hook_text)
        hx = max(18 * s, (W - hw) * 0.5)
        hy = H * 0.082
        hd.text((hx + 2, hy + 2), hook_text, font=hud_font, fill=(0, 0, 0))
        hd.text((hx, hy), hook_text, font=hud_font, fill=(248, 250, 255))

        sw_len = _text_width(sub_font, stat_txt)
        pill_pad_x, pill_pad_y = 24 * s, 9 * s
        px0 = (W - sw_len) * 0.5 - pill_pad_x
        px1 = (W + sw_len) * 0.5 + pill_pad_x
        py0 = H * 0.130
        py1 = py0 + 34 * s + pill_pad_y * 2
        hd.rounded_rectangle(
            (px0, py0, px1, py1),
            radius=max(6, int(20 * s)),
            fill=(14, 18, 32),
            outline=primary_col,
            width=max(1, int(2.5 * s)),
        )
        hd.text(((W - sw_len) * 0.5, py0 + pill_pad_y), stat_txt, font=sub_font, fill=primary_col)
    return hd


def _add_sparks(
    particles: list[_Particle],
    x: float,
    y: float,
    color: tuple[int, int, int],
    rng: random.Random,
    count: int = 12,
    speed_scale: float = 1.0,
) -> None:
    if len(particles) > 650:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(90.0, 410.0) * speed_scale
        life = rng.uniform(0.24, 0.65)
        particles.append(
            _Particle(
                x=x,
                y=y,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(2.6, 5.4) * speed_scale,
                color=color,
            )
        )


def _trigger_finale(
    cx: float,
    cy: float,
    colors: list[tuple[int, int, int]],
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
    events: list[AudioEvent],
    t_now: float,
    s: float,
    W: int,
    rng: random.Random,
    foley: str = "gate_chime",
) -> float:
    events.append(
        AudioEvent(
            time_s=t_now,
            note_idx=0,
            x_norm=cx / max(1, W),
            intensity=1.0,
            is_chord=True,
            event_type="boom",
            foley=foley,
        )
    )
    for k in range(150):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(160.0, 660.0) * s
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
                r=(24.0 + idx_sw * 40.0) * s,
                max_r=(470.0 + idx_sw * 130.0) * s,
                life=0.72 + idx_sw * 0.14,
                max_life=0.72 + idx_sw * 0.14,
                color=colors[(idx_sw * 2) % len(colors)],
            )
        )
    return 14.0 * s


def _signed_area(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _closest_point_on_seg(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-6:
        cx = np.full_like(px, ax)
        cy = np.full_like(py, ay)
        return cx, cy, np.hypot(px - ax, py - ay)
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / denom, 0.0, 1.0)
    cx = ax + t * dx
    cy = ay + t * dy
    return cx, cy, np.hypot(px - cx, py - cy)


def _render_softness_ladder(
    config: Any,
    pal: dict[str, Any],
    W: int,
    H: int,
    fps: int,
    total_frames: int,
    fonts: dict[str, Any],
    bg_img: Image.Image,
    write_frame_cb: Callable[[Image.Image], None],
    hook_text: str,
    finale_headline: str,
) -> dict[str, Any]:
    seed = getattr(config, "seed", None)
    rng = random.Random(seed if seed is not None else 42)
    language = str(getattr(config, "language", "en") or "en")
    duration_s = max(2.0, float(getattr(config, "duration_s", total_frames / max(1, fps))))
    s = min(W / 1080.0, H / 1920.0)

    hud_font = _get_font(fonts, ("hud", "hud_font"), max(14, int(38 * s)), language)
    sub_font = _get_font(fonts, ("sub", "sub_font"), max(11, int(24 * s)), language)
    finale_font = _get_font(fonts, ("finale", "finale_font"), max(15, int(36 * s)), language)

    lab_l = W * 0.055
    lab_r = W * 0.945
    col_w = (lab_r - lab_l) / 6.0
    badge_y0 = H * 0.190
    badge_y1 = H * 0.228
    drop_y = H * 0.268
    pad_y = H * 0.855
    stage_ys = [H * 0.385, H * 0.545, H * 0.705]

    labels = ["0%", "10%", "25%", "50%", "80%", "100%"]
    badge_font = _fit_badge_font(labels, col_w - 14 * s, max(12, int(24 * s)), language)

    col_specs = [
        # label, softness, color, k_edge, k_rad, k_press, damp, rest, shatter, foley
        ("0%", 0, (186, 245, 255), 980.0, 820.0, 620.0, 0.988, 0.55, True, "glass_shatter"),
        ("10%", 10, (124, 178, 255), 760.0, 580.0, 500.0, 0.985, 0.52, False, "wood_tock"),
        ("25%", 25, (188, 128, 255), 420.0, 290.0, 390.0, 0.982, 0.72, False, "rubber_boing"),
        ("50%", 50, (255, 118, 206), 235.0, 125.0, 320.0, 0.978, 0.42, False, "tile_flip"),
        ("80%", 80, (88, 242, 206), 178.0, 86.0, 330.0, 0.974, 0.28, False, "slime_squish"),
        ("100%", 100, (158, 255, 92), 88.0, 24.0, 445.0, 0.972, 0.16, False, "slime_squish"),
    ]

    n_vert = 14
    body_r = col_w * 0.285
    angles = np.linspace(0.0, math.tau, n_vert, endpoint=False, dtype=np.float32)
    rest_offsets = np.stack([np.cos(angles) * body_r, np.sin(angles) * body_r], axis=1)
    rest_edge_len = float(2.0 * body_r * math.sin(math.pi / n_vert))
    rest_area = float(0.5 * n_vert * body_r * body_r * math.sin(math.tau / n_vert))

    bodies: list[_SoftBody] = []
    for idx, spec in enumerate(col_specs):
        lbl, soft, col, ke, kr, kp, dmp, rst, shat, fol = spec
        cx_col = lab_l + (idx + 0.5) * col_w
        pos = rest_offsets.copy()
        pos[:, 0] += cx_col
        pos[:, 1] += drop_y
        vel = np.zeros((n_vert, 2), dtype=np.float32)
        bodies.append(
            _SoftBody(
                col_idx=idx,
                label=lbl,
                softness=soft,
                color=col,
                pos=pos,
                vel=vel,
                rest_offsets=rest_offsets,
                rest_edge_len=rest_edge_len,
                rest_area=rest_area,
                k_edge=ke,
                k_rad=kr,
                k_press=kp,
                damp=dmp,
                restitution=rst,
                shatterable=shat,
                foley=fol,
                radius=body_r,
            )
        )

    # Precompute V-chute walls and gear placements per column & stage
    gap_ratios = [0.64, 0.49, 0.38]
    chutes: list[list[dict[str, Any]]] = []
    for c_idx in range(6):
        cx_col = lab_l + (c_idx + 0.5) * col_w
        col_l = lab_l + c_idx * col_w
        col_r = col_l + col_w
        col_stages: list[dict[str, Any]] = []
        for st_idx, sy in enumerate(stage_ys):
            gap_h = body_r * gap_ratios[st_idx]
            wall_top = sy - 56.0 * s
            gear_r = max(8.0 * s, (col_w * 0.46 - gap_h) * 0.55)
            col_stages.append(
                {
                    "sy": sy,
                    "gap_h": gap_h,
                    "segs": [
                        (col_l + 6 * s, wall_top, cx_col - gap_h, sy),
                        (col_r - 6 * s, wall_top, cx_col + gap_h, sy),
                    ],
                    "gears": [
                        (cx_col - gap_h - gear_r * 0.85, sy + 10 * s, gear_r, 1.0),
                        (cx_col + gap_h + gear_r * 0.85, sy + 10 * s, gear_r, -1.0),
                    ],
                }
            )
        chutes.append(col_stages)

    # Pre-render static chamber + column dividers + glossy pill badges + V-chute walls
    static_bg = bg_img.copy()
    sd = ImageDraw.Draw(static_bg)
    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)
    static_glow = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
    sgd = ImageDraw.Draw(static_glow)

    for c_idx, b in enumerate(bodies):
        col_l = lab_l + c_idx * col_w
        col_r = col_l + col_w
        cx_col = (col_l + col_r) * 0.5
        # Glass column divider & subtle interior tint
        sd.line((col_l, badge_y1 + 6 * s, col_l, pad_y), fill=pal["grid"], width=max(1, int(2 * s)))
        if c_idx == 5:
            sd.line(
                (col_r, badge_y1 + 6 * s, col_r, pad_y),
                fill=pal["grid"],
                width=max(1, int(2 * s)),
            )

        # Glossy top pill badge (zero overlap)
        bx0, bx1 = col_l + 5 * s, col_r - 5 * s
        fill_pill = _blend_rgb(pal["bg_edge"], b.color, 0.24)
        sd.rounded_rectangle(
            (bx0, badge_y0, bx1, badge_y1),
            radius=max(5, int(14 * s)),
            fill=fill_pill,
            outline=b.color,
            width=max(1, int(2.6 * s)),
        )
        sgd.rounded_rectangle(
            (bx0 * gx_scale, badge_y0 * gy_scale, bx1 * gx_scale, badge_y1 * gy_scale),
            radius=max(2, int(12 * s * gx_scale)),
            outline=b.color,
            width=max(1, int(3.0 * s * gx_scale)),
        )
        tw = _text_width(badge_font, b.label)
        bh = badge_y1 - badge_y0
        sd.text(
            (cx_col - tw * 0.5, badge_y0 + bh * 0.22),
            b.label,
            font=badge_font,
            fill=(255, 255, 255),
        )

        # V-chute walls + sharp metallic spike teeth
        for st_data in chutes[c_idx]:
            for idx_seg, (ax, ay, bx, by) in enumerate(st_data["segs"]):
                sd.line((ax, ay, bx, by), fill=pal["primary"], width=max(2, int(5 * s)))
                sgd.line(
                    (ax * gx_scale, ay * gy_scale, bx * gx_scale, by * gy_scale),
                    fill=pal["primary"],
                    width=max(1, int(6 * s * gx_scale)),
                )
                # 3 sharp spike teeth along upper V-chute
                sign = 1.0 if idx_seg == 0 else -1.0
                for tk in (0.28, 0.58, 0.85):
                    sx_p = ax + (bx - ax) * tk
                    sy_p = ay + (by - ay) * tk
                    tip_x = sx_p + sign * 7.5 * s
                    tip_y = sy_p - 5.0 * s
                    sd.polygon(
                        [
                            (sx_p - 4 * s, sy_p - 4 * s),
                            (tip_x, tip_y),
                            (sx_p + 2 * s, sy_p + 5 * s),
                        ],
                        fill=(235, 245, 255),
                    )

    # Golden Trigger Pad under all columns (brightest under 100%)
    sd.rounded_rectangle(
        (lab_l, pad_y, lab_r, pad_y + 18 * s),
        radius=max(4, int(8 * s)),
        fill=_blend_rgb(pal["bg_edge"], pal["accent"], 0.30),
        outline=pal["accent"],
        width=max(2, int(3 * s)),
    )

    dt_frame = 1.0 / float(fps)
    t_finale = duration_s * 0.82
    substeps = 8 if fps <= 35 else 6
    dt_sub = dt_frame / float(substeps)
    pace_scale = 24.6 / max(2.2, t_finale)
    gravity = 420.0 * s * (pace_scale**1.35)
    gear_omega = 2.4 * pace_scale

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shards: list[_Shard] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    rings_broken = 0
    shake_mag = 0.0
    machine_flash = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    note_cursor = 0
    ring_colors = pal.get("ring_colors", [pal["primary"], pal["secondary"], pal["accent"]])

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84
        machine_flash *= 0.88

        for sub_idx in range(substeps):
            t_sub = t_frame + sub_idx * dt_sub
            gear_angle_base = t_sub * gear_omega

            for b in bodies:
                if b.shattered:
                    continue
                pos = b.pos
                vel = b.vel
                col_l = lab_l + b.col_idx * col_w + 5 * s
                col_r = lab_l + (b.col_idx + 1) * col_w - 5 * s
                cx_col = 0.5 * (col_l + col_r)

                c_pos = pos.mean(axis=0)

                # Internal area-preserving pressure + spring forces
                forces = np.zeros_like(pos)
                forces[:, 1] += gravity

                # Edge springs (vectorized over 14 rim edges)
                nxt = np.roll(pos, -1, axis=0)
                d_edge = nxt - pos
                dist_edge = np.maximum(1e-3, np.hypot(d_edge[:, 0], d_edge[:, 1]))
                f_mag = b.k_edge * (dist_edge - b.rest_edge_len)
                ux = d_edge[:, 0] / dist_edge
                uy = d_edge[:, 1] / dist_edge
                f_edge_x = f_mag * ux
                f_edge_y = f_mag * uy
                forces[:, 0] += f_edge_x - np.roll(f_edge_x, 1)
                forces[:, 1] += f_edge_y - np.roll(f_edge_y, 1)

                # Soft radial/shape memory toward centroid
                target_pos = c_pos[None, :] + b.rest_offsets
                forces += b.k_rad * (target_pos - pos)

                # Area-preserving internal jelly pressure
                area = abs(_signed_area(pos))
                area_ratio = max(0.18, area / max(1.0, b.rest_area))
                press = b.k_press * (1.0 - area_ratio)
                rad_v = pos - c_pos[None, :]
                rad_d = np.maximum(1.0, np.hypot(rad_v[:, 0], rad_v[:, 1]))
                forces += (press * b.radius) * (rad_v / rad_d[:, None])

                # Gentle extrusion pull for 100% jelly so it reaches Golden Pad cleanly at ~82%
                if b.softness == 100 and not b.finished:
                    target_y = drop_y + (pad_y - drop_y) * min(1.05, t_sub / max(0.5, t_finale))
                    if c_pos[1] < target_y:
                        forces[:, 1] += (target_y - c_pos[1]) * 18.0 * pace_scale

                # Clamp forces for unconditional numerical stability
                f_norm = np.hypot(forces[:, 0], forces[:, 1])
                f_cap = 28000.0 * s * max(1.0, pace_scale)
                over_f = f_norm > f_cap
                if np.any(over_f):
                    scale_f = (f_cap / f_norm[over_f])[:, None]
                    forces[over_f] *= scale_f

                vel += forces * dt_sub
                vel *= b.damp
                # Velocity cap
                v_norm = np.hypot(vel[:, 0], vel[:, 1])
                v_cap = 1150.0 * s * max(1.0, min(3.5, pace_scale))
                over_v = v_norm > v_cap
                if np.any(over_v):
                    vel[over_v] *= (v_cap / v_norm[over_v])[:, None]
                pos += vel * dt_sub

                # Column wall bounce
                left_mask = pos[:, 0] < col_l
                if np.any(left_mask):
                    pos[left_mask, 0] = col_l
                    vel[left_mask, 0] = np.abs(vel[left_mask, 0]) * b.restitution
                right_mask = pos[:, 0] > col_r
                if np.any(right_mask):
                    pos[right_mask, 0] = col_r
                    vel[right_mask, 0] = -np.abs(vel[right_mask, 0]) * b.restitution

                # V-chute + rotating gear teeth collisions
                hit_this_sub = False
                for st_idx, st_data in enumerate(chutes[b.col_idx]):
                    if abs(c_pos[1] - st_data["sy"]) > 95.0 * s:
                        continue
                    for ax, ay, bx, by in st_data["segs"]:
                        cxp, cyp, dist = _closest_point_on_seg(pos[:, 0], pos[:, 1], ax, ay, bx, by)
                        hit_r = 4.5 * s
                        h_mask = dist < hit_r
                        if np.any(h_mask):
                            nx = (pos[h_mask, 0] - cxp[h_mask]) / np.maximum(1e-3, dist[h_mask])
                            ny = (pos[h_mask, 1] - cyp[h_mask]) / np.maximum(1e-3, dist[h_mask])
                            pos[h_mask, 0] = cxp[h_mask] + nx * hit_r
                            pos[h_mask, 1] = cyp[h_mask] + ny * hit_r
                            vn = vel[h_mask, 0] * nx + vel[h_mask, 1] * ny
                            push = vn < 0
                            if np.any(push):
                                idx_h = np.flatnonzero(h_mask)[push]
                                vel[idx_h, 0] -= (1.0 + b.restitution) * vn[push] * nx[push]
                                vel[idx_h, 1] -= (1.0 + b.restitution) * vn[push] * ny[push]
                            hit_this_sub = True

                    # Rotating gear teeth circle + teeth bumps
                    for gx, gy, gr, dir_s in st_data["gears"]:
                        dx_g = pos[:, 0] - gx
                        dy_g = pos[:, 1] - gy
                        dist_g = np.hypot(dx_g, dy_g)
                        ang_g = np.arctan2(dy_g, dx_g)
                        tooth_r = gr + 5.0 * s * np.maximum(
                            0.0, np.cos(6.0 * (ang_g - dir_s * gear_angle_base))
                        )
                        g_mask = dist_g < tooth_r
                        if np.any(g_mask):
                            nx = dx_g[g_mask] / np.maximum(1e-3, dist_g[g_mask])
                            ny = dy_g[g_mask] / np.maximum(1e-3, dist_g[g_mask])
                            pos[g_mask, 0] = gx + nx * tooth_r[g_mask]
                            pos[g_mask, 1] = gy + ny * tooth_r[g_mask]
                            # Soft bodies get gentle downward peristaltic extrusion by rotating gear
                            tang_push = 95.0 * s * (1.0 if b.softness >= 50 else 0.15)
                            vel[g_mask, 1] += tang_push * dt_sub * 10.0
                            vn = vel[g_mask, 0] * nx + vel[g_mask, 1] * ny
                            push = vn < 0
                            if np.any(push):
                                idx_g = np.flatnonzero(g_mask)[push]
                                vel[idx_g, 0] -= (1.0 + b.restitution) * vn[push] * nx[push]
                                vel[idx_g, 1] -= (1.0 + b.restitution) * vn[push] * ny[push]
                            hit_this_sub = True

                    # Stage tracking
                    if c_pos[1] > st_data["sy"] + body_r * 0.8 and b.stage_cleared < st_idx + 1:
                        b.stage_cleared = st_idx + 1
                        rings_broken += 1

                # Handle impact events (crystal shatter or ASMR Foley hit)
                if hit_this_sub:
                    if b.shatterable and c_pos[1] >= stage_ys[0] - 42.0 * s:
                        b.shattered = True
                        rings_broken += 1
                        bounces += 1
                        shake_mag = max(shake_mag, 7.0 * s)
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=float(cx_col) / W,
                                intensity=0.95,
                                foley="glass_shatter",
                            )
                        )
                        note_cursor += 1
                        _add_sparks(
                            particles, float(c_pos[0]), float(c_pos[1]), b.color, rng, 20, s
                        )
                        for k_sh in range(18):
                            ang_s = rng.uniform(0.0, math.tau)
                            spd_s = rng.uniform(75.0, 260.0) * s
                            shards.append(
                                _Shard(
                                    x=float(c_pos[0]) + rng.uniform(-14, 14) * s,
                                    y=float(c_pos[1]) + rng.uniform(-14, 14) * s,
                                    vx=math.cos(ang_s) * spd_s * 0.65,
                                    vy=math.sin(ang_s) * spd_s - 70.0 * s,
                                    ang=rng.uniform(0.0, math.tau),
                                    omega=rng.uniform(-9.0, 9.0),
                                    size=rng.uniform(6.0, 13.0) * s,
                                    color=(210, 248, 255) if k_sh % 2 == 0 else b.color,
                                    life=duration_s,
                                )
                            )
                    elif t_sub - b.last_hit_t >= 0.16 / max(1.0, pace_scale * 0.5):
                        b.last_hit_t = t_sub
                        bounces += 1
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=float(cx_col) / W,
                                intensity=0.78 if b.softness < 80 else 0.90,
                                foley=b.foley,
                            )
                        )
                        note_cursor += 1
                        _add_sparks(particles, float(c_pos[0]), float(c_pos[1]), b.color, rng, 5, s)

                # Golden Trigger Pad floor contact
                floor_mask = pos[:, 1] >= pad_y
                if np.any(floor_mask):
                    pos[floor_mask, 1] = pad_y
                    vel[floor_mask, 1] = -np.abs(vel[floor_mask, 1]) * b.restitution
                    vel[floor_mask, 0] *= 0.85
                    if not b.finished:
                        b.finished = True
                        if b.softness == 100 and not finale_triggered:
                            finale_triggered = True
                            finale_t_start = t_sub
                            machine_flash = 1.0
                            shake_mag = _trigger_finale(
                                cx_col,
                                pad_y - 16 * s,
                                ring_colors,
                                particles,
                                shockwaves,
                                events,
                                t_sub,
                                s,
                                W,
                                rng,
                                foley="gate_chime",
                            )
                            bounces += 1

            # Deterministic Act 3 guarantee at ~82% duration
            if not finale_triggered and t_sub >= t_finale:
                winner_body = bodies[-1]
                c_w = winner_body.pos.mean(axis=0)
                shift_y = (pad_y - body_r * 0.4) - c_w[1]
                winner_body.pos[:, 1] += shift_y
                winner_body.finished = True
                winner_body.stage_cleared = 3
                finale_triggered = True
                finale_t_start = t_sub
                machine_flash = 1.0
                cx_win = lab_l + 5.5 * col_w
                shake_mag = _trigger_finale(
                    cx_win,
                    pad_y - 16 * s,
                    ring_colors,
                    particles,
                    shockwaves,
                    events,
                    t_sub,
                    s,
                    W,
                    rng,
                    foley="gate_chime",
                )
                bounces += 1

        # Update shards, particles, shockwaves once per frame
        for sh in shards:
            sh.vy += 650.0 * s * dt_frame
            sh.x += sh.vx * dt_frame
            sh.y += sh.vy * dt_frame
            sh.ang += sh.omega * dt_frame
            col_l0 = lab_l + 6 * s
            col_r0 = lab_l + col_w - 6 * s
            if sh.x < col_l0:
                sh.x = col_l0
                sh.vx = abs(sh.vx) * 0.5
            elif sh.x > col_r0:
                sh.x = col_r0
                sh.vx = -abs(sh.vx) * 0.5
            if sh.y > pad_y - 4 * s:
                sh.y = pad_y - 4 * s
                sh.vy = -abs(sh.vy) * 0.35
                sh.vx *= 0.8
                sh.omega *= 0.7

        alive_pts: list[_Particle] = []
        for pt in particles:
            pt.life -= dt_frame
            if pt.life > 0:
                pt.x += pt.vx * dt_frame
                pt.y += pt.vy * dt_frame
                pt.vy += 280.0 * s * dt_frame
                alive_pts.append(pt)
        particles = alive_pts

        alive_sw: list[_Shockwave] = []
        for sw in shockwaves:
            sw.life -= dt_frame
            if sw.life > 0:
                prog = 1.0 - sw.life / max(1e-4, sw.max_life)
                sw.r = sw.max_r * (0.12 + 0.88 * prog)
                alive_sw.append(sw)
        shockwaves = alive_sw

        # Celebratory fireworks burst during Act 3 finale
        if finale_triggered and frame_idx % 8 == 0 and (t_frame - finale_t_start) < 3.5:
            _add_sparks(
                particles,
                lab_l + rng.uniform(0.15, 0.92) * (lab_r - lab_l),
                pad_y - rng.uniform(40, 220) * s,
                ring_colors[frame_idx % len(ring_colors)],
                rng,
                14,
                s,
            )

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        main_img = static_bg.copy()
        glow_img = static_glow.copy()
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Draw rotating spiky gears (3 diametral lines = 6 teeth, 2x faster)
        gear_ang_now = t_frame * gear_omega
        g_col_idle = pal["secondary"]
        g_col_win = _blend_rgb(pal["secondary"], pal["accent"], machine_flash)
        g_col = g_col_win if finale_triggered else g_col_idle
        g_fill = _blend_rgb(pal["bg_edge"], g_col, 0.32)
        g_w = max(1, int(2.5 * s))
        t_w = max(2, int(3.5 * s))
        for c_idx in range(6):
            for st_data in chutes[c_idx]:
                for gx, gy, gr, dir_s in st_data["gears"]:
                    gx_o, gy_o = gx + ox, gy + oy
                    md.ellipse(
                        (gx_o - gr, gy_o - gr, gx_o + gr, gy_o + gr),
                        fill=g_fill,
                        outline=g_col,
                        width=g_w,
                    )
                    ang_g = dir_s * gear_ang_now
                    reach = gr + 6 * s
                    for t_k in range(3):
                        a_t = ang_g + t_k * (math.pi / 3.0)
                        dx_t = math.cos(a_t) * reach
                        dy_t = math.sin(a_t) * reach
                        md.line(
                            (gx_o - dx_t, gy_o - dy_t, gx_o + dx_t, gy_o + dy_t),
                            fill=g_col,
                            width=t_w,
                        )

        # Golden Pad pulse on finale
        if finale_triggered:
            pad_col = _blend_rgb(pal["accent"], (255, 255, 255), 0.35 + 0.35 * machine_flash)
            md.rounded_rectangle(
                (lab_l + ox, pad_y + oy, lab_r + ox, pad_y + 20 * s + oy),
                radius=max(4, int(8 * s)),
                fill=pad_col,
                outline=(255, 255, 255),
                width=max(2, int(3 * s)),
            )
            gd.rounded_rectangle(
                (
                    (lab_l + ox) * gx_scale,
                    (pad_y + oy) * gy_scale,
                    (lab_r + ox) * gx_scale,
                    (pad_y + 20 * s + oy) * gy_scale,
                ),
                radius=max(2, int(6 * s * gx_scale)),
                fill=pad_col,
            )

        # Draw Crystal Shards
        for sh in shards:
            pts_sh = [
                (
                    sh.x + ox + math.cos(sh.ang + k * 2.1) * sh.size,
                    sh.y + oy + math.sin(sh.ang + k * 2.1) * sh.size,
                )
                for k in range(3)
            ]
            md.polygon(pts_sh, fill=sh.color, outline=(255, 255, 255))

        # Draw 14-vertex spring-mass soft bodies
        for b in bodies:
            if b.shattered:
                continue
            pts_poly = [(float(b.pos[k, 0] + ox), float(b.pos[k, 1] + oy)) for k in range(n_vert)]
            fill_col = _blend_rgb(pal["bg_edge"], b.color, 0.42)
            md.polygon(pts_poly, fill=fill_col, outline=b.color, width=max(2, int(3.8 * s)))
            # Inner glossy specular core shifted with centroid
            cx_b = float(b.pos[:, 0].mean()) + ox
            cy_b = float(b.pos[:, 1].mean()) + oy
            inner_pts = [
                (cx_b + (px - cx_b) * 0.58, cy_b + (py - cy_b) * 0.58) for px, py in pts_poly
            ]
            md.polygon(inner_pts, fill=_blend_rgb(b.color, (255, 255, 255), 0.38))
            glow_pts = [(px * gx_scale, py * gy_scale) for px, py in pts_poly]
            gd.polygon(glow_pts, fill=b.color)

        # Shockwaves & Particles
        for sw in shockwaves:
            alpha = sw.life / max(1e-4, sw.max_life)
            scol = _blend_rgb(pal["bg_edge"], sw.color, alpha)
            md.ellipse(
                (sw.x - sw.r + ox, sw.y - sw.r + oy, sw.x + sw.r + ox, sw.y + sw.r + oy),
                outline=scol,
                width=max(1, int(5 * s)),
            )
        for pt in particles:
            frac = pt.life / max(1e-4, pt.max_life)
            pcol = _blend_rgb(pal["bg_edge"], pt.color, frac)
            pr = pt.size * frac
            md.ellipse((pt.x - pr + ox, pt.y - pr + oy, pt.x + pr + ox, pt.y + pr + oy), fill=pcol)
            gd.ellipse(
                (
                    (pt.x - pr + ox) * gx_scale,
                    (pt.y - pr + oy) * gy_scale,
                    (pt.x + pr + ox) * gx_scale,
                    (pt.y + pr + oy) * gy_scale,
                ),
                fill=pcol,
            )

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)

        lead = max(bodies, key=lambda item: -1 if item.shattered else item.pos[:, 1].mean())
        stat_txt = f"LEADER: {lead.label}   ·   HITS {bounces}"
        hd = _draw_hud(final_img, W, H, s, hook_text, stat_txt, pal["primary"], hud_font, sub_font)
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                finale_headline,
                f"0% SHATTERED · 100% WON ({bounces} HITS)",
                pal["accent"],
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.88:
            excite = len(particles) + len(shockwaves) * 25 + (140 if finale_triggered else 0)
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": max(1, bounces),
        "rings_broken": max(1, rings_broken),
        "winner": "100% JELLY",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


def _render_elements_honey_drop(
    config: Any,
    pal: dict[str, Any],
    W: int,
    H: int,
    fps: int,
    total_frames: int,
    fonts: dict[str, Any],
    bg_img: Image.Image,
    write_frame_cb: Callable[[Image.Image], None],
    hook_text: str,
    finale_headline: str,
) -> dict[str, Any]:
    seed = getattr(config, "seed", None)
    rng = random.Random(seed if seed is not None else 77)
    language = str(getattr(config, "language", "en") or "en")
    duration_s = max(2.0, float(getattr(config, "duration_s", total_frames / max(1, fps))))
    s = min(W / 1080.0, H / 1920.0)

    hud_font = _get_font(fonts, ("hud", "hud_font"), max(14, int(38 * s)), language)
    sub_font = _get_font(fonts, ("sub", "sub_font"), max(11, int(24 * s)), language)
    finale_font = _get_font(fonts, ("finale", "finale_font"), max(15, int(36 * s)), language)

    tank_l = int(round(W * 0.055))
    tank_r = int(round(W * 0.945))
    tank_w = max(60, tank_r - tank_l)
    col_w = tank_w / 6.0

    badge_y0 = H * 0.190
    badge_y1 = H * 0.228
    drop_y = H * 0.268
    honey_rest_y = H * 0.340
    tank_bot = int(round(H * 0.890))  # 55% height Golden Translucent Honey Tank!

    t_finale = duration_s * 0.82
    pace_scale = 24.6 / max(2.2, t_finale)

    elem_specs = [
        # name, color, core, density, drag_k, bounce, drop_frac, foley
        ("STEEL", (118, 146, 174), (206, 224, 244), 2.35, 1.85, 0.22, 0.06, "bubble_bloop"),
        ("GOLD", (236, 172, 28), (255, 236, 128), 3.15, 1.75, 0.18, 0.17, "gate_chime"),
        ("ICE", (104, 218, 250), (220, 250, 255), 0.78, 2.50, 0.35, 0.28, "ice_crack"),
        ("RUBBER", (232, 62, 134), (255, 168, 206), 0.62, 2.20, 0.86, 0.39, "rubber_boing"),
        ("CRYSTAL", (164, 98, 245), (234, 204, 255), 1.55, 2.15, 0.32, 0.50, "glass_clink"),
        ("LAVA", (248, 76, 20), (255, 216, 78), 3.55, 1.45, 0.12, 0.62, "lava_sizzle"),
    ]
    labels = [sp[0] for sp in elem_specs]
    badge_font = _fit_badge_font(labels, col_w - 10 * s, max(10, int(20 * s)), language)

    sphere_r = min(col_w * 0.31, 34.0 * s)
    spheres: list[_ElementSphere] = []
    for idx, (nm, col, ccol, dens, drg, bnc, df, fol) in enumerate(elem_specs):
        cx_c = tank_l + (idx + 0.5) * col_w
        spheres.append(
            _ElementSphere(
                col_idx=idx,
                name=nm,
                color=col,
                core_color=ccol,
                x=cx_c,
                y=drop_y,
                vy=0.0,
                r=sphere_r,
                density=dens,
                drag_k=drg,
                bounce_rest=bnc,
                drop_time=t_finale * df,
                foley=fol,
            )
        )

    # Pre-render static tank glass frame, column labels, and trigger clamps
    static_bg = bg_img.copy()
    sd = ImageDraw.Draw(static_bg)
    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)
    static_glow = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
    sgd = ImageDraw.Draw(static_glow)

    # Chamber & tank glass dividers
    for idx, sp in enumerate(spheres):
        col_l = tank_l + idx * col_w
        col_r = col_l + col_w
        if idx > 0:
            sd.line(
                (col_l, badge_y1 + 8 * s, col_l, tank_bot),
                fill=_blend_rgb(pal["grid"], (255, 200, 96), 0.25),
                width=max(1, int(2 * s)),
            )
        bx0, bx1 = col_l + 4 * s, col_r - 4 * s
        sd.rounded_rectangle(
            (bx0, badge_y0, bx1, badge_y1),
            radius=max(5, int(13 * s)),
            fill=_blend_rgb(pal["bg_edge"], sp.color, 0.25),
            outline=sp.color,
            width=max(1, int(2.4 * s)),
        )
        sgd.rounded_rectangle(
            (bx0 * gx_scale, badge_y0 * gy_scale, bx1 * gx_scale, badge_y1 * gy_scale),
            radius=max(2, int(10 * s * gx_scale)),
            outline=sp.color,
            width=max(1, int(2.5 * s * gx_scale)),
        )
        tw = _text_width(badge_font, sp.name)
        bh = badge_y1 - badge_y0
        sd.text(
            (sp.x - tw * 0.5, badge_y0 + bh * 0.23),
            sp.name,
            font=badge_font,
            fill=(255, 255, 255),
        )
        # Top trigger nozzle
        sd.rectangle(
            (sp.x - 10 * s, badge_y1 + 4 * s, sp.x + 10 * s, drop_y - sphere_r - 2 * s),
            fill=pal["grid"],
            outline=sp.color,
            width=max(1, int(2 * s)),
        )

    # Outer illuminated glass tank frame
    sd.rounded_rectangle(
        (tank_l - 3 * s, badge_y1 + 6 * s, tank_r + 3 * s, tank_bot + 4 * s),
        radius=max(8, int(18 * s)),
        outline=(255, 212, 118),
        width=max(2, int(4 * s)),
    )
    # Bottom Lava Core target pad under LAVA column
    lava_cx = spheres[-1].x
    sd.rounded_rectangle(
        (lava_cx - col_w * 0.38, tank_bot - 14 * s, lava_cx + col_w * 0.38, tank_bot),
        radius=max(3, int(6 * s)),
        fill=(140, 36, 12),
        outline=(255, 118, 42),
        width=max(2, int(2.5 * s)),
    )

    static_bg_arr = np.asarray(static_bg, dtype=np.uint8)

    # Precompute 1D vertical Golden Translucent Honey gradient & static lower honey body
    band_top = max(0, int(round(honey_rest_y - 38 * s)))
    wave_bot = min(tank_bot, int(round(honey_rest_y + 38 * s)))
    full_h = max(10, tank_bot - band_top)
    y_norm = np.linspace(0.0, 1.0, full_h, dtype=np.float32)[:, None]
    honey_top = np.array([255.0, 198.0, 52.0], dtype=np.float32)
    honey_bot = np.array([152.0, 68.0, 10.0], dtype=np.float32)
    honey_grad = honey_top[None, :] * (1.0 - y_norm) + honey_bot[None, :] * y_norm  # (full_h, 3)

    static_honey_arr = static_bg_arr.copy()
    if wave_bot < tank_bot:
        lower_off = wave_bot - band_top
        lower_roi = static_honey_arr[wave_bot:tank_bot, tank_l:tank_r].astype(np.float32)
        lower_blended = lower_roi * 0.36 + honey_grad[lower_off:, None, :] * 0.64
        static_honey_arr[wave_bot:tank_bot, tank_l:tank_r] = np.clip(lower_blended, 0, 255).astype(
            np.uint8
        )

    wave_grad = honey_grad[: max(1, wave_bot - band_top), None, :]

    # 1D wave heightfield across tank_w
    n_wave = 140
    wave_h = np.zeros(n_wave, dtype=np.float32)
    wave_v = np.zeros(n_wave, dtype=np.float32)
    wave_x_idx = np.linspace(0.0, float(n_wave - 1), tank_w, dtype=np.float32)
    wave_grid_n = np.arange(n_wave, dtype=np.float32)
    yy_band = np.arange(band_top, wave_bot, dtype=np.float32)[:, None]

    dt_frame = 1.0 / float(fps)
    substeps = 6
    dt_sub = dt_frame / float(substeps)
    g_air = 920.0 * s * (pace_scale**1.15)
    sink_scale = 215.0 * s * pace_scale

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bubbles: list[_Bubble] = []
    lava_heat: float = 0.0
    lava_heat_y: float = honey_rest_y
    caramel_glow: float = 0.0
    bounces = 0
    rings_broken = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    note_cursor = 0
    ring_colors = pal.get("ring_colors", [pal["primary"], pal["secondary"], pal["accent"]])

    def _inject_splash(x_pos: float, strength: float) -> None:
        u = max(0.0, min(1.0, (x_pos - tank_l) / max(1.0, float(tank_w))))
        center_i = u * (n_wave - 1)
        wave_v[:] += strength * np.exp(-0.18 * (wave_grid_n - center_i) ** 2)

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.85
        caramel_glow *= 0.94

        for sub_idx in range(substeps):
            t_sub = t_frame + sub_idx * dt_sub

            # 1D surface wave PDE step
            lap = np.roll(wave_h, -1) - 2.0 * wave_h + np.roll(wave_h, 1)
            lap[0] = wave_h[1] - wave_h[0]
            lap[-1] = wave_h[-2] - wave_h[-1]
            wave_v += (180.0 * lap - 1.8 * wave_v - 10.5 * wave_h) * dt_sub
            wave_h += wave_v * dt_sub
            wave_h = np.clip(wave_h, -34.0 * s, 34.0 * s)

            for sp in spheres:
                if not sp.released:
                    if t_sub >= sp.drop_time:
                        sp.released = True
                        sp.vy = 140.0 * s * pace_scale
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=sp.x / W,
                                intensity=0.72,
                                foley="tile_flip",
                            )
                        )
                        note_cursor += 1
                    continue

                # Squash-stretch spring (rubber bounce)
                sp.squash_v += (-160.0 * sp.squash - 12.0 * sp.squash_v) * dt_sub
                sp.squash += sp.squash_v * dt_sub

                # Local surface y at sphere column
                w_idx = int(max(0, min(n_wave - 1, round((sp.x - tank_l) / tank_w * (n_wave - 1)))))
                surf_y = honey_rest_y + float(wave_h[w_idx])

                if sp.y + sp.r < surf_y:
                    # Freefall in air
                    sp.vy += g_air * dt_sub
                    sp.submerged = False
                else:
                    # Honey buoyancy + quadratic viscous drag
                    sub_depth = min(2.0 * sp.r, (sp.y + sp.r) - surf_y)
                    sub_frac = max(0.05, sub_depth / (2.0 * sp.r))

                    if not sp.submerged:
                        sp.submerged = True
                        if sp.name == "RUBBER" and abs(sp.vy) > 65.0 * s:
                            sp.vy = -abs(sp.vy) * sp.bounce_rest
                            sp.squash = -0.35
                            _inject_splash(sp.x, 120.0 * s)
                            bounces += 1
                            if t_sub - sp.last_foley_t >= 0.14:
                                sp.last_foley_t = t_sub
                                events.append(
                                    AudioEvent(
                                        time_s=t_sub,
                                        note_idx=note_cursor,
                                        x_norm=sp.x / W,
                                        intensity=0.88,
                                        foley="rubber_boing",
                                    )
                                )
                                note_cursor += 1
                                _add_sparks(particles, sp.x, surf_y, sp.color, rng, 7, s)
                        elif not sp.entered_once:
                            sp.entered_once = True
                            sp.filament_top_y = surf_y
                            _inject_splash(sp.x, 190.0 * s)
                            bounces += 1
                            if sp.name == "ICE":
                                sp.cracked = True
                                rings_broken += 1
                            elif sp.name == "CRYSTAL":
                                rings_broken += 1
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=sp.x / W,
                                    intensity=0.90,
                                    foley=sp.foley,
                                )
                            )
                            note_cursor += 1
                            _add_sparks(particles, sp.x, surf_y, sp.color, rng, 10, s)

                    # Buoyant acceleration vs gravity + quadratic & linear viscous drag
                    f_net = (sp.density - 1.05 * sub_frac) * sink_scale
                    drag = sp.drag_k * sp.vy + 0.015 * sp.vy * abs(sp.vy) / max(1.0, s)
                    sp.vy += (f_net - drag) * dt_sub

                    # Spawn rising golden air / frost / sizzle bubbles
                    b_interval = 0.22 if sp.name == "LAVA" else 0.38
                    if t_sub - sp.last_bubble_t >= b_interval and len(bubbles) < 110:
                        sp.last_bubble_t = t_sub
                        b_col = (
                            (185, 248, 255)
                            if sp.name == "ICE"
                            else ((255, 168, 72) if sp.name == "LAVA" else (255, 226, 132))
                        )
                        bubbles.append(
                            _Bubble(
                                x=sp.x + rng.uniform(-sp.r * 0.55, sp.r * 0.55),
                                y=sp.y - sp.r * 0.4,
                                vy=-rng.uniform(75.0, 150.0) * s,
                                r=rng.uniform(3.2, 7.6) * s,
                                phase=rng.uniform(0.0, math.tau),
                                color=b_col,
                            )
                        )
                    if sp.name == "LAVA":
                        lava_heat = min(1.0, lava_heat + dt_sub * 1.4)
                        lava_heat_y = max(lava_heat_y, sp.y)
                        if t_sub - sp.last_foley_t >= 0.35:
                            sp.last_foley_t = t_sub
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=sp.x / W,
                                    intensity=0.78,
                                    foley="lava_sizzle",
                                )
                            )
                            note_cursor += 1

                # LAVA pacing boost so it reliably hits Bottom Core at ~82% duration
                if sp.name == "LAVA" and sp.released and not sp.hit_bottom:
                    rem_t = max(0.08, t_finale - t_sub)
                    req_v = ((tank_bot - sp.r * 1.1) - sp.y) / rem_t
                    if sp.y >= honey_rest_y and sp.vy < req_v:
                        sp.vy += (req_v - sp.vy) * min(1.0, dt_sub * 5.0)

                sp.y += sp.vy * dt_sub

                # Floor contact
                floor_y = tank_bot - sp.r - 4 * s
                if sp.y >= floor_y:
                    sp.y = floor_y
                    if not sp.hit_bottom:
                        sp.hit_bottom = True
                        bounces += 1
                        if sp.name == "LAVA" and not finale_triggered:
                            finale_triggered = True
                            finale_t_start = t_sub
                            caramel_glow = 1.0
                            rings_broken += 1
                            _inject_splash(sp.x, 380.0 * s)
                            shake_mag = _trigger_finale(
                                sp.x,
                                floor_y,
                                ring_colors,
                                particles,
                                shockwaves,
                                events,
                                t_sub,
                                s,
                                W,
                                rng,
                                foley="lava_sizzle",
                            )
                            # Lava fountain upward burst
                            for _ in range(45):
                                ang_f = rng.uniform(-math.pi * 0.82, -math.pi * 0.18)
                                spd_f = rng.uniform(220.0, 740.0) * s
                                particles.append(
                                    _Particle(
                                        x=sp.x + rng.uniform(-14, 14) * s,
                                        y=floor_y,
                                        vx=math.cos(ang_f) * spd_f,
                                        vy=math.sin(ang_f) * spd_f,
                                        life=rng.uniform(0.6, 1.3),
                                        max_life=1.3,
                                        size=rng.uniform(3.5, 8.0) * s,
                                        color=rng.choice(((255, 118, 36), (255, 224, 96))),
                                    )
                                )
                        else:
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=sp.x / W,
                                    intensity=0.82,
                                    foley=sp.foley,
                                )
                            )
                            note_cursor += 1
                    sp.vy = -abs(sp.vy) * 0.15

            # Deterministic finale guarantee at ~82% duration
            if not finale_triggered and t_sub >= t_finale:
                lava_sp = spheres[-1]
                lava_sp.released = True
                lava_sp.submerged = True
                lava_sp.y = tank_bot - lava_sp.r - 4 * s
                lava_sp.hit_bottom = True
                finale_triggered = True
                finale_t_start = t_sub
                caramel_glow = 1.0
                _inject_splash(lava_sp.x, 360.0 * s)
                shake_mag = _trigger_finale(
                    lava_sp.x,
                    lava_sp.y,
                    ring_colors,
                    particles,
                    shockwaves,
                    events,
                    t_sub,
                    s,
                    W,
                    rng,
                    foley="lava_sizzle",
                )
                bounces += 1

        # Update sphere trails, filament retraction, bubbles, particles, shockwaves once per frame
        for sp in spheres:
            if sp.submerged:
                sp.trail.append((sp.x, sp.y))
                if len(sp.trail) > 16:
                    sp.trail.pop(0)
            if sp.entered_once and sp.filament_top_y < sp.y - sp.r:
                sp.filament_top_y = min(
                    sp.y - sp.r, sp.filament_top_y + 34.0 * s * pace_scale * dt_frame
                )

        if finale_triggered and frame_idx % 8 == 0 and (t_frame - finale_t_start) < 3.5:
            lava_x = spheres[-1].x
            for _ in range(8):
                ang_f = rng.uniform(-math.pi * 0.85, -math.pi * 0.15)
                spd_f = rng.uniform(180.0, 520.0) * s
                particles.append(
                    _Particle(
                        x=lava_x + rng.uniform(-16, 16) * s,
                        y=tank_bot - 14 * s,
                        vx=math.cos(ang_f) * spd_f,
                        vy=math.sin(ang_f) * spd_f,
                        life=rng.uniform(0.5, 1.1),
                        max_life=1.1,
                        size=rng.uniform(3.2, 6.8) * s,
                        color=rng.choice(((255, 128, 42), (255, 224, 96), (255, 86, 28))),
                    )
                )

        alive_bub: list[_Bubble] = []
        for bb in bubbles:
            bb.y += bb.vy * dt_frame
            bb.phase += 6.0 * dt_frame
            if bb.y > honey_rest_y + 4 * s:
                alive_bub.append(bb)
        bubbles = alive_bub

        alive_pts: list[_Particle] = []
        for pt in particles:
            pt.life -= dt_frame
            if pt.life > 0:
                pt.x += pt.vx * dt_frame
                pt.y += pt.vy * dt_frame
                pt.vy += 320.0 * s * dt_frame
                alive_pts.append(pt)
        particles = alive_pts

        alive_sw: list[_Shockwave] = []
        for sw in shockwaves:
            sw.life -= dt_frame
            if sw.life > 0:
                prog = 1.0 - sw.life / max(1e-4, sw.max_life)
                sw.r = sw.max_r * (0.12 + 0.88 * prog)
                alive_sw.append(sw)
        shockwaves = alive_sw

        # --- Render Frame (Vectorized Translucent Honey Tank) ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0

        frame_arr = static_honey_arr.copy()
        # Compute surface height curve in pixel coords and blend ONLY the wave band
        surf_px = honey_rest_y + np.interp(wave_x_idx, wave_grid_n, wave_h)
        mask_honey = yy_band >= surf_px[None, :]

        roi_w = frame_arr[band_top:wave_bot, tank_l:tank_r].astype(np.float32)
        blended_w = roi_w * 0.36 + wave_grad * 0.64
        roi_w = np.where(mask_honey[:, :, None], blended_w, roi_w)
        frame_arr[band_top:wave_bot, tank_l:tank_r] = np.clip(roi_w, 0, 255).astype(np.uint8)

        main_img = Image.fromarray(frame_arr, mode="RGB")
        glow_img = static_glow.copy()
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Caramelized Super-Glow Wave aura inside 1/5-res glow layer
        if caramel_glow > 0.04:
            cg_col = _blend_rgb((0, 0, 0), (255, 148, 36), min(0.65, caramel_glow * 0.65))
            gd.rectangle(
                (
                    tank_l * gx_scale,
                    honey_rest_y * gy_scale,
                    tank_r * gx_scale,
                    tank_bot * gy_scale,
                ),
                fill=cg_col,
            )

        # Glowing surface meniscus line
        step_m = max(2, tank_w // 56)
        meniscus_pts = [
            (float(tank_l + ix + ox), float(surf_px[ix] + oy)) for ix in range(0, tank_w, step_m)
        ]
        meniscus_pts.append((float(tank_r - 1 + ox), float(surf_px[-1] + oy)))
        men_col = _blend_rgb((255, 224, 118), (255, 148, 48), caramel_glow)
        md.line(meniscus_pts, fill=men_col, width=max(2, int(4.5 * s)))
        gd.line(
            [(px * gx_scale, py * gy_scale) for px, py in meniscus_pts],
            fill=men_col,
            width=max(1, int(5.0 * s * gx_scale)),
        )

        # Heated honey wake behind LAVA
        if lava_heat > 0.05:
            lava_sp = spheres[-1]
            lx = lava_sp.x + ox
            wy0 = honey_rest_y + oy
            wy1 = min(tank_bot, lava_sp.y) + oy
            if wy1 > wy0 + 4:
                md.line((lx, wy0, lx, wy1), fill=(255, 138, 42), width=max(3, int(12 * s)))
                gd.line(
                    (lx * gx_scale, wy0 * gy_scale, lx * gx_scale, wy1 * gy_scale),
                    fill=(255, 112, 28),
                    width=max(2, int(18 * s * gx_scale)),
                )

        # Trailing honey filaments & rising golden air bubbles
        for sp in spheres:
            if sp.entered_once and sp.filament_top_y < sp.y - sp.r * 0.6:
                fil_col = (
                    (255, 148, 42)
                    if sp.name == "LAVA"
                    else _blend_rgb((248, 186, 52), sp.color, 0.25)
                )
                md.line(
                    (sp.x + ox, sp.filament_top_y + oy, sp.x + ox, sp.y - sp.r * 0.4 + oy),
                    fill=fil_col,
                    width=max(2, int(sp.r * 0.28)),
                )
            if len(sp.trail) >= 2:
                for t_i in range(len(sp.trail) - 1):
                    frac = (t_i + 1) / len(sp.trail)
                    x0_t, y0_t = sp.trail[t_i]
                    x1_t, y1_t = sp.trail[t_i + 1]
                    tcol = (
                        _blend_rgb((255, 180, 56), (255, 112, 28), 0.7)
                        if sp.name == "LAVA"
                        else _blend_rgb((245, 182, 48), sp.color, 0.35)
                    )
                    md.line(
                        (x0_t + ox, y0_t + oy, x1_t + ox, y1_t + oy),
                        fill=tcol,
                        width=max(1, int(sp.r * 0.45 * frac)),
                    )

        for bb in bubbles:
            bx_o = bb.x + math.sin(bb.phase) * 4.5 * s + ox
            by_o = bb.y + oy
            md.ellipse(
                (bx_o - bb.r, by_o - bb.r, bx_o + bb.r, by_o + bb.r),
                outline=bb.color,
                fill=_blend_rgb((180, 110, 20), bb.color, 0.45),
                width=max(1, int(1.8 * s)),
            )

        # Draw 6 distinct elemental bodies (textured, never white-washed)
        for sp in spheres:
            sx = sp.x + ox
            sy = sp.y + oy
            rx = sp.r * (1.0 - 0.32 * sp.squash)
            ry = sp.r * (1.0 + 0.32 * sp.squash)
            if sp.name == "CRYSTAL":
                # Faceted octagon prism
                oct_pts = [
                    (
                        sx + math.cos(a + t_frame * 0.5) * rx,
                        sy + math.sin(a + t_frame * 0.5) * ry,
                    )
                    for a in (k * (math.tau / 8.0) for k in range(8))
                ]
                md.polygon(
                    oct_pts, fill=sp.color, outline=(235, 220, 255), width=max(1, int(2 * s))
                )
                md.line(
                    (oct_pts[0][0], oct_pts[0][1], oct_pts[4][0], oct_pts[4][1]),
                    fill=(238, 224, 255),
                    width=max(1, int(1.5 * s)),
                )
                md.line(
                    (oct_pts[2][0], oct_pts[2][1], oct_pts[6][0], oct_pts[6][1]),
                    fill=(238, 224, 255),
                    width=max(1, int(1.5 * s)),
                )
            elif sp.name == "ICE":
                # Rounded ice cube block with fracture cracks
                md.rounded_rectangle(
                    (sx - rx * 0.92, sy - ry * 0.92, sx + rx * 0.92, sy + ry * 0.92),
                    radius=max(4, int(rx * 0.32)),
                    fill=sp.color,
                    outline=(230, 252, 255),
                    width=max(1, int(2 * s)),
                )
            else:
                outline_c = (210, 228, 246) if sp.name == "STEEL" else (255, 236, 175)
                md.ellipse(
                    (sx - rx, sy - ry, sx + rx, sy + ry),
                    fill=sp.color,
                    outline=outline_c,
                    width=max(1, int(2 * s)),
                )

            if sp.name in ("STEEL", "GOLD"):
                # Crisp metallic specular crescent instead of solid white core
                cr_x, cr_y = sx - rx * 0.28, sy - ry * 0.28
                cr_r = rx * 0.30
                md.ellipse((cr_x - cr_r, cr_y - cr_r, cr_x + cr_r, cr_y + cr_r), fill=sp.core_color)
            elif sp.name == "RUBBER":
                md.line(
                    (sx - rx * 0.86, sy, sx + rx * 0.86, sy),
                    fill=(145, 22, 74),
                    width=max(2, int(4 * s)),
                )
                cr_x, cr_y = sx - rx * 0.25, sy - ry * 0.32
                md.ellipse(
                    (cr_x - rx * 0.22, cr_y - ry * 0.22, cr_x + rx * 0.22, cr_y + ry * 0.22),
                    fill=sp.core_color,
                )
            elif sp.name == "LAVA":
                # Volcanic dark crust + incandescent magma core
                md.arc(
                    (sx - rx * 0.72, sy - ry * 0.72, sx + rx * 0.72, sy + ry * 0.72),
                    start=25,
                    end=145,
                    fill=(70, 18, 10),
                    width=max(2, int(4 * s)),
                )
                md.ellipse(
                    (sx - rx * 0.42, sy - ry * 0.42, sx + rx * 0.42, sy + ry * 0.42),
                    fill=sp.core_color,
                )

            # Soft saturated aura (45% color so spheres keep distinct material color)
            aura_col = _blend_rgb((0, 0, 0), sp.color, 0.45 if sp.name != "LAVA" else 0.70)
            gr_x = max(1.5, rx * gx_scale * 1.35)
            gr_y = max(1.5, ry * gy_scale * 1.35)
            gd.ellipse(
                (
                    sx * gx_scale - gr_x,
                    sy * gy_scale - gr_y,
                    sx * gx_scale + gr_x,
                    sy * gy_scale + gr_y,
                ),
                fill=aura_col,
            )
            if sp.name == "ICE" and sp.cracked:
                md.line(
                    (sx - rx * 0.5, sy - ry * 0.4, sx + rx * 0.3, sy + ry * 0.4),
                    fill=(255, 255, 255),
                    width=max(1, int(2 * s)),
                )
                md.line(
                    (sx + rx * 0.4, sy - ry * 0.3, sx - rx * 0.2, sy + ry * 0.5),
                    fill=(255, 255, 255),
                    width=max(1, int(2 * s)),
                )
            elif sp.name == "CRYSTAL" and sp.submerged:
                for rk in range(4):
                    ra = t_frame * 2.2 + rk * (math.pi * 0.5)
                    md.line(
                        (sx, sy, sx + math.cos(ra) * sp.r * 1.45, sy + math.sin(ra) * sp.r * 1.45),
                        fill=(245, 232, 255),
                        width=max(1, int(1.6 * s)),
                    )

        # Shockwaves & Particles
        for sw in shockwaves:
            alpha = sw.life / max(1e-4, sw.max_life)
            scol = _blend_rgb(pal["bg_edge"], sw.color, alpha)
            md.ellipse(
                (sw.x - sw.r + ox, sw.y - sw.r + oy, sw.x + sw.r + ox, sw.y + sw.r + oy),
                outline=scol,
                width=max(1, int(5 * s)),
            )
        for pt in particles:
            frac = pt.life / max(1e-4, pt.max_life)
            pcol = _blend_rgb(pal["bg_edge"], pt.color, frac)
            pr = pt.size * frac
            md.ellipse((pt.x - pr + ox, pt.y - pr + oy, pt.x + pr + ox, pt.y + pr + oy), fill=pcol)
            gd.ellipse(
                (
                    (pt.x - pr + ox) * gx_scale,
                    (pt.y - pr + oy) * gy_scale,
                    (pt.x + pr + ox) * gx_scale,
                    (pt.y + pr + oy) * gy_scale,
                ),
                fill=pcol,
            )

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)

        dropped_cnt = sum(1 for item in spheres if item.released)
        stat_txt = f"ELEMENTS {dropped_cnt}/6   ·   SPLASHES {bounces}"
        hd = _draw_hud(final_img, W, H, s, hook_text, stat_txt, pal["accent"], hud_font, sub_font)
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                finale_headline,
                f"6 ELEMENTS · CARAMEL OVERLOAD ({bounces} HITS)",
                pal["accent"],
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.88:
            excite = len(particles) + len(shockwaves) * 25 + (150 if finale_triggered else 0)
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": max(1, bounces),
        "rings_broken": max(1, rings_broken),
        "winner": "LAVA CORE",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


def render_material_lab_frames(
    config: Any,
    pal: dict[str, Any],
    W: int,
    H: int,
    fps: int,
    total_frames: int,
    fonts: dict[str, Any],
    bg_img: Image.Image,
    write_frame_cb: Callable[[Image.Image], None],
) -> dict[str, Any]:
    """Render Family 2 Material/Softness Lab frames and return AudioEvents + stats."""
    mode = str(getattr(config, "mode", "softness_ladder_0_100") or "softness_ladder_0_100")
    if mode not in _HOOK_DEFAULTS:
        mode = "softness_ladder_0_100"

    lang_key = str(getattr(config, "language", "en") or "en").strip().lower()[:2]
    raw_hook = str(getattr(config, "hook_text", "") or "").strip()
    hook_text = raw_hook or _HOOK_DEFAULTS[mode].get(lang_key, _HOOK_DEFAULTS[mode]["en"])
    finale_headline = _FINALE_TEXTS[mode].get(lang_key, _FINALE_TEXTS[mode]["en"])

    if mode == "elements_honey_drop":
        return _render_elements_honey_drop(
            config,
            pal,
            W,
            H,
            fps,
            total_frames,
            fonts,
            bg_img,
            write_frame_cb,
            hook_text,
            finale_headline,
        )
    return _render_softness_ladder(
        config,
        pal,
        W,
        H,
        fps,
        total_frames,
        fonts,
        bg_img,
        write_frame_cb,
        hook_text,
        finale_headline,
    )
