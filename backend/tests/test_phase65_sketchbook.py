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
from app.render import sketchbook_2d, voice_verified
from app.services import animation_crew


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


def test_build_sketchbook_2d_html_diacritics_boiling_and_determinism() -> None:
    html = sketchbook_2d.build_sketchbook_2d_html(
        scenes=[
            {
                "scene_index": 0,
                "start_s": 0.0,
                "end_s": 4.0,
                "narration": "Khủng long T-Rex có hai cánh tay ngắn cũn.",
                "caption_label": "Cánh tay ngắn cũn",
                "callout_note": "Dài khoảng 1 mét",
                "camera_motion": "zoom_in",
                "sfx_cue": "marker",
            },
            {
                "scene_index": 1,
                "start_s": 4.0,
                "end_s": 8.0,
                "narration": "Nhưng hàm răng của nó siêu khỏe!",
                "caption_label": "Hàm răng siêu khỏe",
                "callout_note": "Cân bằng đầu to",
                "camera_motion": "pan_right",
                "sfx_cue": "pop",
            },
        ],
        captions=[
            {
                "start": 0.0,
                "end": 4.0,
                "text": "Vì sao T-Rex có hai cánh tay ngắn cũn?",
                "words": [
                    {"text": "Vì", "start": 0.0, "end": 0.4},
                    {"text": "sao", "start": 0.4, "end": 0.8},
                    {"text": "T-Rex", "start": 0.8, "end": 1.4},
                ],
            }
        ],
        duration_s=8.0,
        aspect_ratio="9:16",
        brand_label="SỔ TAY VIỆT",
        topic_tag="Khủng Long T-Rex",
        narration="Khủng long T-Rex có hai cánh tay ngắn cũn.",
        language="vi",
        sketch_preset="colored_pencil",
    )

    assert "ExplainerStage" in html
    assert "/external/scenes/scene_0.jpg" in html
    assert "/external/scenes/scene_1.jpg" in html
    assert "SỔ TAY VIỆT" in html
    assert "Khủng Long T-Rex" in html
    assert "Cánh tay ngắn cũn" in html
    assert "Dài khoảng 1 mét" in html
    assert "Vì sao T-Rex có hai cánh tay ngắn cũn?" in html
    assert "Math.floor(t * 12)" in html
    assert "drawBoilingRect" in html
    assert "revealP" in html
    assert "drawWoodenPencil" in html
    assert "Math.random(" not in html
    assert "Date.now(" not in html


def test_run_animation_crew_sketchbook_2d(tmp_path: Path, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "out_dir", str(tmp_path / "out"))
    monkeypatch.setattr(settings, "cache_dir", str(tmp_path / "cache"))

    monkeypatch.setattr(
        "app.providers.web_research.fetch_grounded_facts",
        lambda topic, language="vi", max_sources=4: web_research.GroundedResearchBundle(
            topic=topic,
            language=language,
            sources=[
                web_research.ResearchSource(
                    title="Tyrannosaurus",
                    url="https://vi.wikipedia.org/wiki/Tyrannosaurus",
                    snippet="Tyrannosaurus rex có hộp sọ lớn và hai chi trước dài khoảng 1 mét.",
                    provider="wikipedia:vi",
                ),
                web_research.ResearchSource(
                    title="Theropoda",
                    url="https://en.wikipedia.org/wiki/Theropoda",
                    snippet="Short forelimbs helped balance the massive skull.",
                    provider="wikipedia:en",
                ),
            ],
            summary_context="[1] Tyrannosaurus: hộp sọ lớn, chi trước 1m.",
        ),
    )

    def _fake_generate_structured(prompt: str, response_model, **kwargs):
        if response_model is animation_crew.ResearchDossier:
            return animation_crew.ResearchDossier(
                facts=[
                    "Chi trước T-Rex dài khoảng 1 mét.",
                    "Giúp cân bằng cái đầu khổng lồ.",
                    "Xương cánh tay dày và cơ bắp khỏe.",
                ],
                key_numbers=["1 mét"],
                twist="Cơ bắp tay vẫn nâng được vật nặng.",
                takeaway="Tiến hóa đánh đổi cho lực cắn cực mạnh.",
            )
        if response_model is animation_crew.AnimatedScriptDraft:
            return animation_crew.AnimatedScriptDraft(
                title="Vì sao khủng long T-Rex có hai cánh tay ngắn cũn?",
                narration=(
                    "Khủng long T-Rex có hai cánh tay chỉ dài 1 mét "
                    "để cân bằng hộp sọ khổng lồ."
                ),
                beats=[
                    animation_crew.DraftBeat(
                        layout="hook_stat_card",
                        narration="Khủng long T-Rex có hai cánh tay chỉ dài 1 mét.",
                        headline="Tay ngắn 1 mét",
                        illustration_prompt=(
                            "friendly T-Rex dinosaur looking surprised at tiny arms"
                        ),
                        caption_label="Tay chỉ dài 1 mét",
                        callout_note="Dài 1m",
                        camera_motion="zoom_in",
                    ),
                    animation_crew.DraftBeat(
                        layout="story_fact_cards",
                        narration="Đổi lại nó có hộp sọ khổng lồ và lực cắn cực mạnh.",
                        headline="Hộp sọ khổng lồ",
                        illustration_prompt=(
                            "T-Rex dinosaur balancing big head while walking in forest"
                        ),
                        caption_label="Cân bằng hộp sọ",
                        callout_note="Siêu lực cắn",
                        camera_motion="pan_left",
                    ),
                    animation_crew.DraftBeat(
                        layout="cta_outro",
                        narration="Theo dõi kênh để khám phá thêm về khủng long nhé!",
                        headline="Theo dõi ngay",
                        illustration_prompt=(
                            "cute baby T-Rex waving tiny hand goodbye in sketchbook"
                        ),
                        caption_label="Khám phá thêm",
                        callout_note="Đăng ký",
                        camera_motion="zoom_out",
                    ),
                ],
                topic_tag="Khủng Long T-Rex",
            )
        if response_model is animation_crew.GatekeeperVerdict:
            return animation_crew.GatekeeperVerdict(
                hook_score=9.0,
                fact_accuracy_score=9.2,
                pacing_score=8.8,
                clarity_score=8.9,
                retention_score=8.6,
                overall_score=8.9,
                factual_errors=[],
            )
        raise AssertionError(f"Unexpected response_model: {response_model}")

    monkeypatch.setattr(animation_crew.gemini, "generate_structured", _fake_generate_structured)

    def _fake_flow_image(*, prompt: str, dest_dir: Path, aspect_ratio: str = "9:16"):
        dest_dir.mkdir(parents=True, exist_ok=True)
        img_path = dest_dir / f"flow_{len(list(dest_dir.iterdir()))}.png"
        Image.new("RGB", (540, 720), (242, 204, 143)).save(img_path, format="PNG")
        return SimpleNamespace(ok=True, path=img_path, credits_used=0)

    monkeypatch.setattr(sketchbook_2d, "generate_flow_image", _fake_flow_image)

    def _fake_voice(
        *,
        text: str,
        language: str,
        out_wav: Path,
        out_json: Path,
        out_srt: Path,
        rate: str = "+8%",
        voice_override: str | None = None,
    ):
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFFfakewav")
        cues = [{"start": 0.0, "end": 4.0, "text": text[:28]}]
        out_json.write_text(json.dumps({"engine": "edge-tts", "cues": cues}), encoding="utf-8")
        out_srt.write_text("1\n00:00:00,000 --> 00:00:04,000\n" + text[:28], encoding="utf-8")
        return voice_verified.VerifiedVoiceResult(
            wav_path=out_wav,
            json_path=out_json,
            srt_path=out_srt,
            engine="edge-tts",
            voice="vi-VN-HoaiMyNeural",
            duration_s=8.0,
            mean_volume_db=-20.5,
            cues=cues,
        )

    monkeypatch.setattr(sketchbook_2d, "synthesize_verified_voiceover", _fake_voice)

    def _fake_run_cmd(
        cmd: list[str], *, cwd: Path, env: dict[str, str], timeout_s: int, label: str
    ):
        if label == "mix_master.py":
            out_idx = cmd.index("--out") + 1
            Path(cmd[out_idx]).write_bytes(b"RIFFmix")
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"duration": 8.8, "lufs": -14.0}\n', stderr=""
            )
        if label == "render-video.mjs":
            mp4 = Path(cmd[cmd.index("--out") + 1])
            poster = Path(cmd[cmd.index("--poster") + 1])
            mp4.parent.mkdir(parents=True, exist_ok=True)
            mp4.write_bytes(b"FAKE_MP4")
            Image.new("RGB", (540, 960), (247, 242, 230)).save(poster, format="WEBP")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(sketchbook_2d, "_run_cmd", _fake_run_cmd)
    monkeypatch.setattr(
        sketchbook_2d.ff,
        "probe",
        lambda p: SimpleNamespace(duration=8.8, width=1080, height=1920),
    )

    res = animation_crew.run_animation_crew(
        title="Vì sao khủng long T-Rex có hai cánh tay ngắn cũn?",
        language="vi",
        aspect_ratio="9:16",
        duration_s=28,
        engine_style="sketchbook_2d",
        sketch_preset="colored_pencil",
        use_veo_hook=False,
        voice_enabled=True,
        project_id=650,
        channel_slug="preview_test",
    )

    assert res.engine_style == "sketchbook_2d"
    assert res.offline_mode is False
    assert res.final_score == 8.9
    assert res.voice_mean_db == -20.5
    assert len(res.research_sources) == 2
    assert res.output_path.exists()
    assert res.thumbnail_path.exists()
    assert res.width == 1080
    assert res.height == 1920
    work_dir = tmp_path / "cache" / "animation_story_work" / "p650"
    html_text = (work_dir / "index.html").read_text(encoding="utf-8")
    assert "renderArchetypeScene" in html_text
    assert "STUDIO_PALETTES" in html_text
    assert "Khủng Long T-Rex" in html_text
