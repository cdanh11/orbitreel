"""S1-3: End-to-end CLI test for `python -m app.experiment seed | enqueue --idea P3 | run`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import edge_tts
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import experiment as experiment_cli
from app.core import db as core_db
from app.core.config import get_settings
from app.main import create_app
from app.models import CreativeIdea, Job, JobMode, ProductionProject, ProjectStatus
from app.services.production_engine import ProductionState


def test_experiment_cli_help() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "app.experiment", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "seed" in proc.stdout
    assert "enqueue" in proc.stdout
    assert "run" in proc.stdout


def test_experiment_cli_seed_enqueue_run_from_empty_db_to_ui_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(experiment_cli, "SessionLocal", core_db.SessionLocal)
    monkeypatch.setattr(get_settings(), "api_auth_token", "s1-3-token")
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

    assert experiment_cli.main(["seed"]) == 0
    with core_db.SessionLocal() as s:
        ideas = s.scalars(select(CreativeIdea)).all()
        assert len(ideas) == 24
        assert all(i.status == "idea" for i in ideas)
        p3 = next(i for i in ideas if (i.simulation_spec_json or {}).get("code") == "P3")
        p3.simulation_spec_json = {
            **(p3.simulation_spec_json or {}),
            "fps": 10,
            "width": 360,
            "height": 640,
            "duration_s": 2.0,
            "voice_enabled": True,
        }
        s.commit()

    assert experiment_cli.main(["enqueue", "--idea", "P3", "--seed", "101"]) == 0
    with core_db.SessionLocal() as s:
        jobs = s.scalars(
            select(Job).where(Job.mode == JobMode.EXPERIMENT_PIPELINE.value)
        ).all()
        assert len(jobs) == 1
        assert jobs[0].step_state == ProductionState.PLANNED.value

    assert experiment_cli.main(["run"]) == 0
    with core_db.SessionLocal() as s:
        job = s.scalar(select(Job).where(Job.mode == JobMode.EXPERIMENT_PIPELINE.value))
        assert job is not None
        assert job.step_state == ProductionState.AWAITING_REVIEW.value
        proj = s.scalar(select(ProductionProject).limit(1))
        assert proj is not None
        assert proj.status == ProjectStatus.AWAITING_REVIEW.value

    app = create_app()
    with TestClient(app, headers={"X-API-Key": "s1-3-token"}) as client:
        list_resp = client.get("/api/projects")
        assert list_resp.status_code == 200, list_resp.text
        items = list_resp.json()
        assert len(items) == 1
        media_url = items[0]["media_url"]
        assert media_url and media_url.startswith("/media/")

        media_resp = client.get(media_url)
        assert media_resp.status_code == 200
        assert len(media_resp.content) > 1000
