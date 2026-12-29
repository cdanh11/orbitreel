import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from app.core import ffmpeg as ff
from app.core.config import get_settings

ENCODER_LISTING = """Encoders:
  V..... = Video
  A..... = Audio
  S..... = Subtitle
  .F.... = Frame-level multithreading
  .S.... = Slice-level multithreading
  X..... = Experimental
  L..... = Lossy compression
  -------
 V....D libx264              H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10 (codec h264)
 V....D libvpx-vp9           libvpx VP9 (codec vp9)
 A....D aac                  AAC (Advanced Audio Coding)
 A....D libmp3lame           libmp3lame MP3 (MPEG audio layer 3) (codec mp3)
 S....D ass                  ASS (Advanced SubStation Alpha) subtitle
"""

FILTER_LISTING = """Filters:
  T.. = Timeline support
  ... = Slice threading
  S.. = Support commands
  .C. = Init to clean frame
  -------
  ... aformat           A->A       Convert the input audio to one of the specified formats.
  ... crop              V->V       Crop the input video.
  ... loudnorm          A->A       EBU R128 loudness normalization
  ... overlay           V->V       Overlay a video source on top of the input.
  ... scale             V->V       Scale the input video size and/or convert the image format.
  ... sidechaincompress AA->A      Sidechain compressor.
  ... subtitles         V->V       Render text subtitles onto input video using the libass library.
"""

requires_ffmpeg = pytest.mark.skipif(
    not get_settings().resolve_ffmpeg().exists(), reason="thiếu ffmpeg.exe trong tools/"
)


def _fake_run(stdout: str) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    return run


def test_available_encoders_parses_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ff, "_run", _fake_run(ENCODER_LISTING))
    assert ff.available_encoders() == {"libx264", "libvpx-vp9", "aac", "libmp3lame", "ass"}


def test_available_filters_parses_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ff, "_run", _fake_run(FILTER_LISTING))
    filters = ff.available_filters()
    assert set(ff.REQUIRED_FILTERS) <= filters
    assert filters == {
        "aformat",
        "crop",
        "loudnorm",
        "overlay",
        "scale",
        "sidechaincompress",
        "subtitles",
    }


def test_listing_headers_are_not_parsed_as_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ff, "_run", _fake_run(FILTER_LISTING + ENCODER_LISTING))
    names = ff.available_filters() | ff.available_encoders()
    assert not any(name[:1].isupper() for name in names)


def test_run_raises_ffmpeg_error_on_nonzero_exit() -> None:
    failing = [sys.executable, "-c", "import sys; sys.stderr.write('FAIL_MARKER'); sys.exit(1)"]
    with pytest.raises(ff.FFmpegError) as error:
        ff._run(failing)
    assert "FAIL_MARKER" in error.value.stderr
    assert "thoát với mã 1" in error.value.args[0]


@requires_ffmpeg
def test_installed_ffmpeg_has_required_capabilities() -> None:
    assert ff.ffmpeg_version()
    assert set(ff.REQUIRED_ENCODERS) <= ff.available_encoders()
    assert set(ff.REQUIRED_FILTERS) <= ff.available_filters()


@requires_ffmpeg
def test_probe_reads_a_generated_clip(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    ff.run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=360x640:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
            str(clip),
        ]
    )

    info = ff.probe(clip)
    assert (info.width, info.height) == (360, 640)
    assert info.duration == pytest.approx(1.0, abs=0.4)
    assert info.fps == pytest.approx(30.0, abs=1.0)
    assert info.has_audio is True


@requires_ffmpeg
def test_probe_rejects_audio_only_file(tmp_path: Path) -> None:
    audio = tmp_path / "only-audio.wav"
    ff.run_ffmpeg(["-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(audio)])

    with pytest.raises(ff.FFmpegError):
        ff.probe(audio)


@requires_ffmpeg
def test_audio_duration_reads_a_generated_wav(tmp_path: Path) -> None:
    audio = tmp_path / "nhac-nen.wav"
    ff.run_ffmpeg(["-f", "lavfi", "-i", "sine=frequency=440:duration=3", str(audio)])
    assert ff.audio_duration(audio) == pytest.approx(3.0, abs=0.2)


@requires_ffmpeg
def test_run_ffmpeg_reports_missing_input(tmp_path: Path) -> None:
    with pytest.raises(ff.FFmpegError) as error:
        ff.run_ffmpeg(["-i", str(tmp_path / "khong-ton-tai.mp4"), str(tmp_path / "out.mp4")])
    assert error.value.stderr
