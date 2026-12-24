"""Family 4 Arcade & Competition 2D ASMR engine (Territory War & 6-Marble Obstacle Race)."""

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

ARCADE_MODES: tuple[str, ...] = ("territory_war", "marble_race")

_HOOK_DEFAULTS: dict[str, dict[str, str]] = {
    "territory_war": {
        "en": "4 Neon Turrets Battle · Wait for Overdrive",
        "ja": "4色ネオン陣取りバトル · 逆転の瞬間",
        "vi": "Đại chiến 4 pháo đài Neon · Chờ bão Overdrive",
    },
    "marble_race": {
        "en": "6 Neon Marbles · Photo-Finish Obstacle Race",
        "ja": "6色ネオンビー玉レース · 奇跡の大逆転",
        "vi": "Đua 6 bi Neon vượt ải · Chờ cú bứt tốc",
    },
}

_TEAM_SPECS: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("CYAN", (48, 232, 255)),
    ("GOLD", (255, 206, 68)),
    ("MAGENTA", (255, 88, 214)),
    ("EMERALD", (68, 248, 168)),
)

_MARBLE_SPECS: tuple[tuple[int, str, tuple[int, int, int]], ...] = (
    (1, "CYAN", (48, 232, 255)),
    (2, "GOLD", (255, 206, 68)),
    (3, "SAKURA", (255, 136, 196)),
    (4, "EMERALD", (68, 248, 168)),
    (5, "VIOLET", (182, 118, 255)),
    (6, "CORAL", (255, 114, 92)),
)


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
class _Shockwave:
    x: float
    y: float
    r: float
    max_r: float
    life: float
    max_life: float
    color: tuple[int, int, int]


@dataclass
class _Popup:
    x: float
    y: float
    text: str
    color: tuple[int, int, int]
    life: float
    max_life: float


@dataclass
class _TerritoryBall:
    x: float
    y: float
    vx: float
    vy: float
    team: int
    r: float
    hp: int = 2
    mega: bool = False
    trail: list[tuple[float, float]] = field(default_factory=list)


@dataclass
class _Marble:
    num: int
    name: str
    color: tuple[int, int, int]
    x: float
    y: float
    vx: float
    vy: float
    r: float
    released: bool = False
    finished: bool = False
    finish_time: float = 0.0
    boost_cd: float = 0.0
    stall_t: float = 0.0
    trail: list[tuple[float, float]] = field(default_factory=list)


def _blend_rgb(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    t_c = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t_c),
        int(c1[1] + (c2[1] - c1[1]) * t_c),
        int(c1[2] + (c2[2] - c1[2]) * t_c),
    )


def _text_w(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    if hasattr(font, "getlength"):
        return float(font.getlength(text))
    return float(len(text) * 8)


def _resolve_font(language: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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
                FONT_DIR / "BeVietnamPro-SemiBold.ttf",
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
                return ImageFont.truetype(str(path), max(8, size))
            except OSError:
                continue
    return ImageFont.load_default()


def _pick_font(
    fonts: dict[str, Any],
    keys: tuple[str, ...],
    language: str,
    fallback_size: int,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for key in keys:
        fnt = fonts.get(key)
        if fnt is not None:
            return fnt
    return _resolve_font(language, fallback_size)


def _add_sparks(
    particles: list[_Particle],
    x: float,
    y: float,
    color: tuple[int, int, int],
    rng: random.Random,
    count: int = 8,
    speed_scale: float = 1.0,
    speed_range: tuple[float, float] = (90.0, 380.0),
) -> None:
    if len(particles) > 620:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(speed_range[0], speed_range[1]) * speed_scale
        life = rng.uniform(0.22, 0.62)
        particles.append(
            _Particle(
                x=x,
                y=y,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(2.6, 5.8) * speed_scale,
                color=color,
            )
        )


def _draw_neon_circle(
    md: ImageDraw.ImageDraw,
    gd: ImageDraw.ImageDraw,
    px: float,
    py: float,
    rad: float,
    col: tuple[int, int, int],
    ox: float,
    oy: float,
    gx_scale: float,
    gy_scale: float,
    s: float,
    white_core: bool = True,
) -> None:
    x0, y0 = px + ox, py + oy
    md.ellipse((x0 - rad, y0 - rad, x0 + rad, y0 + rad), fill=col)
    if white_core and rad >= 3.5 * s:
        cr = rad * 0.45
        md.ellipse(
            (x0 - cr, y0 - cr, x0 + cr, y0 + cr),
            fill=_blend_rgb(col, (255, 255, 255), 0.75),
        )
    gr = max(1.5, rad * gx_scale * 1.45)
    gx0, gy0 = x0 * gx_scale, y0 * gy_scale
    gd.ellipse((gx0 - gr, gy0 - gr, gx0 + gr, gy0 + gr), fill=col)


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
    if w_img < 240:
        return
    pop = min(1.0, max(0.25, progress * 3.8))
    hw = _text_w(big_font, headline)
    sw = _text_w(small_font, subline)
    box_w = min(w_img - 44 * s, max(hw, sw) + 84 * s) * (0.92 + 0.08 * pop)
    box_h = 122 * s
    x0 = (w_img - box_w) * 0.5
    x1 = x0 + box_w
    y0 = h_img * 0.76
    y1 = y0 + box_h

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(8, int(22 * s)),
        fill=(12, 16, 28),
        outline=accent,
        width=max(2, int(4.5 * s)),
    )
    draw.text(
        ((w_img - hw) * 0.5, y0 + 20 * s),
        headline,
        font=big_font,
        fill=(255, 255, 255),
    )
    draw.text(
        ((w_img - sw) * 0.5, y0 + 72 * s),
        subline,
        font=small_font,
        fill=accent,
    )


def _draw_hook_text(
    hd: ImageDraw.ImageDraw,
    W: int,
    H: int,
    s: float,
    hook_text: str,
    hud_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    language: str,
) -> None:
    max_w = W - 40 * s
    font_use = hud_font
    hw = _text_w(font_use, hook_text)
    if hw > max_w and max_w > 40:
        cur_sz = max(14, int(38 * s * (max_w / hw)))
        font_use = _resolve_font(language, cur_sz)
        hw = _text_w(font_use, hook_text)
    hx = max(16 * s, (W - hw) * 0.5)
    hy = H * 0.058
    hd.text((hx + 2, hy + 2), hook_text, font=font_use, fill=(0, 0, 0))
    hd.text((hx, hy), hook_text, font=font_use, fill=(248, 250, 255))


def _update_particles_and_shockwaves(
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
    popups: list[_Popup],
    dt: float,
    s: float,
    gravity_scale: float = 0.0,
) -> None:
    if particles:
        alive_p: list[_Particle] = []
        for pt in particles:
            pt.life -= dt
            if pt.life <= 0.0:
                continue
            pt.vy += gravity_scale * dt
            pt.x += pt.vx * dt
            pt.y += pt.vy * dt
            pt.vx *= 0.985
            pt.vy *= 0.985
            alive_p.append(pt)
        particles[:] = alive_p

    if shockwaves:
        alive_sw: list[_Shockwave] = []
        for sw in shockwaves:
            sw.life -= dt
            if sw.life <= 0.0:
                continue
            prog = 1.0 - (sw.life / max(1e-4, sw.max_life))
            sw.r = (24.0 * s) + (sw.max_r - 24.0 * s) * (1.0 - (1.0 - prog) ** 2)
            alive_sw.append(sw)
        shockwaves[:] = alive_sw

    if popups:
        alive_pop: list[_Popup] = []
        for pop in popups:
            pop.life -= dt
            if pop.life <= 0.0:
                continue
            pop.y -= 55.0 * s * dt
            alive_pop.append(pop)
        popups[:] = alive_pop


def _render_fx_layers(
    md: ImageDraw.ImageDraw,
    gd: ImageDraw.ImageDraw,
    pal: dict[str, Any],
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
    ox: float,
    oy: float,
    gx_scale: float,
    gy_scale: float,
    s: float,
) -> None:
    bg_edge = pal["bg_edge"]
    for sw in shockwaves:
        alpha = sw.life / max(1e-4, sw.max_life)
        scol = _blend_rgb(bg_edge, sw.color, alpha)
        md.ellipse(
            (sw.x - sw.r + ox, sw.y - sw.r + oy, sw.x + sw.r + ox, sw.y + sw.r + oy),
            outline=scol,
            width=max(1, int(5 * s)),
        )
        gd.ellipse(
            (
                (sw.x - sw.r + ox) * gx_scale,
                (sw.y - sw.r + oy) * gy_scale,
                (sw.x + sw.r + ox) * gx_scale,
                (sw.y + sw.r + oy) * gy_scale,
            ),
            outline=scol,
            width=max(1, int(5 * s * gx_scale)),
        )

    for pt in particles:
        frac = pt.life / max(1e-4, pt.max_life)
        pcol = _blend_rgb(bg_edge, pt.color, frac)
        pr = max(1.0, pt.size * frac)
        md.ellipse(
            (pt.x - pr + ox, pt.y - pr + oy, pt.x + pr + ox, pt.y + pr + oy),
            fill=pcol,
        )
        gd.ellipse(
            (
                (pt.x - pr + ox) * gx_scale,
                (pt.y - pr + oy) * gy_scale,
                (pt.x + pr + ox) * gx_scale,
                (pt.y + pr + oy) * gy_scale,
            ),
            fill=pcol,
        )


def _draw_popups(
    hd: ImageDraw.ImageDraw,
    popups: list[_Popup],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ox: float,
    oy: float,
    cam_y: float = 0.0,
) -> None:
    for pop in popups:
        frac = pop.life / max(1e-4, pop.max_life)
        col = _blend_rgb((24, 28, 42), pop.color, min(1.0, frac * 1.4))
        tw = _text_w(font, pop.text)
        px = pop.x - tw * 0.5 + ox
        py = pop.y - cam_y + oy
        hd.text((px + 1, py + 1), pop.text, font=font, fill=(0, 0, 0))
        hd.text((px, py), pop.text, font=font, fill=col)


# ---------------------------------------------------------------------------
# Mode 1: Territory War (18x30 Neon Grid, 4 Turrets, Crates, Overdrive)
# ---------------------------------------------------------------------------


def _render_territory_war(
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
    seed = getattr(config, "seed", None)
    if seed is None:
        seed = 42
    rng = random.Random(int(seed))
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "territory_war"
    ].get(lang_key, _HOOK_DEFAULTS["territory_war"]["en"])

    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )
    tiny_font = _resolve_font(language, max(10, int(19 * s)))

    cols, rows = 18, 30
    cell_px = max(6, int(min((W * 0.88) / cols, (H * 0.64) / rows)))
    board_w = cols * cell_px
    board_h = rows * cell_px
    board_l = int((W - board_w) * 0.5)
    board_t = int(H * 0.195)
    board_r = board_l + board_w
    board_b = board_t + board_h

    # Precompute crisp grid border mask once (dark 1px-2px separator around each tile)
    yy_mod = np.arange(board_h) % cell_px
    xx_mod = np.arange(board_w) % cell_px
    bw = max(1, int(round(cell_px * 0.08)))
    line_mask = (yy_mod < bw)[:, None] | (xx_mod < bw)[None, :]
    line_mask[-bw:, :] = True
    line_mask[:, -bw:] = True

    grid = np.zeros((rows, cols), dtype=np.int32)
    grid[: rows // 2, cols // 2 :] = 1
    grid[rows // 2 :, : cols // 2] = 2
    grid[rows // 2 :, cols // 2 :] = 3
    tile_flash = np.zeros((rows, cols), dtype=np.float32)

    team_names = [spec[0] for spec in _TEAM_SPECS]
    team_colors = [spec[1] for spec in _TEAM_SPECS]
    team_tile_base = np.array(
        [[int(c[0] * 0.42), int(c[1] * 0.42), int(c[2] * 0.42)] for c in team_colors],
        dtype=np.float32,
    )
    team_bright = np.array(team_colors, dtype=np.float32)

    # Protected 2x2 corner cells for each turret
    turret_pads: set[tuple[int, int]] = {
        (0, 0),
        (0, 1),
        (1, 0),
        (1, 1),
        (0, cols - 2),
        (0, cols - 1),
        (1, cols - 2),
        (1, cols - 1),
        (rows - 2, 0),
        (rows - 1, 0),
        (rows - 2, 1),
        (rows - 1, 1),
        (rows - 2, cols - 2),
        (rows - 2, cols - 1),
        (rows - 1, cols - 2),
        (rows - 1, cols - 1),
    }

    pad_off = cell_px * 1.1
    turrets = [
        {
            "team": 0,
            "x": board_l + pad_off,
            "y": board_t + pad_off,
            "base_ang": math.pi * 0.25,
            "ang": math.pi * 0.25,
            "phase": rng.uniform(0.0, math.tau),
            "recoil": 0.0,
            "fire_cd": 0.05,
            "rapid_t": 0.0,
            "bias": rng.uniform(0.95, 1.08),
        },
        {
            "team": 1,
            "x": board_r - pad_off,
            "y": board_t + pad_off,
            "base_ang": math.pi * 0.75,
            "ang": math.pi * 0.75,
            "phase": rng.uniform(0.0, math.tau),
            "recoil": 0.0,
            "fire_cd": 0.09,
            "rapid_t": 0.0,
            "bias": rng.uniform(0.95, 1.08),
        },
        {
            "team": 2,
            "x": board_l + pad_off,
            "y": board_b - pad_off,
            "base_ang": -math.pi * 0.25,
            "ang": -math.pi * 0.25,
            "phase": rng.uniform(0.0, math.tau),
            "recoil": 0.0,
            "fire_cd": 0.13,
            "rapid_t": 0.0,
            "bias": rng.uniform(0.95, 1.08),
        },
        {
            "team": 3,
            "x": board_r - pad_off,
            "y": board_b - pad_off,
            "base_ang": -math.pi * 0.75,
            "ang": -math.pi * 0.75,
            "phase": rng.uniform(0.0, math.tau),
            "recoil": 0.0,
            "fire_cd": 0.17,
            "rapid_t": 0.0,
            "bias": rng.uniform(0.95, 1.08),
        },
    ]
    # Give one deterministic favorite slight edge for exciting late-game overdrive
    fav_idx = int(seed) % 4
    turrets[fav_idx]["bias"] = 1.16

    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)
    board_gw = max(8, int(round(board_w * gx_scale)))
    board_gh = max(8, int(round(board_h * gy_scale)))
    board_gx = int(round(board_l * gx_scale))
    board_gy = int(round(board_t * gy_scale))

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    popups: list[_Popup] = []
    balls: list[_TerritoryBall] = []
    crates: list[dict[str, Any]] = []

    crate_types = ("x2 BALLS", "MEGA SHOT", "SHIELD BURST")
    crate_cols = {
        "x2 BALLS": (56, 232, 255),
        "MEGA SHOT": (255, 198, 72),
        "SHIELD BURST": (255, 108, 214),
    }
    next_crate_t = min(0.8, duration_s * 0.11)
    crate_interval = max(0.75, duration_s * 0.14)
    crates_collected = 0

    bounces = 0
    note_cursor = 0
    last_flip_audio_t = -1.0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    act3_start_t = duration_s * 0.82
    win_team = fav_idx
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))
    substeps = 4
    dt_sub = dt_frame / float(substeps)
    speed_boost = 1.35 if duration_s < 8.0 else 1.0
    ball_speed = 610.0 * s * speed_boost
    ball_r = max(2.8, cell_px * 0.34)

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84
        tile_flash *= 0.86

        if not finale_triggered and t_frame >= act3_start_t:
            finale_triggered = True
            finale_t_start = t_frame
            counts = np.bincount(grid.ravel(), minlength=4)
            win_team = int(np.argmax(counts))
            w_col = team_colors[win_team]
            events.append(
                AudioEvent(
                    time_s=t_frame,
                    note_idx=0,
                    x_norm=0.5,
                    intensity=1.0,
                    is_chord=True,
                    event_type="boom",
                    foley="",
                )
            )
            shake_mag = 14.0 * s
            for k in range(140):
                ang = rng.uniform(0.0, math.tau)
                spd = rng.uniform(150.0, 640.0) * s
                life = rng.uniform(0.5, 1.25)
                particles.append(
                    _Particle(
                        x=(board_l + board_r) * 0.5 + rng.uniform(-30, 30) * s,
                        y=(board_t + board_b) * 0.5 + rng.uniform(-30, 30) * s,
                        vx=math.cos(ang) * spd,
                        vy=math.sin(ang) * spd,
                        life=life,
                        max_life=life,
                        size=rng.uniform(3.0, 7.0) * s,
                        color=w_col if k % 3 != 0 else (255, 255, 255),
                    )
                )
            for sw_i in range(3):
                shockwaves.append(
                    _Shockwave(
                        x=(board_l + board_r) * 0.5,
                        y=(board_t + board_b) * 0.5,
                        r=(28.0 + sw_i * 40.0) * s,
                        max_r=(440.0 + sw_i * 120.0) * s,
                        life=0.65 + sw_i * 0.14,
                        max_life=0.65 + sw_i * 0.14,
                        color=w_col,
                    )
                )

        # Spawn center powerup crates periodically
        if not finale_triggered and t_frame >= next_crate_t and len(crates) < 2:
            c_type = crate_types[(crates_collected + len(crates)) % len(crate_types)]
            cr_col = rng.randint(5, cols - 6)
            cr_row = rng.randint(9, rows - 10)
            crates.append(
                {
                    "x": board_l + (cr_col + 0.5) * cell_px,
                    "y": board_t + (cr_row + 0.5) * cell_px,
                    "r": cell_px * 1.15,
                    "type": c_type,
                    "color": crate_cols[c_type],
                    "pulse": 0.0,
                }
            )
            next_crate_t = t_frame + crate_interval

        # Physics substeps
        for _sub in range(substeps):
            t_sub = t_frame + _sub * dt_sub

            # Update turrets and fire
            for tr in turrets:
                t_idx = int(tr["team"])
                tr["recoil"] = max(0.0, tr["recoil"] - dt_sub * 4.5)
                tr["rapid_t"] = max(0.0, tr["rapid_t"] - dt_sub)
                sweep = math.sin(t_sub * (1.85 + t_idx * 0.17) + tr["phase"]) * 0.56
                tr["ang"] = tr["base_ang"] + sweep

                tr["fire_cd"] -= dt_sub
                is_overdrive_turret = finale_triggered and t_idx == win_team
                if tr["fire_cd"] <= 0.0 and len(balls) < 150:
                    cadence = (0.21 if duration_s >= 8.0 else 0.12) / tr["bias"]
                    if tr["rapid_t"] > 0.0:
                        cadence *= 0.45
                    if is_overdrive_turret:
                        cadence *= 0.35
                    elif finale_triggered:
                        cadence *= 2.2
                    tr["fire_cd"] = cadence
                    tr["recoil"] = 1.0

                    ang = tr["ang"] + rng.uniform(-0.06, 0.06)
                    bx = tr["x"] + math.cos(ang) * cell_px * 1.35
                    by = tr["y"] + math.sin(ang) * cell_px * 1.35
                    balls.append(
                        _TerritoryBall(
                            x=bx,
                            y=by,
                            vx=math.cos(ang) * ball_speed,
                            vy=math.sin(ang) * ball_speed,
                            team=t_idx,
                            r=ball_r * (1.35 if is_overdrive_turret else 1.0),
                            hp=5 if is_overdrive_turret else 2,
                            mega=is_overdrive_turret,
                        )
                    )

            # Act 3 Overdrive sweeping laser beam conversion
            if finale_triggered:
                sweep_dur = max(0.35, (duration_s - finale_t_start) * 0.72)
                sweep_prog = min(1.0, (t_sub - finale_t_start) / sweep_dur)
                wt = turrets[win_team]
                beam_ang = wt["base_ang"] + math.sin(sweep_prog * math.pi * 2.5) * 0.65
                beam_len = math.hypot(board_w, board_h) * (0.35 + 0.75 * sweep_prog)
                for step_frac in (0.35, 0.55, 0.75, 0.92):
                    lx = wt["x"] + math.cos(beam_ang) * beam_len * step_frac
                    ly = wt["y"] + math.sin(beam_ang) * beam_len * step_frac
                    lc = int((lx - board_l) / cell_px)
                    lr = int((ly - board_t) / cell_px)
                    for dr in (-1, 0, 1):
                        for dc in (-1, 0, 1):
                            rr, cc = lr + dr, lc + dc
                            if (
                                0 <= rr < rows
                                and 0 <= cc < cols
                                and (rr, cc) not in turret_pads
                                and grid[rr, cc] != win_team
                            ):
                                grid[rr, cc] = win_team
                                tile_flash[rr, cc] = 1.0
                                bounces += 1

            # Move territory balls & handle flips/crates
            alive_balls: list[_TerritoryBall] = []
            for b in balls:
                prev_c = max(0, min(cols - 1, int((b.x - board_l) / cell_px)))
                prev_r = max(0, min(rows - 1, int((b.y - board_t) / cell_px)))

                b.x += b.vx * dt_sub
                b.y += b.vy * dt_sub
                if _sub == 0:
                    b.trail.append((b.x, b.y))
                    if len(b.trail) > 6:
                        b.trail.pop(0)

                if b.x - b.r < board_l:
                    b.x = board_l + b.r
                    b.vx = abs(b.vx)
                elif b.x + b.r > board_r:
                    b.x = board_r - b.r
                    b.vx = -abs(b.vx)
                if b.y - b.r < board_t:
                    b.y = board_t + b.r
                    b.vy = abs(b.vy)
                elif b.y + b.r > board_b:
                    b.y = board_b - b.r
                    b.vy = -abs(b.vy)

                # Crate collision
                hit_crate_idx = -1
                for idx_cr, cr in enumerate(crates):
                    dx = b.x - cr["x"]
                    dy = b.y - cr["y"]
                    if dx * dx + dy * dy <= (b.r + cr["r"]) ** 2:
                        hit_crate_idx = idx_cr
                        break

                if hit_crate_idx >= 0:
                    cr = crates.pop(hit_crate_idx)
                    crates_collected += 1
                    c_type = cr["type"]
                    t_col = team_colors[b.team]
                    events.append(
                        AudioEvent(
                            time_s=t_sub,
                            note_idx=note_cursor,
                            x_norm=max(0.05, min(0.95, cr["x"] / max(1, W))),
                            intensity=0.92,
                            is_chord=True,
                            event_type="chord",
                            foley="gate_chime",
                        )
                    )
                    note_cursor += 2
                    shockwaves.append(
                        _Shockwave(
                            x=cr["x"],
                            y=cr["y"],
                            r=12.0 * s,
                            max_r=150.0 * s,
                            life=0.38,
                            max_life=0.38,
                            color=cr["color"],
                        )
                    )
                    _add_sparks(particles, cr["x"], cr["y"], cr["color"], rng, 16, s)
                    popups.append(
                        _Popup(
                            x=cr["x"],
                            y=cr["y"] - 10 * s,
                            text=f"{c_type}!",
                            color=cr["color"],
                            life=1.05,
                            max_life=1.05,
                        )
                    )
                    if c_type == "x2 BALLS":
                        turrets[b.team]["rapid_t"] = min(3.5, duration_s * 0.16)
                        base_a = turrets[b.team]["ang"]
                        for off_a in (-0.36, -0.18, 0.0, 0.18, 0.36):
                            if len(balls) + len(alive_balls) >= 165:
                                break
                            aa = base_a + off_a
                            alive_balls.append(
                                _TerritoryBall(
                                    x=turrets[b.team]["x"] + math.cos(aa) * cell_px * 1.3,
                                    y=turrets[b.team]["y"] + math.sin(aa) * cell_px * 1.3,
                                    vx=math.cos(aa) * ball_speed * 1.08,
                                    vy=math.sin(aa) * ball_speed * 1.08,
                                    team=b.team,
                                    r=ball_r,
                                    hp=2,
                                )
                            )
                    elif c_type == "MEGA SHOT":
                        base_a = turrets[b.team]["ang"]
                        for off_a in (-0.22, 0.0, 0.22):
                            aa = base_a + off_a
                            alive_balls.append(
                                _TerritoryBall(
                                    x=turrets[b.team]["x"] + math.cos(aa) * cell_px * 1.4,
                                    y=turrets[b.team]["y"] + math.sin(aa) * cell_px * 1.4,
                                    vx=math.cos(aa) * ball_speed * 1.15,
                                    vy=math.sin(aa) * ball_speed * 1.15,
                                    team=b.team,
                                    r=ball_r * 1.65,
                                    hp=7,
                                    mega=True,
                                )
                            )
                    else:  # SHIELD BURST
                        cc_c = max(0, min(cols - 1, int((cr["x"] - board_l) / cell_px)))
                        cc_r = max(0, min(rows - 1, int((cr["y"] - board_t) / cell_px)))
                        for dr in range(-2, 3):
                            for dc in range(-2, 3):
                                if abs(dr) + abs(dc) <= 3:
                                    rr, cc = cc_r + dr, cc_c + dc
                                    if (
                                        0 <= rr < rows
                                        and 0 <= cc < cols
                                        and (rr, cc) not in turret_pads
                                    ):
                                        grid[rr, cc] = b.team
                                        tile_flash[rr, cc] = 1.0
                                        bounces += 1
                        for k_ang in range(6):
                            aa = (k_ang / 6.0) * math.tau
                            alive_balls.append(
                                _TerritoryBall(
                                    x=cr["x"],
                                    y=cr["y"],
                                    vx=math.cos(aa) * ball_speed * 0.95,
                                    vy=math.sin(aa) * ball_speed * 0.95,
                                    team=b.team,
                                    r=ball_r,
                                    hp=2,
                                )
                            )
                    _add_sparks(particles, cr["x"], cr["y"], t_col, rng, 10, s)

                cur_c = max(0, min(cols - 1, int((b.x - board_l) / cell_px)))
                cur_r = max(0, min(rows - 1, int((b.y - board_t) / cell_px)))
                if grid[cur_r, cur_c] != b.team and (cur_r, cur_c) not in turret_pads:
                    grid[cur_r, cur_c] = b.team
                    tile_flash[cur_r, cur_c] = 1.0
                    bounces += 1
                    b.hp -= 1
                    t_col = team_colors[b.team]

                    if b.mega:
                        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            rr, cc = cur_r + dr, cur_c + dc
                            if (
                                0 <= rr < rows
                                and 0 <= cc < cols
                                and (rr, cc) not in turret_pads
                                and grid[rr, cc] != b.team
                            ):
                                grid[rr, cc] = b.team
                                tile_flash[rr, cc] = 0.9
                                bounces += 1
                    else:
                        if cur_c != prev_c:
                            b.vx = -b.vx
                        if cur_r != prev_r:
                            b.vy = -b.vy
                        if cur_c == prev_c and cur_r == prev_r:
                            b.vy = -b.vy

                    _add_sparks(particles, b.x, b.y, t_col, rng, 4, s)
                    if t_sub - last_flip_audio_t >= 0.045:
                        last_flip_audio_t = t_sub
                        note_cursor += 1
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=max(0.05, min(0.95, b.x / max(1, W))),
                                intensity=0.72 if b.mega else 0.58,
                                is_chord=False,
                                event_type="hit",
                                foley="tile_flip",
                            )
                        )

                if b.hp > 0:
                    alive_balls.append(b)

            balls = alive_balls

        _update_particles_and_shockwaves(particles, shockwaves, popups, dt_frame, s)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_img = bg_img.copy()
        glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))

        # Fast NumPy RGB array upscale -> NEAREST + crisp grid borders + glow overlay (<1ms)
        flash_clip = np.clip(tile_flash, 0.0, 1.0)[:, :, None]
        tile_rgb = team_tile_base[grid] * (1.0 - flash_clip * 0.45) + 255.0 * (flash_clip * 0.55)
        tile_rgb_u8 = np.clip(tile_rgb, 0, 255).astype(np.uint8)
        board_up = Image.fromarray(tile_rgb_u8, mode="RGB").resize(
            (board_w, board_h), Image.Resampling.NEAREST
        )
        board_arr = np.asarray(board_up, dtype=np.uint8).copy()
        board_arr[line_mask] = (13, 17, 30)
        main_img.paste(
            Image.fromarray(board_arr, mode="RGB"), (int(board_l + ox), int(board_t + oy))
        )

        glow_grid = np.clip(team_bright[grid] * (0.14 + 0.86 * flash_clip), 0, 255).astype(np.uint8)
        glow_up = Image.fromarray(glow_grid, mode="RGB").resize(
            (board_gw, board_gh), Image.Resampling.BILINEAR
        )
        glow_img.paste(glow_up, (int(board_gx + ox * gx_scale), int(board_gy + oy * gy_scale)))

        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Outer neon frame around board
        md.rounded_rectangle(
            (board_l + ox - 3, board_t + oy - 3, board_r + ox + 3, board_b + oy + 3),
            radius=max(4, int(10 * s)),
            outline=pal["primary"],
            width=max(2, int(4 * s)),
        )

        # Collectible crates
        for cr in crates:
            cr["pulse"] += dt_frame * 5.0
            pulse_s = 1.0 + 0.09 * math.sin(cr["pulse"])
            hr = cr["r"] * pulse_s
            cx0, cy0 = cr["x"] + ox, cr["y"] + oy
            ccol = cr["color"]
            fill_c = _blend_rgb((16, 20, 36), ccol, 0.28)
            md.rounded_rectangle(
                (cx0 - hr, cy0 - hr, cx0 + hr, cy0 + hr),
                radius=max(3, int(8 * s)),
                fill=fill_c,
                outline=ccol,
                width=max(2, int(3.5 * s)),
            )
            gd.rounded_rectangle(
                (
                    (cx0 - hr) * gx_scale,
                    (cy0 - hr) * gy_scale,
                    (cx0 + hr) * gx_scale,
                    (cy0 + hr) * gy_scale,
                ),
                radius=max(1, int(6 * s * gx_scale)),
                outline=ccol,
                width=max(1, int(4 * s * gx_scale)),
            )
            short_lbl = (
                "×2"
                if cr["type"] == "x2 BALLS"
                else ("MEGA" if cr["type"] == "MEGA SHOT" else "BURST")
            )
            lw = _text_w(tiny_font, short_lbl)
            md.text(
                (cx0 - lw * 0.5, cy0 - 10 * s),
                short_lbl,
                font=tiny_font,
                fill=(255, 255, 255),
            )

        # Act 3 Overdrive Laser Beam
        if finale_triggered:
            wt = turrets[win_team]
            sweep_dur = max(0.35, (duration_s - finale_t_start) * 0.72)
            sweep_prog = min(1.0, (t_frame - finale_t_start) / sweep_dur)
            beam_ang = wt["base_ang"] + math.sin(sweep_prog * math.pi * 2.5) * 0.65
            beam_len = math.hypot(board_w, board_h) * (0.35 + 0.75 * sweep_prog)
            bx0, by0 = wt["x"] + ox, wt["y"] + oy
            bx1 = bx0 + math.cos(beam_ang) * beam_len
            by1 = by0 + math.sin(beam_ang) * beam_len
            w_col = team_colors[win_team]
            md.line((bx0, by0, bx1, by1), fill=w_col, width=max(4, int(18 * s)))
            md.line((bx0, by0, bx1, by1), fill=(255, 255, 255), width=max(2, int(7 * s)))
            gd.line(
                (bx0 * gx_scale, by0 * gy_scale, bx1 * gx_scale, by1 * gy_scale),
                fill=w_col,
                width=max(2, int(22 * s * gx_scale)),
            )

        # Territory balls & trails
        for b in balls:
            t_col = team_colors[b.team]
            n_tr = len(b.trail)
            for idx_t, (tx, ty) in enumerate(b.trail):
                frac = (idx_t + 1) / max(1, n_tr)
                tr_r = max(1.2, b.r * (0.28 + 0.55 * frac))
                md.ellipse(
                    (tx - tr_r + ox, ty - tr_r + oy, tx + tr_r + ox, ty + tr_r + oy),
                    fill=_blend_rgb((18, 24, 38), t_col, frac * 0.7),
                )
            _draw_neon_circle(
                md, gd, b.x, b.y, b.r, t_col, ox, oy, gx_scale, gy_scale, s, white_core=True
            )

        # 4 Corner Rotating Turrets with visible recoiling barrels
        turret_r = cell_px * 0.92
        barrel_len = cell_px * 1.48
        for tr in turrets:
            t_col = team_colors[tr["team"]]
            tx, ty = tr["x"] + ox, tr["y"] + oy
            recoil_off = tr["recoil"] * cell_px * 0.42
            b_len_now = max(cell_px * 0.7, barrel_len - recoil_off)
            ex = tx + math.cos(tr["ang"]) * b_len_now
            ey = ty + math.sin(tr["ang"]) * b_len_now
            md.line((tx, ty, ex, ey), fill=(22, 28, 44), width=max(4, int(cell_px * 0.65)))
            md.line((tx, ty, ex, ey), fill=t_col, width=max(2, int(cell_px * 0.44)))
            gd.line(
                (tx * gx_scale, ty * gy_scale, ex * gx_scale, ey * gy_scale),
                fill=t_col,
                width=max(1, int(cell_px * 0.5 * gx_scale)),
            )
            md.ellipse(
                (tx - turret_r, ty - turret_r, tx + turret_r, ty + turret_r),
                fill=(18, 22, 36),
                outline=t_col,
                width=max(2, int(4 * s)),
            )
            _draw_neon_circle(
                md,
                gd,
                tr["x"],
                tr["y"],
                turret_r * 0.45,
                t_col,
                ox,
                oy,
                gx_scale,
                gy_scale,
                s,
                white_core=True,
            )

        _render_fx_layers(md, gd, pal, particles, shockwaves, ox, oy, gx_scale, gy_scale, s)

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)
        hd = ImageDraw.Draw(final_img)

        _draw_hook_text(hd, W, H, s, hook_text, hud_font, language)
        _draw_popups(hd, popups, tiny_font, ox, oy)

        # Live Top 4-Color Territory % Progress Bar + non-overlapping percentage badges
        counts = np.bincount(grid.ravel(), minlength=4)
        total_cells = float(rows * cols)
        bar_x0 = board_l
        bar_y0 = int(H * 0.114)
        bar_h = max(10, int(22 * s))
        hd.rounded_rectangle(
            (bar_x0 - 2, bar_y0 - 2, board_r + 2, bar_y0 + bar_h + 2),
            radius=max(4, int(10 * s)),
            fill=(14, 18, 30),
            outline=(70, 88, 125),
            width=max(1, int(2 * s)),
        )
        cur_x = float(bar_x0)
        for idx_t in range(4):
            frac = float(counts[idx_t]) / total_cells
            seg_w = board_w * frac if idx_t < 3 else (board_r - cur_x)
            if seg_w >= 1.0:
                hd.rectangle(
                    (cur_x, bar_y0, cur_x + seg_w, bar_y0 + bar_h),
                    fill=team_colors[idx_t],
                )
            cur_x += seg_w

        # 4 evenly-spaced percentage pill labels directly below progress bar
        badge_y = bar_y0 + bar_h + int(8 * s)
        slot_w = board_w / 4.0
        for idx_t in range(4):
            pct_val = int(round((float(counts[idx_t]) / total_cells) * 100.0))
            lbl = f"{team_names[idx_t][0]} {pct_val}%"
            cx_slot = board_l + (idx_t + 0.5) * slot_w
            lw = _text_w(tiny_font, lbl)
            dot_r = max(3.0, 5.5 * s)
            tot_w = dot_r * 2 + 6 * s + lw
            sx = cx_slot - tot_w * 0.5
            hd.ellipse(
                (sx, badge_y + 4 * s, sx + dot_r * 2, badge_y + 4 * s + dot_r * 2),
                fill=team_colors[idx_t],
            )
            hd.text(
                (sx + dot_r * 2 + 6 * s, badge_y),
                lbl,
                font=tiny_font,
                fill=(242, 246, 255),
            )

        if finale_triggered:
            win_pct = int(round((float(counts[win_team]) / total_cells) * 100.0))
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                f"{team_names[win_team]} OVERDRIVE!",
                f"{team_names[win_team]} WINS · {win_pct}% TERRITORY",
                team_colors[win_team],
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles)
                + len(shockwaves) * 20
                + (150 if finale_triggered else 0)
                + bounces * 0.05
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    counts_end = np.bincount(grid.ravel(), minlength=4)
    final_win = int(np.argmax(counts_end))
    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": crates_collected,
        "winner": team_names[final_win],
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 2: Marble Race (6 Glossy Numbered Marbles, 5-Stage Obstacle Course)
# ---------------------------------------------------------------------------


def _build_marble_sprite(
    num: int, color: tuple[int, int, int], r_px: float, font: ImageFont.FreeTypeFont
) -> Image.Image:
    """Pre-render a glossy RGBA marble sprite with specular highlight and bold number."""
    rad = max(6.0, float(r_px))
    half = int(math.ceil(rad * 1.2))
    size = half * 2 + 1
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = xx - half
    dy = yy - half
    dist = np.sqrt(dx * dx + dy * dy)

    alpha = np.clip((rad - dist + 0.9) / 1.5, 0.0, 1.0)
    # Spherical shading toward top-left
    lx = (dx + rad * 0.35) / max(1.0, rad)
    ly = (dy + rad * 0.35) / max(1.0, rad)
    shade = np.clip(1.12 - 0.42 * np.sqrt(lx * lx + ly * ly), 0.42, 1.15)
    rim = np.clip((dist - rad * 0.78) / max(1.0, rad * 0.22), 0.0, 1.0) * 0.35

    base = np.array(color, dtype=np.float32)
    white = np.array([255.0, 255.0, 255.0], dtype=np.float32)

    spec_dx = dx + rad * 0.32
    spec_dy = dy + rad * 0.34
    spec_d = np.sqrt(spec_dx * spec_dx + spec_dy * spec_dy)
    spec = np.clip((rad * 0.26 - spec_d + 0.8) / 1.4, 0.0, 1.0) * 0.85

    rgb = (
        base[None, None, :] * shade[:, :, None]
        + white[None, None, :] * (spec + rim * 0.4)[:, :, None]
    )
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    spr = Image.fromarray(rgba, mode="RGBA")

    # Crisp centered number with dark outline for readability
    draw = ImageDraw.Draw(spr)
    lbl = str(num)
    bbox = draw.textbbox((0, 0), lbl, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = half - tw * 0.5 - bbox[0]
    ty = half - th * 0.5 - bbox[1] + 1
    for ox_t, oy_t in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        draw.text((tx + ox_t, ty + oy_t), lbl, font=font, fill=(10, 14, 24, 230))
    draw.text((tx, ty), lbl, font=font, fill=(255, 255, 255, 255))
    return spr


def _collide_segment(
    m: _Marble,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    thickness: float,
    restitution: float = 0.82,
    kick_vx: float = 0.0,
    kick_vy: float = 0.0,
) -> tuple[bool, float, float]:
    abx, aby = x2 - x1, y2 - y1
    ab_len2 = abx * abx + aby * aby
    if ab_len2 < 1e-6:
        return False, 0.0, 0.0
    proj = max(0.0, min(1.0, ((m.x - x1) * abx + (m.y - y1) * aby) / ab_len2))
    px, py = x1 + proj * abx, y1 + proj * aby
    dx, dy = m.x - px, m.y - py
    dist = math.hypot(dx, dy)
    min_d = m.r + thickness
    if 1e-6 < dist < min_d:
        nx, ny = dx / dist, dy / dist
        m.x = px + nx * min_d
        m.y = py + ny * min_d
        vn = m.vx * nx + m.vy * ny
        if vn < 0.0:
            m.vx = (m.vx - (1.0 + restitution) * vn * nx) + kick_vx
            m.vy = (m.vy - (1.0 + restitution) * vn * ny) + kick_vy
            return True, px, py
    return False, px, py


def _render_marble_race(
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
    seed = getattr(config, "seed", None)
    if seed is None:
        seed = 42
    rng = random.Random(int(seed))
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "marble_race"
    ].get(lang_key, _HOOK_DEFAULTS["marble_race"]["en"])

    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )
    badge_font = _resolve_font(language, max(10, int(20 * s)))
    marble_num_font = _resolve_font("en", max(11, int(24 * s)))

    cx = W * 0.5
    track_l = cx - 430.0 * s
    track_r = cx + 430.0 * s
    track_w = track_r - track_l
    marble_r = 24.0 * s

    # Keep full non-overlapping stage geometry regardless of duration_s
    y_start = H * 0.21

    # Stage 1: Staggered release gates + Dual spinning pinwheels
    s1_y0 = y_start
    s1_h = 720.0 * s
    gate_y = s1_y0 + 78.0 * s
    pinwheels = [
        {
            "x": cx - 175.0 * s,
            "y": s1_y0 + 310.0 * s,
            "len": 145.0 * s,
            "ang": 0.2,
            "omega": 2.6,
        },
        {
            "x": cx + 175.0 * s,
            "y": s1_y0 + 310.0 * s,
            "len": 145.0 * s,
            "ang": 1.0,
            "omega": -2.8,
        },
        {"x": cx, "y": s1_y0 + 540.0 * s, "len": 120.0 * s, "ang": 0.6, "omega": 3.1},
    ]

    # Stage 2: Zig-zag speed ramps + glowing x2 BOOST pads
    s2_y0 = s1_y0 + s1_h
    s2_h = 760.0 * s
    ramps = [
        (track_l + 10 * s, s2_y0 + 100 * s, cx + 205 * s, s2_y0 + 250 * s, 1.0),
        (track_r - 10 * s, s2_y0 + 315 * s, cx - 205 * s, s2_y0 + 465 * s, -1.0),
        (track_l + 10 * s, s2_y0 + 530 * s, cx + 205 * s, s2_y0 + 680 * s, 1.0),
    ]
    boost_pads = [
        {
            "x": cx - 75 * s,
            "y": s2_y0 + 175 * s,
            "r": 42 * s,
            "dir": 1.0,
            "flash": 0.0,
        },
        {
            "x": cx + 75 * s,
            "y": s2_y0 + 390 * s,
            "r": 42 * s,
            "dir": -1.0,
            "flash": 0.0,
        },
        {
            "x": cx - 75 * s,
            "y": s2_y0 + 605 * s,
            "r": 42 * s,
            "dir": 1.0,
            "flash": 0.0,
        },
    ]

    # Stage 3: Staggered Plinko peg diamond field
    s3_y0 = s2_y0 + s2_h
    s3_h = 800.0 * s
    pegs: list[dict[str, Any]] = []
    peg_rows = (3, 5, 6, 5, 3)
    peg_dy = (s3_h * 0.76) / max(1, len(peg_rows) - 1)
    peg_dx = 122.0 * s
    for r_i, n_cols in enumerate(peg_rows):
        py = s3_y0 + 105.0 * s + r_i * peg_dy
        x_start = cx - (n_cols - 1) * peg_dx * 0.5
        for c_i in range(n_cols):
            pegs.append(
                {
                    "x": x_start + c_i * peg_dx,
                    "y": py,
                    "r": 14.0 * s,
                    "color": _MARBLE_SPECS[(r_i + c_i) % len(_MARBLE_SPECS)][2],
                    "flash": 0.0,
                }
            )

    # Stage 4: Rotating Cross + Oscillating Narrowing Bottleneck Doors
    s4_y0 = s3_y0 + s3_h
    s4_h = 720.0 * s
    cross_spinner = {
        "x": cx,
        "y": s4_y0 + 210 * s,
        "len": 160 * s,
        "ang": 0.4,
        "omega": 2.1,
    }
    stage4_deflectors = [
        (track_l, s4_y0 + 115 * s, cx - 195 * s, s4_y0 + 365 * s),
        (track_r, s4_y0 + 115 * s, cx + 195 * s, s4_y0 + 365 * s),
    ]
    door_y = s4_y0 + 520 * s
    door_phase = rng.uniform(0.0, math.tau)

    # Stage 5: Steep Funnel -> Checkered Finish Line
    s5_y0 = s4_y0 + s4_h
    finish_y = s5_y0 + 490.0 * s
    catch_y = finish_y + 185.0 * s
    funnel_rails = [
        (track_l + 8 * s, s5_y0 + 40 * s, cx - 115 * s, finish_y - 35 * s),
        (track_r - 8 * s, s5_y0 + 40 * s, cx + 115 * s, finish_y - 35 * s),
    ]

    stage_markers = [
        (s1_y0 + 22 * s, "STAGE 1 · PINWHEELS"),
        (s2_y0 + 20 * s, "STAGE 2 · ×2 BOOST RAMPS"),
        (s3_y0 + 20 * s, "STAGE 3 · PLINKO DIAMOND"),
        (s4_y0 + 20 * s, "STAGE 4 · BOTTLENECK GATES"),
        (s5_y0 + 20 * s, "STAGE 5 · FINAL FUNNEL"),
    ]

    # Build 6 marbles & pre-rendered glossy sprites
    marbles: list[_Marble] = []
    marble_sprites: dict[int, Image.Image] = {}
    slot_w = (track_w - 110 * s) / 6.0
    order_indices = list(range(6))
    rng.shuffle(order_indices)
    release_step = min(0.18, duration_s * 0.03)
    release_times: list[float] = []
    for idx_m, (m_num, m_name, m_col) in enumerate(_MARBLE_SPECS):
        slot_pos = order_indices[idx_m]
        mx = track_l + 55 * s + (slot_pos + 0.5) * slot_w + rng.uniform(-6, 6) * s
        my = s1_y0 + 36.0 * s
        marbles.append(
            _Marble(
                num=m_num,
                name=m_name,
                color=m_col,
                x=mx,
                y=my,
                vx=rng.uniform(-45, 45) * s,
                vy=0.0,
                r=marble_r,
            )
        )
        marble_sprites[m_num] = _build_marble_sprite(m_num, m_col, marble_r, marble_num_font)
        release_times.append(0.12 + slot_pos * release_step)

    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    popups: list[_Popup] = []

    bounces = 0
    note_cursor = 0
    last_audio_t = -1.0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    winner_marble: _Marble | None = None
    photo_flash = 0.0
    cam_y = 0.0
    max_cam_y = max(0.0, catch_y - H * 0.85)
    hud_h = int(H * 0.165)
    hud_bg_crop = bg_img.crop((0, 0, W, hud_h))
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))
    speed_mult = max(1.0, 22.0 / duration_s)
    substeps = 10 if duration_s < 8.0 else 6
    dt_sub = dt_frame / float(substeps)
    gravity = 980.0 * s * min(4.5, speed_mult)
    max_vy_lim = 1350.0 * s * min(3.2, speed_mult)
    act3_target_t = duration_s * 0.81
    total_drop = max(200.0 * s, finish_y - gate_y)

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84
        photo_flash = max(0.0, photo_flash - dt_frame / 0.8)

        for peg in pegs:
            if peg["flash"] > 0.0:
                peg["flash"] = max(0.0, peg["flash"] - dt_frame * 3.5)
        for bp in boost_pads:
            if bp["flash"] > 0.0:
                bp["flash"] = max(0.0, bp["flash"] - dt_frame * 3.0)

        for _sub in range(substeps):
            t_sub = t_frame + _sub * dt_sub

            for pw in pinwheels:
                pw["ang"] += pw["omega"] * min(2.5, speed_mult) * dt_sub
            cross_spinner["ang"] += cross_spinner["omega"] * min(2.5, speed_mult) * dt_sub

            # Oscillating narrowing bottleneck doors (open wide near finale)
            osc = 0.5 + 0.5 * math.sin(t_sub * 2.4 + door_phase)
            wide_open = 1.0 if (not finale_triggered and t_sub >= duration_s * 0.72) else 0.0
            half_gap = (marble_r * 1.45) + max(osc, wide_open) * (120.0 * s)
            left_jaw_x = cx - half_gap
            right_jaw_x = cx + half_gap

            # Pace regulator so leader reaches Finish near 82% of duration_s
            leader_y = max(m.y for m in marbles)
            expected_y = gate_y + total_drop * min(1.06, t_sub / max(0.4, act3_target_t))
            pace_err = (expected_y - leader_y) / max(1.0, total_drop)

            for idx_m, m in enumerate(marbles):
                if not m.released:
                    if t_sub >= release_times[idx_m]:
                        m.released = True
                        m.vy = 130.0 * s * min(2.5, speed_mult)
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                intensity=0.80,
                                is_chord=False,
                                event_type="hit",
                                foley="gate_chime",
                            )
                        )
                        note_cursor += 1
                    continue

                m.boost_cd = max(0.0, m.boost_cd - dt_sub)
                g_eff = gravity
                if not m.finished:
                    if pace_err > 0.04:
                        g_eff *= 1.0 + min(3.5, pace_err * 6.0)
                    elif pace_err < -0.04:
                        g_eff *= 0.30
                        if m.vy > 90.0 * s:
                            m.vy *= max(0.84, 1.0 + pace_err * 0.75)
                m.vy += g_eff * dt_sub

                # Gentle rubber-band tailwind if approaching finish deadline
                if not finale_triggered and t_sub >= duration_s * 0.76 and not m.finished:
                    m.vy = max(m.vy, (expected_y - m.y) * 2.8 + 420.0 * s)
                    m.vx += (cx - m.x) * 3.2 * dt_sub

                m.vx *= 0.9985
                m.vy = min(m.vy, max_vy_lim)
                m.x += m.vx * dt_sub
                m.y += m.vy * dt_sub

                # Anti-stall nudge if stuck on flat/hub
                if not m.finished and math.hypot(m.vx, m.vy) < 42.0 * s:
                    m.stall_t += dt_sub
                    if m.stall_t > 0.28:
                        m.vx += rng.choice((-1.0, 1.0)) * 180.0 * s
                        m.vy += 120.0 * s
                        m.stall_t = 0.0
                else:
                    m.stall_t = 0.0

                if _sub == 0:
                    m.trail.append((m.x, m.y))
                    if len(m.trail) > 7:
                        m.trail.pop(0)

                # Track outer walls
                if m.x - m.r < track_l:
                    m.x = track_l + m.r
                    m.vx = abs(m.vx) * 0.85
                elif m.x + m.r > track_r:
                    m.x = track_r - m.r
                    m.vx = -abs(m.vx) * 0.85

                if m.y + m.r > catch_y:
                    m.y = catch_y - m.r
                    m.vy = -abs(m.vy) * 0.42
                    m.vx *= 0.92

                # Stage 1 pinwheels
                for pw in pinwheels:
                    if abs(m.y - pw["y"]) > pw["len"] + m.r + 12 * s:
                        continue
                    for blade_off in (0.0, math.pi * 0.5):
                        ang = pw["ang"] + blade_off
                        ca, sa = math.cos(ang), math.sin(ang)
                        x1, y1 = pw["x"] - ca * pw["len"], pw["y"] - sa * pw["len"]
                        x2, y2 = pw["x"] + ca * pw["len"], pw["y"] + sa * pw["len"]
                        hit, px, py = _collide_segment(
                            m,
                            x1,
                            y1,
                            x2,
                            y2,
                            7.0 * s,
                            restitution=0.88,
                            kick_vx=-pw["omega"] * (m.y - pw["y"]) * 0.35,
                            kick_vy=pw["omega"] * (m.x - pw["x"]) * 0.35,
                        )
                        if hit:
                            bounces += 1
                            _add_sparks(particles, px, py, m.color, rng, 5, s)
                            if t_sub - last_audio_t >= 0.045:
                                last_audio_t = t_sub
                                note_cursor += 1
                                events.append(
                                    AudioEvent(
                                        time_s=t_sub,
                                        note_idx=note_cursor,
                                        x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                        intensity=0.72,
                                        is_chord=False,
                                        event_type="hit",
                                        foley="wood_tock",
                                    )
                                )

                # Stage 2 speed ramps + x2 boost pads
                for rx1, ry1, rx2, ry2, _rdir in ramps:
                    if m.y < min(ry1, ry2) - m.r - 15 * s or m.y > max(ry1, ry2) + m.r + 15 * s:
                        continue
                    hit, px, py = _collide_segment(m, rx1, ry1, rx2, ry2, 7.5 * s, restitution=0.65)
                    if hit:
                        bounces += 1

                for bp in boost_pads:
                    if m.boost_cd <= 0.0:
                        dx = m.x - bp["x"]
                        dy = m.y - bp["y"]
                        if dx * dx + dy * dy <= (m.r + bp["r"]) ** 2:
                            m.boost_cd = 0.45
                            m.vx += bp["dir"] * 380.0 * s
                            m.vy = max(m.vy, 340.0 * s) * 1.32
                            bp["flash"] = 1.0
                            bounces += 1
                            _add_sparks(particles, bp["x"], bp["y"], (255, 214, 72), rng, 10, s)
                            popups.append(
                                _Popup(
                                    x=bp["x"],
                                    y=bp["y"] - 14 * s,
                                    text="×2 BOOST!",
                                    color=(255, 224, 96),
                                    life=0.85,
                                    max_life=0.85,
                                )
                            )
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                    intensity=0.88,
                                    is_chord=False,
                                    event_type="hit",
                                    foley="boost_whoosh",
                                )
                            )
                            note_cursor += 1

                # Stage 3 Plinko pegs
                if s3_y0 - 40 * s <= m.y <= s3_y0 + s3_h + 40 * s:
                    for idx_p, peg in enumerate(pegs):
                        dx = m.x - peg["x"]
                        dy = m.y - peg["y"]
                        min_d = m.r + peg["r"]
                        d2 = dx * dx + dy * dy
                        if 1e-5 < d2 < min_d * min_d:
                            dist = math.sqrt(d2)
                            nx, ny = dx / dist, dy / dist
                            m.x = peg["x"] + nx * min_d
                            m.y = peg["y"] + ny * min_d
                            vn = m.vx * nx + m.vy * ny
                            if vn < 0.0:
                                m.vx -= 1.84 * vn * nx
                                m.vy -= 1.84 * vn * ny
                                peg["flash"] = 1.0
                                bounces += 1
                                _add_sparks(particles, m.x, m.y, peg["color"], rng, 5, s)
                                if t_sub - last_audio_t >= 0.042:
                                    last_audio_t = t_sub
                                    note_cursor += 1
                                    events.append(
                                        AudioEvent(
                                            time_s=t_sub,
                                            note_idx=note_cursor,
                                            x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                            intensity=0.78,
                                            is_chord=False,
                                            event_type="hit",
                                            foley="wood_tock" if idx_p % 2 == 0 else "glass_clink",
                                        )
                                    )

                # Stage 4 Rotating cross + deflectors + oscillating jaws
                if s4_y0 - 40 * s <= m.y <= s4_y0 + s4_h + 40 * s:
                    for blade_off in (0.0, math.pi * 0.5):
                        ang = cross_spinner["ang"] + blade_off
                        ca, sa = math.cos(ang), math.sin(ang)
                        x1 = cross_spinner["x"] - ca * cross_spinner["len"]
                        y1 = cross_spinner["y"] - sa * cross_spinner["len"]
                        x2 = cross_spinner["x"] + ca * cross_spinner["len"]
                        y2 = cross_spinner["y"] + sa * cross_spinner["len"]
                        hit, px, py = _collide_segment(
                            m,
                            x1,
                            y1,
                            x2,
                            y2,
                            7.5 * s,
                            restitution=0.86,
                            kick_vx=-cross_spinner["omega"] * (m.y - cross_spinner["y"]) * 0.35,
                            kick_vy=cross_spinner["omega"] * (m.x - cross_spinner["x"]) * 0.35,
                        )
                        if hit:
                            bounces += 1
                            _add_sparks(particles, px, py, pal["secondary"], rng, 6, s)

                    for dx1, dy1, dx2, dy2 in stage4_deflectors:
                        _collide_segment(m, dx1, dy1, dx2, dy2, 7.5 * s, restitution=0.78)

                    # Oscillating narrowing bottleneck doors (sloped inward so marbles never stall)
                    hit_l, plx, ply = _collide_segment(
                        m,
                        track_l,
                        door_y - 38.0 * s,
                        left_jaw_x,
                        door_y + 18.0 * s,
                        9.0 * s,
                        restitution=0.82,
                    )
                    hit_r, prx, pry = _collide_segment(
                        m,
                        right_jaw_x,
                        door_y + 18.0 * s,
                        track_r,
                        door_y - 38.0 * s,
                        9.0 * s,
                        restitution=0.82,
                    )
                    if hit_l or hit_r:
                        bounces += 1
                        if t_sub - last_audio_t >= 0.06:
                            last_audio_t = t_sub
                            note_cursor += 1
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                    intensity=0.84,
                                    is_chord=False,
                                    event_type="hit",
                                    foley="gate_chime",
                                )
                            )

                # Stage 5 Funnel rails
                for fx1, fy1, fx2, fy2 in funnel_rails:
                    _collide_segment(m, fx1, fy1, fx2, fy2, 7.5 * s, restitution=0.76)

                # Check finish line crossing
                if not m.finished and m.y + m.r >= finish_y:
                    m.finished = True
                    m.finish_time = t_sub
                    if not finale_triggered:
                        finale_triggered = True
                        finale_t_start = t_sub
                        winner_marble = m
                        photo_flash = 1.0
                        shake_mag = 14.0 * s
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=0,
                                x_norm=max(0.05, min(0.95, m.x / max(1, W))),
                                intensity=1.0,
                                is_chord=True,
                                event_type="boom",
                                foley="",
                            )
                        )
                        # 120-particle champion color fireworks
                        for k in range(120):
                            ang = rng.uniform(0.0, math.tau)
                            spd = rng.uniform(140.0, 620.0) * s
                            life = rng.uniform(0.55, 1.35)
                            particles.append(
                                _Particle(
                                    x=m.x + rng.uniform(-14, 14) * s,
                                    y=finish_y + rng.uniform(-14, 14) * s,
                                    vx=math.cos(ang) * spd,
                                    vy=math.sin(ang) * spd - 120.0 * s,
                                    life=life,
                                    max_life=life,
                                    size=rng.uniform(3.2, 6.8) * s,
                                    color=m.color if k % 4 != 0 else (255, 255, 255),
                                )
                            )
                        for sw_i in range(3):
                            shockwaves.append(
                                _Shockwave(
                                    x=m.x,
                                    y=finish_y,
                                    r=(24.0 + sw_i * 36.0) * s,
                                    max_r=(420.0 + sw_i * 120.0) * s,
                                    life=0.65 + sw_i * 0.14,
                                    max_life=0.65 + sw_i * 0.14,
                                    color=m.color,
                                )
                            )

            # Marble-marble elastic collisions
            for i in range(len(marbles)):
                mi = marbles[i]
                if not mi.released:
                    continue
                for j in range(i + 1, len(marbles)):
                    mj = marbles[j]
                    if not mj.released:
                        continue
                    dx = mj.x - mi.x
                    dy = mj.y - mi.y
                    min_d = mi.r + mj.r
                    d2 = dx * dx + dy * dy
                    if 1e-5 < d2 < min_d * min_d:
                        dist = math.sqrt(d2)
                        nx, ny = dx / dist, dy / dist
                        overlap = (min_d - dist) * 0.5
                        mi.x -= nx * overlap
                        mi.y -= ny * overlap
                        mj.x += nx * overlap
                        mj.y += ny * overlap
                        rvx = mj.vx - mi.vx
                        rvy = mj.vy - mi.vy
                        vn = rvx * nx + rvy * ny
                        if vn < 0.0:
                            imp = -0.92 * vn
                            mi.vx -= imp * nx
                            mi.vy -= imp * ny
                            mj.vx += imp * nx
                            mj.vy += imp * ny
                            bounces += 1

        _update_particles_and_shockwaves(
            particles, shockwaves, popups, dt_frame, s, gravity_scale=280.0 * s
        )

        # Camera smooth tracking
        ranked = sorted(
            marbles,
            key=lambda mm: (1 if mm.finished else 0, -mm.finish_time if mm.finished else mm.y),
            reverse=True,
        )
        lead_y = ranked[0].y
        target_cam = max(0.0, min(max_cam_y, lead_y - H * 0.44))
        cam_y += (target_cam - cam_y) * min(1.0, 7.5 * dt_frame)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_img = bg_img.copy()
        glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Outer neon race track walls
        md.line(
            (
                track_l + ox,
                max(0.0, s1_y0 - cam_y + oy),
                track_l + ox,
                min(float(H), catch_y - cam_y + oy),
            ),
            fill=pal["primary"],
            width=max(2, int(6 * s)),
        )
        md.line(
            (
                track_r + ox,
                max(0.0, s1_y0 - cam_y + oy),
                track_r + ox,
                min(float(H), catch_y - cam_y + oy),
            ),
            fill=pal["primary"],
            width=max(2, int(6 * s)),
        )

        # Stage labels
        for sy_world, st_lbl in stage_markers:
            sy_scr = sy_world - cam_y + oy
            if -40 * s <= sy_scr <= H + 20 * s:
                md.line(
                    (
                        track_l + 18 * s + ox,
                        sy_scr + 12 * s,
                        track_r - 18 * s + ox,
                        sy_scr + 12 * s,
                    ),
                    fill=pal["grid"],
                    width=max(1, int(2 * s)),
                )
                tw_st = _text_w(badge_font, st_lbl)
                md.text(
                    (cx - tw_st * 0.5 + ox, sy_scr - 8 * s),
                    st_lbl,
                    font=badge_font,
                    fill=_blend_rgb(pal["grid"], pal["primary"], 0.45),
                )

        # Stage 1 release gates
        for m in marbles:
            if not m.released:
                gx0 = m.x - slot_w * 0.36 + ox
                gx1 = m.x + slot_w * 0.36 + ox
                gy_s = gate_y - cam_y + oy
                if -20 <= gy_s <= H + 20:
                    md.line((gx0, gy_s, gx1, gy_s), fill=m.color, width=max(2, int(6 * s)))

        # Stage 1 pinwheels
        for pw in pinwheels:
            py_s = pw["y"] - cam_y + oy
            if -pw["len"] - 30 <= py_s <= H + pw["len"] + 30:
                for blade_off in (0.0, math.pi * 0.5):
                    ang = pw["ang"] + blade_off
                    ca, sa = math.cos(ang), math.sin(ang)
                    x1, y1 = pw["x"] - ca * pw["len"] + ox, py_s - sa * pw["len"]
                    x2, y2 = pw["x"] + ca * pw["len"] + ox, py_s + sa * pw["len"]
                    md.line((x1, y1, x2, y2), fill=pal["accent"], width=max(3, int(11 * s)))
                    gd.line(
                        (x1 * gx_scale, y1 * gy_scale, x2 * gx_scale, y2 * gy_scale),
                        fill=pal["accent"],
                        width=max(1, int(12 * s * gx_scale)),
                    )
                _draw_neon_circle(
                    md,
                    gd,
                    pw["x"],
                    pw["y"] - cam_y,
                    12.0 * s,
                    (255, 255, 255),
                    ox,
                    oy,
                    gx_scale,
                    gy_scale,
                    s,
                )

        # Stage 2 speed ramps & x2 boost pads
        for rx1, ry1, rx2, ry2, _ in ramps:
            sy1, sy2 = ry1 - cam_y + oy, ry2 - cam_y + oy
            if max(sy1, sy2) >= -20 and min(sy1, sy2) <= H + 20:
                md.line(
                    (rx1 + ox, sy1, rx2 + ox, sy2), fill=pal["primary"], width=max(3, int(10 * s))
                )
                gd.line(
                    ((rx1 + ox) * gx_scale, sy1 * gy_scale, (rx2 + ox) * gx_scale, sy2 * gy_scale),
                    fill=pal["primary"],
                    width=max(1, int(10 * s * gx_scale)),
                )

        for bp in boost_pads:
            by_s = bp["y"] - cam_y + oy
            if -60 * s <= by_s <= H + 60 * s:
                bcol = _blend_rgb((255, 198, 72), (255, 255, 255), bp["flash"] * 0.8)
                br = bp["r"] * (1.0 + 0.14 * bp["flash"])
                md.rounded_rectangle(
                    (bp["x"] - br + ox, by_s - br * 0.55, bp["x"] + br + ox, by_s + br * 0.55),
                    radius=max(4, int(12 * s)),
                    fill=_blend_rgb((18, 22, 36), bcol, 0.35),
                    outline=bcol,
                    width=max(2, int(3.5 * s)),
                )
                gd.rounded_rectangle(
                    (
                        (bp["x"] - br + ox) * gx_scale,
                        (by_s - br * 0.55) * gy_scale,
                        (bp["x"] + br + ox) * gx_scale,
                        (by_s + br * 0.55) * gy_scale,
                    ),
                    radius=max(2, int(8 * s * gx_scale)),
                    outline=bcol,
                    width=max(1, int(4 * s * gx_scale)),
                )
                lbl = "×2 BOOST"
                lw = _text_w(badge_font, lbl)
                md.text(
                    (bp["x"] - lw * 0.5 + ox, by_s - 10 * s),
                    lbl,
                    font=badge_font,
                    fill=(255, 255, 255),
                )

        # Stage 3 Plinko pegs
        for peg in pegs:
            py_s = peg["y"] - cam_y
            if -30 * s <= py_s <= H + 30 * s:
                pcol = _blend_rgb(peg["color"], (255, 255, 255), peg["flash"] * 0.85)
                pr = peg["r"] * (1.0 + 0.25 * peg["flash"])
                _draw_neon_circle(
                    md,
                    gd,
                    peg["x"],
                    py_s,
                    pr,
                    pcol,
                    ox,
                    oy,
                    gx_scale,
                    gy_scale,
                    s,
                    white_core=peg["flash"] > 0.2,
                )

        # Stage 4 rotating cross + deflectors + narrowing bottleneck doors
        cy_s = cross_spinner["y"] - cam_y + oy
        if -cross_spinner["len"] - 30 <= cy_s <= H + cross_spinner["len"] + 30:
            for blade_off in (0.0, math.pi * 0.5):
                ang = cross_spinner["ang"] + blade_off
                ca, sa = math.cos(ang), math.sin(ang)
                x1 = cross_spinner["x"] - ca * cross_spinner["len"] + ox
                y1 = cy_s - sa * cross_spinner["len"]
                x2 = cross_spinner["x"] + ca * cross_spinner["len"] + ox
                y2 = cy_s + sa * cross_spinner["len"]
                md.line((x1, y1, x2, y2), fill=pal["secondary"], width=max(3, int(12 * s)))
                gd.line(
                    (x1 * gx_scale, y1 * gy_scale, x2 * gx_scale, y2 * gy_scale),
                    fill=pal["secondary"],
                    width=max(1, int(12 * s * gx_scale)),
                )

        for dx1, dy1, dx2, dy2 in stage4_deflectors:
            sy1, sy2 = dy1 - cam_y + oy, dy2 - cam_y + oy
            if max(sy1, sy2) >= -20 and min(sy1, sy2) <= H + 20:
                md.line(
                    (dx1 + ox, sy1, dx2 + ox, sy2), fill=pal["primary"], width=max(2, int(9 * s))
                )

        osc = 0.5 + 0.5 * math.sin(t_frame * 2.4 + door_phase)
        wide_open = 1.0 if (not finale_triggered and t_frame >= duration_s * 0.72) else 0.0
        half_gap = (marble_r * 1.45) + max(osc, wide_open) * (120.0 * s)
        dy_outer = door_y - 38.0 * s - cam_y + oy
        dy_inner = door_y + 18.0 * s - cam_y + oy
        if -50 * s <= dy_inner and dy_outer <= H + 50 * s:
            lj_x = cx - half_gap + ox
            rj_x = cx + half_gap + ox
            md.line(
                (track_l + ox, dy_outer, lj_x, dy_inner),
                fill=(255, 114, 92),
                width=max(4, int(16 * s)),
            )
            md.line(
                (rj_x, dy_inner, track_r + ox, dy_outer),
                fill=(255, 114, 92),
                width=max(4, int(16 * s)),
            )
            gd.line(
                (
                    (track_l + ox) * gx_scale,
                    dy_outer * gy_scale,
                    lj_x * gx_scale,
                    dy_inner * gy_scale,
                ),
                fill=(255, 114, 92),
                width=max(1, int(16 * s * gx_scale)),
            )
            gd.line(
                (
                    rj_x * gx_scale,
                    dy_inner * gy_scale,
                    (track_r + ox) * gx_scale,
                    dy_outer * gy_scale,
                ),
                fill=(255, 114, 92),
                width=max(1, int(16 * s * gx_scale)),
            )

        # Stage 5 funnel & Checkered Finish Line
        for fx1, fy1, fx2, fy2 in funnel_rails:
            sy1, sy2 = fy1 - cam_y + oy, fy2 - cam_y + oy
            if max(sy1, sy2) >= -20 and min(sy1, sy2) <= H + 20:
                md.line(
                    (fx1 + ox, sy1, fx2 + ox, sy2), fill=pal["accent"], width=max(3, int(11 * s))
                )
                gd.line(
                    ((fx1 + ox) * gx_scale, sy1 * gy_scale, (fx2 + ox) * gx_scale, sy2 * gy_scale),
                    fill=pal["accent"],
                    width=max(1, int(11 * s * gx_scale)),
                )

        fy_s = finish_y - cam_y + oy
        if -40 * s <= fy_s <= H + 40 * s:
            fin_x0 = cx - 125 * s + ox
            fin_x1 = cx + 125 * s + ox
            sq = max(6.0, 18.0 * s)
            n_sq = max(4, int((fin_x1 - fin_x0) / sq))
            sq_w = (fin_x1 - fin_x0) / n_sq
            for r_chk in range(2):
                for c_chk in range(n_sq):
                    col_chk = (250, 250, 255) if (r_chk + c_chk) % 2 == 0 else (20, 24, 38)
                    md.rectangle(
                        (
                            fin_x0 + c_chk * sq_w,
                            fy_s + r_chk * sq,
                            fin_x0 + (c_chk + 1) * sq_w,
                            fy_s + (r_chk + 1) * sq,
                        ),
                        fill=col_chk,
                    )
            md.rectangle(
                (fin_x0 - 2, fy_s - 2, fin_x1 + 2, fy_s + sq * 2 + 2),
                outline=(255, 214, 72),
                width=max(2, int(3 * s)),
            )

        # Trails + Shockwaves + Particles (offset by cam_y)
        for m in marbles:
            n_tr = len(m.trail)
            for idx_t, (tx, ty) in enumerate(m.trail):
                frac = (idx_t + 1) / max(1, n_tr)
                tr_r = m.r * (0.25 + 0.55 * frac)
                md.ellipse(
                    (
                        tx - tr_r + ox,
                        ty - cam_y - tr_r + oy,
                        tx + tr_r + ox,
                        ty - cam_y + tr_r + oy,
                    ),
                    fill=_blend_rgb(pal["bg_edge"], m.color, frac * 0.6),
                )

        for sw in shockwaves:
            alpha = sw.life / max(1e-4, sw.max_life)
            scol = _blend_rgb(pal["bg_edge"], sw.color, alpha)
            sy_sw = sw.y - cam_y + oy
            md.ellipse(
                (sw.x - sw.r + ox, sy_sw - sw.r, sw.x + sw.r + ox, sy_sw + sw.r),
                outline=scol,
                width=max(1, int(5 * s)),
            )

        for pt in particles:
            frac = pt.life / max(1e-4, pt.max_life)
            pcol = _blend_rgb(pal["bg_edge"], pt.color, frac)
            pr = max(1.0, pt.size * frac)
            py_pt = pt.y - cam_y + oy
            md.ellipse((pt.x - pr + ox, py_pt - pr, pt.x + pr + ox, py_pt + pr), fill=pcol)
            gd.ellipse(
                (
                    (pt.x - pr + ox) * gx_scale,
                    py_pt * gy_scale - pr * gy_scale,
                    (pt.x + pr + ox) * gx_scale,
                    py_pt * gy_scale + pr * gy_scale,
                ),
                fill=pcol,
            )

        # Composite neon glow before pasting crisp glossy RGBA marbles
        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)

        for m in marbles:
            spr = marble_sprites[m.num]
            sx_paste = int(round(m.x - spr.width * 0.5 + ox))
            sy_paste = int(round((m.y - cam_y) - spr.height * 0.5 + oy))
            if -spr.height <= sy_paste <= H + spr.height:
                final_img.paste(spr, (sx_paste, sy_paste), spr)

        # Winner crown above winning marble
        hd = ImageDraw.Draw(final_img)
        if winner_marble is not None:
            wx = winner_marble.x + ox
            wy = (winner_marble.y - cam_y) - winner_marble.r - 18 * s + oy
            cw = 20 * s
            ch = 16 * s
            crown_pts = [
                (wx - cw, wy + ch * 0.5),
                (wx - cw * 1.1, wy - ch * 0.4),
                (wx - cw * 0.45, wy + ch * 0.1),
                (wx, wy - ch * 0.75),
                (wx + cw * 0.45, wy + ch * 0.1),
                (wx + cw * 1.1, wy - ch * 0.4),
                (wx + cw, wy + ch * 0.5),
            ]
            hd.polygon(crown_pts, fill=(255, 214, 72), outline=(255, 255, 255))

        # Photo-Finish Flash (0.8s burst when leader crosses Finish Line)
        if photo_flash > 0.05:
            flash_tint = Image.new("RGB", (W, H), (255, 248, 220))
            final_img = Image.blend(final_img, flash_tint, min(0.38, photo_flash * 0.38))
            hd = ImageDraw.Draw(final_img)
            pf_txt = "PHOTO FINISH!"
            pf_w = _text_w(finale_font, pf_txt)
            hd.rounded_rectangle(
                ((W - pf_w) * 0.5 - 24 * s, H * 0.24, (W + pf_w) * 0.5 + 24 * s, H * 0.24 + 58 * s),
                radius=max(6, int(14 * s)),
                fill=(14, 18, 32),
                outline=(255, 224, 96),
                width=max(2, int(4 * s)),
            )
            hd.text(
                ((W - pf_w) * 0.5, H * 0.24 + 10 * s), pf_txt, font=finale_font, fill=(255, 224, 96)
            )

        _draw_popups(hd, popups, badge_font, ox, oy, cam_y=cam_y)

        # Clean top HUD header zone so scrolled obstacles never bleed behind hook or rank pills
        final_img.paste(hud_bg_crop, (0, 0))
        hd = ImageDraw.Draw(final_img)
        hd.line((0, hud_h - 1, W, hud_h - 1), fill=pal["grid"], width=max(1, int(2 * s)))
        _draw_hook_text(hd, W, H, s, hook_text, hud_font, language)

        # Live Top HUD Pills: 1ST · 2ND · 3RD leading marble badges
        pill_y = int(H * 0.112)
        pill_h = max(22, int(40 * s))
        gap_p = 14 * s
        pill_w = min(260 * s, (W - 72 * s - gap_p * 2) / 3.0)
        total_pills_w = pill_w * 3 + gap_p * 2
        px_start = (W - total_pills_w) * 0.5
        rank_lbls = ("1ST", "2ND", "3RD")
        for r_idx in range(3):
            rm = ranked[r_idx]
            px0 = px_start + r_idx * (pill_w + gap_p)
            px1 = px0 + pill_w
            hd.rounded_rectangle(
                (px0, pill_y, px1, pill_y + pill_h),
                radius=max(6, int(18 * s)),
                fill=(14, 18, 32),
                outline=rm.color,
                width=max(1, int(2.5 * s)),
            )
            dot_r = max(5.0, 9.5 * s)
            dx_c = px0 + 18 * s
            dy_c = pill_y + pill_h * 0.5
            hd.ellipse((dx_c - dot_r, dy_c - dot_r, dx_c + dot_r, dy_c + dot_r), fill=rm.color)
            badge_txt = f"{rank_lbls[r_idx]} #{rm.num}"
            bbox_b = hd.textbbox((0, 0), badge_txt, font=badge_font)
            bh = bbox_b[3] - bbox_b[1]
            hd.text(
                (dx_c + dot_r + 8 * s, dy_c - bh * 0.5 - bbox_b[1]),
                badge_txt,
                font=badge_font,
                fill=(248, 250, 255),
            )

        if finale_triggered and winner_marble is not None:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                f"#{winner_marble.num} {winner_marble.name} WINS!",
                f"PHOTO FINISH · {bounces} IMPACTS",
                winner_marble.color,
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles)
                + len(shockwaves) * 25
                + (150 if finale_triggered else 0)
                + bounces * 0.03
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    win_str = (
        f"#{winner_marble.num} {winner_marble.name}"
        if winner_marble is not None
        else f"#{ranked[0].num} {ranked[0].name}"
    )
    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": 5 if finale_triggered else 4,
        "winner": win_str,
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


def render_arcade_frames(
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
    """Render Family 4 Arcade & Competition 2D ASMR modes (`territory_war` / `marble_race`)."""
    mode = str(getattr(config, "mode", "territory_war") or "territory_war").strip().lower()
    if mode == "marble_race":
        return _render_marble_race(
            config=config,
            pal=pal,
            W=W,
            H=H,
            fps=fps,
            total_frames=total_frames,
            fonts=fonts,
            bg_img=bg_img,
            write_frame_cb=write_frame_cb,
        )
    return _render_territory_war(
        config=config,
        pal=pal,
        W=W,
        H=H,
        fps=fps,
        total_frames=total_frames,
        fonts=fonts,
        bg_img=bg_img,
        write_frame_cb=write_frame_cb,
    )
