"""Bridge between the backend render pipeline and engines/explainer-video."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.paths import EXPLAINER_ENGINE_DIR
from app.render.explainer_5w1h_scene import generate_5w1h_scene_html

logger = logging.getLogger(__name__)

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


def _extract_narration_text(brief_dict: dict[str, Any]) -> str:
    """Collect spoken English narration text from curiosity_question, script_beats, and payoff."""
    parts: list[str] = []
    question = str(brief_dict.get("curiosity_question") or "").strip()
    if question:
        parts.append(question)
    for beat in brief_dict.get("script_beats") or []:
        if isinstance(beat, dict):
            text = str(
                beat.get("narration")
                or beat.get("text")
                or beat.get("line")
                or beat.get("caption")
                or ""
            ).strip()
        else:
            text = str(beat or "").strip()
        if text:
            parts.append(text)
    payoff = str(
        brief_dict.get("payoff")
        or brief_dict.get("reveal")
        or brief_dict.get("answer")
        or ""
    ).strip()
    if payoff:
        parts.append(payoff)
    return " ".join(parts).strip()


def _write_ambient_bed_wav(
    out_wav: Path, duration_s: float, *, rhythmic_pulse: bool = False
) -> Path:
    """Synthesize a deterministic non-silent ambient drone (plus optional pulse) WAV."""
    sample_rate = 44100
    dur = max(1.0, float(duration_s) if duration_s > 0 else 6.0)
    total_samples = int(round(dur * sample_rate))
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    two_pi = 2.0 * math.pi
    buf = bytearray(total_samples * 2)
    for idx in range(total_samples):
        t = idx / sample_rate
        # Warm harmonic pad (110 Hz + 164.81 Hz + 220 Hz)
        pad = (
            0.45 * math.sin(two_pi * 110.0 * t)
            + 0.30 * math.sin(two_pi * 164.81 * t)
            + 0.20 * math.sin(two_pi * 220.0 * t)
        )
        env = 0.85 + 0.15 * math.sin(two_pi * 0.25 * t)
        sample = pad * env * 0.22
        if rhythmic_pulse:
            beat_phase = (t * 2.0) % 1.0
            pulse_env = math.exp(-beat_phase * 14.0)
            sample += 0.14 * pulse_env * math.sin(two_pi * 440.0 * t)
        val = max(-32767, min(32767, int(round(sample * 32767.0))))
        struct.pack_into("<h", buf, idx * 2, val)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_wav


def _synthesize_narration_wav(narration_text: str, out_wav: Path) -> Path | None:
    """Synthesize spoken English narration via OR-08 voice_verified; return None if offline."""
    if not narration_text.strip():
        return None
    try:
        from app.render.voice_verified import synthesize_verified_voiceover

        result = synthesize_verified_voiceover(
            text=narration_text,
            language="en",
            out_wav=out_wav,
            out_json=out_wav.with_suffix(".json"),
            out_srt=out_wav.with_suffix(".srt"),
            rate="+6%",
        )
        return result.wav_path if result.wav_path.is_file() else None
    except Exception as exc:
        logger.warning(
            "OR-08 narration synthesis unavailable, falling back to ambient bed: %s", exc
        )
        return None


def _ensure_audio_track(
    raw_mp4: Path,
    brief_dict: dict[str, Any],
    out_wav: Path,
) -> Path:
    """Ensure ``raw_mp4`` has an audio stream before 2-pass loudnorm.

    If ``raw_mp4`` lacks an audio stream (checked via ffprobe), synthesizes spoken English
    narration when ``script_beats`` narration is present (falling back to a rhythmic
    ambient bed when offline/in unit tests) mixed with a -22 dB ambient bed, and muxes
    it into a new MP4 returned for loudnorm.
    """
    try:
        info = ff.probe(raw_mp4)
    except (ff.FFmpegError, OSError, json.JSONDecodeError, ValueError) as exc:
        raise ExplainerRenderError(f"ffprobe failed on raw MP4 {raw_mp4}: {exc}") from exc

    if info.has_audio:
        return raw_mp4

    out_wav = Path(out_wav)
    duration_s = info.duration if info.duration > 0 else 10.0
    narration_text = _extract_narration_text(brief_dict)
    has_beats = bool(brief_dict.get("script_beats") or brief_dict.get("curiosity_question"))

    narration_wav: Path | None = None
    if has_beats and narration_text:
        narration_wav = _synthesize_narration_wav(
            narration_text, out_wav.with_suffix(".narration.wav")
        )

    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    if narration_wav is not None and narration_wav.is_file():
        bed_wav = _write_ambient_bed_wav(
            out_wav.with_suffix(".bed.wav"), duration_s, rhythmic_pulse=False
        )
        _run_checked(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(narration_wav),
                "-i",
                str(bed_wav),
                "-filter_complex",
                "[1:a]volume=-22dB[bed];[0:a][bed]amix=inputs=2:duration=longest:dropout_transition=2[aout]",
                "-map",
                "[aout]",
                "-ar",
                "44100",
                "-ac",
                "1",
                str(out_wav),
            ],
            label="ffmpeg mix narration and ambient bed",
            timeout=120,
        )
        for tmp in (narration_wav, bed_wav):
            if tmp.exists():
                tmp.unlink()
    else:
        _write_ambient_bed_wav(out_wav, duration_s, rhythmic_pulse=has_beats)

    muxed_mp4 = raw_mp4.with_suffix(".muxed.mp4")
    _run_checked(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(raw_mp4),
            "-i",
            str(out_wav),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(muxed_mp4),
        ],
        label="ffmpeg mux audio track",
        timeout=180,
    )
    return muxed_mp4


def render_explainer_brief(
    brief_dict: dict[str, Any],
    *,
    out_dir: Path,
    aspect: str = "9:16",
    run_readcheck: bool = True,
) -> ExplainerRenderResult:
    """Validate, readcheck, render, attach audio, loudnorm (-14 LUFS), probe, and hash."""
    _validate_aspect(aspect)
    is_custom_5w1h = bool(brief_dict.get("script_beats") or brief_dict.get("curiosity_question"))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    brief_json_path = out_dir / "brief.json"
    brief_json_path.write_text(
        json.dumps(brief_dict, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    readcheck_passed = False
    if is_custom_5w1h:
        style_id = str(brief_dict.get("style_id") or "explainer-5w1h").strip() or "explainer-5w1h"
        html_path, _ = generate_5w1h_scene_html(
            brief_dict,
            out_dir / f"{style_id}.html",
            aspect=aspect,
        )
        raw_mp4 = out_dir / f"{style_id}.raw.mp4"
        final_mp4 = out_dir / f"{style_id}.mp4"
        render_cmd = [
            "node",
            str(_RENDER_SCRIPT),
            str(html_path),
            "--aspect",
            aspect,
            "--out",
            str(raw_mp4),
        ]
    else:
        style_id = str(brief_dict.get("style_id") or "").strip()
        available_styles = list_explainer_styles()
        if not style_id or style_id not in available_styles:
            raise ExplainerRenderError(f"Unknown explainer style: {style_id!r}")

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

    audio_wav = out_dir / f"{style_id}.audio.wav"
    raw_with_audio = _ensure_audio_track(raw_mp4, brief_dict, audio_wav)

    lufs, true_peak_db = _normalize_audio_two_pass(raw_with_audio, final_mp4)
    for tmp_file in (raw_mp4, raw_with_audio, audio_wav):
        if tmp_file.exists() and tmp_file != final_mp4:
            tmp_file.unlink()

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
