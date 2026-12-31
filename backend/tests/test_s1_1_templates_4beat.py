"""S1-1: 4-beat anti-spoiler, real motion, EN/JA font, and Shorts safe-zone tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.render.experiment_engine import render_experiment_video


@pytest.mark.parametrize("language", ["en", "ja"])
def test_p3_galton_4beat_no_spoiler_and_real_balls(tmp_path: Path, language: str) -> None:
    spec = {
        "template": "p3_galton",
        "rows": 12,
        "balls": 5000,
        "language": language,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 34.0,
    }
    res = render_experiment_video(spec, seed=101, output_dir=tmp_path / f"p3_{language}")
    proof = json.loads(res.proof_path.read_text(encoding="utf-8"))

    assert res.video_path.is_file() and res.video_path.stat().st_size > 1000
    assert 30.0 <= res.duration_s <= 40.0
    assert proof.get("pegs_rows") == 12
    assert proof.get("animated_balls_count", 0) > 0
    assert proof.get("language") == language

    pre = " | ".join(proof.get("pre_reveal_texts", []))
    rev = " | ".join(proof.get("reveal_texts", []))
    assert pre
    assert rev
    # Anti-spoiler: result percentage and answer explanation MUST NOT appear before reveal
    assert f"{proof['center_bin_pct']:.1f}%" not in pre
    assert f"{proof['theory_center_pct']:.1f}%" not in pre
    assert f"{proof['center_bin_pct']:.1f}%" in rev


@pytest.mark.parametrize("language", ["en", "ja"])
def test_a1_binary_search_4beat_no_spoiler_and_step_trace(tmp_path: Path, language: str) -> None:
    spec = {
        "template": "a1_binary_search",
        "n": 1_000_000,
        "language": language,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 34.0,
    }
    res = render_experiment_video(spec, seed=101, output_dir=tmp_path / f"a1_{language}")
    proof = json.loads(res.proof_path.read_text(encoding="utf-8"))

    assert res.video_path.is_file() and res.video_path.stat().st_size > 1000
    assert 30.0 <= res.duration_s <= 40.0
    assert proof.get("language") == language
    assert len(proof.get("trace", [])) >= 1

    pre = " | ".join(proof.get("pre_reveal_texts", []))
    rev = " | ".join(proof.get("reveal_texts", []))
    assert pre
    assert rev
    # Anti-spoiler: final answer string MUST NOT appear before Beat 4 reveal
    assert proof["rendered_labels"]["binary_steps"] not in pre
    assert proof["rendered_labels"]["binary_steps"] in rev


@pytest.mark.parametrize("language", ["en", "ja"])
def test_v1_brachistochrone_4beat_no_spoiler_and_slow_motion(
    tmp_path: Path, language: str
) -> None:
    spec = {
        "template": "v1_brachistochrone",
        "dx_m": 2.0,
        "dy_m": 1.0,
        "language": language,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 34.0,
    }
    res = render_experiment_video(spec, seed=101, output_dir=tmp_path / f"v1_{language}")
    proof = json.loads(res.proof_path.read_text(encoding="utf-8"))

    assert res.video_path.is_file() and res.video_path.stat().st_size > 1000
    assert 30.0 <= res.duration_s <= 40.0
    assert proof.get("language") == language

    pre = " | ".join(proof.get("pre_reveal_texts", []))
    rev = " | ".join(proof.get("reveal_texts", []))
    assert pre
    assert rev
    expected_slow = "スローモーション" if language == "ja" else "SLOW MOTION"
    assert expected_slow in pre
    # Anti-spoiler: final finish times MUST NOT appear before Beat 4 reveal
    assert proof["rendered_labels"]["cycloid_time"] not in pre
    assert proof["rendered_labels"]["straight_time"] not in pre
    assert proof["rendered_labels"]["cycloid_time"] in rev
