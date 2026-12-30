"""OR-03 real-entry tests for default-deny write authentication across all /api routes."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


def _iter_mutating_api_routes(app_instance) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    paths = app_instance.openapi().get("paths", {})
    for raw_path, methods_map in sorted(paths.items()):
        if not raw_path.startswith("/api/"):
            continue
        for method in sorted(methods_map.keys()):
            m_up = method.upper()
            if m_up in {"POST", "PUT", "PATCH", "DELETE"}:
                concrete_path = re.sub(r"\{[^}]+\}", "1", raw_path)
                found.append((m_up, concrete_path))
    return found


def test_all_mutating_api_routes_reject_unauthenticated_when_token_unset(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "")
    if hasattr(settings, "allow_insecure_dev"):
        monkeypatch.setattr(settings, "allow_insecure_dev", False)

    app_instance = create_app()
    mutating = _iter_mutating_api_routes(app_instance)
    assert len(mutating) >= 40

    client = TestClient(app_instance)
    unprotected: list[str] = []
    for method, path in mutating:
        resp = client.request(method, path)
        if resp.status_code not in (401, 403):
            unprotected.append(f"{method} {path} -> {resp.status_code}")
            if len(unprotected) >= 10:
                break

    assert unprotected == [], f"Unprotected mutating routes: {unprotected}"


def test_mutating_routes_require_matching_token_when_configured(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "super-secret-or03")
    if hasattr(settings, "allow_insecure_dev"):
        monkeypatch.setattr(settings, "allow_insecure_dev", False)

    app_instance = create_app()
    client = TestClient(app_instance)

    r_no_key = client.post("/api/channels", json={"name": "X"})
    assert r_no_key.status_code == 401

    r_bad_key = client.post(
        "/api/channels",
        json={"name": "X"},
        headers={"X-API-Key": "wrong-key"},
    )
    assert r_bad_key.status_code == 401

    # Valid key passes auth (validation/DB may return 422/500, but NOT 401/403)
    r_ok = client.post(
        "/api/channels",
        json={},
        headers={"X-API-Key": "super-secret-or03"},
    )
    assert r_ok.status_code not in (401, 403)


def test_explicit_allow_insecure_dev_permits_local_dev_without_token(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "")
    assert hasattr(settings, "allow_insecure_dev")
    monkeypatch.setattr(settings, "allow_insecure_dev", True)

    app_instance = create_app()
    client = TestClient(app_instance)
    resp = client.post("/api/channels", json={})
    assert resp.status_code not in (401, 403)
