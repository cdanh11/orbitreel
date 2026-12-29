"""Tests for Phase 6.5: Grounded Web Research, Verified Voiceover, and Sketchbook 2D Engine."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from app.core.config import get_settings
from app.providers import web_research
from app.render import voice_verified


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            req = httpx.Request("GET", "https://example.test")
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError("HTTP error", request=req, response=resp)

    def json(self) -> dict:
        return self._payload


def test_web_research_mocked_wikipedia_and_ddg(monkeypatch) -> None:
    calls: list[str] = []

    def _fake_get(self, url: str, params: dict | None = None, **kwargs):
        calls.append(url)
        if "vi.wikipedia.org/w/api.php" in url:
            return _FakeResponse(
                {
                    "query": {
                        "search": [
                            {"title": "Don (món ăn)", "snippet": "Đặc sản <b>Quảng Ngãi</b>"},
                        ]
                    }
                }
            )
        if "vi.wikipedia.org/api/rest_v1/page/summary/" in url:
            return _FakeResponse(
                {
                    "extract": (
                        "Don là loài động vật thuộc họ hến sống ở vùng nước lợ sông Trà Khúc."
                    ),
                    "content_urls": {
                        "desktop": {"page": "https://vi.wikipedia.org/wiki/Don_(m%C3%B3n_%C4%83n)"}
                    },
                }
            )
        if "en.wikipedia.org/w/api.php" in url:
            return _FakeResponse(
                {
                    "query": {
                        "search": [
                            {"title": "Tra Khuc River", "snippet": "River in Quang Ngai Province"},
                        ]
                    }
                }
            )
        if "en.wikipedia.org/api/rest_v1/page/summary/" in url:
            return _FakeResponse(
                {
                    "extract": (
                        "The Tra Khuc River flows through Quang Ngai Province in central Vietnam."
                    ),
                    "content_urls": {
                        "desktop": {"page": "https://en.wikipedia.org/wiki/Tra_Khuc_River"}
                    },
                }
            )
        if "api.duckduckgo.com" in url:
            return _FakeResponse(
                {
                    "Heading": "Quang Ngai Don",
                    "AbstractText": (
                        "Con don is a small brackish-water bivalve harvested along Tra Khuc River."
                    ),
                    "AbstractURL": "https://duckduckgo.com/?q=con+don+quang+ngai",
                    "RelatedTopics": [
                        {
                            "Text": "Banh trang - Grilled rice paper served with don soup.",
                            "FirstURL": "https://duckduckgo.com/Banh_trang",
                        }
                    ],
                }
            )
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(httpx.Client, "get", _fake_get)

    bundle = web_research.fetch_grounded_facts("con don Quảng Ngãi", language="vi", max_sources=4)
    assert len(bundle.sources) == 4
    providers = [s.provider for s in bundle.sources]
    assert "wikipedia:vi" in providers
    assert "wikipedia:en" in providers
    assert "duckduckgo" in providers
    assert "[1] Don (món ăn):" in bundle.summary_context
    assert len(bundle.summary_context) <= 2200
    assert any("họ hến" in s.snippet for s in bundle.sources)
    assert len(calls) >= 5

    # Network errors must fail gracefully without crashing
    def _boom(self, url: str, params: dict | None = None, **kwargs):
        raise httpx.ConnectTimeout("network down")

    monkeypatch.setattr(httpx.Client, "get", _boom)
    empty_bundle = web_research.fetch_grounded_facts("con don Quảng Ngãi", language="vi")
    assert empty_bundle.sources == []
    assert empty_bundle.summary_context == ""


def test_web_research_live_con_don_quang_ngai() -> None:
    bundle = web_research.fetch_grounded_facts("con don Quảng Ngãi", language="vi", max_sources=4)
    assert len(bundle.sources) >= 1
    assert bundle.summary_context
    combined = (bundle.summary_context + " " + " ".join(s.title for s in bundle.sources)).lower()
    assert "quảng ngãi" in combined
    assert ("hến" in combined) or ("trà khúc" in combined) or ("sông" in combined)
    assert "giun biển" not in combined


def test_voice_verified_live_edge_tts_and_silent_wav_rejection(tmp_path: Path, monkeypatch) -> None:
    wav_path = tmp_path / "voice.wav"
    json_path = tmp_path / "captions.json"
    srt_path = tmp_path / "voice.srt"

    res = voice_verified.synthesize_verified_voiceover(
        text="Xin chào, đây là giọng đọc tiếng Việt đã được kiểm chứng âm lượng.",
        language="vi",
        out_wav=wav_path,
        out_json=json_path,
        out_srt=srt_path,
        rate="+8%",
    )

    assert res.wav_path.exists()
    assert res.engine == "edge-tts"
    assert res.duration_s > 0.5
    assert res.mean_volume_db > -35.0
    assert len(res.cues) >= 1

    cap_data = json.loads(json_path.read_text(encoding="utf-8"))
    assert cap_data["engine"] == "edge-tts"
    assert cap_data["mean_volume_db"] > -35.0
    srt_text = srt_path.read_text(encoding="utf-8")
    assert "Việt" in srt_text
    assert "đây" in json.dumps(cap_data, ensure_ascii=False)

    # Verify a silent WAV is strictly rejected by VoiceVerificationError
    settings = get_settings()
    ffmpeg_bin = settings.resolve_ffmpeg()
    silent_src = tmp_path / "silent_src.wav"
    proc = subprocess.run(
        [
            str(ffmpeg_bin),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-t",
            "1.0",
            str(silent_src),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr

    async def _fake_stream_edge_tts(
        text: str, voice: str, rate: str, boundary: str | None, mp3_path: Path
    ):
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        mp3_path.write_bytes(b"FAKE_MP3_DATA")
        return 12, [], []

    real_run = subprocess.run
    silent_wav_out = tmp_path / "silent_out.wav"

    def _fake_subprocess_run(cmd, *args, **kwargs):
        if any(str(silent_wav_out) == str(arg) for arg in cmd) and "-ar" in cmd:
            shutil.copyfile(silent_src, silent_wav_out)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(voice_verified, "_stream_edge_tts", _fake_stream_edge_tts)
    monkeypatch.setattr(voice_verified.subprocess, "run", _fake_subprocess_run)

    with pytest.raises(voice_verified.VoiceVerificationError, match="silent"):
        voice_verified.synthesize_verified_voiceover(
            text="Kiểm tra âm lượng im lặng.",
            language="vi",
            out_wav=silent_wav_out,
            out_json=tmp_path / "silent.json",
            out_srt=tmp_path / "silent.srt",
        )
