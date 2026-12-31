"""OR-08: Single verified TTS path (event-loop safe + loudness gate + experiment_engine)."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.render import voice_verified
from app.render.experiment_engine import render_experiment_video
from app.render.voice_verified import (
    VerifiedVoiceResult,
    VoiceVerificationError,
    synthesize_experiment_voice,
)


def _make_mp3_bytes(tmp_path: Path, *, silent: bool) -> bytes:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    mp3_path = tmp_path / ("silent.mp3" if silent else "sine.mp3")
    src_expr = (
        "anullsrc=r=44100:cl=mono" if silent else "sine=frequency=440:sample_rate=44100"
    )
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            src_expr,
            "-t",
            "1.5",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(mp3_path),
        ],
        capture_output=True,
        check=True,
    )
    return mp3_path.read_bytes()


def test_synthesize_experiment_voice_inside_running_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mp3_bytes = _make_mp3_bytes(tmp_path, silent=False)

    class _FakeCommunicate:
        def __init__(self, text: str, **_kw) -> None:
            self.text = text

        async def stream(self):
            yield {"type": "audio", "data": mp3_bytes}
            yield {"type": "WordBoundary", "text": "Galton", "offset": 0, "duration": 4_000_000}

    monkeypatch.setattr(voice_verified.edge_tts, "Communicate", _FakeCommunicate)

    async def _run_inside_loop() -> VerifiedVoiceResult:
        return synthesize_experiment_voice(
            text="Where will five thousand balls land?",
            output_dir=tmp_path / "tts_ok",
            language="en",
        )

    res = asyncio.run(_run_inside_loop())
    assert res.wav_path.is_file()
    assert res.srt_path.is_file()
    assert res.duration_s > 0.5
    assert res.mean_volume_db > -35.0


def test_silent_audio_fails_closed_with_voice_verification_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    silent_bytes = _make_mp3_bytes(tmp_path, silent=True)

    class _FakeSilentCommunicate:
        def __init__(self, text: str, **_kw) -> None:
            self.text = text

        async def stream(self):
            yield {"type": "audio", "data": silent_bytes}

    monkeypatch.setattr(voice_verified.edge_tts, "Communicate", _FakeSilentCommunicate)

    with pytest.raises(VoiceVerificationError, match="silent/too quiet"):
        synthesize_experiment_voice(
            text="This should fail loudness check.",
            output_dir=tmp_path / "tts_silent",
            language="en",
        )


def test_experiment_engine_wires_verified_tts_when_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mp3_bytes = _make_mp3_bytes(tmp_path, silent=False)

    class _FakeCommunicate:
        def __init__(self, text: str, **_kw) -> None:
            self.text = text

        async def stream(self):
            yield {"type": "audio", "data": mp3_bytes}

    monkeypatch.setattr(voice_verified.edge_tts, "Communicate", _FakeCommunicate)

    spec = {
        "template": "p3_galton",
        "rows": 12,
        "balls": 5000,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
        "voice_enabled": True,
        "narration_text": "Every bounce is a coin flip. The center wins.",
        "language": "en",
    }
    res = render_experiment_video(spec, seed=101, output_dir=tmp_path / "p3_tts")
    assert res.video_path.is_file()
    assert res.proof.get("voice_mean_volume_db", -999.0) > -35.0
