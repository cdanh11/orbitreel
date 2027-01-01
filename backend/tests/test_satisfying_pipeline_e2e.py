"""Fail-before -> pass-after E2E tests for the satisfying physics pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import satisfying as satisfying_cli
from app.core import db as core_db
from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Channel,
    CreativeIdea,
    EditorialAudit,
    Job,
    JobMode,
    Output,
    ProductionProject,
    ProjectStatus,
)
from app.render.formats import list_formats
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.production_engine import ProductionState


def test_worker_satisfying_pipeline_e2e_and_fail_closed_qa(
    session: Session, tmp_path: Path
) -> None:
    ch = Channel(
        name="Satisfying Worker US",
        slug="satisfying-worker-us",
        niche="satisfying",
        market_region="US",
        language="en",
        timezone="America/New_York",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    idea = CreativeIdea(
        channel_id=ch.id,
        pillar="satisfying",
        title="Pendulum Wave Chimes",
        hook_question="Harmonic phase sync",
        hypothesis="240Hz pendulum wave",
        simulation_spec_json={
            "template": "pendulum_wave_chimes",
            "width": 360,
            "height": 640,
            "fps": 30,
            "duration_s": 8.0,
        },
        status="idea",
    )
    session.add(idea)
    session.commit()
    session.refresh(idea)

    job = enqueue_experiment_job(session, channel_id=ch.id, idea_id=idea.id, seed=42)
    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    worker = build_experiment_worker(session_factory=factory, output_root=tmp_path / "out")

    for _ in range(10):
        ran = worker.run_once()
        if ran is None:
            break

    session.expire_all()
    refreshed_job = session.get(Job, job.id)
    assert refreshed_job is not None
    assert refreshed_job.step_state == ProductionState.AWAITING_REVIEW.value

    proj = session.scalar(
        select(ProductionProject).where(ProductionProject.channel_id == ch.id)
    )
    assert proj is not None
    assert proj.status == ProjectStatus.AWAITING_REVIEW.value
    assert proj.output_id is not None

    out = session.get(Output, proj.output_id)
    assert out is not None
    assert Path(out.path).is_file()
    assert out.content_sha256

    qa = proj.qa_report or {}
    assert qa.get("qa_type") == "physics_qa"
    assert qa.get("passed") is True
    assert isinstance(qa.get("checks"), dict)
    assert len(qa["checks"]) == 6
    assert isinstance(qa.get("metrics"), dict)
    assert isinstance(qa.get("sim_stats"), dict)

    pkg = proj.social_package or {}
    assert len(pkg.get("title_options") or []) == 3
    assert len(pkg.get("thumbnail_options") or []) == 3
    assert pkg.get("selected_option_index") == 0
    for thumb in pkg["thumbnail_options"]:
        assert Path(thumb).is_file()

    audit = session.scalar(
        select(EditorialAudit).where(EditorialAudit.project_id == proj.id)
    )
    assert audit is not None
    assert audit.decision == "needs_review"

    # Fail-closed check: if QA failed, handle_rendered must raise RuntimeError
    proj.qa_report = {**qa, "passed": False, "failures": ["forced_failure"]}
    refreshed_job.step_state = ProductionState.RENDERED.value
    session.commit()
    with pytest.raises(RuntimeError, match=r"(?i)qa"):
        worker._handlers[ProductionState.RENDERED](session, refreshed_job)


def test_satisfying_cli_plan_produce_weekly_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(satisfying_cli, "SessionLocal", core_db.SessionLocal)
    monkeypatch.setattr(get_settings(), "out_dir", tmp_path / "cli_out")

    assert satisfying_cli.main(["plan", "--market", "US"]) == 0
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out["variant"] in {f.name for f in list_formats()}
    assert plan_out["analytics_status"] == "insufficient_data"

    assert (
        satisfying_cli.main(
            [
                "produce",
                "--market",
                "US",
                "--preferred-variant",
                "pendulum_wave_chimes",
                "--seed",
                "77",
                "--width",
                "360",
                "--height",
                "640",
                "--fps",
                "30",
                "--duration-s",
                "8.0",
            ]
        )
        == 0
    )
    produce_out = json.loads(capsys.readouterr().out)
    assert produce_out["dry_run"] is True
    assert produce_out["step_state"] == ProductionState.AWAITING_REVIEW.value

    with core_db.SessionLocal() as s:
        job = s.scalar(
            select(Job).where(Job.mode == JobMode.EXPERIMENT_PIPELINE.value)
        )
        assert job is not None
        assert job.step_state == ProductionState.AWAITING_REVIEW.value

    assert satisfying_cli.main(["weekly-report", "--market", "US"]) == 0
    report_out = json.loads(capsys.readouterr().out)
    assert report_out["total_videos"] >= 1
    assert "pendulum_wave_chimes" in report_out["variants"]


def test_satisfying_api_routes_auth_and_e2e(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "api_auth_token", "sat-e2e-token")
    api_out = tmp_path / "api_out"
    api_out.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(get_settings(), "out_dir", api_out)

    ch = Channel(
        name="Satisfying API US",
        slug="satisfying-api-us",
        niche="satisfying",
        market_region="US",
        language="en",
        timezone="America/New_York",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as unauth_client:
        assert unauth_client.get("/api/projects/satisfying/formats").status_code == 401
        assert (
            unauth_client.post(
                "/api/projects/satisfying/produce",
                json={"channel_id": ch.id},
            ).status_code
            == 401
        )
        assert (
            unauth_client.post(
                "/api/projects/1/select-package",
                json={"option_index": 0},
            ).status_code
            == 401
        )
        assert (
            unauth_client.get(
                f"/api/projects/satisfying/weekly-report?channel_id={ch.id}"
            ).status_code
            == 401
        )

    with TestClient(app, headers={"X-API-Key": "sat-e2e-token"}) as client:
        fmt_resp = client.get("/api/projects/satisfying/formats")
        assert fmt_resp.status_code == 200
        fmt_data = fmt_resp.json()
        assert len(fmt_data["formats"]) == len(list_formats())

        prod_resp = client.post(
            "/api/projects/satisfying/produce",
            json={
                "channel_id": ch.id,
                "preferred_variant": "domino_chain_cascade",
                "seed": 88,
                "width": 360,
                "height": 640,
                "fps": 30,
                "duration_s": 8.0,
            },
        )
        assert prod_resp.status_code == 200
        prod_data = prod_resp.json()
        assert prod_data["step_state"] == ProductionState.AWAITING_REVIEW.value
        assert prod_data["qa_report"]["passed"] is True
        project_id = prod_data["project"]["id"]
        title_opts = prod_data["project"]["social_package"]["title_options"]
        thumb_opts = prod_data["project"]["social_package"]["thumbnail_options"]
        assert len(title_opts) == 3
        assert len(thumb_opts) == 3

        sel_resp = client.post(
            f"/api/projects/{project_id}/select-package",
            json={"option_index": 1},
        )
        assert sel_resp.status_code == 200
        sel_data = sel_resp.json()
        assert sel_data["social_package"]["selected_option_index"] == 1
        assert sel_data["title"] == title_opts[1]
        assert sel_data["social_package"]["youtube"]["title"] == title_opts[1][:100]
        assert sel_data["social_package"]["youtube"]["thumbnail_path"] == thumb_opts[1]

        bad_sel = client.post(
            f"/api/projects/{project_id}/select-package",
            json={"option_index": 99},
        )
        assert bad_sel.status_code == 422

        rep_resp = client.get(
            f"/api/projects/satisfying/weekly-report?channel_id={ch.id}"
        )
        assert rep_resp.status_code == 200
        rep_data = rep_resp.json()
        assert rep_data["channel_id"] == ch.id
        assert rep_data["total_videos"] >= 1
        assert "domino_chain_cascade" in rep_data["variants"]
