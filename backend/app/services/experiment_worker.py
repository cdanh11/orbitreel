"""Mode-isolated ProductionEngine handlers for the Experiment Pipeline (OR-06)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    Channel,
    CreativeIdea,
    EditorialAudit,
    Job,
    JobMode,
    JobStatus,
    JobStep,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)
from app.publishers.youtube import _compute_file_sha256
from app.render.experiment_engine import render_experiment_video
from app.render.explainer_bridge import render_explainer_brief
from app.render.formats import get_format
from app.render.juicy_asmr import render_juicy_scenario
from app.render.satisfying_engine import render_satisfying_video
from app.render.voice_verified import _measure_mean_volume_db
from app.services.mcn import compute_next_golden_slot
from app.services.production_engine import (
    ProductionEngine,
    ProductionState,
    transition_job_state,
)
from app.services.research_brain import check_creative_duplicate
from app.services.satisfying_brain import (
    VARIANT_FAMILIES,
    _build_packaging_candidates,
    _extract_keyframes,
    check_brand_safety,
    generate_packaging_options,
)
from app.services.studio_publish import (
    publish_project_output_idempotent,
    verify_output_file_sha256,
)


def _is_satisfying_template(template: str | None) -> bool:
    """Return True when template names a registered satisfying physics format."""
    if not template:
        return False
    try:
        get_format(template)
        return True
    except ValueError:
        return False


def _package_rendered_video(
    video_path: Path,
    variant: str,
    language: str,
    sim_stats: Any,
    out_dir: Path,
    *,
    family: str,
) -> dict[str, Any]:
    """Generate 3 thumbnails and 3 brand-safe title/description candidates."""
    if variant in VARIANT_FAMILIES:
        return generate_packaging_options(video_path, variant, language, sim_stats, out_dir)
    lang = (language or "en").strip().lower()[:2]
    if lang not in ("en", "ja"):
        lang = "en"
    thumbnails = _extract_keyframes(video_path, variant, out_dir / "thumbs")
    candidates = _build_packaging_candidates(variant, lang, sim_stats, thumbnails)
    for item in candidates:
        check_brand_safety(item["title"], raise_on_fail=True)
        check_brand_safety(item["description"], raise_on_fail=True)
        for tag in item["hashtags"]:
            check_brand_safety(tag, raise_on_fail=True)
    return {
        "variant": variant,
        "family": family,
        "language": lang,
        "thumbnails": thumbnails,
        "candidates": candidates,
        "brand_safety_passed": True,
    }


def _apply_packaging_to_project(
    proj: ProductionProject,
    pkg: dict[str, Any],
    *,
    variant: str,
    seed: int,
    spec: dict[str, Any],
) -> list[str]:
    """Populate social_package candidates/options and return thumbnail_options."""
    candidates = list(pkg.get("candidates") or [])
    title_options = [str(c.get("title") or "") for c in candidates]
    thumbnail_options = [str(c.get("thumbnail_path") or "") for c in candidates]

    social_pkg = dict(proj.social_package or {})
    social_pkg["variant"] = variant
    social_pkg["family"] = pkg.get("family")
    if spec.get("palette"):
        social_pkg["palette"] = spec["palette"]
    if spec.get("harmonic_scale"):
        social_pkg["harmonic_scale"] = spec["harmonic_scale"]
    social_pkg["seed"] = seed
    social_pkg["candidates"] = candidates
    social_pkg["title_options"] = title_options
    social_pkg["thumbnail_options"] = thumbnail_options
    social_pkg["selected_option_index"] = 0
    if candidates:
        first = candidates[0]
        proj.title = str(first.get("title") or proj.title)[:200]
        yt = dict(social_pkg.get("youtube") or {})
        yt["title"] = str(first.get("title") or yt.get("title") or proj.title)[:100]
        yt["caption"] = str(first.get("description") or yt.get("caption") or "")
        yt["hashtags"] = list(first.get("hashtags") or yt.get("hashtags") or [])
        yt["thumbnail_path"] = str(first.get("thumbnail_path") or "")
        social_pkg["youtube"] = yt
    proj.social_package = social_pkg
    return thumbnail_options


def _get_job_meta(session: Session, job_id: int) -> dict[str, Any]:
    """Aggregate checkpoint metadata stored in JobStep payloads for a job."""
    steps = session.scalars(
        select(JobStep).where(JobStep.job_id == job_id).order_by(JobStep.id.asc())
    ).all()
    meta: dict[str, Any] = {}
    for st in steps:
        if isinstance(st.payload_json, dict):
            meta.update(st.payload_json)
    return meta


def enqueue_experiment_job(
    session: Session,
    *,
    channel_id: int,
    idea_id: int,
    seed: int = 101,
    idempotency_key: str | None = None,
) -> Job:
    """Create a mode='experiment_pipeline' Job seeded with idea_id and seed."""
    now = datetime.utcnow()
    job = Job(
        channel_id=channel_id,
        mode=JobMode.EXPERIMENT_PIPELINE.value,
        status=JobStatus.QUEUED.value,
        step_state=ProductionState.PLANNED.value,
        idempotency_key=idempotency_key,
    )
    session.add(job)
    session.flush()
    session.add(
        JobStep(
            job_id=job.id,
            step_name="enqueue",
            status="completed",
            attempt=1,
            payload_json={"idea_id": idea_id, "seed": seed, "channel_id": channel_id},
            started_at=now,
            finished_at=now,
        )
    )
    session.commit()
    session.refresh(job)
    return job


def advance_approved_experiment_job(session: Session, project_id: int) -> Job | None:
    """Advance an experiment_pipeline Job parked at awaiting_review to approved."""
    steps = session.scalars(
        select(JobStep).where(JobStep.step_name == "planned").order_by(JobStep.id.desc())
    ).all()
    target_job_id: int | None = None
    for st in steps:
        if isinstance(st.payload_json, dict) and st.payload_json.get("project_id") == project_id:
            target_job_id = st.job_id
            break
    if target_job_id is None:
        return None
    job = session.get(Job, target_job_id)
    if (
        job is None
        or job.mode != JobMode.EXPERIMENT_PIPELINE.value
        or job.step_state != ProductionState.AWAITING_REVIEW.value
    ):
        return None
    transition_job_state(session, job, ProductionState.APPROVED)
    session.commit()
    session.refresh(job)
    return job


def build_experiment_worker(
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
    worker_id: str | None = None,
    lock_path: Path | str | None = None,
    output_root: Path | None = None,
) -> ProductionEngine:
    """Build a ProductionEngine isolated to mode='experiment_pipeline'."""
    engine = ProductionEngine(
        session_factory=session_factory,
        worker_id=worker_id,
        lock_path=lock_path,
        allowed_modes={JobMode.EXPERIMENT_PIPELINE.value},
    )

    def handle_planned(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        idea_id = int(meta["idea_id"])
        seed = int(meta.get("seed", 101))
        idea = session.get(CreativeIdea, idea_id)
        if idea is None:
            raise RuntimeError(f"CreativeIdea {idea_id} not found")

        existing_pid = meta.get("project_id")
        proj = session.get(ProductionProject, int(existing_pid)) if existing_pid else None
        if proj is None:
            ch = session.get(Channel, job.channel_id)
            is_jp = bool(
                ch
                and (
                    (ch.language or "").lower().startswith("ja")
                    or (ch.market_region or "").upper() == "JP"
                )
            )
            lang = "ja" if is_jp else "en"
            raw_spec = dict(idea.simulation_spec_json or {})
            loc_title = str(
                (raw_spec.get("title_jp") if is_jp else raw_spec.get("title_us")) or idea.title
            ).strip()
            loc_hook = str(
                (raw_spec.get("hook_jp") if is_jp else raw_spec.get("hook_us"))
                or idea.hook_question
            ).strip()
            loc_choices = list(
                (raw_spec.get("choices_ja") if is_jp else raw_spec.get("choices_en"))
                or raw_spec.get("choices")
                or []
            )
            loc_explanation = str(
                (raw_spec.get("explanation_ja") if is_jp else raw_spec.get("explanation_en"))
                or idea.hypothesis
            ).strip()
            spec = {
                **raw_spec,
                "language": lang,
                "title": loc_title,
                "hook": loc_hook,
                "choices": loc_choices,
                "explanation": loc_explanation,
                "voice_enabled": raw_spec.get("voice_enabled", True),
            }
            check_creative_duplicate(
                session,
                job.channel_id,
                title=loc_title,
                mode=str(spec.get("template") or ""),
                raise_on_duplicate=True,
            )
            hashtags = ["数学", "物理", "shorts"] if is_jp else ["math", "physics", "shorts"]
            proj = ProductionProject(
                channel_id=job.channel_id,
                title=loc_title[:200],
                pillar=idea.pillar,
                language=lang,
                status=ProjectStatus.SCRIPTING.value,
                brief_json={
                    "idea_id": idea.id,
                    "seed": seed,
                    "ja_reviewed": bool(raw_spec.get("ja_reviewed", False)),
                    "simulation_spec": spec,
                },
                script_json={
                    "hook": loc_hook,
                    "explanation": loc_explanation,
                    "choices": loc_choices,
                    "answer": str(raw_spec.get("answer") or ""),
                },
                social_package={
                    "youtube": {
                        "title": loc_title[:100],
                        "caption": f"{loc_hook}\n\n{loc_explanation}".strip(),
                        "hashtags": hashtags,
                    }
                },
            )
            session.add(proj)
            session.flush()
            session.add(
                JobStep(
                    job_id=job.id,
                    step_name="planned",
                    status="completed",
                    attempt=1,
                    payload_json={"project_id": proj.id, "idea_id": idea.id, "seed": seed},
                )
            )
            session.commit()
        return ProductionState.SCRIPTED

    def handle_scripted(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        if proj is None:
            raise RuntimeError("Missing ProductionProject for scripted job")

        if proj.output_id:
            existing_out = session.get(Output, proj.output_id)
            if existing_out and existing_out.path and Path(existing_out.path).is_file():
                return ProductionState.RENDERED

        brief = dict(proj.brief_json or {})
        seed = int(brief.get("seed", meta.get("seed", 101)))
        spec = dict(brief.get("simulation_spec") or {})
        tpl = str(spec.get("template") or "").strip()
        content_brief = brief.get("content_brief")
        target_engine = (
            str(content_brief.get("target_engine") or "").strip()
            if isinstance(content_brief, dict)
            else ""
        )
        base_out = output_root or Path(get_settings().out_dir)
        render_dir = base_out / f"exp_job_{job.id}"

        if target_engine == "juicy_asmr":
            render_dir.mkdir(parents=True, exist_ok=True)
            scenario = str(
                content_brief.get("template_id") or tpl or "shrinking_ring_escape"
            ).strip()
            melody = str(
                (content_brief.get("audio_spec") or {}).get("melody")
                or spec.get("melody")
                or "pentatonic_arpeggio"
            )
            palette = str(
                (content_brief.get("render_params") or {}).get("palette")
                or spec.get("palette")
                or "obsidian_neon"
            )
            out_video_path = render_dir / f"{scenario}_seed_{seed}.mp4"
            video_path, sim_stats, qa_report = render_juicy_scenario(
                scenario,
                seed=seed,
                out_path=out_video_path,
                width=int(spec.get("width", 1080)),
                height=int(spec.get("height", 1920)),
                fps=int(spec.get("fps", 60)),
                duration_s=float(spec.get("duration_s", 20.0)),
                melody=melody,
                palette=palette,
            )
            pkg = _package_rendered_video(
                video_path,
                scenario,
                proj.language,
                sim_stats,
                render_dir,
                family="juicy_asmr",
            )
            thumbnail_options = _apply_packaging_to_project(
                proj, pkg, variant=scenario, seed=seed, spec=spec
            )
            proj.qa_report = {
                "qa_type": "physics_qa",
                "variant": scenario,
                "seed": seed,
                "passed": bool(qa_report.passed),
                "checks": dict(qa_report.checks),
                "metrics": dict(qa_report.metrics),
                "failures": list(qa_report.failures),
                "sim_stats": asdict(sim_stats),
                "hunter_score": brief.get("hunter_score"),
                "hunter_sources": brief.get("hunter_sources"),
            }
            try:
                duration_s = float(ff.probe(video_path).duration)
            except Exception:
                duration_s = float(spec.get("duration_s", 20.0))

            out = Output(
                job_id=job.id,
                channel_id=job.channel_id,
                path=str(video_path),
                thumbnail_path=thumbnail_options[0] if thumbnail_options else None,
                caption_text=proj.title,
                hashtags=list(
                    ((proj.social_package or {}).get("youtube") or {}).get("hashtags")
                    or [proj.pillar, "shorts"]
                ),
                duration_s=duration_s,
                seed=seed,
                content_sha256=_compute_file_sha256(video_path),
                status=OutputStatus.DRAFT.value,
                social_package=proj.social_package or {},
            )
        elif target_engine == "explainer_3d":
            render_dir.mkdir(parents=True, exist_ok=True)
            style_id = str(
                content_brief.get("template_id") or tpl or "kurzgesagt-cosmos"
            ).strip()
            w = int(spec.get("width", 1080))
            h = int(spec.get("height", 1920))
            aspect = "16:9" if w > h else "9:16"
            res = render_explainer_brief(
                content_brief,
                out_dir=render_dir,
                aspect=aspect,
                run_readcheck=True,
            )
            pkg = _package_rendered_video(
                res.video_path,
                style_id,
                proj.language,
                None,
                render_dir,
                family="explainer_3d",
            )
            thumbnail_options = _apply_packaging_to_project(
                proj, pkg, variant=style_id, seed=seed, spec=spec
            )
            qa_passed = bool(res.readcheck_passed and (-15.0 <= res.lufs <= -13.0))
            proj.qa_report = {
                "qa_type": "explainer_qa",
                "style_id": res.style_id,
                "passed": qa_passed,
                "readcheck_passed": bool(res.readcheck_passed),
                "lufs": float(res.lufs),
                "true_peak_db": float(res.true_peak_db),
                "hunter_score": brief.get("hunter_score"),
                "hunter_sources": brief.get("hunter_sources"),
            }
            out = Output(
                job_id=job.id,
                channel_id=job.channel_id,
                path=str(res.video_path),
                thumbnail_path=thumbnail_options[0] if thumbnail_options else None,
                caption_text=proj.title,
                hashtags=list(
                    ((proj.social_package or {}).get("youtube") or {}).get("hashtags")
                    or [proj.pillar, "shorts"]
                ),
                duration_s=res.duration_s,
                seed=seed,
                content_sha256=res.content_sha256,
                status=OutputStatus.DRAFT.value,
                social_package=proj.social_package or {},
            )
        elif _is_satisfying_template(tpl):
            render_dir.mkdir(parents=True, exist_ok=True)
            out_video_path = render_dir / f"{tpl}_seed_{seed}.mp4"
            video_path, sim_stats, qa_report = render_satisfying_video(
                tpl,
                seed=seed,
                out_path=out_video_path,
                width=int(spec.get("width", 1080)),
                height=int(spec.get("height", 1920)),
                fps=int(spec.get("fps", 60)),
                duration_s=float(spec.get("duration_s", 20.0)),
            )
            pkg = generate_packaging_options(
                video_path,
                tpl,
                proj.language,
                sim_stats,
                render_dir,
            )
            candidates = list(pkg.get("candidates") or [])
            title_options = [str(c.get("title") or "") for c in candidates]
            thumbnail_options = [str(c.get("thumbnail_path") or "") for c in candidates]

            social_pkg = dict(proj.social_package or {})
            social_pkg["variant"] = tpl
            social_pkg["family"] = pkg.get("family")
            if spec.get("palette"):
                social_pkg["palette"] = spec["palette"]
            if spec.get("harmonic_scale"):
                social_pkg["harmonic_scale"] = spec["harmonic_scale"]
            social_pkg["seed"] = seed
            social_pkg["candidates"] = candidates
            social_pkg["title_options"] = title_options
            social_pkg["thumbnail_options"] = thumbnail_options
            social_pkg["selected_option_index"] = 0
            if candidates:
                first = candidates[0]
                proj.title = str(first.get("title") or proj.title)[:200]
                yt = dict(social_pkg.get("youtube") or {})
                yt["title"] = str(first.get("title") or yt.get("title") or proj.title)[:100]
                yt["caption"] = str(first.get("description") or yt.get("caption") or "")
                yt["hashtags"] = list(first.get("hashtags") or yt.get("hashtags") or [])
                yt["thumbnail_path"] = str(first.get("thumbnail_path") or "")
                social_pkg["youtube"] = yt
            proj.social_package = social_pkg

            proj.qa_report = {
                "qa_type": "physics_qa",
                "variant": tpl,
                "seed": seed,
                "passed": bool(qa_report.passed),
                "checks": dict(qa_report.checks),
                "metrics": dict(qa_report.metrics),
                "failures": list(qa_report.failures),
                "sim_stats": asdict(sim_stats),
            }

            try:
                duration_s = float(ff.probe(video_path).duration)
            except Exception:
                duration_s = float(spec.get("duration_s", 20.0))

            out = Output(
                job_id=job.id,
                channel_id=job.channel_id,
                path=str(video_path),
                thumbnail_path=thumbnail_options[0] if thumbnail_options else None,
                caption_text=proj.title,
                hashtags=list(
                    (social_pkg.get("youtube") or {}).get("hashtags")
                    or [proj.pillar, "shorts"]
                ),
                duration_s=duration_s,
                seed=seed,
                content_sha256=_compute_file_sha256(video_path),
                status=OutputStatus.DRAFT.value,
                social_package=proj.social_package or {},
            )
        else:
            res = render_experiment_video(spec, seed=seed, output_dir=render_dir)
            out = Output(
                job_id=job.id,
                channel_id=job.channel_id,
                path=str(res.video_path),
                caption_text=proj.title,
                hashtags=[proj.pillar, "shorts"],
                duration_s=res.duration_s,
                seed=seed,
                content_sha256=res.content_sha256,
                status=OutputStatus.DRAFT.value,
                social_package=proj.social_package or {},
            )
        session.add(out)
        session.flush()
        proj.output_id = out.id
        proj.status = ProjectStatus.QA_CHECKING.value
        session.commit()
        return ProductionState.RENDERED

    def handle_rendered(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        if proj is None or not proj.output_id:
            raise RuntimeError("Missing project or output for QA")
        out = session.get(Output, proj.output_id)
        if out is None:
            raise RuntimeError(f"Output {proj.output_id} not found")

        verify_output_file_sha256(out)

        brief = dict(proj.brief_json or {})
        spec = dict(brief.get("simulation_spec") or {})
        tpl = str(spec.get("template") or "").strip()
        qa = dict(proj.qa_report or {})
        qa_type = qa.get("qa_type")
        is_physics_qa = (qa_type == "physics_qa") or _is_satisfying_template(tpl)
        is_explainer_qa = qa_type == "explainer_qa"

        if is_physics_qa or is_explainer_qa:
            if qa.get("passed") is not True:
                raise RuntimeError(
                    f"{qa_type or 'QA'} failed: {qa.get('failures') or qa}"
                )
            stage = "explainer_qa" if is_explainer_qa else "physics_qa"
            reasoning = (
                "Đã kiểm readcheck, LUFS (-15..-13) và SHA-256; chờ người duyệt."
                if is_explainer_qa
                else "Đã kiểm 6-gate Physics QA và SHA-256; chờ người duyệt."
            )
            session.add(
                EditorialAudit(
                    project_id=proj.id,
                    stage=stage,
                    topic_score=0,
                    rpm_score=0,
                    safety_score=0,
                    policy_flags=["awaiting_human_review"],
                    decision="needs_review",
                    reasoning=reasoning,
                    content_sha256=out.content_sha256,
                )
            )
            proj.qa_report = {
                **qa,
                "editorial_decision": "needs_review",
            }
            session.commit()
            return ProductionState.QA_PASSED

        proof_file = Path(out.path).parent / "proof.json"
        if not proof_file.is_file():
            raise RuntimeError(f"Missing proof.json beside {out.path}")
        mean_db = _measure_mean_volume_db(get_settings().resolve_ffmpeg(), Path(out.path))
        if mean_db < -35.0:
            raise RuntimeError(
                f"Silent video rejected by QA: mean_volume_db={mean_db:.1f} < -35.0 dB"
            )

        # Fail-closed: NEVER auto-mark 'passed' with score 100
        session.add(
            EditorialAudit(
                project_id=proj.id,
                stage="experiment_qa",
                topic_score=0,
                rpm_score=0,
                safety_score=0,
                policy_flags=["awaiting_human_review"],
                decision="needs_review",
                reasoning="Đã kiểm proof.json, SHA-256 và âm lượng; chờ người duyệt.",
            )
        )
        proj.qa_report = {
            "passed": True,
            "proof_verified": True,
            "mean_volume_db": mean_db,
            "editorial_decision": "needs_review",
        }
        session.commit()
        return ProductionState.QA_PASSED

    def handle_qa_passed(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        if proj is None:
            raise RuntimeError("Missing project for awaiting_review transition")
        proj.status = ProjectStatus.AWAITING_REVIEW.value
        session.commit()
        return ProductionState.AWAITING_REVIEW

    def handle_approved(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        if proj is None or proj.status != ProjectStatus.APPROVED.value:
            raise RuntimeError("Project is not in approved state")
        out = session.get(Output, proj.output_id) if proj.output_id else None
        if out is None:
            raise RuntimeError("Approved project has no Output")
        verify_output_file_sha256(out)
        return ProductionState.UPLOADING

    def handle_uploading(session: Session, job: Job) -> ProductionState:
        meta = _get_job_meta(session, job.id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        ch = session.get(Channel, job.channel_id)
        out = session.get(Output, proj.output_id) if (proj and proj.output_id) else None
        if proj is None or ch is None or out is None:
            raise RuntimeError("Missing project/channel/output for upload")

        yt_meta = (proj.social_package or {}).get("youtube") or {}
        scheduled_dt = compute_next_golden_slot(
            ch.timezone,
            buffer_hours=get_settings().scheduled_buffer_hours,
        )
        rec = publish_project_output_idempotent(
            session=session,
            project=proj,
            channel=ch,
            output=out,
            title=str(yt_meta.get("title") or proj.title),
            description=str(yt_meta.get("caption") or out.caption_text or ""),
            tags=list(yt_meta.get("hashtags") or out.hashtags or []),
            scheduled_dt=scheduled_dt,
            dry_run=bool(get_settings().experiment_upload_dry_run),
        )
        if rec.status in ("scheduled", "simulated"):
            return ProductionState.SCHEDULED
        if rec.status == "needs_reconcile":
            return ProductionState.NEEDS_RECONCILE
        raise RuntimeError(f"Upload did not schedule cleanly: status={rec.status} err={rec.error}")

    engine.register_handler(ProductionState.PLANNED, handle_planned)
    engine.register_handler(ProductionState.SCRIPTED, handle_scripted)
    engine.register_handler(ProductionState.RENDERED, handle_rendered)
    engine.register_handler(ProductionState.QA_PASSED, handle_qa_passed)
    engine.register_handler(ProductionState.APPROVED, handle_approved)
    engine.register_handler(ProductionState.UPLOADING, handle_uploading)
    return engine
