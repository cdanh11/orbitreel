"""Tests for Phase 2 SSOT DB schema, locks, video_gen provider, and production engine."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.db import engine as app_engine
from app.core.locks import FileLock, LockAcquisitionError
from app.models import (
    Base,
    Channel,
    CreativeFingerprint,
    CreativeIdea,
    Job,
    JobStatus,
    JobStep,
    Output,
    ProductionProject,
    PublishRecord,
    SystemAlert,
)
from app.providers.base import ProviderError
from app.providers.video_gen import LocalSimulationProvider, OfficialVeoOrImportProvider
from app.services.production_engine import (
    InvalidStateTransitionError,
    ProductionEngine,
    ProductionState,
    claim_next_job,
    get_last_completed_step,
    recover_stale_jobs,
    transition_job_state,
)


@pytest.fixture()
def ssot_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_ssot.db"
    eng = create_engine(
        f"sqlite:///{db_file.as_posix()}",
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
    factory = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)
    try:
        yield factory
    finally:
        eng.dispose()


def test_app_engine_sqlite_pragmas() -> None:
    with app_engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar()
        busy_timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar()
        foreign_keys = conn.execute(text("PRAGMA foreign_keys;")).scalar()
    assert str(journal_mode).lower() == "wal"
    assert int(busy_timeout) == 30000
    assert int(foreign_keys) == 1


def test_file_lock_non_blocking_and_release(tmp_path: Path) -> None:
    lock_file = tmp_path / "locks" / "worker.lock"
    with FileLock(lock_file, blocking=True) as primary:
        assert primary.acquired is True
        # Second non-blocking lock in another handle must fail on Windows/POSIX
        secondary = FileLock(lock_file, blocking=False)
        with pytest.raises(LockAcquisitionError):
            secondary.acquire()
        assert secondary.try_acquire() is False

    # After exiting context, lock can be acquired again
    with FileLock(lock_file, blocking=False) as reacquired:
        assert reacquired.acquired is True


def test_models_and_partial_unique_publish_index(ssot_session_factory) -> None:
    with ssot_session_factory() as session:
        ch = Channel(name="Test Channel", slug="test-channel", niche="physics")
        session.add(ch)
        session.commit()
        session.refresh(ch)

        proj = ProductionProject(
            channel_id=ch.id,
            title="Orbit Episode 1",
            pillar="physics",
            series_slug="orbit-asmr",
            episode_number=1,
            contains_synthetic_media=False,
        )
        out = Output(
            channel_id=ch.id,
            path="/tmp/out.mp4",
            seed=42,
            content_sha256="abc123",
            contains_synthetic_media=False,
        )
        idea = CreativeIdea(
            channel_id=ch.id,
            pillar="physics",
            title="Pendulum Wave",
            hook_question="Why do these 15 pendulums sync up?",
            hypothesis="Harmonic period ratios create travelling waves.",
            simulation_spec_json={"mode": "pendulum", "count": 15},
            sources_json=["https://example.com"],
            brand_safety_score=98,
        )
        fp = CreativeFingerprint(
            channel_id=ch.id,
            pillar="physics",
            mode="pendulum",
            arena_shape="circle",
            palette="neon",
            scale="1x",
            seed=42,
            title="Pendulum Wave",
            hook="Watch this",
            content_sha256="abc123",
        )
        session.add_all([proj, out, idea, fp])
        session.commit()

        # Partial unique index allows multiple failed/simulated records with same sha256
        session.add(
            PublishRecord(
                channel_id=ch.id,
                title="Sim 1",
                status="simulated",
                content_sha256="dup-sha",
            )
        )
        session.add(
            PublishRecord(
                channel_id=ch.id,
                title="Failed 1",
                status="failed",
                content_sha256="dup-sha",
            )
        )
        session.add(
            PublishRecord(
                channel_id=ch.id,
                title="Active 1",
                status="queued",
                content_sha256="dup-sha",
            )
        )
        session.commit()

        # Second active record with same (channel_id, content_sha256) must fail
        session.add(
            PublishRecord(
                channel_id=ch.id,
                title="Active 2",
                status="published",
                content_sha256="dup-sha",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_video_gen_providers(tmp_path: Path) -> None:
    src = tmp_path / "source.mp4"
    src.write_bytes(b"fake-mp4-data")

    sim = LocalSimulationProvider()
    ticket = sim.submit({"source_path": str(src)}, idempotency_key="job-1")
    polled = sim.poll(ticket)
    assert polled.status == "succeeded"
    res = sim.fetch(polled, tmp_path / "dest_sim.mp4")
    assert res.output_path.read_bytes() == b"fake-mp4-data"
    assert res.contains_synthetic_media is False

    veo = OfficialVeoOrImportProvider()
    with pytest.raises(ProviderError):
        veo.submit({}, idempotency_key="job-2")

    imp_ticket = veo.submit({"import_path": str(src)}, idempotency_key="job-3")
    imp_res = veo.fetch(imp_ticket, tmp_path / "dest_imp.mp4")
    assert imp_res.output_path.read_bytes() == b"fake-mp4-data"
    assert imp_res.contains_synthetic_media is True


def test_production_engine_lease_claim_recovery_and_checkpointing(ssot_session_factory) -> None:
    with ssot_session_factory() as session:
        ch = Channel(name="Engine Channel", slug="engine-channel", niche="tech")
        session.add(ch)
        session.commit()
        session.refresh(ch)

        job = Job(channel_id=ch.id, status=JobStatus.QUEUED.value, step_state="planned")
        session.add(job)
        session.commit()
        job_id = job.id

    engine_a = ProductionEngine(session_factory=ssot_session_factory, worker_id="worker-a")
    engine_b = ProductionEngine(session_factory=ssot_session_factory, worker_id="worker-b")

    # Atomic claim: worker-a claims it, worker-b gets None
    with ssot_session_factory() as s1, ssot_session_factory() as s2:
        claimed_a = claim_next_job(s1, "worker-a", lease_seconds=60)
        claimed_b = claim_next_job(s2, "worker-b", lease_seconds=60)
        assert claimed_a is not None and claimed_a.id == job_id
        assert claimed_a.lease_owner == "worker-a"
        assert claimed_b is None

    # Simulate stale lease during uploading -> crash recovery marks needs_reconcile + SystemAlert
    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        j.step_state = ProductionState.UPLOADING.value
        j.lease_until = datetime.utcnow() - timedelta(seconds=10)
        session.commit()

        counts = recover_stale_jobs(session)
        assert counts["needs_reconcile"] == 1
        session.refresh(j)
        assert j.step_state == ProductionState.NEEDS_RECONCILE.value
        assert j.lease_owner is None
        alerts = session.query(SystemAlert).all()
        assert len(alerts) == 1

        # Invalid transition check
        with pytest.raises(InvalidStateTransitionError):
            transition_job_state(session, j, ProductionState.ARCHIVED)

    # Reset job to planned and run one step through ProductionEngine
    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        j.status = JobStatus.QUEUED.value
        j.step_state = ProductionState.PLANNED.value
        session.commit()

    ran_id = engine_a.run_once()
    assert ran_id == job_id
    assert engine_b.run_once() is None

    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        assert j.step_state == ProductionState.SCRIPTED.value
        assert j.lease_owner is None
        step = get_last_completed_step(session, job_id, "planned")
        assert step is not None
        assert step.payload_json["next_state"] == "scripted"


def test_worker_cli_help() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "app.worker", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--once" in proc.stdout
