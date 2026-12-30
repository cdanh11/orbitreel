"""FIX-2: Verify 'simulated' PublishRecord does not block real YouTube publish."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Channel,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers import youtube as yt_pub
from app.services.studio_publish import publish_project_output_idempotent


def _seed_project(session: Session, tmp_path: Path) -> tuple[Channel, ProductionProject, Output]:
    video_file = tmp_path / "fix2.mp4"
    payload = b"fix2-video-bytes"
    video_file.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    ch = Channel(
        name="FIX-2 Ch",
        slug="fix2-ch",
        niche="tech",
        market_region="US",
        language="en",
        timezone="America/New_York",
    )
    session.add(ch)
    session.flush()

    out = Output(
        channel_id=ch.id,
        path=str(video_file),
        duration_s=18.0,
        status=OutputStatus.PICKED.value,
        content_sha256=sha,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="FIX-2 Simulated Then Real",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        social_package={"youtube": {"title": "FIX-2 Video", "caption": "Desc", "hashtags": []}},
        qa_report={"editorial_decision": "human_approved", "human_approved_sha256": sha},
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="FIX-2 test",
            content_sha256=sha,
        )
    )
    session.commit()
    session.refresh(ch)
    session.refresh(out)
    session.refresh(proj)
    return ch, proj, out


def test_simulated_record_does_not_block_real_publish_via_route(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch, proj, _out = _seed_project(session, tmp_path)
    insert_calls = 0

    class _FakeInsertReq:
        resumable_uri = "https://upload.example/resumable/fix2"

        def next_chunk(self):
            return None, {"id": "yt_fix2_real_1"}

    class _FakeVideos:
        def insert(self, **_kw):
            nonlocal insert_calls
            insert_calls += 1
            return _FakeInsertReq()

    class _FakeYT:
        def videos(self):
            return _FakeVideos()

    monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
    monkeypatch.setattr(yt_pub, "is_channel_connected", lambda _cid: True)
    monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: _FakeYT())
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix2-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix2-token"}) as client:
        sim_resp = client.post(
            f"/api/youtube/publish/{proj.id}",
            json={"dry_run": True, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
        )
        assert sim_resp.status_code == 200, sim_resp.text
        assert sim_resp.json()["status"] == "simulated"
        assert insert_calls == 0

        real_resp = client.post(
            f"/api/youtube/publish/{proj.id}",
            json={"dry_run": False, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
        )
        assert real_resp.status_code == 200, real_resp.text
        assert real_resp.json()["status"] == "scheduled"
        assert real_resp.json()["remote_video_id"] == "yt_fix2_real_1"
        assert insert_calls == 1
    app.dependency_overrides.clear()


def test_simulated_record_does_not_block_real_publish_via_wrapper(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch, proj, out = _seed_project(session, tmp_path)
    insert_calls = 0

    class _FakeInsertReq:
        resumable_uri = "https://upload.example/resumable/fix2-wrap"

        def next_chunk(self):
            return None, {"id": "yt_fix2_wrap_1"}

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

    sim_rec = publish_project_output_idempotent(
        session=session,
        project=proj,
        channel=ch,
        output=out,
        title="FIX-2 Wrapper",
        description="Desc",
        tags=[],
        scheduled_dt=None,
        dry_run=True,
    )
    assert sim_rec.status == "simulated"
    assert insert_calls == 0

    real_rec = publish_project_output_idempotent(
        session=session,
        project=proj,
        channel=ch,
        output=out,
        title="FIX-2 Wrapper",
        description="Desc",
        tags=[],
        scheduled_dt=None,
        dry_run=False,
    )
    assert real_rec.status == "scheduled"
    assert real_rec.remote_video_id == "yt_fix2_wrap_1"
    assert insert_calls == 1

    statuses = sorted(
        session.scalars(
            select(PublishRecord.status).where(PublishRecord.project_id == proj.id)
        ).all()
    )
    assert statuses == ["scheduled", "simulated"]
