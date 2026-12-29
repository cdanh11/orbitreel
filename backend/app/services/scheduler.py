"""Scheduler service: chạy job tự động theo cron."""

import logging
from contextlib import contextmanager
from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    AutomationRule,
    Channel,
    Job,
    JobMode,
    JobStatus,
    Schedule,
    ScheduleLog,
    ScheduleLogStatus,
)
from app.render.thread import enqueue_job

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def get_scheduler() -> BackgroundScheduler | None:
    return _scheduler


def start_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        logger.info("Scheduler already running")
        return

    _scheduler = BackgroundScheduler(daemon=True, timezone="Asia/Ho_Chi_Minh")
    _scheduler.start()
    logger.info("Scheduler started")

    # Load existing enabled schedules & automation rules
    session = SessionLocal()
    try:
        schedules = session.query(Schedule).filter(Schedule.enabled).all()
        for schedule in schedules:
            _add_schedule_to_scheduler(schedule)

        rules = session.query(AutomationRule).filter(AutomationRule.enabled).all()
        for rule in rules:
            sync_automation_rule(rule)
    finally:
        session.close()

    _add_archival_job()
    _add_daily_digest_job()
    _add_youtube_sync_job()
    _add_daily_maintenance_job()
    _add_youtube_comments_sync_job()
    _add_weekly_evolution_job()
    _add_daily_flow_50cr_prep_job()


def _add_archival_job() -> None:
    if not _scheduler:
        return
    try:
        trigger = CronTrigger(hour=3, minute=0, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_archival_job,
            trigger=trigger,
            id="system_archive_expired_outputs",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added daily archival job (03:00 Asia/Ho_Chi_Minh)")
    except Exception as exc:
        logger.error("Failed to add archival job: %s", exc)


def _run_archival_job() -> None:
    """Chạy job hệ thống dọn & lưu trữ video >7 ngày lên Google Drive."""
    from app.services.archival import archive_expired_outputs

    session = SessionLocal()
    try:
        res = archive_expired_outputs(session)
        logger.info(
            "Daily archival finished: found=%s archived=%s skipped=%s",
            res.get("found"),
            res.get("archived"),
            res.get("skipped"),
        )
    except Exception as exc:
        logger.exception("Daily archival failed: %s", exc)
    finally:
        session.close()


def _add_daily_digest_job() -> None:
    if not _scheduler:
        return
    try:
        hour = int(getattr(get_settings(), "daily_digest_hour", 7))
        trigger = CronTrigger(hour=hour, minute=0, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_daily_digest_job,
            trigger=trigger,
            id="system_daily_digest",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added daily digest job (%02d:00 Asia/Ho_Chi_Minh)", hour)
    except Exception as exc:
        logger.error("Failed to add daily digest job: %s", exc)


def _run_daily_digest_job() -> None:
    """Tổng hợp Daily Digest và gửi webhook Telegram/Discord nếu đã cấu hình."""
    from app.services.digest import build_daily_digest, send_webhook_notification

    session = SessionLocal()
    try:
        digest_data = build_daily_digest(session)
        res = send_webhook_notification(digest_data, session=session)
        logger.info("Daily digest finished: %s", res)
    except Exception as exc:
        logger.exception("Daily digest job failed: %s", exc)
    finally:
        session.close()


def _add_youtube_sync_job() -> None:
    if not _scheduler:
        return
    try:
        trigger = CronTrigger(hour="*/6", minute=15, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_youtube_sync_job,
            trigger=trigger,
            id="system_youtube_metrics_sync",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added periodic YouTube metrics sync job (every 6h Asia/Ho_Chi_Minh)")
    except Exception as exc:
        logger.error("Failed to add YouTube metrics sync job: %s", exc)


def _run_youtube_sync_job() -> None:
    """Đồng bộ số liệu YouTube mỗi 6 giờ cho các kênh đã kết nối OAuth."""
    from app.publishers.youtube import is_channel_connected, sync_channel_metrics

    session = SessionLocal()
    try:
        channels = session.query(Channel).filter(Channel.active.is_(True)).all()
        synced = 0
        for ch in channels:
            if ch.oauth_connected or is_channel_connected(ch.id):
                sync_channel_metrics(ch, session)
                synced += 1
        logger.info("Periodic YouTube metrics sync finished: synced=%d", synced)
    except Exception as exc:
        logger.exception("Periodic YouTube metrics sync failed: %s", exc)
    finally:
        session.close()


def _add_daily_maintenance_job() -> None:
    if not _scheduler:
        return
    try:
        trigger = CronTrigger(hour=3, minute=30, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_daily_maintenance_job,
            trigger=trigger,
            id="system_daily_maintenance",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added daily maintenance job (03:30 Asia/Ho_Chi_Minh)")
    except Exception as exc:
        logger.error("Failed to add daily maintenance job: %s", exc)


def _run_daily_maintenance_job() -> None:
    """Sao lưu SQLite và dọn cache tạm lúc 03:30 hằng ngày."""
    from app.services.maintenance import run_daily_maintenance

    try:
        res = run_daily_maintenance()
        logger.info("Daily maintenance finished: %s", res)
    except Exception as exc:
        logger.exception("Daily maintenance job failed: %s", exc)


def _add_youtube_comments_sync_job() -> None:
    if not _scheduler:
        return
    try:
        trigger = CronTrigger(hour="*/4", minute=30, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_youtube_comments_sync_job,
            trigger=trigger,
            id="system_youtube_comments_sync",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added 4h YouTube comments sync job (Asia/Ho_Chi_Minh)")
    except Exception as exc:
        logger.error("Failed to add YouTube comments sync job: %s", exc)


def _run_youtube_comments_sync_job() -> None:
    """Đồng bộ bình luận YouTube mỗi 4 giờ và tự soạn gợi ý trả lời AI cho bình luận mới."""
    from app.ai.scripter import generate_comment_reply
    from app.models import ChannelComment
    from app.publishers.youtube import is_channel_connected, sync_channel_comments

    session = SessionLocal()
    try:
        channels = session.query(Channel).filter(Channel.active.is_(True)).all()
        synced_channels = 0
        drafted = 0
        for ch in channels:
            if ch.oauth_connected or is_channel_connected(ch.id):
                sync_channel_comments(ch, session)
                synced_channels += 1

        new_comments = (
            session.query(ChannelComment)
            .filter(
                ChannelComment.reply_status == "new",
                ChannelComment.ai_suggested_reply == "",
            )
            .limit(30)
            .all()
        )
        for comment in new_comments:
            ch = session.get(Channel, comment.channel_id)
            lang = ch.language if ch else "en"
            tone = ch.niche if ch and ch.niche else "friendly, helpful"
            comment.ai_suggested_reply = generate_comment_reply(
                comment_text=comment.text,
                video_title=comment.video_title,
                language=lang,
                channel_tone=tone,
            )
            drafted += 1
        if drafted:
            session.commit()
        logger.info(
            "YouTube comments sync finished: channels=%d drafted=%d",
            synced_channels,
            drafted,
        )
    except Exception as exc:
        session.rollback()
        logger.exception("YouTube comments sync job failed: %s", exc)
    finally:
        session.close()


def compute_next_fire_time(cron: str) -> datetime | None:
    try:
        trigger = CronTrigger.from_crontab(cron, timezone="Asia/Ho_Chi_Minh")
        next_run = trigger.get_next_fire_time(None, datetime.now(UTC))
        return next_run.astimezone(UTC).replace(tzinfo=None) if next_run else None
    except Exception:
        return None


def _run_automation_rule_job(rule_id: int) -> None:
    from app.services.studio import run_automation_rule

    try:
        run_automation_rule(rule_id, session_factory=SessionLocal)
    except Exception as exc:
        logger.exception("Automation rule %s failed: %s", rule_id, exc)


def sync_automation_rule(rule: AutomationRule) -> None:
    if not rule.enabled:
        remove_automation_rule(rule.id)
        return
    if not _scheduler:
        return
    job_id = f"auto_rule_{rule.id}"
    if _scheduler.get_job(job_id):
        _scheduler.remove_job(job_id)
    try:
        trigger = CronTrigger.from_crontab(rule.cron, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_automation_rule_job,
            trigger=trigger,
            args=[rule.id],
            id=job_id,
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Synced automation rule %s (%s)", rule.id, rule.cron)
    except Exception as exc:
        logger.error("Failed to sync automation rule %s: %s", rule.id, exc)


def remove_automation_rule(rule_id: int) -> None:
    if not _scheduler:
        return
    job_id = f"auto_rule_{rule_id}"
    if _scheduler.get_job(job_id):
        _scheduler.remove_job(job_id)
        logger.info("Removed automation rule %s", rule_id)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("Scheduler stopped")


def _add_schedule_to_scheduler(schedule: Schedule) -> None:
    if not _scheduler:
        return

    job_id = f"schedule_{schedule.id}"
    if _scheduler.get_job(job_id):
        _scheduler.remove_job(job_id)

    try:
        trigger = CronTrigger.from_crontab(schedule.cron, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_scheduled_job,
            trigger=trigger,
            args=[schedule.id],
            id=job_id,
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added schedule %s with cron %s", schedule.id, schedule.cron)
    except Exception as e:
        logger.error("Failed to add schedule %s: %s", schedule.id, e)


def add_schedule(schedule: Schedule) -> None:
    if not schedule.enabled:
        return
    _add_schedule_to_scheduler(schedule)


def remove_schedule(schedule_id: int) -> None:
    if not _scheduler:
        return
    job_id = f"schedule_{schedule_id}"
    if _scheduler.get_job(job_id):
        _scheduler.remove_job(job_id)
        logger.info("Removed schedule %s", schedule_id)


def _run_scheduled_job(schedule_id: int) -> None:
    """Chạy job theo lịch - tạo Job mới và enqueue."""
    session = SessionLocal()
    log = None
    try:
        schedule = session.get(Schedule, schedule_id)
        if not schedule or not schedule.enabled:
            logger.info("Schedule %s not found or disabled", schedule_id)
            return

        channel = session.get(Channel, schedule.channel_id)
        if not channel or not channel.active:
            logger.warning("Channel %s not found or inactive", schedule.channel_id)
            return

        # Create log entry
        log = ScheduleLog(
            schedule_id=schedule_id,
            status=ScheduleLogStatus.STARTED.value,
            started_at=datetime.now(UTC).replace(tzinfo=None),
        )
        session.add(log)
        session.commit()

        # Create Job
        job = Job(
            channel_id=schedule.channel_id,
            mode=JobMode.AUTO.value,
            status=JobStatus.QUEUED.value,
            requested_count=schedule.requested_count,
        )
        session.add(job)
        session.commit()
        session.refresh(job)

        # Update log with job_id
        log.job_id = job.id
        session.commit()

        # Enqueue job
        enqueue_job(job.id)

        # Update schedule last_run_at
        now_utc = datetime.now(UTC)
        schedule.last_run_at = now_utc.replace(tzinfo=None)
        # Calculate next run time from cron
        from apscheduler.triggers.cron import CronTrigger

        trigger = CronTrigger.from_crontab(schedule.cron, timezone="Asia/Ho_Chi_Minh")
        next_run = trigger.get_next_fire_time(None, now_utc)
        if next_run:
            schedule.next_run_at = next_run.astimezone(UTC).replace(tzinfo=None)
        session.commit()

        # Mark log success
        log.status = ScheduleLogStatus.SUCCESS.value
        log.finished_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()

        logger.info("Schedule %s created job %s", schedule_id, job.id)

    except Exception as e:
        logger.exception("Schedule %s failed: %s", schedule_id, e)
        if log:
            log.status = ScheduleLogStatus.FAILED.value
            log.error = str(e)
            log.finished_at = datetime.now(UTC).replace(tzinfo=None)
            session.commit()
    finally:
        session.close()


def _add_weekly_evolution_job() -> None:
    if not _scheduler:
        return
    try:
        trigger = CronTrigger(day_of_week="sun", hour=9, minute=0, timezone="Asia/Ho_Chi_Minh")
        _scheduler.add_job(
            _run_weekly_evolution_job,
            trigger=trigger,
            id="system_weekly_storybook_evolution",
            replace_existing=True,
            max_instances=1,
        )
        logger.info("Added weekly storybook evolution job (Sun 09:00 Asia/Ho_Chi_Minh)")
    except Exception as exc:
        logger.error("Failed to add weekly storybook evolution job: %s", exc)


def _run_weekly_evolution_job() -> None:
    """Chạy tự tiến hóa Sổ Chuyện hàng tuần dựa trên Gatekeeper score & analytics."""
    from app.services.evolution import evolve_storybook_cycle

    session = SessionLocal()
    try:
        res = evolve_storybook_cycle(session, max_new=3)
        logger.info(
            "Weekly storybook evolution finished: evaluated=%s created=%s actions=%s",
            res.get("evaluated"),
            res.get("created"),
            res.get("actions"),
        )
    except Exception as exc:
        logger.exception("Weekly storybook evolution failed: %s", exc)
    finally:
        session.close()


def _add_daily_flow_50cr_prep_job() -> None:
    if not _scheduler:
        return
    try:
        from app.services.flow_prompt_studio import get_daily_autoprep_config

        cfg = get_daily_autoprep_config()
        if not cfg.daily_autoprep_enabled:
            if _scheduler.get_job("system_daily_flow_50cr_prep"):
                _scheduler.remove_job("system_daily_flow_50cr_prep")
            return
        trigger = CronTrigger(
            hour=cfg.daily_prep_hour,
            minute=cfg.daily_prep_minute,
            timezone="Asia/Ho_Chi_Minh",
        )
        _scheduler.add_job(
            _run_daily_flow_50cr_prep_job,
            trigger=trigger,
            id="system_daily_flow_50cr_prep",
            replace_existing=True,
            max_instances=1,
        )
        logger.info(
            "Added daily Flow 50-credit prep job (%02d:%02d Asia/Ho_Chi_Minh)",
            cfg.daily_prep_hour,
            cfg.daily_prep_minute,
        )
    except Exception as exc:
        logger.error("Failed to add daily Flow 50-credit prep job: %s", exc)


def sync_daily_flow_prep_job() -> None:
    """Re-register or remove the daily Flow 50-credit prep job after config changes."""
    _add_daily_flow_50cr_prep_job()


def _run_daily_flow_50cr_prep_job() -> None:
    """Chuẩn bị sẵn gói prompt 50 credit hôm nay trên /flow-studio (không auto-upload)."""
    from app.services.flow_prompt_studio import get_daily_autoprep_config, run_daily_50cr_prep

    try:
        cfg = get_daily_autoprep_config()
        if not cfg.daily_autoprep_enabled:
            return
        res = run_daily_50cr_prep(force=False, notify=True)
        logger.info(
            "Daily Flow 50-credit prep finished: created=%s reason=%s",
            res.get("created"),
            res.get("reason"),
        )
    except Exception as exc:
        logger.exception("Daily Flow 50-credit prep failed: %s", exc)


@contextmanager
def scheduler_context():
    """Context manager để start/stop scheduler trong lifespan."""
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()
