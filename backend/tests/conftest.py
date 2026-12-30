from __future__ import annotations

import shutil
import socket
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_SESSION_ISOLATION_ROOT: Path | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Redirect paths and boot DB to a session temp dir BEFORE app.core.db is imported."""
    global _SESSION_ISOLATION_ROOT
    _SESSION_ISOLATION_ROOT = Path(tempfile.mkdtemp(prefix="orbitreel_pytest_boot_"))
    data_dir = _SESSION_ISOLATION_ROOT / "data"
    oauth_dir = data_dir / "oauth"
    cache_dir = _SESSION_ISOLATION_ROOT / "cache"
    clip_cache_dir = cache_dir / "clips"
    project_assets_dir = cache_dir / "projects"
    out_dir = _SESSION_ISOLATION_ROOT / "out"
    inbox_dir = _SESSION_ISOLATION_ROOT / "inbox"
    for d in (
        data_dir,
        oauth_dir,
        cache_dir,
        clip_cache_dir,
        project_assets_dir,
        out_dir,
        inbox_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    from app.core import paths as core_paths

    core_paths.DATA_DIR = data_dir
    core_paths.OAUTH_DIR = oauth_dir
    core_paths.CACHE_DIR = cache_dir
    core_paths.CLIP_CACHE_DIR = clip_cache_dir
    core_paths.PROJECT_ASSETS_DIR = project_assets_dir
    core_paths.OUT_DIR = out_dir
    core_paths.INBOX_DIR = inbox_dir
    core_paths.RUNTIME_DIRS = (
        data_dir,
        oauth_dir,
        cache_dir,
        clip_cache_dir,
        project_assets_dir,
        out_dir,
        inbox_dir,
        core_paths.ASSETS_DIR,
        core_paths.FONT_DIR,
        core_paths.MUSIC_DIR,
        core_paths.SFX_DIR,
    )

    from app.core.config import get_settings

    settings = get_settings()
    settings.data_dir = data_dir
    settings.cache_dir = cache_dir
    settings.out_dir = out_dir
    settings.inbox_dir = inbox_dir
    settings.project_assets_dir = project_assets_dir

    # Ensure boot DB schema exists in temp dir before any module touches SessionLocal
    from app.core.db import engine as boot_engine
    from app.models import Base

    Base.metadata.create_all(boot_engine)


def pytest_unconfigure(config: pytest.Config) -> None:
    global _SESSION_ISOLATION_ROOT
    try:
        from app.core.db import engine as boot_engine

        boot_engine.dispose()
    except Exception:
        pass
    if _SESSION_ISOLATION_ROOT is not None:
        shutil.rmtree(_SESSION_ISOLATION_ROOT, ignore_errors=True)
        _SESSION_ISOLATION_ROOT = None


@pytest.fixture(autouse=True)
def _isolate_runtime_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Isolate DATA_DIR, OUT_DIR, DB, locks, state, threads, and outbound network per test."""
    from app import bootstrap, main
    from app.core import db as core_db
    from app.core import paths as core_paths
    from app.core.config import get_settings
    from app.models import Base
    from app.publishers import youtube as yt_pub
    from app.render import thread as render_thread
    from app.services import (
        autopilot_12h,
        flow_research_sources,
        maintenance,
        production_engine,
        scheduler,
        studio,
    )

    iso_root = tmp_path / "iso_runtime"
    data_dir = iso_root / "data"
    oauth_dir = data_dir / "oauth"
    cache_dir = iso_root / "cache"
    clip_cache_dir = cache_dir / "clips"
    project_assets_dir = cache_dir / "projects"
    out_dir = iso_root / "out"
    inbox_dir = iso_root / "inbox"
    for d in (
        data_dir,
        oauth_dir,
        cache_dir,
        clip_cache_dir,
        project_assets_dir,
        out_dir,
        inbox_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Per-test isolated SQLite DB
    db_file = data_dir / "app.db"
    iso_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(iso_engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cur = dbapi_connection.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA busy_timeout=30000;")
            cur.execute("PRAGMA foreign_keys=ON;")
        finally:
            cur.close()

    Base.metadata.create_all(iso_engine)
    iso_session_factory = sessionmaker(
        bind=iso_engine, autoflush=False, expire_on_commit=False, future=True
    )

    monkeypatch.setattr(core_db, "engine", iso_engine)
    monkeypatch.setattr(core_db, "SessionLocal", iso_session_factory)
    for mod in (
        bootstrap,
        yt_pub,
        render_thread,
        autopilot_12h,
        flow_research_sources,
        production_engine,
        scheduler,
        studio,
    ):
        if hasattr(mod, "SessionLocal"):
            monkeypatch.setattr(mod, "SessionLocal", iso_session_factory)

    monkeypatch.setattr(
        production_engine.ProductionEngine.__init__,
        "__defaults__",
        (iso_session_factory, None, None, 300),
    )

    # 2. Isolate paths and Settings
    monkeypatch.setattr(core_paths, "DATA_DIR", data_dir)
    monkeypatch.setattr(core_paths, "OAUTH_DIR", oauth_dir)
    monkeypatch.setattr(core_paths, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(core_paths, "CLIP_CACHE_DIR", clip_cache_dir)
    monkeypatch.setattr(core_paths, "PROJECT_ASSETS_DIR", project_assets_dir)
    monkeypatch.setattr(core_paths, "OUT_DIR", out_dir)
    monkeypatch.setattr(core_paths, "INBOX_DIR", inbox_dir)
    monkeypatch.setattr(
        core_paths,
        "RUNTIME_DIRS",
        (
            data_dir,
            oauth_dir,
            cache_dir,
            clip_cache_dir,
            project_assets_dir,
            out_dir,
            inbox_dir,
            core_paths.ASSETS_DIR,
            core_paths.FONT_DIR,
            core_paths.MUSIC_DIR,
            core_paths.SFX_DIR,
        ),
    )

    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setattr(settings, "cache_dir", cache_dir)
    monkeypatch.setattr(settings, "out_dir", out_dir)
    monkeypatch.setattr(settings, "inbox_dir", inbox_dir)
    monkeypatch.setattr(settings, "project_assets_dir", project_assets_dir)

    monkeypatch.setattr(autopilot_12h, "DATA_DIR", data_dir)
    monkeypatch.setattr(autopilot_12h, "OUT_DIR", out_dir)
    monkeypatch.setattr(autopilot_12h, "STATE_PATH", data_dir / "autopilot_12h_state.json")
    monkeypatch.setattr(autopilot_12h, "LOCK_PATH", data_dir / "autopilot_12h.lock")
    monkeypatch.setattr(maintenance, "DATA_DIR", data_dir)

    # 3. Block background scheduler/worker daemon threads from app lifespan by default
    monkeypatch.setattr(main, "start_scheduler", lambda: None)
    monkeypatch.setattr(main, "stop_scheduler", lambda: None)
    if hasattr(studio, "start_studio_worker"):
        monkeypatch.setattr(studio, "start_studio_worker", lambda: None)
    if hasattr(render_thread, "start_worker"):
        monkeypatch.setattr(render_thread, "start_worker", lambda: None)

    # 4. Block real outbound network connections (allow loopback only)
    _orig_connect = socket.socket.connect
    _orig_create_connection = socket.create_connection

    def _is_loopback(address: object) -> bool:
        if not isinstance(address, tuple) or not address:
            return True  # e.g. AF_UNIX path
        host = str(address[0] or "").strip().lower()
        return host in {"127.0.0.1", "::1", "localhost", ""}

    def _guarded_connect(self: socket.socket, address: object) -> None:
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(address):
            raise RuntimeError(f"Outbound network blocked in tests: {address}")
        return _orig_connect(self, address)

    def _guarded_create_connection(
        address: tuple[str, int],
        timeout: float | None = socket._GLOBAL_DEFAULT_TIMEOUT,
        source_address: tuple[str, int] | None = None,
        *,
        all_errors: bool = False,
    ) -> socket.socket:
        if not _is_loopback(address):
            raise RuntimeError(f"Outbound network blocked in tests: {address}")
        return _orig_create_connection(
            address,
            timeout=timeout,
            source_address=source_address,
            all_errors=all_errors,
        )

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket, "create_connection", _guarded_create_connection)

    try:
        yield
    finally:
        iso_engine.dispose()


CHANNEL_PAYLOAD: dict[str, object] = {
    "name": "Kênh thử nghiệm",
    "description": "Kênh tạo ra trong test",
    "template": "title_card",
    "voice_enabled": False,
    "music_mood": "calm",
    "source_query": "test pattern",
    "duration_s": 30,
    "accent_color": "#3fb950",
    "active": True,
}


@pytest.fixture()
def engine() -> Iterator[Engine]:
    from app.models import Base

    instance = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(instance, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(instance)
    yield instance
    instance.dispose()


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    with factory() as instance:
        yield instance


@pytest.fixture()
def client(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from app.core.config import get_settings
    from app.core.db import get_session
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "api_auth_token", "test-api-key")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "test-api-key"}) as instance:
        yield instance
    app.dependency_overrides.clear()


@pytest.fixture()
def create_channel(client: TestClient) -> Callable[..., dict[str, object]]:
    def _create(**overrides: object) -> dict[str, object]:
        response = client.post("/api/channels", json={**CHANNEL_PAYLOAD, **overrides})
        assert response.status_code == 201, response.text
        return response.json()

    return _create
