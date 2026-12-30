"""OR-00: Verify pytest runtime isolation (no writes to real data/ or out/, network blocked)."""

from __future__ import annotations

import hashlib
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import db as core_db
from app.core import paths as core_paths
from app.core.config import get_settings
from app.main import create_app
from app.services import autopilot_12h

REAL_PROJECT_ROOT = Path(__file__).resolve().parents[2]
REAL_DATA_DIR = REAL_PROJECT_ROOT / "data"
REAL_OUT_DIR = REAL_PROJECT_ROOT / "out"


def _snapshot_tree(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    result: dict[str, str] = {}
    for item in sorted(root.rglob("*")):
        if item.is_file():
            rel = item.relative_to(root).as_posix()
            result[rel] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def test_or00_paths_and_db_isolated_from_real_data_and_out() -> None:
    settings = get_settings()
    assert Path(core_paths.DATA_DIR).resolve() != REAL_DATA_DIR.resolve()
    assert Path(core_paths.OUT_DIR).resolve() != REAL_OUT_DIR.resolve()
    assert Path(settings.data_dir).resolve() != REAL_DATA_DIR.resolve()
    assert Path(settings.out_dir).resolve() != REAL_OUT_DIR.resolve()
    assert Path(autopilot_12h.STATE_PATH).resolve().parent != REAL_DATA_DIR.resolve()
    assert Path(autopilot_12h.LOCK_PATH).resolve().parent != REAL_DATA_DIR.resolve()
    assert REAL_DATA_DIR.as_posix() not in str(core_db.engine.url)


def test_or00_api_and_autopilot_do_not_touch_real_data_or_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before_data = _snapshot_tree(REAL_DATA_DIR)
    before_out = _snapshot_tree(REAL_OUT_DIR)

    monkeypatch.setattr(get_settings(), "api_auth_token", "or00-test-token")
    monkeypatch.setattr(
        autopilot_12h,
        "run_asmr_batch",
        lambda **_kw: {"ok": True, "dry_run": True},
    )

    app = create_app()
    with TestClient(app, headers={"X-API-Key": "or00-test-token"}) as client:
        resp_health = client.get("/api/health")
        assert resp_health.status_code == 200
        resp_run = client.post("/api/automation/autopilot-12h/run-now")
        assert resp_run.status_code == 200

    after_data = _snapshot_tree(REAL_DATA_DIR)
    after_out = _snapshot_tree(REAL_OUT_DIR)
    assert after_data == before_data
    assert after_out == before_out


def test_or00_outbound_network_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="Outbound network blocked in tests"):
        socket.create_connection(("example.com", 80), timeout=1.0)
