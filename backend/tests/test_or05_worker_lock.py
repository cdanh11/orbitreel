"""OR-05 real-entry tests verifying worker refuses to claim/advance jobs without handlers."""

from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Channel, Job, JobStatus, JobStep
from app.services.production_engine import ProductionEngine, ProductionState


def _make_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return SessionLocal, engine


def test_p0_3_worker_without_handlers_never_claims_or_advances_job() -> None:
    SessionLocal, engine = _make_engine()
    try:
        with SessionLocal() as db:
            ch = Channel(name="US", slug="us", language="en", market_region="US", active=True)
            db.add(ch)
            db.commit()
            db.refresh(ch)

            job = Job(
                channel_id=ch.id,
                status=JobStatus.QUEUED.value,
                step_state=ProductionState.PLANNED.value,
            )
            db.add(job)
            db.commit()
            db.refresh(job)
            job_id = job.id

        worker = ProductionEngine(SessionLocal, worker_id="test-no-handler-worker")
        for _ in range(3):
            claimed = worker.run_once()
            assert claimed is None
            worker.startup_recovery()

        with SessionLocal() as db:
            refreshed = db.get(Job, job_id)
            assert refreshed is not None
            assert refreshed.step_state == ProductionState.PLANNED.value
            assert refreshed.status == JobStatus.QUEUED.value
            assert refreshed.lease_owner is None
            steps = db.scalars(select(JobStep).where(JobStep.job_id == job_id)).all()
            assert len(steps) == 0
    finally:
        engine.dispose()


def test_worker_only_claims_states_with_registered_handlers() -> None:
    SessionLocal, engine = _make_engine()
    try:
        with SessionLocal() as db:
            ch = Channel(name="JP", slug="jp", language="ja", market_region="JP", active=True)
            db.add(ch)
            db.commit()
            db.refresh(ch)

            job_scripted = Job(
                channel_id=ch.id,
                status=JobStatus.QUEUED.value,
                step_state=ProductionState.SCRIPTED.value,
            )
            job_planned = Job(
                channel_id=ch.id,
                status=JobStatus.QUEUED.value,
                step_state=ProductionState.PLANNED.value,
            )
            db.add_all([job_scripted, job_planned])
            db.commit()
            db.refresh(job_scripted)
            db.refresh(job_planned)
            scripted_id = job_scripted.id
            planned_id = job_planned.id

        worker = ProductionEngine(SessionLocal, worker_id="partial-worker")
        worker.register_handler(ProductionState.PLANNED, lambda _s, _j: ProductionState.SCRIPTED)

        # Only planned job can be claimed; scripted jobs have no handler
        first_claimed = worker.run_once()
        assert first_claimed == planned_id

        second_claimed = worker.run_once()
        assert second_claimed is None

        with SessionLocal() as db:
            s_job = db.get(Job, scripted_id)
            assert s_job is not None
            assert s_job.step_state == ProductionState.SCRIPTED.value
            assert s_job.status == JobStatus.QUEUED.value
    finally:
        engine.dispose()
