"""ContentBrief intake service bridging Content Hunter Brain to Experiment Pipeline."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Channel,
    Job,
    JobMode,
    JobStatus,
    JobStep,
    ProductionProject,
    ProjectStatus,
)
from app.services.experiment_worker import build_experiment_worker
from app.services.production_engine import ProductionState


def _ensure_repo_root_on_path() -> None:
    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def intake_content_brief(
    session: Session,
    channel_id: int,
    brief_dict: dict[str, Any],
    *,
    run_worker: bool = True,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
    output_root: Path | None = None,
) -> dict[str, Any]:
    """Validate a ContentBrief, create ProductionProject + Job, and optionally run worker."""
    _ensure_repo_root_on_path()
    from hunter.schema import ContentBrief

    brief = ContentBrief.model_validate(brief_dict)
    if brief.score.brand_safety <= 0:
        raise ValueError("ContentBrief rejected by brand_safety gate (brand_safety <= 0)")

    channel = session.get(Channel, channel_id)
    if channel is None:
        raise ValueError(f"Channel {channel_id} not found")

    lang = "ja" if brief.market == "JP" else "en"
    render_params = dict(brief.render_params or {})
    seed = int(render_params.get("seed", 42))
    aspect_ratio = "9:16" if width < height else ("16:9" if width > height else "1:1")
    title = (brief.hook_concept or brief.template_id or "Hunter Brief").strip()[:200]
    hashtags = (
        ["shorts", brief.target_engine]
        if lang == "en"
        else ["shorts", "物理", brief.target_engine]
    )

    serialized_brief = brief.model_dump(mode="json")
    hunter_score = brief.score.model_dump(mode="json")
    hunter_sources = [src.model_dump(mode="json") for src in brief.sources]

    proj = ProductionProject(
        channel_id=channel_id,
        title=title,
        content_type=brief.target_engine,
        source_mode="hunter",
        pillar=brief.target_engine,
        language=lang,
        aspect_ratio=aspect_ratio,
        status=ProjectStatus.SCRIPTING.value,
        brief_json={
            "seed": seed,
            "content_brief": serialized_brief,
            "hunter_score": hunter_score,
            "hunter_sources": hunter_sources,
            "simulation_spec": {
                **render_params,
                "template": brief.template_id,
                "target_engine": brief.target_engine,
                "width": int(width),
                "height": int(height),
                "fps": int(fps),
                "duration_s": float(duration_s),
                "melody": (brief.audio_spec or {}).get("melody", "pentatonic_arpeggio"),
            },
        },
        script_json={
            "hook": brief.hook_concept,
            "escalation": brief.escalation_arc,
            "climax": brief.climax_payoff,
        },
        social_package={
            "youtube": {
                "title": title[:100],
                "caption": (brief.climax_payoff or brief.hook_concept or "").strip(),
                "hashtags": hashtags,
            }
        },
    )
    session.add(proj)
    session.flush()

    now = datetime.utcnow()
    job = Job(
        channel_id=channel_id,
        mode=JobMode.EXPERIMENT_PIPELINE.value,
        status=JobStatus.QUEUED.value,
        step_state=ProductionState.SCRIPTED.value,
        idempotency_key=f"hunter:{brief.brief_id}:{channel_id}:{seed}",
    )
    session.add(job)
    session.flush()

    session.add(
        JobStep(
            job_id=job.id,
            step_name="planned",
            status="completed",
            attempt=1,
            payload_json={
                "project_id": proj.id,
                "brief_id": brief.brief_id,
                "seed": seed,
                "channel_id": channel_id,
            },
            started_at=now,
            finished_at=now,
        )
    )
    session.commit()
    session.refresh(proj)
    session.refresh(job)

    if run_worker:
        session_factory = sessionmaker(
            bind=session.get_bind(),
            autoflush=False,
            expire_on_commit=False,
        )
        worker = build_experiment_worker(
            session_factory=session_factory,
            output_root=output_root,
        )
        max_steps = 10
        executed = 0
        while executed < max_steps:
            ran_id = worker.run_once()
            if ran_id is None:
                break
            executed += 1
            session.expire_all()
            cur = session.get(Job, job.id)
            if cur is not None and (
                cur.step_state == ProductionState.AWAITING_REVIEW.value
                or cur.status == JobStatus.FAILED.value
            ):
                break

        session.expire_all()
        job = session.get(Job, job.id) or job
        proj = session.get(ProductionProject, proj.id) or proj
        if (
            job.status == JobStatus.FAILED.value
            or job.step_state != ProductionState.AWAITING_REVIEW.value
        ):
            raise RuntimeError(
                f"Hunter intake job {job.id} did not reach awaiting_review "
                f"(status={job.status}, step_state={job.step_state}, error={job.error})"
            )

    return {
        "project_id": proj.id,
        "job_id": job.id,
        "step_state": job.step_state,
        "project_status": proj.status,
        "qa_report": proj.qa_report or {},
    }
