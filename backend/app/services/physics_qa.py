"""Physics simulation & rendered MP4 quality assurance (6-gate verification)."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from app.core import ffmpeg as ff
from app.core.config import get_settings

_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


@dataclass
class PhysicsSimStats:
    """Simulation-level integrity metrics collected during a physics run."""

    total_spawned: int
    in_bins: int
    active: int
    exited_trapdoor: int
    max_overlap_ratio: float
    stuck_count: int
    collision_count: int
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class PhysicsQAReport:
    """Result of the 6-metric physics & rendered MP4 QA check."""

    passed: bool
    checks: dict[str, bool]
    metrics: dict[str, Any]
    failures: list[str] = field(default_factory=list)


def _resolve_ffmpeg_bin() -> str:
    try:
        return str(get_settings().resolve_ffmpeg())
    except Exception:
        return "ffmpeg"


def _measure_audio_lufs_and_peak(video_path: Path) -> tuple[float | None, float | None]:
    """Measure integrated LUFS and true peak (dBTP) via FFmpeg loudnorm JSON output."""
    proc = subprocess.run(
        [
            _resolve_ffmpeg_bin(),
            "-i",
            str(video_path),
            "-vn",
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    match = _LOUDNORM_JSON_RE.search(proc.stderr)
    if not match:
        return None, None
    data = json.loads(match.group(0))
    try:
        lufs = float(data["input_i"])
        tp = float(data["input_tp"])
    except (KeyError, TypeError, ValueError):
        return None, None
    return lufs, tp


def _measure_window_min_mad(video_path: Path, width: int, height: int) -> float:
    """Stream-decode 2 fps frames and return the minimum pixel MAD across every 1.0s window."""
    if width <= 0 or height <= 0:
        return 0.0
    sample_fps = 2
    frame_bytes = width * height * 3
    proc = subprocess.Popen(
        [
            _resolve_ffmpeg_bin(),
            "-i",
            str(video_path),
            "-vf",
            f"fps={sample_fps}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.stdout is None:
        return 0.0

    frames_in_window: list[np.ndarray] = []
    window_mads: list[float] = []
    prev_frame: np.ndarray | None = None

    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = np.frombuffer(buf, dtype=np.uint8).reshape((height, width, 3))
            if prev_frame is not None:
                mad = float(np.mean(np.abs(frame.astype(np.int16) - prev_frame.astype(np.int16))))
                frames_in_window.append(mad)
                if len(frames_in_window) >= sample_fps:
                    window_mads.append(max(frames_in_window))
                    frames_in_window.clear()
            prev_frame = frame
    finally:
        proc.stdout.close()
        proc.wait(timeout=60)

    if frames_in_window:
        window_mads.append(max(frames_in_window))

    return min(window_mads) if window_mads else 0.0


def run_physics_qa(
    video_path: str | Path,
    sim_stats: PhysicsSimStats,
    expected_width: int = 1080,
    expected_height: int = 1920,
    expected_fps: int = 60,
) -> PhysicsQAReport:
    """Validate 6 physics & rendered video QA metrics against strict production thresholds."""
    path = Path(video_path)
    failures: list[str] = []

    # 1. ball_conservation
    accounted = sim_stats.in_bins + sim_stats.active + sim_stats.exited_trapdoor
    ball_ok = sim_stats.total_spawned > 0 and accounted == sim_stats.total_spawned
    if not ball_ok:
        failures.append(
            f"ball_conservation: accounted={accounted} != total_spawned={sim_stats.total_spawned}"
        )

    # 2. no_interpenetration
    overlap_ok = sim_stats.max_overlap_ratio <= 0.18
    if not overlap_ok:
        failures.append(
            f"no_interpenetration: max_overlap_ratio={sim_stats.max_overlap_ratio:.3f} > 0.18"
        )

    # 3. no_stuck_bodies
    stuck_ok = sim_stats.stuck_count == 0
    if not stuck_ok:
        failures.append(f"no_stuck_bodies: stuck_count={sim_stats.stuck_count} != 0")

    # 6. native_resolution_fps (probe first so we know dimensions for MAD decoding)
    info: ff.MediaInfo | None = None
    if path.exists() and path.is_file():
        try:
            info = ff.probe(path)
        except (ff.FFmpegError, OSError) as exc:
            failures.append(f"native_resolution_fps: ffprobe error: {exc}")
    else:
        failures.append(f"native_resolution_fps: file missing: {path}")

    res_fps_ok = False
    if info is not None:
        res_fps_ok = (
            info.width == expected_width
            and info.height == expected_height
            and abs(info.fps - float(expected_fps)) <= 0.5
        )
        if not res_fps_ok:
            failures.append(
                f"native_resolution_fps: got {info.width}x{info.height}@{info.fps:.2f}fps, "
                f"expected {expected_width}x{expected_height}@{expected_fps}fps"
            )

    # 4. no_frozen_screen
    min_mad = 0.0
    frozen_ok = False
    if info is not None and info.width > 0 and info.height > 0:
        min_mad = _measure_window_min_mad(path, info.width, info.height)
        frozen_ok = min_mad >= 0.15
        if not frozen_ok:
            failures.append(f"no_frozen_screen: min_window_mad={min_mad:.4f} < 0.15")
    else:
        failures.append("no_frozen_screen: cannot decode video frames")

    # 5. audio_lufs_and_peak
    lufs: float | None = None
    tp: float | None = None
    audio_ok = False
    if info is not None and info.has_audio:
        lufs, tp = _measure_audio_lufs_and_peak(path)
        if lufs is not None and tp is not None:
            audio_ok = (-15.0 <= lufs <= -13.0) and (tp <= -0.5)
            if not audio_ok:
                failures.append(
                    f"audio_lufs_and_peak: lufs={lufs:.2f} (expect [-15,-13]), "
                    f"true_peak={tp:.2f} dBTP (expect <= -0.5)"
                )
        else:
            failures.append("audio_lufs_and_peak: could not parse loudnorm metrics")
    else:
        failures.append("audio_lufs_and_peak: missing audio stream")

    checks = {
        "ball_conservation": ball_ok,
        "no_interpenetration": overlap_ok,
        "no_stuck_bodies": stuck_ok,
        "no_frozen_screen": frozen_ok,
        "audio_lufs_and_peak": audio_ok,
        "native_resolution_fps": res_fps_ok,
    }
    metrics = {
        "accounted_balls": accounted,
        "total_spawned": sim_stats.total_spawned,
        "max_overlap_ratio": sim_stats.max_overlap_ratio,
        "stuck_count": sim_stats.stuck_count,
        "min_window_mad": round(min_mad, 4),
        "lufs": lufs,
        "true_peak_dbtp": tp,
        "width": info.width if info else 0,
        "height": info.height if info else 0,
        "fps": info.fps if info else 0.0,
    }
    return PhysicsQAReport(
        passed=all(checks.values()),
        checks=checks,
        metrics=metrics,
        failures=failures,
    )
