"""OR-06: End-to-end experiment worker test (mode isolation, review pause, crash/restart)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import edge_tts
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Channel,
    CreativeFingerprint,
    CreativeIdea,
    EditorialAudit,
    Job,
    JobMode,
    JobStatus,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers import youtube as yt_pub
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.ideas_bank import seed_ideas_into_db
from app.services.production_engine import ProductionState


def test_experiment_worker_ignores_legacy_render_thread_jobs(
    session: Session, tmp_path: Path
) -> None:
    ch = Channel(name="Legacy Ch", slug="legacy-ch", niche="asmr")
    session.add(ch)
    session.flush()
    legacy_job = Job(
        channel_id=ch.id,
        mode=JobMode.AUTO.value,
        status=JobStatus.QUEUED.value,
        step_state=ProductionState.PLANNED.value,
    )
    session.add(legacy_job)
    session.commit()

    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    worker = build_experiment_worker(session_factory=factory, output_root=tmp_path / "out")
    assert worker.run_once() is None

    session.refresh(legacy_job)
    assert legacy_job.step_state == ProductionState.PLANNED.value
    assert legacy_job.status == JobStatus.QUEUED.value


def test_experiment_pipeline_e2e_pause_at_review_and_crash_restart_at_every_state(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = Channel(
        name="OR-06 JP",
        slug="or06-jp",
        niche="math",
        market_region="JP",
        language="ja",
        timezone="Asia/Tokyo",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    assert seed_ideas_into_db(session, ch.id) == 24
    p3_idea = session.scalar(
        select(CreativeIdea).where(CreativeIdea.channel_id == ch.id).order_by(CreativeIdea.id.asc())
    )
    # Pick P3 specifically
    all_ideas = session.scalars(select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)).all()
    p3_idea = next(i for i in all_ideas if (i.simulation_spec_json or {}).get("code") == "P3")
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    mp3_bytes = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.2",
            "-f",
            "mp3",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    ).stdout

    class _FakeComm:
        def __init__(self, *_a, **_kw) -> None:
            pass

        async def stream(self):
            yield {"type": "audio", "data": mp3_bytes}

    monkeypatch.setattr(edge_tts, "Communicate", _FakeComm)
    p3_idea.simulation_spec_json = {
        **(p3_idea.simulation_spec_json or {}),
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
        "voice_enabled": True,
        "ja_reviewed": True,
    }
    session.commit()

    job = enqueue_experiment_job(
        session,
        channel_id=ch.id,
        idea_id=p3_idea.id,
        seed=101,
        idempotency_key="or06-p3-seed101",
    )
    job_id = job.id
    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)

    # Simulate kill/restart before EVERY step: PLANNED -> AWAITING_REVIEW
    expected_states = [
        ProductionState.SCRIPTED.value,
        ProductionState.RENDERED.value,
        ProductionState.QA_PASSED.value,
        ProductionState.AWAITING_REVIEW.value,
    ]
    for idx, expected_state in enumerate(expected_states, start=1):
        fresh_worker = build_experiment_worker(
            session_factory=factory,
            worker_id=f"or06-w-{idx}",
            output_root=tmp_path / "exp_out",
        )
        assert fresh_worker.run_once() == job_id
        session.expire_all()
        j = session.get(Job, job_id)
        assert j is not None
        assert j.step_state == expected_state

    # Worker MUST stop at AWAITING_REVIEW (cannot auto-approve or auto-upload)
    stopped_worker = build_experiment_worker(
        session_factory=factory,
        worker_id="or06-w-stop",
        output_root=tmp_path / "exp_out",
    )
    assert stopped_worker.run_once() is None

    proj = session.scalar(
        select(ProductionProject).where(ProductionProject.channel_id == ch.id).limit(1)
    )
    assert proj is not None
    assert proj.status == ProjectStatus.AWAITING_REVIEW.value
    audit = session.scalar(
        select(EditorialAudit)
        .where(EditorialAudit.project_id == proj.id)
        .order_by(EditorialAudit.id.desc())
        .limit(1)
    )
    assert audit is not None
    assert audit.decision == "needs_review"

    # Human approves via FIX-1 / FIX-5 route
    monkeypatch.setattr(get_settings(), "api_auth_token", "or06-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "or06-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Đã kiểm P3 Galton khớp 22.6%"},
        )
        assert app_resp.status_code == 200, app_resp.text
    app.dependency_overrides.clear()

    session.expire_all()
    j = session.get(Job, job_id)
    assert j is not None and j.step_state == ProductionState.APPROVED.value

    # Mock ONLY YouTube boundary for upload -> scheduled
    insert_calls = 0

    class _FakeInsertReq:
        resumable_uri = "https://upload.example/resumable/or06"

        def next_chunk(self):
            return None, {"id": "yt_or06_p3"}

    class _FakeVideos:
        def insert(self, **_kw):
            nonlocal insert_calls
            insert_calls += 1
            return _FakeInsertReq()

    class _FakeYT:
        def videos(self):
            return _FakeVideos()

    monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
    monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: _FakeYT())
    monkeypatch.setattr(get_settings(), "experiment_upload_dry_run", False)

    for idx, expected_state in enumerate(
        [ProductionState.UPLOADING.value, ProductionState.SCHEDULED.value], start=5
    ):
        fresh_worker = build_experiment_worker(
            session_factory=factory,
            worker_id=f"or06-w-{idx}",
            output_root=tmp_path / "exp_out",
        )
        assert fresh_worker.run_once() == job_id
        session.expire_all()
        j = session.get(Job, job_id)
        assert j is not None
        assert j.step_state == expected_state

    # Re-running worker after SCHEDULED must NOT re-upload
    after_worker = build_experiment_worker(
        session_factory=factory,
        worker_id="or06-w-after",
        output_root=tmp_path / "exp_out",
    )
    assert after_worker.run_once() is None
    assert insert_calls == 1

    pub_rec = session.scalar(
        select(PublishRecord).where(PublishRecord.project_id == proj.id).limit(1)
    )
    assert pub_rec is not None
    assert pub_rec.status == "scheduled"
    assert pub_rec.remote_video_id == "yt_or06_p3"

    fp = session.scalar(
        select(CreativeFingerprint).where(CreativeFingerprint.project_id == proj.id).limit(1)
    )
    assert fp is not None
