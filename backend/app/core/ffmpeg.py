"""Gọi ffmpeg/ffprobe và đọc metadata video."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

REQUIRED_ENCODERS = ("libx264", "aac")
REQUIRED_FILTERS = ("overlay", "subtitles", "loudnorm", "sidechaincompress", "scale", "crop")
STUDIO_FILTERS = ("xfade", "zoompan", "adelay", "volumedetect")

# Dòng danh sách có dạng "<cột cờ><tên><chữ ký>". Tên encoder/filter luôn viết thường,
# còn cột cờ chỉ chứa chữ hoa, dấu chấm và khoảng trắng - nên ăn tham lam cột cờ là đủ an toàn.
_FILTER_LINE = re.compile(r"^[\sTSC.]+([a-z][a-z0-9_-]*)\s+\S*->\S*")
_ENCODER_LINE = re.compile(r"^[\sVASFXBD.]+([a-z][a-z0-9_-]*)\s+\S")


class FFmpegError(RuntimeError):
    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


@dataclass
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise FFmpegError(f"{cmd[0]} thoát với mã {proc.returncode}", proc.stderr)
    return proc


def ffmpeg_version() -> str:
    out = _run([str(get_settings().resolve_ffmpeg()), "-version"], timeout=60).stdout
    return out.splitlines()[0] if out else ""


def available_encoders() -> set[str]:
    args = [str(get_settings().resolve_ffmpeg()), "-hide_banner", "-encoders"]
    out = _run(args, timeout=60).stdout
    return {m.group(1) for line in out.splitlines() if (m := _ENCODER_LINE.match(line))}


def available_filters() -> set[str]:
    args = [str(get_settings().resolve_ffmpeg()), "-hide_banner", "-filters"]
    out = _run(args, timeout=60).stdout
    return {m.group(1) for line in out.splitlines() if (m := _FILTER_LINE.match(line))}


def probe(path: Path) -> MediaInfo:
    settings = get_settings()
    proc = _run(
        [
            str(settings.resolve_ffprobe()),
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        timeout=120,
    )
    data = json.loads(proc.stdout)

    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if video is None:
        raise FFmpegError(f"Không tìm thấy luồng video trong {path}")

    fps = 0.0
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    num, _, den = rate.partition("/")
    if den and float(den) > 0:
        fps = float(num) / float(den)

    return MediaInfo(
        path=path,
        duration=float(data.get("format", {}).get("duration", 0.0)),
        width=int(video.get("width", 0)),
        height=int(video.get("height", 0)),
        fps=fps,
        has_audio=audio is not None,
    )


def audio_duration(path: Path) -> float:
    """Thời lượng file âm thanh; mutagen không đọc được .wav nên cần ffprobe."""
    proc = _run(
        [
            str(get_settings().resolve_ffprobe()),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        timeout=60,
    )
    return float(proc.stdout.strip() or 0.0)


def run_ffmpeg(args: list[str], timeout: int = 1800) -> str:
    settings = get_settings()
    cmd = [str(settings.resolve_ffmpeg()), "-hide_banner", "-y", *args]
    return _run(cmd, timeout=timeout).stderr
