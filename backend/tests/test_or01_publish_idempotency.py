"""OR-01 real-entry tests for YouTube publish idempotency & crash safety."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.db import get_session
from app.main import app
from app.models import (
    Base,
    Channel,
    EditorialAudit,
    Output,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)


def _make_test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return SessionLocal, engine


def _seed_two_identical_outputs(session, tmp_path: Path):
    ch = Channel(
        name="OrbitReel US",
        slug="us-ai-gadgets",
        language="en",
        market_region="US",
        timezone="America/New_York",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    payload = b"ORBITREEL_IDENTICAL_VIDEO_BYTES_FOR_HASH_CHECK"
    expected_sha = hashlib.sha256(payload).hexdigest()

    f1 = tmp_path / "video_a.mp4"
    f2 = tmp_path / "video_b.mp4"
    f1.write_bytes(payload)
    f2.write_bytes(payload)

    o1 = Output(
        channel_id=ch.id,
        path=str(f1),
        caption_text="Test 1",
        hashtags=["#shorts"],
        duration_s=15.0,
        contains_synthetic_media=True,
        status="draft",
    )
    o2 = Output(
        channel_id=ch.id,
        path=str(f2),
        caption_text="Test 2",
        hashtags=["#shorts"],
        duration_s=15.0,
        contains_synthetic_media=True,
        status="draft",
    )
    session.add_all([o1, o2])
    session.commit()
    session.refresh(o1)
    session.refresh(o2)

    p1 = ProductionProject(
        channel_id=ch.id,
        output_id=o1.id,
        title="Algorithm Race #1",
        status=ProjectStatus.APPROVED.value,
        language="en",
        contains_synthetic_media=True,
    )
    p2 = ProductionProject(
        channel_id=ch.id,
        output_id=o2.id,
        title="Algorithm Race #1 Re-render",
        status=ProjectStatus.APPROVED.value,
        language="en",
        contains_synthetic_media=True,
    )
    session.add_all([p1, p2])
    session.flush()
    session.add_all(
        [
            EditorialAudit(
                project_id=p1.id,
                stage="human_review",
                decision="human_approved",
                reasoning="OR-01 test seed",
                content_sha256=expected_sha,
            ),
            EditorialAudit(
                project_id=p2.id,
                stage="human_review",
                decision="human_approved",
                reasoning="OR-01 test seed",
                content_sha256=expected_sha,
            ),
        ]
    )
    session.commit()
    session.refresh(p1)
    session.refresh(p2)
    return ch, p1, p2, o1, o2, expected_sha


class _DummyCreds:
    expired = False
    refresh_token = None


def _make_fake_youtube(insert_counter: dict[str, int], *, crash_after_insert: bool = False):
    class _FakeInsertReq:
        def __init__(self):
            self.resumable_uri = "https://upload.youtube.com/session/123"

        def next_chunk(self):
            insert_counter["count"] += 1
            if crash_after_insert:
                raise RuntimeError("simulated crash after insert")
            return None, {"id": f"yt_vid_{insert_counter['count']}"}

    class _FakeVideos:
        def insert(self, **_kwargs):
            return _FakeInsertReq()

    class _FakeYouTube:
        def videos(self):
            return _FakeVideos()

    return _FakeYouTube()


def test_publish_route_blocks_duplicate_content_hash_with_409(
    monkeypatch,
    tmp_path: Path,
) -> None:
    SessionLocal, engine = _make_test_db()
    insert_counter = {"count": 0}

    monkeypatch.setattr("app.publishers.youtube._load_credentials", lambda _cid: _DummyCreds())
    monkeypatch.setattr(
        "app.publishers.youtube.build",
        lambda *_a, **_kw: _make_fake_youtube(insert_counter),
    )
    monkeypatch.setattr("app.api.routes.youtube.is_channel_connected", lambda _cid: True)
    monkeypatch.setattr("app.publishers.youtube.MediaFileUpload", lambda *a, **kw: object())

    with SessionLocal() as db:
        ch, p1, p2, o1, o2, expected_sha = _seed_two_identical_outputs(db, tmp_path)
        p1_id, p2_id, o1_id = p1.id, p2.id, o1.id

    def _override_session():
        with SessionLocal() as s:
            yield s

    monkeypatch.setattr(get_settings(), "api_auth_token", "test-api-key")
    app.dependency_overrides[get_session] = _override_session
    try:
        client = TestClient(app, headers={"X-API-Key": "test-api-key"})
        r1 = client.post(f"/api/youtube/publish/{p1_id}", json={"dry_run": False})
        assert r1.status_code == 200, r1.text
        assert insert_counter["count"] == 1

        with SessionLocal() as db:
            rec = db.scalar(
                select(PublishRecord).where(PublishRecord.output_id == o1_id)
            )
            assert rec is not None
            assert rec.content_sha256 == expected_sha
            assert rec.contains_synthetic_media is True

        r2 = client.post(f"/api/youtube/publish/{p2_id}", json={"dry_run": False})
        assert r2.status_code == 409, r2.text
        assert insert_counter["count"] == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_publish_route_crash_after_insert_does_not_reupload(
    monkeypatch,
    tmp_path: Path,
) -> None:
    SessionLocal, engine = _make_test_db()
    insert_counter = {"count": 0}

    monkeypatch.setattr("app.publishers.youtube._load_credentials", lambda _cid: _DummyCreds())
    monkeypatch.setattr(
        "app.publishers.youtube.build",
        lambda *_a, **_kw: _make_fake_youtube(insert_counter, crash_after_insert=True),
    )
    monkeypatch.setattr("app.api.routes.youtube.is_channel_connected", lambda _cid: True)
    monkeypatch.setattr("app.publishers.youtube.MediaFileUpload", lambda *a, **kw: object())

    with SessionLocal() as db:
        _ch, p1, _p2, o1, _o2, expected_sha = _seed_two_identical_outputs(db, tmp_path)
        p1_id, o1_id = p1.id, o1.id

    def _override_session():
        with SessionLocal() as s:
            yield s

    monkeypatch.setattr(get_settings(), "api_auth_token", "test-api-key")
    app.dependency_overrides[get_session] = _override_session
    try:
        client = TestClient(app, headers={"X-API-Key": "test-api-key"})
        r1 = client.post(f"/api/youtube/publish/{p1_id}", json={"dry_run": False})
        assert r1.status_code == 200
        assert insert_counter["count"] == 1

        with SessionLocal() as db:
            rec = db.scalar(
                select(PublishRecord).where(PublishRecord.output_id == o1_id)
            )
            assert rec is not None
            assert rec.content_sha256 == expected_sha
            assert rec.status in ("uploading", "needs_reconcile")

        r2 = client.post(f"/api/youtube/publish/{p1_id}", json={"dry_run": False})
        assert r2.status_code == 409, r2.text
        assert insert_counter["count"] == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_schedule_youtube_publish_for_project_persists_hash_and_blocks_duplicate(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from app.services.studio_publish import (
        DuplicatePublishError,
        schedule_youtube_publish_for_project,
    )

    SessionLocal, engine = _make_test_db()
    insert_counter = {"count": 0}

    monkeypatch.setattr("app.publishers.youtube._load_credentials", lambda _cid: _DummyCreds())
    monkeypatch.setattr(
        "app.publishers.youtube.build",
        lambda *_a, **_kw: _make_fake_youtube(insert_counter),
    )
    monkeypatch.setattr("app.services.studio_publish.is_channel_connected", lambda _cid: True)
    monkeypatch.setattr("app.publishers.youtube.MediaFileUpload", lambda *a, **kw: object())

    with SessionLocal() as db:
        ch, p1, p2, o1, o2, expected_sha = _seed_two_identical_outputs(db, tmp_path)
        rec1 = schedule_youtube_publish_for_project(
            session=db,
            project=p1,
            channel=ch,
            output=o1,
            caption_text="cap 1",
            hashtags=["#shorts"],
            thumbnail_path=None,
            buffer_hours=2,
        )
        assert rec1.content_sha256 == expected_sha
        assert rec1.contains_synthetic_media is True
        assert insert_counter["count"] == 1

        raised = False
        try:
            schedule_youtube_publish_for_project(
                session=db,
                project=p2,
                channel=ch,
                output=o2,
                caption_text="cap 2",
                hashtags=["#shorts"],
                thumbnail_path=None,
                buffer_hours=2,
            )
        except DuplicatePublishError:
            raised = True
        assert raised is True
        assert insert_counter["count"] == 1

    engine.dispose()
