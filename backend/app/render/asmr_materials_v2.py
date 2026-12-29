"""Phase 5C-2 Material & Press Lab v2 renderer (viscosity, reactor, hydraulic press)."""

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

MATERIAL_V2_MODES: tuple[str, ...] = (
    "viscosity_race",
    "five_elements_reactor",
    "hydraulic_press_2d",
)

_HOOK_DEFAULTS: dict[str, dict[str, str]] = {
    "viscosity_race": {
        "en": "Water vs Honey vs Tar · 6-Liquid Viscosity Race",
        "ja": "水 vs ハチミツ vs タール · 6種液体落下レース",
        "vi": "Nước vs Mật ong vs Nhựa đường · Đua độ nhớt 6 ống",
    },
    "five_elements_reactor": {
        "en": "5 Elements Collide in Reactor · Wait for Convergence",
        "ja": "5元素リアクター衝突 · 完全融合の瞬間",
        "vi": "5 Nguyên tố va chạm lò phản ứng · Chờ hợp nhất",
    },
    "hydraulic_press_2d": {
        "en": "50-Ton Hydraulic Press vs 0% Glass to 100% Slime",
        "ja": "50トン油圧プレス vs ガラス0%〜スライム100%",
        "vi": "Máy ép thủy lực 50 Tấn vs Thủy tinh 0% đến Slime 100%",
    },
}

_FINALE_TEXTS: dict[str, dict[str, str]] = {
    "viscosity_race": {
        "en": "WATER 1ST PLACE!",
        "ja": "1位 WATER 圧勝!",
        "vi": "NƯỚC VỀ ĐÍCH SỐ 1!",
    },
    "five_elements_reactor": {
        "en": "5 ELEMENTS UNITED!",
        "ja": "5元素完全融合!",
        "vi": "5 NGUYÊN TỐ HỢP NHẤT!",
    },
    "hydraulic_press_2d": {
        "en": "SLINGSHOT RELEASE!",
        "ja": "限界弾性リリース!",
        "vi": "BUNG LỰC ĐÀN HỒI!",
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


@dataclass
class _Bubble:
    x: float
    y: float
    vy: float
    r: float
    phase: float
    color: tuple[int, int, int]
    top_y: float


@dataclass
class _LightningArc:
    pts: list[tuple[float, float]]
    life: float
    max_life: float
    color: tuple[int, int, int]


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


def _text_width(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    return float(font.getlength(text)) if hasattr(font, "getlength") else len(text) * 8.0


def _fit_badge_font(
    labels: list[str],
    max_text_w: float,
    start_size: int,
    language: str,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max(8, start_size)
    while size > 8:
        font = _load_font_fallback(language, size)
        longest = max(_text_width(font, lb) for lb in labels)
        if longest <= max_text_w:
            return font
        size -= 1
    return _load_font_fallback(language, 8)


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
        hx = max(16 * s, (W - hw) * 0.5)
        hy = H * 0.076
        hd.text((hx + 2, hy + 2), hook_text, font=hud_font, fill=(0, 0, 0))
        hd.text((hx, hy), hook_text, font=hud_font, fill=(248, 250, 255))

        sw_len = _text_width(sub_font, stat_txt)
        pill_pad_x, pill_pad_y = 22 * s, 8 * s
        px0 = (W - sw_len) * 0.5 - pill_pad_x
        px1 = (W + sw_len) * 0.5 + pill_pad_x
        py0 = H * 0.122
        py1 = py0 + 32 * s + pill_pad_y * 2
        hd.rounded_rectangle(
            (px0, py0, px1, py1),
            radius=max(6, int(18 * s)),
            fill=(14, 18, 32),
            outline=primary_col,
            width=max(1, int(2.4 * s)),
        )
        hd.text(((W - sw_len) * 0.5, py0 + pill_pad_y), stat_txt, font=sub_font, fill=primary_col)
    return hd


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
    box_h = 118 * s
    x0 = (w_img - box_w) * 0.5
    x1 = x0 + box_w
    y0 = h_img * 0.775
    y1 = y0 + box_h

    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(8, int(22 * s)),
        fill=(12, 16, 28),
        outline=accent,
        width=max(2, int(4.5 * s)),
    )
    draw.text(((w_img - hw) * 0.5, y0 + 18 * s), headline, font=big_font, fill=(255, 255, 255))
    draw.text(((w_img - sw) * 0.5, y0 + 70 * s), subline, font=small_font, fill=accent)


def _add_sparks(
    particles: list[_Particle],
    x: float,
    y: float,
    color: tuple[int, int, int],
    rng: random.Random,
    count: int = 12,
    speed_scale: float = 1.0,
    vy_bias: float = 0.0,
) -> None:
    if len(particles) > 650:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(90.0, 410.0) * speed_scale
        life = rng.uniform(0.24, 0.68)
        particles.append(
            _Particle(
                x=x,
                y=y,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd + vy_bias,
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
    for k in range(145):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(160.0, 660.0) * s
        life = rng.uniform(0.55, 1.35)
        particles.append(
            _Particle(
                x=cx + rng.uniform(-14, 14) * s,
                y=cy + rng.uniform(-14, 14) * s,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(3.2, 7.0) * s,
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


# ---------------------------------------------------------------------------
# Mode 1: viscosity_race
# ---------------------------------------------------------------------------


@dataclass
class _TubeBall:
    idx: int
    name: str
    visc_label: str
    liq_color: tuple[int, int, int]
    x: float
    y: float
    vy: float
    r: float
    drag_k: float
    target_finish_t: float
    wave_h: np.ndarray
    wave_v: np.ndarray
    entered: bool = False
    finished: bool = False
    rank: int = 0
    finish_time_s: float = 0.0
    last_bubble_t: float = -10.0


def _render_viscosity_race(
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
    rng = random.Random(seed if seed is not None else 101)
    language = str(getattr(config, "language", "en") or "en")
    duration_s = max(2.0, float(getattr(config, "duration_s", total_frames / max(1, fps))))
    s = min(W / 1080.0, H / 1920.0)

    hud_font = _get_font(fonts, ("hud", "hud_font"), max(14, int(36 * s)), language)
    sub_font = _get_font(fonts, ("sub", "sub_font"), max(11, int(23 * s)), language)
    finale_font = _get_font(fonts, ("finale", "finale_font"), max(15, int(34 * s)), language)

    lab_l = W * 0.05
    lab_r = W * 0.95
    col_w = (lab_r - lab_l) / 6.0
    tube_pad = max(3.0 * s, col_w * 0.07)

    badge_y0 = H * 0.180
    badge_y1 = H * 0.232
    drop_y = H * 0.268
    liq_top_y = H * 0.315
    finish_y = H * 0.855
    tube_bot_y = int(round(H * 0.875))

    t_finale = duration_s * 0.82
    pace_scale = 24.6 / max(2.2, t_finale)

    # (name, visc_sub, full_label, liquid_rgb, finish_frac, drag_k)
    tube_specs = [
        ("WATER", "1 cP", "WATER 1 cP", (44, 188, 245), 0.20, 1.3),
        ("OIL", "50 cP", "OIL 50", (236, 182, 48), 0.34, 2.2),
        ("GLYCERIN", "1k cP", "GLYCERIN 1k", (62, 224, 188), 0.49, 3.3),
        ("HONEY", "10k cP", "HONEY 10k", (245, 142, 26), 0.65, 4.8),
        ("SYRUP", "50k cP", "SYRUP 50k", (196, 56, 78), 0.81, 6.8),
        ("TAR", "100k cP", "TAR 100k", (74, 52, 102), 0.96, 9.2),
    ]
    top_words = [sp[0] for sp in tube_specs]
    sub_words = [sp[1] for sp in tube_specs]
    top_font = _fit_badge_font(top_words, col_w - 14 * s, max(10, int(19 * s)), language)
    sub_badge_font = _fit_badge_font(sub_words, col_w - 14 * s, max(9, int(15 * s)), language)
    rank_font = _fit_badge_font(["1ST", "0.0s"], col_w - 16 * s, max(10, int(18 * s)), language)

    n_wave = 24
    ball_r = min(col_w * 0.26, 28.0 * s)
    tubes: list[_TubeBall] = []
    for idx, (nm, vsub, _full, lcol, ffrac, drg) in enumerate(tube_specs):
        cx_t = lab_l + (idx + 0.5) * col_w
        tubes.append(
            _TubeBall(
                idx=idx,
                name=nm,
                visc_label=vsub,
                liq_color=lcol,
                x=cx_t,
                y=drop_y,
                vy=0.0,
                r=ball_r,
                drag_k=drg,
                target_finish_t=max(0.45, t_finale * ffrac),
                wave_h=np.zeros(n_wave, dtype=np.float32),
                wave_v=np.zeros(n_wave, dtype=np.float32),
            )
        )

    # Pre-render static test tubes + depth rulers + translucent liquid bodies
    static_bg = bg_img.copy()
    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)
    static_glow = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
    sd = ImageDraw.Draw(static_bg)
    sgd = ImageDraw.Draw(static_glow)

    # Depth ruler lines behind tubes
    ruler_levels = [
        (0.25, "25%"),
        (0.50, "50%"),
        (0.75, "75%"),
        (1.00, "FINISH"),
    ]
    for frac, rlbl in ruler_levels:
        ry = liq_top_y + (finish_y - liq_top_y) * frac
        lcol = pal["accent"] if frac >= 0.99 else pal["grid"]
        lw = max(2, int(3 * s)) if frac >= 0.99 else max(1, int(1.5 * s))
        sd.line((lab_l, ry, lab_r, ry), fill=lcol, width=lw)
        sd.text((lab_l + 4 * s, ry - 18 * s), rlbl, font=sub_badge_font, fill=lcol)

    static_arr = np.asarray(static_bg, dtype=np.uint8).copy()
    wave_band_top = max(0, int(round(liq_top_y - 22 * s)))
    wave_band_bot = min(tube_bot_y, int(round(liq_top_y + 22 * s)))
    yy_band = np.arange(wave_band_top, wave_band_bot, dtype=np.float32)[:, None]

    tube_spans: list[tuple[int, int, np.ndarray, np.ndarray]] = []
    for tb in tubes:
        tl = int(round(lab_l + tb.idx * col_w + tube_pad))
        tr = int(round(lab_l + (tb.idx + 1) * col_w - tube_pad))
        tw = max(16, tr - tl)
        l_rgb = np.array(tb.liq_color, dtype=np.float32)
        if wave_band_bot < tube_bot_y:
            roi_low = static_arr[wave_band_bot:tube_bot_y, tl:tr].astype(np.float32)
            # Deeper tint toward bottom
            h_low = tube_bot_y - wave_band_bot
            depth_fade = np.linspace(0.54, 0.38, h_low, dtype=np.float32)[:, None, None]
            blended = roi_low * (1.0 - depth_fade) + l_rgb[None, None, :] * depth_fade
            static_arr[wave_band_bot:tube_bot_y, tl:tr] = np.clip(blended, 0, 255).astype(np.uint8)
        wx_idx = np.linspace(0.0, float(n_wave - 1), tw, dtype=np.float32)
        tube_spans.append((tl, tr, wx_idx, l_rgb))

    static_tubes_img = Image.fromarray(static_arr, mode="RGB")
    sd = ImageDraw.Draw(static_tubes_img)
    for tb in tubes:
        tl = lab_l + tb.idx * col_w + tube_pad
        tr = lab_l + (tb.idx + 1) * col_w - tube_pad
        # Glass tube outline & top pill badge
        sd.rounded_rectangle(
            (tl, liq_top_y - 36 * s, tr, tube_bot_y),
            radius=max(6, int(14 * s)),
            outline=_blend_rgb(tb.liq_color, (235, 248, 255), 0.45),
            width=max(2, int(2.6 * s)),
        )
        sd.rounded_rectangle(
            (tl, badge_y0, tr, badge_y1),
            radius=max(5, int(12 * s)),
            fill=_blend_rgb(pal["bg_edge"], tb.liq_color, 0.28),
            outline=tb.liq_color,
            width=max(1, int(2.4 * s)),
        )
        sgd.rounded_rectangle(
            (tl * gx_scale, badge_y0 * gy_scale, tr * gx_scale, badge_y1 * gy_scale),
            radius=max(2, int(10 * s * gx_scale)),
            outline=tb.liq_color,
            width=max(1, int(2.5 * s * gx_scale)),
        )
        tw1 = _text_width(top_font, tb.name)
        tw2 = _text_width(sub_badge_font, tb.visc_label)
        bh = badge_y1 - badge_y0
        sd.text(
            (tb.x - tw1 * 0.5, badge_y0 + bh * 0.14), tb.name, font=top_font, fill=(255, 255, 255)
        )
        sd.text(
            (tb.x - tw2 * 0.5, badge_y0 + bh * 0.54),
            tb.visc_label,
            font=sub_badge_font,
            fill=_blend_rgb(tb.liq_color, (255, 255, 255), 0.65),
        )

    static_tubes_arr = np.asarray(static_tubes_img, dtype=np.uint8)
    wave_grid_n = np.arange(n_wave, dtype=np.float32)

    dt_frame = 1.0 / float(fps)
    substeps = 6
    dt_sub = dt_frame / float(substeps)
    g_air = 920.0 * s * (pace_scale**1.1)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bubbles: list[_Bubble] = []
    rank_order: list[_TubeBall] = []
    bounces = 0
    rings_broken = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    note_cursor = 0
    ring_colors = pal.get("ring_colors", [pal["primary"], pal["secondary"], pal["accent"]])

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.85

        for sub_idx in range(substeps):
            t_sub = t_frame + sub_idx * dt_sub

            for tb in tubes:
                # 1D meniscus wave update inside each tube
                lap = np.roll(tb.wave_h, -1) - 2.0 * tb.wave_h + np.roll(tb.wave_h, 1)
                lap[0] = tb.wave_h[1] - tb.wave_h[0]
                lap[-1] = tb.wave_h[-2] - tb.wave_h[-1]
                tb.wave_v += (160.0 * lap - 2.4 * tb.wave_v - 12.0 * tb.wave_h) * dt_sub
                tb.wave_h += tb.wave_v * dt_sub
                tb.wave_h = np.clip(tb.wave_h, -18.0 * s, 18.0 * s)

                if tb.y + tb.r < liq_top_y:
                    tb.vy += g_air * dt_sub
                else:
                    if not tb.entered:
                        tb.entered = True
                        bounces += 1
                        tb.wave_v[n_wave // 2 - 3 : n_wave // 2 + 4] += 110.0 * s
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=tb.x / W,
                                intensity=0.82,
                                foley="bubble_bloop",
                            )
                        )
                        note_cursor += 1
                        _add_sparks(particles, tb.x, liq_top_y, tb.liq_color, rng, 7, s)

                    # Stokes + quadratic drag calibrated to target_finish_t
                    if not tb.finished:
                        rem_t = max(0.08, tb.target_finish_t - t_sub)
                        req_v = max(6.0 * s, (finish_y - tb.r - tb.y) / rem_t)
                        tb.vy += (req_v - tb.vy) * min(
                            1.0, dt_sub * (8.0 / max(1.0, tb.drag_k * 0.4))
                        )
                    else:
                        tb.vy *= 0.7

                    # Rising air bubbles proportional to fluidity
                    bub_int = 0.22 * (tb.drag_k / 1.5)
                    if (
                        (not tb.finished)
                        and (t_sub - tb.last_bubble_t >= bub_int)
                        and len(bubbles) < 95
                    ):
                        tb.last_bubble_t = t_sub
                        bubbles.append(
                            _Bubble(
                                x=tb.x + rng.uniform(-tb.r * 0.5, tb.r * 0.5),
                                y=tb.y - tb.r * 0.4,
                                vy=-rng.uniform(80.0, 170.0) * s / max(1.0, tb.drag_k * 0.35),
                                r=rng.uniform(2.8, 6.5) * s,
                                phase=rng.uniform(0.0, math.tau),
                                color=_blend_rgb(tb.liq_color, (255, 255, 255), 0.55),
                                top_y=liq_top_y + 4 * s,
                            )
                        )

                tb.y += tb.vy * dt_sub
                if tb.y >= finish_y - tb.r and not tb.finished:
                    tb.y = finish_y - tb.r
                    tb.vy = 0.0
                    tb.finished = True
                    tb.rank = len(rank_order) + 1
                    tb.finish_time_s = t_sub
                    rank_order.append(tb)
                    bounces += 1
                    rings_broken += 1
                    events.append(
                        AudioEvent(
                            time_s=t_sub,
                            note_idx=note_cursor,
                            x_norm=tb.x / W,
                            intensity=0.92,
                            is_chord=(tb.rank == 1),
                            foley="gate_chime" if tb.rank == 1 else "bubble_bloop",
                        )
                    )
                    note_cursor += 1
                    _add_sparks(particles, tb.x, finish_y, tb.liq_color, rng, 14, s)

            if not finale_triggered and t_sub >= t_finale:
                for tb in tubes:
                    if not tb.finished:
                        tb.y = finish_y - tb.r
                        tb.vy = 0.0
                        tb.finished = True
                        tb.rank = len(rank_order) + 1
                        tb.finish_time_s = t_sub
                        rank_order.append(tb)
                        rings_broken += 1
                finale_triggered = True
                finale_t_start = t_sub
                shake_mag = _trigger_finale(
                    W * 0.5,
                    finish_y - 40 * s,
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

        if finale_triggered and frame_idx % 8 == 0 and (t_frame - finale_t_start) < 3.5:
            _add_sparks(
                particles,
                lab_l + rng.uniform(0.1, 0.9) * (lab_r - lab_l),
                finish_y - rng.uniform(40, 240) * s,
                ring_colors[frame_idx % len(ring_colors)],
                rng,
                12,
                s,
            )

        alive_bub: list[_Bubble] = []
        for bb in bubbles:
            bb.y += bb.vy * dt_frame
            bb.phase += 6.0 * dt_frame
            if bb.y > bb.top_y:
                alive_bub.append(bb)
        bubbles = alive_bub

        alive_pts: list[_Particle] = []
        for pt in particles:
            pt.life -= dt_frame
            if pt.life > 0:
                pt.x += pt.vx * dt_frame
                pt.y += pt.vy * dt_frame
                pt.vy += 300.0 * s * dt_frame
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

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0

        frame_arr = static_tubes_arr.copy()
        surf_curves: list[tuple[int, int, np.ndarray]] = []
        for tb, (tl, tr, wx_idx, l_rgb) in zip(tubes, tube_spans, strict=True):
            s_px = liq_top_y + np.interp(wx_idx, wave_grid_n, tb.wave_h)
            surf_curves.append((tl, tr, s_px))
            mask = yy_band >= s_px[None, :]
            roi = frame_arr[wave_band_top:wave_band_bot, tl:tr].astype(np.float32)
            blended = roi * 0.44 + l_rgb[None, None, :] * 0.56
            frame_arr[wave_band_top:wave_band_bot, tl:tr] = np.clip(
                np.where(mask[:, :, None], blended, roi), 0, 255
            ).astype(np.uint8)

        main_img = Image.fromarray(frame_arr, mode="RGB")
        glow_img = static_glow.copy()
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Meniscus lines & balls & finish badges
        ords = {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH", 6: "6TH"}
        for tb, (tl, tr, s_px) in zip(tubes, surf_curves, strict=True):
            m_pts = [
                (float(tl + i + ox), float(s_px[i] + oy))
                for i in range(0, len(s_px), max(1, len(s_px) // 8))
            ]
            m_pts.append((float(tr - 1 + ox), float(s_px[-1] + oy)))
            md.line(
                m_pts, fill=_blend_rgb(tb.liq_color, (255, 255, 255), 0.5), width=max(2, int(3 * s))
            )

            # Steel sphere with crisp metallic highlight
            sx, sy = tb.x + ox, tb.y + oy
            md.ellipse(
                (sx - tb.r, sy - tb.r, sx + tb.r, sy + tb.r),
                fill=(152, 176, 206),
                outline=(235, 246, 255),
                width=max(1, int(2 * s)),
            )
            md.ellipse(
                (sx - tb.r * 0.5, sy - tb.r * 0.5, sx + tb.r * 0.1, sy + tb.r * 0.1),
                fill=(235, 246, 255),
            )
            gd.ellipse(
                (
                    (sx - tb.r * 1.2) * gx_scale,
                    (sy - tb.r * 1.2) * gy_scale,
                    (sx + tb.r * 1.2) * gx_scale,
                    (sy + tb.r * 1.2) * gy_scale,
                ),
                fill=_blend_rgb((0, 0, 0), tb.liq_color, 0.55),
            )

            # Live finish rank & time badge above tube bottom
            if tb.finished:
                rk_txt = ords.get(tb.rank, f"{tb.rank}TH")
                tm_txt = f"{tb.finish_time_s:.1f}s"
                rw1 = _text_width(rank_font, rk_txt)
                rw2 = _text_width(rank_font, tm_txt)
                ry_box = finish_y - tb.r * 2.5 - 50 * s
                rk_col = pal["accent"] if tb.rank == 1 else (232, 242, 255)
                md.rounded_rectangle(
                    (tl + 4 * s, ry_box, tr - 4 * s, ry_box + 46 * s),
                    radius=max(4, int(8 * s)),
                    fill=(12, 16, 28),
                    outline=rk_col,
                    width=max(1, int(1.8 * s)),
                )
                md.text((tb.x - rw1 * 0.5, ry_box + 4 * s), rk_txt, font=rank_font, fill=rk_col)
                md.text(
                    (tb.x - rw2 * 0.5, ry_box + 23 * s),
                    tm_txt,
                    font=rank_font,
                    fill=(215, 226, 245),
                )

        for bb in bubbles:
            bx_o = bb.x + math.sin(bb.phase) * 3.5 * s + ox
            by_o = bb.y + oy
            md.ellipse((bx_o - bb.r, by_o - bb.r, bx_o + bb.r, by_o + bb.r), outline=bb.color)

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

        lead_name = rank_order[0].name if rank_order else "WATER"
        stat_txt = f"FINISHED {len(rank_order)}/6   ·   1ST: {lead_name}"
        hd = _draw_hud(final_img, W, H, s, hook_text, stat_txt, pal["primary"], hud_font, sub_font)
        if finale_triggered:
            lb_sub = " · ".join(f"{tb.rank}:{tb.name}" for tb in rank_order[:3])
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                finale_headline,
                lb_sub or "1ST WATER · 6TH TAR",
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

    winner_str = f"{rank_order[0].name} 1ST" if rank_order else "WATER 1ST"
    return {
        "events": events,
        "bounces": max(1, bounces),
        "rings_broken": max(1, rings_broken),
        "winner": winner_str,
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 2: five_elements_reactor
# ---------------------------------------------------------------------------


@dataclass
class _ReactorBall:
    name: str
    color: tuple[int, int, int]
    x: float
    y: float
    vx: float
    vy: float
    r: float
    drop_time: float
    active: bool = False
    trail: list[tuple[float, float]] = field(default_factory=list)


def _render_five_elements_reactor(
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
    rng = random.Random(seed if seed is not None else 202)
    language = str(getattr(config, "language", "en") or "en")
    duration_s = max(2.0, float(getattr(config, "duration_s", total_frames / max(1, fps))))
    s = min(W / 1080.0, H / 1920.0)

    hud_font = _get_font(fonts, ("hud", "hud_font"), max(14, int(36 * s)), language)
    sub_font = _get_font(fonts, ("sub", "sub_font"), max(11, int(23 * s)), language)
    finale_font = _get_font(fonts, ("finale", "finale_font"), max(15, int(34 * s)), language)

    cx = W * 0.5
    cy = H * 0.485
    reactor_r = min(W * 0.41, H * 0.27)
    bar_l = W * 0.14
    bar_r = W * 0.86
    bar_y0 = H * 0.79
    bar_y1 = H * 0.822

    t_finale = duration_s * 0.82
    pace_scale = 24.6 / max(2.2, t_finale)

    elem_specs = [
        ("FIRE", (255, 92, 36), 0.04, -220.0),
        ("WATER", (56, 198, 255), 0.14, 240.0),
        ("ICE", (162, 242, 255), 0.24, -190.0),
        ("LIGHTNING", (255, 226, 72), 0.34, 210.0),
        ("EARTH", (116, 224, 96), 0.44, -140.0),
    ]
    ball_r = max(14.0 * s, reactor_r * 0.115)
    lbl_font = _fit_badge_font(["LIGHTNING"], ball_r * 1.65, max(9, int(16 * s)), language)

    balls: list[_ReactorBall] = []
    for idx, (nm, col, df, vx0) in enumerate(elem_specs):
        balls.append(
            _ReactorBall(
                name=nm,
                color=col,
                x=cx + (idx - 2) * 26.0 * s,
                y=cy - reactor_r + ball_r + 12.0 * s,
                vx=vx0 * s * max(1.0, pace_scale * 0.45),
                vy=210.0 * s * max(1.0, pace_scale * 0.45),
                r=ball_r,
                drop_time=t_finale * df,
            )
        )

    static_bg = bg_img.copy()
    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)
    static_glow = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))

    sd = ImageDraw.Draw(static_bg)
    sgd = ImageDraw.Draw(static_glow)
    # Outer alchemy ring & subtle crosshairs
    sd.ellipse(
        (
            cx - reactor_r - 12 * s,
            cy - reactor_r - 12 * s,
            cx + reactor_r + 12 * s,
            cy + reactor_r + 12 * s,
        ),
        outline=pal["grid"],
        width=max(2, int(4 * s)),
    )
    sd.ellipse(
        (cx - reactor_r, cy - reactor_r, cx + reactor_r, cy + reactor_r),
        outline=pal["primary"],
        width=max(2, int(6 * s)),
    )
    sgd.ellipse(
        (
            (cx - reactor_r) * gx_scale,
            (cy - reactor_r) * gy_scale,
            (cx + reactor_r) * gx_scale,
            (cy + reactor_r) * gy_scale,
        ),
        outline=pal["primary"],
        width=max(2, int(8 * s * gx_scale)),
    )

    dt_frame = 1.0 / float(fps)
    substeps = 6
    dt_sub = dt_frame / float(substeps)
    gravity = 540.0 * s * max(1.0, pace_scale * 0.45)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    arcs: list[_LightningArc] = []
    charge = 0.0
    bounces = 0
    rings_broken = 0
    shake_mag = 0.0
    wall_flash = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    note_cursor = 0
    ring_colors = pal.get("ring_colors", [pal["primary"], pal["secondary"], pal["accent"]])

    def _spawn_arc(x0: float, y0: float, x1: float, y1: float, col: tuple[int, int, int]) -> None:
        pts = [(x0, y0)]
        for k in range(1, 5):
            t_k = k / 5.0
            mx = x0 + (x1 - x0) * t_k + rng.uniform(-22, 22) * s
            my = y0 + (y1 - y0) * t_k + rng.uniform(-22, 22) * s
            pts.append((mx, my))
        pts.append((x1, y1))
        arcs.append(_LightningArc(pts=pts, life=0.22, max_life=0.22, color=col))

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.85
        wall_flash *= 0.86

        for sub_idx in range(substeps):
            t_sub = t_frame + sub_idx * dt_sub

            for b in balls:
                if not b.active:
                    if t_sub >= b.drop_time:
                        b.active = True
                        bounces += 1
                        events.append(
                            AudioEvent(
                                time_s=t_sub,
                                note_idx=note_cursor,
                                x_norm=b.x / W,
                                intensity=0.84,
                                foley="gate_chime",
                            )
                        )
                        note_cursor += 1
                        _add_sparks(particles, b.x, b.y, b.color, rng, 10, s)
                    continue

                if not finale_triggered:
                    # Gentle swirl + gravity keeps collisions lively
                    dx_c, dy_c = b.x - cx, b.y - cy
                    b.vy += gravity * dt_sub
                    b.vx += (-dy_c * 0.45) * dt_sub
                    b.vy += (dx_c * 0.45) * dt_sub
                else:
                    # Converge toward center portal!
                    b.vx += (cx - b.x) * 18.0 * dt_sub
                    b.vy += (cy - b.y) * 18.0 * dt_sub
                    b.vx *= 0.94
                    b.vy *= 0.94

                spd = math.hypot(b.vx, b.vy)
                max_v = 760.0 * s * max(1.0, pace_scale * 0.5)
                if spd > max_v:
                    b.vx *= max_v / spd
                    b.vy *= max_v / spd

                b.x += b.vx * dt_sub
                b.y += b.vy * dt_sub

                # Circular reactor wall bounce
                dx, dy = b.x - cx, b.y - cy
                dist = math.hypot(dx, dy)
                lim = reactor_r - b.r
                if dist >= lim and dist > 1e-4:
                    nx, ny = dx / dist, dy / dist
                    b.x = cx + nx * lim
                    b.y = cy + ny * lim
                    vn = b.vx * nx + b.vy * ny
                    if vn > 0:
                        b.vx -= 1.96 * vn * nx
                        b.vy -= 1.96 * vn * ny
                        # Maintain lively speed
                        if math.hypot(b.vx, b.vy) < 260.0 * s:
                            b.vx *= 1.18
                            b.vy *= 1.18
                        bounces += 1
                        wall_flash = 0.75
                        charge = min(99.0, charge + 2.4)
                        if sub_idx == 0:
                            events.append(
                                AudioEvent(
                                    time_s=t_sub,
                                    note_idx=note_cursor,
                                    x_norm=b.x / W,
                                    intensity=0.76,
                                    foley="tile_flip",
                                )
                            )
                            note_cursor += 1

            # Element-to-element collisions -> Reactions!
            if not finale_triggered:
                for i in range(len(balls)):
                    bi = balls[i]
                    if not bi.active:
                        continue
                    for j in range(i + 1, len(balls)):
                        bj = balls[j]
                        if not bj.active:
                            continue
                        dx = bj.x - bi.x
                        dy = bj.y - bi.y
                        dist = math.hypot(dx, dy)
                        min_d = bi.r + bj.r
                        if dist < min_d and dist > 1e-4:
                            nx, ny = dx / dist, dy / dist
                            overlap = (min_d - dist) * 0.5
                            bi.x -= nx * overlap
                            bi.y -= ny * overlap
                            bj.x += nx * overlap
                            bj.y += ny * overlap
                            rvx = bj.vx - bi.vx
                            rvy = bj.vy - bi.vy
                            vn = rvx * nx + rvy * ny
                            if vn < 0:
                                imp = -vn * 1.02
                                bi.vx -= imp * nx
                                bi.vy -= imp * ny
                                bj.vx += imp * nx
                                bj.vy += imp * ny
                                mx, my = 0.5 * (bi.x + bj.x), 0.5 * (bi.y + bj.y)
                                pair = {bi.name, bj.name}
                                if "LIGHTNING" in pair:
                                    fol = "electric_zap"
                                    _spawn_arc(bi.x, bi.y, bj.x, bj.y, (255, 240, 96))
                                    _add_sparks(particles, mx, my, (255, 232, 92), rng, 12, s)
                                elif "ICE" in pair:
                                    fol = "ice_crack"
                                    _add_sparks(particles, mx, my, (175, 246, 255), rng, 12, s)
                                elif "FIRE" in pair:
                                    fol = "lava_sizzle"
                                    _add_sparks(particles, mx, my, (255, 132, 48), rng, 12, s)
                                else:
                                    fol = "bubble_bloop"
                                    _add_sparks(particles, mx, my, (140, 235, 255), rng, 10, s)
                                bounces += 1
                                rings_broken += 1
                                charge = min(99.0, charge + 6.5)
                                events.append(
                                    AudioEvent(
                                        time_s=t_sub,
                                        note_idx=note_cursor,
                                        x_norm=mx / W,
                                        intensity=0.88,
                                        is_chord=True,
                                        foley=fol,
                                    )
                                )
                                note_cursor += 1

            # Ensure charge reaches 100% smoothly at t_finale
            if not finale_triggered:
                charge = max(charge, min(99.0, (t_sub / max(0.4, t_finale)) * 100.0))
                if t_sub >= t_finale:
                    charge = 100.0
                    finale_triggered = True
                    finale_t_start = t_sub
                    wall_flash = 1.0
                    shake_mag = _trigger_finale(
                        cx,
                        cy,
                        [b.color for b in balls],
                        particles,
                        shockwaves,
                        events,
                        t_sub,
                        s,
                        W,
                        rng,
                        foley="electric_zap",
                    )
                    for k_a in range(5):
                        b_a = balls[k_a]
                        _spawn_arc(b_a.x, b_a.y, cx, cy, b_a.color)
                    bounces += 1

        if finale_triggered and frame_idx % 8 == 0 and (t_frame - finale_t_start) < 3.5:
            _spawn_arc(
                cx + rng.uniform(-reactor_r * 0.65, reactor_r * 0.65),
                cy + rng.uniform(-reactor_r * 0.65, reactor_r * 0.65),
                cx,
                cy,
                ring_colors[frame_idx % len(ring_colors)],
            )

        for b in balls:
            if b.active:
                b.trail.append((b.x, b.y))
                if len(b.trail) > 10:
                    b.trail.pop(0)

        alive_arcs: list[_LightningArc] = []
        for ac in arcs:
            ac.life -= dt_frame
            if ac.life > 0:
                alive_arcs.append(ac)
        arcs = alive_arcs

        alive_pts: list[_Particle] = []
        for pt in particles:
            pt.life -= dt_frame
            if pt.life > 0:
                pt.x += pt.vx * dt_frame
                pt.y += pt.vy * dt_frame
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

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        main_img = static_bg.copy()
        glow_img = static_glow.copy()
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Rotating alchemy rune arcs
        ang_rune = t_frame * 0.9
        for k_r in range(4):
            a0 = math.degrees(ang_rune + k_r * (math.pi * 0.5))
            r_in = reactor_r * 0.72
            md.arc(
                (cx - r_in + ox, cy - r_in + oy, cx + r_in + ox, cy + r_in + oy),
                start=a0,
                end=a0 + 48,
                fill=_blend_rgb(pal["grid"], pal["accent"], wall_flash * 0.7),
                width=max(2, int(3 * s)),
            )

        # Central Convergence Portal Core
        core_r = (22.0 + 18.0 * (charge / 100.0)) * s
        core_col = pal["accent"] if finale_triggered else pal["secondary"]
        md.ellipse(
            (cx - core_r + ox, cy - core_r + oy, cx + core_r + ox, cy + core_r + oy),
            fill=_blend_rgb(pal["bg_edge"], core_col, 0.35 + 0.4 * (charge / 100.0)),
            outline=core_col,
            width=max(2, int(3 * s)),
        )
        gd.ellipse(
            (
                (cx - core_r * 1.4 + ox) * gx_scale,
                (cy - core_r * 1.4 + oy) * gy_scale,
                (cx + core_r * 1.4 + ox) * gx_scale,
                (cy + core_r * 1.4 + oy) * gy_scale,
            ),
            fill=core_col,
        )

        # Lightning arcs
        for ac in arcs:
            a_pts = [(px + ox, py + oy) for px, py in ac.pts]
            md.line(a_pts, fill=ac.color, width=max(2, int(3.5 * s)))
            gd.line(
                [(px * gx_scale, py * gy_scale) for px, py in a_pts],
                fill=ac.color,
                width=max(1, int(4 * s * gx_scale)),
            )

        # Trails & 5 Elemental Spheres with crisp labels
        for b in balls:
            if not b.active:
                continue
            for idx_t, (tx, ty) in enumerate(b.trail):
                frac = (idx_t + 1) / max(1, len(b.trail))
                tr = b.r * 0.45 * frac
                md.ellipse(
                    (tx - tr + ox, ty - tr + oy, tx + tr + ox, ty + tr + oy),
                    fill=_blend_rgb(pal["bg_edge"], b.color, frac * 0.45),
                )
            bx, by = b.x + ox, b.y + oy
            md.ellipse(
                (bx - b.r, by - b.r, bx + b.r, by + b.r),
                fill=_blend_rgb(pal["bg_edge"], b.color, 0.72),
                outline=(248, 250, 255),
                width=max(2, int(2.6 * s)),
            )
            gd.ellipse(
                (
                    (bx - b.r * 1.3) * gx_scale,
                    (by - b.r * 1.3) * gy_scale,
                    (bx + b.r * 1.3) * gx_scale,
                    (by + b.r * 1.3) * gy_scale,
                ),
                fill=_blend_rgb((0, 0, 0), b.color, 0.55),
            )
            lw = _text_width(lbl_font, b.name)
            txt_col = (12, 16, 28) if b.name in ("LIGHTNING", "ICE") else (255, 255, 255)
            if txt_col == (255, 255, 255):
                md.text((bx - lw * 0.5 + 1, by - 6 * s + 1), b.name, font=lbl_font, fill=(0, 0, 0))
            md.text((bx - lw * 0.5, by - 6 * s), b.name, font=lbl_font, fill=txt_col)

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

        # REACTOR CHARGE 0% -> 100% bar (above finale banner!)
        if not finale_triggered:
            md.rounded_rectangle(
                (bar_l, bar_y0, bar_r, bar_y1),
                radius=max(5, int(12 * s)),
                fill=(14, 18, 32),
                outline=pal["primary"],
                width=max(1, int(2.2 * s)),
            )
            fill_w = max(8 * s, (bar_r - bar_l - 6 * s) * (charge / 100.0))
            bar_col = _blend_rgb(pal["primary"], pal["accent"], charge / 100.0)
            md.rounded_rectangle(
                (bar_l + 3 * s, bar_y0 + 3 * s, bar_l + 3 * s + fill_w, bar_y1 - 3 * s),
                radius=max(4, int(9 * s)),
                fill=bar_col,
            )
            c_txt = f"REACTOR CHARGE {int(round(charge))}%"
            cw = _text_width(sub_font, c_txt)
            md.text(((W - cw) * 0.5, bar_y0 - 28 * s), c_txt, font=sub_font, fill=(245, 250, 255))

        bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
            (W, H), Image.Resampling.BILINEAR
        )
        final_img = ImageChops.add(main_img, bloom_up)

        active_cnt = sum(1 for b in balls if b.active)
        stat_txt = f"ELEMENTS {active_cnt}/5   ·   CHARGE {int(round(charge))}%"
        hd = _draw_hud(final_img, W, H, s, hook_text, stat_txt, pal["primary"], hud_font, sub_font)
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                finale_headline,
                f"PORTAL CONVERGENCE · {bounces} REACTIONS",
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
        "winner": "5 ELEMENTS",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


# ---------------------------------------------------------------------------
# Mode 3: hydraulic_press_2d
# ---------------------------------------------------------------------------


@dataclass
class _Specimen:
    idx: int
    pct_lbl: str
    mat_lbl: str
    color: tuple[int, int, int]
    cx: float
    base_w: float
    base_h: float
    kind: str  # "glass" | "ceramic" | "rubber" | "putty" | "slime"
    cur_h: float
    cur_w: float
    shattered: bool = False
    cracked: bool = False
    crack_stage: int = 0
    slingshot_y: float = 0.0
    slingshot_vy: float = 0.0
    launched: bool = False


def _render_hydraulic_press(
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
    rng = random.Random(seed if seed is not None else 303)
    language = str(getattr(config, "language", "en") or "en")
    duration_s = max(2.0, float(getattr(config, "duration_s", total_frames / max(1, fps))))
    s = min(W / 1080.0, H / 1920.0)

    hud_font = _get_font(fonts, ("hud", "hud_font"), max(14, int(36 * s)), language)
    sub_font = _get_font(fonts, ("sub", "sub_font"), max(11, int(23 * s)), language)
    finale_font = _get_font(fonts, ("finale", "finale_font"), max(15, int(34 * s)), language)

    frame_l = W * 0.06
    frame_r = W * 0.94
    crown_y = H * 0.245
    anvil_y = H * 0.675
    spec_l = W * 0.105
    spec_r = W * 0.895
    col_w = (spec_r - spec_l) / 5.0
    spec_h0 = H * 0.155
    spec_w0 = col_w * 0.54
    platen_h = 34.0 * s
    platen_start_y = crown_y + 72.0 * s
    platen_contact_y = anvil_y - spec_h0
    platen_min_y = anvil_y - 12.0 * s

    # Pressure gauge bar mounted cleanly between HUD pill and hydraulic crown
    gauge_l = W * 0.16
    gauge_r = W * 0.84
    gauge_y0 = H * 0.188
    gauge_y1 = H * 0.218

    spec_defs = [
        ("0%", "GLASS", (166, 242, 255), "glass"),
        ("25%", "CERAMIC", (128, 178, 255), "ceramic"),
        ("50%", "RUBBER", (255, 96, 162), "rubber"),
        ("80%", "PUTTY", (202, 126, 255), "putty"),
        ("100%", "SLIME", (142, 255, 96), "slime"),
    ]
    pct_font = _fit_badge_font(
        [d[0] for d in spec_defs], col_w - 14 * s, max(11, int(21 * s)), language
    )
    mat_font = _fit_badge_font(
        [d[1] for d in spec_defs], col_w - 14 * s, max(9, int(16 * s)), language
    )

    specimens: list[_Specimen] = []
    for idx, (plbl, mlbl, col, knd) in enumerate(spec_defs):
        cx_s = spec_l + (idx + 0.5) * col_w
        specimens.append(
            _Specimen(
                idx=idx,
                pct_lbl=plbl,
                mat_lbl=mlbl,
                color=col,
                cx=cx_s,
                base_w=spec_w0,
                base_h=spec_h0,
                kind=knd,
                cur_h=spec_h0,
                cur_w=spec_w0,
                slingshot_y=anvil_y - 24 * s,
            )
        )

    # Pre-render static industrial hydraulic press frame + anvil + specimen pill labels
    static_bg = bg_img.copy()
    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)
    static_glow = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
    sd = ImageDraw.Draw(static_bg)
    sgd = ImageDraw.Draw(static_glow)

    # Left & Right heavy vertical pillars
    pillar_w = 24 * s
    sd.rounded_rectangle(
        (frame_l, crown_y, frame_l + pillar_w, anvil_y + 24 * s),
        radius=max(3, int(6 * s)),
        fill=(34, 44, 68),
        outline=pal["primary"],
        width=max(1, int(2.2 * s)),
    )
    sd.rounded_rectangle(
        (frame_r - pillar_w, crown_y, frame_r, anvil_y + 24 * s),
        radius=max(3, int(6 * s)),
        fill=(34, 44, 68),
        outline=pal["primary"],
        width=max(1, int(2.2 * s)),
    )
    # Top hydraulic crown beam + cylinder housings
    sd.rounded_rectangle(
        (frame_l, crown_y, frame_r, crown_y + 34 * s),
        radius=max(5, int(10 * s)),
        fill=(44, 58, 86),
        outline=pal["primary"],
        width=max(2, int(2.6 * s)),
    )
    rod_xs = (W * 0.28, W * 0.72)
    for rx_p in rod_xs:
        sd.rounded_rectangle(
            (rx_p - 24 * s, crown_y + 8 * s, rx_p + 24 * s, crown_y + 58 * s),
            radius=max(3, int(6 * s)),
            fill=(56, 72, 102),
            outline=(188, 214, 242),
            width=max(1, int(2 * s)),
        )
    # Bottom heavy steel anvil
    sd.rounded_rectangle(
        (frame_l, anvil_y, frame_r, anvil_y + 30 * s),
        radius=max(5, int(10 * s)),
        fill=(40, 52, 78),
        outline=pal["primary"],
        width=max(2, int(2.8 * s)),
    )
    sgd.rounded_rectangle(
        (frame_l * gx_scale, anvil_y * gy_scale, frame_r * gx_scale, (anvil_y + 30 * s) * gy_scale),
        radius=max(2, int(8 * s * gx_scale)),
        outline=pal["primary"],
        width=max(1, int(3 * s * gx_scale)),
    )

    # Specimen labels cleanly below anvil (zero overlap with platen or Act 3 banner!)
    lbl_y0 = anvil_y + 38 * s
    lbl_y1 = lbl_y0 + 52 * s
    for sp in specimens:
        bx0 = sp.cx - col_w * 0.45
        bx1 = sp.cx + col_w * 0.45
        sd.rounded_rectangle(
            (bx0, lbl_y0, bx1, lbl_y1),
            radius=max(4, int(10 * s)),
            fill=_blend_rgb(pal["bg_edge"], sp.color, 0.22),
            outline=sp.color,
            width=max(1, int(2.0 * s)),
        )
        pw = _text_width(pct_font, sp.pct_lbl)
        mw = _text_width(mat_font, sp.mat_lbl)
        sd.text((sp.cx - pw * 0.5, lbl_y0 + 5 * s), sp.pct_lbl, font=pct_font, fill=(255, 255, 255))
        sd.text((sp.cx - mw * 0.5, lbl_y0 + 27 * s), sp.mat_lbl, font=mat_font, fill=sp.color)

    dt_frame = 1.0 / float(fps)
    t_finale = duration_s * 0.82
    pace_scale = 24.6 / max(2.2, t_finale)
    platen_y = platen_start_y
    pressure_tons = 0.0

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shards: list[_Shard] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    rings_broken = 0
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    note_cursor = 0
    last_hum_t = -10.0
    last_squish_t = -10.0
    ring_colors = pal.get("ring_colors", [pal["primary"], pal["secondary"], pal["accent"]])

    for frame_idx in range(total_frames):
        t_frame = frame_idx * dt_frame
        shake_mag *= 0.85

        if not finale_triggered:
            prog = min(1.0, t_frame / max(0.4, t_finale))
            if prog < 0.14:
                # Approach descent
                u = prog / 0.14
                platen_y = platen_start_y + (platen_contact_y - platen_start_y) * u
                pressure_tons = 1.5 * u
            else:
                # Heavy compression ramp 1.5 -> 50.0 TONS
                u = (prog - 0.14) / 0.86
                platen_y = platen_contact_y + (platen_min_y - platen_contact_y) * (u**0.92)
                pressure_tons = 1.5 + 48.5 * (u**1.15)

            if prog >= 0.14 and (t_frame - last_hum_t) >= 0.36:
                last_hum_t = t_frame
                bounces += 1
                events.append(
                    AudioEvent(
                        time_s=t_frame,
                        note_idx=note_cursor,
                        x_norm=0.5,
                        intensity=0.72 + 0.20 * (pressure_tons / 50.0),
                        foley="hydraulic_hum",
                    )
                )
                note_cursor += 1

            # Update specimens under platen
            gap_h = max(14.0 * s, anvil_y - platen_y)
            for sp in specimens:
                if sp.kind == "glass" and not sp.shattered:
                    if pressure_tons >= 6.0 and sp.crack_stage == 0:
                        sp.crack_stage = 1
                    if pressure_tons >= 12.0:
                        sp.shattered = True
                        bounces += 1
                        rings_broken += 1
                        shake_mag = max(shake_mag, 8.0 * s)
                        events.append(
                            AudioEvent(
                                time_s=t_frame,
                                note_idx=note_cursor,
                                x_norm=sp.cx / W,
                                intensity=0.95,
                                foley="glass_shatter",
                            )
                        )
                        note_cursor += 1
                        _add_sparks(
                            particles, sp.cx, anvil_y - sp.base_h * 0.5, sp.color, rng, 22, s
                        )
                        for k_sh in range(20):
                            ang_s = rng.uniform(-math.pi, 0.0)
                            spd_s = rng.uniform(110.0, 340.0) * s
                            shards.append(
                                _Shard(
                                    x=sp.cx + rng.uniform(-sp.base_w * 0.4, sp.base_w * 0.4),
                                    y=anvil_y - rng.uniform(10, sp.base_h * 0.8),
                                    vx=math.cos(ang_s) * spd_s,
                                    vy=math.sin(ang_s) * spd_s,
                                    ang=rng.uniform(0.0, math.tau),
                                    omega=rng.uniform(-10.0, 10.0),
                                    size=rng.uniform(6.0, 13.0) * s,
                                    color=(215, 248, 255) if k_sh % 2 == 0 else sp.color,
                                )
                            )
                elif sp.kind == "ceramic" and not sp.shattered:
                    if pressure_tons >= 14.0 and not sp.cracked:
                        sp.cracked = True
                        sp.crack_stage = 1
                        bounces += 1
                        events.append(
                            AudioEvent(
                                time_s=t_frame,
                                note_idx=note_cursor,
                                x_norm=sp.cx / W,
                                intensity=0.88,
                                foley="ice_crack",
                            )
                        )
                        note_cursor += 1
                    if pressure_tons >= 24.0:
                        sp.shattered = True
                        bounces += 1
                        rings_broken += 1
                        shake_mag = max(shake_mag, 7.0 * s)
                        events.append(
                            AudioEvent(
                                time_s=t_frame,
                                note_idx=note_cursor,
                                x_norm=sp.cx / W,
                                intensity=0.92,
                                foley="ice_crack",
                            )
                        )
                        note_cursor += 1
                        _add_sparks(
                            particles, sp.cx, anvil_y - sp.base_h * 0.4, sp.color, rng, 18, s
                        )
                        for _ in range(14):
                            ang_s = rng.uniform(-math.pi, 0.0)
                            spd_s = rng.uniform(80.0, 260.0) * s
                            shards.append(
                                _Shard(
                                    x=sp.cx + rng.uniform(-sp.base_w * 0.35, sp.base_w * 0.35),
                                    y=anvil_y - rng.uniform(8, sp.base_h * 0.7),
                                    vx=math.cos(ang_s) * spd_s,
                                    vy=math.sin(ang_s) * spd_s,
                                    ang=rng.uniform(0.0, math.tau),
                                    omega=rng.uniform(-8.0, 8.0),
                                    size=rng.uniform(7.0, 14.0) * s,
                                    color=sp.color,
                                )
                            )
                elif sp.kind in ("rubber", "putty", "slime") and gap_h < sp.base_h:
                    sp.cur_h = gap_h
                    # Area-preserving lateral bulge (wider neon ribbon for softer putty/slime)
                    bulge_fac = (
                        0.75 if sp.kind == "rubber" else (1.20 if sp.kind == "putty" else 1.55)
                    )
                    ratio = sp.base_h / max(10.0 * s, sp.cur_h)
                    sp.cur_w = min(
                        col_w * 0.96, sp.base_w * (1.0 + bulge_fac * (ratio - 1.0) * 0.55)
                    )
                    if (t_frame - last_squish_t) >= 0.45:
                        last_squish_t = t_frame
                        bounces += 1
                        events.append(
                            AudioEvent(
                                time_s=t_frame,
                                note_idx=note_cursor,
                                x_norm=sp.cx / W,
                                intensity=0.80,
                                foley="rubber_boing" if sp.kind == "rubber" else "slime_squish",
                            )
                        )
                        note_cursor += 1

            # Trigger Act 3 Sudden Piston Slingshot Release at ~82%
            if t_frame >= t_finale:
                finale_triggered = True
                finale_t_start = t_frame
                pressure_tons = 0.0
                rings_broken += 1
                bounces += 1
                shake_mag = _trigger_finale(
                    W * 0.5,
                    anvil_y - 60 * s,
                    [sp.color for sp in specimens],
                    particles,
                    shockwaves,
                    events,
                    t_frame,
                    s,
                    W,
                    rng,
                    foley="rubber_boing",
                )
                for sp in specimens:
                    if sp.kind in ("rubber", "putty", "slime"):
                        sp.launched = True
                        sp.slingshot_y = anvil_y - sp.cur_h * 0.5
                        sp.slingshot_vy = (
                            -rng.uniform(460.0, 740.0) * s * max(1.0, pace_scale * 0.35)
                        )
                        for _ in range(24):
                            ang_d = rng.uniform(-math.pi * 0.85, -math.pi * 0.15)
                            spd_d = rng.uniform(180.0, 620.0) * s
                            particles.append(
                                _Particle(
                                    x=sp.cx + rng.uniform(-sp.cur_w * 0.35, sp.cur_w * 0.35),
                                    y=anvil_y - 20 * s,
                                    vx=math.cos(ang_d) * spd_d,
                                    vy=math.sin(ang_d) * spd_d,
                                    life=rng.uniform(0.55, 1.25),
                                    max_life=1.25,
                                    size=rng.uniform(4.0, 9.0) * s,
                                    color=sp.color,
                                )
                            )
        else:
            # Platen snaps rapidly upward during Act 3 release!
            platen_y += (platen_start_y - platen_y) * min(1.0, dt_frame * 12.0)
            for sp in specimens:
                if sp.launched:
                    sp.slingshot_vy += 980.0 * s * dt_frame
                    sp.slingshot_y += sp.slingshot_vy * dt_frame
                    if sp.slingshot_y > anvil_y - 24 * s:
                        sp.slingshot_y = anvil_y - 24 * s
                        sp.slingshot_vy = -abs(sp.slingshot_vy) * 0.55
            if frame_idx % 8 == 0 and (t_frame - finale_t_start) < 3.5:
                _add_sparks(
                    particles,
                    spec_l + rng.uniform(0.15, 0.9) * (spec_r - spec_l),
                    anvil_y - rng.uniform(40, 240) * s,
                    ring_colors[frame_idx % len(ring_colors)],
                    rng,
                    12,
                    s,
                    vy_bias=-120.0 * s,
                )

        # Update shards, particles, shockwaves
        for sh in shards:
            sh.vy += 880.0 * s * dt_frame
            sh.x += sh.vx * dt_frame
            sh.y += sh.vy * dt_frame
            sh.ang += sh.omega * dt_frame
            if sh.x < frame_l + 28 * s:
                sh.x = frame_l + 28 * s
                sh.vx = abs(sh.vx) * 0.5
            elif sh.x > frame_r - 28 * s:
                sh.x = frame_r - 28 * s
                sh.vx = -abs(sh.vx) * 0.5
            if sh.y > anvil_y - 4 * s:
                sh.y = anvil_y - 4 * s
                sh.vy = -abs(sh.vy) * 0.3
                sh.vx *= 0.82
                sh.omega *= 0.65

        alive_pts: list[_Particle] = []
        for pt in particles:
            pt.life -= dt_frame
            if pt.life > 0:
                pt.x += pt.vx * dt_frame
                pt.y += pt.vy * dt_frame
                pt.vy += 380.0 * s * dt_frame
                alive_pts.append(pt)
        particles = alive_pts

        alive_sw: list[_Shockwave] = []
        for sw in shockwaves:
            sw.life -= dt_frame
            if sw.life > 0:
                prog_sw = 1.0 - sw.life / max(1e-4, sw.max_life)
                sw.r = sw.max_r * (0.12 + 0.88 * prog_sw)
                alive_sw.append(sw)
        shockwaves = alive_sw

        # --- Render Frame ---
        ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.3 else 0.0
        main_img = static_bg.copy()
        glow_img = static_glow.copy()
        md = ImageDraw.Draw(main_img)
        gd = ImageDraw.Draw(glow_img)

        # Live PRESSURE: XX.X / 50.0 TONS HUD gauge
        p_frac = min(1.0, pressure_tons / 50.0)
        g_col = _blend_rgb(pal["primary"], (255, 86, 64), p_frac)
        md.rounded_rectangle(
            (gauge_l, gauge_y0, gauge_r, gauge_y1),
            radius=max(5, int(10 * s)),
            fill=(14, 18, 32),
            outline=g_col,
            width=max(1, int(2.2 * s)),
        )
        fill_gw = max(6 * s, (gauge_r - gauge_l - 6 * s) * p_frac)
        md.rounded_rectangle(
            (gauge_l + 3 * s, gauge_y0 + 3 * s, gauge_l + 3 * s + fill_gw, gauge_y1 - 3 * s),
            radius=max(4, int(7 * s)),
            fill=g_col,
        )
        p_txt = f"PRESSURE: {pressure_tons:4.1f} / 50.0 TONS"
        pw_t = _text_width(sub_font, p_txt)
        md.text(((W - pw_t) * 0.5, gauge_y0 + 4 * s), p_txt, font=sub_font, fill=(255, 255, 255))

        # Dual chrome piston rods + descending glowing crusher platen
        for rx_p in rod_xs:
            md.rectangle(
                (
                    rx_p - 12 * s + ox,
                    crown_y + 34 * s,
                    rx_p + 12 * s + ox,
                    platen_y - platen_h + oy,
                ),
                fill=(188, 212, 236),
                outline=(240, 248, 255),
                width=max(1, int(1.5 * s)),
            )
        pl_l = frame_l + 28 * s + ox
        pl_r = frame_r - 28 * s + ox
        pl_top = platen_y - platen_h + oy
        pl_bot = platen_y + oy
        pl_col = _blend_rgb(pal["primary"], (255, 118, 68), p_frac * 0.75)
        md.rounded_rectangle(
            (pl_l, pl_top, pl_r, pl_bot),
            radius=max(4, int(9 * s)),
            fill=(56, 74, 104),
            outline=pl_col,
            width=max(2, int(3.5 * s)),
        )
        md.line(
            (pl_l + 6 * s, pl_bot - 3 * s, pl_r - 6 * s, pl_bot - 3 * s),
            fill=pl_col,
            width=max(2, int(5 * s)),
        )
        gd.line(
            (pl_l * gx_scale, pl_bot * gy_scale, pl_r * gx_scale, pl_bot * gy_scale),
            fill=pl_col,
            width=max(2, int(6 * s * gx_scale)),
        )

        # Specimens (intact, cracked, squashed/bulging, or launched!)
        for sp in specimens:
            if sp.shattered:
                continue
            if sp.launched:
                # Elastic slingshot blob flying upward!
                bx = sp.cx + ox
                by = sp.slingshot_y + oy
                br = sp.base_w * 0.42
                md.ellipse(
                    (bx - br, by - br * 1.15, bx + br, by + br * 1.15),
                    fill=sp.color,
                    outline=(255, 255, 255),
                )
                gd.ellipse(
                    (
                        (bx - br * 1.3) * gx_scale,
                        (by - br * 1.3) * gy_scale,
                        (bx + br * 1.3) * gx_scale,
                        (by + br * 1.3) * gy_scale,
                    ),
                    fill=_blend_rgb((0, 0, 0), sp.color, 0.6),
                )
                continue

            x0 = sp.cx - sp.cur_w * 0.5 + ox
            x1 = sp.cx + sp.cur_w * 0.5 + ox
            y0 = anvil_y - sp.cur_h + oy
            y1 = anvil_y + oy
            fill_c = _blend_rgb(pal["bg_edge"], sp.color, 0.55)
            rad_r = max(4, int((16 if sp.kind in ("rubber", "putty", "slime") else 6) * s))
            md.rounded_rectangle(
                (x0, y0, x1, y1),
                radius=rad_r,
                fill=fill_c,
                outline=sp.color,
                width=max(2, int(2.6 * s)),
            )
            gd.rounded_rectangle(
                (x0 * gx_scale, y0 * gy_scale, x1 * gx_scale, y1 * gy_scale),
                radius=max(2, int(rad_r * gx_scale)),
                outline=_blend_rgb((0, 0, 0), sp.color, 0.55),
                width=max(1, int(3 * s * gx_scale)),
            )
            if sp.crack_stage > 0:
                md.line(
                    (sp.cx - sp.cur_w * 0.25 + ox, y0 + 6 * s, sp.cx + 4 * s + ox, (y0 + y1) * 0.5),
                    fill=(255, 255, 255),
                    width=max(1, int(2 * s)),
                )
                md.line(
                    (sp.cx + 4 * s + ox, (y0 + y1) * 0.5, sp.cx - 8 * s + ox, y1 - 6 * s),
                    fill=(255, 255, 255),
                    width=max(1, int(2 * s)),
                )

        # Shards, Shockwaves, Particles
        for sh in shards:
            pts_sh = [
                (
                    sh.x + ox + math.cos(sh.ang + k * 2.1) * sh.size,
                    sh.y + oy + math.sin(sh.ang + k * 2.1) * sh.size,
                )
                for k in range(3)
            ]
            md.polygon(pts_sh, fill=sh.color, outline=(255, 255, 255))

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

        intact_cnt = sum(1 for sp in specimens if not sp.shattered)
        stat_txt = f"INTACT {intact_cnt}/5   ·   PEAK 50.0 TONS"
        hd = _draw_hud(final_img, W, H, s, hook_text, stat_txt, pal["primary"], hud_font, sub_font)
        if finale_triggered:
            _draw_finale_banner(
                hd,
                W,
                H,
                s,
                finale_headline,
                "100% SLIME & RUBBER SURVIVED!",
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
        "winner": "100% SLIME",
        "hook_text": hook_text,
        "best_thumb_img": best_thumb_img,
        "finale_triggered": finale_triggered,
    }


def render_material_v2_frames(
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
    """Render Phase 5C-2 Material & Press Lab v2 modes and return AudioEvents + stats."""
    mode = str(getattr(config, "mode", "hydraulic_press_2d") or "hydraulic_press_2d")
    if mode not in MATERIAL_V2_MODES:
        mode = "hydraulic_press_2d"

    lang_key = str(getattr(config, "language", "en") or "en").strip().lower()[:2]
    raw_hook = str(getattr(config, "hook_text", "") or "").strip()
    hook_text = raw_hook or _HOOK_DEFAULTS[mode].get(lang_key, _HOOK_DEFAULTS[mode]["en"])
    finale_headline = _FINALE_TEXTS[mode].get(lang_key, _FINALE_TEXTS[mode]["en"])

    if mode == "viscosity_race":
        return _render_viscosity_race(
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
    if mode == "five_elements_reactor":
        return _render_five_elements_reactor(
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
    return _render_hydraulic_press(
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
