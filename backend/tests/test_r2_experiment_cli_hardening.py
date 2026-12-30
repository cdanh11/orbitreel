"""R2: Hardening tests for `python -m app.experiment` (channel selection, Alembic, exit codes)."""

from __future__ import annotations

import inspect

import pytest
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select

from app import experiment as experiment_cli
from app.core import db as core_db
from app.models import Channel, CreativeIdea, Job, JobMode
from app.services.experiment_worker import enqueue_experiment_job
from app.services.ideas_bank import seed_ideas_into_db


def _seed_two_channels() -> tuple[int, int]:
    with core_db.SessionLocal() as s:
        us = Channel(
            name="OrbitReel US",
            slug="orbitreel-us",
            niche="math",
            market_region="US",
            language="en",
            timezone="America/New_York",
            active=True,
        )
        jp = Channel(
            name="OrbitReel JP",
            slug="orbitreel-jp",
            niche="math",
            market_region="JP",
            language="ja",
            timezone="Asia/Tokyo",
            active=True,
        )
        s.add_all([us, jp])
        s.commit()
        s.refresh(us)
        s.refresh(jp)
        return us.id, jp.id


def test_r2_ambiguous_channel_fails_for_seed_and_enqueue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(experiment_cli, "SessionLocal", core_db.SessionLocal)
    us_id, jp_id = _seed_two_channels()

    with pytest.raises(SystemExit) as exc_seed:
        experiment_cli.main(["seed"])
    assert exc_seed.value.code not in (0, None)

    # Seed both channels explicitly so both have ideas
    assert experiment_cli.main(["seed", "--market", "US"]) == 0
    assert experiment_cli.main(["seed", "--market", "JP"]) == 0

    with pytest.raises(SystemExit) as exc_enq:
        experiment_cli.main(["enqueue", "--idea", "P3"])
    assert exc_enq.value.code not in (0, None)


def test_r2_explicit_market_and_channel_id_select_exact_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(experiment_cli, "SessionLocal", core_db.SessionLocal)
    us_id, jp_id = _seed_two_channels()

    assert experiment_cli.main(["seed", "--market", "JP"]) == 0
    with core_db.SessionLocal() as s:
        jp_ideas = s.scalars(
            select(CreativeIdea).where(CreativeIdea.channel_id == jp_id)
        ).all()
        us_ideas = s.scalars(
            select(CreativeIdea).where(CreativeIdea.channel_id == us_id)
        ).all()
        assert len(jp_ideas) == 24
        assert len(us_ideas) == 0

    assert experiment_cli.main(["seed", "--channel-id", str(us_id)]) == 0
    assert experiment_cli.main(["enqueue", "--market", "JP", "--idea", "P3", "--seed", "77"]) == 0
    assert experiment_cli.main(["enqueue", "--channel-id", str(us_id), "--idea", "P3"]) == 0

    with core_db.SessionLocal() as s:
        jobs = s.scalars(
            select(Job).where(Job.mode == JobMode.EXPERIMENT_PIPELINE.value).order_by(Job.id.asc())
        ).all()
        assert [j.channel_id for j in jobs] == [jp_id, us_id]


def test_r2_seed_uses_alembic_migrations_not_create_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = inspect.getsource(experiment_cli)
    assert "create_all" not in src, "experiment.py must use Alembic migrations, not create_all"

    monkeypatch.setattr(experiment_cli, "SessionLocal", core_db.SessionLocal)
    assert experiment_cli.main(["seed", "--market", "US"]) == 0
    with core_db.SessionLocal() as s:
        tables = set(sa_inspect(s.get_bind()).get_table_names())
        assert "alembic_version" in tables


def test_r2_run_prints_state_and_exits_nonzero_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(experiment_cli, "SessionLocal", core_db.SessionLocal)
    us_id, _ = _seed_two_channels()
    with core_db.SessionLocal() as s:
        seed_ideas_into_db(s, us_id)
        bad_idea = CreativeIdea(
            channel_id=us_id,
            pillar="math",
            title="Broken Template",
            hook_question="?",
            hypothesis="!",
            simulation_spec_json={"code": "BAD", "template": "nonexistent_tpl"},
            status="idea",
        )
        s.add(bad_idea)
        s.commit()
        s.refresh(bad_idea)
        enqueue_experiment_job(s, channel_id=us_id, idea_id=bad_idea.id, seed=1)

    rc = experiment_cli.main(["run"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "failed" in out.lower() or "error" in out.lower()
