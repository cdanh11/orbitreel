import math
import struct
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.render import tts
from app.render.pipeline import build_render_plan
from app.render.qa import run_video_qa
from app.render.scene_pipeline import render_project_video

requires_ffmpeg = pytest.mark.skipif(
    not get_settings().resolve_ffmpeg().exists(), reason="thiếu ffmpeg.exe trong tools/"
)


def _write_tone_wav(
    path: Path, duration_s: float, freq_hz: float = 330.0, amp: float = 0.25
) -> Path:
    sample_rate = 44100
    n_samples = int(sample_rate * duration_s)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sample_rate
            env = min(1.0, t / 0.05) * min(1.0, max(0.0, (duration_s - t) / 0.05))
            val = int(32767 * amp * env * math.sin(2 * math.pi * freq_hz * t))
            frames.extend(struct.pack("<h", max(-32768, min(32767, val))))
        wf.writeframes(bytes(frames))
    return path


def _make_product_image(path: Path, size: tuple[int, int], bg: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, bg)
    img.save(path, format="PNG")
    return path


def test_tts_available_voices_includes_vi_and_en() -> None:
    voices = tts.get_available_voices()
    assert "vi-VN-NamMinhNeural" in voices
    assert "vi-VN-HoaiMyNeural" in voices
    assert "en-US-AndrewNeural" in voices
    assert "en-US-AriaNeural" in voices


def test_synthesize_tts_backward_compatible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tts, "TTS_CACHE_DIR", tmp_path)

    def fake_run(cmd, capture_output=True, text=True, timeout=120):
        out_idx = cmd.index("--write-media") + 1
        Path(cmd[out_idx]).write_bytes(b"ID3" + b"\x00" * 2048)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(tts.subprocess, "run", fake_run)
    monkeypatch.setattr(tts, "_probe_audio_duration", lambda _p: 2.4)

    res = tts.synthesize_tts("Xin chào thế giới", voice="vi-VN-NamMinhNeural")
    assert isinstance(res, tts.TTSResult)
    assert res.cached is False
    assert res.duration_s == pytest.approx(2.4)
    assert res.path.exists()

    res_cached = tts.synthesize_tts("Xin chào thế giới", voice="vi-VN-NamMinhNeural")
    assert res_cached.cached is True


def test_synthesize_tts_with_timings_collects_word_boundary_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tts, "TTS_CACHE_DIR", tmp_path)
    calls = {"count": 0}

    class FakeCommunicate:
        def __init__(self, text, voice, rate="+0%", volume="+0%", boundary="WordBoundary"):
            assert boundary == "WordBoundary"
            calls["count"] += 1

        async def stream(self):
            yield {
                "type": "WordBoundary",
                "offset": 1_000_000,
                "duration": 2_500_000,
                "text": "Sản",
            }
            yield {
                "type": "WordBoundary",
                "offset": 4_000_000,
                "duration": 3_000_000,
                "text": "phẩm",
            }
            yield {"type": "audio", "data": b"ID3" + b"\x11" * 2048}

    monkeypatch.setattr(tts.edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(tts, "_probe_audio_duration", lambda _p: 1.8)

    res = tts.synthesize_tts_with_timings("Sản phẩm mới", voice="vi-VN-HoaiMyNeural")
    assert isinstance(res, tts.TimedTTSResult)
    assert res.cached is False
    assert res.duration_s == pytest.approx(1.8)
    assert res.word_timings == [
        {"word": "Sản", "start_ms": 100, "end_ms": 350},
        {"word": "phẩm", "start_ms": 400, "end_ms": 700},
    ]
    assert res.path.with_suffix(".timings.json").exists()

    res2 = tts.synthesize_tts_with_timings("Sản phẩm mới", voice="vi-VN-HoaiMyNeural")
    assert res2.cached is True
    assert res2.word_timings == res.word_timings
    assert calls["count"] == 1


def test_synthesize_tts_with_timings_interpolates_when_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tts, "TTS_CACHE_DIR", tmp_path)

    class FakeCommunicateNoBoundary:
        def __init__(self, *_args, **_kwargs):
            pass

        async def stream(self):
            yield {"type": "audio", "data": b"ID3" + b"\x22" * 2048}

    monkeypatch.setattr(tts.edge_tts, "Communicate", FakeCommunicateNoBoundary)
    monkeypatch.setattr(tts, "_probe_audio_duration", lambda _p: 2.0)

    res = tts.synthesize_tts_with_timings("Một hai ba bốn", voice="en-US-AndrewNeural")
    assert len(res.word_timings) == 4
    assert res.word_timings[0]["start_ms"] == 0
    assert res.word_timings[-1]["end_ms"] == 2000


def test_synthesize_tts_with_timings_falls_back_to_same_language_voice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tts, "TTS_CACHE_DIR", tmp_path)
    monkeypatch.setattr(tts.time, "sleep", lambda _s: None)
    seen: list[tuple[str, str]] = []

    class FakeCommunicateFallback:
        def __init__(self, text, voice, rate="+0%", volume="+0%", boundary="WordBoundary"):
            self.text = text
            self.voice = voice
            seen.append((voice, text))

        async def stream(self):
            if self.voice == "vi-VN-NamMinhNeural":
                raise RuntimeError("NoAudioReceived")
            yield {
                "type": "WordBoundary",
                "offset": 0,
                "duration": 2_000_000,
                "text": "Giữ",
            }
            yield {"type": "audio", "data": b"ID3" + b"\x33" * 2048}

    monkeypatch.setattr(tts.edge_tts, "Communicate", FakeCommunicateFallback)
    monkeypatch.setattr(tts, "_probe_audio_duration", lambda _p: 1.4)

    res = tts.synthesize_tts_with_timings("Giữ nhiệt siêu lâu 🔥✨", voice="vi-VN-NamMinhNeural")
    assert res.duration_s == pytest.approx(1.4)
    assert res.path.exists()
    assert seen[:3] == [("vi-VN-NamMinhNeural", "Giữ nhiệt siêu lâu")] * 3
    assert seen[3] == ("vi-VN-HoaiMyNeural", "Giữ nhiệt siêu lâu")


def test_build_render_plan_uses_current_date_not_channel_created_at(tmp_path: Path) -> None:
    from datetime import datetime

    channel = SimpleNamespace(
        slug="test-ch",
        created_at=datetime(2020, 1, 1),
        duration_s=15,
    )
    plan = build_render_plan(channel, [], None, 1)
    today_str = datetime.now().strftime("%Y-%m-%d")
    assert today_str in plan.output_path.as_posix()


@requires_ffmpeg
def test_render_product_ken_burns_badge_xfade_and_qa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "cache_dir", tmp_path / "cache")

    img1 = _make_product_image(tmp_path / "p1.png", (800, 800), (220, 80, 60))
    img2 = _make_product_image(tmp_path / "p2.png", (1200, 800), (45, 130, 180))
    img3 = _make_product_image(tmp_path / "p3.png", (700, 1000), (60, 150, 95))

    sfx_dir = tmp_path / "sfx"
    _write_tone_wav(sfx_dir / "whoosh.wav", 0.3, freq_hz=520.0, amp=0.4)
    _write_tone_wav(sfx_dir / "pop.wav", 0.2, freq_hz=880.0, amp=0.4)
    _write_tone_wav(sfx_dir / "ding.wav", 0.35, freq_hz=1046.0, amp=0.4)

    music_wav = _write_tone_wav(tmp_path / "music.wav", 12.0, freq_hz=220.0, amp=0.25)

    tts1 = _write_tone_wav(tmp_path / "tts1.wav", 1.6, freq_hz=350.0, amp=0.5)
    tts2 = _write_tone_wav(tmp_path / "tts2.wav", 1.8, freq_hz=380.0, amp=0.5)
    tts3 = _write_tone_wav(tmp_path / "tts3.wav", 1.5, freq_hz=410.0, amp=0.5)

    scenes = [
        SimpleNamespace(
            scene_index=0,
            visual_type="product_image",
            asset_path=str(img1),
            asset_source="user_input",
            asset_license="User Owned",
            motion_effect="zoom_in",
            transition_in="fade",
            sfx_cue="whoosh",
            overlay_badge={"label": "GIÁ ƯU ĐÃI", "value": "199.000đ", "position": "top_right"},
            narration_text="Chiếc bình giữ nhiệt siêu bền",
            on_screen_text="Giữ nhiệt 24h",
            tts_audio_path=str(tts1),
            tts_duration_s=1.6,
            word_timings=[
                {"word": "Chiếc", "start_ms": 0, "end_ms": 250},
                {"word": "bình", "start_ms": 250, "end_ms": 500},
                {"word": "giữ", "start_ms": 500, "end_ms": 750},
                {"word": "nhiệt", "start_ms": 750, "end_ms": 1100},
                {"word": "siêu", "start_ms": 1100, "end_ms": 1350},
                {"word": "bền", "start_ms": 1350, "end_ms": 1600},
            ],
            duration_s=2.4,
        ),
        SimpleNamespace(
            scene_index=1,
            visual_type="product_image",
            asset_path=str(img2),
            asset_source="user_input",
            asset_license="User Owned",
            motion_effect="pan_left",
            transition_in="wipeleft",
            sfx_cue="pop",
            overlay_badge={"label": "INOX 304", "value": "An toàn", "position": "bottom_left"},
            narration_text="Thiết kế gọn nhẹ tiện lợi",
            on_screen_text="Gọn nhẹ",
            tts_audio_path=str(tts2),
            tts_duration_s=1.8,
            word_timings=[
                {"word": "Thiết", "start_ms": 0, "end_ms": 300},
                {"word": "kế", "start_ms": 300, "end_ms": 600},
                {"word": "gọn", "start_ms": 600, "end_ms": 950},
                {"word": "nhẹ", "start_ms": 950, "end_ms": 1300},
                {"word": "tiện", "start_ms": 1300, "end_ms": 1550},
                {"word": "lợi", "start_ms": 1550, "end_ms": 1800},
            ],
            duration_s=2.5,
        ),
        SimpleNamespace(
            scene_index=2,
            visual_type="product_image",
            asset_path=str(img3),
            asset_source="user_input",
            asset_license="User Owned",
            motion_effect="ken_burns",
            transition_in="slideleft",
            sfx_cue="ding",
            overlay_badge=None,
            narration_text="Đặt hàng ngay hôm nay",
            on_screen_text="Mua ngay",
            tts_audio_path=str(tts3),
            tts_duration_s=1.5,
            word_timings=[
                {"word": "Đặt", "start_ms": 0, "end_ms": 300},
                {"word": "hàng", "start_ms": 300, "end_ms": 600},
                {"word": "ngay", "start_ms": 600, "end_ms": 900},
                {"word": "hôm", "start_ms": 900, "end_ms": 1200},
                {"word": "nay", "start_ms": 1200, "end_ms": 1500},
            ],
            duration_s=2.3,
        ),
    ]

    project = SimpleNamespace(
        id=101,
        aspect_ratio="9:16",
        voice_enabled=True,
        scenes=scenes,
    )
    channel = SimpleNamespace(
        slug="san-pham-test",
        aspect_ratio="9:16",
        fps=24,
        accent_color="#f59e0b",
        voice_enabled=True,
    )
    music = SimpleNamespace(path=str(music_wav))

    result = render_project_video(
        project,
        channel,
        music=music,
        fps=24,
        sfx_dir=sfx_dir,
        out_dir=tmp_path / "out",
    )

    assert result.output_path.exists()
    assert result.thumbnail_path.exists()
    assert (result.width, result.height) == (1080, 1920)
    assert len(result.scene_timings) == 3
    assert result.scene_timings[1]["start_s"] < result.scene_timings[0]["duration_s"]

    ass_file = tmp_path / "cache" / "projects" / "101" / "tmp" / "subtitles.ass"
    assert ass_file.exists()
    ass_text = ass_file.read_text(encoding="utf-8")
    assert "Be Vietnam Pro" in ass_text
    assert "\\c&H" in ass_text

    qa = run_video_qa(result.output_path, scenes, 1080, 1920, result.duration_s)
    assert qa["passed"] is True, qa
    assert qa["score"] == 100


@requires_ffmpeg
def test_render_healing_silent_voice_video_loop_and_qa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "cache_dir", tmp_path / "cache")

    # Tạo 1 video ngắn 1.2s để test loop khi scene duration = 2.6s
    short_vid = tmp_path / "stream.mp4"
    ff.run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=24:duration=1.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(short_vid),
        ]
    )
    img2 = _make_product_image(tmp_path / "forest.png", (1280, 720), (34, 88, 60))
    img3 = _make_product_image(tmp_path / "sunset.png", (1000, 1000), (140, 82, 54))
    music_wav = _write_tone_wav(tmp_path / "healing.wav", 10.0, freq_hz=174.0, amp=0.35)

    scenes = [
        SimpleNamespace(
            scene_index=0,
            visual_type="stock_video",
            asset_path=str(short_vid),
            asset_source="pixabay",
            asset_license="Pixabay Content License",
            motion_effect="static",
            transition_in="fade",
            sfx_cue="none",
            overlay_badge=None,
            narration_text="",
            on_screen_text="Chiều buông nhẹ trên dòng suối xanh",
            tts_audio_path=None,
            tts_duration_s=0.0,
            word_timings=[],
            duration_s=2.6,
        ),
        SimpleNamespace(
            scene_index=1,
            visual_type="stock_image",
            asset_path=str(img2),
            asset_source="openverse",
            asset_license="CC0 1.0",
            motion_effect="zoom_out",
            transition_in="dissolve",
            sfx_cue="none",
            overlay_badge=None,
            narration_text="",
            on_screen_text="Lắng nghe tiếng gió qua hàng thông",
            tts_audio_path=None,
            tts_duration_s=0.0,
            word_timings=[],
            duration_s=2.6,
        ),
        SimpleNamespace(
            scene_index=2,
            visual_type="stock_image",
            asset_path=str(img3),
            asset_source="openverse",
            asset_license="CC0 1.0",
            motion_effect="pan_right",
            transition_in="dissolve",
            sfx_cue="none",
            overlay_badge=None,
            narration_text="",
            on_screen_text="Giữ lòng an yên giữa bộn bề",
            tts_audio_path=None,
            tts_duration_s=2.6,
            word_timings=[],
            duration_s=2.6,
        ),
    ]

    project = SimpleNamespace(
        id=202,
        aspect_ratio="16:9",
        voice_enabled=False,
        scenes=scenes,
    )
    channel = SimpleNamespace(
        slug="healing-nature",
        aspect_ratio="16:9",
        fps=24,
        accent_color="#3fb950",
        voice_enabled=False,
    )
    music = SimpleNamespace(path=str(music_wav))

    result = render_project_video(
        project,
        channel,
        music=music,
        fps=24,
        sfx_dir=tmp_path / "empty_sfx",
        out_dir=tmp_path / "out",
    )

    assert result.output_path.exists()
    assert result.thumbnail_path.exists()
    assert (result.width, result.height) == (1920, 1080)

    ass_file = tmp_path / "cache" / "projects" / "202" / "tmp" / "subtitles.ass"
    assert ass_file.exists()
    ass_text = ass_file.read_text(encoding="utf-8")
    assert "\\fad(450,450)" in ass_text
    assert "Chiều buông nhẹ trên dòng suối xanh" in ass_text

    qa = run_video_qa(result.output_path, scenes, 1920, 1080, result.duration_s)
    assert qa["passed"] is True, qa
    assert qa["score"] == 100

    # Kiểm tra QA phát hiện sai độ phân giải hoặc thiếu license
    bad_scenes = [SimpleNamespace(asset_source="pixabay", asset_license="")]
    qa_bad = run_video_qa(result.output_path, bad_scenes, 720, 1280, result.duration_s)
    assert qa_bad["passed"] is False
    assert qa_bad["score"] < 100
