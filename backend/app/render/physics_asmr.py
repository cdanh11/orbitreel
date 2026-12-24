"""2D Physics ASMR video & stereo audio engine (60 FPS, vectorized 1024+ objects & Act 3 Finale)."""

from __future__ import annotations

import logging
import math
import random
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.render.asmr_arcade import render_arcade_frames
from app.render.asmr_audio import (
    AudioEvent,
    choose_melody_for_language,
    synthesize_hybrid_asmr_audio,
)
from app.render.asmr_cascade import CASCADE_MODES, render_cascade_frames
from app.render.asmr_materials import render_material_lab_frames
from app.render.asmr_materials_v2 import MATERIAL_V2_MODES, render_material_v2_frames
from app.render.templates import FONT_DIR, resolve_font_for_language

logger = logging.getLogger(__name__)

PHYSICS_MODES: tuple[str, ...] = (
    "ball_multiply",
    "plinko_maze",
    "ring_escape",
    "growing_ball",
    "ball_duel",
    "pendulum_wave",
    "block_breaker",
    "softness_ladder_0_100",
    "elements_honey_drop",
    "territory_war",
    "marble_race",
    "viscosity_race",
    "five_elements_reactor",
    "hydraulic_press_2d",
    "galton_board",
    "gravity_sand",
    "domino_spiral",
    "xylophone_bounce",
)

BALL_MULTIPLY_VARIANTS: tuple[str, ...] = ("escape_gate", "multiplier_gates")

# Normalized palettes (0..255 RGB)
PALETTES: dict[str, dict[str, Any]] = {
    "cyber_cyan": {
        "bg_center": (16, 24, 48),
        "bg_edge": (5, 7, 15),
        "grid": (34, 52, 92),
        "primary": (56, 232, 255),
        "secondary": (192, 108, 255),
        "accent": (255, 198, 72),
        "ring_colors": [
            (56, 232, 255),
            (88, 196, 255),
            (132, 152, 255),
            (184, 114, 255),
            (244, 96, 212),
            (255, 128, 156),
            (255, 186, 84),
            (120, 246, 178),
        ],
    },
    "solar_gold": {
        "bg_center": (38, 22, 14),
        "bg_edge": (9, 6, 8),
        "grid": (78, 48, 28),
        "primary": (255, 204, 77),
        "secondary": (255, 107, 107),
        "accent": (94, 234, 212),
        "ring_colors": [
            (255, 214, 92),
            (255, 172, 68),
            (255, 128, 74),
            (255, 96, 122),
            (226, 98, 196),
            (134, 148, 255),
            (72, 226, 220),
            (168, 246, 118),
        ],
    },
    "zen_sakura": {
        "bg_center": (30, 18, 40),
        "bg_edge": (8, 6, 14),
        "grid": (64, 38, 78),
        "primary": (255, 146, 196),
        "secondary": (124, 224, 255),
        "accent": (255, 222, 125),
        "ring_colors": [
            (255, 162, 206),
            (255, 134, 184),
            (228, 126, 236),
            (176, 138, 255),
            (124, 192, 255),
            (108, 236, 226),
            (178, 244, 176),
            (255, 224, 138),
        ],
    },
    "emerald_pulse": {
        "bg_center": (12, 34, 30),
        "bg_edge": (5, 10, 12),
        "grid": (24, 68, 58),
        "primary": (74, 248, 178),
        "secondary": (56, 216, 255),
        "accent": (255, 212, 82),
        "ring_colors": [
            (74, 248, 178),
            (56, 236, 216),
            (64, 204, 255),
            (116, 168, 255),
            (196, 138, 255),
            (255, 146, 198),
            (255, 208, 92),
            (152, 248, 116),
        ],
    },
}

SCALES_HZ: dict[str, list[float]] = {
    "pentatonic_warm": [
        261.63,
        293.66,
        329.63,
        392.00,
        440.00,
        523.25,
        587.33,
        659.25,
        783.99,
        880.00,
        1046.50,
        1174.66,
        1318.51,
        1567.98,
    ],
    "hirajoshi_jp": [
        220.00,
        246.94,
        261.63,
        329.63,
        349.23,
        440.00,
        493.88,
        523.25,
        659.25,
        698.46,
        880.00,
        987.77,
        1046.50,
        1318.51,
    ],
    "interstellar_dorian": [
        220.00,
        261.63,
        293.66,
        329.63,
        392.00,
        440.00,
        523.25,
        587.33,
        659.25,
        783.99,
        880.00,
        1046.50,
        1174.66,
        1318.51,
    ],
    "lofi_dream": [
        174.61,
        220.00,
        261.63,
        329.63,
        392.00,
        440.00,
        523.25,
        659.25,
        783.99,
        880.00,
        1046.50,
        1318.51,
    ],
}

_HOOK_DEFAULTS: dict[str, dict[str, str]] = {
    "ball_multiply": {
        "en": "1 Ball Doubles Every Wave · Wait for 1024",
        "ja": "1つの玉が倍増する · 1024個の瞬間",
        "vi": "1 bóng nhân đôi liên tục · Chờ mốc 1024",
    },
    "plinko_maze": {
        "en": "25 Glowing Marbles · Wait for 10x Jackpot",
        "ja": "光の玉25連ドロップ · 10xを狙え",
        "vi": "Thả 25 bi phát sáng · Chờ nổ ô 10x",
    },
    "ring_escape": {
        "en": "Can the Ball Escape All 10 Rings?",
        "ja": "10重の回転リングを脱出できるか？",
        "vi": "Bóng có thoát hết 10 vòng xoay?",
    },
    "growing_ball": {
        "en": "Every Bounce Grows Until It Explodes",
        "ja": "弾むたびに巨大化 · 限界爆発ASMR",
        "vi": "Mỗi cú nảy bóng lại lớn đến khi nổ",
    },
    "ball_duel": {
        "en": "Cyan vs Gold · Who Breaks Out First?",
        "ja": "青 vs 金 · 先に脱出するのはどっち？",
        "vi": "Xanh vs Vàng · Bóng nào thắng trước?",
    },
    "pendulum_wave": {
        "en": "16 Pendulums · Wait for Perfect Sync",
        "ja": "16本の振り子 · 完全シンクロの瞬間",
        "vi": "16 con lắc sóng pha · Chờ giây hội tụ",
    },
    "block_breaker": {
        "en": "Break Every Neon Pixel · Wait for Finale",
        "ja": "ネオンブロック全破壊 · 完成の瞬間",
        "vi": "Phá sạch bức tranh Pixel · Chờ kết màn",
    },
    "softness_ladder_0_100": {
        "en": "0% Glass to 100% Jelly · Who Survives?",
        "ja": "硬度0%〜100%落下テスト · 最後まで残るのは？",
        "vi": "Thử độ mềm 0%→100% · Ai qua hết ải?",
    },
    "elements_honey_drop": {
        "en": "6 Elements Dropped Into Golden Honey",
        "ja": "6つの元素を黄金ハチミツに落とした結果",
        "vi": "Thả 6 nguyên tố vào mật ong vàng ASMR",
    },
    "territory_war": {
        "en": "4 Turrets · Who Owns 100% of the Board?",
        "ja": "4色タレット陣取りバトル · 勝者は誰だ？",
        "vi": "Đại chiến 4 tháp pháo · Ai chiếm bản đồ?",
    },
    "marble_race": {
        "en": "6 Neon Marbles · Wait for Photo-Finish",
        "ja": "6色ビー玉レース · 奇跡の大逆転",
        "vi": "Đua 6 bi Neon · Chờ cú bứt tốc về đích",
    },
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

_FINALE_TEXTS: dict[str, dict[str, str]] = {
    "ball_multiply": {
        "en": "SUPERNOVA OVERLOAD!",
        "ja": "限界突破 · 大爆発!",
        "vi": "BÙNG NỔ QUÁ TẢI!",
    },
    "plinko_maze": {"en": "+10x JACKPOT!", "ja": "+10x 大当たり!", "vi": "NỔ HŨ +10x JACKPOT!"},
    "ring_escape": {
        "en": "10/10 ESCAPED!",
        "ja": "10重リング完全脱出!",
        "vi": "THOÁT HẾT 10 VÒNG!",
    },
    "growing_ball": {"en": "MAX OVERLOAD!", "ja": "最大膨張 · 大爆発!", "vi": "NỔ ĐẤU TRƯỜNG!"},
    "ball_duel": {"en": "DUEL CHAMPION!", "ja": "バトル決着!", "vi": "CHIẾN THẮNG!"},
    "pendulum_wave": {"en": "PERFECT SYNC!", "ja": "完全シンクロ達成!", "vi": "ĐỒNG BỘ HOÀN HẢO!"},
    "block_breaker": {"en": "100% CLEARED!", "ja": "100% 完全クリア!", "vi": "HOÀN THÀNH 100%!"},
    "softness_ladder_0_100": {
        "en": "100% PURE JELLY!",
        "ja": "100% ぷるぷる突破!",
        "vi": "100% SIÊU DẺO THẮNG!",
    },
    "elements_honey_drop": {
        "en": "LAVA CORE OVERLOAD!",
        "ja": "溶岩コア臨界突破!",
        "vi": "NHAM THẠCH BÙNG NỔ!",
    },
    "territory_war": {
        "en": "TOTAL DOMINATION!",
        "ja": "完全制圧達成!",
        "vi": "CHIẾM LĨNH TOÀN BỘ!",
    },
    "marble_race": {
        "en": "PHOTO-FINISH WINNER!",
        "ja": "ゴール決着 · 優勝決定!",
        "vi": "CHẠM ĐÍCH NGOẠN MỤC!",
    },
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
    "galton_board": {
        "en": "BELL CURVE COMPLETE!",
        "ja": "正規分布完成!",
        "vi": "HOÀN THÀNH ĐƯỜNG CONG CHUẨN!",
    },
    "gravity_sand": {
        "en": "8-LAYER CRYSTAL SAND!",
        "ja": "8層クリスタル砂完成!",
        "vi": "HOÀN THÀNH 8 TẦNG CÁT NEON!",
    },
    "domino_spiral": {
        "en": "180/180 CORE IGNITED!",
        "ja": "180枚完全連鎖・コア点火!",
        "vi": "180/180 KÍCH NỔ LÕI!",
    },
    "xylophone_bounce": {
        "en": "SYMPHONY COMPLETE!",
        "ja": "シンフォニー完全演奏!",
        "vi": "HOÀN THÀNH BẢN GIAO HƯỞNG!",
    },
}

# 10x10 neon pixel-art templates for block_breaker (1 = tile, 2 = x2 powerup)
_PIXEL_ART_PATTERNS: tuple[list[str], ...] = (
    [
        "..11..11..",
        ".11111111.",
        "1121111211",
        "1111111111",
        "1111211111",
        ".11111111.",
        "..111111..",
        "...1111...",
        "....11....",
        "..........",
    ],
    [
        "....11....",
        "...1111...",
        "..112211..",
        ".11111111.",
        "1112112111",
        ".11111111.",
        "..111111..",
        "...1111...",
        "..11..11..",
        ".11....11.",
    ],
    [
        "11......11",
        "111....111",
        "1111111111",
        "1121111211",
        "1111111111",
        ".11122111.",
        "..111111..",
        "...1111...",
        "....11....",
        "..........",
    ],
)


@dataclass
class PhysicsASMRConfig:
    mode: str = "ball_multiply"
    seed: int | None = None
    width: int = 1080
    height: int = 1920
    fps: int = 60
    duration_s: float = 30.0
    language: str = "en"
    palette: str = "cyber_cyan"
    scale: str = "pentatonic_warm"
    hook_text: str = ""
    num_rings: int = 10
    target_count: int = 1024
    arena_shape: str = "circle"
    map_variant: str = "auto"
    melody: str = "auto"


@dataclass
class _FloatTag:
    x: float
    y: float
    vy: float
    text: str
    color: tuple[int, int, int]
    life: float
    max_life: float


@dataclass
class _GlassShard:
    x: float
    y: float
    vx: float
    vy: float
    angle: float
    omega: float
    size: float
    color: tuple[int, int, int]


@dataclass
class PhysicsASMRResult:
    output_path: Path
    thumbnail_path: Path
    duration_s: float
    width: int
    height: int
    fps: int
    mode: str
    bounces: int
    rings_broken: int
    winner: str
    palette: str
    scale: str
    hook_text: str


@dataclass
class _Ball:
    x: float
    y: float
    vx: float
    vy: float
    r: float
    color: tuple[int, int, int]
    trail: list[tuple[float, float]] = field(default_factory=list)
    alive: bool = True
    score: int = 0
    note_cursor: int = 0
    tag: str = "main"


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


def choose_defaults_for_language(
    language: str,
    mode: str = "auto",
    seed: int | None = None,
) -> tuple[str, str, str]:
    """Choose deterministic-friendly mode, palette, and scale matching channel language."""
    lang = (language or "en").strip().lower()[:2]
    rng = random.Random(seed)
    resolved_mode = mode if mode in PHYSICS_MODES else rng.choice(PHYSICS_MODES)

    if lang == "ja":
        palette = "zen_sakura" if resolved_mode != "pendulum_wave" else "emerald_pulse"
        scale = "hirajoshi_jp"
    elif lang == "vi":
        palette = rng.choice(("emerald_pulse", "cyber_cyan"))
        scale = rng.choice(("pentatonic_warm", "lofi_dream"))
    else:
        palette = rng.choice(("cyber_cyan", "solar_gold"))
        scale = rng.choice(("interstellar_dorian", "pentatonic_warm"))
    return resolved_mode, palette, scale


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


def synthesize_asmr_audio(
    events: list[AudioEvent],
    duration_s: float,
    scale_name: str,
    sample_rate: int = 48000,
    wav_path: Path | None = None,
    melody_name: str = "canon_in_d",
) -> Path:
    """Delegate to the Hybrid MIDI + Foley synthesizer in app.render.asmr_audio."""
    return synthesize_hybrid_asmr_audio(
        events=events,
        duration_s=duration_s,
        scale_name=scale_name,
        melody_name=melody_name,
        sample_rate=sample_rate,
        wav_path=wav_path,
    )


def _add_sparks(
    particles: list[_Particle],
    x: float,
    y: float,
    color: tuple[int, int, int],
    rng: random.Random,
    count: int = 12,
    speed_scale: float = 1.0,
) -> None:
    if len(particles) > 750:
        return
    for _ in range(count):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(95.0, 420.0) * speed_scale
        life = rng.uniform(0.24, 0.65)
        particles.append(
            _Particle(
                x=x,
                y=y,
                vx=math.cos(ang) * spd,
                vy=math.sin(ang) * spd,
                life=life,
                max_life=life,
                size=rng.uniform(2.5, 5.5) * speed_scale,
                color=color,
            )
        )


def _trigger_finale_explosion(
    cx: float,
    cy: float,
    colors: list[tuple[int, int, int]],
    particles: list[_Particle],
    shockwaves: list[_Shockwave],
    events: list[AudioEvent],
    t_now: float,
    s: float,
    w_img: int,
    rng: random.Random,
    foley: str = "",
) -> float:
    """Spawn Act 3 Grand Finale particles, triple shockwaves, and Sub-Bass Boom."""
    events.append(
        AudioEvent(
            time_s=t_now,
            note_idx=0,
            x_norm=cx / max(1, w_img),
            intensity=1.0,
            is_chord=True,
            event_type="boom",
            foley=foley,
        )
    )
    for k in range(160):
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(160.0, 680.0) * s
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
                r=(24.0 + idx_sw * 42.0) * s,
                max_r=(480.0 + idx_sw * 130.0) * s,
                life=0.72 + idx_sw * 0.14,
                max_life=0.72 + idx_sw * 0.14,
                color=colors[(idx_sw * 2) % len(colors)],
            )
        )
    return 14.0 * s


def _angle_in_gap(angle: float, gap_center: float, gap_half: float) -> bool:
    diff = (angle - gap_center + math.pi) % math.tau - math.pi
    return abs(diff) <= gap_half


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


def _resolve_ball_multiply_variant(map_variant: str, seed: int) -> str:
    """Resolve ball_multiply map variant among escape_gate and multiplier_gates."""
    raw = (map_variant or "auto").strip().lower()
    if raw in BALL_MULTIPLY_VARIANTS:
        return raw
    return BALL_MULTIPLY_VARIANTS[seed % len(BALL_MULTIPLY_VARIANTS)]


def _generate_ring_cracks(
    cx: float, cy: float, arena_r: float, s: float, seed: int
) -> list[list[tuple[float, float]]]:
    """Pre-compute 16 deterministic glowing fracture crack polylines on the ring wall."""
    rng = random.Random(seed + 401)
    cracks: list[list[tuple[float, float]]] = []
    for k in range(16):
        base_ang = (k / 16.0) * math.tau + rng.uniform(-0.14, 0.14)
        pts: list[tuple[float, float]] = []
        cur_r = arena_r + 6.0 * s
        cur_a = base_ang
        for seg in range(5):
            pts.append((cx + math.cos(cur_a) * cur_r, cy + math.sin(cur_a) * cur_r))
            cur_r -= rng.uniform(8.0, 16.0) * s * (1.0 if seg < 3 else -0.6)
            cur_a += rng.uniform(-0.08, 0.08)
        cracks.append(pts)
    return cracks


def _generate_floor_cracks(
    hop_l: float, hop_r: float, hop_b: float, s: float, seed: int
) -> list[list[tuple[float, float]]]:
    """Pre-compute 14 deterministic zigzag fracture cracks across the glass hopper floor."""
    rng = random.Random(seed + 509)
    cracks: list[list[tuple[float, float]]] = []
    span = hop_r - hop_l
    for k in range(14):
        frac = (k + 0.5) / 14.0
        x_cur = hop_l + span * (0.08 + 0.84 * frac) + rng.uniform(-10, 10) * s
        y_cur = hop_b - 6.0 * s
        pts: list[tuple[float, float]] = [(x_cur, y_cur)]
        for _ in range(4):
            x_cur += rng.uniform(-22, 22) * s
            y_cur += rng.uniform(5.0, 11.0) * s
            pts.append((max(hop_l + 6 * s, min(hop_r - 6 * s, x_cur)), y_cur))
        cracks.append(pts)
    return cracks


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

    # Progressive glowing fracture lines on ring wall (25%, 50%, 75%, 90%)
    crack_counts = (0, 3, 6, 10, 16)
    n_cracks = crack_counts[max(0, min(4, crack_stage))]
    if n_cracks > 0:
        crack_col = _blend_rgb((140, 248, 255), (255, 255, 255), 0.55)
        for pts in ring_cracks[:n_cracks]:
            shifted = [(px + ox, py + oy) for px, py in pts]
            md.line(shifted, fill=crack_col, width=max(1, int(2.6 * s)))
            g_shifted = [(px * gx_scale, py * gy_scale) for px, py in shifted]
            gd.line(g_shifted, fill=(220, 255, 255), width=max(1, int(3 * s * gx_scale)))

    # Glowing portal beam bridging the 44-deg Escape Gap + flanking portal nodes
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

    # Floating "x2 PORTAL" badge near the gap
    mid_x = cx + math.cos(gap_angle) * (arena_r + 30 * s) + ox
    mid_y = cy + math.sin(gap_angle) * (arena_r + 30 * s) + oy
    lbl = "×2"
    lw = sub_font.getlength(lbl) if hasattr(sub_font, "getlength") else 24
    md.text((mid_x - lw * 0.5, mid_y - 12 * s), lbl, font=sub_font, fill=portal_col)

    # Central spinning diamond + bar bumper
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

    # Left & right vertical neon glass chamber walls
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

    # Top Dropper Nozzle
    noz_col = _blend_rgb(palette["primary"], (255, 255, 255), nozzle_flash * 0.85)
    noz_pts = [
        (cx - 46 * s + ox, hop_t - 18 * s + oy),
        (cx + 46 * s + ox, hop_t - 18 * s + oy),
        (cx + 22 * s + ox, hop_t + 16 * s + oy),
        (cx - 22 * s + ox, hop_t + 16 * s + oy),
    ]
    md.polygon(noz_pts, fill=(18, 32, 54), outline=noz_col)
    gd.polygon([(px * gx_scale, py * gy_scale) for px, py in noz_pts], outline=noz_col)

    # Central laser splitter triangle / prism
    pcol = _blend_rgb(palette["secondary"], (255, 255, 255), prism_flash * 0.8)
    prism_pts = [
        (cx + ox, prism_cy - 34 * s + oy),
        (cx + prism_half_w + ox, prism_cy + 28 * s + oy),
        (cx - prism_half_w + ox, prism_cy + 28 * s + oy),
    ]
    md.polygon(prism_pts, fill=_blend_rgb(palette["bg_edge"], pcol, 0.35), outline=pcol)
    gd.polygon([(px * gx_scale, py * gy_scale) for px, py in prism_pts], outline=pcol)

    # Staggered neon bounce pegs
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

    # Two oscillating Multiplier Gate Bars (cyan x2, gold +5/x2)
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

    # Bottom Glass Vessel Floor + Progressive Fracture Cracks + PRESSURE % Gauge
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

        # PRESSURE % gauge bar below the glass floor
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
        # Tumbling shattered glass shards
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


def render_physics_asmr(
    config: PhysicsASMRConfig,
    output_dir: Path | None = None,
    channel_slug: str = "physics-asmr",
) -> PhysicsASMRResult:
    """Simulate a 2D physics ASMR scene with Act 3 finale, synthesize audio, and encode MP4."""
    settings = get_settings()
    seed = config.seed if config.seed is not None else random.randint(1, 999_999)
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    mode, auto_pal, auto_scale = choose_defaults_for_language(
        config.language, mode=config.mode, seed=seed
    )
    palette_name = config.palette if config.palette in PALETTES else auto_pal
    scale_name = config.scale if config.scale in SCALES_HZ else auto_scale
    palette = PALETTES[palette_name]

    out_W = max(240, int(config.width))
    out_H = max(320, int(config.height))
    if max(out_W, out_H) > 1280:
        W = max(240, ((out_W * 2) // 3) // 2 * 2)
        H = max(320, ((out_H * 2) // 3) // 2 * 2)
    else:
        W, H = out_W, out_H

    fps = max(15, int(config.fps))
    duration_s = max(2.0, float(config.duration_s))
    total_frames = int(round(duration_s * fps))
    dt_frame = 1.0 / float(fps)
    substeps = 6 if mode == "ball_multiply" else 8
    dt_sub = dt_frame / float(substeps)
    s = min(W / 1080.0, H / 1920.0)

    lang_key = (config.language or "en").strip().lower()[:2]
    map_variant = (
        _resolve_ball_multiply_variant(config.map_variant, seed) if mode == "ball_multiply" else ""
    )
    melody_name = choose_melody_for_language(config.language, melody=config.melody, seed=seed)

    if config.hook_text.strip():
        hook_text = config.hook_text.strip()
    elif mode == "ball_multiply" and map_variant == "multiplier_gates":
        hook_text = {
            "en": "1 Ball Through Laser Gates · Wait for Shatter",
            "ja": "1つの玉が増殖ゲート通過 · ガラス決壊の瞬間",
            "vi": "1 bóng qua cổng laser nhân đôi · Chờ vỡ kính",
        }.get(lang_key, "1 Ball Through Laser Gates · Wait for Shatter")
    else:
        hook_text = _HOOK_DEFAULTS.get(mode, _HOOK_DEFAULTS["ball_multiply"]).get(
            lang_key, _HOOK_DEFAULTS["ball_multiply"]["en"]
        )

    if mode == "ball_multiply" and map_variant == "multiplier_gates":
        finale_headline = {
            "en": "GLASS SHATTERED!",
            "ja": "ガラス粉砕 · 決壊!",
            "vi": "VỠ KÍNH · XẢ THÁC BÓNG!",
        }.get(lang_key, "GLASS SHATTERED!")
    else:
        finale_headline = _FINALE_TEXTS.get(mode, _FINALE_TEXTS["ball_multiply"]).get(
            lang_key, _FINALE_TEXTS["ball_multiply"]["en"]
        )

    date_folder = datetime.now().strftime("%Y-%m-%d")
    base_out = output_dir or (settings.out_dir / date_folder / channel_slug)
    base_out.mkdir(parents=True, exist_ok=True)
    stem = f"{channel_slug}-{mode}-{uuid.uuid4().hex[:8]}"
    output_path = base_out / f"{stem}.mp4"
    thumbnail_path = base_out / f"{stem}.jpg"

    bg_arr = _build_background(W, H, palette, seed=seed)
    bg_img = Image.fromarray(bg_arr, mode="RGB")
    hud_font = _resolve_hud_font(config.language, max(16, int(40 * s)))
    sub_font = _resolve_hud_font(config.language, max(12, int(25 * s)))
    finale_font = _resolve_hud_font(config.language, max(16, int(38 * s)))

    glow_w = max(64, W // 5)
    glow_h = max(64, H // 5)
    gx_scale = glow_w / float(W)
    gy_scale = glow_h / float(H)
    blur_radius = max(1.5, 3.2 * s)

    events: list[AudioEvent] = []
    particles: list[_Particle] = []
    shockwaves: list[_Shockwave] = []
    bounces = 0
    rings_broken = 0
    winner = ""
    best_thumb_score = -1.0
    best_thumb_img: Image.Image | None = None
    shake_mag = 0.0
    finale_triggered = False
    finale_t_start = 0.0

    ring_colors: list[tuple[int, int, int]] = palette["ring_colors"]
    cx = W * 0.5
    cy = H * 0.53 if W <= H else H * 0.52
    arena_r = 435.0 * s
    arena_flash = 0.0

    # --- Mode 1: ball_multiply v3 (escape_gate & multiplier_gates, vectorized up to 2048) ---
    max_balls = max(32, min(2048, int(config.target_count or 1024)))
    mul_pos = np.zeros((max_balls, 2), dtype=np.float32)
    mul_vel = np.zeros((max_balls, 2), dtype=np.float32)
    mul_cidx = np.zeros((max_balls,), dtype=np.int32)
    mul_trail = np.zeros((8, max_balls, 2), dtype=np.float32)
    mul_trail_head = 0
    mul_trail_filled = 0
    mul_active = 1
    mul_next_wave_t = 0.0
    mul_sprites_big: list[np.ndarray] = []
    mul_sprites_mid: list[np.ndarray] = []
    mul_sprites_small: list[np.ndarray] = []
    mul_trail_sprites_big: list[np.ndarray] = []
    mul_trail_sprites_mid: list[np.ndarray] = []
    mul_trail_sprites_small: list[np.ndarray] = []
    mul_target_r = 5.5 * s if max_balls >= 1800 else (7.5 * s if max_balls >= 900 else 10.2 * s)
    float_tags: list[_FloatTag] = []
    shards: list[_GlassShard] = []
    crack_stage = 0
    ring_cracks: list[list[tuple[float, float]]] = []
    floor_cracks: list[list[tuple[float, float]]] = []

    # Map A (escape_gate) state
    eg_gap_angle = -math.pi * 0.25
    eg_gap_half = math.radians(22.0)
    eg_gap_omega = 1.05
    eg_bumper_ang = 0.35
    eg_bumper_omega = -1.85
    eg_bumper_len = 112.0 * s
    eg_bumper_thick = 14.0 * s
    eg_portal_flash = 0.0
    eg_bumper_flash = 0.0
    eg_last_split_t = -1.0

    # Map B (multiplier_gates) state
    hop_l = W * 0.12
    hop_r = W * 0.88
    hop_t = H * 0.22
    hop_b = H * 0.82
    hop_w = hop_r - hop_l
    hop_h = hop_b - hop_t
    prism_cy = hop_t + hop_h * 0.22
    prism_half_w = 56.0 * s
    g1_y = hop_t + hop_h * 0.39
    g1_w = hop_w * 0.44
    g2_y = hop_t + hop_h * 0.64
    g2_w = hop_w * 0.46
    g1_cx = cx
    g2_cx = cx
    g1_flash = 0.0
    g2_flash = 0.0
    nozzle_flash = 0.0
    prism_flash = 0.0
    floor_shattered = False
    mg_last_spawn_t = -1.0
    mg_recirc_timer = 0.0
    mul_prev_y = np.zeros((max_balls,), dtype=np.float32)
    mul_gate_cd = np.zeros((max_balls,), dtype=np.float32)
    mg_pegs: list[dict[str, Any]] = []

    if mode == "ball_multiply":
        arena_r = 415.0 * s
        mul_sprites_big = _build_ball_sprites(ring_colors, max(8.0, 16.0 * s))
        mul_sprites_mid = _build_ball_sprites(ring_colors, max(5.0, 10.5 * s))
        mul_sprites_small = _build_ball_sprites(ring_colors, mul_target_r)
        mul_trail_sprites_big = [
            (arr.astype(np.float32) * 0.42).astype(np.uint8)
            for arr in _build_ball_sprites(ring_colors, max(5.0, 10.0 * s))
        ]
        mul_trail_sprites_mid = [
            (arr.astype(np.float32) * 0.36).astype(np.uint8)
            for arr in _build_ball_sprites(ring_colors, max(3.5, 6.8 * s))
        ]
        mul_trail_sprites_small = [
            (arr.astype(np.float32) * 0.32).astype(np.uint8)
            for arr in _build_ball_sprites(ring_colors, max(2.2, mul_target_r * 0.72))
        ]
        if map_variant == "escape_gate":
            mul_pos[0] = [cx - 32 * s, cy - 90 * s]
            mul_vel[0] = [345.0 * s, -175.0 * s]
            mul_cidx[0] = 0
            mul_next_wave_t = min(1.8, duration_s * 0.14)
            ring_cracks = _generate_ring_cracks(cx, cy, arena_r, s, seed)
        else:
            mul_pos[0] = [cx + rng.uniform(-10, 10) * s, hop_t + 26 * s]
            mul_vel[0] = [rng.choice((-1, 1)) * 115.0 * s, 145.0 * s]
            mul_prev_y[0] = mul_pos[0, 1]
            mul_cidx[0] = 0
            mul_next_wave_t = min(1.8, duration_s * 0.14)
            floor_cracks = _generate_floor_cracks(hop_l, hop_r, hop_b, s, seed)
            mg_pegs = [
                {
                    "x": cx - hop_w * 0.28,
                    "y": hop_t + hop_h * 0.27,
                    "r": 14.0 * s,
                    "color": ring_colors[0],
                    "flash": 0.0,
                },
                {
                    "x": cx + hop_w * 0.28,
                    "y": hop_t + hop_h * 0.27,
                    "r": 14.0 * s,
                    "color": ring_colors[1],
                    "flash": 0.0,
                },
            ]
            for idx_p in range(5):
                px_p = (hop_l + 72 * s) + idx_p * ((hop_w - 144 * s) / 4.0)
                mg_pegs.append(
                    {
                        "x": px_p,
                        "y": hop_t + hop_h * 0.52,
                        "r": 13.0 * s,
                        "color": ring_colors[(idx_p + 2) % len(ring_colors)],
                        "flash": 0.0,
                    }
                )
            for idx_p in range(4):
                px_p = (hop_l + 96 * s) + idx_p * ((hop_w - 192 * s) / 3.0)
                mg_pegs.append(
                    {
                        "x": px_p,
                        "y": hop_t + hop_h * 0.74,
                        "r": 12.0 * s,
                        "color": ring_colors[(idx_p + 4) % len(ring_colors)],
                        "flash": 0.0,
                    }
                )

    # --- Mode 2 & 5: ring_escape / ball_duel ---
    rings: list[dict[str, Any]] = []
    if mode in ("ring_escape", "ball_duel"):
        count = config.num_rings if mode == "ring_escape" else 8
        min_r = 125.0 * s
        max_r = 455.0 * s
        step_r = (max_r - min_r) / max(1, count - 1)
        for idx in range(count):
            rings.append(
                {
                    "r": min_r + idx * step_r,
                    "angle": rng.uniform(0.0, math.tau),
                    "omega": (1.15 + idx * 0.16) * (1 if idx % 2 == 0 else -1),
                    "gap_half": math.radians(25.0 if mode == "ring_escape" else 29.0),
                    "color": ring_colors[idx % len(ring_colors)],
                    "flash": 0.0,
                    "alive": True,
                }
            )

    # --- Mode 3: plinko_maze (+ Golden Mega-Ball 10x) ---
    plinko_pegs: list[dict[str, Any]] = []
    plinko_rails: list[tuple[float, float, float, float]] = []
    plinko_spinners: list[dict[str, Any]] = []
    plinko_buckets: list[dict[str, Any]] = []
    plinko_drop_timer = 0.0
    plinko_balls_dropped = 0
    plinko_total_score = 0
    golden_spawned = False
    board_l = cx - 440.0 * s
    board_r = cx + 440.0 * s
    board_t = H * 0.17
    board_b = H * 0.85

    if mode == "plinko_maze":
        plinko_rails = [
            (board_l + 20 * s, board_t + 55 * s, cx - 140 * s, board_t + 205 * s),
            (board_r - 20 * s, board_t + 55 * s, cx + 140 * s, board_t + 205 * s),
            (cx - 290 * s, board_t + 360 * s, cx - 110 * s, board_t + 465 * s),
            (cx + 290 * s, board_t + 360 * s, cx + 110 * s, board_t + 465 * s),
        ]
        rows = 7
        peg_y0 = board_t + 275 * s
        peg_dy = (board_b - 220 * s - peg_y0) / max(1, rows - 1)
        peg_dx = 108.0 * s
        for r_idx in range(rows):
            cols = 7 if r_idx % 2 == 0 else 6
            start_x = cx - (cols - 1) * peg_dx * 0.5
            py = peg_y0 + r_idx * peg_dy
            for c_idx in range(cols):
                plinko_pegs.append(
                    {
                        "x": start_x + c_idx * peg_dx,
                        "y": py,
                        "r": 14.0 * s,
                        "color": ring_colors[(r_idx + c_idx) % len(ring_colors)],
                        "flash": 0.0,
                    }
                )
        plinko_spinners = [
            {
                "x": cx - 170 * s,
                "y": peg_y0 + peg_dy * 2.5,
                "len": 85 * s,
                "ang": 0.2,
                "omega": 2.1,
            },
            {
                "x": cx + 170 * s,
                "y": peg_y0 + peg_dy * 2.5,
                "len": 85 * s,
                "ang": 1.1,
                "omega": -2.3,
            },
        ]
        mults = [1, 3, 10, 3, 1]
        bucket_cols = [
            palette["secondary"],
            palette["primary"],
            palette["accent"],
            palette["primary"],
            palette["secondary"],
        ]
        bw = (board_r - board_l) / len(mults)
        for idx, m_val in enumerate(mults):
            bx0 = board_l + idx * bw
            plinko_buckets.append(
                {
                    "x0": bx0,
                    "x1": bx0 + bw,
                    "y": board_b - 95 * s,
                    "mult": m_val,
                    "color": bucket_cols[idx],
                    "hits": 0,
                    "flash": 0.0,
                }
            )

    # --- Mode 6: pendulum_wave ---
    pendulums: list[dict[str, Any]] = []
    pend_sync_t = max(1.5, duration_s - 3.2)
    pend_pivot_y = H * 0.21
    if mode == "pendulum_wave":
        num_pend = 16
        base_cycles = max(6, int(round(pend_sync_t * 0.48)))
        for idx in range(num_pend):
            freq_hz = (base_cycles + idx) / pend_sync_t
            pendulums.append(
                {
                    "len": (240.0 + idx * 54.0) * s,
                    "omega": math.tau * freq_hz,
                    "max_ang": math.radians(34.0),
                    "prev_sign": 1,
                    "flash": 0.0,
                    "color": ring_colors[idx % len(ring_colors)],
                    "x": cx,
                    "y": pend_pivot_y + (240.0 + idx * 54.0) * s,
                    "trail": [],
                }
            )

    # --- Mode 7: block_breaker (Pixel-Art Neon Grid) ---
    bricks: list[dict[str, Any]] = []
    bb_l = cx - 420.0 * s
    bb_r = cx + 420.0 * s
    bb_t = H * 0.19
    bb_b = H * 0.84
    total_bricks = 0
    broken_bricks = 0
    if mode == "block_breaker":
        pattern = _PIXEL_ART_PATTERNS[seed % len(_PIXEL_ART_PATTERNS)]
        cols_n = len(pattern[0])
        cell_w = (bb_r - bb_l - 80 * s) / cols_n
        cell_h = cell_w * 0.85
        grid_x0 = cx - (cols_n * cell_w) * 0.5
        grid_y0 = bb_t + 65 * s
        for r_i, row_str in enumerate(pattern):
            for c_i, ch in enumerate(row_str):
                if ch == ".":
                    continue
                is_pow = ch == "2"
                bricks.append(
                    {
                        "x0": grid_x0 + c_i * cell_w + 3 * s,
                        "y0": grid_y0 + r_i * cell_h + 3 * s,
                        "x1": grid_x0 + (c_i + 1) * cell_w - 3 * s,
                        "y1": grid_y0 + (r_i + 1) * cell_h - 3 * s,
                        "color": palette["accent"]
                        if is_pow
                        else ring_colors[(r_i + c_i) % len(ring_colors)],
                        "powerup": is_pow,
                        "alive": True,
                    }
                )
        total_bricks = len(bricks)

    # Scalar balls list (for non-vectorized modes)
    balls: list[_Ball] = []
    if mode == "plinko_maze":
        balls.append(
            _Ball(
                x=cx + rng.uniform(-70, 70) * s,
                y=board_t + 30 * s,
                vx=rng.uniform(-90, 90) * s,
                vy=90.0 * s,
                r=18.0 * s,
                color=palette["primary"],
                note_cursor=0,
            )
        )
        plinko_balls_dropped = 1
    elif mode == "ring_escape":
        balls.append(
            _Ball(
                x=cx + rng.uniform(-18, 18) * s,
                y=cy - 30 * s,
                vx=rng.choice((-1, 1)) * 350.0 * s,
                vy=-260.0 * s,
                r=19.0 * s,
                color=palette["primary"],
            )
        )
    elif mode == "growing_ball":
        balls.append(
            _Ball(
                x=cx - 35 * s,
                y=cy - 80 * s,
                vx=440.0 * s,
                vy=-190.0 * s,
                r=18.0 * s,
                color=palette["primary"],
            )
        )
    elif mode == "ball_duel":
        balls.append(
            _Ball(
                x=cx - 28 * s,
                y=cy - 20 * s,
                vx=-340.0 * s,
                vy=-260.0 * s,
                r=17.0 * s,
                color=palette["primary"],
                tag="CYAN",
            )
        )
        balls.append(
            _Ball(
                x=cx + 28 * s,
                y=cy - 20 * s,
                vx=320.0 * s,
                vy=-290.0 * s,
                r=17.0 * s,
                color=palette["accent"],
                note_cursor=2,
                tag="GOLD",
            )
        )
    elif mode == "block_breaker":
        balls.append(
            _Ball(
                x=cx - 90 * s,
                y=bb_b - 90 * s,
                vx=420.0 * s,
                vy=-640.0 * s,
                r=15.0 * s,
                color=palette["primary"],
            )
        )
        balls.append(
            _Ball(
                x=cx + 90 * s,
                y=bb_b - 90 * s,
                vx=-390.0 * s,
                vy=-670.0 * s,
                r=15.0 * s,
                color=palette["secondary"],
                note_cursor=3,
            )
        )

    gravity = (1350.0 if mode == "plinko_maze" else 980.0) * s
    ffmpeg_bin = str(settings.resolve_ffmpeg())
    tmp_dir = Path(tempfile.gettempdir())
    wav_tmp = tmp_dir / f"orbitreel_asmr_{uuid.uuid4().hex[:8]}.wav"
    err_log = tmp_dir / f"orbitreel_asmr_{uuid.uuid4().hex[:8]}.log"
    video_only_tmp = tmp_dir / f"orbitreel_asmr_v_{uuid.uuid4().hex[:8]}.mp4"

    scale_args = ["-vf", f"scale={out_W}:{out_H}:flags=lanczos"] if (W, H) != (out_W, out_H) else []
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
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        *scale_args,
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

    with err_log.open("wb") as log_fp:
        proc = subprocess.Popen(
            ff_vid_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=log_fp,
        )
        assert proc.stdin is not None
        stdin_pipe = proc.stdin

        def _write_frame_cb(img: Image.Image) -> None:
            stdin_pipe.write(img.tobytes())

        delegated_mode = (
            mode
            in (
                "softness_ladder_0_100",
                "elements_honey_drop",
                "territory_war",
                "marble_race",
            )
            or mode in MATERIAL_V2_MODES
            or mode in CASCADE_MODES
        )
        try:
            if delegated_mode:
                fonts_bundle = {
                    "hud": hud_font,
                    "sub": sub_font,
                    "finale": finale_font,
                    "big": finale_font,
                    "small": sub_font,
                }
                if mode in ("softness_ladder_0_100", "elements_honey_drop"):
                    sub_res = render_material_lab_frames(
                        config,
                        palette,
                        W,
                        H,
                        fps,
                        total_frames,
                        fonts_bundle,
                        bg_img,
                        _write_frame_cb,
                    )
                elif mode in MATERIAL_V2_MODES:
                    sub_res = render_material_v2_frames(
                        config,
                        palette,
                        W,
                        H,
                        fps,
                        total_frames,
                        fonts_bundle,
                        bg_img,
                        _write_frame_cb,
                    )
                elif mode in CASCADE_MODES:
                    sub_res = render_cascade_frames(
                        config,
                        palette,
                        W,
                        H,
                        fps,
                        total_frames,
                        fonts_bundle,
                        bg_img,
                        _write_frame_cb,
                    )
                else:
                    sub_res = render_arcade_frames(
                        config,
                        palette,
                        W,
                        H,
                        fps,
                        total_frames,
                        fonts_bundle,
                        bg_img,
                        _write_frame_cb,
                    )
                events = list(sub_res.get("events") or [])
                bounces = int(sub_res.get("bounces") or 0)
                rings_broken = int(sub_res.get("rings_broken") or 0)
                winner = str(sub_res.get("winner") or mode.upper())
                if sub_res.get("hook_text"):
                    hook_text = str(sub_res["hook_text"])
                best_thumb_img = sub_res.get("best_thumb_img")
                finale_triggered = bool(sub_res.get("finale_triggered"))
            else:
                for frame_idx in range(total_frames):
                    t_frame = frame_idx * dt_frame
                    shake_mag *= 0.84
                    arena_flash *= 0.86

                    # --- Physics Substeps ---
                    for sub_idx in range(substeps):
                        t_sub = t_frame + sub_idx * dt_sub

                        if mode == "ball_multiply":
                            act_end = max(1.2, duration_s * 0.82)
                            min_split_dt = max(0.055, act_end / 42.0)
                            r_ball = mul_target_r + (15.0 * s - mul_target_r) * math.exp(
                                -mul_active / 24.0
                            )
                            prog_frac = min(1.0, (t_sub + 0.12) / max(0.4, act_end * 0.94))
                            scheduled_target = max(
                                2,
                                int(round(max_balls ** (prog_frac**0.78))),
                            )

                            # Decay floating tags & update shards
                            alive_tags: list[_FloatTag] = []
                            for tg in float_tags:
                                tg.life -= dt_sub
                                if tg.life > 0.0:
                                    tg.y += tg.vy * dt_sub
                                    alive_tags.append(tg)
                            float_tags = alive_tags[-14:]

                            if shards:
                                for sh in shards:
                                    sh.vy += gravity * 0.85 * dt_sub
                                    sh.x += sh.vx * dt_sub
                                    sh.y += sh.vy * dt_sub
                                    sh.angle += sh.omega * dt_sub

                            if map_variant == "escape_gate":
                                eg_portal_flash = max(0.0, eg_portal_flash - dt_sub * 3.5)
                                eg_bumper_flash = max(0.0, eg_bumper_flash - dt_sub * 4.5)
                                if not finale_triggered:
                                    eg_gap_angle = (
                                        eg_gap_angle
                                        + (eg_gap_omega + 0.45 * (mul_active / max_balls)) * dt_sub
                                    ) % math.tau
                                    eg_bumper_ang = (
                                        eg_bumper_ang + eg_bumper_omega * dt_sub
                                    ) % math.tau

                                sl = slice(0, mul_active)
                                if not finale_triggered:
                                    mul_vel[sl, 1] += (gravity * 0.68) * dt_sub
                                else:
                                    mul_vel[sl, 1] += (gravity * 0.36) * dt_sub
                                mul_pos[sl] += mul_vel[sl] * dt_sub

                                if not finale_triggered:
                                    # Vectorized inner spinning diamond/bar bumper collision
                                    ca_b = math.cos(eg_bumper_ang)
                                    sa_b = math.sin(eg_bumper_ang)
                                    dx_b = mul_pos[sl, 0] - cx
                                    dy_b = mul_pos[sl, 1] - cy
                                    lx = dx_b * ca_b + dy_b * sa_b
                                    ly = -dx_b * sa_b + dy_b * ca_b
                                    clx = np.clip(lx, -eg_bumper_len, eg_bumper_len)
                                    dlx = lx - clx
                                    dly = ly
                                    dist_b = np.hypot(dlx, dly)
                                    eff_b = eg_bumper_thick + r_ball
                                    hit_b = dist_b < eff_b
                                    if np.any(hit_b):
                                        bi_b = np.flatnonzero(hit_b)
                                        db = np.maximum(1e-4, dist_b[bi_b])
                                        nlx = dlx[bi_b] / db
                                        nly = dly[bi_b] / db
                                        nx_b = nlx * ca_b - nly * sa_b
                                        ny_b = nlx * sa_b + nly * ca_b
                                        push = eff_b - dist_b[bi_b]
                                        mul_pos[bi_b, 0] += nx_b * push
                                        mul_pos[bi_b, 1] += ny_b * push
                                        vn_b = mul_vel[bi_b, 0] * nx_b + mul_vel[bi_b, 1] * ny_b
                                        kick = vn_b < 0
                                        if np.any(kick):
                                            ki = bi_b[kick]
                                            knx = nx_b[kick]
                                            kny = ny_b[kick]
                                            kvn = vn_b[kick]
                                            rx_k = mul_pos[ki, 0] - cx
                                            ry_k = mul_pos[ki, 1] - cy
                                            mul_vel[ki, 0] = (
                                                mul_vel[ki, 0] - 1.98 * kvn * knx
                                            ) - eg_bumper_omega * ry_k * 0.35
                                            mul_vel[ki, 1] = (
                                                mul_vel[ki, 1] - 1.98 * kvn * kny
                                            ) + eg_bumper_omega * rx_k * 0.35
                                            eg_bumper_flash = 1.0
                                            bounces += int(len(ki))
                                            if sub_idx == 0:
                                                events.append(
                                                    AudioEvent(
                                                        time_s=t_sub,
                                                        note_idx=bounces,
                                                        x_norm=float(mul_pos[int(ki[0]), 0]) / W,
                                                        intensity=0.82,
                                                        foley="wood_tock",
                                                    )
                                                )

                                    # Ring wall & 44-deg Escape Gap Portal check
                                    lim_r = arena_r - r_ball
                                    dx_v = mul_pos[sl, 0] - cx
                                    dy_v = mul_pos[sl, 1] - cy
                                    dist_v = np.hypot(dx_v, dy_v)
                                    hit_mask = dist_v >= lim_r
                                    spawn_triggered = False
                                    if np.any(hit_mask):
                                        idxs = np.flatnonzero(hit_mask)
                                        ang_h = np.arctan2(dy_v[idxs], dx_v[idxs])
                                        d_ang = np.abs(
                                            (ang_h - eg_gap_angle + math.pi) % math.tau - math.pi
                                        )
                                        in_gap = d_ang <= (eg_gap_half + 0.08)
                                        esc_idxs = idxs[in_gap]
                                        wall_idxs = idxs[~in_gap]

                                        if len(wall_idxs) > 0:
                                            h_dist = np.maximum(1e-4, dist_v[wall_idxs])
                                            nx = dx_v[wall_idxs] / h_dist
                                            ny = dy_v[wall_idxs] / h_dist
                                            mul_pos[wall_idxs, 0] = cx + nx * lim_r
                                            mul_pos[wall_idxs, 1] = cy + ny * lim_r
                                            vn = (
                                                mul_vel[wall_idxs, 0] * nx
                                                + mul_vel[wall_idxs, 1] * ny
                                            )
                                            bounce_mask = vn > 0
                                            if np.any(bounce_mask):
                                                bi = wall_idxs[bounce_mask]
                                                bnx = nx[bounce_mask]
                                                bny = ny[bounce_mask]
                                                bvn = vn[bounce_mask]
                                                mul_vel[bi, 0] -= 1.98 * bvn * bnx
                                                mul_vel[bi, 1] -= 1.98 * bvn * bny
                                                spd = np.hypot(mul_vel[bi, 0], mul_vel[bi, 1])
                                                max_v = 860.0 * s
                                                too_fast = spd > max_v
                                                if np.any(too_fast):
                                                    fi = bi[too_fast]
                                                    fscale = max_v / spd[too_fast]
                                                    mul_vel[fi, 0] *= fscale
                                                    mul_vel[fi, 1] *= fscale
                                                arena_flash = max(arena_flash, 0.55)
                                                bounces += int(len(bi))
                                                if sub_idx == 0:
                                                    first_i = int(bi[0])
                                                    events.append(
                                                        AudioEvent(
                                                            time_s=t_sub,
                                                            note_idx=bounces,
                                                            x_norm=float(mul_pos[first_i, 0]) / W,
                                                            intensity=0.76,
                                                            foley="glass_clink",
                                                        )
                                                    )

                                        if len(esc_idxs) > 0:
                                            # Teleport escaped balls back into top-center arena drop
                                            n_esc = len(esc_idxs)
                                            mul_pos[esc_idxs, 0] = cx + np_rng.uniform(
                                                -36 * s, 36 * s, size=n_esc
                                            ).astype(np.float32)
                                            mul_pos[esc_idxs, 1] = (
                                                cy
                                                - arena_r * 0.54
                                                + np_rng.uniform(
                                                    -14 * s, 14 * s, size=n_esc
                                                ).astype(np.float32)
                                            )
                                            mul_vel[esc_idxs, 0] = np_rng.uniform(
                                                -260 * s, 260 * s, size=n_esc
                                            ).astype(np.float32)
                                            mul_vel[esc_idxs, 1] = np_rng.uniform(
                                                180 * s, 360 * s, size=n_esc
                                            ).astype(np.float32)
                                            mul_trail[:, esc_idxs, :] = mul_pos[esc_idxs][
                                                None, :, :
                                            ]
                                            spawn_triggered = True

                                    # Failsafe pacing so video never stalls if first ball misses gap
                                    need_failsafe = (
                                        t_sub >= mul_next_wave_t
                                        and mul_active < scheduled_target
                                        and (t_sub - eg_last_split_t) > max(0.32, act_end / 10.0)
                                    )
                                    if (
                                        (spawn_triggered or need_failsafe)
                                        and mul_active < max_balls
                                        and t_sub >= eg_last_split_t + min_split_dt
                                    ):
                                        old_n = mul_active
                                        batch = (
                                            old_n
                                            if old_n < 16
                                            else max(1, old_n // 5, scheduled_target - old_n)
                                        )
                                        new_n = min(max_balls, old_n + batch)
                                        added = new_n - old_n
                                        if added > 0:
                                            px_p = cx + math.cos(eg_gap_angle) * (arena_r * 0.88)
                                            py_p = cy + math.sin(eg_gap_angle) * (arena_r * 0.88)
                                            mul_pos[old_n:new_n, 0] = cx + np_rng.uniform(
                                                -34 * s, 34 * s, size=added
                                            ).astype(np.float32)
                                            mul_pos[old_n:new_n, 1] = (
                                                cy
                                                - arena_r * 0.52
                                                + np_rng.uniform(
                                                    -16 * s, 16 * s, size=added
                                                ).astype(np.float32)
                                            )
                                            angles_s = np_rng.uniform(
                                                0.2, math.pi - 0.2, size=added
                                            ).astype(np.float32)
                                            spds_s = np_rng.uniform(
                                                230 * s, 480 * s, size=added
                                            ).astype(np.float32)
                                            mul_vel[old_n:new_n, 0] = np.cos(angles_s) * spds_s
                                            mul_vel[old_n:new_n, 1] = np.sin(angles_s) * spds_s
                                            mul_cidx[old_n:new_n] = (
                                                mul_cidx[np.arange(added) % old_n] + 1
                                            ) % len(ring_colors)
                                            mul_trail[:, old_n:new_n, :] = mul_pos[old_n:new_n][
                                                None, :, :
                                            ]
                                            mul_active = new_n
                                            eg_last_split_t = t_sub
                                            mul_next_wave_t = t_sub + max(0.16, act_end / 18.0)
                                            eg_portal_flash = 1.0
                                            bounces += 1
                                            tag_txt = "+1 → ×2" if added == 1 else f"+{added} → ×2"
                                            float_tags.append(
                                                _FloatTag(
                                                    x=px_p,
                                                    y=py_p - 14 * s,
                                                    vy=-75.0 * s,
                                                    text=tag_txt,
                                                    color=palette["accent"],
                                                    life=0.85,
                                                    max_life=0.85,
                                                )
                                            )
                                            shockwaves.append(
                                                _Shockwave(
                                                    x=px_p,
                                                    y=py_p,
                                                    r=14 * s,
                                                    max_r=115 * s,
                                                    life=0.42,
                                                    max_life=0.42,
                                                    color=palette["accent"],
                                                )
                                            )
                                            _add_sparks(
                                                particles,
                                                px_p,
                                                py_p,
                                                palette["accent"],
                                                rng,
                                                count=10,
                                                speed_scale=s,
                                            )
                                            events.append(
                                                AudioEvent(
                                                    time_s=t_sub,
                                                    note_idx=int(math.log2(max(2, new_n))) + 2,
                                                    x_norm=px_p / W,
                                                    intensity=0.92,
                                                    is_chord=new_n >= 64,
                                                    foley="gate_chime",
                                                )
                                            )

                                    # Progressive ring fractures at 25%, 50%, 75%, 90%
                                    cap_pct = mul_active / float(max_balls)
                                    next_stage = (
                                        4
                                        if cap_pct >= 0.90
                                        else (
                                            3
                                            if cap_pct >= 0.75
                                            else (
                                                2
                                                if cap_pct >= 0.50
                                                else (1 if cap_pct >= 0.25 else 0)
                                            )
                                        )
                                    )
                                    if next_stage > crack_stage:
                                        crack_stage = next_stage
                                        arena_flash = 1.0
                                        events.append(
                                            AudioEvent(
                                                time_s=t_sub,
                                                note_idx=crack_stage + 4,
                                                x_norm=0.5,
                                                intensity=0.88,
                                                foley="glass_clink",
                                            )
                                        )

                                    if mul_active >= max_balls or t_sub >= act_end:
                                        finale_triggered = True
                                        finale_t_start = t_sub
                                        crack_stage = 4
                                        shake_mag = _trigger_finale_explosion(
                                            cx,
                                            cy,
                                            ring_colors,
                                            particles,
                                            shockwaves,
                                            events,
                                            t_sub,
                                            s,
                                            W,
                                            rng,
                                            foley="glass_shatter",
                                        )
                                        act_slice = slice(0, mul_active)
                                        dx_v = mul_pos[act_slice, 0] - cx
                                        dy_v = mul_pos[act_slice, 1] - cy
                                        d_v = np.maximum(1.0, np.hypot(dx_v, dy_v))
                                        boost = np_rng.uniform(
                                            420.0 * s, 880.0 * s, size=mul_active
                                        ).astype(np.float32)
                                        mul_vel[act_slice, 0] = (dx_v / d_v) * boost
                                        mul_vel[act_slice, 1] = (dy_v / d_v) * boost
                                else:
                                    # Screen edge bounce in Act 3 Supernova chaos
                                    p_x = mul_pos[sl, 0]
                                    p_y = mul_pos[sl, 1]
                                    out_l = p_x < 12 * s
                                    out_r = p_x > W - 12 * s
                                    out_t = p_y < 12 * s
                                    out_b = p_y > H - 12 * s
                                    mul_vel[np.flatnonzero(out_l), 0] = np.abs(
                                        mul_vel[np.flatnonzero(out_l), 0]
                                    )
                                    mul_vel[np.flatnonzero(out_r), 0] = -np.abs(
                                        mul_vel[np.flatnonzero(out_r), 0]
                                    )
                                    mul_vel[np.flatnonzero(out_t), 1] = np.abs(
                                        mul_vel[np.flatnonzero(out_t), 1]
                                    )
                                    mul_vel[np.flatnonzero(out_b), 1] = -np.abs(
                                        mul_vel[np.flatnonzero(out_b), 1]
                                    )

                            else:
                                # Map B: multiplier_gates (Glass Hopper + Prism + Laser Gates)
                                g1_flash = max(0.0, g1_flash - dt_sub * 4.0)
                                g2_flash = max(0.0, g2_flash - dt_sub * 4.0)
                                nozzle_flash = max(0.0, nozzle_flash - dt_sub * 4.0)
                                prism_flash = max(0.0, prism_flash - dt_sub * 4.5)
                                for peg in mg_pegs:
                                    if peg["flash"] > 0.0:
                                        peg["flash"] = max(0.0, peg["flash"] - dt_sub * 4.0)

                                g1_cx = cx + (hop_w * 0.22) * math.sin(t_sub * 1.65)
                                g2_cx = cx - (hop_w * 0.22) * math.sin(t_sub * 1.45 + 0.7)

                                sl = slice(0, mul_active)
                                mul_gate_cd[sl] = np.maximum(0.0, mul_gate_cd[sl] - dt_sub)
                                mul_prev_y[sl] = mul_pos[sl, 1]
                                mul_vel[sl, 1] += (
                                    gravity * (0.58 if floor_shattered else 1.08)
                                ) * dt_sub
                                mul_pos[sl] += mul_vel[sl] * dt_sub

                                if not floor_shattered:
                                    # Hopper side walls & ceiling
                                    out_l = mul_pos[sl, 0] < hop_l + r_ball
                                    out_r = mul_pos[sl, 0] > hop_r - r_ball
                                    out_t = mul_pos[sl, 1] < hop_t + r_ball
                                    if np.any(out_l):
                                        li = np.flatnonzero(out_l)
                                        mul_pos[li, 0] = hop_l + r_ball
                                        mul_vel[li, 0] = np.abs(mul_vel[li, 0]) * 0.85
                                    if np.any(out_r):
                                        ri = np.flatnonzero(out_r)
                                        mul_pos[ri, 0] = hop_r - r_ball
                                        mul_vel[ri, 0] = -np.abs(mul_vel[ri, 0]) * 0.85
                                    if np.any(out_t):
                                        ti = np.flatnonzero(out_t)
                                        mul_pos[ti, 1] = hop_t + r_ball
                                        mul_vel[ti, 1] = np.abs(mul_vel[ti, 1]) * 0.65

                                    # Bottom Glass Floor collision (stacking/pressing on glass)
                                    hit_fl = mul_pos[sl, 1] > hop_b - r_ball
                                    if np.any(hit_fl):
                                        fi = np.flatnonzero(hit_fl)
                                        mul_pos[fi, 1] = hop_b - r_ball
                                        mul_vel[fi, 1] = -np.abs(mul_vel[fi, 1]) * 0.42
                                        mul_vel[fi, 0] *= 0.94

                                    # Central Laser Splitter Prism collision (3 triangle edges)
                                    prism_segs = (
                                        (
                                            cx,
                                            prism_cy - 34 * s,
                                            cx + prism_half_w,
                                            prism_cy + 28 * s,
                                        ),
                                        (
                                            cx - prism_half_w,
                                            prism_cy + 28 * s,
                                            cx,
                                            prism_cy - 34 * s,
                                        ),
                                        (
                                            cx - prism_half_w,
                                            prism_cy + 28 * s,
                                            cx + prism_half_w,
                                            prism_cy + 28 * s,
                                        ),
                                    )
                                    min_pd = r_ball + 4.0 * s
                                    for x1p, y1p, x2p, y2p in prism_segs:
                                        abx, aby = x2p - x1p, y2p - y1p
                                        ab2 = abx * abx + aby * aby
                                        proj = np.clip(
                                            (
                                                (mul_pos[sl, 0] - x1p) * abx
                                                + (mul_pos[sl, 1] - y1p) * aby
                                            )
                                            / max(1e-4, ab2),
                                            0.0,
                                            1.0,
                                        )
                                        cpx = x1p + proj * abx
                                        cpy = y1p + proj * aby
                                        dxp = mul_pos[sl, 0] - cpx
                                        dyp = mul_pos[sl, 1] - cpy
                                        dp = np.hypot(dxp, dyp)
                                        pmask = (dp > 1e-4) & (dp < min_pd)
                                        if np.any(pmask):
                                            pi = np.flatnonzero(pmask)
                                            nxp = dxp[pi] / dp[pi]
                                            nyp = dyp[pi] / dp[pi]
                                            mul_pos[pi, 0] = cpx[pi] + nxp * min_pd
                                            mul_pos[pi, 1] = cpy[pi] + nyp * min_pd
                                            vnp = mul_vel[pi, 0] * nxp + mul_vel[pi, 1] * nyp
                                            neg = vnp < 0
                                            if np.any(neg):
                                                ni = pi[neg]
                                                mul_vel[ni, 0] -= 1.88 * vnp[neg] * nxp[neg]
                                                mul_vel[ni, 1] -= 1.88 * vnp[neg] * nyp[neg]
                                                prism_flash = 1.0
                                                bounces += int(len(ni))

                                    # Staggered Neon Pegs collision (vectorized)
                                    for peg in mg_pegs:
                                        dxp = mul_pos[sl, 0] - peg["x"]
                                        dyp = mul_pos[sl, 1] - peg["y"]
                                        min_d = r_ball + peg["r"]
                                        d2 = dxp * dxp + dyp * dyp
                                        pmask = (d2 > 1e-4) & (d2 < min_d * min_d)
                                        if np.any(pmask):
                                            pi = np.flatnonzero(pmask)
                                            dp = np.sqrt(d2[pi])
                                            nxp = dxp[pi] / dp
                                            nyp = dyp[pi] / dp
                                            mul_pos[pi, 0] = peg["x"] + nxp * min_d
                                            mul_pos[pi, 1] = peg["y"] + nyp * min_d
                                            vnp = mul_vel[pi, 0] * nxp + mul_vel[pi, 1] * nyp
                                            neg = vnp < 0
                                            if np.any(neg):
                                                ni = pi[neg]
                                                mul_vel[ni, 0] -= 1.84 * vnp[neg] * nxp[neg]
                                                mul_vel[ni, 1] -= 1.84 * vnp[neg] * nyp[neg]
                                                peg["flash"] = 1.0
                                                bounces += int(len(ni))
                                                if sub_idx == 0:
                                                    events.append(
                                                        AudioEvent(
                                                            time_s=t_sub,
                                                            note_idx=bounces,
                                                            x_norm=peg["x"] / W,
                                                            intensity=0.72,
                                                            foley="wood_tock",
                                                        )
                                                    )

                                    # Oscillating Laser Multiplier Gates (x2 cyan, +5 / x2 gold)
                                    cross1 = (
                                        (mul_prev_y[sl] < g1_y)
                                        & (mul_pos[sl, 1] >= g1_y)
                                        & (np.abs(mul_pos[sl, 0] - g1_cx) <= g1_w * 0.52)
                                        & (mul_gate_cd[sl] <= 0.0)
                                    )
                                    cross2 = (
                                        (mul_prev_y[sl] < g2_y)
                                        & (mul_pos[sl, 1] >= g2_y)
                                        & (np.abs(mul_pos[sl, 0] - g2_cx) <= g2_w * 0.52)
                                        & (mul_gate_cd[sl] <= 0.0)
                                    )
                                    hit_g1 = np.flatnonzero(cross1)
                                    hit_g2 = np.flatnonzero(cross2)
                                    if len(hit_g1) > 0:
                                        mul_gate_cd[hit_g1] = 0.42
                                        g1_flash = 1.0
                                    if len(hit_g2) > 0:
                                        mul_gate_cd[hit_g2] = 0.42
                                        g2_flash = 1.0

                                    # Top Nozzle recirculation keeps cascade flowing through gates
                                    mg_recirc_timer += dt_sub
                                    if mg_recirc_timer >= 0.14 and mul_active < max_balls:
                                        mg_recirc_timer = 0.0
                                        resting = np.flatnonzero(mul_pos[sl, 1] > hop_b - 48 * s)
                                        if len(resting) > 0:
                                            take_n = min(
                                                len(resting), max(1, min(8, mul_active // 16))
                                            )
                                            chosen = resting[:take_n]
                                            mul_pos[chosen, 0] = cx + np_rng.uniform(
                                                -18 * s, 18 * s, size=take_n
                                            ).astype(np.float32)
                                            mul_pos[chosen, 1] = hop_t + 22 * s
                                            mul_vel[chosen, 0] = np_rng.uniform(
                                                -135 * s, 135 * s, size=take_n
                                            ).astype(np.float32)
                                            mul_vel[chosen, 1] = np_rng.uniform(
                                                120 * s, 210 * s, size=take_n
                                            ).astype(np.float32)
                                            mul_gate_cd[chosen] = 0.0
                                            mul_trail[:, chosen, :] = mul_pos[chosen][None, :, :]
                                            nozzle_flash = 1.0

                                    # Trigger clone burst on gate cross (with smooth pacing floor)
                                    gate_crossed = len(hit_g1) > 0 or len(hit_g2) > 0
                                    need_wave = (
                                        t_sub >= mul_next_wave_t
                                        and mul_active < scheduled_target
                                        and (t_sub - mg_last_spawn_t) > max(0.28, act_end / 10.0)
                                    )
                                    if (
                                        (gate_crossed or need_wave)
                                        and mul_active < max_balls
                                        and t_sub >= mg_last_spawn_t + min_split_dt
                                    ):
                                        is_g2 = len(hit_g2) > 0 and len(hit_g1) == 0
                                        old_n = mul_active
                                        if is_g2 and old_n < 20:
                                            batch = 5
                                            tag_label = "+5!"
                                            tag_col = (255, 204, 77)
                                        else:
                                            batch = (
                                                old_n
                                                if old_n < 16
                                                else max(2, old_n // 4, scheduled_target - old_n)
                                            )
                                            tag_label = "×2!"
                                            tag_col = (255, 204, 77) if is_g2 else (56, 232, 255)
                                        new_n = min(max_balls, old_n + batch)
                                        added = new_n - old_n
                                        if added > 0:
                                            if len(hit_g1) > 0:
                                                sx_g, sy_g = (
                                                    float(mul_pos[int(hit_g1[0]), 0]),
                                                    g1_y + 8 * s,
                                                )
                                            elif len(hit_g2) > 0:
                                                sx_g, sy_g = (
                                                    float(mul_pos[int(hit_g2[0]), 0]),
                                                    g2_y + 8 * s,
                                                )
                                            else:
                                                sx_g, sy_g = g1_cx, g1_y + 8 * s
                                            mul_pos[old_n:new_n, 0] = np.clip(
                                                sx_g
                                                + np_rng.uniform(
                                                    -45 * s, 45 * s, size=added
                                                ).astype(np.float32),
                                                hop_l + 20 * s,
                                                hop_r - 20 * s,
                                            )
                                            mul_pos[old_n:new_n, 1] = sy_g
                                            mul_prev_y[old_n:new_n] = sy_g
                                            mul_vel[old_n:new_n, 0] = np_rng.uniform(
                                                -260 * s, 260 * s, size=added
                                            ).astype(np.float32)
                                            mul_vel[old_n:new_n, 1] = np_rng.uniform(
                                                180 * s, 380 * s, size=added
                                            ).astype(np.float32)
                                            mul_gate_cd[old_n:new_n] = 0.25
                                            mul_cidx[old_n:new_n] = (
                                                mul_cidx[np.arange(added) % old_n] + 1
                                            ) % len(ring_colors)
                                            mul_trail[:, old_n:new_n, :] = mul_pos[old_n:new_n][
                                                None, :, :
                                            ]
                                            mul_active = new_n
                                            mg_last_spawn_t = t_sub
                                            mul_next_wave_t = t_sub + max(0.16, act_end / 18.0)
                                            bounces += 1
                                            float_tags.append(
                                                _FloatTag(
                                                    x=sx_g,
                                                    y=sy_g - 18 * s,
                                                    vy=-85.0 * s,
                                                    text=tag_label,
                                                    color=tag_col,
                                                    life=0.80,
                                                    max_life=0.80,
                                                )
                                            )
                                            _add_sparks(
                                                particles,
                                                sx_g,
                                                sy_g,
                                                tag_col,
                                                rng,
                                                count=10,
                                                speed_scale=s,
                                            )
                                            events.append(
                                                AudioEvent(
                                                    time_s=t_sub,
                                                    note_idx=int(math.log2(max(2, new_n))) + 2,
                                                    x_norm=sx_g / W,
                                                    intensity=0.92,
                                                    is_chord=new_n >= 64,
                                                    foley="gate_chime",
                                                )
                                            )

                                    # Progressive glass floor fracture cracks at 25%, 50%, 75%, 90%
                                    cap_pct = mul_active / float(max_balls)
                                    next_stage = (
                                        4
                                        if cap_pct >= 0.90
                                        else (
                                            3
                                            if cap_pct >= 0.75
                                            else (
                                                2
                                                if cap_pct >= 0.50
                                                else (1 if cap_pct >= 0.25 else 0)
                                            )
                                        )
                                    )
                                    if next_stage > crack_stage:
                                        crack_stage = next_stage
                                        events.append(
                                            AudioEvent(
                                                time_s=t_sub,
                                                note_idx=crack_stage + 4,
                                                x_norm=0.5,
                                                intensity=0.88,
                                                foley="glass_clink",
                                            )
                                        )

                                    # Act 3: Glass Floor SHATTERS -> Waterfall Cascade!
                                    if mul_active >= max_balls or t_sub >= act_end:
                                        floor_shattered = True
                                        finale_triggered = True
                                        finale_t_start = t_sub
                                        crack_stage = 4
                                        for k_sh in range(36):
                                            sx_s = hop_l + (k_sh + 0.5) * (hop_w / 36.0)
                                            shards.append(
                                                _GlassShard(
                                                    x=sx_s,
                                                    y=hop_b,
                                                    vx=rng.uniform(-160, 160) * s,
                                                    vy=rng.uniform(80, 380) * s,
                                                    angle=rng.uniform(0, math.tau),
                                                    omega=rng.uniform(-9.0, 9.0),
                                                    size=rng.uniform(10, 22) * s,
                                                    color=(180, 246, 255)
                                                    if k_sh % 2 == 0
                                                    else (255, 255, 255),
                                                )
                                            )
                                        shake_mag = _trigger_finale_explosion(
                                            cx,
                                            hop_b,
                                            ring_colors,
                                            particles,
                                            shockwaves,
                                            events,
                                            t_sub,
                                            s,
                                            W,
                                            rng,
                                            foley="glass_shatter",
                                        )
                                        act_slice = slice(0, mul_active)
                                        mul_vel[act_slice, 0] += np_rng.uniform(
                                            -340 * s, 340 * s, size=mul_active
                                        ).astype(np.float32)
                                        mul_vel[act_slice, 1] = np_rng.uniform(
                                            -360 * s, 520 * s, size=mul_active
                                        ).astype(np.float32)
                                else:
                                    # Waterfall cascade bouncing across full lower screen!
                                    p_x = mul_pos[sl, 0]
                                    p_y = mul_pos[sl, 1]
                                    out_l = p_x < 14 * s
                                    out_r = p_x > W - 14 * s
                                    out_t = p_y < 14 * s
                                    out_b = p_y > H - 14 * s
                                    if np.any(out_l):
                                        li = np.flatnonzero(out_l)
                                        mul_pos[li, 0] = 14 * s
                                        mul_vel[li, 0] = np.abs(mul_vel[li, 0]) * 0.90
                                    if np.any(out_r):
                                        ri = np.flatnonzero(out_r)
                                        mul_pos[ri, 0] = W - 14 * s
                                        mul_vel[ri, 0] = -np.abs(mul_vel[ri, 0]) * 0.90
                                    if np.any(out_t):
                                        ti = np.flatnonzero(out_t)
                                        mul_pos[ti, 1] = 14 * s
                                        mul_vel[ti, 1] = np.abs(mul_vel[ti, 1]) * 0.85
                                    if np.any(out_b):
                                        bi = np.flatnonzero(out_b)
                                        mul_pos[bi, 1] = H - 14 * s
                                        mul_vel[bi, 1] = -np.abs(mul_vel[bi, 1]) * 0.88

                        elif mode == "plinko_maze":
                            plinko_drop_timer += dt_sub
                            drop_interval = max(0.55, (duration_s - 6.0) / 24.0)
                            if not golden_spawned and t_sub >= max(1.5, duration_s - 5.6):
                                golden_spawned = True
                                plinko_balls_dropped += 1
                                balls.append(
                                    _Ball(
                                        x=cx + rng.uniform(-12, 12) * s,
                                        y=board_t + 26 * s,
                                        vx=rng.uniform(-25, 25) * s,
                                        vy=130.0 * s,
                                        r=24.0 * s,
                                        color=(255, 224, 96),
                                        note_cursor=6,
                                        tag="GOLDEN_10X",
                                    )
                                )
                            elif (
                                plinko_drop_timer >= drop_interval
                                and t_sub < duration_s - 6.0
                                and plinko_balls_dropped < 24
                            ):
                                plinko_drop_timer = 0.0
                                plinko_balls_dropped += 1
                                b_col = ring_colors[plinko_balls_dropped % len(ring_colors)]
                                balls.append(
                                    _Ball(
                                        x=cx + rng.uniform(-190, 190) * s,
                                        y=board_t + 26 * s,
                                        vx=rng.uniform(-140, 140) * s,
                                        vy=rng.uniform(40, 130) * s,
                                        r=17.5 * s,
                                        color=b_col,
                                        note_cursor=plinko_balls_dropped % 5,
                                    )
                                )

                            for sp in plinko_spinners:
                                sp["ang"] += sp["omega"] * dt_sub
                            for peg in plinko_pegs:
                                if peg["flash"] > 0.0:
                                    peg["flash"] = max(0.0, peg["flash"] - dt_sub * 3.5)
                            for bkt in plinko_buckets:
                                if bkt["flash"] > 0.0:
                                    bkt["flash"] = max(0.0, bkt["flash"] - dt_sub * 2.5)

                            for ball in balls:
                                if not ball.alive:
                                    continue
                                ball.vy += gravity * dt_sub
                                if ball.tag == "GOLDEN_10X" and ball.y > H * 0.50:
                                    ball.vx += (cx - ball.x) * 3.2 * dt_sub
                                ball.vx *= 0.9992
                                ball.x += ball.vx * dt_sub
                                ball.y += ball.vy * dt_sub

                                if ball.x - ball.r < board_l:
                                    ball.x = board_l + ball.r
                                    ball.vx = abs(ball.vx) * 0.84
                                elif ball.x + ball.r > board_r:
                                    ball.x = board_r - ball.r
                                    ball.vx = -abs(ball.vx) * 0.84
                                if ball.y - ball.r < board_t:
                                    ball.y = board_t + ball.r
                                    ball.vy = abs(ball.vy) * 0.7

                                for x1, y1, x2, y2 in plinko_rails:
                                    abx, aby = x2 - x1, y2 - y1
                                    ab_len2 = abx * abx + aby * aby
                                    if ab_len2 < 1e-6:
                                        continue
                                    proj = max(
                                        0.0,
                                        min(
                                            1.0,
                                            ((ball.x - x1) * abx + (ball.y - y1) * aby) / ab_len2,
                                        ),
                                    )
                                    px, py = x1 + proj * abx, y1 + proj * aby
                                    dx, dy = ball.x - px, ball.y - py
                                    dist = math.hypot(dx, dy)
                                    min_d = ball.r + 6.0 * s
                                    if 1e-6 < dist < min_d:
                                        nx, ny = dx / dist, dy / dist
                                        ball.x, ball.y = px + nx * min_d, py + ny * min_d
                                        vn = ball.vx * nx + ball.vy * ny
                                        if vn < 0:
                                            ball.vx -= 1.82 * vn * nx
                                            ball.vy -= 1.82 * vn * ny

                                for sp in plinko_spinners:
                                    c_ang, s_ang = math.cos(sp["ang"]), math.sin(sp["ang"])
                                    half = sp["len"]
                                    x1, y1 = sp["x"] - c_ang * half, sp["y"] - s_ang * half
                                    x2, y2 = sp["x"] + c_ang * half, sp["y"] + s_ang * half
                                    abx, aby = x2 - x1, y2 - y1
                                    ab_len2 = abx * abx + aby * aby
                                    proj = max(
                                        0.0,
                                        min(
                                            1.0,
                                            ((ball.x - x1) * abx + (ball.y - y1) * aby) / ab_len2,
                                        ),
                                    )
                                    px, py = x1 + proj * abx, y1 + proj * aby
                                    dx, dy = ball.x - px, ball.y - py
                                    dist = math.hypot(dx, dy)
                                    min_d = ball.r + 7.5 * s
                                    if 1e-6 < dist < min_d:
                                        nx, ny = dx / dist, dy / dist
                                        ball.x, ball.y = px + nx * min_d, py + ny * min_d
                                        rx, ry = px - sp["x"], py - sp["y"]
                                        kick_vx = -sp["omega"] * ry * 0.45
                                        kick_vy = sp["omega"] * rx * 0.45
                                        vn = ball.vx * nx + ball.vy * ny
                                        if vn < 0:
                                            ball.vx = (ball.vx - 1.88 * vn * nx) + kick_vx
                                            ball.vy = (ball.vy - 1.88 * vn * ny) + kick_vy
                                            bounces += 1
                                            ball.note_cursor += 1
                                            events.append(
                                                AudioEvent(
                                                    time_s=t_sub,
                                                    note_idx=ball.note_cursor,
                                                    x_norm=ball.x / W,
                                                    intensity=0.85,
                                                    foley="wood_tock",
                                                )
                                            )
                                            _add_sparks(
                                                particles,
                                                px,
                                                py,
                                                ball.color,
                                                rng,
                                                count=8,
                                                speed_scale=s,
                                            )

                                for peg in plinko_pegs:
                                    dx, dy = ball.x - peg["x"], ball.y - peg["y"]
                                    min_d = ball.r + peg["r"]
                                    d2 = dx * dx + dy * dy
                                    if 1e-6 < d2 < min_d * min_d:
                                        dist = math.sqrt(d2)
                                        nx, ny = dx / dist, dy / dist
                                        ball.x = peg["x"] + nx * min_d
                                        ball.y = peg["y"] + ny * min_d
                                        vn = ball.vx * nx + ball.vy * ny
                                        if vn < 0:
                                            jitter = rng.uniform(-18, 18) * s
                                            ball.vx = (ball.vx - 1.86 * vn * nx) + jitter
                                            ball.vy = ball.vy - 1.86 * vn * ny
                                            peg["flash"] = 1.0
                                            bounces += 1
                                            ball.note_cursor += 1
                                            events.append(
                                                AudioEvent(
                                                    time_s=t_sub,
                                                    note_idx=ball.note_cursor,
                                                    x_norm=ball.x / W,
                                                    intensity=min(
                                                        1.0, 0.55 + abs(vn) / (900.0 * s)
                                                    ),
                                                    foley="wood_tock",
                                                )
                                            )
                                            _add_sparks(
                                                particles,
                                                peg["x"] + nx * peg["r"],
                                                peg["y"] + ny * peg["r"],
                                                peg["color"],
                                                rng,
                                                count=9,
                                                speed_scale=s,
                                            )

                                if ball.y + ball.r >= board_b - 95 * s:
                                    for bkt in plinko_buckets:
                                        if bkt["x0"] <= ball.x <= bkt["x1"]:
                                            bkt["hits"] += 1
                                            bkt["flash"] = 1.0
                                            mult_hit = int(bkt["mult"])
                                            plinko_total_score += (
                                                mult_hit * 5
                                                if ball.tag == "GOLDEN_10X"
                                                else mult_hit
                                            )
                                            if (
                                                ball.tag == "GOLDEN_10X" or mult_hit >= 10
                                            ) and not finale_triggered:
                                                finale_triggered = True
                                                finale_t_start = t_sub
                                                shake_mag = _trigger_finale_explosion(
                                                    ball.x,
                                                    bkt["y"],
                                                    [
                                                        palette["accent"],
                                                        (255, 255, 255),
                                                        palette["primary"],
                                                    ],
                                                    particles,
                                                    shockwaves,
                                                    events,
                                                    t_sub,
                                                    s,
                                                    W,
                                                    rng,
                                                    foley="gate_chime",
                                                )
                                            else:
                                                is_jackpot = mult_hit >= 3
                                                events.append(
                                                    AudioEvent(
                                                        time_s=t_sub,
                                                        note_idx=ball.note_cursor + 3,
                                                        x_norm=ball.x / W,
                                                        intensity=1.0 if is_jackpot else 0.8,
                                                        is_chord=is_jackpot,
                                                        foley="gate_chime"
                                                        if is_jackpot
                                                        else "glass_clink",
                                                    )
                                                )
                                                _add_sparks(
                                                    particles,
                                                    ball.x,
                                                    bkt["y"],
                                                    bkt["color"],
                                                    rng,
                                                    count=22 if is_jackpot else 14,
                                                    speed_scale=s,
                                                )
                                                shockwaves.append(
                                                    _Shockwave(
                                                        x=ball.x,
                                                        y=bkt["y"],
                                                        r=10.0 * s,
                                                        max_r=110.0 * s,
                                                        life=0.45,
                                                        max_life=0.45,
                                                        color=bkt["color"],
                                                    )
                                                )
                                            break
                                    ball.alive = False

                            if not finale_triggered and t_sub >= max(1.0, duration_s - 2.6):
                                finale_triggered = True
                                finale_t_start = t_sub
                                plinko_total_score += 50
                                plinko_buckets[2]["flash"] = 1.0
                                shake_mag = _trigger_finale_explosion(
                                    cx,
                                    plinko_buckets[2]["y"],
                                    [palette["accent"], (255, 255, 255), palette["primary"]],
                                    particles,
                                    shockwaves,
                                    events,
                                    t_sub,
                                    s,
                                    W,
                                    rng,
                                    foley="gate_chime",
                                )

                        elif mode in ("ring_escape", "ball_duel"):
                            late_frac = max(0.0, (t_sub - (duration_s - 6.0)) / 3.5)
                            late_boost = late_frac * math.radians(38.0)
                            for ring in rings:
                                if not ring["alive"]:
                                    continue
                                ring["angle"] = (ring["angle"] + ring["omega"] * dt_sub) % math.tau
                                if ring["flash"] > 0.0:
                                    ring["flash"] = max(0.0, ring["flash"] - dt_sub * 4.0)

                            for ball in balls:
                                if not ball.alive:
                                    continue
                                ball.vy += gravity * dt_sub
                                ball.x += ball.vx * dt_sub
                                ball.y += ball.vy * dt_sub

                                dx, dy = ball.x - cx, ball.y - cy
                                dist = math.hypot(dx, dy)
                                ang = math.atan2(dy, dx) % math.tau

                                for ring in rings:
                                    if not ring["alive"]:
                                        continue
                                    r_ring = ring["r"]
                                    gap_h = ring["gap_half"] + late_boost
                                    near_ring = abs(dist - r_ring) <= ball.r + 3.5 * s
                                    if near_ring and dist > r_ring - ball.r * 1.4:
                                        if _angle_in_gap(ang, ring["angle"], gap_h):
                                            if dist > r_ring + ball.r * 0.25:
                                                ring["alive"] = False
                                                rings_broken += 1
                                                ball.score += 1
                                                shake_mag = max(shake_mag, 8.5 * s)
                                                events.append(
                                                    AudioEvent(
                                                        time_s=t_sub,
                                                        note_idx=ball.note_cursor + 2,
                                                        x_norm=ball.x / W,
                                                        intensity=1.0,
                                                        is_chord=True,
                                                        foley="glass_shatter",
                                                    )
                                                )
                                                for k in range(36):
                                                    a_shard = (k / 36.0) * math.tau
                                                    sx = cx + math.cos(a_shard) * r_ring
                                                    sy = cy + math.sin(a_shard) * r_ring
                                                    shard_spd = rng.uniform(110, 320) * s
                                                    particles.append(
                                                        _Particle(
                                                            x=sx,
                                                            y=sy,
                                                            vx=math.cos(a_shard) * shard_spd,
                                                            vy=math.sin(a_shard) * shard_spd,
                                                            life=0.55,
                                                            max_life=0.55,
                                                            size=rng.uniform(3.0, 6.0) * s,
                                                            color=ring["color"],
                                                        )
                                                    )
                                                shockwaves.append(
                                                    _Shockwave(
                                                        x=cx,
                                                        y=cy,
                                                        r=r_ring,
                                                        max_r=r_ring + 70.0 * s,
                                                        life=0.45,
                                                        max_life=0.45,
                                                        color=ring["color"],
                                                    )
                                                )
                                                if (
                                                    rings_broken >= len(rings)
                                                    and not finale_triggered
                                                ):
                                                    finale_triggered = True
                                                    finale_t_start = t_sub
                                                    shake_mag = _trigger_finale_explosion(
                                                        cx,
                                                        cy,
                                                        ring_colors,
                                                        particles,
                                                        shockwaves,
                                                        events,
                                                        t_sub,
                                                        s,
                                                        W,
                                                        rng,
                                                        foley="glass_shatter",
                                                    )
                                                break
                                        elif dist + ball.r >= r_ring and dist < r_ring + ball.r:
                                            if dist > 1e-6:
                                                nx, ny = dx / dist, dy / dist
                                                ball.x = cx + nx * (r_ring - ball.r)
                                                ball.y = cy + ny * (r_ring - ball.r)
                                                vn = ball.vx * nx + ball.vy * ny
                                                if vn > 0:
                                                    ball.vx = (
                                                        ball.vx - 2.02 * vn * nx
                                                    ) - ny * 18.0 * s
                                                    ball.vy = (
                                                        ball.vy - 2.02 * vn * ny
                                                    ) + nx * 18.0 * s
                                                    spd = math.hypot(ball.vx, ball.vy)
                                                    max_spd = 960.0 * s
                                                    if spd > max_spd:
                                                        ball.vx *= max_spd / spd
                                                        ball.vy *= max_spd / spd
                                                    ring["flash"] = 1.0
                                                    bounces += 1
                                                    ball.note_cursor += 1
                                                    events.append(
                                                        AudioEvent(
                                                            time_s=t_sub,
                                                            note_idx=ball.note_cursor,
                                                            x_norm=ball.x / W,
                                                            intensity=0.88,
                                                            foley="glass_clink",
                                                        )
                                                    )
                                                    _add_sparks(
                                                        particles,
                                                        cx + nx * r_ring,
                                                        cy + ny * r_ring,
                                                        ring["color"],
                                                        rng,
                                                        count=10,
                                                        speed_scale=s,
                                                    )
                                            break

                                if dist > min(W, H) * 0.49:
                                    nx, ny = dx / dist, dy / dist
                                    ball.x = cx + nx * (min(W, H) * 0.49)
                                    ball.y = cy + ny * (min(W, H) * 0.49)
                                    vn = ball.vx * nx + ball.vy * ny
                                    if vn > 0:
                                        ball.vx -= 1.95 * vn * nx
                                        ball.vy -= 1.95 * vn * ny

                            if not finale_triggered and t_sub >= max(1.0, duration_s - 2.8):
                                for ring in rings:
                                    ring["alive"] = False
                                rings_broken = len(rings)
                                finale_triggered = True
                                finale_t_start = t_sub
                                shake_mag = _trigger_finale_explosion(
                                    cx,
                                    cy,
                                    ring_colors,
                                    particles,
                                    shockwaves,
                                    events,
                                    t_sub,
                                    s,
                                    W,
                                    rng,
                                    foley="glass_shatter",
                                )

                            if mode == "ball_duel" and len(balls) == 2:
                                b1, b2 = balls[0], balls[1]
                                dx, dy = b2.x - b1.x, b2.y - b1.y
                                d2 = dx * dx + dy * dy
                                min_d = b1.r + b2.r
                                if 1e-6 < d2 < min_d * min_d:
                                    dist = math.sqrt(d2)
                                    nx, ny = dx / dist, dy / dist
                                    overlap = 0.5 * (min_d - dist)
                                    b1.x -= nx * overlap
                                    b1.y -= ny * overlap
                                    b2.x += nx * overlap
                                    b2.y += ny * overlap
                                    dvx, dvy = b1.vx - b2.vx, b1.vy - b2.vy
                                    rel = dvx * nx + dvy * ny
                                    if rel > 0:
                                        b1.vx -= rel * nx
                                        b1.vy -= rel * ny
                                        b2.vx += rel * nx
                                        b2.vy += rel * ny
                                        bounces += 1
                                        events.append(
                                            AudioEvent(
                                                time_s=t_sub,
                                                note_idx=bounces,
                                                x_norm=(b1.x + b2.x) * 0.5 / W,
                                                intensity=0.95,
                                                foley="wood_tock",
                                            )
                                        )
                                        _add_sparks(
                                            particles,
                                            0.5 * (b1.x + b2.x),
                                            0.5 * (b1.y + b2.y),
                                            (255, 255, 255),
                                            rng,
                                            count=10,
                                            speed_scale=s,
                                        )

                        elif mode == "growing_ball":
                            ball = balls[0]
                            if ball.alive:
                                ball.vy += gravity * dt_sub
                                ball.x += ball.vx * dt_sub
                                ball.y += ball.vy * dt_sub
                                dx, dy = ball.x - cx, ball.y - cy
                                dist = math.hypot(dx, dy)
                                if dist + ball.r >= arena_r and dist > 1e-6:
                                    nx, ny = dx / dist, dy / dist
                                    ball.x = cx + nx * (arena_r - ball.r)
                                    ball.y = cy + ny * (arena_r - ball.r)
                                    vn = ball.vx * nx + ball.vy * ny
                                    if vn > 0:
                                        ball.vx = (ball.vx - 2.02 * vn * nx) - ny * 24.0 * s
                                        ball.vy = (ball.vy - 2.02 * vn * ny) + nx * 24.0 * s
                                        spd = math.hypot(ball.vx, ball.vy)
                                        max_spd = 940.0 * s
                                        if spd > max_spd:
                                            ball.vx *= max_spd / spd
                                            ball.vy *= max_spd / spd
                                        ball.r = min(arena_r * 0.94, ball.r * 1.042 + 1.5 * s)
                                        ball.color = ring_colors[bounces % len(ring_colors)]
                                        arena_flash = 1.0
                                        bounces += 1
                                        ball.note_cursor += 1
                                        events.append(
                                            AudioEvent(
                                                time_s=t_sub,
                                                note_idx=ball.note_cursor,
                                                x_norm=ball.x / W,
                                                intensity=0.9,
                                                foley="glass_clink",
                                            )
                                        )
                                        _add_sparks(
                                            particles,
                                            cx + nx * arena_r,
                                            cy + ny * arena_r,
                                            ball.color,
                                            rng,
                                            count=14,
                                            speed_scale=s,
                                        )
                                        shockwaves.append(
                                            _Shockwave(
                                                x=cx,
                                                y=cy,
                                                r=arena_r,
                                                max_r=arena_r + 95.0 * s,
                                                life=0.45,
                                                max_life=0.45,
                                                color=ball.color,
                                            )
                                        )
                                if (
                                    ball.r >= arena_r * 0.88 or t_sub >= max(1.0, duration_s - 3.2)
                                ) and not finale_triggered:
                                    ball.alive = False
                                    finale_triggered = True
                                    finale_t_start = t_sub
                                    shake_mag = _trigger_finale_explosion(
                                        cx,
                                        cy,
                                        ring_colors,
                                        particles,
                                        shockwaves,
                                        events,
                                        t_sub,
                                        s,
                                        W,
                                        rng,
                                        foley="glass_shatter",
                                    )

                        elif mode == "pendulum_wave":
                            if not finale_triggered and t_sub >= pend_sync_t:
                                finale_triggered = True
                                finale_t_start = t_sub
                                shake_mag = _trigger_finale_explosion(
                                    cx,
                                    pend_pivot_y + 620.0 * s,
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
                            t_eval = (
                                pend_sync_t + (t_sub - pend_sync_t) * 0.25
                                if finale_triggered
                                else t_sub
                            )
                            for idx, pd in enumerate(pendulums):
                                if pd["flash"] > 0.0:
                                    pd["flash"] = max(0.0, pd["flash"] - dt_sub * 3.5)
                                theta = pd["max_ang"] * math.cos(pd["omega"] * t_eval)
                                pd["x"] = cx + math.sin(theta) * pd["len"]
                                pd["y"] = pend_pivot_y + math.cos(theta) * pd["len"]
                                sign = 1 if theta >= 0 else -1
                                if sign != pd["prev_sign"] and not finale_triggered:
                                    pd["prev_sign"] = sign
                                    pd["flash"] = 1.0
                                    bounces += 1
                                    events.append(
                                        AudioEvent(
                                            time_s=t_sub,
                                            note_idx=idx,
                                            x_norm=pd["x"] / W,
                                            intensity=0.72,
                                            foley="gate_chime",
                                        )
                                    )

                        elif mode == "block_breaker":
                            speed_boost = 1.38 if t_sub > duration_s - 6.5 else 1.0
                            for ball in balls:
                                if not ball.alive:
                                    continue
                                ball.x += ball.vx * speed_boost * dt_sub
                                ball.y += ball.vy * speed_boost * dt_sub
                                if ball.x - ball.r < bb_l:
                                    ball.x = bb_l + ball.r
                                    ball.vx = abs(ball.vx)
                                elif ball.x + ball.r > bb_r:
                                    ball.x = bb_r - ball.r
                                    ball.vx = -abs(ball.vx)
                                if ball.y - ball.r < bb_t:
                                    ball.y = bb_t + ball.r
                                    ball.vy = abs(ball.vy)
                                elif ball.y + ball.r > bb_b:
                                    ball.y = bb_b - ball.r
                                    ball.vy = -abs(ball.vy)

                                for br in bricks:
                                    if not br["alive"]:
                                        continue
                                    near_x = max(br["x0"], min(ball.x, br["x1"]))
                                    near_y = max(br["y0"], min(ball.y, br["y1"]))
                                    dx, dy = ball.x - near_x, ball.y - near_y
                                    if dx * dx + dy * dy <= ball.r * ball.r:
                                        br["alive"] = False
                                        broken_bricks += 1
                                        bounces += 1
                                        ball.note_cursor += 1
                                        if abs(dx) > abs(dy):
                                            ball.vx = -ball.vx
                                        else:
                                            ball.vy = -ball.vy
                                        events.append(
                                            AudioEvent(
                                                time_s=t_sub,
                                                note_idx=ball.note_cursor,
                                                x_norm=ball.x / W,
                                                intensity=0.85,
                                                foley="gate_chime"
                                                if br["powerup"]
                                                else "wood_tock",
                                            )
                                        )
                                        bx_c = 0.5 * (br["x0"] + br["x1"])
                                        by_c = 0.5 * (br["y0"] + br["y1"])
                                        _add_sparks(
                                            particles,
                                            bx_c,
                                            by_c,
                                            br["color"],
                                            rng,
                                            count=10,
                                            speed_scale=s,
                                        )
                                        if br["powerup"] and len(balls) < 6:
                                            balls.append(
                                                _Ball(
                                                    x=bx_c,
                                                    y=by_c,
                                                    vx=-ball.vx * 0.95,
                                                    vy=abs(ball.vy),
                                                    r=14.0 * s,
                                                    color=palette["accent"],
                                                    note_cursor=ball.note_cursor + 2,
                                                )
                                            )
                                        break

                            if (
                                broken_bricks >= total_bricks or t_sub >= max(1.0, duration_s - 2.8)
                            ) and not finale_triggered:
                                for br in bricks:
                                    br["alive"] = False
                                broken_bricks = total_bricks
                                finale_triggered = True
                                finale_t_start = t_sub
                                shake_mag = _trigger_finale_explosion(
                                    cx,
                                    H * 0.45,
                                    ring_colors,
                                    particles,
                                    shockwaves,
                                    events,
                                    t_sub,
                                    s,
                                    W,
                                    rng,
                                    foley="glass_shatter",
                                )

                        # Update particles & shockwaves
                        alive_particles: list[_Particle] = []
                        for pt in particles:
                            pt.life -= dt_sub
                            if pt.life > 0.0:
                                pt.vy += 280.0 * s * dt_sub
                                pt.x += pt.vx * dt_sub
                                pt.y += pt.vy * dt_sub
                                alive_particles.append(pt)
                        particles = alive_particles

                        alive_waves: list[_Shockwave] = []
                        for sw in shockwaves:
                            sw.life -= dt_sub
                            if sw.life > 0.0:
                                frac = 1.0 - (sw.life / sw.max_life)
                                sw.r = sw.r + (sw.max_r - sw.r) * min(
                                    1.0, dt_sub * 8.0 + frac * 0.05
                                )
                                alive_waves.append(sw)
                        shockwaves = alive_waves

                    # Record trails once per visual frame
                    if mode == "ball_multiply":
                        mul_trail[mul_trail_head, :mul_active] = mul_pos[:mul_active]
                        mul_trail_head = (mul_trail_head + 1) % mul_trail.shape[0]
                        mul_trail_filled = min(mul_trail.shape[0], mul_trail_filled + 1)
                    elif mode == "pendulum_wave":
                        for pd in pendulums:
                            pd["trail"].append((pd["x"], pd["y"]))
                            if len(pd["trail"]) > 10:
                                pd["trail"].pop(0)
                    else:
                        for ball in balls:
                            if ball.alive:
                                ball.trail.append((ball.x, ball.y))
                                if len(ball.trail) > 22:
                                    ball.trail.pop(0)

                    # --- Render Frame ---
                    ox = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.4 else 0.0
                    oy = rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.4 else 0.0

                    if mode == "ball_multiply":
                        frame_arr = bg_arr.copy()
                        sl = slice(0, mul_active)
                        if mul_active <= 16:
                            cur_sprites = mul_sprites_big
                            cur_trail_sprites = mul_trail_sprites_big
                        elif mul_active <= 128:
                            cur_sprites = mul_sprites_mid
                            cur_trail_sprites = mul_trail_sprites_mid
                        else:
                            cur_sprites = mul_sprites_small
                            cur_trail_sprites = mul_trail_sprites_small
                        _blit_comet_trails_max(
                            frame_arr,
                            mul_trail,
                            mul_trail_head,
                            mul_trail_filled,
                            mul_cidx,
                            mul_active,
                            cur_trail_sprites,
                            ox,
                            oy,
                        )
                        _blit_sprites_max(
                            frame_arr,
                            mul_pos[sl, 0] + ox,
                            mul_pos[sl, 1] + oy,
                            mul_cidx[sl],
                            cur_sprites,
                        )
                        main_img = Image.fromarray(frame_arr, mode="RGB")
                    else:
                        main_img = bg_img.copy()

                    glow_img = Image.new("RGB", (glow_w, glow_h), (0, 0, 0))
                    md = ImageDraw.Draw(main_img)
                    gd = ImageDraw.Draw(glow_img)

                    if mode == "ball_multiply":
                        if map_variant == "escape_gate":
                            if not finale_triggered:
                                _draw_escape_gate_arena(
                                    md,
                                    gd,
                                    cx,
                                    cy,
                                    arena_r,
                                    eg_gap_angle,
                                    eg_gap_half,
                                    eg_bumper_ang,
                                    eg_bumper_len,
                                    eg_bumper_flash,
                                    eg_portal_flash,
                                    arena_flash,
                                    crack_stage,
                                    ring_cracks,
                                    palette,
                                    sub_font,
                                    ox,
                                    oy,
                                    gx_scale,
                                    gy_scale,
                                    s,
                                )
                        else:
                            g2_lbl = "+5" if mul_active < 20 else "×2"
                            _draw_multiplier_hopper(
                                md,
                                gd,
                                hop_l,
                                hop_r,
                                hop_t,
                                hop_b,
                                cx,
                                nozzle_flash,
                                prism_cy,
                                prism_half_w,
                                prism_flash,
                                mg_pegs,
                                g1_cx,
                                g1_y,
                                g1_w,
                                g1_flash,
                                g2_cx,
                                g2_y,
                                g2_w,
                                g2_flash,
                                g2_lbl,
                                floor_shattered,
                                mul_active / float(max_balls),
                                crack_stage,
                                floor_cracks,
                                shards,
                                palette,
                                sub_font,
                                ox,
                                oy,
                                gx_scale,
                                gy_scale,
                                s,
                            )

                    elif mode == "plinko_maze":
                        md.rounded_rectangle(
                            (board_l + ox, board_t + oy, board_r + ox, board_b + oy),
                            radius=max(8, int(24 * s)),
                            outline=palette["grid"],
                            width=max(2, int(4 * s)),
                        )
                        for x1, y1, x2, y2 in plinko_rails:
                            col = palette["primary"]
                            md.line(
                                (x1 + ox, y1 + oy, x2 + ox, y2 + oy),
                                fill=col,
                                width=max(2, int(7 * s)),
                            )
                            gd.line(
                                (
                                    (x1 + ox) * gx_scale,
                                    (y1 + oy) * gy_scale,
                                    (x2 + ox) * gx_scale,
                                    (y2 + oy) * gy_scale,
                                ),
                                fill=col,
                                width=max(1, int(8 * s * gx_scale)),
                            )
                        for sp in plinko_spinners:
                            ca, sa = math.cos(sp["ang"]), math.sin(sp["ang"])
                            sx1, sy1 = sp["x"] - ca * sp["len"] + ox, sp["y"] - sa * sp["len"] + oy
                            sx2, sy2 = sp["x"] + ca * sp["len"] + ox, sp["y"] + sa * sp["len"] + oy
                            col = palette["accent"]
                            md.line((sx1, sy1, sx2, sy2), fill=col, width=max(2, int(11 * s)))
                            gd.line(
                                (sx1 * gx_scale, sy1 * gy_scale, sx2 * gx_scale, sy2 * gy_scale),
                                fill=col,
                                width=max(1, int(12 * s * gx_scale)),
                            )
                        for peg in plinko_pegs:
                            pcol = _blend_rgb(peg["color"], (255, 255, 255), peg["flash"] * 0.85)
                            pr = peg["r"] * (1.0 + 0.25 * peg["flash"])
                            _draw_neon_circle(
                                md,
                                gd,
                                peg["x"],
                                peg["y"],
                                pr,
                                pcol,
                                ox,
                                oy,
                                gx_scale,
                                gy_scale,
                                s,
                                white_core=peg["flash"] > 0.2,
                            )
                        for bkt in plinko_buckets:
                            bcol = _blend_rgb(bkt["color"], (255, 255, 255), bkt["flash"] * 0.7)
                            bx0, bx1 = bkt["x0"] + 6 * s + ox, bkt["x1"] - 6 * s + ox
                            by0, by1 = bkt["y"] + oy, board_b - 10 * s + oy
                            fill_dim = _blend_rgb(
                                palette["bg_edge"], bcol, 0.22 + 0.45 * bkt["flash"]
                            )
                            md.rounded_rectangle(
                                (bx0, by0, bx1, by1),
                                radius=max(4, int(14 * s)),
                                fill=fill_dim,
                                outline=bcol,
                                width=max(2, int(4 * s)),
                            )
                            gd.rounded_rectangle(
                                (bx0 * gx_scale, by0 * gy_scale, bx1 * gx_scale, by1 * gy_scale),
                                radius=max(2, int(14 * s * gx_scale)),
                                outline=bcol,
                                width=max(1, int(5 * s * gx_scale)),
                            )
                            label = f"{bkt['mult']}x"
                            tw = sub_font.getlength(label) if hasattr(sub_font, "getlength") else 30
                            md.text(
                                ((bx0 + bx1 - tw) * 0.5, by0 + 18 * s),
                                label,
                                font=sub_font,
                                fill=(255, 255, 255),
                            )

                    elif mode in ("ring_escape", "ball_duel"):
                        late_boost = max(0.0, (t_frame - (duration_s - 6.0)) / 3.5) * math.radians(
                            38.0
                        )
                        w_px = max(2, int(8 * s))
                        gw_px = max(1, int(9 * s * gx_scale))
                        for ring in rings:
                            if not ring["alive"]:
                                continue
                            rcol = _blend_rgb(ring["color"], (255, 255, 255), ring["flash"] * 0.75)
                            gap_h = ring["gap_half"] + late_boost
                            _draw_arc_segments(
                                md, cx + ox, cy + oy, ring["r"], ring["angle"], gap_h, rcol, w_px
                            )
                            _draw_arc_segments(
                                gd,
                                (cx + ox) * gx_scale,
                                (cy + oy) * gy_scale,
                                ring["r"] * gx_scale,
                                ring["angle"],
                                gap_h,
                                rcol,
                                gw_px,
                            )

                    elif mode == "growing_ball":
                        if not finale_triggered:
                            acol = _blend_rgb(
                                palette["secondary"], (255, 255, 255), arena_flash * 0.75
                            )
                            ax0, ay0 = cx - arena_r + ox, cy - arena_r + oy
                            ax1, ay1 = cx + arena_r + ox, cy + arena_r + oy
                            md.ellipse(
                                (ax0, ay0, ax1, ay1), outline=acol, width=max(2, int(10 * s))
                            )
                            gd.ellipse(
                                (ax0 * gx_scale, ay0 * gy_scale, ax1 * gx_scale, ay1 * gy_scale),
                                outline=acol,
                                width=max(1, int(12 * s * gx_scale)),
                            )

                    elif mode == "pendulum_wave":
                        md.ellipse(
                            (
                                cx - 10 * s + ox,
                                pend_pivot_y - 10 * s + oy,
                                cx + 10 * s + ox,
                                pend_pivot_y + 10 * s + oy,
                            ),
                            fill=(255, 255, 255),
                        )
                        for pd in pendulums:
                            pcol = _blend_rgb(pd["color"], (255, 255, 255), pd["flash"] * 0.8)
                            md.line(
                                (cx + ox, pend_pivot_y + oy, pd["x"] + ox, pd["y"] + oy),
                                fill=_blend_rgb(palette["grid"], pcol, 0.45),
                                width=max(1, int(2.5 * s)),
                            )
                            for t_i, (tx, ty) in enumerate(pd["trail"]):
                                tcol = _blend_rgb(palette["bg_edge"], pcol, (t_i + 1) / 11.0 * 0.55)
                                tr_r = 9.0 * s
                                md.ellipse(
                                    (
                                        tx - tr_r + ox,
                                        ty - tr_r + oy,
                                        tx + tr_r + ox,
                                        ty + tr_r + oy,
                                    ),
                                    fill=tcol,
                                )
                            _draw_neon_circle(
                                md,
                                gd,
                                pd["x"],
                                pd["y"],
                                17.0 * s,
                                pcol,
                                ox,
                                oy,
                                gx_scale,
                                gy_scale,
                                s,
                            )

                    elif mode == "block_breaker":
                        md.rounded_rectangle(
                            (bb_l + ox, bb_t + oy, bb_r + ox, bb_b + oy),
                            radius=max(8, int(22 * s)),
                            outline=palette["grid"],
                            width=max(2, int(4 * s)),
                        )
                        for br in bricks:
                            if not br["alive"]:
                                continue
                            col = br["color"]
                            md.rounded_rectangle(
                                (br["x0"] + ox, br["y0"] + oy, br["x1"] + ox, br["y1"] + oy),
                                radius=max(3, int(8 * s)),
                                fill=col,
                            )
                            gd.rounded_rectangle(
                                (
                                    (br["x0"] + ox) * gx_scale,
                                    (br["y0"] + oy) * gy_scale,
                                    (br["x1"] + ox) * gx_scale,
                                    (br["y1"] + oy) * gy_scale,
                                ),
                                radius=max(1, int(6 * s * gx_scale)),
                                fill=col,
                            )

                    # Shockwaves
                    for sw in shockwaves:
                        alpha = sw.life / max(1e-4, sw.max_life)
                        scol = _blend_rgb(palette["bg_edge"], sw.color, alpha)
                        md.ellipse(
                            (
                                sw.x - sw.r + ox,
                                sw.y - sw.r + oy,
                                sw.x + sw.r + ox,
                                sw.y + sw.r + oy,
                            ),
                            outline=scol,
                            width=max(1, int(5 * s)),
                        )

                    # Trails + Balls for non-vectorized modes
                    if mode not in ("ball_multiply", "pendulum_wave"):
                        for ball in balls:
                            if not ball.alive:
                                continue
                            n_tr = len(ball.trail)
                            for idx, (tx, ty) in enumerate(ball.trail):
                                frac = (idx + 1) / max(1, n_tr)
                                tr_r = ball.r * (0.25 + 0.58 * frac)
                                tcol = _blend_rgb(palette["bg_edge"], ball.color, frac * 0.65)
                                md.ellipse(
                                    (
                                        tx - tr_r + ox,
                                        ty - tr_r + oy,
                                        tx + tr_r + ox,
                                        ty + tr_r + oy,
                                    ),
                                    fill=tcol,
                                )
                            _draw_neon_circle(
                                md,
                                gd,
                                ball.x,
                                ball.y,
                                ball.r,
                                ball.color,
                                ox,
                                oy,
                                gx_scale,
                                gy_scale,
                                s,
                                white_core=True,
                            )

                    # Particles
                    for pt in particles:
                        frac = pt.life / max(1e-4, pt.max_life)
                        pcol = _blend_rgb(palette["bg_edge"], pt.color, frac)
                        pr = pt.size * frac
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

                    # Composite 1/5-res Gaussian neon bloom via C-level ImageChops.add
                    bloom_up = glow_img.filter(ImageFilter.GaussianBlur(radius=blur_radius)).resize(
                        (W, H), Image.Resampling.BILINEAR
                    )
                    final_img = ImageChops.add(main_img, bloom_up)

                    # Crisp top HUD + Floating tags + Act 3 Finale Banner
                    hd = ImageDraw.Draw(final_img)
                    if mode == "ball_multiply" and float_tags:
                        _draw_float_tags(hd, float_tags, sub_font, ox, oy)

                    if W >= 360:
                        hw = (
                            hud_font.getlength(hook_text) if hasattr(hud_font, "getlength") else 300
                        )
                        hx = max(24 * s, (W - hw) * 0.5)
                        hy = H * 0.085
                        hd.text((hx + 2, hy + 2), hook_text, font=hud_font, fill=(0, 0, 0))
                        hd.text((hx, hy), hook_text, font=hud_font, fill=(248, 250, 255))

                        if mode == "ball_multiply":
                            stat_txt = f"BALLS {mul_active} / {max_balls}   ·   HITS {bounces}"
                        elif mode == "plinko_maze":
                            stat_txt = f"SCORE {plinko_total_score}   ·   HITS {bounces}"
                        elif mode == "ring_escape":
                            stat_txt = f"RINGS {rings_broken}/{len(rings)}   ·   HITS {bounces}"
                        elif mode == "ball_duel" and len(balls) == 2:
                            stat_txt = f"CYAN {balls[0].score}  :  {balls[1].score} GOLD"
                        elif mode == "pendulum_wave":
                            pct_sync = int(min(100, (t_frame / max(0.1, pend_sync_t)) * 100))
                            stat_txt = f"SYNC {pct_sync}%   ·   CHIMES {bounces}"
                        elif mode == "block_breaker":
                            pct_clr = int(min(100, (broken_bricks / max(1, total_bricks)) * 100))
                            stat_txt = (
                                f"CLEARED {pct_clr}%   ·   BRICKS {broken_bricks}/{total_bricks}"
                            )
                        else:
                            pct = int(min(100, (balls[0].r / (arena_r * 0.94)) * 100))
                            stat_txt = f"SIZE {pct}%   ·   BOUNCES {bounces}"

                        sw_len = (
                            sub_font.getlength(stat_txt) if hasattr(sub_font, "getlength") else 180
                        )
                        pill_pad_x, pill_pad_y = 26 * s, 10 * s
                        px0 = (W - sw_len) * 0.5 - pill_pad_x
                        px1 = (W + sw_len) * 0.5 + pill_pad_x
                        py0 = H * 0.132
                        py1 = py0 + 36 * s + pill_pad_y * 2
                        hd.rounded_rectangle(
                            (px0, py0, px1, py1),
                            radius=max(6, int(22 * s)),
                            fill=(14, 18, 32),
                            outline=palette["primary"],
                            width=max(1, int(2.5 * s)),
                        )
                        hd.text(
                            ((W - sw_len) * 0.5, py0 + pill_pad_y),
                            stat_txt,
                            font=sub_font,
                            fill=palette["primary"],
                        )

                        if finale_triggered:
                            sub_banner = f"{bounces} SYNCED HITS"
                            if mode == "ball_multiply":
                                sub_banner = (
                                    f"{mul_active} BALLS · {bounces} HITS"
                                    if map_variant == "multiplier_gates"
                                    else f"{mul_active} BALLS · SUPERNOVA"
                                )
                            elif mode == "plinko_maze":
                                sub_banner = f"TOTAL SCORE {plinko_total_score}"
                            _draw_finale_banner(
                                hd,
                                W,
                                H,
                                s,
                                finale_headline,
                                sub_banner,
                                palette["accent"],
                                finale_font,
                                sub_font,
                                max(0.0, t_frame - finale_t_start),
                            )

                    if 0.45 <= (frame_idx / max(1, total_frames)) <= 0.88:
                        excite = (
                            len(particles)
                            + len(shockwaves) * 25
                            + (150 if finale_triggered else 0)
                            + bounces * 0.02
                        )
                        if excite > best_thumb_score:
                            best_thumb_score = excite
                            best_thumb_img = final_img.copy()

                    proc.stdin.write(final_img.tobytes())

            proc.stdin.close()
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        ret = proc.wait(timeout=180)
        if ret != 0:
            err_msg = err_log.read_text(encoding="utf-8", errors="ignore")
            raise RuntimeError(f"FFmpeg physics video pipe failed ({ret}): {err_msg}")

    if not delegated_mode:
        if mode == "ball_duel" and len(balls) == 2:
            winner = "CYAN" if balls[0].score >= balls[1].score else "GOLD"
        elif mode == "plinko_maze":
            winner = f"{plinko_total_score} pts"
        elif mode == "ball_multiply":
            winner = f"{mul_active} balls"
        elif mode == "pendulum_wave":
            winner = "SYNC COMPLETE"
        elif mode == "block_breaker":
            winner = f"{broken_bricks}/{max(1, total_bricks)} blocks"
        elif mode == "ring_escape":
            winner = f"{rings_broken}/{len(rings)} rings"
        elif mode == "growing_ball":
            winner = "OVERLOAD"

    thumb_out = best_thumb_img if best_thumb_img is not None else bg_img
    if thumb_out.size != (out_W, out_H):
        thumb_out = thumb_out.resize((out_W, out_H), Image.Resampling.LANCZOS)
    thumb_out.save(thumbnail_path, format="JPEG", quality=92)

    synthesize_asmr_audio(
        events=events,
        duration_s=duration_s,
        scale_name=scale_name,
        sample_rate=48000,
        wav_path=wav_tmp,
        melody_name=melody_name,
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
    logger.info(
        "Rendered 2D Physics ASMR mode=%s (%dx%d, %.2fs, %dfps, bounces=%d, finale=%s) -> %s",
        mode,
        info.width,
        info.height,
        info.duration,
        fps,
        bounces,
        finale_triggered,
        output_path,
    )
    return PhysicsASMRResult(
        output_path=output_path,
        thumbnail_path=thumbnail_path,
        duration_s=info.duration,
        width=info.width,
        height=info.height,
        fps=fps,
        mode=mode,
        bounces=bounces,
        rings_broken=rings_broken,
        winner=winner,
        palette=palette_name,
        scale=scale_name,
        hook_text=hook_text,
    )


def build_physics_social_package(
    result: PhysicsASMRResult,
    language: str = "en",
    channel_name: str = "OrbitReel",
) -> dict[str, Any]:
    """Build market-localized title/caption/hashtags/CTA metadata for all 18 2D ASMR modes."""
    lang = (language or "en").strip().lower()[:2]
    mode_labels = {
        "ball_multiply": {
            "en": f"1 Ball Doubles to {result.winner or '1024'} · Supernova Finale ASMR",
            "ja": "【ASMR】1つの玉が1024個に倍増して大爆発する瞬間",
            "vi": "1 bóng nhân đôi lên 1024 & Vỡ kính đấu trường · ASMR",
        },
        "plinko_maze": {
            "en": "Satisfying 2D Marble Drop ASMR · Wait for +10x Jackpot",
            "ja": "【ASMR】光の玉25連ドロップ｜10x大当たりなるか？",
            "vi": "Thả bi phát sáng 2D ASMR · Chờ nổ ô +10x",
        },
        "ring_escape": {
            "en": "Satisfying Ball Escapes All 10 Neon Rings · ASMR",
            "ja": "【ASMR】10重の回転リングを完全脱出する光の球",
            "vi": "Bóng thoát hết 10 vòng xoay Neon · ASMR",
        },
        "growing_ball": {
            "en": "Every Bounce It Grows Until Overload · ASMR",
            "ja": "【ASMR】弾むたびに巨大化して限界爆発する光の球",
            "vi": "Bóng lớn dần sau mỗi cú nảy đến khi nổ · ASMR",
        },
        "ball_duel": {
            "en": f"Cyan vs Gold Ball Duel · {result.winner} Wins!",
            "ja": f"【ASMR】青 vs 金 脱出バトル！勝者は {result.winner}",
            "vi": f"Đấu bóng 2D Xanh vs Vàng · {result.winner} thắng!",
        },
        "pendulum_wave": {
            "en": "16 Neon Pendulums · Wait for the Perfect Sync ASMR",
            "ja": "【ASMR】16本の光の振り子が完全シンクロする瞬間",
            "vi": "16 con lắc phát sáng sóng pha · Đợi giây hội tụ",
        },
        "block_breaker": {
            "en": "Satisfying 2D Pixel-Art Block Breaker · 100% Clear",
            "ja": "【ASMR】ネオンブロック全破壊｜完成イラスト公開",
            "vi": "Bóng phá tranh Pixel Neon · Hoàn thành 100% ASMR",
        },
        "softness_ladder_0_100": {
            "en": "0% Crystal Glass to 100% Jelly · Softness Drop Test ASMR",
            "ja": "【ASMR】硬度0%ガラスから100%ぷるぷるゼリー落下実験",
            "vi": "Thử độ mềm 0% Kính đến 100% Thạch Dẻo · ASMR",
        },
        "elements_honey_drop": {
            "en": "6 Elements Dropped Into Golden Honey · Satisfying Physics ASMR",
            "ja": "【ASMR】6つの元素を黄金ハチミツに落としてみた結果",
            "vi": "Thả 6 nguyên tố vào bể mật ong vàng óng · ASMR",
        },
        "territory_war": {
            "en": f"4 Turrets Territory War · {result.winner or 'CYAN'} Dominates!",
            "ja": f"【ASMR】4色タレット陣取りバトル！勝者は {result.winner or 'CYAN'}",
            "vi": f"Đại chiến 4 tháp pháo chiếm bản đồ · {result.winner or 'CYAN'} thắng!",
        },
        "marble_race": {
            "en": f"6 Neon Marbles Obstacle Race · {result.winner or '#1'} Photo-Finish!",
            "ja": f"【ASMR】6色ビー玉障害物レース！優勝は {result.winner or '#1'}",
            "vi": f"Đua 6 bi Neon vượt chướng ngại vật · {result.winner or '#1'} về nhất!",
        },
        "viscosity_race": {
            "en": "Water vs Honey vs Tar · 6-Liquid Viscosity Race ASMR",
            "ja": "【ASMR】水 vs ハチミツ vs タール｜6種液体の粘度レース",
            "vi": "Nước vs Mật ong vs Nhựa đường · Đua độ nhớt 6 ống ASMR",
        },
        "five_elements_reactor": {
            "en": "5 Elements Collide in Alchemy Reactor · Convergence ASMR",
            "ja": "【ASMR】5つの元素がリアクターで融合大爆発する瞬間",
            "vi": "5 Nguyên tố va chạm lò phản ứng & Hợp nhất bùng nổ · ASMR",
        },
        "hydraulic_press_2d": {
            "en": "50-Ton Hydraulic Press vs 0% Glass to 100% Slime · ASMR",
            "ja": "【ASMR】50トン油圧プレスでガラス0%〜スライム100%を圧縮した結果",
            "vi": "Máy ép thủy lực 50 tấn vs Thủy tinh 0% đến Slime 100% · ASMR",
        },
        "galton_board": {
            "en": "1024 Beads Form a Perfect Bell Curve · Galton Board ASMR",
            "ja": "【ASMR】1024個の玉が正規分布を描くゴルトンボード",
            "vi": "Thả 1024 bi tạo đường cong chuẩn Galton · ASMR",
        },
        "gravity_sand": {
            "en": "8-Layer Neon Crystal Sand Pour · Oddly Satisfying ASMR",
            "ja": "【ASMR】8色のネオン砂が美しい層を作る癒し映像",
            "vi": "Rót cát pha lê Neon 8 tầng sắc màu · ASMR",
        },
        "domino_spiral": {
            "en": "180 Neon Dominos Trigger Core Supernova · ASMR",
            "ja": "【ASMR】180枚の螺旋ドミノが中心コアに点火する瞬間",
            "vi": "180 quân Domino xoắn ốc kích nổ lõi năng lượng · ASMR",
        },
        "xylophone_bounce": {
            "en": "Perfect Pitch Xylophone Ball · Satisfying Symphony ASMR",
            "ja": "【ASMR】完璧な音色を奏でる光の玉とネオン鉄琴シンフォニー",
            "vi": "Bóng nảy Xylophone chuẩn nhịp giao hưởng · ASMR",
        },
    }
    title = mode_labels.get(result.mode, mode_labels["ball_multiply"]).get(
        lang, mode_labels["ball_multiply"]["en"]
    )
    if lang == "ja":
        caption = (
            f"{title}\n"
            f"和音階（{result.scale}）を奏でる60FPS物理シミュレーション。\n"
            f"合計ヒット数: {result.bounces}回 · チャンネル登録で毎日新作をお届けします！"
        )
        hashtags = ["#ASMR", "#物理シミュレーション", "#癒し", "#作業用", "#Shorts", "#満足動画"]
        cta = "どの瞬間が一番気持ちよかったかコメントで教えてください！"
    elif lang == "vi":
        caption = (
            f"{title}\n"
            f"Mô phỏng vật lý 2D 60 FPS đồng bộ âm thanh nhạc cụ ({result.bounces} va chạm).\n"
            f"Đăng ký {channel_name} để xem tập mới mỗi ngày!"
        )
        hashtags = ["#asmr", "#satisfying", "#physics", "#healing", "#shorts", "#relax"]
        cta = "Bình luận khoảnh khắc bạn thấy đã mắt nhất nhé!"
    else:
        caption = (
            f"{title}\n"
            f"60 FPS 2D physics simulation with real-time harmonic audio "
            f"({result.bounces} synced hits).\n"
            f"Subscribe to {channel_name} for daily satisfying drops!"
        )
        hashtags = ["#satisfying", "#asmr", "#physics", "#oddlysatisfying", "#shorts", "#relaxing"]
        cta = "Comment which second gave you chills!"

    platform_meta = {
        "title": title[:100],
        "caption": caption,
        "hashtags": hashtags,
        "cta": cta,
        "thumbnail_text": result.hook_text[:48],
    }
    return {
        "youtube": platform_meta,
        "tiktok": platform_meta,
        "facebook": platform_meta,
        "instagram": platform_meta,
        "x": platform_meta,
    }
