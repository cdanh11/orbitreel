"""Pure-code 3D/Vector Explainer Video Pipeline powered by engines/explainer-video."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import subprocess
import sys
import uuid
import wave
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.ai.base import SocialPackage, SocialPlatformMeta
from app.ai.gemini import GeminiError, collect_api_keys, generate_structured, generate_text
from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.providers.explainer_catalog import (
    SCIENCE_PRIORITY_SLUGS,
    get_explainer_engine_status,
    get_style_reference_bundle,
    load_explainer_catalog,
)
from app.providers.youtube_radar import (
    fetch_benchmark_rss_ideas,
    inspect_reference_youtube_url,
)
from app.render.tts import default_voice_for_language

logger = logging.getLogger(__name__)

VALID_BGMS: tuple[str, ...] = (
    "editorial_pulse",
    "bento_warm",
    "cyber_grid",
    "docu_drone",
    "minimal_pad",
    "kinetic_drums",
)

VALID_SFX: tuple[str, ...] = (
    "whoosh",
    "pop",
    "click",
    "keystroke",
    "marker",
    "riser",
    "sub_drop",
    "chime",
    "radar_ping",
    "paper_flip",
    "data_tick",
    "glitch",
    "shutter",
    "stamp",
)

_CURATED_FALLBACK_TOPICS: dict[str, list[str]] = {
    "en": [
        "How Quantum Tunneling Lets Stars Fuse Hydrogen",
        "Inside a Liquid-Cooled AI Supercomputer Cluster",
        "Why Neutron Stars Spin 700 Times Per Second",
        "How CRISPR Finds and Cuts a Single Gene",
    ],
    "ja": [
        "量子トンネル効果が太陽を輝かせる仕組み",
        "水冷AIスーパーコンピュータの内部構造",
        "中性子星が毎秒700回も自転する理由",
    ],
    "vi": [
        "Cơ chế đường hầm lượng tử giúp Mặt Trời tỏa sáng",
        "Bên trong siêu máy tính AI làm mát bằng chất lỏng",
        "Vì sao sao neutron quay 700 vòng mỗi giây",
    ],
}

_STYLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "kurzgesagt-cosmos": (
        "space",
        "cosmos",
        "star",
        "universe",
        "planet",
        "sun",
        "quantum",
        "earth",
        "evolution",
        "galaxy",
        "black hole",
        "neutrons",
        "neutron",
    ),
    "exploded-3d": (
        "chip",
        "gpu",
        "cpu",
        "supercomputer",
        "cooling",
        "hardware",
        "engine",
        "turbine",
        "machine",
        "battery",
        "robot",
        "liquid-cooled",
        "cluster",
    ),
    "astrum-space-odyssey": (
        "nebula",
        "exoplanet",
        "james webb",
        "telescope",
        "orbit",
        "mars",
        "jupiter",
        "saturn",
        "voyager",
        "deep space",
    ),
    "blackhole-glsl": (
        "black hole",
        "event horizon",
        "relativity",
        "gravity",
        "spacetime",
        "singularity",
        "wormhole",
    ),
    "amerra-medical-3d": (
        "cell",
        "dna",
        "crispr",
        "gene",
        "neuron",
        "brain",
        "immune",
        "virus",
        "heart",
        "medical",
        "protein",
    ),
    "bio-cellular-micro": (
        "mitochondria",
        "bacteria",
        "micro",
        "enzyme",
        "membrane",
        "biology",
    ),
    "anatomy-orbit-tutorial": ("anatomy", "muscle", "skeleton", "organ", "spine"),
    "3d-globe-network": (
        "global",
        "internet",
        "network",
        "satellite",
        "cable",
        "earth",
        "climate",
        "trade",
    ),
    "algorithm-manim-canvas": (
        "algorithm",
        "math",
        "fourier",
        "graph",
        "matrix",
        "sort",
        "neural",
        "calculus",
        "equation",
    ),
}


class ExplainerChapter(BaseModel):
    title: str = "Chapter"
    start_s: float = 0.0
    end_s: float = 5.0
    narration: str = ""
    on_screen_label: str = ""
    visual_action: str = ""
    sfx: str = "whoosh"


class ExplainerBlueprint(BaseModel):
    title: str
    hook_line: str = ""
    theme: str = "science"
    bgm: Literal[
        "editorial_pulse",
        "bento_warm",
        "cyber_grid",
        "docu_drone",
        "minimal_pad",
        "kinetic_drums",
    ] = "editorial_pulse"
    visual_concept: str = ""
    palette_hex: list[str] = Field(
        default_factory=lambda: ["#0B1020", "#38BDF8", "#FACC15", "#F8FAFC"]
    )
    chapters: list[ExplainerChapter] = Field(default_factory=list)
    social_package: SocialPackage


@dataclass
class ExplainerRenderResult:
    """Output summary and metadata for a rendered pure-code Explainer 3D video."""

    output_path: Path
    thumbnail_path: Path
    poster_path: Path | None
    duration_s: float
    width: int
    height: int
    fps: int
    title: str
    topic: str
    style_slug: str
    bgm: str
    language: str
    voice_enabled: bool
    narration_script: str
    chapters: list[dict[str, Any]]
    captions: list[dict[str, Any]]
    events: list[dict[str, Any]]
    social_package: dict[str, Any]
    repair_attempts: int = 0
    work_dir: Path | None = None
    html_path: Path | None = None
    srt_path: Path | None = None


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _normalize_lang(language: str | None) -> str:
    code = (language or "en").strip().lower().split("-")[0]
    if code in {"en", "ja", "vi"}:
        return code
    return "en"


def _build_subprocess_env() -> dict[str, str]:
    settings = get_settings()
    env = os.environ.copy()

    chrome_path = settings.resolve_explainer_chrome()
    if chrome_path:
        env["CHROME_PATH"] = str(chrome_path)

    py_exe = sys.executable
    py_dir = str(Path(py_exe).parent)
    ffmpeg_dir = str(Path(settings.resolve_ffmpeg()).parent)

    env["EXPLAINER_PYTHON"] = py_exe
    env["PYTHON"] = py_exe
    existing_path = env.get("PATH", "")
    sep = ";" if os.name == "nt" else os.pathsep
    env["PATH"] = f"{py_dir}{sep}{ffmpeg_dir}{sep}{existing_path}"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout_s: int,
    label: str,
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )
    if proc.returncode != 0:
        combined = f"{proc.stdout}\n{proc.stderr}".strip()
        raise RuntimeError(f"{label} failed (exit {proc.returncode}): {combined[-1500:]}")
    return proc


def _strip_markdown_fences(raw_html: str) -> str:
    text = (raw_html or "").strip()
    fence_match = re.search(
        r"```(?:html|htm)?\s*(<!doctype html[\s\S]*?</html>|<html[\s\S]*?</html>)\s*```",
        text,
        flags=re.IGNORECASE,
    )
    if fence_match:
        return fence_match.group(1).strip()

    generic_fence = re.search(r"```(?:html|htm)?\s*([\s\S]*?)\s*```", text, flags=re.IGNORECASE)
    if generic_fence:
        candidate = generic_fence.group(1).strip()
        if "<html" in candidate.lower():
            return candidate

    start_idx = text.lower().find("<!doctype html")
    if start_idx == -1:
        start_idx = text.lower().find("<html")
    end_idx = text.lower().rfind("</html>")
    if start_idx != -1 and end_idx > start_idx:
        return text[start_idx : end_idx + len("</html>")].strip()
    return text


def _resolve_topic_and_style(
    *,
    topic: str,
    style_slug: str,
    reference_url: str,
    language: str,
    project_id: int | None,
) -> tuple[str, str, dict[str, Any]]:
    ref_meta: dict[str, Any] = {}
    if reference_url.strip():
        try:
            inspected = inspect_reference_youtube_url(reference_url.strip())
            if inspected is not None:
                ref_meta = {
                    "title": str(_field(inspected, "title", "") or ""),
                    "channel_name": str(
                        _field(inspected, "author_name", "")
                        or _field(inspected, "channel_name", "")
                        or ""
                    ),
                    "channel_handle": str(
                        _field(inspected, "author_url", "")
                        or _field(inspected, "channel_handle", "")
                        or ""
                    ),
                    "style_slug": str(_field(inspected, "style_slug", "") or ""),
                    "summary": str(_field(inspected, "summary", "") or ""),
                    "suggested_angle": str(_field(inspected, "suggested_angle", "") or ""),
                    "url": str(
                        _field(inspected, "url", reference_url.strip()) or reference_url.strip()
                    ),
                }
        except Exception as exc:
            logger.warning("Reference YouTube inspection failed (%s): %s", reference_url, exc)

    resolved_topic = topic.strip()
    if not resolved_topic:
        resolved_topic = (
            ref_meta.get("suggested_angle")
            or ref_meta.get("title")
            or ""
        ).strip()
    if not resolved_topic:
        try:
            ideas = fetch_benchmark_rss_ideas(limit_per_channel=2)
            if ideas:
                pick = ideas[(project_id or 0) % len(ideas)]
                resolved_topic = str(
                    _field(pick, "suggested_angle", "") or _field(pick, "title", "")
                ).strip()
                if not ref_meta.get("style_slug"):
                    ref_meta["style_slug"] = str(_field(pick, "style_slug", "") or "")
        except Exception as exc:
            logger.debug("Benchmark RSS idea lookup failed: %s", exc)
    if not resolved_topic:
        lang_pool = _CURATED_FALLBACK_TOPICS.get(language, _CURATED_FALLBACK_TOPICS["en"])
        resolved_topic = lang_pool[(project_id or 0) % len(lang_pool)]

    catalog = load_explainer_catalog()
    catalog_slugs = [
        str(_field(item, "slug", "")).strip() for item in catalog if _field(item, "slug", "")
    ]
    catalog_set = set(catalog_slugs)

    req_slug = (style_slug or "auto").strip().lower()
    if req_slug and req_slug != "auto" and req_slug in catalog_set:
        return resolved_topic, req_slug, ref_meta

    # Auto-pick best priority science style via keyword + reference match
    combined_text = " ".join(
        [
            resolved_topic,
            ref_meta.get("title", ""),
            ref_meta.get("summary", ""),
            ref_meta.get("suggested_angle", ""),
        ]
    ).lower()

    ref_slug = (ref_meta.get("style_slug") or "").strip().lower()
    if ref_slug and ref_slug in catalog_set:
        return resolved_topic, ref_slug, ref_meta

    best_slug = ""
    best_score = 0
    for candidate in SCIENCE_PRIORITY_SLUGS:
        if catalog_set and candidate not in catalog_set:
            continue
        keywords = _STYLE_KEYWORDS.get(candidate, ())
        score = sum(2 for kw in keywords if kw in combined_text)
        if score > best_score:
            best_score = score
            best_slug = candidate

    if not best_slug:
        for item in catalog:
            slug = str(_field(item, "slug", "")).strip()
            if not slug:
                continue
            tokens = " ".join(
                [
                    str(_field(item, "name", "")),
                    str(_field(item, "category", "")),
                    str(_field(item, "description", "")),
                    " ".join(str(x) for x in (_field(item, "best_for", []) or [])),
                ]
            ).lower()
            score = sum(1 for word in combined_text.split() if len(word) >= 4 and word in tokens)
            if slug in SCIENCE_PRIORITY_SLUGS:
                score += 1
            if score > best_score:
                best_score = score
                best_slug = slug

    if not best_slug:
        for fallback in ("kurzgesagt-cosmos", *SCIENCE_PRIORITY_SLUGS):
            if not catalog_set or fallback in catalog_set:
                best_slug = fallback
                break
        if not best_slug and catalog_slugs:
            best_slug = catalog_slugs[0]

    return resolved_topic, best_slug or "kurzgesagt-cosmos", ref_meta


def _fallback_social_package(
    title: str, topic: str, language: str, style_slug: str
) -> SocialPackage:
    if language == "vi":
        cta = "Theo dõi để xem thêm video khoa học 3D mỗi ngày!"
        hashtags = ["#khoahoc", "#giaithich3d", "#khampha", "#shorts"]
    elif language == "ja":
        cta = "チャンネル登録して次回の科学解説もお楽しみに！"
        hashtags = ["#科学", "#3D解説", "#宇宙", "#雑学"]
    else:
        cta = "Subscribe for deep visual science explainers every week!"
        hashtags = ["#science", "#explainer", "#3d", "#stem"]

    meta = SocialPlatformMeta(
        title=title[:100],
        caption=f"{title}\n\n{topic} ({style_slug}). {cta}",
        hashtags=hashtags,
        cta=cta,
        thumbnail_text=title[:32],
    )
    return SocialPackage(tiktok=meta, youtube=meta, facebook=meta, instagram=meta, x=meta)


def _offline_blueprint(
    *,
    topic: str,
    style_slug: str,
    duration_s: float,
    language: str,
    default_bgm: str,
) -> ExplainerBlueprint:
    num_beats = max(4, min(28, round(duration_s / 4.5)))
    beat_dur = duration_s / float(num_beats)

    if language == "vi":
        beat_templates = [
            ("Mở màn", f"Điều gì thật sự xảy ra bên trong {topic}?"),
            ("Cấu trúc lõi", "Hãy bóc tách từng lớp để nhìn thấy cơ chế ẩn giấu."),
            ("Động lực", "Năng lượng và tín hiệu di chuyển nhanh gấp nhiều lần bạn nghĩ."),
            ("Bước ngoặt", "Chỉ một thay đổi nhỏ ở lõi đã làm đảo chiều toàn hệ thống."),
            ("Kết luận", "Và đó là bức tranh hoàn chỉnh đằng sau hiện tượng này."),
        ]
    elif language == "ja":
        beat_templates = [
            ("導入", f"{topic}の内部では何が起きているのか？"),
            ("コア構造", "層を分解して、隠れたメカニズムを見てみましょう。"),
            ("エネルギー", "流れと信号は想像以上の速さで伝達されます。"),
            ("転換点", "中心部のわずかな変化がシステム全体を決定づけます。"),
            ("まとめ", "これが私たちが観測している現象の正体です。"),
        ]
    else:
        beat_templates = [
            ("The Hook", f"What is really happening inside {topic}?"),
            ("Core Structure", "Let us peel back the outer layer to inspect the hidden engine."),
            ("Energy Flow", "Signals and forces race across this system in milliseconds."),
            ("Tipping Point", "One microscopic shift at the core transforms the entire outcome."),
            ("Big Picture", "Every layer works in concert to power what we see."),
        ]

    chapters: list[ExplainerChapter] = []
    for idx in range(num_beats):
        t0 = round(idx * beat_dur, 3)
        t1 = round((idx + 1) * beat_dur, 3)
        if idx < len(beat_templates) - 1:
            tpl_idx = min(idx, len(beat_templates) - 1)
        elif idx == num_beats - 1:
            tpl_idx = len(beat_templates) - 1
        else:
            tpl_idx = 1 + (idx % max(1, len(beat_templates) - 2))
        ch_title, narration = beat_templates[tpl_idx]
        if idx == 0:
            sfx = "sub_drop"
        elif idx == num_beats - 1:
            sfx = "chime"
        else:
            sfx = VALID_SFX[(idx * 3) % len(VALID_SFX)]
        chapters.append(
            ExplainerChapter(
                title=f"{ch_title}" if idx < 5 else f"Stage {idx + 1}",
                start_s=t0,
                end_s=t1,
                narration=narration,
                on_screen_label=ch_title.upper() if idx == 0 else f"0{idx + 1} · {ch_title}",
                visual_action=f"Smooth camera orbit and cutaway reveal for beat {idx + 1}",
                sfx=sfx,
            )
        )

    bgm = default_bgm if default_bgm in VALID_BGMS else "editorial_pulse"
    title = topic[:100] if topic else f"Inside {style_slug}"
    return ExplainerBlueprint(
        title=title,
        hook_line=chapters[0].narration,
        theme=topic,
        bgm=bgm,  # type: ignore[arg-type]
        visual_concept=f"Multi-stage deterministic {style_slug} explainer visualization of {topic}",
        chapters=chapters,
        social_package=_fallback_social_package(title, topic, language, style_slug),
    )


def _normalize_blueprint(
    bp: ExplainerBlueprint,
    duration_s: float,
    topic: str,
    style_slug: str,
    language: str,
) -> ExplainerBlueprint:
    if bp.bgm not in VALID_BGMS:
        bp.bgm = "editorial_pulse"
    if not bp.chapters:
        return _offline_blueprint(
            topic=topic,
            style_slug=style_slug,
            duration_s=duration_s,
            language=language,
            default_bgm=bp.bgm,
        )

    # Ensure strictly monotonic timestamps spanning 0 .. duration_s
    raw_durs = [max(2.0, float(ch.end_s - ch.start_s)) for ch in bp.chapters]
    total_raw = sum(raw_durs) or float(duration_s)
    scale = float(duration_s) / total_raw
    cursor = 0.0
    for idx, ch in enumerate(bp.chapters):
        span = raw_durs[idx] * scale
        ch.start_s = round(cursor, 3)
        cursor = float(duration_s) if idx == len(bp.chapters) - 1 else cursor + span
        ch.end_s = round(cursor, 3)
        if ch.sfx not in VALID_SFX:
            ch.sfx = VALID_SFX[idx % len(VALID_SFX)]
        if not ch.narration.strip():
            ch.narration = ch.on_screen_label or ch.title
    return bp


def _generate_blueprint(
    *,
    topic: str,
    style_slug: str,
    style_bundle: dict[str, Any],
    ref_meta: dict[str, Any],
    duration_s: float,
    aspect_ratio: str,
    language: str,
) -> ExplainerBlueprint:
    style_meta = _field(style_bundle, "style_json", {}) or {}
    default_bgm = str(_field(style_meta, "bgm", "editorial_pulse") or "editorial_pulse")
    if default_bgm not in VALID_BGMS:
        default_bgm = "editorial_pulse"

    if not collect_api_keys():
        return _offline_blueprint(
            topic=topic,
            style_slug=style_slug,
            duration_s=duration_s,
            language=language,
            default_bgm=default_bgm,
        )

    num_beats = max(4, min(28, round(duration_s / 4.5)))
    lang_name = {"en": "English", "ja": "Japanese", "vi": "Vietnamese"}.get(language, "English")
    ref_context = ""
    if ref_meta.get("title") or ref_meta.get("summary"):
        ref_context = (
            "\nReference benchmark inspiration "
            "(DO NOT copy any wording; 100% original script only):\n"
            f"- Title: {ref_meta.get('title', '')}\n"
            f"- Channel: {ref_meta.get('channel_name', '')}\n"
            f"- Angle: {ref_meta.get('suggested_angle', '')}\n"
            f"- Summary: {ref_meta.get('summary', '')[:500]}\n"
        )

    style_desc = str(
        _field(style_meta, "taglineEn", "")
        or _field(style_meta, "description", "")
        or _field(style_meta, "titleEn", "")
    )
    prompt = f"""You are an elite science/engineering YouTube director crafting a 100% ORIGINAL
retention-engineered explainer blueprint.

Topic: {topic}
Visual Style Slug: {style_slug}
Style Summary: {style_desc}
Aspect Ratio: {aspect_ratio}
Target Duration: {duration_s:.1f} seconds
Language: {lang_name} ({language})
Target Beat Count: {num_beats} chapters (beat shift every ~4-5 seconds!)
{ref_context}

Retention & Script Rules:
1. Hook (0.0s to 3.5s): Start with an irresistible visual paradox or curiosity gap question.
2. Pacing: Divide the {duration_s:.1f}s runtime into {num_beats} tight chapters (~4-5s each).
   Every chapter shifts visual state/camera/reveal.
3. Spoken Narration: Write crisp, natural spoken narration in {lang_name} matching ~2.4 words/sec
   (or natural Japanese/Vietnamese length) so it fits {duration_s:.1f}s cleanly.
4. On-screen labels: Keep `on_screen_label` ultra-concise (2-4 words max)
   so text never crowds the canvas.
5. BGM: Choose ONLY one of: {", ".join(VALID_BGMS)} (recommended: {default_bgm}).
6. SFX: For each chapter choose one of: {", ".join(VALID_SFX)}.
7. Social Package: Provide high-CTR titles, descriptions, hashtags, and CTAs for
   youtube, tiktok, facebook, instagram, and x in {lang_name}.
"""
    try:
        bp = generate_structured(prompt, ExplainerBlueprint, timeout_s=25.0)
        return _normalize_blueprint(bp, duration_s, topic, style_slug, language)
    except Exception as exc:
        logger.warning("Gemini Stage A blueprint failed, using offline fallback: %s", exc)
        return _offline_blueprint(
            topic=topic,
            style_slug=style_slug,
            duration_s=duration_s,
            language=language,
            default_bgm=default_bgm,
        )


def _scale_timeline(
    blueprint: ExplainerBlueprint,
    actual_dur: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    old_dur = max(1.0, float(blueprint.chapters[-1].end_s if blueprint.chapters else actual_dur))
    scale = actual_dur / old_dur
    chapters_out: list[dict[str, Any]] = []
    events_out: list[dict[str, Any]] = []
    for idx, ch in enumerate(blueprint.chapters):
        s0 = round(ch.start_s * scale, 3)
        s1 = round(actual_dur if idx == len(blueprint.chapters) - 1 else ch.end_s * scale, 3)
        chapters_out.append(
            {
                "index": idx,
                "start": s0,
                "end": s1,
                "start_s": s0,
                "end_s": s1,
                "title": ch.title,
                "text": ch.narration,
                "narration": ch.narration,
                "on_screen_label": ch.on_screen_label,
                "visual_action": ch.visual_action,
                "sfx": ch.sfx,
            }
        )
        events_out.append(
            {"t": round(s0 + (0.12 if idx == 0 else 0.05), 3), "sfx": ch.sfx, "gain": 0.65}
        )
    return chapters_out, events_out


def _build_offline_fallback_html(
    *,
    style_slug: str,
    title: str,
    actual_dur: float,
    fps: int,
    bgm: str,
    narration: str,
    chapters: list[dict[str, Any]],
    captions: list[dict[str, Any]],
    events: list[dict[str, Any]],
    palette_hex: list[str],
) -> str:
    pal = palette_hex if len(palette_hex) >= 4 else ["#0B1020", "#38BDF8", "#FACC15", "#F8FAFC"]
    meta_chapters = [
        {
            "start": c["start"],
            "end": c["end"],
            "title": c["title"],
            "label": c["on_screen_label"],
            "action": c["visual_action"],
        }
        for c in chapters
    ]
    meta_captions = [
        {"start": float(c["start"]), "end": float(c["end"]), "text": str(c["text"])}
        for c in captions
    ]
    meta_events = [
        {"t": float(e["t"]), "sfx": str(e["sfx"]), "gain": float(e.get("gain", 0.65))}
        for e in events
    ]
    import_map_json = '{"imports":{"three":"/node_modules/three/build/three.module.js"}}'

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <script type="importmap">{import_map_json}</script>
</head>
<body>
<script type="module">
  import * as THREE from "three";
  import {{ ExplainerStage }} from "/core/runtime/stage.js";
  import {{ resolveScene, drawCutTransition, drawStyledCaptions }} from "/core/runtime/cinema.js";
  import {{
    TAU, lerp, clamp, smoothstep, Easing, createRng, withAlpha, spring
  }} from "/core/runtime/motion.js";

  const chapters = {json.dumps(meta_chapters, ensure_ascii=False)};
  const captions = {json.dumps(meta_captions, ensure_ascii=False)};
  const events = {json.dumps(meta_events, ensure_ascii=False)};
  const PAL = {json.dumps(pal)};

  const st = new ExplainerStage({{
    id: {json.dumps(style_slug)},
    title: {json.dumps(title, ensure_ascii=False)},
    fps: {fps},
    duration: {actual_dur:.3f},
    bg: PAL[0],
    chapters,
    captions,
    events,
  }});
  st.meta.bgm = {json.dumps(bgm)};
  st.meta.narration = {json.dumps(narration, ensure_ascii=False)};

  const rng = createRng({json.dumps(style_slug + ":" + title)});
  const stars = Array.from({{ length: 90 }}, () => [rng(), rng(), rng(), rng()]);
  const cutTimes = chapters.slice(1).map((c) => c.start);

  st.start((t) => {{
    const {{ W, H, safe, isPortrait: P }} = st;
    const g = st.ctx;
    const cur = resolveScene(t, chapters);
    const ch = cur.scene;
    const p = cur.progress;
    const enter = spring(cur.localT, {{ stiffness: 150, damping: 18 }});

    // Background gradient
    const bgGrad = g.createLinearGradient(0, 0, W, H);
    bgGrad.addColorStop(0, PAL[0]);
    bgGrad.addColorStop(0.55, "#111A2E");
    bgGrad.addColorStop(1, "#070B14");
    g.fillStyle = bgGrad;
    g.fillRect(0, 0, W, H);

    // Deterministic parallax star/node field
    for (let i = 0; i < stars.length; i++) {{
      const [sx, sy, sz, sp] = stars[i];
      const px = ((sx + t * (0.015 + sz * 0.03)) % 1) * W;
      const py = ((sy + Math.sin(t * 0.7 + i) * 0.012 + 1) % 1) * H;
      g.fillStyle = withAlpha(i % 3 === 0 ? PAL[1] : PAL[2], 0.16 + 0.35 * sp);
      g.beginPath();
      g.arc(px, py, 1.5 + sz * 3.2, 0, TAU);
      g.fill();
    }}

    // Central 3D-projected orbital assembly via Three.js Vector3
    const cx = W * 0.5;
    const cy = H * (P ? 0.48 : 0.53);
    const radius = Math.min(safe.w, safe.h) * (P ? 0.28 : 0.30);

    st.useCamera({{ zoom: 1.0 + 0.04 * Math.sin(t * 0.6), x: Math.sin(t * 0.4) * 14, t }}, () => {{
      const glowGrad = g.createRadialGradient(cx, cy, 10, cx, cy, radius * 1.45);
      glowGrad.addColorStop(0, withAlpha(PAL[1], 0.42));
      glowGrad.addColorStop(0.6, withAlpha(PAL[2], 0.12));
      glowGrad.addColorStop(1, withAlpha(PAL[0], 0));
      g.fillStyle = glowGrad;
      g.beginPath();
      g.arc(cx, cy, radius * 1.45, 0, TAU);
      g.fill();

      const camVec = new THREE.Vector3(0, 0, 1);
      const q = new THREE.Quaternion().setFromEuler(
        new THREE.Euler(0.45 + 0.2 * Math.sin(t * 0.7), t * 0.65 + cur.index * 0.7, 0.15)
      );

      for (let ring = 0; ring < 3; ring++) {{
        const r = radius * (0.55 + ring * 0.24) * (0.85 + 0.15 * enter);
        const pts = [];
        for (let k = 0; k <= 48; k++) {{
          const ang = (k / 48) * TAU;
          const v = new THREE.Vector3(
            Math.cos(ang) * r,
            Math.sin(ang) * r * (ring === 1 ? 0.72 : 1),
            Math.sin(ang * 2 + ring) * r * 0.18
          ).applyQuaternion(q);
          pts.push([cx + v.x, cy + v.y, v.z]);
        }}
        g.beginPath();
        pts.forEach(([px, py], idx) => (idx === 0 ? g.moveTo(px, py) : g.lineTo(px, py)));
        g.strokeStyle = withAlpha(ring % 2 === 0 ? PAL[1] : PAL[2], 0.55);
        g.lineWidth = 3 + (2 - ring);
        g.stroke();

        const orbAng = t * (1.2 + ring * 0.4) + ring * 2.1;
        const orb = new THREE.Vector3(
          Math.cos(orbAng) * r,
          Math.sin(orbAng) * r * (ring === 1 ? 0.72 : 1),
          Math.sin(orbAng * 2 + ring) * r * 0.18
        ).applyQuaternion(q);
        const depth = clamp(0.65 + orb.dot(camVec) / (radius * 2), 0.4, 1.3);
        g.fillStyle = ring === 0 ? PAL[2] : PAL[1];
        g.beginPath();
        g.arc(cx + orb.x, cy + orb.y, (10 + ring * 3) * depth, 0, TAU);
        g.fill();
      }}

      // Core sphere
      const coreR = radius * (0.26 + 0.03 * Math.sin(t * 3.1));
      const coreGrad = g.createRadialGradient(
        cx - coreR * 0.3, cy - coreR * 0.3, coreR * 0.1, cx, cy, coreR
      );
      coreGrad.addColorStop(0, "#FFFFFF");
      coreGrad.addColorStop(0.45, PAL[1]);
      coreGrad.addColorStop(1, PAL[0]);
      g.fillStyle = coreGrad;
      g.beginPath();
      g.arc(cx, cy, coreR, 0, TAU);
      g.fill();
    }});

    // Safe-zone Header & Beat Label (outside camera transform, zero overlap)
    const headerY = safe.top + (P ? 24 : 18);
    st.drawChip(ch.label || ch.title, safe.left, headerY, {{
      size: P ? 22 : 18,
      bg: withAlpha(PAL[1], 0.18),
      border: withAlpha(PAL[1], 0.55),
      color: "#FFFFFF",
      dotColor: PAL[2],
    }});

    st.drawText(st.meta.title, safe.left, headerY + (P ? 92 : 76), {{
      size: P ? 44 : 42,
      weight: 800,
      color: PAL[3] || "#F8FAFC",
      maxWidth: safe.w,
      baseline: "middle",
      alpha: smoothstep(0, 0.25, cur.localT),
      role: "title",
    }});

    drawCutTransition(st, t, cutTimes, "flash", {{ color: PAL[1], window: 0.16 }});
    drawStyledCaptions(st, t, captions, "cinema_yellow");
    st.drawChapterRail(t, chapters, {{ accent: PAL[1] }});
  }});
</script>
</body>
</html>"""


_RUNTIME_API_CONTRACT = """=== EXACT LOCAL RUNTIME API (DO NOT INVENT METHODS) ===
1. `/core/runtime/stage.js` -> `import { ExplainerStage } from "/core/runtime/stage.js";`
   - `const st = new ExplainerStage({ id, title, fps, duration, bg, chapters, captions, events });`
   - Properties: `st.W`, `st.H`, `st.ctx` (Canvas 2D ctx), `st.isPortrait`,
     `st.safe` (`{ x, y, w, h, left, right, top, bottom }`), `st.meta`.
   - Methods on `st`:
     * `st.useCamera({ x, y, zoom, rotate, shake, t, seed }, (ctx) => { ... })`
     * `st.drawText(text, x, y, { size, weight, color, align, baseline, alpha, maxWidth, role })`
     * `st.drawParagraph(text, x, y, maxWidth, lineHeight, opts)`
     * `st.drawChip(label, x, y, { size, bg, border, color, align, alpha, dotColor })`
     * `st.drawCaptions(t, captions, { bg, color, accent, size, y })` (uses `bg`, NOT `background`)
     * `st.drawChapterRail(t, chapters, { accent, track, textColor, activeTextColor, height })`
     * `st.start((t, stage) => { ... })`
   - IMPORTANT: `st.drawStyledCaptions` DOES NOT EXIST on `ExplainerStage`! Always use
     `st.drawCaptions(t, captions)` (or standalone `drawStyledCaptions(st, t, captions)` if
     imported from `/core/runtime/cinema.js`).
2. `/core/runtime/motion.js` exports ONLY:
   `TAU, clamp, lerp, invLerp, remap, smoothstep, smootherstep, Easing, spring, stagger,
   springStagger, sceneWindow, hashSeed, createRng, noise2D, withAlpha`
3. `/core/runtime/cinema.js` exports:
   `resolveScene(t, scenes), drawCutTransition(st, t, cutTimes, mode, opts),
   drawStyledCaptions(st, t, cues, stylePreset, opts)`"""


def _build_stage_c_prompt(
    *,
    topic: str,
    style_slug: str,
    style_bundle: dict[str, Any],
    stage_js_excerpt: str,
    blueprint: ExplainerBlueprint,
    chapters: list[dict[str, Any]],
    captions: list[dict[str, Any]],
    events: list[dict[str, Any]],
    actual_dur: float,
    aspect_ratio: str,
    fps: int,
) -> str:
    style_md = str(_field(style_bundle, "style_md", "") or "")
    demo_html = str(_field(style_bundle, "demo_html", "") or "")
    if len(demo_html) > 10000:
        demo_html = demo_html[:10000] + "\n<!-- ... truncated for brevity ... -->"

    stage_rules = stage_js_excerpt[:14000]
    meta_payload = {
        "id": style_slug,
        "title": blueprint.title,
        "duration": round(actual_dur, 3),
        "fps": fps,
        "bgm": blueprint.bgm,
        "chapters": [
            {
                "start": c["start"],
                "end": c["end"],
                "title": c["title"],
                "label": c["on_screen_label"],
                "action": c["visual_action"],
            }
            for c in chapters
        ],
        "captions": [
            {"start": float(c["start"]), "end": float(c["end"]), "text": str(c["text"])}
            for c in captions
        ],
        "events": events,
    }
    import_map_str = '{"imports":{"three":"/node_modules/three/build/three.module.js"}}'

    return f"""You are a senior motion graphics & Three.js creative coder authoring a COMPLETE,
self-contained HTML5 animation file (`index.html`) for the OrbitReel explainer engine.

Target Topic: {topic}
Style Slug: {style_slug}
Target Aspect Ratio: {aspect_ratio}
(MUST also work cleanly on both 16:9 1920x1080 and 9:16 1080x1920 via `st.isPortrait` & `st.safe`)
Duration: {actual_dur:.3f}s at {fps} fps

=== MANDATORY RUNTIME CONTRACT ===
1. Start with `<!doctype html>` and include the EXACT importmap:
   `<script type="importmap">{import_map_str}</script>`
2. Import ONLY local `/core/runtime/*.js` modules and `"three"`
   (`/core/runtime/stage.js`, `/core/runtime/motion.js`, `/core/runtime/cinema.js`).
3. ZERO external URLs: no Google Fonts `<link>`, no CDN scripts, no remote images/fetch calls.
4. Initialize `const st = new ExplainerStage({{ ... }});` with the exact metadata below,
   then call `st.start((t) => {{ ... }})`.
   `ExplainerStage` sets `window.EXPLAINER_META`, `window.DUR`, `window.EV`, `window.STAGE`,
   `window.seekTo`, `window.__EXPLAINER_READCHECK__`.
5. Strictly deterministic `t`-based animation: NEVER use `Math.random()`, `Date.now()`,
   or `performance.now()`. Use `createRng(...)` and `noise2D(...)` from `/core/runtime/motion.js`.
6. Text & Layout QA (`readcheck.mjs` will fail if violated):
   - Draw ALL visible text via `st.drawText(...)`, `st.drawParagraph(...)`,
     `st.drawChip(...)`, `st.drawCaptions(t, st.meta.captions)`, and `st.drawChapterRail(t)`.
   - Keep ALL text strictly inside `st.safe`
     (`x` in `[st.safe.left + 16, st.safe.right - 16]`,
     `y` in `[st.safe.top + 20, st.safe.bottom - 20]`).
   - NEVER overlap text boxes (`st.drawCaptions` sits near `st.safe.bottom`;
     keep titles/labels in the upper safe zone `st.safe.top .. st.safe.top + 220`
     or separated vertically by at least 70px!).
   - Pass `maxWidth` to `st.drawText` so text never overflows horizontally.
   - Ensure significant visual motion & contrast across every scene (no blank/static frames).
7. Output ONLY the raw complete HTML document (no explanations, no markdown code fences).

{_RUNTIME_API_CONTRACT}

=== STAGE METADATA TO EMBED ===
{json.dumps(meta_payload, ensure_ascii=False, indent=2)}

=== STYLE GUIDE (STYLE.md) ===
{style_md[:4500]}

=== STYLE REFERENCE IMPLEMENTATION (demo/index.html) ===
{demo_html}

=== CORE/RUNTIME/STAGE.JS REFERENCE ===
{stage_rules}
"""


def _build_repair_prompt(
    *,
    failing_html: str,
    readcheck_output: str,
    aspect_ratio: str,
    style_slug: str,
) -> str:
    timeout_hint = ""
    if "Timeout" in readcheck_output or "waitForFunction" in readcheck_output:
        timeout_hint = (
            "- CRITICAL: `waitForFunction` timed out before `window.READY === true`, which means "
            "a runtime JS error occurred inside `st.start(...)` or at module import! Check EVERY "
            "method call against the exact API below (NEVER call `st.drawStyledCaptions`, "
            "use `st.drawCaptions(t, st.meta.captions)` instead!).\n"
        )

    return f"""The generated explainer `index.html` for style `{style_slug}` FAILED automated
visual QA (`readcheck.mjs --aspect {aspect_ratio}`).

=== READCHECK ERRORS ===
{readcheck_output[-3000:]}

Fix ALL reported issues completely:
{timeout_hint}- If "Text out of frame bounds": constrain `x`, `y`, `size`, and `maxWidth` inside
  `st.safe` (`st.safe.left`, `st.safe.right`, `st.safe.top`, `st.safe.bottom`), and keep
  captions/labels separated from edges by >= 24px.
- If "Text collision": separate vertical `y` positions of overlapping elements (titles, chips,
  callouts, captions) by at least 70px, or fade out previous beat text cleanly before drawing next.
- If "Blank or near-uniform frame" or "Frozen/static output": ensure rich multi-layer
  canvas/WebGL drawing that animates visibly with `t` on every frame.
- If "JS pageerror": fix syntax/runtime errors, keep ONLY local `/core/runtime/*.js` and
  `"three"` imports with the exact `<script type="importmap">`.
- Keep deterministic `t`-based animation (NO `Math.random()`, NO `Date.now()`).

{_RUNTIME_API_CONTRACT}

Return the COMPLETE repaired `index.html` document only.

=== FAILING HTML ===
{failing_html}
"""


def _author_and_verify_html(
    *,
    work_dir: Path,
    engine_dir: Path,
    sub_env: dict[str, str],
    topic: str,
    style_slug: str,
    style_bundle: dict[str, Any],
    blueprint: ExplainerBlueprint,
    chapters: list[dict[str, Any]],
    captions: list[dict[str, Any]],
    events: list[dict[str, Any]],
    actual_dur: float,
    aspect_ratio: str,
    fps: int,
    max_repair_attempts: int,
    timeout_s: int,
) -> tuple[Path, int]:
    stage_js_path = engine_dir / "core" / "runtime" / "stage.js"
    stage_js_excerpt = (
        stage_js_path.read_text(encoding="utf-8", errors="replace")
        if stage_js_path.exists()
        else ""
    )
    narration = " ".join(c["narration"] for c in chapters if c.get("narration")).strip()

    prompt = _build_stage_c_prompt(
        topic=topic,
        style_slug=style_slug,
        style_bundle=style_bundle,
        stage_js_excerpt=stage_js_excerpt,
        blueprint=blueprint,
        chapters=chapters,
        captions=captions,
        events=events,
        actual_dur=actual_dur,
        aspect_ratio=aspect_ratio,
        fps=fps,
    )

    try:
        raw_html = generate_text(prompt, timeout_s=45.0)
        html_text = _strip_markdown_fences(raw_html)
    except GeminiError as exc:
        logger.warning(
            "Gemini Stage C HTML generation failed (%s); using deterministic fallback HTML",
            exc,
        )
        html_text = _build_offline_fallback_html(
            style_slug=style_slug,
            title=blueprint.title,
            actual_dur=actual_dur,
            fps=fps,
            bgm=blueprint.bgm,
            narration=narration,
            chapters=chapters,
            captions=captions,
            events=events,
            palette_hex=blueprint.palette_hex,
        )

    html_path = work_dir / "index.html"
    html_path.write_text(html_text, encoding="utf-8")

    readcheck_script = engine_dir / "core" / "render" / "readcheck.mjs"
    repairs_used = 0

    for attempt in range(max_repair_attempts + 1):
        try:
            _run_cmd(
                ["node", str(readcheck_script), str(html_path), "--aspect", aspect_ratio],
                cwd=engine_dir,
                env=sub_env,
                timeout_s=timeout_s,
                label="readcheck.mjs",
            )
            return html_path, repairs_used
        except RuntimeError as exc:
            err_output = str(exc)
            logger.warning(
                "readcheck.mjs failed (attempt %d/%d): %s",
                attempt + 1,
                max_repair_attempts + 1,
                err_output[-400:],
            )
            if attempt >= max_repair_attempts:
                raise RuntimeError(
                    f"Explainer HTML failed readcheck.mjs after {max_repair_attempts} "
                    f"repair attempts: {err_output}"
                ) from exc

            repairs_used += 1
            repair_prompt = _build_repair_prompt(
                failing_html=html_text,
                readcheck_output=err_output,
                aspect_ratio=aspect_ratio,
                style_slug=style_slug,
            )
            try:
                repaired_raw = generate_text(repair_prompt, timeout_s=45.0)
                html_text = _strip_markdown_fences(repaired_raw)
            except GeminiError as g_exc:
                logger.warning(
                    "Gemini repair attempt %d failed (%s); using deterministic fallback HTML",
                    repairs_used,
                    g_exc,
                )
                html_text = _build_offline_fallback_html(
                    style_slug=style_slug,
                    title=blueprint.title,
                    actual_dur=actual_dur,
                    fps=fps,
                    bgm=blueprint.bgm,
                    narration=narration,
                    chapters=chapters,
                    captions=captions,
                    events=events,
                    palette_hex=blueprint.palette_hex,
                )
            html_path.write_text(html_text, encoding="utf-8")

    return html_path, repairs_used


def _synthesize_fallback_mix_wav(
    *,
    duration_s: float,
    bgm_style: str,
    events: list[dict[str, Any]],
    voice_wav_path: Path | None,
    out_wav_path: Path,
    work_dir: Path,
) -> float:
    """Pure-NumPy + FFmpeg audio mixer fallback when scipy is unavailable for mix_master.py."""
    sr = 48000
    voice_offset = 0.25
    voice_arr: np.ndarray | None = None

    if voice_wav_path is not None and voice_wav_path.exists() and voice_wav_path.stat().st_size > 0:
        norm_voice = work_dir / "_voice_48k.wav"
        ff.run_ffmpeg(
            ["-i", str(voice_wav_path), "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le",
             str(norm_voice)],
            timeout=120,
        )
        with wave.open(str(norm_voice), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            voice_arr = (
                np.frombuffer(raw, dtype=np.int16).astype(np.float64).reshape(-1, 2) / 32768.0
            )
        norm_voice.unlink(missing_ok=True)
        duration_s = max(duration_s, voice_offset + (len(voice_arr) / sr) + 0.6)

    total_n = max(1, int(duration_s * sr))
    master = np.zeros((total_n, 2), dtype=np.float64)

    chords_map: dict[str, list[list[float]]] = {
        "editorial_pulse": [
            [220.0, 261.63, 329.63, 392.0],
            [174.61, 220.0, 261.63, 349.23],
            [196.0, 246.94, 293.66, 392.0],
            [164.81, 196.0, 246.94, 329.63],
        ],
        "minimal_pad": [
            [130.81, 196.0, 246.94, 293.66],
            [110.0, 164.81, 220.0, 261.63],
        ],
        "cyber_grid": [
            [110.0, 164.81, 220.0, 246.94],
            [87.31, 130.81, 174.61, 220.0],
            [98.0, 146.83, 196.0, 246.94],
        ],
        "docu_drone": [
            [73.42, 110.0, 146.83, 220.0],
            [65.41, 98.0, 146.83, 196.0],
        ],
        "bento_warm": [
            [261.63, 329.63, 392.0, 493.88],
            [220.0, 261.63, 329.63, 392.0],
            [174.61, 220.0, 261.63, 329.63],
        ],
    }
    chords = chords_map.get(bgm_style, chords_map["editorial_pulse"])
    bar_dur = 3.2 if bgm_style not in ("minimal_pad", "docu_drone") else 4.8
    bar_n = int(bar_dur * sr)
    num_bars = math.ceil(total_n / bar_n) + 1
    bgm_l = np.zeros(num_bars * bar_n, dtype=np.float64)
    bgm_r = np.zeros(num_bars * bar_n, dtype=np.float64)
    t_bar = np.arange(bar_n) / sr
    fade_len = max(1, int(0.45 * sr))
    bar_env = np.ones(bar_n, dtype=np.float64)
    bar_env[:fade_len] = np.linspace(0.0, 1.0, fade_len)
    bar_env[-fade_len:] = np.linspace(1.0, 0.0, fade_len)

    for b_idx in range(num_bars):
        chord = chords[b_idx % len(chords)]
        pad_l = np.zeros(bar_n, dtype=np.float64)
        pad_r = np.zeros(bar_n, dtype=np.float64)
        for i, freq in enumerate(chord):
            det = 1.0025 if i % 2 == 0 else 0.9975
            pad_l += np.sin(2.0 * math.pi * freq * t_bar) * (0.24 / len(chord))
            pad_r += np.sin(2.0 * math.pi * (freq * det) * t_bar + 0.35) * (0.24 / len(chord))
        start = b_idx * bar_n
        bgm_l[start : start + bar_n] += pad_l * bar_env
        bgm_r[start : start + bar_n] += pad_r * bar_env

    bgm = np.stack([bgm_l[:total_n], bgm_r[:total_n]], axis=-1) * 0.24

    if voice_arr is not None:
        shifted_voice = np.zeros((total_n, 2), dtype=np.float64)
        v_start = int(voice_offset * sr)
        v_copy = min(len(voice_arr), total_n - v_start)
        if v_copy > 0:
            shifted_voice[v_start : v_start + v_copy] = voice_arr[:v_copy]
        mono_abs = np.max(np.abs(shifted_voice), axis=1)
        win = max(1, int(0.12 * sr))
        level = np.convolve(mono_abs, np.ones(win) / win, mode="same")
        active = (level > 0.015).astype(np.float64)
        rel_win = max(1, int(0.22 * sr))
        smooth = np.convolve(active, np.ones(rel_win) / rel_win, mode="same")
        duck_gain = 10.0 ** (-9.0 / 20.0)
        duck = 1.0 - np.clip(smooth * 1.25, 0.0, 1.0) * (1.0 - duck_gain)
        bgm *= duck[:, None]
        master += shifted_voice * 0.95
    master += bgm

    # Pure-NumPy procedural SFX cues
    for idx, ev in enumerate(events or []):
        ev_t = float(ev.get("t", 0.0))
        sfx_name = str(ev.get("sfx") or "").lower().strip()
        gain = float(ev.get("gain", 0.65))
        if not sfx_name:
            continue
        st_idx = max(0, int(ev_t * sr))
        if sfx_name in ("sub_drop", "impact", "stomp"):
            dur_s = 0.48
            n = int(dur_s * sr)
            tt = np.arange(n) / sr
            freq = 45.0 + 120.0 * np.exp(-tt * 18.0)
            sig = np.sin(2.0 * math.pi * np.cumsum(freq) / sr) * np.exp(-tt * 6.5) * 0.38
        elif sfx_name == "chime":
            dur_s = 0.55
            n = int(dur_s * sr)
            tt = np.arange(n) / sr
            sig = (
                np.sin(2.0 * math.pi * 880.0 * tt) * 0.55
                + np.sin(2.0 * math.pi * 1318.5 * tt) * 0.30
            ) * np.exp(-tt * 6.0) * 0.25
        else:
            dur_s = 0.14
            n = int(dur_s * sr)
            tt = np.arange(n) / sr
            f0 = 260.0 + (idx % 4) * 90.0
            freq = f0 + 420.0 * np.exp(-tt * 34.0)
            sig = np.sin(2.0 * math.pi * np.cumsum(freq) / sr) * np.exp(-tt * 24.0) * 0.26
        copy_n = min(len(sig), total_n - st_idx)
        if copy_n > 0:
            clip_stereo = np.stack([sig[:copy_n], sig[:copy_n]], axis=-1) * gain
            master[st_idx : st_idx + copy_n] += clip_stereo

    peak = float(np.max(np.abs(master)))
    if peak > 0.96:
        master *= 0.92 / peak

    pre_wav = work_dir / "_pre_mix.wav"
    pcm = np.clip(master * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(pre_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    out_wav_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        ff.run_ffmpeg(
            [
                "-i",
                str(pre_wav),
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar",
                str(sr),
                "-ac",
                "2",
                str(out_wav_path),
            ],
            timeout=120,
        )
    finally:
        pre_wav.unlink(missing_ok=True)
    return duration_s


def render_explainer_3d(
    *,
    topic: str = "",
    style_slug: str = "kurzgesagt-cosmos",
    reference_url: str = "",
    aspect_ratio: str = "16:9",
    duration_s: int | float = 60,
    language: str = "en",
    voice_enabled: bool = True,
    fps: int = 30,
    output_dir: Path | None = None,
    channel_slug: str = "explainer-3d",
    channel_name: str = "OrbitReel",
    project_id: int | None = None,
    progress_callback: Callable[[str, int], None] | None = None,
) -> ExplainerRenderResult:
    """Run the 4-stage pure-code Explainer 3D pipeline (Blueprint->TTS->HTML/QA->Render)."""
    settings = get_settings()
    engine_status = get_explainer_engine_status()
    if not _field(engine_status, "ready", False):
        logger.warning("Explainer engine status reported not ready: %s", engine_status)

    engine_dir = Path(settings.explainer_engine_dir)
    norm_aspect = "9:16" if str(aspect_ratio).strip() == "9:16" else "16:9"
    width, height = (1080, 1920) if norm_aspect == "9:16" else (1920, 1080)
    target_dur = float(max(20, min(240, int(round(float(duration_s))))))
    out_fps = max(15, min(60, int(fps)))
    lang_code = _normalize_lang(language)

    def _notify(stage: str, pct: int) -> None:
        if progress_callback is not None:
            try:
                progress_callback(stage, pct)
            except Exception:
                pass

    # 1. Resolve topic, style & reference benchmark
    _notify("scripting", 12)
    resolved_topic, resolved_style, ref_meta = _resolve_topic_and_style(
        topic=topic,
        style_slug=style_slug,
        reference_url=reference_url,
        language=lang_code,
        project_id=project_id,
    )
    style_bundle = get_style_reference_bundle(resolved_style)

    date_folder = datetime.now().strftime("%Y-%m-%d")
    base_out = output_dir or (settings.out_dir / date_folder / channel_slug)
    base_out.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex[:8]
    stem = f"{channel_slug}-{resolved_style}-{uid}"
    mp4_path = base_out / f"{stem}.mp4"
    webp_path = base_out / f"{stem}.poster.webp"
    thumbnail_path = base_out / f"{stem}.jpg"

    work_dir = settings.cache_dir / "explainer_work" / f"{project_id or uid}_{uid}"
    work_dir.mkdir(parents=True, exist_ok=True)
    sub_env = _build_subprocess_env()
    render_timeout = int(getattr(settings, "explainer_render_timeout_s", 600) or 600)
    max_repairs = int(getattr(settings, "explainer_max_repair_attempts", 3) or 3)

    # 2. Stage A: Retention-engineered ExplainerBlueprint
    _notify("scripting", 22)
    blueprint = _generate_blueprint(
        topic=resolved_topic,
        style_slug=resolved_style,
        style_bundle=style_bundle,
        ref_meta=ref_meta,
        duration_s=target_dur,
        aspect_ratio=norm_aspect,
        language=lang_code,
    )
    narration_script = " ".join(
        ch.narration.strip() for ch in blueprint.chapters if ch.narration.strip()
    ).strip()

    # 3. Stage B: Neural TTS + exact boundary alignment via tts_align.py
    _notify("sourcing", 35)
    voice_wav_path = work_dir / "voice.wav"
    captions_json_path = work_dir / "captions.json"
    srt_path = work_dir / f"{stem}.srt"

    actual_dur = target_dur
    captions: list[dict[str, Any]] = []
    if voice_enabled and narration_script:
        script_file = work_dir / "script.txt"
        script_file.write_text(narration_script, encoding="utf-8")
        tts_script = engine_dir / "core" / "audio" / "tts_align.py"
        voice_name = default_voice_for_language(lang_code)
        _run_cmd(
            [
                sys.executable,
                str(tts_script),
                "--script-file",
                str(script_file),
                "--voice",
                voice_name,
                "--lang",
                lang_code,
                "--out-wav",
                str(voice_wav_path),
                "--out-json",
                str(captions_json_path),
                "--out-srt",
                str(srt_path),
            ],
            cwd=engine_dir,
            env=sub_env,
            timeout_s=min(render_timeout, 240),
            label="tts_align.py",
        )
        if captions_json_path.exists():
            cap_payload = json.loads(captions_json_path.read_text(encoding="utf-8"))
            tts_dur = float(cap_payload.get("duration") or 0.0)
            actual_dur = max(target_dur, tts_dur + 0.8)
            captions = list(cap_payload.get("cues") or [])

    chapters, events = _scale_timeline(blueprint, actual_dur)
    if not captions:
        captions = [
            {
                "start": c["start"],
                "end": c["end"],
                "text": c["narration"] or c["on_screen_label"] or c["title"],
            }
            for c in chapters
        ]

    # 4. Stage C: Author deterministic HTML + readcheck.mjs QA + repair loop
    _notify("rendering", 50)
    html_path, repair_attempts = _author_and_verify_html(
        work_dir=work_dir,
        engine_dir=engine_dir,
        sub_env=sub_env,
        topic=resolved_topic,
        style_slug=resolved_style,
        style_bundle=style_bundle,
        blueprint=blueprint,
        chapters=chapters,
        captions=captions,
        events=events,
        actual_dur=actual_dur,
        aspect_ratio=norm_aspect,
        fps=out_fps,
        max_repair_attempts=max_repairs,
        timeout_s=render_timeout,
    )

    # 5. Stage D: Procedural Foley+BGM mix_master.py + headless render-video.mjs + JPG thumbnail
    _notify("rendering", 72)
    events_json_path = work_dir / "events.json"
    events_json_path.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")

    mix_wav_path = work_dir / "mix.wav"
    mix_script = engine_dir / "core" / "audio" / "mix_master.py"
    mix_cmd = [
        sys.executable,
        str(mix_script),
        "--duration",
        f"{actual_dur:.3f}",
        "--bgm",
        blueprint.bgm,
        "--events-json",
        str(events_json_path),
        "--out",
        str(mix_wav_path),
    ]
    if voice_enabled and voice_wav_path.exists() and voice_wav_path.stat().st_size > 0:
        mix_cmd.extend(["--voice", str(voice_wav_path)])

    try:
        mix_proc = _run_cmd(
            mix_cmd,
            cwd=engine_dir,
            env=sub_env,
            timeout_s=min(render_timeout, 240),
            label="mix_master.py",
        )
        try:
            mix_meta = json.loads(mix_proc.stdout.strip().splitlines()[-1])
            if isinstance(mix_meta, dict) and mix_meta.get("duration"):
                actual_dur = max(actual_dur, float(mix_meta["duration"]))
        except Exception:
            pass
    except RuntimeError as exc:
        err_low = str(exc).lower()
        if "no module named 'scipy'" in err_low or "modulenotfounderror" in err_low:
            logger.warning(
                "mix_master.py missing dependency (%s); using pure-NumPy/FFmpeg audio fallback",
                exc,
            )
            actual_dur = _synthesize_fallback_mix_wav(
                duration_s=actual_dur,
                bgm_style=blueprint.bgm,
                events=events,
                voice_wav_path=voice_wav_path if voice_enabled else None,
                out_wav_path=mix_wav_path,
                work_dir=work_dir,
            )
        else:
            raise

    _notify("rendering", 82)
    render_script = engine_dir / "core" / "render" / "render-video.mjs"
    _run_cmd(
        [
            "node",
            str(render_script),
            str(html_path),
            "--aspect",
            norm_aspect,
            "--fps",
            str(out_fps),
            "--duration",
            f"{actual_dur:.3f}",
            "--audio",
            str(mix_wav_path),
            "--out",
            str(mp4_path),
            "--poster",
            str(webp_path),
        ],
        cwd=engine_dir,
        env=sub_env,
        timeout_s=render_timeout,
        label="render-video.mjs",
    )

    if webp_path.exists():
        with Image.open(webp_path) as poster_im:
            poster_im.convert("RGB").save(thumbnail_path, format="JPEG", quality=92)
    elif not thumbnail_path.exists():
        Image.new("RGB", (width, height), (16, 28, 41)).save(
            thumbnail_path, format="JPEG", quality=90
        )

    probed_dur = actual_dur
    probed_w = width
    probed_h = height
    if mp4_path.exists():
        try:
            info = ff.probe(mp4_path)
            probed_dur = info.duration or actual_dur
            probed_w = info.width or width
            probed_h = info.height or height
        except Exception as exc:
            logger.warning("ff.probe failed on %s: %s", mp4_path, exc)

    social_dict = blueprint.social_package.model_dump()
    if channel_name and isinstance(social_dict.get("youtube"), dict):
        yt_meta = dict(social_dict["youtube"])
        if not yt_meta.get("title"):
            yt_meta["title"] = blueprint.title
        social_dict["youtube"] = yt_meta

    logger.info(
        "Rendered Explainer 3D style=%s (%dx%d, %.2fs, %dfps, repairs=%d, channel=%s) -> %s",
        resolved_style,
        probed_w,
        probed_h,
        probed_dur,
        out_fps,
        repair_attempts,
        channel_slug,
        mp4_path,
    )
    return ExplainerRenderResult(
        output_path=mp4_path,
        thumbnail_path=thumbnail_path,
        poster_path=webp_path if webp_path.exists() else None,
        duration_s=probed_dur,
        width=probed_w,
        height=probed_h,
        fps=out_fps,
        title=blueprint.title,
        topic=resolved_topic,
        style_slug=resolved_style,
        bgm=blueprint.bgm,
        language=lang_code,
        voice_enabled=bool(voice_enabled),
        narration_script=narration_script,
        chapters=chapters,
        captions=captions,
        events=events,
        social_package=social_dict,
        repair_attempts=repair_attempts,
        work_dir=work_dir,
        html_path=html_path,
        srt_path=srt_path if srt_path.exists() else None,
    )
