"""Deterministic 2D Pencil-Sketch & Watercolor Storybook Video Renderer.

Generates per-scene 2D illustrations (Google Flow Nano2 0-credit primary with
Pollinations.ai fallback), optional Veo I2V opening hook, verified Edge-TTS
voiceover, and a deterministic HTML5 Canvas stage (ExplainerStage + 12fps
hand-drawn boiling lines + diagonal pencil-stroke reveal + wooden pencil rig).
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sys
import unicodedata
import wave
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import httpx
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps
from pydantic import BaseModel

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.providers.ai_image import generate_gemini_image
from app.providers.google_flow import (
    can_spend_flow_credits,
    generate_flow_image,
    generate_flow_video_i2v,
)
from app.render.cartoon_archetypes_js import build_archetype_engine_js
from app.render.cartoon_scene_director import direct_scene_visuals
from app.render.explainer_pipeline import (
    VALID_BGMS,
    VALID_SFX,
    _build_subprocess_env,
    _run_cmd,
    _synthesize_fallback_mix_wav,
)
from app.render.voice_verified import synthesize_verified_voiceover

logger = logging.getLogger(__name__)

SketchPreset = Literal["colored_pencil", "graphite_pencil", "inked_cartoon"]
CameraMotion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right"]

STYLE_BIBLE_PREFIXES: dict[str, str] = {
    "colored_pencil": (
        "hand-drawn 2D colored pencil and watercolor ink illustration on warm cream "
        "sketchbook paper, clean expressive linework, soft shading, storybook animation art, "
        "no text, no watermark"
    ),
    "graphite_pencil": (
        "hand-drawn 2D graphite pencil sketch on cream art paper with subtle single warm "
        "accent highlight, cross-hatching, clean artist notebook drawing, no text, no watermark"
    ),
    "inked_cartoon": (
        "vibrant 2D bold black ink cartoon illustration on cream textured paper, expressive "
        "storybook character art, clean cel shading, no text, no watermark"
    ),
}

_PRESET_PALETTES: dict[str, dict[str, str]] = {
    "colored_pencil": {
        "paper": "#F7F2E6",
        "ink": "#1F1B18",
        "accent": "#E07A5F",
        "secondary": "#3D5A80",
        "highlight": "#F2CC8F",
        "cardBg": "#FFFDF7",
    },
    "graphite_pencil": {
        "paper": "#F7F2E6",
        "ink": "#1E1E1E",
        "accent": "#C87D55",
        "secondary": "#525252",
        "highlight": "#E6DDD0",
        "cardBg": "#FAF6EC",
    },
    "inked_cartoon": {
        "paper": "#F7F2E6",
        "ink": "#121212",
        "accent": "#FF5A5F",
        "secondary": "#008B8B",
        "highlight": "#FFD166",
        "cardBg": "#FFFFFF",
    },
}


class SketchSceneBeat(BaseModel):
    scene_index: int
    start_s: float
    end_s: float
    narration: str
    illustration_prompt: str
    caption_label: str
    callout_note: str = ""
    camera_motion: CameraMotion = "zoom_in"
    sfx_cue: str = "marker"
    mascot_mood: str = "excited"
    act: str = "deep_dive"


class SketchbookRenderResult(BaseModel):
    output_path: Path
    thumbnail_path: Path
    srt_path: Path | None
    html_path: Path
    width: int
    height: int
    duration_s: float
    voice_mean_db: float
    readcheck_passed: bool
    illustration_sources: list[str]
    flow_credits_used: int


def _normalize_aspect(aspect_ratio: str) -> str:
    raw = (aspect_ratio or "9:16").strip().lower().replace("x", ":")
    if raw in ("9:16", "portrait", "vertical", "shorts"):
        return "9:16"
    return "16:9"


def _normalize_lang(language: str | None) -> str:
    code = (language or "vi").strip().lower().split("-")[0]
    if code in ("vi", "en", "ja"):
        return code
    return "en"


def _normalize_preset(sketch_preset: str | None) -> SketchPreset:
    raw = (sketch_preset or "colored_pencil").strip().lower()
    if raw == "graphite_pencil":
        return "graphite_pencil"
    if raw == "inked_cartoon":
        return "inked_cartoon"
    return "colored_pencil"


def _rescale_scenes(scenes: list[SketchSceneBeat], actual_dur: float) -> list[SketchSceneBeat]:
    if not scenes:
        return [
            SketchSceneBeat(
                scene_index=0,
                start_s=0.0,
                end_s=round(max(2.0, actual_dur), 3),
                narration="Storybook sketch",
                illustration_prompt="curious storybook character in a cozy workshop",
                caption_label="Sketchbook Story",
                camera_motion="zoom_in",
                sfx_cue="marker",
            )
        ]

    raw_durs = [max(1.5, float(s.end_s - s.start_s)) for s in scenes]
    total_raw = sum(raw_durs) or max(2.0, actual_dur)
    scale = actual_dur / total_raw

    scaled: list[SketchSceneBeat] = []
    cursor = 0.0
    for idx, scene in enumerate(scenes):
        span = raw_durs[idx] * scale
        s0 = round(cursor, 3)
        cursor = actual_dur if idx == len(scenes) - 1 else cursor + span
        s1 = round(cursor, 3)
        sfx = scene.sfx_cue if scene.sfx_cue in VALID_SFX else "marker"
        scaled.append(
            scene.model_copy(
                update={
                    "scene_index": idx,
                    "start_s": s0,
                    "end_s": s1,
                    "sfx_cue": sfx,
                }
            )
        )
    return scaled


def _simplify_scenes_for_retry(scenes: list[SketchSceneBeat]) -> list[SketchSceneBeat]:
    """Tighten copy lengths on a readcheck retry to guarantee zero clipping/collision."""
    return [
        sc.model_copy(
            update={
                "caption_label": sc.caption_label.strip()[:42],
                "callout_note": sc.callout_note.strip()[:34],
            }
        )
        for sc in scenes
    ]


def _fallback_captions_from_scenes(
    scenes: list[SketchSceneBeat],
    narration: str,
) -> list[dict[str, Any]]:
    if not scenes:
        return []
    clean_narration = (narration or "").strip()
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?。！？])\s+", clean_narration)
        if s.strip()
    ]
    if sentences and len(sentences) >= len(scenes):
        dur = max(1.0, scenes[-1].end_s)
        total_chars = sum(len(s) for s in sentences) or 1
        cues: list[dict[str, Any]] = []
        cursor = 0.0
        for idx, sent in enumerate(sentences):
            span = (len(sent) / total_chars) * dur
            s0 = round(cursor, 3)
            cursor = dur if idx == len(sentences) - 1 else cursor + span
            cues.append({"start": s0, "end": round(cursor, 3), "text": sent})
        return cues

    return [
        {
            "start": float(sc.start_s),
            "end": float(sc.end_s),
            "text": sc.narration.strip() or sc.caption_label.strip() or f"Scene {idx + 1}",
        }
        for idx, sc in enumerate(scenes)
    ]


def _extract_voice_envelope(wav_path: Path | None, fps: int = 30) -> list[float]:
    """Compute normalized per-frame RMS amplitude [0..1] at `fps` for real lip-sync."""
    if not wav_path or not wav_path.exists():
        return []
    try:
        import numpy as np

        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate() or 24000
            ch = wf.getnchannels() or 1
            sw = wf.getsampwidth() or 2
            raw = wf.readframes(wf.getnframes())
        if not raw or sw != 2:
            return []
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if ch > 1:
            samples = samples.reshape(-1, ch).mean(axis=1)
        samples = np.abs(samples) / 32768.0
        step = max(1, int(round(sr / max(1, fps))))
        n_frames = max(1, (len(samples) + step - 1) // step)
        rms_vals: list[float] = []
        for i in range(n_frames):
            seg = samples[i * step : (i + 1) * step]
            rms_vals.append(float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0)
        if not rms_vals:
            return []
        p95 = float(np.percentile(rms_vals, 95)) or max(rms_vals) or 1e-4
        scale = max(p95, 1e-4)
        return [round(min(1.0, max(0.0, v / scale)), 2) for v in rms_vals]
    except Exception as exc:
        logger.debug("Voice envelope extraction skipped (%s): %s", wav_path, exc)
        return []


def _build_events(scenes: list[SketchSceneBeat]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for idx, sc in enumerate(scenes):
        if idx > 0 and "whoosh" in VALID_SFX:
            events.append({"t": round(float(sc.start_s), 3), "sfx": "whoosh", "gain": 0.52})
        sfx = sc.sfx_cue if sc.sfx_cue in VALID_SFX else "marker"
        t_ev = round(float(sc.start_s) + (0.08 if idx == 0 else 0.04), 3)
        events.append({"t": t_ev, "sfx": sfx, "gain": 0.62})
        if sc.callout_note.strip():
            t_note = round(float(sc.start_s) + min(0.38, (sc.end_s - sc.start_s) * 0.25), 3)
            prop_sfx = "pop" if "pop" in VALID_SFX else "click"
            events.append({"t": t_note, "sfx": prop_sfx, "gain": 0.52})
        if sc.act in ("twist", "payoff"):
            t_act = round(float(sc.start_s) + min(0.6, (sc.end_s - sc.start_s) * 0.35), 3)
            act_sfx = "chime" if "chime" in VALID_SFX else "click"
            events.append({"t": t_act, "sfx": act_sfx, "gain": 0.45})
    return events


def _safe_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _validate_image_file(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        with Image.open(path) as img:
            img.verify()
        return True
    except Exception:
        return False


def _write_procedural_sketch_placeholder(dest: Path, width: int, height: int, idx: int) -> None:
    """Create a clean warm-cream hand-drawn placeholder JPEG when offline."""
    img = Image.new("RGB", (width, height), (247, 242, 230))
    draw = ImageDraw.Draw(img)
    pad = max(24, min(width, height) // 16)
    draw.rectangle(
        [pad, pad, width - pad, height - pad],
        outline=(45, 40, 36),
        width=4,
    )
    cx, cy = width // 2, height // 2
    r = min(width, height) // 5
    colors = [(224, 122, 95), (61, 90, 128), (242, 204, 143), (129, 178, 154)]
    accent = colors[idx % len(colors)]
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=accent, outline=(31, 27, 24), width=4)
    for k in range(5):
        y_line = cy + r + 32 + k * 24
        if y_line < height - pad - 20:
            draw.line(
                [pad + 40, y_line, width - pad - 40 - (k % 2) * 80, y_line],
                fill=(160, 148, 130),
                width=3,
            )
    img.save(dest, format="JPEG", quality=90)


_STYLE_STOPWORDS: frozenset[str] = frozenset(
    {
        "hand", "drawn", "2d", "colored", "pencil", "graphite", "watercolor", "ink",
        "inked", "cartoon", "illustration", "sketch", "sketchbook", "paper", "cream",
        "warm", "storybook", "art", "style", "clean", "expressive", "linework", "soft",
        "shading", "vibrant", "bold", "black", "cel", "no", "text", "watermark",
        "scene", "showing", "with", "and", "the", "for", "from", "into", "that", "this",
        "looking", "cute", "friendly", "dramatic", "detailed", "background",
    }
)


_WIKIMEDIA_BAD_TOKENS: tuple[str, ...] = (
    "band",
    "concert",
    "festival",
    "stage",
    "album",
    "singer",
    "musician",
    "glastonbury",
    "pyramid_stage",
    "logo",
    "coat_of_arms",
    "flag_of",
    "wordmark",
)

_DISAMBIGUATORS: dict[str, str] = {
    "t-rex": "Tyrannosaurus rex dinosaur",
    "trex": "Tyrannosaurus rex dinosaur",
    "tyrannosaurus": "Tyrannosaurus rex dinosaur",
    "don": "clam bivalve mollusk river",
}


def _is_irrelevant_wikimedia_url(url: str, title: str = "") -> bool:
    hay = f"{url} {title}".lower()
    return any(tok in hay for tok in _WIKIMEDIA_BAD_TOKENS)


def _extract_image_search_queries(raw_prompt: str, fallback_topic: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF-]+", raw_prompt or "")
    keywords = [t for t in tokens if len(t) >= 3 and t.lower() not in _STYLE_STOPWORDS]
    disambiguated: list[str] = []
    for kw in keywords:
        low = kw.lower()
        if low in _DISAMBIGUATORS:
            disambiguated.append(_DISAMBIGUATORS[low])
        else:
            disambiguated.append(kw)

    queries: list[str] = []
    if disambiguated:
        queries.append(" ".join(disambiguated[:4]))
        if len(disambiguated) >= 2:
            queries.append(" ".join(disambiguated[:2]))
        queries.append(disambiguated[0])
    clean_topic = (fallback_topic or "").strip()
    if clean_topic and clean_topic not in queries:
        queries.append(clean_topic)
    return queries


def _stylize_image_as_sketch(
    raw_bytes: bytes,
    preset: SketchPreset,
    width: int,
    height: int,
) -> Image.Image:
    """Convert a reference image into a 2D pencil/ink sketchbook illustration."""
    with Image.open(BytesIO(raw_bytes)) as src:
        src.verify()
    with Image.open(BytesIO(raw_bytes)) as src:
        im = ImageOps.fit(src.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)

    gray = ImageOps.grayscale(im)
    edges = gray.filter(ImageFilter.GaussianBlur(radius=1.0)).filter(ImageFilter.FIND_EDGES)
    edges = ImageOps.invert(edges)
    edges = ImageEnhance.Contrast(edges).enhance(2.3)
    edges_rgb = edges.convert("RGB")
    paper = Image.new("RGB", (width, height), (247, 242, 230))

    if preset == "graphite_pencil":
        soft = ImageEnhance.Brightness(gray).enhance(1.15).convert("RGB")
        blended = ImageChops.multiply(soft, edges_rgb)
        return ImageChops.multiply(blended, paper)

    color = im.filter(ImageFilter.SMOOTH_MORE)
    color = ImageEnhance.Color(color).enhance(1.32 if preset == "inked_cartoon" else 1.18)
    color = ImageEnhance.Brightness(color).enhance(1.12)
    blended = ImageChops.multiply(color, edges_rgb)
    return Image.blend(blended, ImageChops.multiply(blended, paper), 0.35)


def _fetch_wikimedia_sketch_image(
    *,
    raw_prompt: str,
    fallback_topic: str,
    sketch_preset: SketchPreset,
    target_path: Path,
    width: int,
    height: int,
    used_urls: set[str],
) -> bool:
    """Fetch a subject-matched Wikipedia/Wikimedia image and stylize it as a 2D sketch."""
    queries = _extract_image_search_queries(raw_prompt, fallback_topic)
    if not queries:
        return False

    headers = {"User-Agent": "OrbitReelSketchbook/1.0 (https://orbitreel.local)"}
    candidate_urls: list[str] = []

    try:
        with httpx.Client(timeout=10.0, follow_redirects=True, headers=headers) as client:
            for q in queries[:3]:
                # 1. Wikipedia pageimages
                try:
                    resp = client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "generator": "search",
                            "gsrsearch": q,
                            "gsrlimit": 6,
                            "prop": "pageimages",
                            "piprop": "thumbnail",
                            "pithumbsize": 1024,
                            "format": "json",
                        },
                    )
                    if resp.status_code == 200:
                        pages = (resp.json().get("query") or {}).get("pages") or {}
                        for page in pages.values():
                            src = (page.get("thumbnail") or {}).get("source")
                            ptitle = str(page.get("title") or "")
                            if (
                                src
                                and src not in used_urls
                                and ".svg" not in src.lower()
                                and not _is_irrelevant_wikimedia_url(src, ptitle)
                                and src not in candidate_urls
                            ):
                                candidate_urls.append(src)
                except Exception:
                    pass

                # 2. Wikimedia Commons files
                if len(candidate_urls) < 3:
                    try:
                        resp = client.get(
                            "https://commons.wikimedia.org/w/api.php",
                            params={
                                "action": "query",
                                "generator": "search",
                                "gsrsearch": q,
                                "gsrnamespace": 6,
                                "gsrlimit": 6,
                                "prop": "imageinfo",
                                "iiprop": "url|mime",
                                "iiurlwidth": 1024,
                                "format": "json",
                            },
                        )
                        if resp.status_code == 200:
                            pages = (resp.json().get("query") or {}).get("pages") or {}
                            for page in pages.values():
                                ii = (page.get("imageinfo") or [{}])[0]
                                mime = str(ii.get("mime") or "")
                                src = ii.get("thumburl") or ii.get("url")
                                ptitle = str(page.get("title") or "")
                                if (
                                    src
                                    and mime in ("image/jpeg", "image/png", "image/webp")
                                    and src not in used_urls
                                    and not _is_irrelevant_wikimedia_url(src, ptitle)
                                    and src not in candidate_urls
                                ):
                                    candidate_urls.append(src)
                    except Exception:
                        pass

                if candidate_urls:
                    break

            for url in candidate_urls[:5]:
                try:
                    img_resp = client.get(url)
                    if img_resp.status_code != 200 or len(img_resp.content) < 2048:
                        continue
                    stylized = _stylize_image_as_sketch(
                        img_resp.content, sketch_preset, width, height
                    )
                    stylized.save(target_path, format="JPEG", quality=92)
                    used_urls.add(url)
                    return True
                except Exception:
                    continue
    except Exception as exc:
        logger.warning("Wikimedia sketch fallback failed: %s", exc)
    return False


def _generate_scene_illustrations(
    *,
    scenes: list[SketchSceneBeat],
    sketch_preset: SketchPreset,
    aspect_ratio: str,
    work_dir: Path,
    fallback_topic: str = "",
    prefer_vector_cartoon: bool = True,
) -> tuple[list[str], int]:
    """Generate per-scene 2D cartoon visuals (native 2D animated canvas, zero Wikimedia photos)."""
    scenes_dir = work_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    if prefer_vector_cartoon:
        return ["cartoon_2d_canvas" for _ in scenes], 0

    style_prefix = STYLE_BIBLE_PREFIXES[sketch_preset]
    img_w, img_h = (1080, 1440) if aspect_ratio == "9:16" else (1440, 1080)

    sources: list[str] = []
    credits_used = 0

    for idx, scene in enumerate(scenes):
        target_path = scenes_dir / f"scene_{idx}.jpg"
        raw_prompt = (scene.illustration_prompt or scene.caption_label or "storybook scene").strip()
        full_prompt = f"{style_prefix}, {raw_prompt}"

        # 1. Try Google Flow Nano2 (0 credits)
        flow_ok = False
        try:
            flow_res = generate_flow_image(
                prompt=full_prompt,
                dest_dir=scenes_dir,
                aspect_ratio=aspect_ratio,
            )
            credits_used += int(getattr(flow_res, "credits_used", 0) or 0)
            if flow_res.ok and flow_res.path and _validate_image_file(flow_res.path):
                with Image.open(flow_res.path) as im:
                    im.convert("RGB").save(target_path, format="JPEG", quality=92)
                if flow_res.path.resolve() != target_path.resolve():
                    flow_res.path.unlink(missing_ok=True)
                sources.append("google_flow")
                flow_ok = True
        except Exception as exc:
            logger.warning("Flow Nano2 image generation failed for scene %d: %s", idx, exc)

        if flow_ok:
            continue

        # 2. Try Gemini / Imagen API (GEMINI_API_KEY)
        gem_path = generate_gemini_image(
            prompt=full_prompt,
            dest_dir=scenes_dir,
            aspect_ratio=aspect_ratio,
            filename=f"scene_{idx}.jpg",
        )
        if gem_path is not None and _validate_image_file(gem_path):
            if gem_path.resolve() != target_path.resolve():
                with Image.open(gem_path) as im:
                    im.convert("RGB").save(target_path, format="JPEG", quality=92)
            sources.append("gemini_imagen")
            continue

        # 3. Deterministic 2D animated cartoon canvas (never falls back to real photos)
        sources.append("cartoon_2d_canvas")

    return sources, credits_used


def _maybe_splice_veo_hook(
    *,
    mp4_path: Path,
    mix_wav_path: Path,
    scenes: list[SketchSceneBeat],
    sketch_preset: SketchPreset,
    aspect_ratio: str,
    width: int,
    height: int,
    fps: int,
    work_dir: Path,
) -> int:
    """Optionally animate scene_0 via Flow Veo I2V (10 credits) and splice as opening segment."""
    if not scenes or not mp4_path.exists():
        return 0
    scene0_img = work_dir / "scenes" / "scene_0.jpg"
    if not scene0_img.exists():
        return 0
    if not can_spend_flow_credits(10):
        logger.info("Skipping Veo hook: insufficient daily Flow credits.")
        return 0

    style_prefix = STYLE_BIBLE_PREFIXES[sketch_preset]
    veo_dir = work_dir / "veo_hook"
    veo_dir.mkdir(parents=True, exist_ok=True)
    hook_prompt = (
        f"{style_prefix}, gentle living 2D sketchbook animation, subtle breathing motion, "
        f"{scenes[0].illustration_prompt.strip()}"
    )

    try:
        veo_res = generate_flow_video_i2v(
            prompt=hook_prompt,
            initial_frame_path=scene0_img,
            dest_dir=veo_dir,
            aspect_ratio=aspect_ratio,
        )
    except Exception as exc:
        logger.warning("Veo hook I2V failed, keeping 2D sketchbook canvas: %s", exc)
        return 0

    if not veo_res.ok or not veo_res.path or not veo_res.path.exists():
        logger.info(
            "Veo hook unavailable (%s); keeping 2D sketchbook canvas.",
            veo_res.fallback_reason,
        )
        return 0

    credits_spent = max(10, int(veo_res.credits_used or 10))
    hook_dur = max(1.5, float(scenes[0].end_s - scenes[0].start_s))
    total_dur = max(hook_dur + 0.5, float(scenes[-1].end_s))

    veo_norm = veo_dir / "hook_norm.mp4"
    canvas_tail = veo_dir / "canvas_tail.mp4"
    concat_list = veo_dir / "concat.txt"
    spliced_mp4 = veo_dir / "spliced.mp4"

    try:
        veo_info = ff.probe(veo_res.path)
        veo_dur = veo_info.duration or 0.0
        vf_parts = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"fps={fps}",
            "format=yuv420p",
        ]
        if veo_dur > 0.1 and veo_dur < hook_dur:
            pad_s = max(0.1, hook_dur - veo_dur + 0.25)
            vf_parts.append(f"tpad=stop_mode=clone:stop_duration={pad_s:.3f}")

        ff.run_ffmpeg(
            [
                "-y",
                "-i",
                str(veo_res.path),
                "-t",
                f"{hook_dur:.3f}",
                "-vf",
                ",".join(vf_parts),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                str(veo_norm),
            ]
        )

        tail_dur = max(0.5, total_dur - hook_dur)
        ff.run_ffmpeg(
            [
                "-y",
                "-ss",
                f"{hook_dur:.3f}",
                "-i",
                str(mp4_path),
                "-t",
                f"{tail_dur:.3f}",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                str(canvas_tail),
            ]
        )

        concat_list.write_text(
            f"file '{veo_norm.resolve().as_posix()}'\nfile '{canvas_tail.resolve().as_posix()}'\n",
            encoding="utf-8",
        )
        ff.run_ffmpeg(
            [
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-i",
                str(mix_wav_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(spliced_mp4),
            ]
        )
        if spliced_mp4.exists() and spliced_mp4.stat().st_size > 0:
            shutil.copy2(spliced_mp4, mp4_path)
    except Exception as exc:
        logger.warning("Veo hook splice failed (%s); keeping 2D sketchbook canvas.", exc)

    return credits_spent


def _nfc(text: str | None) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


def build_sketchbook_2d_html(
    *,
    scenes: list[dict[str, Any]],
    captions: list[dict[str, Any]],
    duration_s: float,
    aspect_ratio: str,
    brand_label: str,
    topic_tag: str,
    narration: str,
    language: str,
    sketch_preset: str = "colored_pencil",
    bgm: str = "bento_warm",
    fps: int = 30,
    voice_envelope: list[float] | None = None,
) -> str:
    """Build a self-contained deterministic ES-module HTML stage for 2D Sketchbook Animation."""
    norm_aspect = _normalize_aspect(aspect_ratio)
    norm_preset = _normalize_preset(sketch_preset)
    norm_bgm = bgm if bgm in VALID_BGMS else "bento_warm"
    safe_dur = max(2.0, float(duration_s))
    safe_fps = max(15, min(60, int(fps)))
    lang_code = _normalize_lang(language)
    palette = _PRESET_PALETTES[norm_preset]

    scenes_payload: list[dict[str, Any]] = []
    for idx, raw in enumerate(scenes or []):
        s_idx = int(raw.get("scene_index", idx))
        s0 = float(raw.get("start_s", raw.get("start", 0.0)))
        s1 = float(raw.get("end_s", raw.get("end", s0 + 4.0)))
        cam = str(raw.get("camera_motion", "zoom_in")).strip()
        if cam not in ("zoom_in", "zoom_out", "pan_left", "pan_right"):
            cam = "zoom_in"
        scenes_payload.append(
            {
                "scene_index": s_idx,
                "start": s0,
                "end": max(s0 + 0.5, s1),
                "narration": _nfc(raw.get("narration", "")).strip(),
                "caption_label": _nfc(raw.get("caption_label", "")).strip(),
                "callout_note": _nfc(raw.get("callout_note", "")).strip(),
                "camera_motion": cam,
                "sfx_cue": str(raw.get("sfx_cue", "marker")).strip(),
                "mascot_mood": str(raw.get("mascot_mood", "excited")).strip(),
                "act": str(raw.get("act", "deep_dive")).strip(),
                "illustration_prompt": _nfc(raw.get("illustration_prompt", "")).strip(),
                "visual": raw.get("visual") if isinstance(raw.get("visual"), dict) else None,
                "imageUrl": f"/external/scenes/scene_{s_idx}.jpg",
            }
        )

    if not scenes_payload:
        scenes_payload = [
            {
                "scene_index": 0,
                "start": 0.0,
                "end": safe_dur,
                "narration": narration or "",
                "caption_label": topic_tag or "Sketchbook Story",
                "callout_note": "",
                "camera_motion": "zoom_in",
                "sfx_cue": "marker",
                "visual": None,
                "imageUrl": "/external/scenes/scene_0.jpg",
            }
        ]

    if any(not sc.get("visual") for sc in scenes_payload):
        directed = direct_scene_visuals(
            scenes_payload,
            title=topic_tag or brand_label or "Storybook",
            language=lang_code,
        )
        directed_by_idx = {int(v.get("scene_index", i)): v for i, v in enumerate(directed)}
        for idx, sc in enumerate(scenes_payload):
            if not sc.get("visual"):
                sc["visual"] = directed_by_idx.get(
                    int(sc.get("scene_index", idx)),
                    directed[idx] if idx < len(directed) else {},
                )

    if len(scenes_payload) <= 6:
        chapters_payload = [
            {
                "start": sc["start"],
                "end": sc["end"],
                "title": (sc["caption_label"] or f"Scene {idx + 1}")[:22],
            }
            for idx, sc in enumerate(scenes_payload)
        ]
    else:
        # Collapse long multi-scene stories into <=5 Act chapters for a clean rail
        n_groups = 5
        chunk = max(1, (len(scenes_payload) + n_groups - 1) // n_groups)
        chapters_payload = []
        for g_idx in range(0, len(scenes_payload), chunk):
            group = scenes_payload[g_idx : g_idx + chunk]
            chapters_payload.append(
                {
                    "start": group[0]["start"],
                    "end": group[-1]["end"],
                    "title": (group[0]["caption_label"] or f"Act {len(chapters_payload) + 1}")[:22],
                }
            )

    captions_payload: list[dict[str, Any]] = []
    for c in captions or []:
        cue: dict[str, Any] = {
            "start": float(c.get("start", 0.0)),
            "end": float(c.get("end", 0.0)),
            "text": _nfc(c.get("text", "")).strip(),
        }
        if isinstance(c.get("words"), list) and c["words"]:
            cue["words"] = [
                {
                    "text": _nfc(w.get("text", "")).strip(),
                    "start": float(w.get("start", cue["start"])),
                    "end": float(w.get("end", cue["end"])),
                }
                for w in c["words"]
                if str(w.get("text", "")).strip()
            ]
        if cue["text"]:
            captions_payload.append(cue)

    events_payload = [
        {
            "t": round(sc["start"] + (0.08 if idx == 0 else 0.04), 3),
            "sfx": sc["sfx_cue"] if sc["sfx_cue"] in VALID_SFX else "marker",
            "gain": 0.62,
        }
        for idx, sc in enumerate(scenes_payload)
    ]

    import_map_json = '{"imports":{"three":"/node_modules/three/build/three.module.js"}}'
    safe_title = _nfc(brand_label or topic_tag or "Sketchbook 2D").strip()
    archetype_engine_js = build_archetype_engine_js()

    config_json = _safe_json(
        {
            "id": "sketchbook-2d",
            "title": safe_title,
            "aspect": norm_aspect,
            "fps": safe_fps,
            "duration": round(safe_dur, 3),
            "bgm": norm_bgm,
            "language": lang_code,
            "sketchPreset": norm_preset,
            "palette": palette,
            "brandLabel": _nfc(brand_label or "ORBITREEL").strip()[:28],
            "topicTag": _nfc(topic_tag or "SKETCHBOOK").strip()[:36],
            "narration": _nfc(narration or ""),
            "voiceEnvelope": voice_envelope or [],
            "scenes": scenes_payload,
            "chapters": chapters_payload,
            "captions": captions_payload,
            "events": events_payload,
        }
    )

    return f"""<!doctype html>
<html lang="{lang_code}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <script type="importmap">{import_map_json}</script>
</head>
<body>
<script type="module">
  import * as THREE from "three";
  import {{ ExplainerStage }} from "/core/runtime/stage.js";
  import {{
    TAU, lerp, clamp, Easing, createRng, withAlpha, spring
  }} from "/core/runtime/motion.js";

  const CFG = {config_json};
  const PAL = CFG.palette;
  const FONT = '"Segoe UI", "Noto Sans", "Arial", sans-serif';
  const _threeVec = new THREE.Vector2(1, 0);

{archetype_engine_js}

  const st = new ExplainerStage({{
    id: CFG.id,
    title: CFG.title,
    aspect: CFG.aspect,
    fps: CFG.fps,
    duration: CFG.duration,
    bg: PAL.paper,
    chapters: CFG.chapters,
    captions: CFG.captions,
    events: CFG.events,
  }});
  st.meta.bgm = CFG.bgm;
  st.meta.narration = CFG.narration;
  st.meta.events = CFG.events;

  // Deterministic 12fps boiling-line hash (zero Math.random / Date.now)
  function boilHash(seed, tick) {{
    const x = Math.sin(seed * 12.9898 + tick * 78.233) * 43758.5453;
    return (x - Math.floor(x)) * 2 - 1;
  }}

  // Offscreen deterministic sketchbook paper grain (256x256)
  const grainCanvas = document.createElement("canvas");
  grainCanvas.width = 256;
  grainCanvas.height = 256;
  const gctx = grainCanvas.getContext("2d");
  gctx.fillStyle = PAL.paper;
  gctx.fillRect(0, 0, 256, 256);
  const grng = createRng("sketchbook-paper-v1:" + CFG.sketchPreset);
  for (let i = 0; i < 1500; i++) {{
    const gx = Math.floor(grng() * 256);
    const gy = Math.floor(grng() * 256);
    gctx.fillStyle = grng() > 0.5 ? "rgba(31,27,24,0.028)" : "rgba(255,255,255,0.065)";
    gctx.fillRect(gx, gy, 2, 2);
  }}
  for (let i = 0; i < 36; i++) {{
    gctx.strokeStyle = "rgba(140,122,98,0.05)";
    gctx.lineWidth = 1;
    const fx = grng() * 256;
    const fy = grng() * 256;
    const ang = grng() * TAU;
    gctx.beginPath();
    gctx.moveTo(fx, fy);
    gctx.lineTo(fx + Math.cos(ang) * 11, fy + Math.sin(ang) * 11);
    gctx.stroke();
  }}
  const grainPattern = st.ctx.createPattern(grainCanvas, "repeat");

  function drawPaperBackground(ctx, W, H, boilTick) {{
    ctx.fillStyle = grainPattern || PAL.paper;
    ctx.fillRect(0, 0, W, H);

    // Subtle ruled dot grid
    ctx.save();
    ctx.fillStyle = "rgba(130, 114, 92, 0.16)";
    const step = 38;
    for (let x = step; x < W; x += step) {{
      for (let y = step; y < H; y += step) {{
        ctx.fillRect(x, y, 2, 2);
      }}
    }}

    // Subtle notebook margin line & binder holes on left
    ctx.strokeStyle = withAlpha(PAL.accent, 0.18);
    ctx.lineWidth = 2;
    const marginX = st.isPortrait ? 34 : 46;
    ctx.beginPath();
    ctx.moveTo(marginX, 0);
    ctx.lineTo(marginX, H);
    ctx.stroke();

    for (let py = 120; py < H - 80; py += 160) {{
      const jx = boilHash(py, boilTick) * 0.6;
      ctx.beginPath();
      ctx.arc(marginX * 0.48 + jx, py, 7, 0, TAU);
      ctx.fillStyle = "rgba(31, 27, 24, 0.08)";
      ctx.fill();
    }}
    ctx.restore();
  }}

  function drawBoilingRect(ctx, x, y, w, h, seed, boilTick, opts = {{}}) {{
    const {{
      fill = PAL.cardBg,
      stroke = PAL.ink,
      lineWidth = 3.5,
      amp = 2.0,
      shadow = 6,
    }} = opts;

    const pts = [
      [x + boilHash(seed + 1, boilTick) * amp, y + boilHash(seed + 2, boilTick) * amp],
      [x + w + boilHash(seed + 3, boilTick) * amp, y + boilHash(seed + 4, boilTick) * amp],
      [x + w + boilHash(seed + 5, boilTick) * amp, y + h + boilHash(seed + 6, boilTick) * amp],
      [x + boilHash(seed + 7, boilTick) * amp, y + h + boilHash(seed + 8, boilTick) * amp],
    ];

    ctx.save();
    if (shadow > 0) {{
      ctx.beginPath();
      ctx.moveTo(pts[0][0] + shadow, pts[0][1] + shadow);
      for (let i = 1; i < 4; i++) ctx.lineTo(pts[i][0] + shadow, pts[i][1] + shadow);
      ctx.closePath();
      ctx.fillStyle = withAlpha(PAL.ink, 0.14);
      ctx.fill();
    }}

    if (fill) {{
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < 4; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }}

    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < 4; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    ctx.closePath();
    ctx.stroke();

    // Second light sketch pass for hand-drawn ink texture
    ctx.strokeStyle = withAlpha(stroke, 0.45);
    ctx.lineWidth = Math.max(1.2, lineWidth * 0.45);
    ctx.beginPath();
    ctx.moveTo(pts[0][0] + 1.5, pts[0][1] - 1.5);
    ctx.lineTo(pts[1][0] - 1.5, pts[1][1] + 1.5);
    ctx.lineTo(pts[2][0] + 1.5, pts[2][1] + 1.5);
    ctx.lineTo(pts[3][0] - 1.5, pts[3][1] - 1.5);
    ctx.closePath();
    ctx.stroke();
    ctx.restore();
  }}

  function drawMaskingTape(ctx, cx, cy, angle, w = 86, h = 24) {{
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(angle);
    ctx.fillStyle = "rgba(232, 212, 168, 0.82)";
    ctx.strokeStyle = "rgba(155, 134, 96, 0.45)";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.rect(-w / 2, -h / 2, w, h);
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  }}

  function drawWoodenPencil(ctx, tipX, tipY, angleRad, scale = 1.0) {{
    ctx.save();
    ctx.translate(tipX, tipY);
    ctx.rotate(angleRad);
    ctx.scale(scale, scale);

    // Subtle drop shadow
    ctx.fillStyle = "rgba(0,0,0,0.16)";
    ctx.beginPath();
    ctx.ellipse(38, 12, 46, 9, 0, 0, TAU);
    ctx.fill();

    // Lead tip
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(14, -6);
    ctx.lineTo(14, 6);
    ctx.closePath();
    ctx.fillStyle = "#22201E";
    ctx.fill();

    // Sharpened wood cone
    ctx.beginPath();
    ctx.moveTo(12, -5.5);
    ctx.lineTo(36, -13);
    ctx.lineTo(36, 13);
    ctx.lineTo(12, 5.5);
    ctx.closePath();
    ctx.fillStyle = "#E8C39E";
    ctx.fill();
    ctx.strokeStyle = PAL.ink;
    ctx.lineWidth = 2.2;
    ctx.stroke();

    // Pencil body
    ctx.fillStyle = "#F4B942";
    ctx.strokeStyle = PAL.ink;
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    ctx.rect(36, -13, 128, 26);
    ctx.fill();
    ctx.stroke();

    // Center wood stripe
    ctx.strokeStyle = "rgba(180, 110, 20, 0.5)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(36, -4);
    ctx.lineTo(164, -4);
    ctx.moveTo(36, 4);
    ctx.lineTo(164, 4);
    ctx.stroke();

    // Silver ferrule
    ctx.fillStyle = "#D4D7DD";
    ctx.strokeStyle = PAL.ink;
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.rect(164, -13, 18, 26);
    ctx.fill();
    ctx.stroke();

    // Pink eraser
    ctx.fillStyle = "#F28482";
    ctx.beginPath();
    ctx.roundRect(182, -12, 22, 24, [0, 8, 8, 0]);
    ctx.fill();
    ctx.stroke();

    ctx.restore();
  }}

  function drawDoodleAccents(ctx, fx, fy, fw, fh, boilTick) {{
    ctx.save();
    ctx.strokeStyle = PAL.accent;
    ctx.fillStyle = PAL.highlight;
    ctx.lineWidth = 3;
    ctx.lineCap = "round";

    // Top-right 4-point star doodle
    const sx = fx + fw + 22 + boilHash(11, boilTick) * 2.5;
    const sy = fy + 26 + boilHash(12, boilTick) * 2.5;
    const sr = 14;
    ctx.beginPath();
    ctx.moveTo(sx, sy - sr);
    ctx.quadraticCurveTo(sx, sy, sx + sr, sy);
    ctx.quadraticCurveTo(sx, sy, sx, sy + sr);
    ctx.quadraticCurveTo(sx, sy, sx - sr, sy);
    ctx.quadraticCurveTo(sx, sy, sx, sy - sr);
    ctx.fill();
    ctx.stroke();

    // Bottom-left squiggle arrow
    const ax = fx - 18 + boilHash(21, boilTick) * 2;
    const ay = fy + fh - 34 + boilHash(22, boilTick) * 2;
    ctx.strokeStyle = PAL.secondary;
    ctx.beginPath();
    ctx.moveTo(ax - 16, ay + 12);
    ctx.quadraticCurveTo(ax - 6, ay - 6, ax + 6, ay + 2);
    ctx.stroke();
    ctx.restore();
  }}

  function drawImageCover(ctx, img, fx, fy, fw, fh, camMotion, sceneProgress) {{
    if (!img) return;
    const p = Easing.easeInOutCubic(clamp(sceneProgress, 0, 1));
    let zoom = 1.03;
    let panX = 0;
    let panY = 0;
    if (camMotion === "zoom_in") {{
      zoom = lerp(1.01, 1.12, p);
    }} else if (camMotion === "zoom_out") {{
      zoom = lerp(1.12, 1.01, p);
    }} else if (camMotion === "pan_left") {{
      zoom = 1.08;
      panX = lerp(0.04, -0.04, p) * fw;
    }} else if (camMotion === "pan_right") {{
      zoom = 1.08;
      panX = lerp(-0.04, 0.04, p) * fw;
    }}

    const baseScale = Math.max(fw / img.width, fh / img.height);
    const drawW = img.width * baseScale * zoom;
    const drawH = img.height * baseScale * zoom;
    const dx = fx + (fw - drawW) * 0.5 + panX;
    const dy = fy + (fh - drawH) * 0.5 + panY;
    ctx.drawImage(img, dx, dy, drawW, drawH);
  }}

  function wrapLines(ctx, text, maxWidth, font, maxLines = 2) {{
    const clean = String(text || "").trim();
    if (!clean) return [];
    ctx.save();
    ctx.font = font;
    const words = clean.split(/\\s+/);
    const lines = [];
    let cur = words[0] || "";
    for (let i = 1; i < words.length; i++) {{
      const cand = cur + " " + words[i];
      if (ctx.measureText(cand).width <= maxWidth) {{
        cur = cand;
      }} else {{
        lines.push(cur);
        cur = words[i];
        if (lines.length >= maxLines - 1) {{
          const rest = words.slice(i + 1);
          if (rest.length) cur = cur + " " + rest.join(" ");
          break;
        }}
      }}
    }}
    if (cur) lines.push(cur);
    ctx.restore();
    return lines.slice(0, maxLines);
  }}

  function drawSketchCaptions(t, yCenter) {{
    const cues = CFG.captions || [];
    if (!cues.length) return;
    const active = cues.find((c) => t >= c.start && t < c.end);
    if (!active) return;

    const ctx = st.ctx;
    let size = st.isPortrait ? 34 : 30;
    const maxW = st.safe.w - 48;
    const enter = Easing.easeOutCubic(clamp((t - active.start) / 0.14, 0, 1));
    const exit = Easing.easeOutCubic(clamp((active.end - t) / 0.12, 0, 1));
    const alpha = Math.min(enter, exit);
    const lift = lerp(10, 0, enter);

    const words = Array.isArray(active.words) && active.words.length ? active.words : null;
    ctx.save();
    ctx.font = `800 ${{size}}px ${{FONT}}`;
    const fullText = active.text;
    const rawW = ctx.measureText(fullText).width;
    if (rawW > maxW && rawW > 0) {{
      size = Math.max(18, Math.floor(size * (maxW / rawW)));
      ctx.font = `800 ${{size}}px ${{FONT}}`;
    }}
    const measuredW = Math.min(maxW, ctx.measureText(fullText).width);
    const boxW = Math.max(200, measuredW + 52);
    const boxH = size + 30;

    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.roundRect(st.W / 2 - boxW / 2, yCenter - boxH / 2 + lift, boxW, boxH, 16);
    ctx.fillStyle = "rgba(28, 25, 23, 0.90)";
    ctx.fill();
    ctx.strokeStyle = PAL.accent;
    ctx.lineWidth = 2.5;
    ctx.stroke();
    ctx.restore();

    let useWordHighlight = false;
    let wordWidths = [];
    let spaceW = 0;
    let totalW = 0;
    if (words) {{
      ctx.save();
      ctx.font = `800 ${{size}}px ${{FONT}}`;
      spaceW = ctx.measureText(" ").width;
      wordWidths = words.map((w) => ctx.measureText(w.text).width);
      totalW = wordWidths.reduce((a, b) => a + b, 0) + spaceW * Math.max(0, words.length - 1);
      ctx.restore();
      useWordHighlight = totalW <= maxW;
    }}

    if (useWordHighlight) {{
      // Word-by-word highlight while keeping full Unicode/Vietnamese diacritics intact
      let cursorX = st.W / 2 - totalW / 2;

      for (let i = 0; i < words.length; i++) {{
        const w = words[i];
        const isCurrent = t >= w.start && t <= w.end + 0.08;
        st.drawText(w.text, cursorX, yCenter + lift, {{
          size,
          weight: 800,
          family: FONT,
          color: isCurrent ? PAL.highlight : "#FFFDF7",
          align: "left",
          baseline: "middle",
          alpha,
          decorative: i > 0,
          role: "caption",
        }});
        cursorX += wordWidths[i] + spaceW;
      }}
    }} else {{
      st.drawText(fullText, st.W / 2, yCenter + lift, {{
        size,
        weight: 800,
        family: FONT,
        color: "#FFFDF7",
        align: "center",
        baseline: "middle",
        maxWidth: maxW,
        alpha,
        role: "caption",
      }});
    }}
  }}

  function preloadScenes() {{
    return Promise.all(
      CFG.scenes.map(
        (sc) =>
          new Promise((resolve) => {{
            const im = new Image();
            im.onload = () => resolve(im);
            im.onerror = () => resolve(null);
            im.src = sc.imageUrl;
          }})
      )
    );
  }}

  function drawTopHeadlineChip(ctx, headlineText, noteText, sceneLocal) {{
    const cleanHead = String(headlineText || CFG.topicTag || "Storybook").trim();
    const enter = Easing.easeOutCubic(clamp(sceneLocal / 0.22, 0, 1));
    const lift = lerp(-10, 0, enter);
    const size = st.isPortrait ? 34 : 30;
    const maxW = st.safe.w - 96;

    ctx.save();
    ctx.font = `800 ${{size}}px ${{FONT}}`;
    const measuredW = Math.min(maxW, ctx.measureText(cleanHead).width);
    const pillW = Math.max(220, measuredW + 64);
    const pillH = size + 28;
    const pillX = st.W / 2 - pillW / 2;
    const pillY = st.safe.top + 8 + lift;

    ctx.globalAlpha = enter;
    ctx.shadowColor = "rgba(15, 23, 42, 0.28)";
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 6;
    ctx.fillStyle = "rgba(18, 22, 34, 0.78)";
    ctx.beginPath();
    ctx.roundRect(pillX, pillY, pillW, pillH, pillH / 2);
    ctx.fill();

    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.24)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();

    st.drawText(cleanHead, st.W / 2, pillY + pillH / 2, {{
      size,
      weight: 800,
      family: FONT,
      color: "#FFFDF7",
      align: "center",
      baseline: "middle",
      maxWidth: maxW,
      alpha: enter,
      role: "headline",
    }});
  }}

  preloadScenes().then((loadedImages) => {{
    st.start((t) => {{
      const ctx = st.ctx;
      const W = st.W;
      const H = st.H;
      const boilTick = Math.floor(t * 12);

      // Find active scene
      let scIdx = CFG.scenes.findIndex((s) => t >= s.start && t < s.end);
      if (scIdx < 0) scIdx = CFG.scenes.length - 1;
      const scene = CFG.scenes[scIdx];
      const img = loadedImages[scIdx] || null;
      const sceneLocal = Math.max(0, t - scene.start);
      const sceneSpan = Math.max(0.5, scene.end - scene.start);
      const sceneProgress = clamp(sceneLocal / sceneSpan, 0, 1);
      const isSpeaking = Boolean((CFG.captions || []).find((c) => t >= c.start && t < c.end));

      const envArr = CFG.voiceEnvelope || [];
      const frameIdx = Math.min(
        Math.max(0, envArr.length - 1),
        Math.max(0, Math.floor(t * (CFG.fps || 30)))
      );
      const voiceAmp = envArr.length
        ? (envArr[frameIdx] || 0)
        : (isSpeaking ? 0.55 + 0.4 * Math.abs(Math.sin(t * 14)) : 0);

      if (!img) {{
        // Full-Bleed 2D Archetype Scene Engine (12 archetypes x 8 palettes, zero corner badges)
        renderArchetypeScene(
          ctx, scene, W, H, t, sceneLocal, sceneProgress, voiceAmp, st.isPortrait
        );

        // Soft cinematic vignette framing
        const vig = ctx.createRadialGradient(
          W * 0.5, H * 0.45, Math.min(W, H) * 0.35, W * 0.5, H * 0.5, Math.max(W, H) * 0.78
        );
        vig.addColorStop(0, "rgba(10, 14, 24, 0)");
        vig.addColorStop(1, "rgba(10, 14, 24, 0.24)");
        ctx.fillStyle = vig;
        ctx.fillRect(0, 0, W, H);

        // Subtle lower-third gradient scrim for crisp caption + chapter rail legibility
        const scrim = ctx.createLinearGradient(0, H * 0.72, 0, H);
        scrim.addColorStop(0, "rgba(10, 14, 24, 0)");
        scrim.addColorStop(1, "rgba(10, 14, 24, 0.56)");
        ctx.fillStyle = scrim;
        ctx.fillRect(0, H * 0.72, W, H * 0.28);

        // Smooth 0.28s whip-fade scene transition on entry
        if (scIdx > 0 && sceneLocal < 0.28) {{
          const fadeOut = 1 - Easing.easeOutCubic(sceneLocal / 0.28);
          ctx.fillStyle = withAlpha("#0F172A", fadeOut * 0.55);
          ctx.fillRect(0, 0, W, H);
        }}

        // Clean floating headline chip at top-center (zero corner pills, no sub-pill)
        drawTopHeadlineChip(ctx, scene.caption_label, "", sceneLocal);

        // Sleek floating lower-third caption pill (well above chapter rail)
        const subY = st.isPortrait ? st.safe.bottom - 70 : st.safe.bottom - 38;
        drawSketchCaptions(t, subY);

        // Crisp chapter rail at very bottom
        st.drawChapterRail(t, CFG.chapters, {{
          accent: PAL.highlight,
          track: "rgba(255, 255, 255, 0.24)",
          textColor: "rgba(255, 255, 255, 0.78)",
          activeTextColor: "#FFFFFF",
        }});
        return;
      }}

      drawPaperBackground(ctx, W, H, boilTick);

      // Sketchbook frame geometry (for external AI illustration images)
      let fx, fy, fw, fh;
      if (st.isPortrait) {{
        fw = st.safe.w - 24;
        fh = 960;
        fx = st.safe.left + 12;
        fy = st.safe.top + 96;
      }} else {{
        fw = 1120;
        fh = 640;
        fx = st.safe.left + 10;
        fy = st.safe.top + 86;
      }}

      // Animated entrance bounce
      const cardPop = spring(sceneLocal, {{ stiffness: 210, damping: 18 }});
      const frameScale = lerp(0.96, 1.0, clamp(cardPop, 0, 1.04));

      ctx.save();
      ctx.translate(fx + fw / 2, fy + fh / 2);
      ctx.scale(frameScale, frameScale);
      ctx.translate(-(fx + fw / 2), -(fy + fh / 2));

      // Frame paper backing
      drawBoilingRect(ctx, fx, fy, fw, fh, 100 + scIdx * 17, boilTick, {{
        fill: PAL.cardBg,
        stroke: PAL.ink,
        lineWidth: 4,
        amp: 2.2,
        shadow: 8,
      }});

      // Inner illustration clip
      const pad = 14;
      const ix = fx + pad;
      const iy = fy + pad;
      const iw = fw - pad * 2;
      const ih = fh - pad * 2;

      const revealP = Easing.easeOutCubic(clamp(sceneLocal / 0.9, 0, 1));
      ctx.save();
      ctx.beginPath();
      if (revealP < 0.995) {{
        // Diagonal pencil-stroke sweep from top-left to bottom-right
        const diag = (iw + ih) * revealP;
        ctx.moveTo(ix, iy);
        if (diag <= iw) {{
          ctx.lineTo(ix + diag, iy);
        }} else {{
          ctx.lineTo(ix + iw, iy);
          ctx.lineTo(ix + iw, iy + (diag - iw));
        }}
        if (diag <= ih) {{
          ctx.lineTo(ix, iy + diag);
        }} else {{
          ctx.lineTo(ix + (diag - ih), iy + ih);
          ctx.lineTo(ix, iy + ih);
        }}
        ctx.closePath();
      }} else {{
        ctx.rect(ix, iy, iw, ih);
      }}
      ctx.clip();

      drawImageCover(ctx, img, ix, iy, iw, ih, scene.camera_motion, sceneProgress);
      ctx.restore();

      // Diagonal pencil-stroke hatching + animated wooden pencil along reveal edge
      if (revealP < 0.995) {{
        const diag = (iw + ih) * revealP;
        const p1x = diag <= iw ? ix + diag : ix + iw;
        const p1y = diag <= iw ? iy : iy + (diag - iw);
        const p2x = diag <= ih ? ix : ix + (diag - ih);
        const p2y = diag <= ih ? iy + diag : iy + ih;

        ctx.save();
        ctx.strokeStyle = withAlpha(PAL.ink, 0.35);
        ctx.lineWidth = 2.5;
        ctx.setLineDash([10, 8]);
        ctx.beginPath();
        ctx.moveTo(p1x, p1y);
        ctx.lineTo(p2x, p2y);
        ctx.stroke();
        ctx.restore();

        const osc = 0.5 + 0.42 * Math.sin(sceneLocal * 22.0);
        const tipX = lerp(p1x, p2x, osc);
        const tipY = lerp(p1y, p2y, osc);
        drawWoodenPencil(ctx, tipX, tipY, -0.78 + 0.14 * Math.cos(sceneLocal * 18.0), 1.05);
      }}

      // Corner masking tape
      drawMaskingTape(ctx, fx + 24, fy + 10, -0.48);
      drawMaskingTape(ctx, fx + fw - 24, fy + 10, 0.48);
      drawMaskingTape(ctx, fx + 24, fy + fh - 10, 0.45);
      drawMaskingTape(ctx, fx + fw - 24, fy + fh - 10, -0.45);

      // 12fps boiling doodles
      drawDoodleAccents(ctx, fx, fy, fw, fh, boilTick);
      ctx.restore();

      // Hand-drawn Caption Label + Callout Note Card
      let cardX, cardY, cardW, cardH;
      if (st.isPortrait) {{
        cardX = st.safe.left + 12;
        cardY = fy + fh + 32;
        cardW = st.safe.w - 24;
        cardH = 190;
      }} else {{
        cardX = fx + fw + 34;
        cardY = fy + 24;
        cardW = st.safe.right - cardX;
        cardH = fh - 48;
      }}

      drawBoilingRect(ctx, cardX, cardY, cardW, cardH, 300 + scIdx * 13, boilTick, {{
        fill: PAL.cardBg,
        stroke: PAL.ink,
        lineWidth: 3.2,
        amp: 1.6,
        shadow: 6,
      }});

      const capFontSize = st.isPortrait ? 34 : 30;
      const capFont = `800 ${{capFontSize}}px ${{FONT}}`;
      const capLines = wrapLines(ctx, scene.caption_label, cardW - 48, capFont, 2);
      const capStartY = cardY + (scene.callout_note ? 44 : cardH * 0.42);
      for (let i = 0; i < capLines.length; i++) {{
        st.drawText(capLines[i], cardX + 24, capStartY + i * (capFontSize + 8), {{
          size: capFontSize,
          weight: 800,
          family: FONT,
          color: PAL.ink,
          baseline: "top",
          maxWidth: cardW - 48,
          role: "headline",
        }});
      }}

      if (scene.callout_note) {{
        const noteY = capStartY + capLines.length * (capFontSize + 8) + 18;
        st.drawChip(scene.callout_note, cardX + 24, noteY, {{
          size: st.isPortrait ? 22 : 20,
          weight: 700,
          family: FONT,
          bg: PAL.highlight,
          border: PAL.ink,
          color: PAL.ink,
          padX: 16,
          padY: 8,
        }});
      }}

      // Crisp bottom-center subtitles (well above chapter rail)
      const subY = st.isPortrait ? st.safe.bottom - 70 : st.safe.bottom - 38;
      drawSketchCaptions(t, subY);

      // Chapter rail at very bottom
      st.drawChapterRail(t, CFG.chapters, {{
        accent: PAL.accent,
        track: "rgba(31, 27, 24, 0.14)",
        textColor: "rgba(31, 27, 24, 0.65)",
        activeTextColor: PAL.ink,
      }});
    }});
  }});
</script>
</body>
</html>
"""


def render_sketchbook_2d(
    *,
    scenes: list[SketchSceneBeat],
    narration: str,
    title: str,
    topic_tag: str,
    brand_label: str = "ORBITREEL",
    aspect_ratio: str = "9:16",
    language: str = "vi",
    sketch_preset: SketchPreset = "colored_pencil",
    use_veo_hook: bool = False,
    voice_enabled: bool = True,
    fps: int = 30,
    bgm: str = "bento_warm",
    out_dir: Path,
    work_dir: Path,
    filename_prefix: str,
) -> SketchbookRenderResult:
    """Render a 2D Pencil-Sketch Storybook video via engines/explainer-video."""
    settings = get_settings()
    engine_dir = Path(settings.explainer_engine_dir)
    norm_aspect = _normalize_aspect(aspect_ratio)
    norm_preset = _normalize_preset(sketch_preset)
    width, height = (1080, 1920) if norm_aspect == "9:16" else (1920, 1080)
    out_fps = max(15, min(60, int(fps)))
    lang_code = _normalize_lang(language)
    norm_bgm = bgm if bgm in VALID_BGMS else "bento_warm"

    out_dir = Path(out_dir).resolve()
    work_dir = Path(work_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    sub_env = _build_subprocess_env()
    base_timeout = int(getattr(settings, "explainer_render_timeout_s", 420) or 420)
    est_dur = max(15.0, float(scenes[-1].end_s) if scenes else 15.0)
    render_timeout = max(base_timeout, int(est_dur * 7) + 120)

    raw_prefix = (filename_prefix or "sketchbook").strip()
    prefix = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_prefix).strip("-") or "sketchbook"
    mp4_path = out_dir / f"{prefix}.mp4"
    webp_path = out_dir / f"{prefix}.poster.webp"
    thumbnail_path = out_dir / f"{prefix}.jpg"
    srt_path = out_dir / f"{prefix}.srt"

    voice_wav_path = work_dir / "voice.wav"
    captions_json_path = work_dir / "captions.json"
    html_path = work_dir / "index.html"

    # 1. Verified TTS + word/sentence alignment
    initial_dur = max(4.0, float(scenes[-1].end_s) if scenes else 15.0)
    actual_dur = initial_dur
    voice_mean_db = -99.0
    captions: list[dict[str, Any]] = []
    clean_narration = (narration or "").strip()

    if voice_enabled and clean_narration:
        voice_res = synthesize_verified_voiceover(
            text=clean_narration,
            language=lang_code,
            out_wav=voice_wav_path,
            out_json=captions_json_path,
            out_srt=srt_path,
            rate="+8%",
        )
        voice_mean_db = float(voice_res.mean_volume_db)
        if voice_res.duration_s > 0.5:
            actual_dur = round(float(voice_res.duration_s) + 0.8, 3)
        captions = list(voice_res.cues or [])

    # 2. Rescale scenes to actual narration duration
    scaled_scenes = _rescale_scenes(scenes, actual_dur)
    if not captions:
        captions = _fallback_captions_from_scenes(scaled_scenes, clean_narration)

    # 3. Generate per-scene 2D illustrations (Flow Nano2 0cr -> Pollinations -> Wikimedia)
    illustration_sources, flow_credits_used = _generate_scene_illustrations(
        scenes=scaled_scenes,
        sketch_preset=norm_preset,
        aspect_ratio=norm_aspect,
        work_dir=work_dir,
        fallback_topic=title or topic_tag,
    )

    # 4. Write HTML and run readcheck.mjs (retry once with tightened copy if needed)
    readcheck_script = engine_dir / "core" / "render" / "readcheck.mjs"
    active_scenes = scaled_scenes
    readcheck_passed = False

    voice_envelope = (
        _extract_voice_envelope(voice_wav_path, fps=out_fps)
        if (voice_enabled and voice_wav_path.exists())
        else []
    )
    visual_specs = direct_scene_visuals(
        active_scenes,
        title=title,
        language=lang_code,
    )
    visual_by_idx = {int(v.get("scene_index", i)): v for i, v in enumerate(visual_specs)}
    for attempt in range(2):
        scene_dicts: list[dict[str, Any]] = []
        for idx_s, sc in enumerate(active_scenes):
            d = sc.model_dump()
            d["visual"] = visual_by_idx.get(
                sc.scene_index,
                visual_specs[idx_s] if idx_s < len(visual_specs) else {},
            )
            scene_dicts.append(d)
        html_text = build_sketchbook_2d_html(
            scenes=scene_dicts,
            captions=captions,
            duration_s=actual_dur,
            aspect_ratio=norm_aspect,
            brand_label=brand_label or title,
            topic_tag=topic_tag,
            narration=clean_narration,
            language=lang_code,
            sketch_preset=norm_preset,
            bgm=norm_bgm,
            fps=out_fps,
            voice_envelope=voice_envelope,
        )
        html_path.write_text(html_text, encoding="utf-8")
        try:
            _run_cmd(
                ["node", str(readcheck_script), str(html_path), "--aspect", norm_aspect],
                cwd=engine_dir,
                env=sub_env,
                timeout_s=min(render_timeout, 180),
                label="readcheck.mjs",
            )
            readcheck_passed = True
            break
        except RuntimeError as exc:
            logger.warning("readcheck.mjs failed on attempt %d/2: %s", attempt + 1, str(exc)[-500:])
            if attempt == 0:
                active_scenes = _simplify_scenes_for_retry(active_scenes)
                continue
            raise RuntimeError(
                f"Sketchbook 2D readcheck.mjs failed after retry: {exc}"
            ) from exc

    # 5. Mix audio -14 LUFS (mix_master.py with pure-NumPy/FFmpeg fallback)
    events = _build_events(active_scenes)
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
        norm_bgm,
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
        logger.warning("mix_master.py failed (%s); falling back to NumPy/FFmpeg mixer", exc)
        actual_dur = _synthesize_fallback_mix_wav(
            duration_s=actual_dur,
            bgm_style=norm_bgm,
            events=events,
            voice_wav_path=voice_wav_path if voice_enabled else None,
            out_wav_path=mix_wav_path,
            work_dir=work_dir,
        )

    # 6. Render video MP4 + WebP poster via render-video.mjs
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

    # 7. Optional Veo I2V hook on scene_0 (10 credits)
    if use_veo_hook:
        flow_credits_used += _maybe_splice_veo_hook(
            mp4_path=mp4_path,
            mix_wav_path=mix_wav_path,
            scenes=active_scenes,
            sketch_preset=norm_preset,
            aspect_ratio=norm_aspect,
            width=width,
            height=height,
            fps=out_fps,
            work_dir=work_dir,
        )

    # 8. Convert WebP poster to JPG thumbnail
    if webp_path.exists():
        with Image.open(webp_path) as poster_im:
            poster_im.convert("RGB").save(thumbnail_path, format="JPEG", quality=92)
    elif not thumbnail_path.exists():
        Image.new("RGB", (width, height), (247, 242, 230)).save(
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

    return SketchbookRenderResult(
        output_path=mp4_path,
        thumbnail_path=thumbnail_path,
        srt_path=srt_path if srt_path.exists() else None,
        html_path=html_path,
        width=probed_w,
        height=probed_h,
        duration_s=probed_dur,
        voice_mean_db=voice_mean_db,
        readcheck_passed=readcheck_passed,
        illustration_sources=illustration_sources,
        flow_credits_used=flow_credits_used,
    )
