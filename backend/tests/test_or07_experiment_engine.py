"""OR-07: Unified render_experiment_video(spec, seed, output_dir) & font cache tests."""

from __future__ import annotations

import json
from pathlib import Path

from app.render import algorithm_deep_dive, algorithm_race
from app.render.experiment_engine import ExperimentRenderResult, render_experiment_video


def test_font_loader_is_cached_not_reloaded_per_frame() -> None:
    algorithm_race._load_font.cache_clear()
    _ = algorithm_race._load_font(28, bold=True)
    _ = algorithm_race._load_font(28, bold=True)
    _ = algorithm_deep_dive._load_font(28, bold=True)
    info = algorithm_race._load_font.cache_info()
    assert info.hits >= 2


def test_same_spec_and_seed_produces_identical_proof_json_for_algorithm_race(
    tmp_path: Path,
) -> None:
    spec = {
        "template": "algorithm_race",
        "n": 24,
        "voice_enabled": False,
    }
    res1 = render_experiment_video(spec, seed=42, output_dir=tmp_path / "run1")
    res2 = render_experiment_video(spec, seed=42, output_dir=tmp_path / "run2")

    assert isinstance(res1, ExperimentRenderResult)
    assert res1.video_path.is_file() and res1.video_path.stat().st_size > 1000
    assert res1.proof_path.is_file()
    assert res2.proof_path.is_file()

    proof1 = json.loads(res1.proof_path.read_text(encoding="utf-8"))
    proof2 = json.loads(res2.proof_path.read_text(encoding="utf-8"))
    assert proof1 == proof2
    assert proof1["seed"] == 42
    assert proof1["template"] == "algorithm_race"
    assert proof1["n_elements"] == 24
    assert len(proof1["algorithms"]) == 3
    assert all(v > 0 for v in proof1["accesses_by_algo"].values())


def test_algorithm_deep_dive_routes_through_experiment_engine(tmp_path: Path) -> None:
    spec = {
        "template": "algorithm_deep_dive",
        "n": 12,
        "voice_enabled": False,
    }
    res = render_experiment_video(spec, seed=99, output_dir=tmp_path / "dd")
    assert res.video_path.is_file() and res.video_path.stat().st_size > 1000
    assert res.proof_path.is_file()
    proof = json.loads(res.proof_path.read_text(encoding="utf-8"))
    assert proof["template"] == "algorithm_deep_dive"
    assert proof["seed"] == 99
    assert proof["n_elements"] == 12
    assert proof["summary"]["comparisons"] > 0
    assert proof["summary"]["swaps"] >= 0
