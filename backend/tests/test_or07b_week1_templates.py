"""OR-07b: Week 1 templates (P3 Galton, A1 Binary Search, V1 Brachistochrone) + 24-idea bank."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Channel, CreativeIdea
from app.render.experiment_engine import render_experiment_video
from app.services.ideas_bank import seed_ideas_into_db


def test_p3_galton_board_deterministic_proof_and_render(tmp_path: Path) -> None:
    spec = {
        "template": "p3_galton",
        "rows": 12,
        "balls": 5000,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
    }
    res1 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "p3_a")
    res2 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "p3_b")

    assert res1.video_path.is_file() and res1.video_path.stat().st_size > 1000
    p1 = json.loads(res1.proof_path.read_text(encoding="utf-8"))
    p2 = json.loads(res2.proof_path.read_text(encoding="utf-8"))
    assert p1 == p2
    assert p1["template"] == "p3_galton"
    assert sum(p1["bins"]) == 5000
    assert 20.0 <= p1["center_bin_pct"] <= 25.5
    assert p1["rendered_labels"]["center_pct"] == f"{p1['center_bin_pct']:.1f}%"


def test_a1_binary_search_deterministic_proof_and_render(tmp_path: Path) -> None:
    spec = {
        "template": "a1_binary_search",
        "n": 1_000_000,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
    }
    res1 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "a1_a")
    res2 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "a1_b")

    assert res1.video_path.is_file() and res1.video_path.stat().st_size > 1000
    p1 = json.loads(res1.proof_path.read_text(encoding="utf-8"))
    p2 = json.loads(res2.proof_path.read_text(encoding="utf-8"))
    assert p1 == p2
    assert p1["template"] == "a1_binary_search"
    assert p1["binary_steps"] <= 20
    assert p1["linear_steps"] > p1["binary_steps"]
    assert p1["found_target"] == p1["target"]
    assert p1["rendered_labels"]["binary_steps"] == f"{p1['binary_steps']} guesses"


def test_v1_brachistochrone_deterministic_proof_and_render(tmp_path: Path) -> None:
    spec = {
        "template": "v1_brachistochrone",
        "dx_m": 2.0,
        "dy_m": 1.0,
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
    }
    res1 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "v1_a")
    res2 = render_experiment_video(spec, seed=101, output_dir=tmp_path / "v1_b")

    assert res1.video_path.is_file() and res1.video_path.stat().st_size > 1000
    p1 = json.loads(res1.proof_path.read_text(encoding="utf-8"))
    p2 = json.loads(res2.proof_path.read_text(encoding="utf-8"))
    assert p1 == p2
    assert p1["template"] == "v1_brachistochrone"
    assert 0.78 <= p1["cycloid_time_s"] <= 0.85
    assert 0.98 <= p1["straight_time_s"] <= 1.05
    assert p1["cycloid_time_s"] < p1["straight_time_s"]
    assert p1["rendered_labels"]["cycloid_time"] == f"{p1['cycloid_time_s']:.2f}s"


def test_seed_24_ideas_into_creative_ideas_with_status_idea(session: Session) -> None:
    ch = Channel(name="OR-07b Ch", slug="or07b-ch", niche="math", market_region="JP", language="ja")
    session.add(ch)
    session.commit()
    session.refresh(ch)

    inserted = seed_ideas_into_db(session, ch.id)
    assert inserted == 24

    # Idempotent on second call
    inserted_again = seed_ideas_into_db(session, ch.id)
    assert inserted_again == 0

    rows = session.scalars(
        select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)
    ).all()
    assert len(rows) == 24
    assert all(r.status == "idea" for r in rows)
    codes = {str((r.simulation_spec_json or {}).get("code") or "") for r in rows}
    assert {"P3", "A1", "V1"}.issubset(codes)
