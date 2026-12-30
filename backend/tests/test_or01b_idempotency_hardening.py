"""OR-01b: YouTubePublisher routing, pre-commit uploading, reconcile, and concurrency tests."""

from __future__ import annotations

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Base,
    Channel,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers import youtube as yt_pub
from app.publishers.youtube import YouTubePublisher


def _make_file_session_factory(db_path: Path):
    eng = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA busy_timeout=30000;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    Base.metadata.create_all(eng)
    return eng, sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)


def _seed_approved_project(
    session: Session,
    tmp_path: Path,
    *,
    video_bytes: bytes = b"or01b-video-bytes",
) -> tuple[Channel, ProductionProject, Output, str]:
    video_file = tmp_path / "or01b_video.mp4"
    video_file.write_bytes(video_bytes)
    expected_sha = hashlib.sha256(video_bytes).hexdigest()

    ch = Channel(
        name="OR-01b US",
        slug="or01b-us",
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
        duration_s=20.0,
        status=OutputStatus.PICKED.value,
        content_sha256=expected_sha,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="OR-01b Hardening Video",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        social_package={
            "youtube": {
                "title": "OR-01b Hardening Video",
                "caption": "Test description",
                "hashtags": ["tech"],
            }
        },
        qa_report={"editorial_decision": "passed"},
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="OR-01b test seed",
            content_sha256=expected_sha,
        )
    )
    session.commit()
    session.refresh(ch)
    session.refresh(out)
    session.refresh(proj)
    return ch, proj, out, expected_sha


def test_youtube_publisher_cannot_bypass_idempotency(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch, proj, out, _sha = _seed_approved_project(session, tmp_path)
    insert_calls = 0

    class _FakeInsertReq:
        resumable_uri = "https://upload.example/resumable/or01b"

        def next_chunk(self):
            return None, {"id": "yt_pub_01b"}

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

    pub = YouTubePublisher()
    # Calling without _session/_project MUST NOT bypass idempotency or call insert
    no_ctx_res = pub.publish(out, {"_channel": ch, "youtube": {"title": "Bypass attempt"}})
    assert no_ctx_res.success is False
    assert insert_calls == 0

    # Calling with _session/_project routes through publish_project_output_idempotent
    first = pub.publish(
        out,
        {
            "_channel": ch,
            "_session": session,
            "_project": proj,
            "youtube": {"title": "OR-01b Hardening Video", "caption": "Desc"},
        },
    )
    assert first.success is True
    assert insert_calls == 1

    # Second call with same output/content_sha256 is blocked
    second = pub.publish(
        out,
        {
            "_channel": ch,
            "_session": session,
            "_project": proj,
            "youtube": {"title": "OR-01b Hardening Video", "caption": "Desc"},
        },
    )
    assert second.success is False
    assert insert_calls == 1


def test_uploading_record_committed_before_youtube_insert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "or01b_precommit.db"
    eng, factory = _make_file_session_factory(db_path)
    try:
        with factory() as s:
            ch, proj, out, expected_sha = _seed_approved_project(s, tmp_path)

        seen_in_fresh_session: list[tuple[str, str | None]] = []

        class _FakeInsertReq:
            resumable_uri = "https://upload.example/resumable/precommit"

            def next_chunk(self):
                return None, {"id": "yt_precommit_1"}

        class _FakeVideos:
            def insert(self, **_kw):
                # Open a brand-new independent session to prove 'uploading' was ALREADY committed
                with factory() as fresh_db:
                    recs = fresh_db.scalars(
                        select(PublishRecord).where(
                            PublishRecord.channel_id == ch.id,
                            PublishRecord.content_sha256 == expected_sha,
                        )
                    ).all()
                    for r in recs:
                        seen_in_fresh_session.append((r.status, r.content_sha256))
                return _FakeInsertReq()

        class _FakeYT:
            def videos(self):
                return _FakeVideos()

        monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
        monkeypatch.setattr(yt_pub, "is_channel_connected", lambda _cid: True)
        monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: _FakeYT())
        monkeypatch.setattr(get_settings(), "api_auth_token", "or01b-token")

        app = create_app()
        with factory() as req_session:
            app.dependency_overrides[get_session] = lambda: req_session
            with TestClient(app, headers={"X-API-Key": "or01b-token"}) as client:
                resp = client.post(
                    f"/api/youtube/publish/{proj.id}",
                    json={"dry_run": False, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
                )
        app.dependency_overrides.clear()

        assert resp.status_code == 200, resp.text
        assert seen_in_fresh_session == [("uploading", expected_sha)]
    finally:
        eng.dispose()


def test_network_error_after_sending_data_transitions_to_needs_reconcile(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch, proj, out, _sha = _seed_approved_project(session, tmp_path)
    insert_calls = 0

    class _FakeInsertReq:
        def __init__(self) -> None:
            self.resumable_uri = "https://upload.example/resumable/chunked"
            self._chunks = 0

        def next_chunk(self):
            self._chunks += 1
            if self._chunks == 1:
                return SimpleNamespace(progress=lambda: 0.5), None
            raise ConnectionError("network drop after partial upload")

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
    monkeypatch.setattr(get_settings(), "api_auth_token", "or01b-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "or01b-token"}) as client:
        resp1 = client.post(
            f"/api/youtube/publish/{proj.id}",
            json={"dry_run": False, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
        )
        assert resp1.status_code == 200, resp1.text
        assert resp1.json()["status"] == "needs_reconcile"

        resp2 = client.post(
            f"/api/youtube/publish/{proj.id}",
            json={"dry_run": False, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
        )
        assert resp2.status_code == 409, resp2.text
    app.dependency_overrides.clear()
    assert insert_calls == 1


def test_concurrent_publish_requests_execute_single_insert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "or01b_concurrent.db"
    eng, factory = _make_file_session_factory(db_path)
    try:
        with factory() as s:
            _ch, proj, _out, _sha = _seed_approved_project(s, tmp_path)
            proj_id = proj.id

        insert_lock = threading.Lock()
        insert_calls = 0

        class _FakeInsertReq:
            resumable_uri = "https://upload.example/resumable/conc"

            def next_chunk(self):
                return None, {"id": "yt_conc_1"}

        class _FakeVideos:
            def insert(self, **_kw):
                nonlocal insert_calls
                with insert_lock:
                    insert_calls += 1
                time.sleep(0.05)
                return _FakeInsertReq()

        class _FakeYT:
            def videos(self):
                return _FakeVideos()

        monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
        monkeypatch.setattr(yt_pub, "is_channel_connected", lambda _cid: True)
        monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: _FakeYT())
        monkeypatch.setattr(get_settings(), "api_auth_token", "or01b-token")

        barrier = threading.Barrier(2)

        def _worker() -> int:
            app = create_app()

            def _override_session():
                with factory() as worker_session:
                    yield worker_session

            app.dependency_overrides[get_session] = _override_session
            with TestClient(app, headers={"X-API-Key": "or01b-token"}) as client:
                barrier.wait(timeout=5)
                resp = client.post(
                    f"/api/youtube/publish/{proj_id}",
                    json={"dry_run": False, "scheduled_publish_at": "2027-01-05T15:00:00Z"},
                )
            app.dependency_overrides.clear()
            return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker)
            f2 = pool.submit(_worker)
            statuses = sorted([f1.result(timeout=10), f2.result(timeout=10)])

        assert statuses == [200, 409]
        assert insert_calls == 1
    finally:
        eng.dispose()
