"""Configuration, constants, palettes, scales, and dataclasses for 2D Physics ASMR."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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

    def __post_init__(self) -> None:
        if self.seed is None:
            self.seed = random.randint(1, 999_999)
        else:
            self.seed = int(self.seed)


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
    seed: int = 0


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


def _resolve_ball_multiply_variant(map_variant: str, seed: int) -> str:
    """Resolve ball_multiply map variant among escape_gate and multiplier_gates."""
    raw = (map_variant or "auto").strip().lower()
    if raw in BALL_MULTIPLY_VARIANTS:
        return raw
    return BALL_MULTIPLY_VARIANTS[seed % len(BALL_MULTIPLY_VARIANTS)]
