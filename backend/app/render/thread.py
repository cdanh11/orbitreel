"""Chạy job render trong thread nền."""

import logging
import threading
from datetime import datetime
from queue import Queue

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models import Channel, Clip, Job, JobMode, JobStatus, Music, Output, OutputStatus
from app.render.pipeline import build_render_plan, run_render
from app.render.tts import (
    get_voice_for_channel,
    should_generate_tts,
    synthesize_tts,
)
from app.services.seed import TEST_CLIP_IDS

logger = logging.getLogger(__name__)

_job_queue: Queue[int] = Queue()
_worker_thread: threading.Thread | None = None
_shutdown = False


def _job_logger(job_id: int) -> logging.LoggerAdapter:
    return logging.LoggerAdapter(logger, {"job_id": job_id})


def _get_session() -> Session:
    return SessionLocal()


def _update_job_progress(job_id: int, progress: int, error: str | None = None) -> None:
    session = _get_session()
    try:
        job = session.get(Job, job_id)
        if job:
            job.progress = progress
            if error:
                job.error = error
            session.commit()
    finally:
        session.close()


def _mark_job_running(job_id: int) -> None:
    session = _get_session()
    try:
        job = session.get(Job, job_id)
        if job:
            job.status = JobStatus.RUNNING.value
            job.started_at = datetime.utcnow()
            job.progress = 5
            session.commit()
    finally:
        session.close()


def _mark_job_done(job_id: int) -> None:
    session = _get_session()
    try:
        job = session.get(Job, job_id)
        if job:
            job.status = JobStatus.DONE.value
            job.progress = 100
            job.error = None
            job.finished_at = datetime.utcnow()
            session.commit()
    finally:
        session.close()


def _mark_job_failed(job_id: int, error: str) -> None:
    session = _get_session()
    try:
        job = session.get(Job, job_id)
        if job:
            job.status = JobStatus.FAILED.value
            job.error = error
            job.finished_at = datetime.utcnow()
            session.commit()
    finally:
        session.close()


def _handle_failure(job_id: int, exc: Exception) -> None:
    """Retry job theo max_retries; hết lượt thì đẩy vào dead-letter (failed)."""
    log = _job_logger(job_id)
    session = _get_session()
    try:
        job = session.get(Job, job_id)
        if not job:
            return

        if job.retry_count < job.max_retries:
            job.retry_count += 1
            job.status = JobStatus.QUEUED.value
            job.progress = 0
            job.finished_at = None
            job.error = f"Lần thử {job.retry_count}/{job.max_retries}: {exc}"
            session.commit()
            log.warning("Job %s xếp hàng thử lại (%d/%d)", job_id, job.retry_count, job.max_retries)
            enqueue_job(job_id)
        else:
            job.status = JobStatus.FAILED.value
            job.error = f"[dead-letter] {exc}"
            job.finished_at = datetime.utcnow()
            session.commit()
            log.error("Job %s vào dead-letter sau %d lần thử", job_id, job.retry_count)
    finally:
        session.close()


def _pick_clips_for_auto(job: Job, session: Session) -> list[Clip]:
    if job.selected_clip_ids:
        clips = _pick_clips_for_manual(job, session)
        completed = {output.candidate_index for output in job.outputs}
        if len(clips) != job.requested_count:
            raise ValueError("Danh sách clip tự động không đủ; hãy tạo job mới")
        if any(clip.used_count > 0 for i, clip in enumerate(clips) if i not in completed):
            raise ValueError("Clip của job đã được dùng; hãy tạo job mới hoặc chọn render thủ công")
        return clips
    clips = (
        session.query(Clip)
        .filter(
            Clip.orientation.in_(("portrait", "vertical")),
            Clip.duration_s > 0,
            Clip.used_count == 0,
            ~((Clip.provider == "local") & Clip.source_id.in_(TEST_CLIP_IDS)),
        )
        .order_by(func.random())
        .limit(job.requested_count)
        .all()
    )
    if not clips:
        raise ValueError(
            "Không có clip dọc thật phù hợp trong kho; các mẫu sọc màu không được dùng tự động. "
            "Mở Kho clip, chọn kênh và bấm Tải clip trước khi tạo video."
        )
    if len(clips) < job.requested_count:
        raise ValueError(
            f"Cần {job.requested_count} clip chưa dùng nhưng chỉ có {len(clips)}. "
            "Hãy tải thêm clip hoặc giảm số ứng viên."
        )
    return clips


def _pick_clips_for_manual(job: Job, session: Session) -> list[Clip]:
    if not job.selected_clip_ids:
        raise ValueError("Chế độ manual cần chọn ít nhất một clip")
    clips = session.query(Clip).filter(Clip.id.in_(job.selected_clip_ids)).all()
    if len(clips) != len(job.selected_clip_ids):
        raise ValueError("Một số clip đã bị xoá hoặc không tồn tại")
    clips_by_id = {clip.id: clip for clip in clips}
    return [clips_by_id[clip_id] for clip_id in job.selected_clip_ids]


def _pick_clips_for_own_video(job: Job, session: Session) -> list[Clip]:
    """Tạo clip ảo từ video của người dùng."""
    if not job.own_video_path:
        raise ValueError("Chế độ own_video cần đường dẫn video")
    from pathlib import Path

    video_path = Path(job.own_video_path)
    if not video_path.exists():
        raise ValueError(f"Video không tồn tại: {job.own_video_path}")
    # Tạo Clip tạm để dùng pipeline hiện có
    clip = Clip(
        path=str(video_path),
        orientation="portrait",
        width=1080,
        height=1920,
        duration_s=0,  # sẽ cập nhật sau khi probe trong _process_job
    )
    return [clip]


def _pick_music_for_auto(channel, session: Session):
    if channel.music_mood:
        music = (
            session.query(Music)
            .filter(Music.mood == channel.music_mood)
            .order_by(Music.used_count.asc(), func.random())
            .first()
        )
        if music:
            return music
    return session.query(Music).order_by(Music.used_count.asc(), func.random()).first()


def _pick_caption_for_auto(channel, session: Session):
    from app.models import Caption

    return (
        session.query(Caption)
        .filter(Caption.channel_id == channel.id, Caption.active)
        .order_by(Caption.used_count.asc(), func.random())
        .first()
    )


def _create_output_record(
    session: Session,
    job: Job,
    channel,
    caption,
    music,
    candidate_index: int,
    output_path: str,
    thumbnail_path: str,
    duration_s: float,
    selected_clips: list[Clip],
) -> Output:
    caption_text = ""
    hashtags: list[str] = []
    if caption:
        caption_text = f"{caption.hook}\n\n{caption.text}" if caption.hook else caption.text
        hashtags = caption.hashtags or []
        caption.used_count += 1
        caption.last_used_at = datetime.utcnow()

    if music:
        music.used_count += 1
        music.last_used_at = datetime.utcnow()

    source_clip_ids = []
    for clip in selected_clips:
        if clip.id is not None:
            source_clip_ids.append(clip.id)
            clip.used_count += 1
            clip.last_used_at = datetime.utcnow()

    output = Output(
        source_clip_ids=source_clip_ids,
        job_id=job.id,
        channel_id=channel.id,
        caption_id=caption.id if caption else None,
        music_id=music.id if music else None,
        candidate_index=candidate_index,
        path=output_path,
        thumbnail_path=thumbnail_path,
        caption_text=caption_text,
        hashtags=hashtags,
        duration_s=duration_s,
        status=OutputStatus.DRAFT.value,
    )
    session.add(output)
    return output


def _process_job(job_id: int) -> None:
    log = _job_logger(job_id)
    _mark_job_running(job_id)
    session = _get_session()

    try:
        job = session.get(Job, job_id)
        if not job:
            raise ValueError(f"Job {job_id} không tồn tại")

        channel = session.get(Channel, job.channel_id)
        if not channel:
            raise ValueError(f"Channel {job.channel_id} không tồn tại")

        # Get clips based on mode
        if job.mode == JobMode.AUTO.value:
            clips = _pick_clips_for_auto(job, session)
            job.selected_clip_ids = [clip.id for clip in clips]
            session.commit()
            music = _pick_music_for_auto(channel, session)
            caption = _pick_caption_for_auto(channel, session)
        elif job.mode == JobMode.MANUAL.value:
            clips = _pick_clips_for_manual(job, session)
            music = _pick_music_for_auto(channel, session)
            caption = _pick_caption_for_auto(channel, session)
        elif job.mode == JobMode.OWN_VIDEO.value:
            # For own_video, probe the video first to get duration
            from app.core import ffmpeg as ff

            info = ff.probe(job.own_video_path)
            clips = _pick_clips_for_own_video(job, session)
            # Update clip duration from probed video
            clips[0].duration_s = info.duration
            music = _pick_music_for_auto(channel, session)
            caption = _pick_caption_for_auto(channel, session)
        else:
            raise ValueError(f"Chế độ {job.mode} không hỗ trợ")

        if not clips:
            raise ValueError("Không tìm thấy clip phù hợp")

        caption_text = ""
        if caption:
            caption_text = f"{caption.hook}\n\n{caption.text}" if caption.hook else caption.text

        # Nếu retry, bỏ qua các ứng viên đã render xong để không tạo trùng.
        completed = {o.candidate_index for o in job.outputs}

        for i in range(job.requested_count):
            if i in completed:
                log.info("Bỏ qua ứng viên %d đã có", i)
                continue

            _update_job_progress(job_id, 10 + int(80 * i / job.requested_count))

            selected_clips = [clips[i]] if job.mode == JobMode.AUTO.value else clips

            # Generate TTS if enabled for this channel
            tts_result = None
            if should_generate_tts(channel, caption_text):
                voice = get_voice_for_channel(channel)
                try:
                    tts_result = synthesize_tts(caption_text, voice=voice)
                    log.info(
                        "TTS generated: %.1fs (cached=%s)",
                        tts_result.duration_s,
                        tts_result.cached,
                    )
                except Exception as e:
                    log.warning("TTS generation failed, continuing without TTS: %s", e)

            # Calculate effective duration: max of channel duration and TTS duration
            effective_duration = channel.duration_s
            if tts_result:
                effective_duration = max(
                    channel.duration_s, tts_result.duration_s + 1.0
                )  # +1s buffer

            plan = build_render_plan(channel, selected_clips, music, i, caption_text, tts_result)
            # Override duration in plan
            plan.duration_s = effective_duration
            output_path, duration = run_render(plan)

            _create_output_record(
                session=session,
                job=job,
                channel=channel,
                caption=caption,
                music=music,
                candidate_index=i,
                output_path=str(output_path),
                thumbnail_path=str(plan.thumbnail_path),
                duration_s=duration,
                selected_clips=selected_clips,
            )

            session.commit()
            _update_job_progress(job_id, 10 + int(80 * (i + 1) / job.requested_count))

        _update_job_progress(job_id, 95)
        _mark_job_done(job_id)
        log.info("Job %s hoàn thành", job_id)

    except Exception as exc:
        # Rollback trước khi ghi trạng thái, nếu không session có thể kẹt transaction.
        session.rollback()
        log.exception("Job %s thất bại: %s", job_id, exc)
        _handle_failure(job_id, exc)
    finally:
        session.close()


def _worker_loop() -> None:
    global _shutdown
    logger.info("Render worker started")
    while not _shutdown:
        try:
            job_id = _job_queue.get(timeout=1.0)
        except Exception:
            continue
        try:
            _process_job(job_id)
        finally:
            _job_queue.task_done()
    logger.info("Render worker stopped")


def start_worker() -> None:
    global _worker_thread
    if _worker_thread and _worker_thread.is_alive():
        return
    _worker_thread = threading.Thread(target=_worker_loop, daemon=True, name="render-worker")
    _worker_thread.start()


def stop_worker() -> None:
    global _shutdown, _worker_thread
    _shutdown = True
    if _worker_thread:
        _worker_thread.join(timeout=5.0)
        _worker_thread = None


def enqueue_job(job_id: int) -> None:
    _job_queue.put(job_id)


def get_queue_size() -> int:
    return _job_queue.qsize()
