"""Duong dan goc cua project, tinh tuong doi theo vi tri file."""

from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]

BACKEND_DIR = PROJECT_ROOT / "backend"
TOOLS_DIR = PROJECT_ROOT / "tools"
DATA_DIR = PROJECT_ROOT / "data"
OAUTH_DIR = DATA_DIR / "oauth"
CACHE_DIR = PROJECT_ROOT / "cache"
CLIP_CACHE_DIR = CACHE_DIR / "clips"
PROJECT_ASSETS_DIR = CACHE_DIR / "projects"
OUT_DIR = PROJECT_ROOT / "out"
INBOX_DIR = PROJECT_ROOT / "inbox"
ASSETS_DIR = PROJECT_ROOT / "assets"
FONT_DIR = ASSETS_DIR / "fonts"
MUSIC_DIR = ASSETS_DIR / "music"
SFX_DIR = ASSETS_DIR / "sfx"

FRONTEND_DIR = PROJECT_ROOT / "frontend"
ENGINES_DIR = PROJECT_ROOT / "engines"
EXPLAINER_ENGINE_DIR = ENGINES_DIR / "explainer-video"

RUNTIME_DIRS = (
    DATA_DIR,
    OAUTH_DIR,
    CACHE_DIR,
    CLIP_CACHE_DIR,
    PROJECT_ASSETS_DIR,
    OUT_DIR,
    INBOX_DIR,
    ASSETS_DIR,
    FONT_DIR,
    MUSIC_DIR,
    SFX_DIR,
)


def ensure_runtime_dirs() -> None:
    for directory in RUNTIME_DIRS:
        directory.mkdir(parents=True, exist_ok=True)
