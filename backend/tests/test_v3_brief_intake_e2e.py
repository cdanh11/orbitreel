"""End-to-end tests for V3 ContentBrief intake, legacy shims, and Hunter API routes."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Channel, EditorialAudit, ProductionProject
from app.render.explainer_bridge import ExplainerRenderResult
from app.services import experiment_worker
from app.services.brief_intake import intake_content_brief


def _ensure_hunter_importable() -> None:
    repo_root = str(Path(__file__).resolve().parents[2])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _sample_brief(
    *,
    target_engine: str = "juicy_asmr",
    template_id: str = "shrinking_ring_escape",
    brand_safety: float = 95.0,
) -> dict[str, Any]:
    _ensure_hunter_importable()
    from hunter.schema import ContentBrief, RawSignal, ScoreBreakdown

    return ContentBrief(
        brief_id=f"brief_{target_engine}_{template_id}",
        target_engine=target_engine,  # type: ignore[arg-type]
        template_id=template_id,
        market="US",
        hook_concept="Neon sphere escaping a shrinking obsidian ring",
        escalation_arc="Each bounce tightens the ring and climbs the pentatonic scale",
        climax_payoff="Final impact shatters the ring in a shower of sparks",
        audio_spec={"melody": "pentatonic_arpeggio", "lufs_target": -14.0},
        render_params={"palette": "obsidian_neon", "seed": 77},
        sources=[
            RawSignal(
                signal_id="sig-1",
                source="reddit",
                title="Satisfying shrinking ring physics",
                url="https://reddit.com/r/Simulated/1",
                market="US",
            )
        ],
        score=ScoreBreakdown(
            outlier_signal=82.0,
            visual_hook_2s=88.0,
            escalation_climax=85.0,
            zero_cost_render_fit=95.0,
            brand_safety=brand_safety,
        ),
        fingerprint=f"fp_{target_engine}_{template_id}",
    ).model_dump(mode="json")


def _make_tiny_mp4(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#0b0f1a:s=360x640:r=30:d=2.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return out_path


def test_legacy_config_flag_and_shims() -> None:
    settings = get_settings()
    assert settings.enable_legacy_renderers is False

    from app.render import (
        ai_story_pipeline,
        experiment_templates,
        scene_pipeline,
        sim_galton,
        sim_layered_sand,
        sim_marble_race,
        sim_pendulum_domino,
    )

    assert hasattr(sim_galton, "render_galton_variant")
    assert hasattr(sim_marble_race, "render_marble_variant")
    assert hasattr(sim_layered_sand, "render_sand_variant")
    assert hasattr(sim_pendulum_domino, "render_pendulum_domino_variant")
    assert hasattr(experiment_templates, "_encode_frame_stream_to_mp4")
    assert hasattr(ai_story_pipeline, "_draw_scene_overlays")
    assert hasattr(scene_pipeline, "render_project_video")


def test_intake_juicy_asmr_e2e_reaches_awaiting_review(
    session: Session,
    tmp_path: Path,
) -> None:
    ch = Channel(
        name="OrbitReel US",
        slug="orbitreel-us-juicy",
        niche="satisfying",
        market_region="US",
        language="en",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    result = intake_content_brief(
        session,
        ch.id,
        _sample_brief(target_engine="juicy_asmr", template_id="shrinking_ring_escape"),
        run_worker=True,
        width=360,
        height=640,
        fps=30,
        duration_s=6.0,
        output_root=tmp_path,
    )

    assert result["step_state"] == "awaiting_review"
    assert result["project_status"] == "awaiting_review"
    qa = result["qa_report"]
    assert qa["qa_type"] == "physics_qa"
    assert qa["passed"] is True
    assert qa["hunter_score"]["brand_safety"] == 95.0
    assert len(qa["hunter_sources"]) == 1

    proj = session.get(ProductionProject, result["project_id"])
    assert proj is not None
    assert len((proj.social_package or {}).get("title_options") or []) == 3
    assert len((proj.social_package or {}).get("thumbnail_options") or []) == 3

    audits = session.scalars(
        select(EditorialAudit).where(EditorialAudit.project_id == proj.id)
    ).all()
    assert len(audits) == 1
    assert audits[0].decision == "needs_review"
    assert audits[0].stage == "physics_qa"


def test_intake_explainer_3d_mocked_e2e_and_fail_closed_qa(
    session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ch = Channel(
        name="OrbitReel Explainer",
        slug="orbitreel-explainer",
        niche="science",
        market_region="US",
        language="en",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    def _fake_render_ok(
        brief_dict: dict[str, Any],
        *,
        out_dir: Path,
        aspect: str = "9:16",
        run_readcheck: bool = True,
    ) -> ExplainerRenderResult:
        vid = _make_tiny_mp4(out_dir / "explainer.mp4")
        sha = hashlib.sha256(vid.read_bytes()).hexdigest()
        return ExplainerRenderResult(
            style_id=str(brief_dict.get("template_id") or "kurzgesagt-cosmos"),
            video_path=vid,
            duration_s=2.0,
            width=360,
            height=640,
            fps=30.0,
            lufs=-14.0,
            true_peak_db=-1.5,
            readcheck_passed=True,
            content_sha256=sha,
        )

    monkeypatch.setattr(experiment_worker, "render_explainer_brief", _fake_render_ok)

    result = intake_content_brief(
        session,
        ch.id,
        _sample_brief(target_engine="explainer_3d", template_id="kurzgesagt-cosmos"),
        run_worker=True,
        width=360,
        height=640,
        fps=30,
        duration_s=2.0,
        output_root=tmp_path / "ok",
    )
    assert result["step_state"] == "awaiting_review"
    assert result["project_status"] == "awaiting_review"
    assert result["qa_report"]["qa_type"] == "explainer_qa"
    assert result["qa_report"]["passed"] is True
    assert result["qa_report"]["lufs"] == -14.0

    # Fail-closed when readcheck fails or LUFS is out of [-15, -13]
    def _fake_render_bad(
        brief_dict: dict[str, Any],
        *,
        out_dir: Path,
        aspect: str = "9:16",
        run_readcheck: bool = True,
    ) -> ExplainerRenderResult:
        vid = _make_tiny_mp4(out_dir / "explainer_bad.mp4")
        sha = hashlib.sha256(vid.read_bytes()).hexdigest()
        return ExplainerRenderResult(
            style_id="kurzgesagt-cosmos",
            video_path=vid,
            duration_s=2.0,
            width=360,
            height=640,
            fps=30.0,
            lufs=-22.0,
            true_peak_db=-3.0,
            readcheck_passed=False,
            content_sha256=sha,
        )

    monkeypatch.setattr(experiment_worker, "render_explainer_brief", _fake_render_bad)
    bad_brief = _sample_brief(target_engine="explainer_3d", template_id="kurzgesagt-cosmos")
    bad_brief["brief_id"] = "brief_explainer_bad_qa"
    with pytest.raises(RuntimeError, match="did not reach awaiting_review"):
        intake_content_brief(
            session,
            ch.id,
            bad_brief,
            run_worker=True,
            width=360,
            height=640,
            fps=30,
            duration_s=2.0,
            output_root=tmp_path / "bad",
        )


def test_intake_rejects_unsafe_brand_safety(session: Session) -> None:
    ch = Channel(
        name="OrbitReel Safe",
        slug="orbitreel-safe",
        niche="satisfying",
        market_region="US",
        language="en",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    unsafe = _sample_brief(brand_safety=0.0)
    with pytest.raises(ValueError, match="brand_safety"):
        intake_content_brief(session, ch.id, unsafe, run_worker=False)


def test_hunter_api_routes_require_api_key_and_validate(
    client: TestClient,
    create_channel: Any,
) -> None:
    ch = create_channel(name="API Hunter", slug="api-hunter")

    # Missing X-API-Key -> 401
    unauth = client.post(
        "/api/projects/hunter/ingest",
        json={"platform": "reddit", "url": "https://reddit.com/r/Simulated/1"},
        headers={"X-API-Key": "wrong-key"},
    )
    assert unauth.status_code == 401

    # Valid ingest
    resp = client.post(
        "/api/projects/hunter/ingest",
        json={
            "platform": "reddit",
            "url": "https://reddit.com/r/Simulated/123",
            "notes": "Neon physics ball escaping shrinking ring ASMR",
            "title": "Neon Ring Escape Physics",
            "market": "US",
        },
    )
    assert resp.status_code == 200, resp.text
    brief = resp.json()["brief"]
    assert brief["target_engine"] in ("juicy_asmr", "explainer_3d")
    assert brief["score"]["brand_safety"] > 0

    # Brand-safety rejected ingest -> 422
    bad_ingest = client.post(
        "/api/projects/hunter/ingest",
        json={
            "platform": "x",
            "url": "https://x.com/test/status/1",
            "notes": "Graphic gore violence and election propaganda",
            "market": "US",
        },
    )
    assert bad_ingest.status_code == 422

    # Intake brief via API (run_worker=False for fast route contract check)
    intake_resp = client.post(
        "/api/projects/hunter/intake-brief",
        json={
            "channel_id": ch["id"],
            "brief": brief,
            "run_worker": False,
        },
    )
    assert intake_resp.status_code == 200, intake_resp.text
    body = intake_resp.json()
    assert body["project_id"] > 0
    assert body["job_id"] > 0
    assert body["step_state"] == "scripted"
    assert body["project_status"] == "scripting"


def test_hunter_feedback_route_persists_to_store(
    client: TestClient,
    tmp_path: Path,
) -> None:
    _ensure_hunter_importable()
    from hunter.store import BriefStore

    db_file = tmp_path / "hunter_feedback.db"

    unauth = client.post(
        "/api/projects/hunter/feedback",
        json={
            "brief_id": "brief_feedback_001",
            "decision": "rejected",
            "reason": "Quá loãng / Cliché",
            "tags": ["Quá loãng / Cliché"],
            "db_path": str(db_file),
        },
        headers={"X-API-Key": "wrong-key"},
    )
    assert unauth.status_code == 401

    resp = client.post(
        "/api/projects/hunter/feedback",
        json={
            "brief_id": "brief_feedback_001",
            "decision": "rejected",
            "reason": "Quá loãng / Cliché; Hook yếu",
            "tags": ["Quá loãng / Cliché", "Hook yếu"],
            "db_path": str(db_file),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "ok": True,
        "brief_id": "brief_feedback_001",
        "decision": "rejected",
    }

    store = BriefStore(db_path=db_file)
    records = store.list_feedback(limit=10)
    assert len(records) == 1
    assert records[0].brief_id == "brief_feedback_001"
    assert records[0].decision == "rejected"
    assert "Quá loãng / Cliché" in records[0].reason
    assert records[0].tags == ["quá loãng / cliché", "hook yếu"]
