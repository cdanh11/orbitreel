"""Tests for Phase 2 SSOT DB schema, locks, video_gen provider, and production engine."""

from __future__ import annotations

import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select, text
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

    engine_a.register_handler(
        ProductionState.PLANNED, lambda _s, _j: ProductionState.SCRIPTED
    )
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


def test_crash_mid_upload_recovery_produces_single_publish_record(ssot_session_factory) -> None:
    with ssot_session_factory() as session:
        ch = Channel(name="Crash Ch", slug="crash-ch", niche="physics")
        session.add(ch)
        session.commit()
        session.refresh(ch)

        job = Job(channel_id=ch.id, status=JobStatus.QUEUED.value, step_state="uploading")
        session.add(job)
        session.commit()
        job_id = job.id
        ch_id = ch.id

    def upload_handler(session, j):
        existing = session.scalar(
            select(PublishRecord).where(
                PublishRecord.channel_id == ch_id,
                PublishRecord.content_sha256 == "crash-sha-1",
                PublishRecord.status.in_(("queued", "scheduled", "published")),
            )
        )
        if existing is None:
            session.add(
                PublishRecord(
                    channel_id=ch_id,
                    title="Crash Recovery Video",
                    status="published",
                    content_sha256="crash-sha-1",
                )
            )
            session.flush()
        # Simulate crash mid-upload on first attempt
        raise RuntimeError("Simulated crash during upload")

    engine = ProductionEngine(session_factory=ssot_session_factory, worker_id="w-crash")
    engine.register_handler(ProductionState.UPLOADING, upload_handler)
    assert engine.run_once() == job_id

    # Simulate stale lease during uploading -> recovery marks needs_reconcile
    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        j.status = JobStatus.RUNNING.value
        j.step_state = ProductionState.UPLOADING.value
        j.lease_owner = "w-crash"
        j.lease_until = datetime.utcnow() - timedelta(seconds=10)
        session.commit()

        counts = recover_stale_jobs(session)
        assert counts["needs_reconcile"] == 1

    # Reconcile/retry handler: idempotent check ensures exactly 1 PublishRecord
    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        j.status = JobStatus.QUEUED.value
        j.step_state = ProductionState.UPLOADING.value
        j.next_run_at = None
        session.commit()

    def idempotent_upload_handler(session, j):
        existing = session.scalar(
            select(PublishRecord).where(
                PublishRecord.channel_id == ch_id,
                PublishRecord.content_sha256 == "crash-sha-1",
                PublishRecord.status.in_(("queued", "scheduled", "published")),
            )
        )
        if existing is None:
            session.add(
                PublishRecord(
                    channel_id=ch_id,
                    title="Crash Recovery Video",
                    status="published",
                    content_sha256="crash-sha-1",
                )
            )
        return ProductionState.PUBLISHED

    engine2 = ProductionEngine(session_factory=ssot_session_factory, worker_id="w-recover")
    engine2.register_handler(ProductionState.UPLOADING, idempotent_upload_handler)
    assert engine2.run_once() == job_id

    with ssot_session_factory() as session:
        records = session.scalars(
            select(PublishRecord).where(PublishRecord.channel_id == ch_id)
        ).all()
        assert len(records) == 1


def test_two_worker_contention_over_50_jobs_runs_each_once(ssot_session_factory) -> None:
    with ssot_session_factory() as session:
        ch = Channel(name="Contention Ch", slug="contention-ch", niche="tech")
        session.add(ch)
        session.commit()
        session.refresh(ch)

        for _ in range(50):
            session.add(Job(channel_id=ch.id, status=JobStatus.QUEUED.value, step_state="planned"))
        session.commit()

    executed_ids: list[int] = []
    exec_lock = threading.Lock()

    def make_worker(name: str):
        eng = ProductionEngine(session_factory=ssot_session_factory, worker_id=name)

        def _handler(_session, j):
            with exec_lock:
                executed_ids.append(j.id)
            return ProductionState.SCRIPTED

        eng.register_handler(ProductionState.PLANNED, _handler)
        return eng

    w1 = make_worker("worker-1")
    w2 = make_worker("worker-2")

    def _drain(eng: ProductionEngine) -> None:
        while eng.run_once() is not None:
            pass

    t1 = threading.Thread(target=_drain, args=(w1,))
    t2 = threading.Thread(target=_drain, args=(w2,))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert len(executed_ids) == 50
    assert len(set(executed_ids)) == 50


def test_jp_failure_after_us_success_never_reuploads_us(ssot_session_factory) -> None:
    with ssot_session_factory() as session:
        ch_us = Channel(name="US Ch", slug="us-ch", market_region="US", language="en")
        ch_jp = Channel(name="JP Ch", slug="jp-ch", market_region="JP", language="ja")
        session.add_all([ch_us, ch_jp])
        session.commit()
        session.refresh(ch_us)
        session.refresh(ch_jp)
        us_id, jp_id = ch_us.id, ch_jp.id

        job = Job(channel_id=us_id, status=JobStatus.QUEUED.value, step_state="uploading")
        session.add(job)
        session.commit()
        job_id = job.id

    upload_counts = {"US": 0, "JP": 0}
    jp_should_fail = True

    def multimarket_upload(session, _j):
        for market, cid in (("US", us_id), ("JP", jp_id)):
            existing = session.scalar(
                select(PublishRecord).where(
                    PublishRecord.channel_id == cid,
                    PublishRecord.content_sha256 == f"mm-{market}",
                    PublishRecord.status.in_(("queued", "scheduled", "published")),
                )
            )
            if existing is not None:
                continue
            if market == "JP" and jp_should_fail:
                raise RuntimeError("JP upload network timeout")
            upload_counts[market] += 1
            session.add(
                PublishRecord(
                    channel_id=cid,
                    title=f"{market} Video",
                    status="published",
                    content_sha256=f"mm-{market}",
                )
            )
            session.flush()
        return ProductionState.PUBLISHED

    eng = ProductionEngine(session_factory=ssot_session_factory, worker_id="w-mm")
    eng.register_handler(ProductionState.UPLOADING, multimarket_upload)
    assert eng.run_once() == job_id

    # Reset job to retry JP, now JP succeeds
    jp_should_fail = False
    with ssot_session_factory() as session:
        j = session.get(Job, job_id)
        j.status = JobStatus.QUEUED.value
        j.step_state = ProductionState.UPLOADING.value
        j.next_run_at = None
        session.commit()

    assert eng.run_once() == job_id
    assert upload_counts["US"] == 1
    assert upload_counts["JP"] == 1


def test_autopilot_12h_load_state_raises_on_corrupt_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import autopilot_12h

    corrupt_path = tmp_path / "autopilot_state.json"
    corrupt_path.write_text("{corrupt-json", encoding="utf-8")
    monkeypatch.setattr(autopilot_12h, "STATE_PATH", corrupt_path)

    with pytest.raises(RuntimeError, match="Corrupt autopilot state JSON"):
        autopilot_12h.load_state()

    corrupt_path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Invalid autopilot state structure"):
        autopilot_12h.load_state()
