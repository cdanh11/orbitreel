from unittest.mock import Mock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.routes import schedules as routes
from app.core.config import get_settings
from app.models import Channel, Job, Schedule, ScheduleLog
from app.services import scheduler


@pytest.mark.parametrize("enabled,active", [(True, True), (False, True), (True, False)])
def test_scheduled_job_respects_schedule_and_channel(engine, session, monkeypatch, enabled, active):
    channel = Channel(name="Scheduled", slug="scheduled", active=active)
    session.add(channel)
    session.flush()
    schedule = Schedule(channel_id=channel.id, enabled=enabled, requested_count=2)
    session.add(schedule)
    session.commit()
    enqueue = Mock()
    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(scheduler, "enqueue_job", enqueue)

    scheduler._run_scheduled_job(schedule.id)

    session.expire_all()
    job = session.scalar(select(Job))
    log = session.scalar(select(ScheduleLog))
    if enabled and active:
        assert job is not None
        assert job.channel_id == channel.id
        assert job.requested_count == 2
        assert job.mode == "auto"
        enqueue.assert_called_once_with(job.id)
        assert log.job_id == job.id
        assert log.status == "success"
        assert schedule.last_run_at is not None
        assert schedule.next_run_at is not None
    else:
        assert job is None
        assert log is None
        enqueue.assert_not_called()


def test_missing_schedule_does_not_enqueue(engine, monkeypatch):
    enqueue = Mock()
    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(scheduler, "enqueue_job", enqueue)
    scheduler._run_scheduled_job(999)
    enqueue.assert_not_called()


@pytest.mark.parametrize("running", [False, True])
def test_status_route_is_not_shadowed(client, monkeypatch, running):
    monkeypatch.setattr(get_settings(), "scheduler_api_key", "")
    instance = Mock(running=True)
    instance.get_jobs.return_value = [Mock()]
    monkeypatch.setattr(routes, "get_scheduler", lambda: instance if running else None)
    response = client.get("/api/schedules/status")
    assert response.status_code == 200
    assert response.json() == {"running": running, "jobs": int(running)}
