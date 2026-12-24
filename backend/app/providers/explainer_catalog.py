"""Catalog loader and readiness checks for the local explainer-video Three.js/Canvas engine."""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.core.config import get_settings

logger = logging.getLogger(__name__)

SCIENCE_PRIORITY_SLUGS: tuple[str, ...] = (
    "kurzgesagt-cosmos",
    "exploded-3d",
    "blackhole-glsl",
    "branch-hardware-3d",
    "algorithm-manim-canvas",
    "astrum-space-odyssey",
    "intuitive-3d-physics",
    "lesics-engineering-3d",
    "cellular-bio-3d",
    "nasa-cosmos-sim",
    "machine-cutaway-3d",
    "industrial-flow-cutaway",
    "llm-transformer-3d",
    "bio-cellular-micro",
    "organ-physiology-anim",
    "amerra-medical-3d",
)

_PRIORITY_RANK: dict[str, int] = {slug: idx for idx, slug in enumerate(SCIENCE_PRIORITY_SLUGS)}


class ExplainerStyleInfo(BaseModel):
    """Metadata summary for a single explainer-video visual style."""

    slug: str
    name: str
    category: str
    description: str
    best_for: list[str] = Field(default_factory=list)
    bgm: str = ""
    benchmark_channel: str = ""
    benchmark_url: str = ""
    is_priority_science: bool = False
    has_demo: bool = False


def _resolve_engine_dir(engine_dir: Path | None) -> Path:
    if engine_dir is not None:
        return Path(engine_dir)
    return Path(get_settings().explainer_engine_dir)


def _read_text_if_exists(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except Exception as exc:
        logger.warning(
            "Failed reading explainer file",
            extra={"path": str(path), "error": str(exc)},
        )
        return ""


def _parse_style_entry(style_dir: Path) -> ExplainerStyleInfo | None:
    style_json_path = style_dir / "style.json"
    if not style_json_path.is_file():
        return None
    try:
        raw = json.loads(style_json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning(
            "Skipping unreadable style.json",
            extra={"path": str(style_json_path), "error": str(exc)},
        )
        return None

    if not isinstance(raw, dict):
        return None

    slug = str(raw.get("id") or style_dir.name).strip() or style_dir.name
    name = str(raw.get("titleEn") or raw.get("titleZh") or slug).strip()
    category = str(raw.get("stationTitleEn") or raw.get("station") or "").strip()
    description = str(raw.get("taglineEn") or raw.get("taglineZh") or "").strip()
    raw_best_for = raw.get("bestForEn")
    best_for = (
        [str(item).strip() for item in raw_best_for if str(item).strip()]
        if isinstance(raw_best_for, list)
        else []
    )
    bgm = str(raw.get("bgm") or "").strip()

    benchmark_raw = raw.get("benchmarkChannel")
    benchmark = benchmark_raw if isinstance(benchmark_raw, dict) else {}
    benchmark_channel = str(benchmark.get("name") or benchmark.get("handle") or "").strip()
    benchmark_url = str(benchmark.get("url") or "").strip()

    has_demo = (style_dir / "demo" / "index.html").is_file()
    return ExplainerStyleInfo(
        slug=slug,
        name=name,
        category=category,
        description=description,
        best_for=best_for,
        bgm=bgm,
        benchmark_channel=benchmark_channel,
        benchmark_url=benchmark_url,
        is_priority_science=slug in _PRIORITY_RANK,
        has_demo=has_demo,
    )


def load_explainer_catalog(engine_dir: Path | None = None) -> list[ExplainerStyleInfo]:
    """Load and sort all styles from `<engine_dir>/styles`, prioritizing science/3D slugs."""
    styles_dir = _resolve_engine_dir(engine_dir) / "styles"
    if not styles_dir.is_dir():
        return []

    items: list[ExplainerStyleInfo] = []
    for entry in styles_dir.iterdir():
        if not entry.is_dir():
            continue
        parsed = _parse_style_entry(entry)
        if parsed is not None:
            items.append(parsed)

    items.sort(
        key=lambda item: (
            0 if item.is_priority_science else 1,
            _PRIORITY_RANK.get(item.slug, len(_PRIORITY_RANK)),
            item.slug.lower(),
        )
    )
    return items


def get_style_reference_bundle(
    slug: str,
    engine_dir: Path | None = None,
    max_demo_chars: int = 18000,
) -> dict[str, Any]:
    """Return `style.json`, `STYLE.md`, and `demo/index.html` reference bundle for a style slug."""
    clean_slug = Path(slug).name.strip()
    root = _resolve_engine_dir(engine_dir)
    style_dir = root / "styles" / clean_slug
    if not clean_slug or clean_slug != slug or not style_dir.is_dir():
        return {
            "slug": slug,
            "style_json": {},
            "style_md": "",
            "demo_html": "",
        }

    style_json: dict[str, Any] = {}
    style_json_text = _read_text_if_exists(style_dir / "style.json")
    if style_json_text:
        try:
            loaded = json.loads(style_json_text)
            if isinstance(loaded, dict):
                style_json = loaded
        except Exception as exc:
            logger.warning(
                "Failed parsing style.json for bundle",
                extra={"slug": clean_slug, "error": str(exc)},
            )

    style_md = _read_text_if_exists(style_dir / "STYLE.md")
    demo_html = _read_text_if_exists(style_dir / "demo" / "index.html")
    if max_demo_chars > 0 and len(demo_html) > max_demo_chars:
        demo_html = demo_html[:max_demo_chars]

    return {
        "slug": clean_slug,
        "style_json": style_json,
        "style_md": style_md,
        "demo_html": demo_html,
    }


def get_explainer_engine_status() -> dict[str, Any]:
    """Inspect local explainer-video engine dependencies, Chromium path, and style counts."""
    settings = get_settings()
    engine_dir = Path(settings.explainer_engine_dir)
    engine_exists = engine_dir.is_dir()
    has_three = (engine_dir / "node_modules" / "three").exists()
    has_playwright = (engine_dir / "node_modules" / "playwright-core").exists()
    node_path = shutil.which("node") or ""
    chrome_path = settings.resolve_explainer_chrome()

    styles = load_explainer_catalog(engine_dir)
    total_styles = len(styles)
    priority_science_count = sum(1 for item in styles if item.is_priority_science)
    ready = bool(
        engine_exists
        and has_three
        and has_playwright
        and node_path
        and chrome_path
        and total_styles > 0
    )

    node_modules_ok = has_three and has_playwright
    node_available = bool(node_path)

    return {
        "ready": ready,
        "engine_dir": str(engine_dir),
        "engine_exists": engine_exists,
        "node_modules_ok": node_modules_ok,
        "node_available": node_available,
        "node_path": node_path,
        "chrome_path": chrome_path,
        "has_three": has_three,
        "has_playwright": has_playwright,
        "total_styles": total_styles,
        "priority_science_count": priority_science_count,
    }
