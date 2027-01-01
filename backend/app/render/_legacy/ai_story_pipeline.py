"""Phase 5D AI Visual Story & Quiz Pipeline (Google Flow + Pollinations + Vision Critic + Foley)."""

from __future__ import annotations

import logging
import math
import random
import subprocess
import tempfile
import uuid
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.ai.research import CreativeBlueprint, StoryScenePlan
from app.ai.vision_critic import VisionVerdict, evaluate_visual_asset
from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.paths import SFX_DIR
from app.providers.ai_image import generate_ai_image
from app.providers.google_flow import (
    check_flow_status,
    extract_last_frame,
    generate_flow_image,
    generate_flow_video,
    generate_flow_video_i2v,
)
from app.render.foley_pack import ensure_foley_sfx_pack
from app.render.templates import FONT_DIR, resolve_font_for_language
from app.render.tts import default_voice_for_language, synthesize_tts_with_timings

logger = logging.getLogger(__name__)

_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}


@dataclass
class AIStoryRenderResult:
    """Output summary and telemetry for a rendered AI Visual Story video."""

    output_path: Path
    thumbnail_path: Path
    duration_s: float
    width: int
    height: int
    fps: int
    title: str
    archetype: str
    scenes_report: list[dict[str, Any]]
    flow_credits_used: int
    avg_vision_score: float


def _load_story_font(
    language: str, size: int, bold: bool = True
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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
                FONT_DIR / ("BeVietnamPro-Bold.ttf" if bold else "BeVietnamPro-SemiBold.ttf"),
                FONT_DIR / "BeVietnamPro-SemiBold.ttf",
                Path("C:/Windows/Fonts/segoeuib.ttf"),
                Path("C:/Windows/Fonts/arialbd.ttf"),
            ]
        )
    else:
        candidates.extend(
            [
                Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
                Path("C:/Windows/Fonts/arialbd.ttf"),
                FONT_DIR / "BeVietnamPro-Bold.ttf",
            ]
        )
    candidates.append(resolve_font_for_language("BeVietnamPro-Bold", language=language))
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), max(10, int(size)))
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: float,
    max_lines: int = 3,
) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        tw = draw.textlength(trial, font=font) if hasattr(draw, "textlength") else len(trial) * 14
        if tw <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    return lines[:max_lines]


def _blend(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    tc = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * tc),
        int(c1[1] + (c2[1] - c1[1]) * tc),
        int(c1[2] + (c2[2] - c1[2]) * tc),
    )


def _gradient_bg(
    w: int,
    h: int,
    top_col: tuple[int, int, int],
    bot_col: tuple[int, int, int],
    glow_col: tuple[int, int, int],
    glow_cy: float = 0.48,
) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ty = yy / max(1.0, float(h - 1))
    nx = (xx - w * 0.5) / max(1.0, w * 0.55)
    ny = (yy - h * glow_cy) / max(1.0, h * 0.45)
    radial = np.clip(1.0 - np.sqrt(nx * nx + ny * ny), 0.0, 1.0) ** 1.8

    c_top = np.array(top_col, dtype=np.float32)
    c_bot = np.array(bot_col, dtype=np.float32)
    c_glow = np.array(glow_col, dtype=np.float32)
    arr = c_top[None, None, :] * (1.0 - ty[:, :, None]) + c_bot[None, None, :] * ty[:, :, None]
    arr = arr + c_glow[None, None, :] * (radial[:, :, None] * 0.42)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _draw_lego_block(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    bw: float,
    bh: float,
    col: tuple[int, int, int],
    studs: int = 2,
    s: float = 1.0,
) -> None:
    dark = _blend(col, (10, 14, 24), 0.42)
    light = _blend(col, (255, 255, 255), 0.35)
    draw.rectangle((x0, y0, x0 + bw, y0 + bh), fill=col, outline=dark, width=max(1, int(2 * s)))
    draw.line(
        (x0 + 2 * s, y0 + 2 * s, x0 + bw - 2 * s, y0 + 2 * s), fill=light, width=max(1, int(3 * s))
    )
    if studs > 0:
        sw = max(8 * s, bw / (studs * 2.2))
        sh = max(5 * s, bh * 0.24)
        gap = bw / float(studs)
        for i in range(studs):
            sx = x0 + (i + 0.5) * gap - sw * 0.5
            draw.rectangle(
                (sx, y0 - sh, sx + sw, y0),
                fill=light,
                outline=dark,
                width=max(1, int(1.5 * s)),
            )


def _draw_blocky_character(
    draw: ImageDraw.ImageDraw, cx: float, foot_y: float, s: float, act: int
) -> None:
    # Legs (green), Torso (blue), Arms & Head (bright Roblox yellow)
    leg_w, leg_h = 26 * s, 54 * s
    torso_w, torso_h = 62 * s, 68 * s
    head_sz = 46 * s
    _draw_lego_block(draw, cx - leg_w - 3 * s, foot_y - leg_h, leg_w, leg_h, (66, 186, 98), 0, s)
    _draw_lego_block(draw, cx + 3 * s, foot_y - leg_h, leg_w, leg_h, (66, 186, 98), 0, s)

    ty0 = foot_y - leg_h - torso_h
    _draw_lego_block(draw, cx - torso_w * 0.5, ty0, torso_w, torso_h, (46, 148, 255), 0, s)
    arm_w, arm_h = 20 * s, 56 * s
    arm_lift = -18 * s if act == 3 else (8 * s if act == 2 else 0.0)
    _draw_lego_block(
        draw, cx - torso_w * 0.5 - arm_w - 3 * s, ty0 + arm_lift, arm_w, arm_h, (255, 212, 68), 0, s
    )
    _draw_lego_block(
        draw, cx + torso_w * 0.5 + 3 * s, ty0 + arm_lift, arm_w, arm_h, (255, 212, 68), 0, s
    )

    hy0 = ty0 - head_sz - 4 * s
    _draw_lego_block(draw, cx - head_sz * 0.5, hy0, head_sz, head_sz, (255, 220, 76), 1, s)
    eye_r = max(2.0, 4.0 * s)
    draw.ellipse(
        (cx - 12 * s - eye_r, hy0 + 16 * s - eye_r, cx - 12 * s + eye_r, hy0 + 16 * s + eye_r),
        fill=(20, 24, 34),
    )
    draw.ellipse(
        (cx + 12 * s - eye_r, hy0 + 16 * s - eye_r, cx + 12 * s + eye_r, hy0 + 16 * s + eye_r),
        fill=(20, 24, 34),
    )
    if act == 2:
        draw.ellipse((cx - 6 * s, hy0 + 27 * s, cx + 6 * s, hy0 + 37 * s), fill=(20, 24, 34))
    else:
        draw.arc(
            (cx - 10 * s, hy0 + 22 * s, cx + 10 * s, hy0 + 36 * s),
            10,
            170,
            fill=(20, 24, 34),
            width=max(2, int(2.5 * s)),
        )


def _render_illustrated_story_card(
    scene: StoryScenePlan,
    blueprint: CreativeBlueprint,
    w: int,
    h: int,
    save_path: Path,
) -> Path:
    """Render a full-bleed 9:16 procedural storyboard illustration tailored to archetype & act."""
    s = min(w / 1080.0, h / 1920.0)
    rng = random.Random(
        hash((blueprint.title, blueprint.archetype, scene.scene_index)) & 0xFFFFFFFF
    )
    arch = (blueprint.archetype or "open_topic").strip().lower()
    act = int(scene.act)
    prompt_low = f"{blueprint.topic} {scene.visual_prompt}".lower()

    if arch == "roblox_lego_story":
        if act == 1:
            img = _gradient_bg(w, h, (26, 78, 152), (56, 154, 214), (255, 214, 108), 0.34)
        elif act == 2:
            img = _gradient_bg(w, h, (16, 36, 76), (22, 92, 148), (56, 224, 255), 0.52)
        else:
            img = _gradient_bg(w, h, (20, 22, 62), (48, 34, 104), (96, 242, 255), 0.44)
        draw = ImageDraw.Draw(img)

        # Sun / energy moon & blocky clouds
        sun_col = (255, 224, 104) if act == 1 else ((130, 236, 255) if act == 2 else (96, 255, 212))
        draw.ellipse((w * 0.72, h * 0.17, w * 0.72 + 120 * s, h * 0.17 + 120 * s), fill=sun_col)
        for ci in range(4):
            cx_c = w * (0.14 + 0.22 * ci)
            cy_c = h * (0.20 + 0.04 * (ci % 2))
            _draw_lego_block(
                draw,
                cx_c,
                cy_c,
                130 * s,
                38 * s,
                (236, 244, 255) if act == 1 else (128, 168, 216),
                2,
                s,
            )

        # Grass & Brick Terrain base
        ground_y = h * 0.68
        draw.rectangle((0, ground_y, w, h), fill=(36, 138, 72))
        brick_w = w / 6.0
        for row in range(8):
            for col_i in range(6):
                bx = col_i * brick_w
                by = ground_y + row * 68 * s
                bcol = (54, 168, 86) if row == 0 else ((102, 74, 52) if row < 3 else (74, 82, 98))
                _draw_lego_block(
                    draw, bx, by, brick_w - 2 * s, 66 * s, bcol, 2 if row == 0 else 0, s
                )

        # Shelter / Flood / Neon Fortress centerpiece
        if act == 1:
            # Cozy 1-block wooden shelter
            for ri in range(3):
                _draw_lego_block(
                    draw,
                    w * 0.36,
                    ground_y - (ri + 1) * 62 * s,
                    280 * s,
                    60 * s,
                    (168, 110, 62),
                    4 if ri == 2 else 0,
                    s,
                )
            _draw_lego_block(
                draw, w * 0.33, ground_y - 235 * s, 340 * s, 54 * s, (196, 128, 68), 4, s
            )
            _draw_blocky_character(draw, w * 0.24, ground_y, s, act)
        elif act == 2:
            # Wooden shelter + Giant curling Neon Tsunami Wave crashing in
            for ri in range(2):
                _draw_lego_block(
                    draw,
                    w * 0.54,
                    ground_y - (ri + 1) * 62 * s,
                    230 * s,
                    60 * s,
                    (164, 108, 64),
                    3,
                    s,
                )
            for wi in range(6):
                wx0 = -20 * s
                wy0 = ground_y - (wi + 1) * 84 * s
                ww = w * (0.64 - wi * 0.06)
                wcol = _blend((24, 138, 224), (168, 246, 255), wi / 6.0)
                _draw_lego_block(draw, wx0, wy0, ww, 82 * s, wcol, 4, s)
            for _ in range(18):
                dx_f = rng.uniform(w * 0.35, w * 0.72)
                dy_f = rng.uniform(h * 0.34, ground_y - 20 * s)
                _draw_lego_block(draw, dx_f, dy_f, 22 * s, 22 * s, (210, 248, 255), 0, s)
            _draw_blocky_character(draw, w * 0.68, ground_y - 124 * s, s, act)
        else:
            # Glowing Cyber Neon Fortress + Energy Shield
            for ri in range(4):
                _draw_lego_block(
                    draw,
                    w * 0.22,
                    ground_y - (ri + 1) * 66 * s,
                    600 * s,
                    64 * s,
                    (44, 62, 118) if ri % 2 == 0 else (56, 198, 245),
                    5 if ri == 3 else 0,
                    s,
                )
            _draw_lego_block(
                draw, w * 0.34, ground_y - 340 * s, 350 * s, 76 * s, (255, 204, 72), 4, s
            )
            draw.arc(
                (w * 0.10, h * 0.28, w * 0.90, h * 0.76),
                195,
                345,
                fill=(94, 248, 255),
                width=max(3, int(9 * s)),
            )
            _draw_blocky_character(draw, w * 0.50, ground_y - 340 * s, s, act)

    elif arch in ("quick_quiz", "science_what_if", "how_it_works"):
        img = _gradient_bg(
            w, h, (10, 18, 38), (8, 12, 24), (56, 208, 255) if act < 3 else (255, 198, 72), 0.50
        )
        draw = ImageDraw.Draw(img)
        # Subtle lab grid
        step = max(28, int(68 * s))
        for gx in range(0, w, step):
            draw.line((gx, 0, gx, h), fill=(22, 36, 62), width=1)
        for gy in range(0, h, step):
            draw.line((0, gy, w, gy), fill=(22, 36, 62), width=1)

        # Glass Vacuum Chamber / Experiment Vessel
        ch_l, ch_r = w * 0.18, w * 0.82
        ch_t, ch_b = h * 0.26, h * 0.73
        draw.rounded_rectangle(
            (ch_l, ch_t, ch_r, ch_b),
            radius=int(36 * s),
            fill=(14, 26, 48),
            outline=(72, 224, 255),
            width=max(2, int(6 * s)),
        )
        draw.line(
            (ch_l + 24 * s, ch_t + 30 * s, ch_l + 24 * s, ch_b - 30 * s),
            fill=(150, 242, 255),
            width=max(2, int(4 * s)),
        )
        draw.rectangle(
            (ch_l - 16 * s, ch_t - 24 * s, ch_r + 16 * s, ch_t + 14 * s),
            fill=(58, 72, 98),
            outline=(140, 180, 220),
            width=max(1, int(3 * s)),
        )
        draw.rectangle(
            (ch_l - 16 * s, ch_b - 14 * s, ch_r + 16 * s, ch_b + 26 * s),
            fill=(58, 72, 98),
            outline=(140, 180, 220),
            width=max(1, int(3 * s)),
        )

        is_drop_quiz = any(
            k in prompt_low for k in ("bowling", "feather", "vacuum", "drop", "gravity")
        )
        if is_drop_quiz:
            drop_frac = 0.18 if act == 1 else (0.52 if act == 2 else 0.86)
            obj_y = ch_t + (ch_b - ch_t) * drop_frac
            bx = w * 0.36
            fx = w * 0.64
            # Bowling ball + speed streaks
            if act >= 2:
                for tr in range(1, 5):
                    draw.ellipse(
                        (
                            bx - (56 - tr * 8) * s,
                            obj_y - tr * 42 * s,
                            bx + (56 - tr * 8) * s,
                            obj_y - tr * 42 * s + 50 * s,
                        ),
                        fill=(32, 72, 118),
                    )
            br = 62 * s
            draw.ellipse(
                (bx - br, obj_y - br, bx + br, obj_y + br),
                fill=(34, 42, 68),
                outline=(120, 228, 255),
                width=max(2, int(4 * s)),
            )
            draw.ellipse(
                (bx - 26 * s, obj_y - 28 * s, bx - 10 * s, obj_y - 12 * s), fill=(210, 240, 255)
            )
            for fh in ((-10, -8), (8, -6), (-2, 10)):
                draw.ellipse(
                    (
                        bx + fh[0] * s - 7 * s,
                        obj_y + fh[1] * s - 7 * s,
                        bx + fh[0] * s + 7 * s,
                        obj_y + fh[1] * s + 7 * s,
                    ),
                    fill=(10, 14, 24),
                )
            # Glowing Feather
            f_pts = [
                (fx - 18 * s, obj_y + 44 * s),
                (fx - 34 * s, obj_y - 10 * s),
                (fx + 6 * s, obj_y - 54 * s),
                (fx + 36 * s, obj_y - 14 * s),
                (fx + 14 * s, obj_y + 40 * s),
            ]
            draw.polygon(f_pts, fill=(255, 214, 96), outline=(255, 248, 210))
            draw.line(
                (fx - 6 * s, obj_y + 52 * s, fx + 4 * s, obj_y - 46 * s),
                fill=(255, 255, 255),
                width=max(2, int(4 * s)),
            )
            if act == 1:
                draw.line(
                    (w * 0.50, ch_t + 30 * s, w * 0.50, ch_b - 30 * s),
                    fill=(52, 82, 128),
                    width=max(1, int(3 * s)),
                )
            if act == 3:
                draw.ellipse(
                    (bx - 95 * s, ch_b - 45 * s, bx + 95 * s, ch_b + 5 * s),
                    outline=(92, 248, 255),
                    width=max(2, int(5 * s)),
                )
                draw.ellipse(
                    (fx - 95 * s, ch_b - 45 * s, fx + 95 * s, ch_b + 5 * s),
                    outline=(255, 214, 96),
                    width=max(2, int(5 * s)),
                )
        else:
            # Swirling plasma / reaction flasks / energy core inside chamber
            cy_c = (ch_t + ch_b) * 0.5
            for ring_i in range(4):
                rr = (90 + ring_i * 58) * s
                rcol = (56, 232, 255) if (ring_i + act) % 2 == 0 else (255, 198, 72)
                draw.ellipse(
                    (w * 0.5 - rr, cy_c - rr, w * 0.5 + rr, cy_c + rr),
                    outline=rcol,
                    width=max(2, int(5 * s)),
                )
            core_r = (68 + act * 16) * s
            draw.ellipse(
                (w * 0.5 - core_r, cy_c - core_r, w * 0.5 + core_r, cy_c + core_r),
                fill=(255, 206, 92) if act == 3 else (72, 234, 255),
                outline=(255, 255, 255),
                width=max(2, int(4 * s)),
            )
            for _ in range(28):
                ang = rng.uniform(0, math.tau)
                dist = rng.uniform(80 * s, 270 * s)
                px = w * 0.5 + math.cos(ang) * dist
                py = cy_c + math.sin(ang) * dist
                pr = rng.uniform(6, 16) * s
                draw.ellipse(
                    (px - pr, py - pr, px + pr, py + pr),
                    fill=(255, 224, 130) if act == 3 else (120, 244, 255),
                )

    elif arch == "glass_fruit_asmr":
        img = _gradient_bg(w, h, (24, 18, 22), (48, 30, 20), (255, 118, 164), 0.52)
        draw = ImageDraw.Draw(img)
        # Lit Dark Oak Cutting Board
        draw.rounded_rectangle(
            (w * 0.08, h * 0.55, w * 0.92, h * 0.78),
            radius=int(28 * s),
            fill=(78, 48, 30),
            outline=(146, 98, 62),
            width=max(2, int(4 * s)),
        )
        for gi in range(7):
            gy = h * 0.57 + gi * 36 * s
            draw.line((w * 0.12, gy, w * 0.88, gy), fill=(62, 38, 24), width=max(1, int(2 * s)))
        # Faceted Translucent Crystal Strawberry / Fruit
        fcx, fcy = w * 0.5, h * 0.49
        split = 0.0 if act == 1 else (36 * s if act == 2 else 82 * s)
        for side in (-1.0, 1.0):
            ox = side * split
            poly = [
                (fcx + ox, fcy - 110 * s),
                (fcx + ox + 115 * s * side, fcy - 20 * s),
                (fcx + ox + 72 * s * side, fcy + 125 * s),
                (fcx + ox, fcy + 148 * s),
            ]
            draw.polygon(
                poly, fill=(255, 86, 132) if side < 0 else (255, 128, 166), outline=(255, 232, 242)
            )
            draw.polygon(
                [
                    (fcx + ox, fcy - 65 * s),
                    (fcx + ox + 65 * s * side, fcy + 10 * s),
                    (fcx + ox, fcy + 80 * s),
                ],
                fill=(255, 184, 210),
            )
        # Steel Chef Knife Blade
        blade_y = fcy - 165 * s if act == 1 else (fcy - 10 * s if act == 2 else fcy - 180 * s)
        draw.polygon(
            [
                (w * 0.18, blade_y - 34 * s),
                (w * 0.78, blade_y - 16 * s),
                (w * 0.76, blade_y + 18 * s),
                (w * 0.18, blade_y + 10 * s),
            ],
            fill=(212, 224, 238),
            outline=(255, 255, 255),
        )
        if act >= 2:
            for _ in range(22):
                sx = rng.uniform(w * 0.25, w * 0.75)
                sy = rng.uniform(fcy - 100 * s, fcy + 150 * s)
                sr = rng.uniform(5, 14) * s
                draw.polygon(
                    [(sx, sy - sr), (sx + sr, sy), (sx, sy + sr), (sx - sr, sy)],
                    fill=(255, 220, 236),
                )

    else:
        # cozy_cooking_asmr / open_topic
        warm = arch == "cozy_cooking_asmr"
        img = _gradient_bg(
            w,
            h,
            (32, 18, 14) if warm else (14, 20, 44),
            (18, 10, 10) if warm else (8, 10, 22),
            (255, 178, 72) if warm else (92, 218, 255),
            0.52,
        )
        draw = ImageDraw.Draw(img)
        cx_o, cy_o = w * 0.5, h * 0.52
        pan_r = 250 * s
        draw.ellipse(
            (cx_o - pan_r, cy_o - pan_r, cx_o + pan_r, cy_o + pan_r),
            fill=(36, 42, 54) if warm else (18, 28, 56),
            outline=(255, 198, 92) if warm else (78, 228, 255),
            width=max(3, int(8 * s)),
        )
        inner_r = 195 * s
        draw.ellipse(
            (cx_o - inner_r, cy_o - inner_r, cx_o + inner_r, cy_o + inner_r),
            fill=(196, 128, 52) if warm else (28, 56, 104),
        )
        for i in range(18):
            ang = (i / 18.0) * math.tau + act * 0.4
            dist = rng.uniform(35 * s, 165 * s)
            px = cx_o + math.cos(ang) * dist
            py = cy_o + math.sin(ang) * dist
            pr = rng.uniform(12, 34) * s
            col = (
                (255, 228, 126)
                if (warm and i % 2 == 0)
                else ((255, 128, 84) if warm else (112, 242, 255))
            )
            draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=col, outline=(255, 255, 255))

    save_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(save_path, format="JPEG", quality=92)
    return save_path


def _decode_audio_to_f32_stereo(audio_path: Path, target_sr: int = 48000) -> np.ndarray:
    """Decode any audio file (.wav/.mp3) to 48kHz float32 stereo NumPy array."""
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                if (
                    wf.getframerate() == target_sr
                    and wf.getnchannels() == 2
                    and wf.getsampwidth() == 2
                ):
                    raw = wf.readframes(wf.getnframes())
                    arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                    return arr.reshape(-1, 2)
        except Exception:
            pass

    tmp_raw = Path(tempfile.gettempdir()) / f"dec_{uuid.uuid4().hex[:8]}.f32"
    try:
        ff.run_ffmpeg(
            [
                "-i",
                str(audio_path),
                "-vn",
                "-ar",
                str(target_sr),
                "-ac",
                "2",
                "-f",
                "f32le",
                "-y",
                str(tmp_raw),
            ],
            timeout=30,
        )
        data = np.fromfile(str(tmp_raw), dtype="<f4")
        if data.size < 4:
            return np.zeros((0, 2), dtype=np.float32)
        return data.reshape(-1, 2)
    except Exception:
        return np.zeros((0, 2), dtype=np.float32)
    finally:
        tmp_raw.unlink(missing_ok=True)


def _mix_clip(
    mix: np.ndarray, clip: np.ndarray, start_s: float, gain: float = 1.0, sr: int = 48000
) -> None:
    if clip.size == 0 or start_s >= len(mix) / float(sr):
        return
    idx0 = max(0, int(start_s * sr))
    avail = min(len(clip), len(mix) - idx0)
    if avail <= 16:
        return
    fade = min(240, avail // 6)
    seg = clip[:avail].copy() * gain
    if fade > 0:
        seg[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
    mix[idx0 : idx0 + avail] += seg


def _synthesize_story_audio_mix(
    blueprint: CreativeBlueprint,
    scene_timings: list[tuple[StoryScenePlan, float, float]],
    total_duration_s: float,
    wav_path: Path,
    sr: int = 48000,
    scene_video_paths: dict[int, Path] | None = None,
) -> Path:
    """Synthesize layered stereo mix: Native clip audio + Edge-TTS + Foley SFX + ambient bed."""
    n_samples = max(sr, int(round(total_duration_s * sr)))
    mix = np.zeros((n_samples, 2), dtype=np.float32)

    # Layer 4: Warm subtle stereo ambient pad (-26 dB)
    t_full = np.arange(n_samples, dtype=np.float32) / float(sr)
    pad = (
        0.032 * np.sin(2.0 * np.pi * 130.81 * t_full)
        + 0.022 * np.sin(2.0 * np.pi * 196.00 * t_full)
        + 0.014 * np.sin(2.0 * np.pi * 261.63 * t_full)
    )
    fade_s = min(int(0.6 * sr), n_samples // 4)
    if fade_s > 0:
        pad[:fade_s] *= np.linspace(0.0, 1.0, fade_s, dtype=np.float32)
        pad[-fade_s:] *= np.linspace(1.0, 0.0, fade_s, dtype=np.float32)
    mix[:, 0] += pad
    mix[:, 1] += pad * 0.96

    # Layer 3: Native audio from Veo video clips (ducked cleanly underneath voiceover)
    if scene_video_paths:
        for scene, t_start, dur in scene_timings:
            vid_p = scene_video_paths.get(scene.scene_index)
            if vid_p and vid_p.exists():
                nat_arr = _decode_audio_to_f32_stereo(vid_p, sr)
                if len(nat_arr) > int(dur * sr):
                    nat_arr = nat_arr[: int(dur * sr)]
                _mix_clip(mix, nat_arr, t_start, gain=0.45, sr=sr)

    # Layer 2: Foley SFX pack (gentle gain on seamless cinema clips)
    sfx_map = ensure_foley_sfx_pack()
    for legacy in ("ding", "pop", "riser", "whoosh"):
        cand = SFX_DIR / f"{legacy}.wav"
        if cand.exists():
            sfx_map[legacy] = cand

    sfx_cache: dict[str, np.ndarray] = {}

    def _get_sfx(name: str) -> np.ndarray:
        if name not in sfx_cache:
            p = sfx_map.get(name) or sfx_map.get("reveal_chime")
            sfx_cache[name] = (
                _decode_audio_to_f32_stereo(p, sr)
                if p and p.exists()
                else np.zeros((0, 2), dtype=np.float32)
            )
        return sfx_cache[name]

    is_cinema = blueprint.archetype == "fantasy_story"
    act3_chime_done = False
    for scene, t_start, dur in scene_timings:
        cue_gain = 0.28 if is_cinema else 0.60
        _mix_clip(mix, _get_sfx(scene.foley_cue), t_start + 0.05, gain=cue_gain, sr=sr)
        if scene.countdown_s > 0:
            cd_n = min(5, int(scene.countdown_s))
            step = max(0.5, (dur - 0.5) / float(cd_n))
            for k in range(cd_n):
                _mix_clip(
                    mix, _get_sfx("countdown_tick"), t_start + 0.25 + k * step, gain=0.58, sr=sr
                )
        if int(scene.act) == 3 and not act3_chime_done:
            act3_chime_done = True
            _mix_clip(
                mix,
                _get_sfx("reveal_chime"),
                t_start + 0.04,
                gain=0.38 if is_cinema else 0.72,
                sr=sr,
            )

    # Layer 1: Edge-TTS voiceover (with offline circuit breaker)
    if blueprint.voice_enabled:
        voice = default_voice_for_language(blueprint.language)
        tts_online = True
        for scene, t_start, dur in scene_timings:
            if not tts_online or not (scene.narration_text or "").strip():
                continue
            try:
                tts_res = synthesize_tts_with_timings(scene.narration_text, voice=voice, rate="+6%")
                v_arr = _decode_audio_to_f32_stereo(tts_res.path, sr)
                if len(v_arr) > int(dur * sr):
                    v_arr = v_arr[: int((dur - 0.05) * sr)]
                _mix_clip(mix, v_arr, t_start + 0.08, gain=0.92, sr=sr)
            except Exception as exc:
                logger.warning("AI Story TTS skipped (offline/fallback): %s", exc)
                tts_online = False

    out = np.tanh(mix * 1.15)
    peak = float(np.max(np.abs(out)))
    if peak > 1e-5:
        out = out * (0.86 / max(peak, 0.86))
    pcm16 = np.clip(out * 32767.0, -32768.0, 32767.0).astype("<i2")
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return wav_path


def _source_scene_visual(
    scene: StoryScenePlan,
    blueprint: CreativeBlueprint,
    asset_dir: Path,
    cover_w: int,
    cover_h: int,
    flow_ready: bool,
    use_ai_image_network: bool,
    run_vision_critic: bool,
    use_gemini_vision: bool,
    net_state: dict[str, int],
    allow_procedural_fallback: bool = False,
    prev_video_path: Path | None = None,
    seamless_video_chain: bool = True,
) -> tuple[Path, str, str, int, int]:
    """Source scene visual via Flow (t2v or seamless i2v chain) -> Pollinations -> Storyboard."""
    credits_used = 0
    cand_path: Path | None = None
    asset_source = ""
    asset_license = ""
    verdict: VisionVerdict | None = None

    def _try_acquire(prompt: str, attempt: int) -> tuple[Path | None, str, str, int]:
        if flow_ready:
            if scene.asset_preference == "flow_video" and attempt == 1:
                if (
                    seamless_video_chain
                    and prev_video_path is not None
                    and prev_video_path.suffix.lower() in _VIDEO_EXTS
                    and prev_video_path.exists()
                ):
                    seed_png = asset_dir / f"seed_frame_{scene.scene_index}.png"
                    extract_last_frame(prev_video_path, seed_png)
                    fres = generate_flow_video_i2v(prompt, seed_png, asset_dir, aspect_ratio="9:16")
                    if fres.ok and fres.path and fres.path.exists():
                        return (
                            fres.path,
                            "google_flow",
                            "Google Flow Veo I2V (Seamless Chain)",
                            fres.credits_used,
                        )
                fres = generate_flow_video(prompt, asset_dir, aspect_ratio="9:16")
                if fres.ok and fres.path and fres.path.exists():
                    return (
                        fres.path,
                        "google_flow",
                        "Google Flow Veo (User Credits)",
                        fres.credits_used,
                    )
            fres = generate_flow_image(prompt, asset_dir, aspect_ratio="9:16")
            if fres.ok and fres.path and fres.path.exists():
                return (
                    fres.path,
                    "google_flow",
                    "Google Flow Imagen (User Credits)",
                    fres.credits_used,
                )

        if use_ai_image_network and net_state["fails"] < 2:
            img_p = generate_ai_image(
                prompt,
                asset_dir,
                width=768,
                height=1344,
                filename=f"scene_{scene.scene_index}_a{attempt}.jpg",
                seed=100 + scene.scene_index * 17 + attempt,
                timeout=14.0,
            )
            if img_p is not None and img_p.exists():
                net_state["fails"] = 0
                return img_p, "pollinations_ai", "Pollinations AI Generated", 0
            net_state["fails"] += 1
        return None, "", "", 0

    cand_path, asset_source, asset_license, c_used = _try_acquire(scene.visual_prompt, 1)
    credits_used += c_used

    if cand_path is not None and run_vision_critic:
        verdict = evaluate_visual_asset(
            cand_path,
            scene.visual_prompt,
            style_bible=blueprint.style_bible,
            threshold=80,
            use_gemini=use_gemini_vision,
            timeout_s=15.0,
        )
        if not verdict.passed and verdict.improved_prompt:
            retry_p, r_src, r_lic, r_cred = _try_acquire(verdict.improved_prompt, 2)
            credits_used += r_cred
            if retry_p is not None:
                cand_path, asset_source, asset_license = retry_p, r_src, r_lic
                verdict = evaluate_visual_asset(
                    cand_path,
                    verdict.improved_prompt,
                    style_bible=blueprint.style_bible,
                    threshold=80,
                    use_gemini=use_gemini_vision,
                    timeout_s=15.0,
                )

    if cand_path is None or (verdict is not None and not verdict.passed):
        if not allow_procedural_fallback:
            raise RuntimeError(
                f"Không thể tạo media AI thật cho cảnh {scene.scene_index + 1}: "
                "chưa đăng nhập Google Flow (chạy "
                "'C:\\Users\\danhc\\.local\\bin\\gflow.exe auth login') "
                "hoặc đã hết hạn mức credit hôm nay. Đã tắt fallback vẽ hình bằng Python."
            )
        card_path = asset_dir / f"story_card_{scene.scene_index}.jpg"
        cand_path = _render_illustrated_story_card(scene, blueprint, cover_w, cover_h, card_path)
        asset_source = "ai_procedural_storyboard"
        asset_license = "Original Procedural (OrbitReel Storyboard)"
        verdict = evaluate_visual_asset(
            cand_path,
            scene.visual_prompt,
            style_bible=blueprint.style_bible,
            threshold=80,
            use_gemini=False,
        )

    vision_score = int(verdict.score) if verdict is not None else 90
    return cand_path, asset_source, asset_license, credits_used, vision_score


def _open_video_frame_reader(
    video_path: Path, cover_w: int, cover_h: int, fps: int
) -> subprocess.Popen[bytes] | None:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    vf = (
        f"fps={fps},scale={cover_w}:{cover_h}:force_original_aspect_ratio=increase,"
        f"crop={cover_w}:{cover_h}"
    )
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vf",
        vf,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    try:
        return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None


def _draw_scene_overlays(
    img: Image.Image,
    scene: StoryScenePlan,
    blueprint: CreativeBlueprint,
    local_t: float,
    dur: float,
    w: int,
    h: int,
    fonts: dict[str, Any],
) -> Image.Image:
    """Overlay clean bottom captions only (no ACT 1/2/3 tags or top clutter banners)."""
    s = min(w / 1080.0, h / 1920.0)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    cd_font = fonts["countdown"]
    sub_font = fonts["subtitle"]
    act_col = (
        (56, 232, 255) if scene.act == 1 else ((255, 204, 77) if scene.act == 2 else (94, 248, 178))
    )

    # Optional animated 3 · 2 · 1 Countdown Pill for Quiz mode only
    if scene.countdown_s > 0:
        cd_n = min(5, int(scene.countdown_s))
        step = max(0.5, (dur - 0.35) / float(cd_n))
        elapsed_idx = min(cd_n - 1, max(0, int(local_t / step)))
        rem = max(1, cd_n - elapsed_idx)
        cx_p, cy_p = w * 0.5, h * 0.16
        pr = 52 * s
        od.ellipse(
            (cx_p - pr, cy_p - pr, cx_p + pr, cy_p + pr),
            fill=(16, 20, 34, 215),
            outline=(255, 204, 77, 255),
            width=max(2, int(5 * s)),
        )
        od.text((cx_p, cy_p), str(rem), font=cd_font, fill=(255, 220, 104, 255), anchor="mm")

    # Clean Bottom Caption only (never ACT labels or top clutter)
    nar = (scene.narration_text or scene.on_screen_text or "").strip()
    if scene.act == 3 and blueprint.quiz_answer and not (scene.narration_text or "").strip():
        nar = blueprint.quiz_answer
    if nar:
        s_lines = _wrap_text(od, nar, sub_font, w * 0.84, max_lines=3)
        s_lh = 42 * s
        sub_h = len(s_lines) * s_lh + 26 * s
        sy1 = h * 0.865
        sy0 = sy1 - sub_h
        od.rounded_rectangle(
            (w * 0.055, sy0, w * 0.945, sy1),
            radius=max(10, int(20 * s)),
            fill=(8, 12, 22, 185),
            outline=(*act_col, 145),
            width=max(1, int(2 * s)),
        )
        for li, line in enumerate(s_lines):
            ly = sy0 + 13 * s + (li + 0.5) * s_lh
            od.text((w * 0.5 + 2, ly + 2), line, font=sub_font, fill=(0, 0, 0, 230), anchor="mm")
            od.text((w * 0.5, ly), line, font=sub_font, fill=(248, 251, 255, 255), anchor="mm")

    base_rgba = img.convert("RGBA")
    return Image.alpha_composite(base_rgba, overlay).convert("RGB")


def render_ai_visual_story(
    blueprint: CreativeBlueprint,
    output_dir: Path | None = None,
    channel_slug: str = "ai-story",
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    use_flow: bool = True,
    run_vision_critic: bool = True,
    use_ai_image_network: bool = True,
    use_gemini_vision: bool = True,
    allow_procedural_fallback: bool = False,
    seamless_video_chain: bool = True,
) -> AIStoryRenderResult:
    """Render a full-bleed 9:16 AI Visual Story / Quiz Short with Vision Critic & 3-layer audio."""
    settings = get_settings()
    W = max(240, int(width) // 2 * 2)
    H = max(320, int(height) // 2 * 2)
    out_fps = max(15, int(fps))

    date_folder = datetime.now().strftime("%Y-%m-%d")
    base_out = output_dir or (settings.out_dir / date_folder / channel_slug)
    base_out.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex[:8]
    stem = f"{channel_slug}-{blueprint.archetype}-{uid}"
    output_path = base_out / f"{stem}.mp4"
    thumbnail_path = base_out / f"{stem}.jpg"
    asset_dir = base_out / f"_assets_{uid}"
    asset_dir.mkdir(parents=True, exist_ok=True)

    flow_ready = bool(use_flow and check_flow_status().get("ready"))
    cover_w = int(round(W * 1.12)) // 2 * 2
    cover_h = int(round(H * 1.12)) // 2 * 2
    net_state = {"fails": 0}

    scenes = list(blueprint.scenes)
    if not scenes:
        raise ValueError("CreativeBlueprint must contain at least one scene")

    sourced_assets: list[tuple[StoryScenePlan, Path, str, str, int]] = []
    scene_video_paths: dict[int, Path] = {}
    prev_video_path: Path | None = None
    total_flow_credits = 0
    vision_scores: list[int] = []
    scenes_report: list[dict[str, Any]] = []

    for scene in scenes:
        asset_p, src, lic, cred, v_score = _source_scene_visual(
            scene=scene,
            blueprint=blueprint,
            asset_dir=asset_dir,
            cover_w=cover_w,
            cover_h=cover_h,
            flow_ready=flow_ready,
            use_ai_image_network=use_ai_image_network,
            run_vision_critic=run_vision_critic,
            use_gemini_vision=use_gemini_vision,
            net_state=net_state,
            allow_procedural_fallback=allow_procedural_fallback,
            prev_video_path=prev_video_path,
            seamless_video_chain=seamless_video_chain,
        )
        if asset_p.suffix.lower() in _VIDEO_EXTS:
            prev_video_path = asset_p
            scene_video_paths[scene.scene_index] = asset_p
        total_flow_credits += cred
        vision_scores.append(v_score)
        sourced_assets.append((scene, asset_p, src, lic, v_score))
        scenes_report.append(
            {
                "scene_index": scene.scene_index,
                "act": scene.act,
                "role": scene.role,
                "duration_s": float(scene.duration_s),
                "asset_path": str(asset_p),
                "asset_source": src,
                "asset_license": lic,
                "vision_score": v_score,
                "foley_cue": scene.foley_cue,
            }
        )

    s = min(W / 1080.0, H / 1920.0)
    fonts = {
        "badge": _load_story_font(blueprint.language, max(12, int(24 * s)), bold=True),
        "title": _load_story_font(blueprint.language, max(14, int(34 * s)), bold=True),
        "countdown": _load_story_font(blueprint.language, max(18, int(48 * s)), bold=True),
        "subtitle": _load_story_font(blueprint.language, max(12, int(30 * s)), bold=True),
    }

    ffmpeg_bin = str(settings.resolve_ffmpeg())
    tmp_dir = Path(tempfile.gettempdir())
    wav_tmp = tmp_dir / f"aistory_{uid}.wav"
    err_log = tmp_dir / f"aistory_{uid}.log"
    video_only_tmp = tmp_dir / f"aistory_v_{uid}.mp4"

    ff_vid_cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(out_fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-y",
        str(video_only_tmp),
    ]

    scene_timings: list[tuple[StoryScenePlan, float, float]] = []
    t_cursor = 0.0
    best_thumb: Image.Image | None = None

    with err_log.open("wb") as log_fp:
        proc = subprocess.Popen(
            ff_vid_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_fp
        )
        assert proc.stdin is not None
        try:
            for scene, asset_p, _, _, _ in sourced_assets:
                dur = max(1.5, float(scene.duration_s))
                n_frames = max(1, int(round(dur * out_fps)))
                actual_dur = n_frames / float(out_fps)
                scene_timings.append((scene, t_cursor, actual_dur))
                t_cursor += actual_dur

                is_video = asset_p.suffix.lower() in _VIDEO_EXTS
                vid_reader = _open_video_frame_reader(asset_p, W, H, out_fps) if is_video else None
                last_vid_frame: Image.Image | None = None
                cover_img: Image.Image | None = None
                if not is_video or vid_reader is None:
                    with Image.open(asset_p) as raw_im:
                        cover_img = ImageOps.fit(
                            raw_im.convert("RGB"),
                            (cover_w, cover_h),
                            method=Image.Resampling.LANCZOS,
                            centering=(0.5, 0.5),
                        )

                frame_bytes = W * H * 3
                motion = (scene.motion_effect or "zoom_in").strip().lower()
                dx_max = cover_w - W
                dy_max = cover_h - H

                try:
                    for fi in range(n_frames):
                        prog = fi / float(max(1, n_frames - 1))
                        local_t = fi / float(out_fps)
                        if vid_reader is not None and vid_reader.stdout is not None:
                            raw_b = vid_reader.stdout.read(frame_bytes)
                            if len(raw_b) == frame_bytes:
                                base_frame = Image.frombytes("RGB", (W, H), raw_b)
                                last_vid_frame = base_frame
                            elif last_vid_frame is not None:
                                base_frame = last_vid_frame
                            else:
                                base_frame = Image.new("RGB", (W, H), (14, 18, 30))
                        else:
                            assert cover_img is not None
                            if motion == "zoom_out":
                                zoom = 1.11 - 0.10 * prog
                            elif motion == "static":
                                zoom = 1.04
                            else:
                                zoom = 1.01 + 0.10 * prog
                            cw = max(W, min(cover_w, int(round(cover_w / zoom))))
                            ch = max(H, min(cover_h, int(round(cover_h / zoom))))
                            pan_x = 0.5
                            if motion == "pan_left":
                                pan_x = 0.85 - 0.70 * prog
                            elif motion == "pan_right":
                                pan_x = 0.15 + 0.70 * prog
                            x0 = int(round((cover_w - cw) * pan_x))
                            y0 = (
                                int(round(dy_max * 0.5 * (1.0 - prog * 0.15))) if dx_max >= 0 else 0
                            )
                            x0 = max(0, min(cover_w - cw, x0))
                            y0 = max(0, min(cover_h - ch, y0))
                            cropped = cover_img.crop((x0, y0, x0 + cw, y0 + ch))
                            base_frame = (
                                cropped
                                if (cw, ch) == (W, H)
                                else cropped.resize((W, H), Image.Resampling.BILINEAR)
                            )

                        final_frame = _draw_scene_overlays(
                            base_frame, scene, blueprint, local_t, actual_dur, W, H, fonts
                        )
                        if best_thumb is None or (scene.act == 1 and fi == n_frames // 2):
                            best_thumb = final_frame.copy()
                        proc.stdin.write(final_frame.tobytes())
                finally:
                    if vid_reader is not None:
                        if vid_reader.stdout:
                            vid_reader.stdout.close()
                        vid_reader.wait(timeout=10)

            proc.stdin.close()
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        ret = proc.wait(timeout=180)
        if ret != 0:
            err_msg = err_log.read_text(encoding="utf-8", errors="ignore")
            raise RuntimeError(f"FFmpeg AI Story video pipe failed ({ret}): {err_msg}")

    (best_thumb or Image.new("RGB", (W, H), (14, 18, 30))).save(
        thumbnail_path, format="JPEG", quality=92
    )
    _synthesize_story_audio_mix(
        blueprint,
        scene_timings,
        t_cursor,
        wav_tmp,
        sr=48000,
        scene_video_paths=scene_video_paths,
    )

    try:
        ff.run_ffmpeg(
            [
                "-i",
                str(video_only_tmp),
                "-i",
                str(wav_tmp),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-shortest",
                "-movflags",
                "+faststart",
                "-y",
                str(output_path),
            ],
            timeout=120,
        )
    finally:
        video_only_tmp.unlink(missing_ok=True)
        wav_tmp.unlink(missing_ok=True)
        err_log.unlink(missing_ok=True)

    info = ff.probe(output_path)
    avg_vision = sum(vision_scores) / float(max(1, len(vision_scores)))
    logger.info(
        "Rendered AI Story mode=%s (%dx%d, %.2fs, %dfps, vision=%.1f, flow_credits=%d) -> %s",
        blueprint.archetype,
        info.width,
        info.height,
        info.duration,
        out_fps,
        avg_vision,
        total_flow_credits,
        output_path,
    )
    return AIStoryRenderResult(
        output_path=output_path,
        thumbnail_path=thumbnail_path,
        duration_s=info.duration,
        width=info.width,
        height=info.height,
        fps=out_fps,
        title=blueprint.title,
        archetype=blueprint.archetype,
        scenes_report=scenes_report,
        flow_credits_used=total_flow_credits,
        avg_vision_score=round(avg_vision, 2),
    )
