"""S1-4: Safety defaults (experiment_upload_dry_run=True, brand_safety_score=0)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import edge_tts
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import (
    Channel,
    CreativeIdea,
    EditorialAudit,
    Job,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers import youtube as yt_pub
from app.services.experiment_worker import (
    advance_approved_experiment_job,
    build_experiment_worker,
    enqueue_experiment_job,
)
from app.services.ideas_bank import seed_ideas_into_db
from app.services.production_engine import ProductionState


def test_experiment_upload_dry_run_default_true_and_seed_score_zero(session: Session) -> None:
    assert get_settings().experiment_upload_dry_run is True

    ch = Channel(name="S1-4 US", slug="s1-4-us", niche="math", market_region="US", language="en")
    session.add(ch)
    session.commit()
    session.refresh(ch)

    assert seed_ideas_into_db(session, ch.id) == 24
    ideas = session.scalars(select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)).all()
    assert len(ideas) == 24
    assert all(i.brand_safety_score == 0 for i in ideas)


def test_experiment_worker_uploads_as_simulated_by_default(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = Channel(
        name="S1-4 Worker",
        slug="s1-4-worker",
        niche="math",
        market_region="US",
        language="en",
        timezone="America/New_York",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    assert seed_ideas_into_db(session, ch.id) == 24
    idea = next(
        i
        for i in session.scalars(select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)).all()
        if (i.simulation_spec_json or {}).get("code") == "P3"
    )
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
    idea.simulation_spec_json = {
        **(idea.simulation_spec_json or {}),
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
        "voice_enabled": True,
    }
    session.commit()

    def _forbid_youtube_build(*_a, **_kw):
        raise AssertionError("youtube.build MUST NOT be called when experiment_upload_dry_run=True")

    monkeypatch.setattr(yt_pub, "build", _forbid_youtube_build)

    job = enqueue_experiment_job(session, channel_id=ch.id, idea_id=idea.id, seed=101)
    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    worker = build_experiment_worker(session_factory=factory, output_root=tmp_path / "out")
    for _ in range(4):
        assert worker.run_once() == job.id

    session.expire_all()
    proj = session.scalar(
        select(ProductionProject).where(ProductionProject.channel_id == ch.id).limit(1)
    )
    assert proj is not None
    from app.models import Output

    out = session.get(Output, proj.output_id)
    assert out is not None
    proj.status = ProjectStatus.APPROVED.value
    proj.qa_report = {
        **(proj.qa_report or {}),
        "editorial_decision": "human_approved",
        "human_approved_sha256": out.content_sha256,
    }
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="S1-4 test",
            content_sha256=out.content_sha256,
        )
    )
    session.commit()
    advance_approved_experiment_job(session, proj.id)

    for _ in range(2):
        assert worker.run_once() == job.id

    session.expire_all()
    j = session.get(Job, job.id)
    assert j is not None and j.step_state == ProductionState.SCHEDULED.value
    rec = session.scalar(
        select(PublishRecord).where(PublishRecord.project_id == proj.id).limit(1)
    )
    assert rec is not None and rec.status == "simulated"
