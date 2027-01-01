"""Tests for the explainer-video bridge (engines/explainer-video -> backend)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.render.explainer_5w1h_scene import generate_5w1h_scene_html
from app.render.explainer_bridge import (
    ExplainerRenderError,
    ExplainerRenderResult,
    _ensure_audio_track,
    build_render_command,
    list_explainer_styles,
    render_explainer_brief,
)


def test_list_explainer_styles_finds_at_least_100() -> None:
    styles = list_explainer_styles()
    assert isinstance(styles, list)
    assert len(styles) >= 100
    assert "3d-globe-network" in styles
    assert styles == sorted(styles)


def test_build_render_command_matches_render_video_mjs(tmp_path: Path) -> None:
    out_mp4 = tmp_path / "out.mp4"
    brief_json = tmp_path / "brief.json"
    cmd = build_render_command(
        "3d-globe-network",
        out_mp4,
        aspect="9:16",
        brief_json_path=brief_json,
    )

    assert cmd[0] == "node"
    assert Path(cmd[1]).name == "render-video.mjs"
    assert Path(cmd[1]).parent.name == "render"
    assert cmd[2] == "3d-globe-network"
    assert "--aspect" in cmd
    assert cmd[cmd.index("--aspect") + 1] == "9:16"
    assert "--out" in cmd
    assert cmd[cmd.index("--out") + 1] == str(out_mp4)


def test_build_render_command_rejects_invalid_aspect(tmp_path: Path) -> None:
    with pytest.raises(ExplainerRenderError, match="aspect"):
        build_render_command("3d-globe-network", tmp_path / "out.mp4", aspect="4:3")


def test_render_explainer_brief_invalid_style_raises(tmp_path: Path) -> None:
    with pytest.raises(ExplainerRenderError, match="Unknown explainer style"):
        render_explainer_brief(
            {"style_id": "non-existent-style-xyz-999"},
            out_dir=tmp_path,
            aspect="9:16",
            run_readcheck=True,
        )


def test_render_explainer_brief_mocked_end_to_end(tmp_path: Path) -> None:
    style_id = "3d-globe-network"
    fake_video_bytes = b"ftypisom-fake-mp4-payload-for-sha256"
    expected_sha256 = hashlib.sha256(fake_video_bytes).hexdigest()

    loudnorm_pass1_json = json.dumps(
        {
            "input_i": "-21.40",
            "input_tp": "-3.20",
            "input_lra": "6.50",
            "input_thresh": "-31.80",
            "target_offset": "0.40",
        }
    )
    loudnorm_pass2_json = json.dumps(
        {
            "input_i": "-21.40",
            "input_tp": "-3.20",
            "input_lra": "6.50",
            "input_thresh": "-31.80",
            "output_i": "-14.05",
            "output_tp": "-1.50",
            "output_lra": "5.80",
            "output_thresh": "-24.50",
            "normalization_type": "linear",
            "target_offset": "0.40",
        }
    )
    ffprobe_json = json.dumps(
        {
            "format": {"duration": "12.5"},
            "streams": [
                {
                    "codec_type": "video",
                    "width": 1080,
                    "height": 1920,
                    "avg_frame_rate": "30/1",
                },
                {"codec_type": "audio"},
            ],
        }
    )

    calls: list[list[str]] = []

    def fake_subprocess_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(cmd))
        joined = " ".join(str(x) for x in cmd)

        if "readcheck.mjs" in joined:
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"passed": True}), stderr=""
            )
        if "render-video.mjs" in joined:
            out_idx = cmd.index("--out") + 1
            Path(cmd[out_idx]).write_bytes(b"raw-silent-or-unnormalized")
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        if "loudnorm" in joined and "print_format=json" in joined and "linear=true" not in joined:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=loudnorm_pass1_json)
        if "loudnorm" in joined and "linear=true" in joined:
            Path(cmd[-1]).write_bytes(fake_video_bytes)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=loudnorm_pass2_json)
        if "ffprobe" in Path(cmd[0]).name.lower():
            return subprocess.CompletedProcess(cmd, 0, stdout=ffprobe_json, stderr="")

        raise AssertionError(f"Unexpected subprocess command: {cmd}")

    with patch("subprocess.run", side_effect=fake_subprocess_run):
        result = render_explainer_brief(
            {"style_id": style_id, "title": "Test Brief"},
            out_dir=tmp_path,
            aspect="9:16",
            run_readcheck=True,
        )

    assert isinstance(result, ExplainerRenderResult)
    assert result.style_id == style_id
    assert result.video_path == tmp_path / f"{style_id}.mp4"
    assert result.duration_s == pytest.approx(12.5)
    assert result.width == 1080
    assert result.height == 1920
    assert result.fps == pytest.approx(30.0)
    assert -15.0 <= result.lufs <= -13.0
    assert result.lufs == pytest.approx(-14.05)
    assert result.true_peak_db == pytest.approx(-1.50)
    assert result.readcheck_passed is True
    assert result.content_sha256 == expected_sha256
    assert (tmp_path / "brief.json").exists()
    assert any("readcheck.mjs" in " ".join(c) for c in calls)
    assert any("render-video.mjs" in " ".join(c) for c in calls)


def test_render_explainer_brief_raises_on_nonzero_exit(tmp_path: Path) -> None:
    mock_proc = MagicMock(returncode=1, stdout="", stderr="render crashed")
    with patch("subprocess.run", return_value=mock_proc):
        with pytest.raises(ExplainerRenderError, match="readcheck"):
            render_explainer_brief(
                {"style_id": "3d-globe-network"},
                out_dir=tmp_path,
                aspect="9:16",
                run_readcheck=True,
            )


def test_generate_5w1h_scene_html_creates_valid_self_contained_scene(tmp_path: Path) -> None:
    brief = {
        "style_id": "5w1h-jet-stream",
        "title": "Why Eastbound Flights Are Faster",
        "curiosity_question": "Why do planes fly faster going east?",
        "script_beats": [
            {
                "label": "WHAT",
                "text": "The polar jet stream blasts eastward at 250 km/h.",
                "callout": "250 km/h",
                "duration_s": 3.5,
            },
            {
                "label": "WHY",
                "text": "Earth's rotation deflects warm air via the Coriolis effect.",
                "callout": "1,670 km/h spin",
                "duration_s": 4.0,
            },
            {
                "label": "HOW",
                "text": "Pilots ride the tailwind to save fuel and 45 minutes.",
                "callout": "-45 min",
                "duration_s": 3.5,
            },
        ],
        "payoff": "Tailwinds turn a 7-hour crossing into 6 hours.",
    }
    out_html = tmp_path / "scene.html"
    html_path, duration_s = generate_5w1h_scene_html(brief, out_html, aspect="9:16")

    assert html_path == out_html
    assert html_path.is_file()
    assert duration_s > 10.0

    html = html_path.read_text(encoding="utf-8")
    assert "window.READY = true" in html
    assert "window.DUR =" in html
    assert "window.EXPLAINER_META =" in html
    assert "window.seekTo =" in html
    assert "Why do planes fly faster going east?" in html
    assert "250 km/h" in html
    assert "Tailwinds turn a 7-hour crossing into 6 hours." in html


def test_ensure_audio_track_attaches_ambient_bed_to_video_only_mp4(tmp_path: Path) -> None:
    raw_mp4 = tmp_path / "silent.raw.mp4"
    raw_mp4.write_bytes(b"fake-video-only-mp4")
    out_wav = tmp_path / "ambient.wav"

    ffprobe_no_audio = json.dumps(
        {
            "format": {"duration": "6.0"},
            "streams": [
                {
                    "codec_type": "video",
                    "width": 1080,
                    "height": 1920,
                    "avg_frame_rate": "30/1",
                }
            ],
        }
    )

    mux_calls: list[list[str]] = []

    def fake_subprocess_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "ffprobe" in Path(cmd[0]).name.lower():
            return subprocess.CompletedProcess(cmd, 0, stdout=ffprobe_no_audio, stderr="")
        if "ffmpeg" in Path(cmd[0]).name.lower():
            mux_calls.append(list(cmd))
            Path(cmd[-1]).write_bytes(b"muxed-video-with-audio")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    with patch("subprocess.run", side_effect=fake_subprocess_run):
        result_mp4 = _ensure_audio_track(raw_mp4, {"style_id": "3d-globe-network"}, out_wav)

    assert out_wav.is_file()
    assert out_wav.stat().st_size > 1000
    assert result_mp4.is_file()
    assert result_mp4.read_bytes() == b"muxed-video-with-audio"
    assert len(mux_calls) == 1
    assert str(out_wav) in mux_calls[0]


def test_render_explainer_brief_custom_5w1h_skips_readcheck_and_renders_html(
    tmp_path: Path,
) -> None:
    brief = {
        "style_id": "5w1h-ocean-tides",
        "curiosity_question": "Why are there two high tides every day?",
        "script_beats": [
            {
                "label": "WHO",
                "text": "The Moon pulls Earth's oceans toward it.",
                "callout": "2x daily",
            },
            {
                "label": "WHY",
                "text": "Inertia creates a second bulge on the far side.",
                "callout": "384,400 km",
            },
        ],
        "payoff": "Earth rotates through both bulges every 24 hours.",
    }
    fake_final_bytes = b"ftypisom-5w1h-final-mp4"
    expected_sha = hashlib.sha256(fake_final_bytes).hexdigest()

    loudnorm_pass1 = json.dumps(
        {
            "input_i": "-19.50",
            "input_tp": "-2.10",
            "input_lra": "4.20",
            "input_thresh": "-30.00",
            "target_offset": "0.20",
        }
    )
    loudnorm_pass2 = json.dumps(
        {
            "input_i": "-19.50",
            "input_tp": "-2.10",
            "input_lra": "4.20",
            "input_thresh": "-30.00",
            "output_i": "-14.10",
            "output_tp": "-1.60",
            "output_lra": "4.00",
            "output_thresh": "-24.10",
            "normalization_type": "linear",
            "target_offset": "0.20",
        }
    )
    ffprobe_no_audio = json.dumps(
        {
            "format": {"duration": "12.0"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920, "avg_frame_rate": "30/1"}
            ],
        }
    )
    ffprobe_with_audio = json.dumps(
        {
            "format": {"duration": "12.0"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920, "avg_frame_rate": "30/1"},
                {"codec_type": "audio"},
            ],
        }
    )

    calls: list[list[str]] = []
    probe_count = 0

    def fake_subprocess_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        nonlocal probe_count
        calls.append(list(cmd))
        joined = " ".join(str(x) for x in cmd)

        if "render-video.mjs" in joined:
            out_idx = cmd.index("--out") + 1
            Path(cmd[out_idx]).write_bytes(b"raw-silent-5w1h-mp4")
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        if "ffprobe" in Path(cmd[0]).name.lower():
            probe_count += 1
            payload = ffprobe_no_audio if probe_count == 1 else ffprobe_with_audio
            return subprocess.CompletedProcess(cmd, 0, stdout=payload, stderr="")
        if "loudnorm" in joined and "linear=true" not in joined:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=loudnorm_pass1)
        if "loudnorm" in joined and "linear=true" in joined:
            Path(cmd[-1]).write_bytes(fake_final_bytes)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=loudnorm_pass2)
        if "ffmpeg" in Path(cmd[0]).name.lower():
            Path(cmd[-1]).write_bytes(b"muxed-5w1h-mp4")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        raise AssertionError(f"Unexpected subprocess command: {cmd}")

    with (
        patch("subprocess.run", side_effect=fake_subprocess_run),
        patch("app.render.explainer_bridge._synthesize_narration_wav", return_value=None),
    ):
        result = render_explainer_brief(brief, out_dir=tmp_path, aspect="9:16", run_readcheck=True)

    assert result.style_id == "5w1h-ocean-tides"
    assert result.readcheck_passed is False
    assert result.lufs == pytest.approx(-14.10)
    assert result.content_sha256 == expected_sha
    assert (tmp_path / "5w1h-ocean-tides.html").is_file()
    assert not any("readcheck.mjs" in " ".join(c) for c in calls)
    render_calls = [c for c in calls if "render-video.mjs" in " ".join(c)]
    assert len(render_calls) == 1
    assert render_calls[0][2].endswith("5w1h-ocean-tides.html")
