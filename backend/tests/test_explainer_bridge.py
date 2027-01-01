"""Tests for the explainer-video bridge (engines/explainer-video -> backend)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.render.explainer_bridge import (
    ExplainerRenderError,
    ExplainerRenderResult,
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
