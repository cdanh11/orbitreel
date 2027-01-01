"""Bridge between the backend render pipeline and engines/explainer-video."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.paths import EXPLAINER_ENGINE_DIR

_STYLES_DIR = EXPLAINER_ENGINE_DIR / "styles"
_RENDER_SCRIPT = EXPLAINER_ENGINE_DIR / "core" / "render" / "render-video.mjs"
_READCHECK_SCRIPT = EXPLAINER_ENGINE_DIR / "core" / "render" / "readcheck.mjs"
_VALID_ASPECTS = ("16:9", "9:16")
_LOUDNORM_JSON_RE = re.compile(r'\{[^{}]*"input_i"[^{}]*\}', re.DOTALL)


class ExplainerRenderError(RuntimeError):
    """Raised when explainer-video validation, rendering, QA, or loudnorm fails."""


class ExplainerRenderResult(BaseModel):
    """Result metadata for a rendered explainer-video MP4."""

    style_id: str
    video_path: Path
    duration_s: float
    width: int
    height: int
    fps: float
    lufs: float
    true_peak_db: float
    readcheck_passed: bool
    content_sha256: str


def list_explainer_styles() -> list[str]:
    """Return sorted style slugs available under engines/explainer-video/styles/."""
    if not _STYLES_DIR.is_dir():
        raise ExplainerRenderError(f"Explainer styles directory not found: {_STYLES_DIR}")
    styles = [
        entry.name
        for entry in _STYLES_DIR.iterdir()
        if entry.is_dir() and (entry / "demo" / "index.html").is_file()
    ]
    return sorted(styles)


def _validate_aspect(aspect: str) -> str:
    if aspect not in _VALID_ASPECTS:
        raise ExplainerRenderError(
            f"Unsupported aspect ratio {aspect!r}; expected one of {_VALID_ASPECTS}"
        )
    return aspect


def build_render_command(
    style_id: str,
    out_path: Path,
    *,
    aspect: str = "9:16",
    brief_json_path: Path | None = None,
) -> list[str]:
    """Build the exact CLI command for engines/explainer-video/core/render/render-video.mjs.

    Note: ``brief_json_path`` is accepted for pipeline compatibility; ``render-video.mjs``
    does not take a ``--brief`` CLI flag, so only its documented flags are emitted.
    """
    _validate_aspect(aspect)
    _ = brief_json_path
    return [
        "node",
        str(_RENDER_SCRIPT),
        style_id,
        "--aspect",
        aspect,
        "--out",
        str(out_path),
    ]


def _resolve_chrome_path() -> str | None:
    """Locate local Chrome/Chromium executable for explainer-video Playwright."""
    existing = os.environ.get("CHROME_PATH")
    if existing and Path(existing).is_file():
        return existing
    for base_env in (os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), r"D:\DevCache\ms-playwright"):
        if not base_env:
            continue
        root = Path(base_env)
        if not root.is_dir():
            continue
        for pat in (
            "chromium_headless_shell-*/chrome-headless-shell-win64/chrome-headless-shell.exe",
            "chromium-*/chrome-win64/chrome.exe",
        ):
            hits = sorted(root.glob(pat), reverse=True)
            if hits:
                return str(hits[0])
    return None


def _run_checked(cmd: list[str], *, label: str, cwd: Path | None = None, timeout: int = 600) -> str:
    """Execute a subprocess and raise ExplainerRenderError on any non-zero exit."""
    env = os.environ.copy()
    chrome = _resolve_chrome_path()
    if chrome and "CHROME_PATH" not in env:
        env["CHROME_PATH"] = chrome
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ExplainerRenderError(f"{label} failed to execute: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise ExplainerRenderError(f"{label} exited with code {proc.returncode}: {detail}")
    return proc.stderr or proc.stdout or ""


def _parse_loudnorm_json(text: str, *, label: str) -> dict[str, Any]:
    match = _LOUDNORM_JSON_RE.search(text)
    if not match:
        raise ExplainerRenderError(f"{label} did not emit loudnorm JSON metrics")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ExplainerRenderError(f"{label} emitted invalid loudnorm JSON: {exc}") from exc


def _normalize_audio_two_pass(raw_mp4: Path, final_mp4: Path) -> tuple[float, float]:
    """Normalize audio to -14.0 +/- 1.0 LUFS via 2-pass FFmpeg loudnorm."""
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())

    pass1_stderr = _run_checked(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(raw_mp4),
            "-vn",
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        label="ffmpeg loudnorm pass 1",
        timeout=300,
    )
    stats = _parse_loudnorm_json(pass1_stderr, label="ffmpeg loudnorm pass 1")
    input_i = str(stats.get("input_i", "-inf"))
    input_tp = str(stats.get("input_tp", "-inf"))
    if "-inf" in input_i or "-inf" in input_tp:
        raise ExplainerRenderError(
            f"Cannot normalize silent/unmeasurable audio (input_i={input_i}, input_tp={input_tp})"
        )

    af_pass2 = (
        "loudnorm=I=-14:TP=-1.5:LRA=11:linear=true"
        f":measured_I={stats['input_i']}"
        f":measured_TP={stats['input_tp']}"
        f":measured_LRA={stats['input_lra']}"
        f":measured_thresh={stats['input_thresh']}"
        f":offset={stats['target_offset']}"
        ":print_format=json"
    )
    pass2_stderr = _run_checked(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(raw_mp4),
            "-c:v",
            "copy",
            "-af",
            af_pass2,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ],
        label="ffmpeg loudnorm pass 2",
        timeout=300,
    )
    if not final_mp4.is_file():
        raise ExplainerRenderError(f"Normalized output MP4 was not created: {final_mp4}")

    pass2_stats = _parse_loudnorm_json(pass2_stderr, label="ffmpeg loudnorm pass 2")
    try:
        lufs = float(pass2_stats["output_i"])
        true_peak_db = float(pass2_stats["output_tp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ExplainerRenderError(f"Missing output LUFS/TP in loudnorm pass 2: {exc}") from exc

    if not (-15.0 <= lufs <= -13.0):
        raise ExplainerRenderError(
            f"Normalized loudness {lufs:.2f} LUFS is outside -14.0 +/- 1.0 LUFS"
        )
    return lufs, true_peak_db


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_explainer_brief(
    brief_dict: dict[str, Any],
    *,
    out_dir: Path,
    aspect: str = "9:16",
    run_readcheck: bool = True,
) -> ExplainerRenderResult:
    """Validate, readcheck, render, loudnorm (-14 LUFS), probe, and hash an explainer brief."""
    style_id = str(brief_dict.get("style_id") or "").strip()
    available_styles = list_explainer_styles()
    if not style_id or style_id not in available_styles:
        raise ExplainerRenderError(f"Unknown explainer style: {style_id!r}")

    _validate_aspect(aspect)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    brief_json_path = out_dir / "brief.json"
    brief_json_path.write_text(
        json.dumps(brief_dict, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    readcheck_passed = False
    if run_readcheck:
        _run_checked(
            ["node", str(_READCHECK_SCRIPT), style_id, "--aspect", aspect],
            label="explainer readcheck",
            cwd=EXPLAINER_ENGINE_DIR,
            timeout=300,
        )
        readcheck_passed = True

    raw_mp4 = out_dir / f"{style_id}.raw.mp4"
    final_mp4 = out_dir / f"{style_id}.mp4"
    render_cmd = build_render_command(
        style_id,
        raw_mp4,
        aspect=aspect,
        brief_json_path=brief_json_path,
    )
    _run_checked(
        render_cmd,
        label="explainer render-video",
        cwd=EXPLAINER_ENGINE_DIR,
        timeout=600,
    )
    if not raw_mp4.is_file():
        raise ExplainerRenderError(f"render-video.mjs did not produce output MP4: {raw_mp4}")

    lufs, true_peak_db = _normalize_audio_two_pass(raw_mp4, final_mp4)
    if raw_mp4.exists() and raw_mp4 != final_mp4:
        raw_mp4.unlink()

    try:
        info = ff.probe(final_mp4)
    except (ff.FFmpegError, OSError, json.JSONDecodeError, ValueError) as exc:
        raise ExplainerRenderError(f"ffprobe failed on {final_mp4}: {exc}") from exc

    return ExplainerRenderResult(
        style_id=style_id,
        video_path=final_mp4,
        duration_s=info.duration,
        width=info.width,
        height=info.height,
        fps=info.fps,
        lufs=lufs,
        true_peak_db=true_peak_db,
        readcheck_passed=readcheck_passed,
        content_sha256=_sha256_file(final_mp4),
    )
