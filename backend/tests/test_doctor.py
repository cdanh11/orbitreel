from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.routes import doctor as doctor_route
from app.core.config import get_settings

ALWAYS_PRESENT_KEYS = {
    "python",
    "ffmpeg",
    "ffprobe",
    "pixabay",
    "coverr",
    "pexels",
    "writable",
    "disk",
    "fonts",
    "music",
    "database",
}


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_doctor_report_shape(client: TestClient) -> None:
    body = client.get("/api/doctor").json()

    assert body["overall"] in {"ok", "warn", "fail"}
    assert ALWAYS_PRESENT_KEYS <= {check["key"] for check in body["checks"]}
    assert set(body["counts"]) == {"ok", "warn", "fail"}
    assert sum(body["counts"].values()) == len(body["checks"])
    for check in body["checks"]:
        assert check["status"] in {"ok", "warn", "fail"}
        assert check["label"]
        assert check["detail"]


def test_doctor_reports_configured_keys(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "pixabay_api_key", "pixabay-key")
    monkeypatch.setattr(settings, "coverr_api_key", "coverr-key")
    monkeypatch.setattr(settings, "pexels_api_key", "")

    checks = {check["key"]: check for check in client.get("/api/doctor").json()["checks"]}
    assert checks["pixabay"]["status"] == "ok"
    assert checks["coverr"]["status"] == "ok"
    assert checks["pexels"]["status"] == "warn"
    assert "Pexels" in checks["pexels"]["label"]


def test_doctor_overall_fails_when_a_check_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        doctor_route,
        "_check_python",
        lambda: doctor_route._item("python", "Python", "fail", "cố ý fail trong test"),
    )

    body = client.get("/api/doctor").json()
    assert body["overall"] == "fail"
    assert body["counts"]["fail"] >= 1


def test_doctor_warns_when_music_library_is_empty(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "music-trong"
    empty.mkdir()
    monkeypatch.setattr(doctor_route, "MUSIC_DIR", empty)

    checks = {check["key"]: check for check in client.get("/api/doctor").json()["checks"]}
    assert checks["music"]["status"] == "warn"
