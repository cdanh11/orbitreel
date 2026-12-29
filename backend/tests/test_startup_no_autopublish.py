"""Startup safety tests: verify zero autopilot_12h jobs and zero YouTube uploads on startup."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.main import create_app
from app.models import Base
from app.publishers import youtube as yt_pub
from app.services import scheduler


def test_start_scheduler_registers_zero_autopilot_12h_jobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

    scheduler.stop_scheduler()
    monkeypatch.setattr(scheduler, "SessionLocal", SessionMaker)
    try:
        scheduler.start_scheduler()
        sched = scheduler.get_scheduler()
        assert sched is not None
        jobs = sched.get_jobs()
        assert len(jobs) > 0
        for job in jobs:
            assert "autopilot_12h" not in job.id
            assert "autopilot_12h" not in str(job.func)
            assert "autopilot" not in job.id.lower()
    finally:
        scheduler.stop_scheduler()
        engine.dispose()


def test_create_app_startup_triggers_zero_youtube_upload_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

    settings = get_settings()
    for attr, sub in (
        ("data_dir", "data"),
        ("out_dir", "out"),
        ("cache_dir", "cache"),
        ("music_dir", "assets/music"),
    ):
        p = tmp_path / sub
        p.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, attr, p)

    monkeypatch.setattr(scheduler, "SessionLocal", SessionMaker)
    monkeypatch.setattr("app.main.ensure_default_sfx", lambda: {})
    monkeypatch.setattr("app.main.start_studio_worker", lambda: None)
    monkeypatch.setattr("app.main.stop_studio_worker", lambda: None)

    upload_calls: list[str] = []

    def _forbid_upload(*_args, **_kwargs):
        upload_calls.append("upload_called")
        raise AssertionError("Startup must never trigger YouTube upload calls")

    monkeypatch.setattr(yt_pub, "upload_scheduled_video", _forbid_upload)
    monkeypatch.setattr(yt_pub.YouTubePublisher, "publish", _forbid_upload)

    scheduler.stop_scheduler()
    try:
        app = create_app()
        with TestClient(app):
            assert upload_calls == []
    finally:
        scheduler.stop_scheduler()
        engine.dispose()
