"""DB-backed production state machine, lease claiming, crash recovery, and checkpointing."""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import SessionLocal
from app.core.locks import FileLock
from app.models import Job, JobStatus, JobStep, SystemAlert

logger = logging.getLogger(__name__)


class ProductionState(StrEnum):
    PLANNED = "planned"
    SCRIPTED = "scripted"
    RENDERED = "rendered"
    QA_PASSED = "qa_passed"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    UPLOADING = "uploading"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    ARCHIVED = "archived"
    FAILED_RETRYABLE = "failed_retryable"
    FAILED_FINAL = "failed_final"
    NEEDS_RECONCILE = "needs_reconcile"


ALLOWED_TRANSITIONS: dict[ProductionState, set[ProductionState]] = {
    ProductionState.PLANNED: {
        ProductionState.SCRIPTED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.SCRIPTED: {
        ProductionState.RENDERED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.RENDERED: {
        ProductionState.QA_PASSED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.QA_PASSED: {
        ProductionState.AWAITING_REVIEW,
        ProductionState.APPROVED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.AWAITING_REVIEW: {
        ProductionState.APPROVED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.APPROVED: {
        ProductionState.UPLOADING,
        ProductionState.SCHEDULED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.UPLOADING: {
        ProductionState.SCHEDULED,
        ProductionState.PUBLISHED,
        ProductionState.NEEDS_RECONCILE,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.SCHEDULED: {
        ProductionState.PUBLISHED,
        ProductionState.NEEDS_RECONCILE,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.PUBLISHED: {
        ProductionState.ARCHIVED,
        ProductionState.NEEDS_RECONCILE,
    },
    ProductionState.ARCHIVED: set(),
    ProductionState.FAILED_RETRYABLE: {
        ProductionState.PLANNED,
        ProductionState.SCRIPTED,
        ProductionState.RENDERED,
        ProductionState.QA_PASSED,
        ProductionState.AWAITING_REVIEW,
        ProductionState.APPROVED,
        ProductionState.UPLOADING,
        ProductionState.SCHEDULED,
        ProductionState.FAILED_FINAL,
    },
    ProductionState.FAILED_FINAL: {
        ProductionState.PLANNED,
    },
    ProductionState.NEEDS_RECONCILE: {
        ProductionState.UPLOADING,
        ProductionState.SCHEDULED,
        ProductionState.PUBLISHED,
        ProductionState.FAILED_RETRYABLE,
        ProductionState.FAILED_FINAL,
    },
}

TERMINAL_STATES: frozenset[str] = frozenset(
    {
        ProductionState.PUBLISHED.value,
        ProductionState.ARCHIVED.value,
        ProductionState.FAILED_FINAL.value,
    }
)


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal production state transition."""


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


def transition_job_state(
    session: Session,
    job: Job,
    target_state: ProductionState | str,
    error: str | None = None,
    now: datetime | None = None,
) -> Job:
    """Validate and apply a state transition on a Job."""
    now = now or datetime.utcnow()
    current = ProductionState(job.step_state)
    target = ProductionState(target_state)
    if target != current and target not in ALLOWED_TRANSITIONS.get(current, set()):
        raise InvalidStateTransitionError(
            f"Illegal job state transition: {current.value} -> {target.value}"
        )

    job.step_state = target.value
    if error is not None:
        job.error = error

    if target == ProductionState.FAILED_FINAL:
        job.status = JobStatus.FAILED.value
        job.finished_at = now
    elif target in {ProductionState.PUBLISHED, ProductionState.ARCHIVED}:
        job.status = JobStatus.DONE.value
        job.finished_at = job.finished_at or now
    elif target == ProductionState.NEEDS_RECONCILE:
        job.status = JobStatus.FAILED.value
    else:
        job.status = JobStatus.QUEUED.value

    session.add(job)
    return job


def claim_next_job(
    session: Session,
    worker_id: str,
    lease_seconds: int = 300,
    now: datetime | None = None,
    allowed_states: set[str] | None = None,
    allowed_modes: set[str] | None = None,
) -> Job | None:
    """Atomically claim the next eligible job using SQLite UPDATE ... RETURNING id."""
    if allowed_states is not None and not allowed_states:
        return None
    if allowed_modes is not None and not allowed_modes:
        return None
    now = now or datetime.utcnow()
    lease_until = now + timedelta(seconds=lease_seconds)

    state_filter = ""
    mode_filter = ""
    params: dict[str, object] = {
        "worker_id": worker_id,
        "lease_until": lease_until,
        "running_status": JobStatus.RUNNING.value,
        "queued_status": JobStatus.QUEUED.value,
        "retry_state": ProductionState.FAILED_RETRYABLE.value,
        "now": now,
    }
    if allowed_modes is not None:
        valid_modes = sorted(str(m) for m in allowed_modes)
        m_placeholders = ", ".join(f":md_{idx}" for idx in range(len(valid_modes)))
        mode_filter = f" AND mode IN ({m_placeholders})"
        for idx, md_val in enumerate(valid_modes):
            params[f"md_{idx}"] = md_val
    if allowed_states is not None:
        valid_states = sorted(
            ProductionState(s).value for s in allowed_states
        )
        placeholders = ", ".join(f":st_{idx}" for idx in range(len(valid_states)))
        state_filter = (
            f" AND (step_state IN ({placeholders}) OR ("
            f"step_state = :retry_state AND ("
            f"SELECT js.step_name FROM job_steps js "
            f"WHERE js.job_id = jobs.id AND js.status = 'failed' "
            f"ORDER BY js.id DESC LIMIT 1"
            f") IN ({placeholders})))"
        )
        for idx, st_val in enumerate(valid_states):
            params[f"st_{idx}"] = st_val

    stmt = text(
        f"""
        UPDATE jobs
        SET lease_owner = :worker_id,
            lease_until = :lease_until,
            status = :running_status,
            started_at = COALESCE(started_at, :now),
            updated_at = :now
        WHERE id = (
            SELECT id FROM jobs
            WHERE (
                (status = :queued_status AND (next_run_at IS NULL OR next_run_at <= :now))
                OR (step_state = :retry_state AND (next_run_at IS NULL OR next_run_at <= :now))
            )
            AND (lease_owner IS NULL OR lease_until < :now){state_filter}{mode_filter}
            ORDER BY id ASC
            LIMIT 1
        )
        RETURNING id
        """
    )
    row = session.execute(stmt, params).fetchone()
    session.commit()

    if row is None:
        return None
    return session.get(Job, int(row[0]))


def renew_lease(
    session: Session,
    job_id: int,
    worker_id: str,
    lease_seconds: int = 300,
    now: datetime | None = None,
) -> bool:
    """Extend an active lease owned by `worker_id`."""
    now = now or datetime.utcnow()
    lease_until = now + timedelta(seconds=lease_seconds)
    stmt = text(
        """
        UPDATE jobs
        SET lease_until = :lease_until, updated_at = :now
        WHERE id = :job_id AND lease_owner = :worker_id
        RETURNING id
        """
    )
    row = session.execute(
        stmt,
        {
            "job_id": job_id,
            "worker_id": worker_id,
            "lease_until": lease_until,
            "now": now,
        },
    ).fetchone()
    session.commit()
    return row is not None


def release_lease(session: Session, job_id: int, worker_id: str | None = None) -> None:
    """Release the lease on a job (optionally guarded by `worker_id`)."""
    if worker_id is not None:
        stmt = text(
            """
            UPDATE jobs
            SET lease_owner = NULL, lease_until = NULL
            WHERE id = :job_id AND lease_owner = :worker_id
            """
        )
        session.execute(stmt, {"job_id": job_id, "worker_id": worker_id})
    else:
        stmt = text(
            """
            UPDATE jobs
            SET lease_owner = NULL, lease_until = NULL
            WHERE id = :job_id
            """
        )
        session.execute(stmt, {"job_id": job_id})
    session.commit()


def recover_stale_jobs(session: Session, now: datetime | None = None) -> dict[str, int]:
    """Recover jobs whose leases expired (crash recovery on worker startup)."""
    now = now or datetime.utcnow()
    stale_jobs = (
        session.execute(
            select(Job).where(
                Job.lease_owner.is_not(None),
                Job.lease_until < now,
                Job.status == JobStatus.RUNNING.value,
            )
        )
        .scalars()
        .all()
    )

    counts = {"requeued": 0, "needs_reconcile": 0, "failed_final": 0}
    for job in stale_jobs:
        if job.step_state in TERMINAL_STATES:
            job.lease_owner = None
            job.lease_until = None
            continue

        running_steps = (
            session.execute(
                select(JobStep).where(JobStep.job_id == job.id, JobStep.status == "running")
            )
            .scalars()
            .all()
        )
        for step in running_steps:
            step.status = "interrupted"
            step.finished_at = now
            step.error = step.error or "Worker lease expired before step completion"

        if job.step_state == ProductionState.UPLOADING.value:
            job.step_state = ProductionState.NEEDS_RECONCILE.value
            job.status = JobStatus.FAILED.value
            job.lease_owner = None
            job.lease_until = None
            job.error = "Interrupted during upload; requires reconciliation"
            session.add(
                SystemAlert(
                    severity="warning",
                    category="crash_recovery",
                    title=f"Job {job.id} interrupted during upload",
                    detail="Lease expired while in uploading state; marked needs_reconcile.",
                )
            )
            counts["needs_reconcile"] += 1
        elif job.retry_count < job.max_retries:
            job.retry_count += 1
            job.status = JobStatus.QUEUED.value
            job.step_state = ProductionState.FAILED_RETRYABLE.value
            job.next_run_at = now
            job.lease_owner = None
            job.lease_until = None
            counts["requeued"] += 1
        else:
            job.status = JobStatus.FAILED.value
            job.step_state = ProductionState.FAILED_FINAL.value
            job.finished_at = now
            job.lease_owner = None
            job.lease_until = None
            job.error = job.error or "Exceeded max retries after worker crash"
            session.add(
                SystemAlert(
                    severity="error",
                    category="crash_recovery",
                    title=f"Job {job.id} exceeded max retries",
                    detail=f"Retry count {job.retry_count}/{job.max_retries} exhausted.",
                )
            )
            counts["failed_final"] += 1

    session.commit()
    return counts


def record_step_start(
    session: Session,
    job: Job,
    step_name: str,
    payload: dict | None = None,
    now: datetime | None = None,
) -> JobStep:
    """Create a running JobStep checkpoint for `job`."""
    now = now or datetime.utcnow()
    existing_attempts = (
        session.execute(
            select(JobStep).where(JobStep.job_id == job.id, JobStep.step_name == step_name)
        )
        .scalars()
        .all()
    )
    attempt = len(existing_attempts) + 1
    step = JobStep(
        job_id=job.id,
        step_name=step_name,
        status="running",
        attempt=attempt,
        payload_json=dict(payload or {}),
        started_at=now,
    )
    session.add(step)
    session.commit()
    session.refresh(step)
    return step


def record_step_finish(
    session: Session,
    step: JobStep,
    status: str = "completed",
    payload: dict | None = None,
    error: str | None = None,
    now: datetime | None = None,
) -> JobStep:
    """Finalize a JobStep checkpoint."""
    now = now or datetime.utcnow()
    step.status = status
    step.finished_at = now
    step.error = error
    if payload is not None:
        merged = dict(step.payload_json or {})
        merged.update(payload)
        step.payload_json = merged
    session.add(step)
    session.commit()
    session.refresh(step)
    return step


def get_last_completed_step(session: Session, job_id: int, step_name: str) -> JobStep | None:
    """Return the most recent completed JobStep for `(job_id, step_name)` if any."""
    return (
        session.execute(
            select(JobStep)
            .where(
                JobStep.job_id == job_id,
                JobStep.step_name == step_name,
                JobStep.status == "completed",
            )
            .order_by(JobStep.id.desc())
        )
        .scalars()
        .first()
    )


def get_last_failed_step_state(session: Session, job_id: int) -> ProductionState | None:
    step = (
        session.execute(
            select(JobStep)
            .where(JobStep.job_id == job_id, JobStep.status == "failed")
            .order_by(JobStep.id.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if step is None:
        return None
    try:
        return ProductionState(step.step_name)
    except ValueError:
        return None


StepHandler = Callable[[Session, Job], ProductionState | str]


class ProductionEngine:
    """Coordinator for claiming, executing, checkpointing, and recovering production jobs."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] = SessionLocal,
        worker_id: str | None = None,
        lock_path: Path | str | None = None,
        lease_seconds: int = 300,
        *,
        allowed_modes: set[str] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.worker_id = worker_id or default_worker_id()
        self.lock_path = Path(lock_path) if lock_path else None
        self.lease_seconds = lease_seconds
        self.allowed_modes = set(allowed_modes) if allowed_modes is not None else None
        self._handlers: dict[ProductionState, StepHandler] = {}

    def register_handler(self, state: ProductionState, handler: StepHandler) -> None:
        self._handlers[state] = handler

    def startup_recovery(self) -> dict[str, int]:
        with self.session_factory() as session:
            return recover_stale_jobs(session)

    def run_once(self) -> int | None:
        """Claim and execute a single step for one job. Returns claimed job ID or None."""
        if self.lock_path is not None:
            with FileLock(self.lock_path, blocking=True):
                return self._claim_and_execute()
        return self._claim_and_execute()

    def _claim_and_execute(self) -> int | None:
        if not self._handlers:
            return None
        allowed = {s.value for s in self._handlers}
        with self.session_factory() as session:
            job = claim_next_job(
                session,
                self.worker_id,
                lease_seconds=self.lease_seconds,
                allowed_states=allowed,
                allowed_modes=self.allowed_modes,
            )
            if job is None:
                return None
            job_id = job.id
            current_state = ProductionState(job.step_state)
            step: JobStep | None = None
            try:
                if current_state == ProductionState.FAILED_RETRYABLE:
                    failed_state = get_last_failed_step_state(session, job_id)
                    if failed_state is None:
                        raise RuntimeError(
                            f"Job {job_id} in failed_retryable has no failed JobStep to resume"
                        )
                    current_state = failed_state
                    job.step_state = failed_state.value
                    session.add(job)
                    session.commit()
                step = record_step_start(
                    session,
                    job,
                    step_name=current_state.value,
                    payload={"worker_id": self.worker_id},
                )
                handler = self._handlers.get(current_state)
                if handler is None:
                    raise RuntimeError(
                        f"No handler registered for state {current_state.value}"
                    )
                next_state = ProductionState(handler(session, job))

                if next_state != current_state:
                    transition_job_state(session, job, next_state)
                record_step_finish(
                    session,
                    step,
                    status="completed",
                    payload={"next_state": next_state.value},
                )
            except Exception as exc:
                logger.exception("Job %s failed at state %s: %s", job_id, current_state.value, exc)
                if step is not None:
                    record_step_finish(session, step, status="failed", error=str(exc))
                if job.retry_count < job.max_retries:
                    job.retry_count += 1
                    job.next_run_at = datetime.utcnow() + timedelta(seconds=30 * job.retry_count)
                    transition_job_state(
                        session,
                        job,
                        ProductionState.FAILED_RETRYABLE,
                        error=str(exc),
                    )
                else:
                    transition_job_state(
                        session,
                        job,
                        ProductionState.FAILED_FINAL,
                        error=str(exc),
                    )
            finally:
                release_lease(session, job_id, worker_id=self.worker_id)
            return job_id
