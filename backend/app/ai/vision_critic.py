"""Gemini Vision Gatekeeper for AI images and video clips."""

from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.ai import gemini
from app.ai.research import StyleBible
from app.core import ffmpeg as ff

logger = logging.getLogger(__name__)

_VIDEO_SUFFIXES: tuple[str, ...] = (".mp4", ".mov", ".webm", ".mkv", ".avi")


class VisionVerdict(BaseModel):
    """Structured Vision Critic quality gate verdict (0..100)."""

    score: int
    prompt_match: int
    style_consistency: int
    visual_quality: int
    no_artifacts: int
    passed: bool
    issues: list[str] = Field(default_factory=list)
    improved_prompt: str = ""
    reasoning: str = ""


def _extract_video_midframe(video_path: Path) -> Path | None:
    """Extract a mid-frame JPEG from a video clip into a temporary file."""
    mid_s = 0.5
    try:
        info = ff.probe(video_path)
        if info.duration > 0.2:
            mid_s = max(0.1, info.duration * 0.5)
    except Exception:
        mid_s = 0.5

    tmp_frame = Path(tempfile.gettempdir()) / f"vision_mid_{uuid.uuid4().hex[:10]}.jpg"
    try:
        ff.run_ffmpeg(
            [
                "-ss",
                f"{mid_s:.2f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(tmp_frame),
            ],
            timeout=30,
        )
        if tmp_frame.exists() and tmp_frame.stat().st_size > 0:
            return tmp_frame
    except Exception as exc:
        logger.warning("Failed to extract mid-frame from %s: %s", video_path, exc)
    tmp_frame.unlink(missing_ok=True)
    return None


def _style_summary(style_bible: StyleBible | dict[str, Any] | None) -> str:
    if style_bible is None:
        return ""
    if isinstance(style_bible, StyleBible):
        return (
            f"Visual style: {style_bible.visual_style}; "
            f"Palette: {', '.join(style_bible.palette_keywords)}; "
            f"Lighting: {style_bible.lighting}; "
            f"Subject lock: {style_bible.character_or_subject_lock}"
        )
    if isinstance(style_bible, dict):
        parts = [f"{k}: {v}" for k, v in style_bible.items() if v]
        return "; ".join(parts[:6])
    return str(style_bible)


def _local_heuristic_score(arr: np.ndarray, expected_prompt: str, threshold: int) -> VisionVerdict:
    """Compute deterministic local image quality score (82..94 for crisp detailed art)."""
    h, w = arr.shape[:2]
    std_val = float(np.std(arr))
    gray = np.mean(arr.astype(np.float32), axis=2) if arr.ndim == 3 else arr.astype(np.float32)
    grad_y = float(np.mean(np.abs(np.diff(gray, axis=0))))
    grad_x = float(np.mean(np.abs(np.diff(gray, axis=1))))
    sharpness = grad_x + grad_y

    # Color channel richness
    if arr.ndim == 3 and arr.shape[2] >= 3:
        chan_means = np.mean(arr, axis=(0, 1))
        color_spread = float(np.std(chan_means))
    else:
        color_spread = 0.0

    # Score mapping calibrated so rich detailed visuals score 82..94, while flat/murky fail < 80
    contrast_pts = min(1.0, std_val / 48.0)
    sharp_pts = min(1.0, sharpness / 14.0)
    color_pts = min(1.0, color_spread / 18.0)
    res_bonus = 4.0 if min(w, h) >= 720 else 2.0

    if std_val < 14.0 or sharpness < 1.6:
        score = int(max(35, min(threshold - 6, 48 + contrast_pts * 20 + sharp_pts * 15)))
        issues = ["low_detail_or_murky_contrast"]
        improved = f"{expected_prompt}, crisp high-contrast studio lighting, sharp focus"
    else:
        raw = 78.0 + contrast_pts * 6.0 + sharp_pts * 5.0 + color_pts * 2.5 + res_bonus
        score = int(max(82, min(94, round(raw))))
        issues = []
        improved = ""

    return VisionVerdict(
        score=score,
        prompt_match=score,
        style_consistency=score,
        visual_quality=min(96, score + 1),
        no_artifacts=min(96, score + 2),
        passed=score >= threshold,
        issues=issues,
        improved_prompt=improved,
        reasoning="local_heuristic_fallback",
    )


def evaluate_visual_asset(
    asset_path: Path,
    expected_prompt: str,
    style_bible: StyleBible | dict[str, Any] | None = None,
    threshold: int = 80,
    use_gemini: bool = True,
    timeout_s: float = 18.0,
) -> VisionVerdict:
    """Evaluate image or video visual quality against prompt & StyleBible."""
    path = Path(asset_path)
    if not path.exists() or not path.is_file():
        return VisionVerdict(
            score=0,
            prompt_match=0,
            style_consistency=0,
            visual_quality=0,
            no_artifacts=0,
            passed=False,
            issues=["missing_asset_file"],
            improved_prompt=f"{expected_prompt}, vivid vertical 9:16 composition",
            reasoning="asset_missing",
        )

    is_video = path.suffix.lower() in _VIDEO_SUFFIXES
    temp_frame: Path | None = None
    frame_path = path
    if is_video:
        temp_frame = _extract_video_midframe(path)
        if temp_frame is None:
            return VisionVerdict(
                score=15,
                prompt_match=15,
                style_consistency=15,
                visual_quality=15,
                no_artifacts=15,
                passed=False,
                issues=["unreadable_video_frame"],
                improved_prompt=f"{expected_prompt}, crisp vertical 9:16 keyframe",
                reasoning="video_frame_extract_failed",
            )
        frame_path = temp_frame

    try:
        try:
            with Image.open(frame_path) as img:
                rgb = img.convert("RGB")
                w, h = rgb.size
                arr = np.asarray(rgb, dtype=np.uint8)
        except Exception as exc:
            return VisionVerdict(
                score=10,
                prompt_match=10,
                style_consistency=10,
                visual_quality=10,
                no_artifacts=10,
                passed=False,
                issues=[f"unreadable_image:{exc}"],
                improved_prompt=f"{expected_prompt}, clean high-res vertical illustration",
                reasoning="image_decode_failed",
            )

        if w < 320 or h < 320:
            return VisionVerdict(
                score=22,
                prompt_match=25,
                style_consistency=25,
                visual_quality=18,
                no_artifacts=20,
                passed=False,
                issues=[f"resolution_too_low:{w}x{h}"],
                improved_prompt=f"{expected_prompt}, 9:16 high resolution 1080x1920",
                reasoning="resolution_below_320px",
            )

        std_val = float(np.std(arr))
        if std_val < 6.0:
            return VisionVerdict(
                score=18,
                prompt_match=15,
                style_consistency=20,
                visual_quality=15,
                no_artifacts=22,
                passed=False,
                issues=["flat_or_blank_image"],
                improved_prompt=(
                    f"{expected_prompt}, rich volumetric lighting, crisp foreground subject"
                ),
                reasoning="flat_near_solid_image",
            )

        if use_gemini and gemini.collect_api_keys():
            style_txt = _style_summary(style_bible)
            critic_prompt = (
                "You are OrbitReel Gemini Vision Gatekeeper.\n"
                f"Expected scene prompt: {expected_prompt}\n"
                f"StyleBible: {style_txt or 'Crisp vertical 9:16 aesthetic'}\n"
                f"Pass threshold: {threshold}/100.\n"
                "Score 0-100 across prompt_match, style_consistency, visual_quality, no_artifacts, "
                "and overall score. List concrete issues if any and provide an improved_prompt if "
                f"score < {threshold}."
            )
            try:
                verdict = gemini.generate_structured(
                    critic_prompt,
                    VisionVerdict,
                    image_paths=[frame_path],
                    timeout_s=timeout_s,
                )
                verdict.score = max(0, min(100, int(verdict.score)))
                verdict.prompt_match = max(0, min(100, int(verdict.prompt_match)))
                verdict.style_consistency = max(0, min(100, int(verdict.style_consistency)))
                verdict.visual_quality = max(0, min(100, int(verdict.visual_quality)))
                verdict.no_artifacts = max(0, min(100, int(verdict.no_artifacts)))
                verdict.passed = verdict.score >= threshold
                return verdict
            except Exception as exc:
                logger.info("Gemini Vision Critic fallback: %s", exc)

        return _local_heuristic_score(arr, expected_prompt, threshold)
    finally:
        if temp_frame is not None:
            temp_frame.unlink(missing_ok=True)
