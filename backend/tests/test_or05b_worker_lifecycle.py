"""OR-05b: Multi-step ProductionEngine lifecycle and retry step-memory tests."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.models import Base, Channel, Job, JobStatus
from app.services.production_engine import ProductionEngine, ProductionState


def _make_factory(tmp_path: Path):
    db_file = tmp_path / "or05b_worker.db"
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
    return eng, sessionmaker(bind=eng, autoflush=False, expire_on_commit=False, future=True)


def test_worker_drives_three_handlers_with_mid_pipeline_failure_and_retry_memory(
    tmp_path: Path,
) -> None:
    eng, factory = _make_factory(tmp_path)
    try:
        with factory() as s:
            ch = Channel(name="OR-05b Ch", slug="or05b-ch", niche="tech")
            s.add(ch)
            s.flush()
            job = Job(
                channel_id=ch.id,
                status=JobStatus.QUEUED.value,
                step_state=ProductionState.PLANNED.value,
                max_retries=3,
            )
            s.add(job)
            s.commit()
            job_id = job.id

        trace: list[str] = []
        scripted_attempts = 0

        def handle_planned(_s, _j):
            trace.append("planned")
            return ProductionState.SCRIPTED

        def handle_scripted(_s, _j):
            nonlocal scripted_attempts
            scripted_attempts += 1
            if scripted_attempts == 1:
                trace.append("scripted:fail")
                raise RuntimeError("transient render setup error")
            trace.append("scripted:ok")
            return ProductionState.RENDERED

        def handle_rendered(_s, _j):
            trace.append("rendered")
            return ProductionState.QA_PASSED

        worker = ProductionEngine(session_factory=factory, worker_id="or05b-w1")
        worker.register_handler(ProductionState.PLANNED, handle_planned)
        worker.register_handler(ProductionState.SCRIPTED, handle_scripted)
        worker.register_handler(ProductionState.RENDERED, handle_rendered)

        # Step 1: PLANNED -> SCRIPTED (must return status to 'queued' so step 2 can claim it)
        assert worker.run_once() == job_id
        with factory() as s:
            j = s.get(Job, job_id)
            assert j.step_state == ProductionState.SCRIPTED.value
            assert j.status == JobStatus.QUEUED.value

        # Step 2: SCRIPTED fails once -> FAILED_RETRYABLE, queued, retry_count == 1
        assert worker.run_once() == job_id
        with factory() as s:
            j = s.get(Job, job_id)
            assert j.step_state == ProductionState.FAILED_RETRYABLE.value
            assert j.status == JobStatus.QUEUED.value
            assert j.retry_count == 1
            # Simulate retry backoff elapsed
            j.next_run_at = None
            s.commit()

        # Step 3: Retry MUST remember SCRIPTED (not forget it or re-run PLANNED)
        assert worker.run_once() == job_id
        with factory() as s:
            j = s.get(Job, job_id)
            assert j.step_state == ProductionState.RENDERED.value
            assert j.status == JobStatus.QUEUED.value

        # Step 4: RENDERED -> QA_PASSED
        assert worker.run_once() == job_id
        with factory() as s:
            j = s.get(Job, job_id)
            assert j.step_state == ProductionState.QA_PASSED.value
            assert j.status == JobStatus.QUEUED.value

        # No handler registered for QA_PASSED -> idle
        assert worker.run_once() is None
        assert trace == ["planned", "scripted:fail", "scripted:ok", "rendered"]
    finally:
        eng.dispose()
