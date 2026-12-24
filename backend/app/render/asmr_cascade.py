"""Family 3 Cascade & Symphony 2D ASMR engine (Galton, Gravity Sand, Domino, Xylophone)."""

from __future__ import annotations

import colorsys
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from app.render.asmr_audio import AudioEvent
from app.render.templates import FONT_DIR, resolve_font_for_language

CASCADE_MODES: tuple[str, ...] = (
    "galton_board",
    "gravity_sand",
    "domino_spiral",
    "xylophone_bounce",
)

_HOOK_DEFAULTS: dict[str, dict[str, str]] = {
    "galton_board": {
        "en": "1024 Beads Drop · Watch the Bell Curve Form",
        "ja": "1024個の玉が織りなす正規分布ベルカーブ",
        "vi": "Thả 1024 bi Galton · Chờ đường cong chuẩn",
    },
    "gravity_sand": {
        "en": "8-Layer Neon Crystal Sand · Wait for Full Crest",
        "ja": "8層のネオン砂アート · 満杯の瞬間",
        "vi": "Cát Neon 8 tầng sắc màu · Chờ chạm tia Laser",
    },
    "domino_spiral": {
        "en": "180 Neon Dominos · Wait for Core Ignition",
        "ja": "180枚のネオンドミノ · コア点火の瞬間",
        "vi": "180 Domino xoắn ốc · Chờ kích nổ lõi năng lượng",
    },
    "xylophone_bounce": {
        "en": "Perfect Pitch Xylophone · Wait for Finale Gong",
        "ja": "完璧な音階の鉄琴バウンス · フィナーレゴング",
        "vi": "Bóng nảy Xylophone chuẩn nhịp · Chờ cồng kết màn",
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
class _Shockwave:
    x: float
    y: float
    r: float
    max_r: float
    life: float
    max_life: float
    color: tuple[int, int, int]


def _blend_rgb(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    t_c = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t_c),
        int(c1[1] + (c2[1] - c1[1]) * t_c),
        int(c1[2] + (c2[2] - c1[2]) * t_c),
    )


def _hsv_rgb(h: float, s: float = 0.88, v: float = 1.0) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (int(r * 255), int(g * 255), int(b * 255))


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


def _draw_hook_and_pill(
    hd: ImageDraw.ImageDraw,
    W: int,
    H: int,
    s: float,
    hook_text: str,
    stat_txt: str,
    accent: tuple[int, int, int],
    hud_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    sub_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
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

    sw_len = _text_w(sub_font, stat_txt)
    pad_x, pad_y = 24 * s, 9 * s
    px0 = max(14 * s, (W - sw_len) * 0.5 - pad_x)
    px1 = min(W - 14 * s, (W + sw_len) * 0.5 + pad_x)
    py0 = H * 0.110
    py1 = py0 + 34 * s + pad_y * 2
    hd.rounded_rectangle(
        (px0, py0, px1, py1),
        radius=max(6, int(20 * s)),
        fill=(14, 18, 32),
        outline=accent,
        width=max(1, int(2.5 * s)),
    )
    bbox_s = hd.textbbox((0, 0), stat_txt, font=sub_font)
    sh = bbox_s[3] - bbox_s[1]
    cy_p = (py0 + py1) * 0.5
    hd.text(
        ((W - sw_len) * 0.5, cy_p - sh * 0.5 - bbox_s[1]),
        stat_txt,
        font=sub_font,
        fill=accent,
    )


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
    y0 = h_img * 0.785
    y1 = y0 + box_h

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(8, int(22 * s)),
        fill=(12, 16, 28),
        outline=accent,
        width=max(2, int(4.5 * s)),
    )
    draw.text(((w_img - hw) * 0.5, y0 + 20 * s), headline, font=big_font, fill=(255, 255, 255))
    draw.text(((w_img - sw) * 0.5, y0 + 72 * s), subline, font=small_font, fill=accent)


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
    if len(particles) > 650:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(speed_range[0], speed_range[1]) * speed_scale
        life = rng.uniform(0.24, 0.65)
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


def _update_fx(
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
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
            sw.r = (18.0 * s) + (sw.max_r - 18.0 * s) * (1.0 - (1.0 - prog) ** 2)
            alive_sw.append(sw)
        shockwaves[:] = alive_sw


def _draw_fx(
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
    if white_core and rad >= 3.2 * s:
        cr = rad * 0.45
        md.ellipse(
            (x0 - cr, y0 - cr, x0 + cr, y0 + cr), fill=_blend_rgb(col, (255, 255, 255), 0.75)
        )
    gr = max(1.5, rad * gx_scale * 1.45)
    gd.ellipse(
        (x0 * gx_scale - gr, y0 * gy_scale - gr, x0 * gx_scale + gr, y0 * gy_scale + gr), fill=col
    )


def _build_ball_sprites(
    colors: list[tuple[int, int, int]],
    core_radius_px: float,
) -> list[np.ndarray]:
    r_core = max(2.2, float(core_radius_px))
    half = max(5, int(math.ceil(r_core * 2.1)))
    size = half * 2 + 1
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - half) ** 2 + (yy - half) ** 2)
    glow = np.clip(1.0 - (dist / (half + 0.5)), 0.0, 1.0) ** 2.2 * 0.55
    core = np.clip((r_core - dist + 0.8) / 1.4, 0.0, 1.0)
    spec = np.clip((r_core * 0.45 - dist + 0.6) / 1.2, 0.0, 1.0) * 0.78
    white = np.array([255.0, 255.0, 255.0], dtype=np.float32)
    sprites: list[np.ndarray] = []
    for col in colors:
        c = np.array(col, dtype=np.float32)
        rgb = (
            c[None, None, :] * np.maximum(glow, core)[:, :, None]
            + white[None, None, :] * spec[:, :, None]
        )
        sprites.append(np.clip(rgb, 0, 255).astype(np.uint8))
    return sprites


def _blit_sprites_max(
    canvas: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    cidxs: np.ndarray,
    sprites: list[np.ndarray],
) -> None:
    h_img, w_img, _ = canvas.shape
    s_size = sprites[0].shape[0]
    half = s_size // 2
    n_spr = len(sprites)
    ixs = np.rint(xs).astype(np.int32)
    iys = np.rint(ys).astype(np.int32)
    for k in range(len(ixs)):
        cx_i = int(ixs[k])
        cy_i = int(iys[k])
        x0, y0 = cx_i - half, cy_i - half
        x1, y1 = x0 + s_size, y0 + s_size
        if x1 <= 0 or y1 <= 0 or x0 >= w_img or y0 >= h_img:
            continue
        sx0, sy0 = max(0, -x0), max(0, -y0)
        sx1, sy1 = s_size - max(0, x1 - w_img), s_size - max(0, y1 - h_img)
        dx0, dy0 = max(0, x0), max(0, y0)
        dx1, dy1 = min(w_img, x1), min(h_img, y1)
        spr = sprites[int(cidxs[k]) % n_spr][sy0:sy1, sx0:sx1]
        region = canvas[dy0:dy1, dx0:dx1]
        np.maximum(region, spr, out=region)


# ---------------------------------------------------------------------------
# Mode 1: Galton Board (1024 Beads, 12 Peg Rows, 13 Bins, Bell Curve Overlay)
# ---------------------------------------------------------------------------


def _render_galton_board(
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
    seed = int(getattr(config, "seed", 42) or 42)
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "galton_board"
    ].get(lang_key, _HOOK_DEFAULTS["galton_board"]["en"])
    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )

    cx = W * 0.5
    n_beads = 1024
    n_rows = 12
    n_bins = 13
    dx_peg = 66.0 * s
    peg_y0 = H * 0.265
    peg_y1 = H * 0.565
    dy_peg = (peg_y1 - peg_y0) / float(n_rows - 1)
    peg_r = 9.0 * s
    bead_r = 6.2 * s

    bin_w = dx_peg
    bins_l = cx - (n_bins * bin_w) * 0.5
    bins_r = cx + (n_bins * bin_w) * 0.5
    bin_top_y = H * 0.605
    bin_bot_y = H * 0.865
    bin_h = bin_bot_y - bin_top_y

    # Precompute peg coordinates and binomial Gaussian curve weights
    row_ys = np.array([peg_y0 + r * dy_peg for r in range(n_rows)], dtype=np.float32)
    row_x0s = np.array([cx - r * dx_peg * 0.5 for r in range(n_rows)], dtype=np.float32)
    peg_coords: list[tuple[int, int, float, float]] = []
    peg_flash = np.zeros((n_rows, n_rows), dtype=np.float32)
    for r in range(n_rows):
        for c in range(r + 1):
            peg_coords.append((r, c, float(row_x0s[r] + c * dx_peg), float(row_ys[r])))

    binom_probs = np.array(
        [math.comb(n_rows, k) * (0.5**n_rows) for k in range(n_bins)], dtype=np.float32
    )
    max_binom_count = max(1.0, n_beads * float(np.max(binom_probs)))
    bin_counts = np.zeros((n_bins,), dtype=np.int32)
    bin_flash = np.zeros((n_bins,), dtype=np.float32)

    palette_cols: list[tuple[int, int, int]] = list(
        pal.get("ring_colors") or [_hsv_rgb(i / 8.0) for i in range(8)]
    )
    sprites = _build_ball_sprites(palette_cols, bead_r)

    # Bead state arrays: 0=queued, 1=falling, 2=binned
    pos = np.zeros((n_beads, 2), dtype=np.float32)
    vel = np.zeros((n_beads, 2), dtype=np.float32)
    state = np.zeros((n_beads,), dtype=np.int8)
    cidx = np.arange(n_beads, dtype=np.int32) % len(palette_cols)
    last_row_hit = np.full((n_beads,), -1, dtype=np.int32)

    glow_w, glow_h = max(64, W // 5), max(64, H // 5)
    gx_scale, gy_scale = glow_w / float(W), glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    note_cursor = 0
    last_audio_t = -1.0
    spawned = 0
    binned_total = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    act3_t = duration_s * 0.82
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))
    speed_mult = max(1.0, 20.0 / duration_s)
    substeps = 6 if duration_s < 8.0 else 4
    dt_sub = dt_frame / float(substeps)
    gravity = 1280.0 * s * min(4.2, speed_mult * 1.15)
    spawn_end_t = duration_s * 0.62

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84
        peg_flash *= 0.82
        bin_flash *= 0.86

        # Determine how many beads should be spawned by this frame
        target_spawn = (
            n_beads
            if t_frame >= spawn_end_t
            else min(
                n_beads, int(math.ceil((t_frame + dt_frame) / max(0.2, spawn_end_t) * n_beads))
            )
        )
        new_cnt = max(0, target_spawn - spawned)
        if new_cnt > 0:
            s_end = spawned + new_cnt
            pos[spawned:s_end, 0] = cx + np_rng.uniform(-7.0 * s, 7.0 * s, size=new_cnt).astype(
                np.float32
            )
            pos[spawned:s_end, 1] = H * 0.215
            vel[spawned:s_end, 0] = np_rng.uniform(-22.0 * s, 22.0 * s, size=new_cnt).astype(
                np.float32
            )
            vel[spawned:s_end, 1] = 140.0 * s * min(2.6, speed_mult)
            state[spawned:s_end] = 1
            spawned = s_end

        if not finale_triggered and (binned_total >= n_beads or t_frame >= act3_t):
            finale_triggered = True
            finale_t_start = t_frame
            # Settle any stragglers into bins cleanly at finale
            strag = np.flatnonzero(state != 2)
            if len(strag) > 0:
                b_idxs = np.clip(((pos[strag, 0] - bins_l) / bin_w).astype(np.int32), 0, n_bins - 1)
                for bi in b_idxs:
                    bin_counts[int(bi)] += 1
                state[strag] = 2
                binned_total = n_beads
            shake_mag = 12.0 * s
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
            peak_bin = int(np.argmax(bin_counts))
            peak_x = bins_l + (peak_bin + 0.5) * bin_w
            _add_sparks(
                particles, peak_x, bin_top_y + 40 * s, pal["accent"], rng, 110, s, (140.0, 620.0)
            )
            for sw_i in range(3):
                shockwaves.append(
                    _Shockwave(
                        x=peak_x,
                        y=bin_top_y + 35 * s,
                        r=(20.0 + sw_i * 35.0) * s,
                        max_r=(400.0 + sw_i * 110.0) * s,
                        life=0.65 + sw_i * 0.12,
                        max_life=0.65 + sw_i * 0.12,
                        color=palette_cols[sw_i % len(palette_cols)],
                    )
                )

        # Vectorized falling & O(N) nearest-peg collision
        min_d = peg_r + bead_r
        min_d2 = min_d * min_d
        for _sub in range(substeps):
            t_sub = t_frame + _sub * dt_sub
            active = np.flatnonzero(state == 1)
            if len(active) == 0:
                break

            vel[active, 1] += gravity * dt_sub
            if t_sub >= duration_s * 0.74:
                vel[active, 1] = np.maximum(vel[active, 1], 720.0 * s)
            pos[active] += vel[active] * dt_sub

            # Side funnel walls
            out_l = pos[active, 0] < bins_l + bead_r
            out_r = pos[active, 0] > bins_r - bead_r
            if np.any(out_l):
                il = active[out_l]
                pos[il, 0] = bins_l + bead_r
                vel[il, 0] = np.abs(vel[il, 0]) * 0.7
            if np.any(out_r):
                ir = active[out_r]
                pos[ir, 0] = bins_r - bead_r
                vel[ir, 0] = -np.abs(vel[ir, 0]) * 0.7

            # Nearest peg row check
            py_rel = pos[active, 1] - peg_y0
            cand_r = np.rint(py_rel / dy_peg).astype(np.int32)
            in_grid = (cand_r >= 0) & (cand_r < n_rows)
            if np.any(in_grid):
                gi = active[in_grid]
                gr = cand_r[in_grid]
                gc = np.clip(
                    np.rint((pos[gi, 0] - row_x0s[gr]) / dx_peg).astype(np.int32),
                    0,
                    gr,
                )
                px = row_x0s[gr] + gc * dx_peg
                py = row_ys[gr]
                dx = pos[gi, 0] - px
                dy = pos[gi, 1] - py
                d2 = dx * dx + dy * dy
                hit_m = (d2 > 1e-4) & (d2 < min_d2) & (last_row_hit[gi] != gr)
                if np.any(hit_m):
                    hi = gi[hit_m]
                    hr = gr[hit_m]
                    hc = gc[hit_m]
                    hdx = dx[hit_m]
                    hdy = dy[hit_m]
                    dist = np.sqrt(d2[hit_m])
                    nx = hdx / dist
                    ny = hdy / dist
                    pos[hi, 0] = px[hit_m] + nx * min_d
                    pos[hi, 1] = py[hit_m] + ny * min_d
                    # Crisp Galton deflection left or right with slight stochastic jitter
                    signs = np_rng.choice(np.array([-1.0, 1.0], dtype=np.float32), size=len(hi))
                    vel[hi, 0] = signs * np_rng.uniform(75.0 * s, 145.0 * s, size=len(hi)).astype(
                        np.float32
                    )
                    vel[hi, 1] = np.maximum(60.0 * s, vel[hi, 1] * 0.45)
                    last_row_hit[hi] = hr
                    peg_flash[hr, hc] = 1.0
                    bounces += int(len(hi))
                    if t_sub - last_audio_t >= 0.048:
                        last_audio_t = t_sub
                        note_cursor += 1
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=float(pos[hi[0], 0]) / max(1, W),
                                intensity=0.68,
                                is_chord=False,
                                event_type="hit",
                                foley="wood_tock",
                            )
                        )

            # Check bin entry
            entered = pos[active, 1] >= bin_top_y
            if np.any(entered):
                ei = active[entered]
                b_idx = np.clip(((pos[ei, 0] - bins_l) / bin_w).astype(np.int32), 0, n_bins - 1)
                for bi in b_idx:
                    b_i = int(bi)
                    bin_counts[b_i] += 1
                    bin_flash[b_i] = 1.0
                state[ei] = 2
                binned_total += int(len(ei))
                bounces += int(len(ei))
                if t_sub - last_audio_t >= 0.045:
                    last_audio_t = t_sub
                    note_cursor += 1
                    events.append(
                        AudioEvent(
                            time_s=t_sub,
                            note_idx=note_cursor,
                            x_norm=float(pos[ei[0], 0]) / max(1, W),
                            intensity=0.78,
                            is_chord=False,
                            event_type="hit",
                            foley="glass_clink",
                        )
                    )

        _update_fx(particles, shockwaves, dt_frame, s, gravity_scale=280.0 * s)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_arr = np.asarray(bg_img, dtype=np.uint8).copy()
        falling = np.flatnonzero(state == 1)
        if len(falling) > 0:
            _blit_sprites_max(
                main_arr,
                pos[falling, 0] + ox,
                pos[falling, 1] + oy,
                cidx[falling],
                sprites,
            )

        main_img = Image.fromarray(main_arr, mode="RGB")
        glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Top funnel guide lines
        md.line(
            (cx - 110 * s + ox, H * 0.185 + oy, cx - 22 * s + ox, H * 0.235 + oy),
            fill=pal["primary"],
            width=max(2, int(5 * s)),
        )
        md.line(
            (cx + 110 * s + ox, H * 0.185 + oy, cx + 22 * s + ox, H * 0.235 + oy),
            fill=pal["primary"],
            width=max(2, int(5 * s)),
        )

        # Pegs
        for r, c, px, py in peg_coords:
            fl = float(peg_flash[r, c])
            base_c = palette_cols[r % len(palette_cols)]
            pcol = _blend_rgb(base_c, (255, 255, 255), fl * 0.85)
            pr = peg_r * (1.0 + 0.28 * fl)
            _draw_neon_circle(
                md, gd, px, py, pr, pcol, ox, oy, gx_scale, gy_scale, s, white_core=fl > 0.2
            )

        # 13 Vertical Glass Bins + fill bars
        md.rounded_rectangle(
            (bins_l + ox - 3, bin_top_y + oy - 3, bins_r + ox + 3, bin_bot_y + oy + 3),
            radius=max(4, int(10 * s)),
            outline=pal["primary"],
            width=max(2, int(4 * s)),
        )
        for bi in range(n_bins):
            bx0 = bins_l + bi * bin_w + 3 * s + ox
            bx1 = bins_l + (bi + 1) * bin_w - 3 * s + ox
            fill_frac = min(1.0, float(bin_counts[bi]) / (max_binom_count * 1.05))
            if fill_frac > 0.005:
                fh = max(2.0, fill_frac * (bin_h - 8 * s))
                by_bot = bin_bot_y + oy - 2
                by_top = min(by_bot, bin_bot_y - fh + oy)
                bcol = _blend_rgb(
                    palette_cols[bi % len(palette_cols)],
                    (255, 255, 255),
                    float(bin_flash[bi]) * 0.55,
                )
                md.rectangle((bx0, by_top, bx1, by_bot), fill=bcol)
                gd.rectangle(
                    (
                        bx0 * gx_scale,
                        by_top * gy_scale,
                        bx1 * gx_scale,
                        by_bot * gy_scale,
                    ),
                    fill=bcol,
                )
            if bi > 0:
                dx_div = bins_l + bi * bin_w + ox
                md.line(
                    (dx_div, bin_top_y + oy, dx_div, bin_bot_y + oy),
                    fill=(70, 92, 130),
                    width=max(1, int(2 * s)),
                )

        # Live Theoretical Gaussian Bell Curve Overlay
        curve_pts: list[tuple[float, float]] = []
        for bi in range(n_bins):
            bx_c = bins_l + (bi + 0.5) * bin_w + ox
            theo_h = (float(binom_probs[bi]) / float(np.max(binom_probs))) * (bin_h - 14 * s)
            curve_pts.append((bx_c, bin_bot_y - theo_h + oy))
        md.line(curve_pts, fill=(255, 255, 255), width=max(2, int(4 * s)))
        gd.line(
            [(px * gx_scale, py * gy_scale) for px, py in curve_pts],
            fill=pal["accent"],
            width=max(1, int(6 * s * gx_scale)),
        )

        # Act 3 Peak Laser Resonance Sweep
        if finale_triggered:
            prog = min(1.0, (t_frame - finale_t_start) / max(0.35, duration_s - finale_t_start))
            sweep_x = bins_l + (bins_r - bins_l) * (0.5 + 0.5 * math.sin(prog * math.pi * 2.0)) + ox
            md.line(
                (sweep_x, bin_top_y - 30 * s + oy, sweep_x, bin_bot_y + oy),
                fill=(255, 232, 120),
                width=max(3, int(9 * s)),
            )
            gd.line(
                (
                    sweep_x * gx_scale,
                    (bin_top_y - 30 * s + oy) * gy_scale,
                    sweep_x * gx_scale,
                    (bin_bot_y + oy) * gy_scale,
                ),
                fill=(255, 232, 120),
                width=max(2, int(14 * s * gx_scale)),
            )

        _draw_fx(md, gd, pal, particles, shockwaves, ox, oy, gx_scale, gy_scale, s)

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)
        hd = ImageDraw.Draw(final_img)

        _draw_hook_and_pill(
            hd,
            W,
            H,
            s,
            hook_text,
            f"BEADS {binned_total} / {n_beads}   ·   PEAK {int(np.max(bin_counts))}",
            pal["primary"],
            hud_font,
            sub_font,
            language,
        )
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                "BELL CURVE COMPLETE!",
                f"{n_beads} BEADS · GAUSSIAN PEAK {int(np.max(bin_counts))}",
                pal["accent"],
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles)
                + len(shockwaves) * 20
                + (150 if finale_triggered else 0)
                + binned_total * 0.05
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": n_bins,
        "winner": "1024 BEADS",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 2: Gravity Sand (Pure NumPy 2D Cellular Grid, 8 Layers, Spinning Disc)
# ---------------------------------------------------------------------------


def _render_gravity_sand(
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
    seed = int(getattr(config, "seed", 42) or 42)
    rng = random.Random(seed)
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "gravity_sand"
    ].get(lang_key, _HOOK_DEFAULTS["gravity_sand"]["en"])
    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )

    # Pure NumPy 2D cellular grid (144x256)
    gw, gh = 144, 256
    grid = np.zeros((gh, gw), dtype=np.uint8)
    vx_l, vx_r = 24, 120
    vy_top = 56
    vy_bot = 212
    sensor_y = 128

    # Build static vessel walls (250) and V-baffles (250)
    grid[vy_top : vy_bot + 2, vx_l] = 250
    grid[vy_top : vy_bot + 2, vx_r] = 250
    grid[vy_bot : vy_bot + 2, vx_l : vx_r + 1] = 250
    for dx in range(20):
        by = 146 + int(dx * 0.58)
        grid[by : by + 2, vx_l + 2 + dx] = 250
        grid[by : by + 2, vx_r - 2 - dx] = 250

    # Sim view cropped strictly to vessel interior+walls for 2.5x faster NumPy steps
    sim = grid[vy_top : vy_bot + 2, vx_l : vx_r + 1]
    box_w_px = max(16, int(round(((vx_r - vx_l + 1) / float(gw)) * W)))
    box_h_px = max(16, int(round(((vy_bot + 2 - vy_top) / float(gh)) * H)))
    box_x_px = int(round((vx_l / float(gw)) * W))
    box_y_px = int(round((vy_top / float(gh)) * H))

    # 8 vivid neon-pastel color layers + wall/disc LUT (plus soft 0.22x bloom LUT)
    layer_colors: list[tuple[int, int, int]] = [
        (72, 240, 255),  # 1 Electric Cyan
        (96, 252, 188),  # 2 Mint Emerald
        (255, 224, 92),  # 3 Lemon Gold
        (255, 146, 112),  # 4 Peach Coral
        (255, 138, 206),  # 5 Sakura Pink
        (192, 138, 255),  # 6 Lavender Violet
        (116, 184, 255),  # 7 Sky Periwinkle
        (220, 250, 255),  # 8 Pearl White-Cyan
    ]
    lut = np.zeros((256, 3), dtype=np.uint8)
    for idx_c, col in enumerate(layer_colors, start=1):
        lut[idx_c] = col
    lut[250] = pal["primary"]
    lut[251] = pal["accent"]
    glow_lut = (lut.astype(np.float32) * 0.24).astype(np.uint8)

    # Precompute spinning disc coordinates ONLY on local 30x30 window around (72, 94)
    disc_cx, disc_cy = 72, 94
    disc_r = 12.0
    d_pad = 14
    dy0, dy1 = disc_cy - d_pad, disc_cy + d_pad + 1
    dx0, dx1 = disc_cx - d_pad, disc_cx + d_pad + 1
    yy_l, xx_l = np.mgrid[dy0:dy1, dx0:dx1].astype(np.float32)
    ddx_l = xx_l - disc_cx
    ddy_l = yy_l - disc_cy
    ddist_l = np.hypot(ddx_l, ddy_l)
    dang_l = np.arctan2(ddy_l, ddx_l)
    disc_hub_l = ddist_l <= 4.2
    disc_win = grid[dy0:dy1, dx0:dx1]

    glow_w, glow_h = max(64, W // 5), max(64, H // 5)
    gx_scale, gy_scale = glow_w / float(W), glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    note_cursor = 0
    last_audio_t = -1.0
    total_grains = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    act3_t = duration_s * 0.82
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))
    # Target ~6200 grains by act3_t so sand pyramid crest climbs cleanly to sensor_y=128
    target_grains = 6200
    grains_per_sec = target_grains / max(0.8, act3_t)
    pour_accum = 0.0
    sim_steps = 5 if duration_s < 8.0 else 2

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84

        # Update spinning disc paddles (val=251) inside 29x29 local window
        disc_win[disc_win == 251] = 0
        spin_ang = t_frame * 2.2
        rel_ang = (dang_l - spin_ang) % (math.pi * 0.5)
        blade_mask = disc_hub_l | (
            (ddist_l <= disc_r) & ((rel_ang < 0.24) | (rel_ang > math.pi * 0.5 - 0.24))
        )
        overlap = blade_mask & (disc_win >= 1) & (disc_win <= 8)
        if np.any(overlap):
            oy_i, ox_i = np.nonzero(overlap)
            for py_c, px_c in zip(oy_i, ox_i, strict=False):
                nx_c = min(disc_win.shape[1] - 1, max(0, int(px_c + (1 if px_c >= d_pad else -1))))
                ny_c = max(0, int(py_c - 1))
                if disc_win[ny_c, nx_c] == 0:
                    disc_win[ny_c, nx_c] = disc_win[py_c, px_c]
                    disc_win[py_c, px_c] = 0
        disc_win[blade_mask & (disc_win == 0)] = 251

        # Oscillating top funnel nozzle pouring 8 cycling neon-pastel layers
        noz_x = int(round(72 + math.sin(t_frame * 1.9) * 24))
        if not finale_triggered:
            layer_id = min(8, 1 + int((t_frame / max(0.5, act3_t)) * 8.0))
            pour_accum += grains_per_sec * dt_frame
            to_pour = int(pour_accum)
            pour_accum -= to_pour
            placed = 0
            for offset_y in range(0, 6):
                for offset_x in (-2, -1, 0, 1, 2, -3, 3, -4, 4):
                    if placed >= to_pour:
                        break
                    px_p = min(vx_r - 2, max(vx_l + 2, noz_x + offset_x))
                    py_p = vy_top + 1 + offset_y
                    if grid[py_p, px_p] == 0:
                        grid[py_p, px_p] = layer_id
                        placed += 1
                        total_grains += 1
            if placed > 0:
                bounces += placed
                if t_frame - last_audio_t >= 0.11:
                    last_audio_t = t_frame
                    note_cursor += 1
                    events.append(
                        AudioEvent(
                            time_s=t_frame,
                            note_idx=note_cursor,
                            x_norm=noz_x / float(gw),
                            intensity=0.62,
                            is_chord=False,
                            event_type="hit",
                            foley="sand_crackle",
                        )
                    )

        # Pure NumPy vectorized falling sand steps on cropped sim view
        for sub_i in range(sim_steps):
            sand = (sim[:-1, :] >= 1) & (sim[:-1, :] <= 8)
            down_m = sand & (sim[1:, :] == 0)
            if np.any(down_m):
                sim[1:, :][down_m] = sim[:-1, :][down_m]
                sim[:-1, :][down_m] = 0

            if sub_i % 2 == 0:
                sand_l = (sim[:-1, 1:] >= 1) & (sim[:-1, 1:] <= 8)
                dl_m = sand_l & (sim[1:, :-1] == 0)
                if np.any(dl_m):
                    sim[1:, :-1][dl_m] = sim[:-1, 1:][dl_m]
                    sim[:-1, 1:][dl_m] = 0
                sand_r = (sim[:-1, :-1] >= 1) & (sim[:-1, :-1] <= 8)
                dr_m = sand_r & (sim[1:, 1:] == 0)
                if np.any(dr_m):
                    sim[1:, 1:][dr_m] = sim[:-1, :-1][dr_m]
                    sim[:-1, :-1][dr_m] = 0
            else:
                sand_r = (sim[:-1, :-1] >= 1) & (sim[:-1, :-1] <= 8)
                dr_m = sand_r & (sim[1:, 1:] == 0)
                if np.any(dr_m):
                    sim[1:, 1:][dr_m] = sim[:-1, :-1][dr_m]
                    sim[:-1, :-1][dr_m] = 0
                sand_l = (sim[:-1, 1:] >= 1) & (sim[:-1, 1:] <= 8)
                dl_m = sand_l & (sim[1:, :-1] == 0)
                if np.any(dl_m):
                    sim[1:, :-1][dl_m] = sim[:-1, 1:][dl_m]
                    sim[:-1, 1:][dl_m] = 0

        # Check sand crest height against Laser Sensor Line
        sand_rows = np.sum(
            (grid[sensor_y:vy_bot, vx_l + 1 : vx_r] >= 1)
            & (grid[sensor_y:vy_bot, vx_l + 1 : vx_r] <= 8),
            axis=1,
        )
        filled_idxs = np.flatnonzero(sand_rows >= 14)
        crest_y = int(sensor_y + filled_idxs[0]) if len(filled_idxs) > 0 else vy_bot
        fill_pct = int(
            min(100.0, max(0.0, ((vy_bot - crest_y) / max(1.0, float(vy_bot - sensor_y))) * 100.0))
        )

        if not finale_triggered and (crest_y <= sensor_y + 3 or t_frame >= act3_t):
            finale_triggered = True
            finale_t_start = t_frame
            shake_mag = 12.0 * s
            events.append(
                AudioEvent(
                    time_s=t_frame,
                    note_idx=note_cursor + 2,
                    x_norm=0.5,
                    intensity=0.92,
                    is_chord=True,
                    event_type="chord",
                    foley="glass_clink",
                )
            )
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
            sy_px = (sensor_y / float(gh)) * H
            for k in range(130):
                _add_sparks(
                    particles,
                    W * (0.2 + 0.6 * rng.random()),
                    sy_px + rng.uniform(-10, 20) * s,
                    layer_colors[k % len(layer_colors)],
                    rng,
                    1,
                    s,
                    (120.0, 560.0),
                )
            for sw_i in range(3):
                shockwaves.append(
                    _Shockwave(
                        x=W * 0.5,
                        y=sy_px,
                        r=(25.0 + sw_i * 40.0) * s,
                        max_r=(420.0 + sw_i * 120.0) * s,
                        life=0.68 + sw_i * 0.12,
                        max_life=0.68 + sw_i * 0.12,
                        color=layer_colors[sw_i * 2],
                    )
                )

        _update_fx(particles, shockwaves, dt_frame, s, gravity_scale=220.0 * s)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_img = bg_img.copy()
        sim_rgb = lut[sim]
        sim_mask_u8 = np.where(sim > 0, np.uint8(255), np.uint8(0))
        sim_up = Image.fromarray(sim_rgb, mode="RGB").resize(
            (box_w_px, box_h_px), Image.Resampling.NEAREST
        )
        mask_up = Image.fromarray(sim_mask_u8, mode="L").resize(
            (box_w_px, box_h_px), Image.Resampling.NEAREST
        )
        main_img.paste(sim_up, (int(box_x_px + ox), int(box_y_px + oy)), mask_up)

        glow_img = Image.fromarray(glow_lut[grid], mode="RGB").resize(
            (glow_w, glow_h), Image.Resampling.BILINEAR
        )
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Top oscillating funnel nozzle & Laser Sensor Line
        nx_px = (noz_x / float(gw)) * W + ox
        ny_px = (vy_top / float(gh)) * H - 18 * s + oy
        md.polygon(
            [
                (nx_px - 26 * s, ny_px - 26 * s),
                (nx_px + 26 * s, ny_px - 26 * s),
                (nx_px + 9 * s, ny_px + 12 * s),
                (nx_px - 9 * s, ny_px + 12 * s),
            ],
            fill=(24, 30, 48),
            outline=pal["primary"],
            width=max(2, int(3 * s)),
        )

        # Laser Sensor Line at sensor_y
        sx0_px = (vx_l / float(gw)) * W + ox
        sx1_px = (vx_r / float(gw)) * W + ox
        sy_line = (sensor_y / float(gh)) * H + oy
        laser_col = (255, 224, 96) if finale_triggered else (255, 96, 128)
        md.line((sx0_px, sy_line, sx1_px, sy_line), fill=laser_col, width=max(2, int(4 * s)))
        gd.line(
            (sx0_px * gx_scale, sy_line * gy_scale, sx1_px * gx_scale, sy_line * gy_scale),
            fill=laser_col,
            width=max(1, int(6 * s * gx_scale)),
        )
        lbl_l = "LASER CREST SENSOR"
        md.text((sx0_px + 16 * s, sy_line - 28 * s), lbl_l, font=sub_font, fill=laser_col)

        # Act 3 Crystal Resonance Sweep beam
        if finale_triggered:
            prog = min(1.0, (t_frame - finale_t_start) / max(0.35, duration_s - finale_t_start))
            sw_y = sy_line + prog * (((vy_bot - sensor_y) / float(gh)) * H)
            md.line((sx0_px, sw_y, sx1_px, sw_y), fill=(255, 255, 255), width=max(3, int(10 * s)))
            gd.line(
                (sx0_px * gx_scale, sw_y * gy_scale, sx1_px * gx_scale, sw_y * gy_scale),
                fill=(140, 245, 255),
                width=max(2, int(18 * s * gx_scale)),
            )

        _draw_fx(md, gd, pal, particles, shockwaves, ox, oy, gx_scale, gy_scale, s)

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)
        hd = ImageDraw.Draw(final_img)

        cur_layer = min(8, 1 + int((min(t_frame, act3_t) / max(0.4, act3_t)) * 7.99))
        _draw_hook_and_pill(
            hd,
            W,
            H,
            s,
            hook_text,
            f"STRATA {cur_layer}/8   ·   FILL {fill_pct}%",
            pal["primary"],
            hud_font,
            sub_font,
            language,
        )
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                "8-LAYER CRYSTAL SAND!",
                f"{total_grains} GRAINS · CRYSTAL RESONANCE",
                pal["accent"],
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles) + len(shockwaves) * 20 + (150 if finale_triggered else 0) + fill_pct
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": 8,
        "winner": "8 STRATA",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 3: Domino Spiral (180 Neon Dominos -> Central Energy Core Ignition)
# ---------------------------------------------------------------------------


def _render_domino_spiral(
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
    seed = int(getattr(config, "seed", 42) or 42)
    rng = random.Random(seed)
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "domino_spiral"
    ].get(lang_key, _HOOK_DEFAULTS["domino_spiral"]["en"])
    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )

    cx, cy = W * 0.5, H * 0.52
    n_dom = 180
    r_max = 435.0 * s
    r_min = 74.0 * s
    turns = 4.6
    theta_max = turns * math.tau

    # Sample spiral evenly by arc length
    n_samp = 2400
    thetas = np.linspace(0.0, theta_max, n_samp)
    radii = r_max - (r_max - r_min) * (thetas / theta_max)
    xs_s = cx + radii * np.cos(thetas)
    ys_s = cy + radii * np.sin(thetas)
    diffs = np.hypot(np.diff(xs_s), np.diff(ys_s))
    cum_len = np.concatenate(([0.0], np.cumsum(diffs)))
    target_lens = np.linspace(0.0, cum_len[-1], n_dom)
    dom_thetas = np.interp(target_lens, cum_len, thetas)
    dom_radii = r_max - (r_max - r_min) * (dom_thetas / theta_max)

    dominos: list[dict[str, Any]] = []
    for i in range(n_dom):
        th = float(dom_thetas[i])
        rad = float(dom_radii[i])
        dx = cx + rad * math.cos(th)
        dy = cy + rad * math.sin(th)
        # Inward tangent along spiral
        dr = -(r_max - r_min) / theta_max
        tx = dr * math.cos(th) - rad * math.sin(th)
        ty = dr * math.sin(th) + rad * math.cos(th)
        tang_ang = math.atan2(ty, tx)
        dominos.append(
            {
                "x": dx,
                "y": dy,
                "tang": tang_ang,
                "norm": tang_ang + math.pi * 0.5,
                "col": _hsv_rgb(i / float(n_dom)),
                "hit": False,
                "fall": 0.0,
            }
        )

    # Accelerating hit schedule: starter marble hits #0 at t_start, #179 hits core at act3_t
    t_start = min(0.50, duration_s * 0.14)
    act3_t = duration_s * 0.82
    hit_times = [
        t_start + (act3_t - t_start) * ((i / float(n_dom - 1)) ** 0.80) for i in range(n_dom)
    ]

    glow_w, glow_h = max(64, W // 5), max(64, H // 5)
    gx_scale, gy_scale = glow_w / float(W), glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    note_cursor = 0
    last_audio_t = -1.0
    fallen_cnt = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))
    dom_w = 18.0 * s
    dom_fall_len = 24.0 * s
    starter_x0 = dominos[0]["x"] - math.cos(dominos[0]["tang"]) * 120.0 * s
    starter_y0 = dominos[0]["y"] - math.sin(dominos[0]["tang"]) * 120.0 * s

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84

        for i, dom in enumerate(dominos):
            if not dom["hit"] and t_frame >= hit_times[i]:
                dom["hit"] = True
                fallen_cnt += 1
                bounces += 1
                _add_sparks(particles, dom["x"], dom["y"], dom["col"], rng, 4, s)
                if i == 0:
                    events.append(
                        AudioEvent(
                            time_s=hit_times[i],
                            note_idx=0,
                            x_norm=dom["x"] / max(1, W),
                            intensity=0.90,
                            is_chord=True,
                            event_type="chord",
                            foley="gate_chime",
                        )
                    )
                elif t_frame - last_audio_t >= 0.042:
                    last_audio_t = hit_times[i]
                    note_cursor += 1
                    events.append(
                        AudioEvent(
                            time_s=hit_times[i],
                            note_idx=note_cursor,
                            x_norm=max(0.05, min(0.95, dom["x"] / max(1, W))),
                            intensity=0.75,
                            is_chord=False,
                            event_type="hit",
                            foley="wood_tock",
                        )
                    )
            if dom["hit"] and dom["fall"] < 1.0:
                dom["fall"] = min(1.0, dom["fall"] + dt_frame * 8.5)

        if not finale_triggered and fallen_cnt >= n_dom:
            finale_triggered = True
            finale_t_start = t_frame
            shake_mag = 16.0 * s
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
            for k in range(160):
                ang = rng.uniform(0.0, math.tau)
                spd = rng.uniform(160.0, 680.0) * s
                life = rng.uniform(0.55, 1.40)
                particles.append(
                    _Particle(
                        x=cx + rng.uniform(-12, 12) * s,
                        y=cy + rng.uniform(-12, 12) * s,
                        vx=math.cos(ang) * spd,
                        vy=math.sin(ang) * spd,
                        life=life,
                        max_life=life,
                        size=rng.uniform(3.2, 7.2) * s,
                        color=_hsv_rgb(k / 40.0),
                    )
                )
            for sw_i in range(4):
                shockwaves.append(
                    _Shockwave(
                        x=cx,
                        y=cy,
                        r=(28.0 + sw_i * 36.0) * s,
                        max_r=(480.0 + sw_i * 120.0) * s,
                        life=0.72 + sw_i * 0.14,
                        max_life=0.72 + sw_i * 0.14,
                        color=_hsv_rgb(sw_i * 0.22),
                    )
                )

        _update_fx(particles, shockwaves, dt_frame, s)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_img = bg_img.copy()
        glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Subtle spiral guide track
        track_pts = [(d["x"] + ox, d["y"] + oy) for d in dominos]
        md.line(track_pts, fill=pal["grid"], width=max(1, int(3 * s)))

        # Central Energy Core
        energy = fallen_cnt / float(n_dom)
        core_r = (42.0 + 10.0 * math.sin(t_frame * 6.0) * energy) * s
        core_col = _blend_rgb(pal["primary"], (255, 224, 96), energy)
        _draw_neon_circle(md, gd, cx, cy, core_r, core_col, ox, oy, gx_scale, gy_scale, s)
        ring_r = core_r + 14 * s
        md.ellipse(
            (cx - ring_r + ox, cy - ring_r + oy, cx + ring_r + ox, cy + ring_r + oy),
            outline=core_col,
            width=max(2, int(4 * s)),
        )

        # Starter entry rail & marble before hitting Domino #1
        if t_frame <= t_start + 0.15:
            md.line(
                (starter_x0 + ox, starter_y0 + oy, dominos[0]["x"] + ox, dominos[0]["y"] + oy),
                fill=pal["primary"],
                width=max(2, int(4 * s)),
            )
            u_m = min(1.0, t_frame / max(0.05, t_start))
            mx = starter_x0 + (dominos[0]["x"] - starter_x0) * u_m
            my = starter_y0 + (dominos[0]["y"] - starter_y0) * u_m
            _draw_neon_circle(
                md, gd, mx, my, 15.0 * s, (255, 232, 120), ox, oy, gx_scale, gy_scale, s
            )

        # 180 Dominos
        for dom in dominos:
            dx, dy = dom["x"] + ox, dom["y"] + oy
            cn, sn = math.cos(dom["norm"]), math.sin(dom["norm"])
            ct, st = math.cos(dom["tang"]), math.sin(dom["tang"])
            half_w = dom_w * 0.5
            if not dom["hit"]:
                # Crisp standing tile
                x1, y1 = dx - cn * half_w, dy - sn * half_w
                x2, y2 = dx + cn * half_w, dy + sn * half_w
                md.line((x1, y1, x2, y2), fill=dom["col"], width=max(2, int(6 * s)))
            else:
                # Fallen illuminated neon tile tilted forward along spiral
                flen = dom_fall_len * dom["fall"]
                cx_f = dx + ct * (flen * 0.5)
                cy_f = dy + st * (flen * 0.5)
                pts = [
                    (dx - cn * half_w, dy - sn * half_w),
                    (dx + cn * half_w, dy + sn * half_w),
                    (dx + ct * flen + cn * half_w, dy + st * flen + sn * half_w),
                    (dx + ct * flen - cn * half_w, dy + st * flen - sn * half_w),
                ]
                md.polygon(pts, fill=dom["col"], outline=(255, 255, 255))
                gd.ellipse(
                    (
                        (cx_f - 8 * s) * gx_scale,
                        (cy_f - 8 * s) * gy_scale,
                        (cx_f + 8 * s) * gx_scale,
                        (cy_f + 8 * s) * gy_scale,
                    ),
                    fill=dom["col"],
                )

        _draw_fx(md, gd, pal, particles, shockwaves, ox, oy, gx_scale, gy_scale, s)

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)
        hd = ImageDraw.Draw(final_img)

        _draw_hook_and_pill(
            hd,
            W,
            H,
            s,
            hook_text,
            f"DOMINOS {fallen_cnt} / {n_dom}   ·   CORE {int(energy * 100)}%",
            core_col,
            hud_font,
            sub_font,
            language,
        )
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                "180/180 CORE IGNITED!",
                "SUPERNOVA CHAIN REACTION",
                (255, 224, 96),
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles)
                + len(shockwaves) * 20
                + (150 if finale_triggered else 0)
                + fallen_cnt * 0.4
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": fallen_cnt,
        "winner": "180 DOMINOS",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 4: Xylophone Bounce (Analytical Parabolic Arcs + Reverse Rainbow Wave)
# ---------------------------------------------------------------------------


def _render_xylophone_bounce(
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
    seed = int(getattr(config, "seed", 42) or 42)
    rng = random.Random(seed)
    language = str(getattr(config, "language", "en") or "en")
    lang_key = language.strip().lower()[:2]
    s = min(W / 1080.0, H / 1920.0)
    duration_s = max(1.0, float(total_frames) / max(1, fps))

    hook_text = (getattr(config, "hook_text", "") or "").strip() or _HOOK_DEFAULTS[
        "xylophone_bounce"
    ].get(lang_key, _HOOK_DEFAULTS["xylophone_bounce"]["en"])
    hud_font = _pick_font(fonts, ("hud", "hud_font", "title"), language, max(15, int(38 * s)))
    sub_font = _pick_font(fonts, ("sub", "sub_font", "badge"), language, max(12, int(24 * s)))
    finale_font = _pick_font(
        fonts, ("finale", "finale_font", "hud"), language, max(16, int(38 * s))
    )

    cx = W * 0.5
    n_bars = 12 if duration_s < 8.0 else 28
    bar_h = 16.0 * s
    bar_half_h = bar_h * 0.5
    ball_r = 18.0 * s

    y_top_bar = H * 0.215
    y_bot_bar = H * 0.668
    gong_y = H * 0.735
    gong_r = 44.0 * s

    bars: list[dict[str, Any]] = []
    for i in range(n_bars):
        frac = i / float(max(1, n_bars - 1))
        # Wide musical S-wave layout so consecutive bars have generous horizontal arc span
        bx = cx + math.sin(i * 0.85 + 0.4) * (270.0 * s)
        by = y_top_bar + frac * (y_bot_bar - y_top_bar)
        # Bar length inversely mapped to note pitch (longer at lower pitches)
        bw = (225.0 - frac * 95.0) * s
        bcol = _hsv_rgb(frac * 0.85)
        bars.append(
            {
                "x": bx,
                "y": by,
                "w": bw,
                "h": bar_h,
                "col": bcol,
                "flex": 0.0,
                "glow": 0.0,
                "hit": False,
            }
        )

    # Exact hit schedule: Bar 0 at t=0.22s (or scaled), Bar N-1 before act3_t, Gong at act3_t
    act3_t = duration_s * 0.82
    t0_hit = min(0.24, duration_s * 0.07)
    n_steps = n_bars  # N-1 bar-to-bar hops + 1 hop from last bar to Gong
    step_dt = (act3_t - t0_hit) / float(n_steps)
    waypoints: list[tuple[float, float, float, int]] = []
    for i, bar in enumerate(bars):
        waypoints.append((t0_hit + i * step_dt, bar["x"], bar["y"] - bar_half_h - ball_r, i))
    # Final target: Giant Golden Finale Gong top edge
    waypoints.append((act3_t, cx, gong_y - gong_r - ball_r, -1))

    glow_w, glow_h = max(64, W // 5), max(64, H // 5)
    gx_scale, gy_scale = glow_w / float(W), glow_h / float(H)
    blur_radius = max(1.5, 3.0 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    trail: list[tuple[float, float, tuple[int, int, int]]] = []

    bounces = 0
    next_wp_idx = 0
    shake_mag = 0.0
    gong_glow = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None

    dt_frame = 1.0 / float(max(1, fps))

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.84
        gong_glow *= 0.90
        for bar in bars:
            bar["flex"] *= 0.84
            bar["glow"] = max(0.0, bar["glow"] - dt_frame * 2.2)

        # Trigger any waypoints reached by t_frame
        while next_wp_idx < len(waypoints) and t_frame >= waypoints[next_wp_idx][0]:
            wt, wx, wy, b_idx = waypoints[next_wp_idx]
            bounces += 1
            if b_idx >= 0:
                bar = bars[b_idx]
                bar["hit"] = True
                bar["flex"] = 1.0
                bar["glow"] = 1.0
                _add_sparks(particles, wx, bar["y"] - bar_half_h, bar["col"], rng, 10, s)
                shockwaves.append(
                    _Shockwave(
                        x=wx,
                        y=bar["y"] - bar_half_h,
                        r=10.0 * s,
                        max_r=115.0 * s,
                        life=0.40,
                        max_life=0.40,
                        color=bar["col"],
                    )
                )
                events.append(
                    AudioEvent(
                        time_s=wt,
                        note_idx=b_idx,
                        x_norm=max(0.05, min(0.95, wx / max(1, W))),
                        intensity=0.88,
                        is_chord=False,
                        event_type="hit",
                        foley="wood_tock" if b_idx % 2 == 0 else "glass_clink",
                    )
                )
            else:
                # Hit Giant Golden Finale Gong!
                finale_triggered = True
                finale_t_start = wt
                gong_glow = 1.0
                shake_mag = 16.0 * s
                events.append(
                    AudioEvent(
                        time_s=wt,
                        note_idx=0,
                        x_norm=0.5,
                        intensity=1.0,
                        is_chord=True,
                        event_type="boom",
                        foley="",
                    )
                )
                events.append(
                    AudioEvent(
                        time_s=wt + 0.08,
                        note_idx=4,
                        x_norm=0.5,
                        intensity=0.95,
                        is_chord=True,
                        event_type="chord",
                        foley="gate_chime",
                    )
                )
                _add_sparks(
                    particles, cx, gong_y - gong_r, (255, 224, 96), rng, 140, s, (150.0, 640.0)
                )
                for sw_i in range(4):
                    shockwaves.append(
                        _Shockwave(
                            x=cx,
                            y=gong_y,
                            r=(26.0 + sw_i * 38.0) * s,
                            max_r=(460.0 + sw_i * 120.0) * s,
                            life=0.72 + sw_i * 0.14,
                            max_life=0.72 + sw_i * 0.14,
                            color=(255, 214, 72) if sw_i % 2 == 0 else pal["primary"],
                        )
                    )
            next_wp_idx += 1

        # Compute exact analytical parabolic ball position at t_frame
        if t_frame <= waypoints[0][0]:
            u_in = t_frame / max(1e-4, waypoints[0][0])
            x_start = waypoints[0][1] - 120.0 * s
            y_start = waypoints[0][2] - 160.0 * s
            ball_x = x_start + (waypoints[0][1] - x_start) * u_in
            ball_y = y_start + (waypoints[0][2] - y_start) * (u_in * u_in)
            ball_col = bars[0]["col"]
        elif not finale_triggered:
            seg = min(len(waypoints) - 2, max(0, next_wp_idx - 1))
            t_a, x_a, y_a, idx_a = waypoints[seg]
            t_b, x_b, y_b, _idx_b = waypoints[seg + 1]
            u = max(0.0, min(1.0, (t_frame - t_a) / max(1e-4, t_b - t_a)))
            arc_lift = max(88.0 * s, abs(y_b - y_a) * 1.45)
            ball_x = x_a + (x_b - x_a) * u
            ball_y = y_a + (y_b - y_a) * u - 4.0 * arc_lift * u * (1.0 - u)
            ball_col = bars[max(0, idx_a)]["col"]
        else:
            dt_post = max(0.0, t_frame - finale_t_start)
            bounce_h = max(0.0, 140.0 * s * math.exp(-dt_post * 1.8) * abs(math.sin(dt_post * 5.2)))
            ball_x = cx
            ball_y = (gong_y - gong_r - ball_r) - bounce_h
            ball_col = (255, 224, 96)

        trail.append((ball_x, ball_y, ball_col))
        if len(trail) > 16:
            trail.pop(0)

        # Act 3 Reverse Rainbow Light-Wave sweeping back up all bars
        wave_idx = -99.0
        if finale_triggered:
            wave_prog = min(
                1.0, (t_frame - finale_t_start) / max(0.35, (duration_s - finale_t_start) * 0.78)
            )
            wave_idx = (n_bars - 1) * (1.0 - wave_prog)

        _update_fx(particles, shockwaves, dt_frame, s, gravity_scale=220.0 * s)

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.35 else 0.0

        main_img = bg_img.copy()
        glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Draw Xylophone Bars
        for i, bar in enumerate(bars):
            wave_boost = max(0.0, 1.0 - abs(i - wave_idx) / 2.6) if finale_triggered else 0.0
            glow_amt = max(bar["glow"], wave_boost)
            flex_y = bar["flex"] * 7.0 * s
            bcol = _blend_rgb(bar["col"], (255, 255, 255), glow_amt * 0.72)
            fill_c = (
                bcol
                if (bar["hit"] or wave_boost > 0.15)
                else _blend_rgb((22, 28, 44), bar["col"], 0.42)
            )
            bx0 = bar["x"] - bar["w"] * 0.5 + ox
            bx1 = bar["x"] + bar["w"] * 0.5 + ox
            by0 = bar["y"] - bar_half_h + flex_y + oy
            by1 = bar["y"] + bar_half_h + flex_y + oy
            md.rounded_rectangle(
                (bx0, by0, bx1, by1),
                radius=max(3, int(7 * s)),
                fill=fill_c,
                outline=(255, 255, 255) if glow_amt > 0.2 else bar["col"],
                width=max(1, int(2.5 * s)),
            )
            if glow_amt > 0.05:
                gd.rounded_rectangle(
                    (bx0 * gx_scale, by0 * gy_scale, bx1 * gx_scale, by1 * gy_scale),
                    radius=max(1, int(5 * s * gx_scale)),
                    fill=bcol,
                )

        # Giant Golden Finale Gong
        gcol = _blend_rgb((255, 198, 72), (255, 255, 255), gong_glow * 0.75)
        gx0, gy0 = cx + ox, gong_y + oy
        md.ellipse(
            (gx0 - gong_r, gy0 - gong_r, gx0 + gong_r, gy0 + gong_r),
            fill=_blend_rgb((40, 30, 14), gcol, 0.45 + 0.5 * gong_glow),
            outline=gcol,
            width=max(2, int(5 * s)),
        )
        _draw_neon_circle(
            md, gd, cx, gong_y, gong_r * 0.48, gcol, ox, oy, gx_scale, gy_scale, s, white_core=True
        )

        # Comet ribbon trail + glowing ball
        n_tr = len(trail)
        for idx_t, (tx, ty, tc) in enumerate(trail):
            frac = (idx_t + 1) / max(1, n_tr)
            tr_r = ball_r * (0.22 + 0.62 * frac)
            tcol = _blend_rgb(pal["bg_edge"], tc, frac * 0.80)
            md.ellipse((tx - tr_r + ox, ty - tr_r + oy, tx + tr_r + ox, ty + tr_r + oy), fill=tcol)
            gd.ellipse(
                (
                    (tx - tr_r + ox) * gx_scale,
                    (ty - tr_r + oy) * gy_scale,
                    (tx + tr_r + ox) * gx_scale,
                    (ty + tr_r + oy) * gy_scale,
                ),
                fill=tcol,
            )

        _draw_neon_circle(
            md, gd, ball_x, ball_y, ball_r, ball_col, ox, oy, gx_scale, gy_scale, s, white_core=True
        )
        _draw_fx(md, gd, pal, particles, shockwaves, ox, oy, gx_scale, gy_scale, s)

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)
        hd = ImageDraw.Draw(final_img)

        bars_hit = sum(1 for b in bars if b["hit"])
        _draw_hook_and_pill(
            hd,
            W,
            H,
            s,
            hook_text,
            f"NOTES {bars_hit} / {n_bars}   ·   COMBO {bounces}",
            ball_col,
            hud_font,
            sub_font,
            language,
        )
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                "SYMPHONY COMPLETE!",
                f"{n_bars} TUNED NOTES · FINALE GONG",
                (255, 224, 96),
                finale_font,
                sub_font,
                max(0.0, t_frame - finale_t_start),
            )

        if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.90:
            excite = (
                len(particles) + len(shockwaves) * 25 + (150 if finale_triggered else 0) + bounces
            )
            if excite > best_thumb_score:
                best_thumb_score = excite
                best_thumb_img = final_img.copy()

        write_frame_cb(final_img)

    return {
        "events": events,
        "bounces": bounces,
        "rings_broken": n_bars,
        "winner": "MAESTRO",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


def render_cascade_frames(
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
    """Render Family 3 Cascade & Symphony 2D ASMR modes."""
    mode = str(getattr(config, "mode", "galton_board") or "galton_board").strip().lower()
    if mode == "gravity_sand":
        return _render_gravity_sand(
            config, pal, W, H, fps, total_frames, fonts, bg_img, write_frame_cb
        )
    if mode == "domino_spiral":
        return _render_domino_spiral(
            config, pal, W, H, fps, total_frames, fonts, bg_img, write_frame_cb
        )
    if mode == "xylophone_bounce":
        return _render_xylophone_bounce(
            config, pal, W, H, fps, total_frames, fonts, bg_img, write_frame_cb
        )
    return _render_galton_board(config, pal, W, H, fps, total_frames, fonts, bg_img, write_frame_cb)
