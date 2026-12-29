"""Shared PIL/NumPy drawing helpers for 2D Physics ASMR."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

import numpy as np
from PIL import ImageDraw, ImageFont

from app.render.physics.config import _FloatTag, _GlassShard
from app.render.templates import FONT_DIR, resolve_font_for_language


def _resolve_hud_font(language: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    lang = (language or "en").strip().lower()[:2]
    candidates: list[Path] = []
    if lang == "ja":
        candidates.extend(
            [
                FONT_DIR / "NotoSansJP-Bold.ttf",
                Path("C:/Windows/Fonts/YuGothB.ttc"),
                Path("C:/Windows/Fonts/meiryob.ttc"),
                Path("C:/Windows/Fonts/msgothic.ttc"),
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
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _build_background(width: int, height: int, palette: dict[str, Any], seed: int) -> np.ndarray:
    """Create a rich dark radial gradient backdrop with subtle stars and grid dots."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = (xx - width * 0.5) / max(1.0, width * 0.65)
    ny = (yy - height * 0.48) / max(1.0, height * 0.65)
    dist = np.clip(np.sqrt(nx * nx + ny * ny), 0.0, 1.0)
    falloff = (1.0 - dist) ** 1.7

    c_center = np.array(palette["bg_center"], dtype=np.float32)
    c_edge = np.array(palette["bg_edge"], dtype=np.float32)
    bg = c_edge[None, None, :] + (c_center - c_edge)[None, None, :] * falloff[:, :, None]

    step = max(24, int(min(width, height) * 0.042))
    grid_mask = (np.arange(height)[:, None] % step == 0) & (np.arange(width)[None, :] % step == 0)
    grid_color = np.array(palette["grid"], dtype=np.float32)
    bg[grid_mask] = 0.55 * bg[grid_mask] + 0.45 * grid_color

    rng = random.Random(seed + 91)
    star_count = max(35, int((width * height) / 36000))
    primary = np.array(palette["primary"], dtype=np.float32)
    for _ in range(star_count):
        sx = rng.randrange(4, max(5, width - 4))
        sy = rng.randrange(4, max(5, height - 4))
        brightness = rng.uniform(0.22, 0.55)
        bg[sy, sx] = np.clip(bg[sy, sx] + primary * brightness, 0, 255)

    return np.clip(bg, 0, 255).astype(np.uint8)


def _build_ball_sprites(
    colors: list[tuple[int, int, int]],
    core_radius_px: float,
) -> list[np.ndarray]:
    """Pre-render crisp radial glow RGB sprites for fast NumPy maximum blitting."""
    r_core = max(2.2, float(core_radius_px))
    half = max(5, int(math.ceil(r_core * 2.2)))
    size = half * 2 + 1
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - half) ** 2 + (yy - half) ** 2)

    glow = np.clip(1.0 - (dist / (half + 0.5)), 0.0, 1.0) ** 2.2 * 0.55
    core = np.clip((r_core - dist + 0.8) / 1.4, 0.0, 1.0)
    spec = np.clip((r_core * 0.45 - dist + 0.6) / 1.2, 0.0, 1.0) * 0.78

    sprites: list[np.ndarray] = []
    for col in colors:
        c = np.array(col, dtype=np.float32)
        white = np.array([255.0, 255.0, 255.0], dtype=np.float32)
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
    """Blit up to 2,048 glowing sprites onto dark RGB canvas via in-place np.maximum."""
    h_img, w_img, _ = canvas.shape
    s_size = sprites[0].shape[0]
    half = s_size // 2
    n_spr = len(sprites)

    ixs = np.rint(xs).astype(np.int32)
    iys = np.rint(ys).astype(np.int32)
    for k in range(len(ixs)):
        cx_i = int(ixs[k])
        cy_i = int(iys[k])
        x0 = cx_i - half
        y0 = cy_i - half
        x1 = x0 + s_size
        y1 = y0 + s_size
        if x1 <= 0 or y1 <= 0 or x0 >= w_img or y0 >= h_img:
            continue
        sx0 = max(0, -x0)
        sy0 = max(0, -y0)
        sx1 = s_size - max(0, x1 - w_img)
        sy1 = s_size - max(0, y1 - h_img)
        dx0 = max(0, x0)
        dy0 = max(0, y0)
        dx1 = min(w_img, x1)
        dy1 = min(h_img, y1)
        spr = sprites[int(cidxs[k]) % n_spr][sy0:sy1, sx0:sx1]
        region = canvas[dy0:dy1, dx0:dx1]
        np.maximum(region, spr, out=region)


def _blend_rgb(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _draw_arc_segments(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    gap_center: float,
    gap_half: float,
    color: tuple[int, int, int],
    width_px: int,
) -> None:
    start_rad = gap_center + gap_half
    end_rad = gap_center + math.tau - gap_half
    bbox = (cx - r, cy - r, cx + r, cy + r)
    draw.arc(
        bbox,
        start=math.degrees(start_rad),
        end=math.degrees(end_rad),
        fill=color,
        width=max(1, width_px),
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
    if white_core and rad >= 4.0 * s:
        cr = rad * 0.46
        md.ellipse(
            (x0 - cr, y0 - cr, x0 + cr, y0 + cr),
            fill=_blend_rgb(col, (255, 255, 255), 0.72),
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
    """Draw a sharp Act 3 celebration banner inside safe Shorts margins."""
    if w_img < 320:
        return
    pop = min(1.0, max(0.25, progress * 3.5))
    hw = big_font.getlength(headline) if hasattr(big_font, "getlength") else 240
    sw = small_font.getlength(subline) if hasattr(small_font, "getlength") else 160
    box_w = min(w_img - 60 * s, max(hw, sw) + 90 * s) * (0.92 + 0.08 * pop)
    box_h = 124 * s
    x0 = (w_img - box_w) * 0.5
    x1 = x0 + box_w
    y0 = h_img * 0.76
    y1 = y0 + box_h

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(10, int(24 * s)),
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
        ((w_img - sw) * 0.5, y0 + 74 * s),
        subline,
        font=small_font,
        fill=accent,
    )


def _blit_comet_trails_max(
    canvas: np.ndarray,
    trail_buf: np.ndarray,
    trail_head: int,
    trail_filled: int,
    cidx_arr: np.ndarray,
    active_n: int,
    trail_sprites: list[np.ndarray],
    ox: float,
    oy: float,
) -> None:
    """Blit tapered comet tails directly onto frame_arr via np.maximum."""
    if trail_filled <= 1 or active_n <= 0:
        return
    t_len = trail_buf.shape[0]
    taps = min(trail_filled, t_len)
    step = max(1, active_n // 180)
    ages = (5, 3, 1) if taps >= 6 else tuple(range(taps - 1, 0, -1))
    sel = slice(0, active_n, step)
    c_sel = cidx_arr[sel]
    for age in ages:
        idx_buf = (trail_head - 1 - age) % t_len
        xs = trail_buf[idx_buf, sel, 0] + ox
        ys = trail_buf[idx_buf, sel, 1] + oy
        valid = (xs != ox) | (ys != oy)
        if np.any(valid):
            _blit_sprites_max(canvas, xs[valid], ys[valid], c_sel[valid], trail_sprites)


def _draw_float_tags(
    hd: ImageDraw.ImageDraw,
    tags: list[_FloatTag],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ox: float,
    oy: float,
) -> None:
    """Draw floating multiplier popups (+1 -> x2, x2!, +5!)."""
    for tag in tags:
        frac = max(0.0, min(1.0, tag.life / max(1e-4, tag.max_life)))
        col = _blend_rgb((255, 255, 255), tag.color, 1.0 - frac * 0.65)
        tw = font.getlength(tag.text) if hasattr(font, "getlength") else 40
        tx = tag.x - tw * 0.5 + ox
        ty = tag.y + oy
        hd.text((tx + 1, ty + 1), tag.text, font=font, fill=(6, 10, 20))
        hd.text((tx, ty), tag.text, font=font, fill=col)


def _draw_escape_gate_arena(
    md: ImageDraw.ImageDraw,
    gd: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    arena_r: float,
    gap_angle: float,
    gap_half: float,
    bumper_ang: float,
    bumper_len: float,
    bumper_flash: float,
    portal_flash: float,
    arena_flash: float,
    crack_stage: int,
    ring_cracks: list[list[tuple[float, float]]],
    palette: dict[str, Any],
    sub_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ox: float,
    oy: float,
    gx_scale: float,
    gy_scale: float,
    s: float,
) -> None:
    """Draw Map A: thick neon ring with 44-deg portal gap, cracks, and spinning bumper."""
    ring_col = _blend_rgb(palette["primary"], (255, 255, 255), arena_flash * 0.65)
    w_px = max(3, int(13 * s))
    gw_px = max(1, int(14 * s * gx_scale))
    _draw_arc_segments(md, cx + ox, cy + oy, arena_r, gap_angle, gap_half, ring_col, w_px)
    _draw_arc_segments(
        gd,
        (cx + ox) * gx_scale,
        (cy + oy) * gy_scale,
        arena_r * gx_scale,
        gap_angle,
        gap_half,
        ring_col,
        gw_px,
    )

    crack_counts = (0, 3, 6, 10, 16)
    n_cracks = crack_counts[max(0, min(4, crack_stage))]
    if n_cracks > 0:
        crack_col = _blend_rgb((140, 248, 255), (255, 255, 255), 0.55)
        for pts in ring_cracks[:n_cracks]:
            shifted = [(px + ox, py + oy) for px, py in pts]
            md.line(shifted, fill=crack_col, width=max(1, int(2.6 * s)))
            g_shifted = [(px * gx_scale, py * gy_scale) for px, py in shifted]
            gd.line(g_shifted, fill=(220, 255, 255), width=max(1, int(3 * s * gx_scale)))

    portal_col = _blend_rgb(palette["accent"], (255, 255, 255), portal_flash * 0.85)
    p_start = math.degrees(gap_angle - gap_half)
    p_end = math.degrees(gap_angle + gap_half)
    bbox_p = (cx - arena_r + ox, cy - arena_r + oy, cx + arena_r + ox, cy + arena_r + oy)
    md.arc(bbox_p, start=p_start, end=p_end, fill=portal_col, width=max(2, int(4.5 * s)))
    gd.arc(
        (
            (cx - arena_r + ox) * gx_scale,
            (cy - arena_r + oy) * gy_scale,
            (cx + arena_r + ox) * gx_scale,
            (cy + arena_r + oy) * gy_scale,
        ),
        start=p_start,
        end=p_end,
        fill=portal_col,
        width=max(1, int(8 * s * gx_scale)),
    )
    for sign in (-1.0, 1.0):
        na = gap_angle + sign * gap_half
        nx = cx + math.cos(na) * arena_r
        ny = cy + math.sin(na) * arena_r
        _draw_neon_circle(
            md,
            gd,
            nx,
            ny,
            (13.0 + 5.0 * portal_flash) * s,
            portal_col,
            ox,
            oy,
            gx_scale,
            gy_scale,
            s,
            white_core=True,
        )

    mid_x = cx + math.cos(gap_angle) * (arena_r + 30 * s) + ox
    mid_y = cy + math.sin(gap_angle) * (arena_r + 30 * s) + oy
    lbl = "×2"
    lw = sub_font.getlength(lbl) if hasattr(sub_font, "getlength") else 24
    md.text((mid_x - lw * 0.5, mid_y - 12 * s), lbl, font=sub_font, fill=portal_col)

    bcol = _blend_rgb(palette["secondary"], (255, 255, 255), bumper_flash * 0.8)
    ca, sa = math.cos(bumper_ang), math.sin(bumper_ang)
    bx1, by1 = cx - ca * bumper_len + ox, cy - sa * bumper_len + oy
    bx2, by2 = cx + ca * bumper_len + ox, cy + sa * bumper_len + oy
    md.line((bx1, by1, bx2, by2), fill=bcol, width=max(4, int(18 * s)))
    md.line((bx1, by1, bx2, by2), fill=(255, 255, 255), width=max(1, int(5 * s)))
    gd.line(
        (bx1 * gx_scale, by1 * gy_scale, bx2 * gx_scale, by2 * gy_scale),
        fill=bcol,
        width=max(2, int(20 * s * gx_scale)),
    )
    d_r = 38.0 * s
    diamond = [
        (cx + ca * d_r + ox, cy + sa * d_r + oy),
        (cx - sa * d_r * 0.72 + ox, cy + ca * d_r * 0.72 + oy),
        (cx - ca * d_r + ox, cy - sa * d_r + oy),
        (cx + sa * d_r * 0.72 + ox, cy - ca * d_r * 0.72 + oy),
    ]
    md.polygon(diamond, fill=bcol, outline=(255, 255, 255))
    gd.polygon(
        [(px * gx_scale, py * gy_scale) for px, py in diamond],
        fill=bcol,
    )


def _draw_multiplier_hopper(
    md: ImageDraw.ImageDraw,
    gd: ImageDraw.ImageDraw,
    hop_l: float,
    hop_r: float,
    hop_t: float,
    hop_b: float,
    cx: float,
    nozzle_flash: float,
    prism_cy: float,
    prism_half_w: float,
    prism_flash: float,
    mg_pegs: list[dict[str, Any]],
    g1_cx: float,
    g1_y: float,
    g1_w: float,
    g1_flash: float,
    g2_cx: float,
    g2_y: float,
    g2_w: float,
    g2_flash: float,
    g2_label: str,
    floor_shattered: bool,
    pressure_frac: float,
    crack_stage: int,
    floor_cracks: list[list[tuple[float, float]]],
    shards: list[_GlassShard],
    palette: dict[str, Any],
    sub_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ox: float,
    oy: float,
    gx_scale: float,
    gy_scale: float,
    s: float,
) -> None:
    """Draw Map B: neon glass hopper, nozzle, laser prism, x2/+5 gates, and glass floor."""
    wall_col = _blend_rgb(palette["primary"], (220, 248, 255), 0.35)
    wall_w = max(2, int(7 * s))

    md.line((hop_l + ox, hop_t + oy, hop_l + ox, hop_b + oy), fill=wall_col, width=wall_w)
    md.line((hop_r + ox, hop_t + oy, hop_r + ox, hop_b + oy), fill=wall_col, width=wall_w)
    gd.line(
        (
            (hop_l + ox) * gx_scale,
            (hop_t + oy) * gy_scale,
            (hop_l + ox) * gx_scale,
            (hop_b + oy) * gy_scale,
        ),
        fill=wall_col,
        width=max(1, int(8 * s * gx_scale)),
    )
    gd.line(
        (
            (hop_r + ox) * gx_scale,
            (hop_t + oy) * gy_scale,
            (hop_r + ox) * gx_scale,
            (hop_b + oy) * gy_scale,
        ),
        fill=wall_col,
        width=max(1, int(8 * s * gx_scale)),
    )

    noz_col = _blend_rgb(palette["primary"], (255, 255, 255), nozzle_flash * 0.85)
    noz_pts = [
        (cx - 46 * s + ox, hop_t - 18 * s + oy),
        (cx + 46 * s + ox, hop_t - 18 * s + oy),
        (cx + 22 * s + ox, hop_t + 16 * s + oy),
        (cx - 22 * s + ox, hop_t + 16 * s + oy),
    ]
    md.polygon(noz_pts, fill=(18, 32, 54), outline=noz_col)
    gd.polygon([(px * gx_scale, py * gy_scale) for px, py in noz_pts], outline=noz_col)

    pcol = _blend_rgb(palette["secondary"], (255, 255, 255), prism_flash * 0.8)
    prism_pts = [
        (cx + ox, prism_cy - 34 * s + oy),
        (cx + prism_half_w + ox, prism_cy + 28 * s + oy),
        (cx - prism_half_w + ox, prism_cy + 28 * s + oy),
    ]
    md.polygon(prism_pts, fill=_blend_rgb(palette["bg_edge"], pcol, 0.35), outline=pcol)
    gd.polygon([(px * gx_scale, py * gy_scale) for px, py in prism_pts], outline=pcol)

    for peg in mg_pegs:
        pg_col = _blend_rgb(peg["color"], (255, 255, 255), peg["flash"] * 0.85)
        _draw_neon_circle(
            md,
            gd,
            peg["x"],
            peg["y"],
            peg["r"] * (1.0 + 0.2 * peg["flash"]),
            pg_col,
            ox,
            oy,
            gx_scale,
            gy_scale,
            s,
            white_core=True,
        )

    gates = (
        (g1_cx, g1_y, g1_w, g1_flash, (56, 232, 255), "×2"),
        (g2_cx, g2_y, g2_w, g2_flash, (255, 204, 77), g2_label),
    )
    for gcx, gy, gw, gfl, base_col, label in gates:
        gcol = _blend_rgb(base_col, (255, 255, 255), gfl * 0.85)
        gx0 = max(hop_l + 10 * s, gcx - gw * 0.5) + ox
        gx1 = min(hop_r - 10 * s, gcx + gw * 0.5) + ox
        gy0 = gy + oy
        md.line((gx0, gy0, gx1, gy0), fill=gcol, width=max(3, int(9 * s)))
        md.line((gx0, gy0, gx1, gy0), fill=(255, 255, 255), width=max(1, int(2.5 * s)))
        gd.line(
            (gx0 * gx_scale, gy0 * gy_scale, gx1 * gx_scale, gy0 * gy_scale),
            fill=gcol,
            width=max(2, int(12 * s * gx_scale)),
        )
        _draw_neon_circle(md, gd, gx0 - ox, gy, 10 * s, gcol, ox, oy, gx_scale, gy_scale, s)
        _draw_neon_circle(md, gd, gx1 - ox, gy, 10 * s, gcol, ox, oy, gx_scale, gy_scale, s)
        lw = sub_font.getlength(label) if hasattr(sub_font, "getlength") else 34
        pill_w = lw + 26 * s
        pill_h = 30 * s
        pmx = (gx0 + gx1) * 0.5
        md.rounded_rectangle(
            (pmx - pill_w * 0.5, gy0 - pill_h * 0.5, pmx + pill_w * 0.5, gy0 + pill_h * 0.5),
            radius=max(6, int(14 * s)),
            fill=(10, 16, 30),
            outline=gcol,
            width=max(2, int(3 * s)),
        )
        md.text((pmx, gy0), label, font=sub_font, fill=(255, 255, 255), anchor="mm")

    if not floor_shattered:
        floor_col = _blend_rgb(
            (130, 238, 255), (255, 110, 90), max(0.0, pressure_frac - 0.55) * 1.8
        )
        md.line(
            (hop_l + ox, hop_b + oy, hop_r + ox, hop_b + oy),
            fill=floor_col,
            width=max(4, int(12 * s)),
        )
        md.line(
            (hop_l + ox, hop_b - 3 * s + oy, hop_r + ox, hop_b - 3 * s + oy),
            fill=(235, 252, 255),
            width=max(1, int(3 * s)),
        )
        gd.line(
            (
                (hop_l + ox) * gx_scale,
                (hop_b + oy) * gy_scale,
                (hop_r + ox) * gx_scale,
                (hop_b + oy) * gy_scale,
            ),
            fill=floor_col,
            width=max(2, int(14 * s * gx_scale)),
        )

        crack_counts = (0, 3, 6, 10, 14)
        n_cracks = crack_counts[max(0, min(4, crack_stage))]
        if n_cracks > 0:
            for pts in floor_cracks[:n_cracks]:
                shifted = [(px + ox, py + oy) for px, py in pts]
                md.line(shifted, fill=(235, 252, 255), width=max(1, int(2.6 * s)))
                gd.line(
                    [(px * gx_scale, py * gy_scale) for px, py in shifted],
                    fill=(140, 244, 255),
                    width=max(1, int(3 * s * gx_scale)),
                )

        bar_w = (hop_r - hop_l) * 0.72
        bar_h = 20 * s
        bx0 = cx - bar_w * 0.5 + ox
        by0 = hop_b + 26 * s + oy
        md.rounded_rectangle(
            (bx0, by0, bx0 + bar_w, by0 + bar_h),
            radius=max(4, int(10 * s)),
            fill=(14, 20, 36),
            outline=floor_col,
            width=max(1, int(2.5 * s)),
        )
        fill_w = max(8 * s, bar_w * min(1.0, pressure_frac))
        bar_fill = (
            (56, 232, 255)
            if pressure_frac < 0.5
            else ((255, 204, 77) if pressure_frac < 0.8 else (255, 88, 96))
        )
        md.rounded_rectangle(
            (bx0 + 2 * s, by0 + 2 * s, bx0 + fill_w - 2 * s, by0 + bar_h - 2 * s),
            radius=max(3, int(8 * s)),
            fill=bar_fill,
        )
        p_txt = f"GLASS PRESSURE {int(min(100, pressure_frac * 100))}%"
        pw = sub_font.getlength(p_txt) if hasattr(sub_font, "getlength") else 140
        md.text((cx - pw * 0.5 + ox, by0 + bar_h + 6 * s), p_txt, font=sub_font, fill=bar_fill)
    else:
        for sh in shards:
            ca, sa = math.cos(sh.angle), math.sin(sh.angle)
            sz = sh.size
            poly = [
                (sh.x + ca * sz + ox, sh.y + sa * sz + oy),
                (sh.x - sa * sz * 0.65 + ox, sh.y + ca * sz * 0.65 + oy),
                (sh.x - ca * sz * 0.9 + ox, sh.y - sa * sz * 0.9 + oy),
            ]
            md.polygon(poly, fill=sh.color, outline=(255, 255, 255))
            gd.polygon([(px * gx_scale, py * gy_scale) for px, py in poly], fill=sh.color)
