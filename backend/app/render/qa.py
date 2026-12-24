"""Kiểm tra chất lượng kỹ thuật (QA) cho video đã render bằng ffprobe & volumedetect."""

import logging
import re
from pathlib import Path
from typing import Any

from app.core import ffmpeg as ff

logger = logging.getLogger(__name__)

_MEAN_VOLUME_RE = re.compile(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
_MAX_VOLUME_RE = re.compile(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")


def _scene_field(scene: Any, name: str) -> Any:
    if isinstance(scene, dict):
        return scene.get(name)
    return getattr(scene, name, None)


def _detect_volume(video_path: Path) -> tuple[float | None, float | None]:
    """Chạy ffmpeg -af volumedetect để đo mean_volume và max_volume (dB)."""
    stderr = ff.run_ffmpeg(
        [
            "-i",
            str(video_path),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        timeout=120,
    )
    mean_match = _MEAN_VOLUME_RE.search(stderr)
    max_match = _MAX_VOLUME_RE.search(stderr)
    mean_vol = float(mean_match.group(1)) if mean_match else None
    max_vol = float(max_match.group(1)) if max_match else None
    return mean_vol, max_vol


def run_video_qa(
    video_path: Path,
    scenes: list[Any],
    expected_w: int,
    expected_h: int,
    expected_duration_s: float,
) -> dict[str, Any]:
    """
    Kiểm tra file video xuất xưởng:
    kích thước, độ phân giải, fps, thời lượng, âm thanh, bản quyền.
    """
    video_path = Path(video_path)
    checks: list[dict[str, Any]] = []

    exists = video_path.exists() and video_path.is_file()
    size_bytes = video_path.stat().st_size if exists else 0
    checks.append(
        {
            "name": "file_size",
            "passed": exists and size_bytes > 50_000,
            "detail": f"{size_bytes} bytes" if exists else "File không tồn tại",
        }
    )

    info: ff.MediaInfo | None = None
    probe_error = ""
    if exists:
        try:
            info = ff.probe(video_path)
        except (ff.FFmpegError, OSError) as exc:
            probe_error = str(exc)

    if info is not None:
        checks.append(
            {
                "name": "resolution",
                "passed": info.width == expected_w and info.height == expected_h,
                "detail": f"{info.width}x{info.height} (kỳ vọng {expected_w}x{expected_h})",
            }
        )
        checks.append(
            {
                "name": "fps",
                "passed": info.fps > 0,
                "detail": f"{info.fps:.2f} fps",
            }
        )
        dur_diff = abs(info.duration - expected_duration_s)
        checks.append(
            {
                "name": "duration",
                "passed": dur_diff <= 3.0 and info.duration > 0.5,
                "detail": f"{info.duration:.2f}s (kỳ vọng {expected_duration_s:.2f}s ±3.0s)",
            }
        )
        checks.append(
            {
                "name": "audio_stream",
                "passed": info.has_audio,
                "detail": "Có audio stream" if info.has_audio else "Thiếu audio stream",
            }
        )
    else:
        reason = probe_error or "Không đọc được metadata ffprobe"
        for name in ("resolution", "fps", "duration", "audio_stream"):
            checks.append({"name": name, "passed": False, "detail": reason})

    mean_vol: float | None = None
    max_vol: float | None = None
    if info is not None and info.has_audio:
        try:
            mean_vol, max_vol = _detect_volume(video_path)
            vol_ok = mean_vol is not None and mean_vol > -45.0
            vol_detail = (
                f"mean={mean_vol:.1f} dB, max={max_vol:.1f} dB"
                if mean_vol is not None and max_vol is not None
                else "Không đo được volumedetect"
            )
            checks.append({"name": "audio_volume", "passed": vol_ok, "detail": vol_detail})
        except (ff.FFmpegError, OSError) as exc:
            checks.append({"name": "audio_volume", "passed": False, "detail": str(exc)})
    else:
        checks.append(
            {
                "name": "audio_volume",
                "passed": False,
                "detail": "Không có audio để đo âm lượng",
            }
        )

    missing_license = [
        idx
        for idx, s in enumerate(scenes)
        if not _scene_field(s, "asset_source") or not _scene_field(s, "asset_license")
    ]
    checks.append(
        {
            "name": "scene_licenses",
            "passed": len(scenes) > 0 and len(missing_license) == 0,
            "detail": (
                f"{len(scenes)}/{len(scenes)} cảnh có nguồn & bản quyền"
                if scenes and not missing_license
                else f"Thiếu asset_source/asset_license ở cảnh: {missing_license or 'rỗng'}"
            ),
        }
    )

    passed_count = sum(1 for c in checks if c["passed"])
    score = int(round(100 * passed_count / len(checks))) if checks else 0
    passed = all(c["passed"] for c in checks)

    return {
        "passed": passed,
        "score": score,
        "checks": checks,
        "metadata": {
            "size_bytes": size_bytes,
            "width": info.width if info else 0,
            "height": info.height if info else 0,
            "fps": round(info.fps, 2) if info else 0.0,
            "duration_s": round(info.duration, 2) if info else 0.0,
            "mean_volume_db": mean_vol,
            "max_volume_db": max_vol,
        },
    }
