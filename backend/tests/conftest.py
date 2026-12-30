from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import Base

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
    monkeypatch.setattr(main, "start_scheduler", lambda: None)
    monkeypatch.setattr(main, "stop_scheduler", lambda: None)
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
