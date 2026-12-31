"""CLI entrypoint for Satisfying Physics Pipeline (`python -m app.satisfying`)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import SessionLocal
from app.models import Channel, CreativeIdea, Job, JobStatus, ProductionProject
from app.services.experiment_worker import (
    _get_job_meta,
    build_experiment_worker,
    enqueue_experiment_job,
)
from app.services.production_engine import ProductionState
from app.services.satisfying_brain import (
    SatisfyingPlan,
    build_weekly_format_report,
    select_next_satisfying_plan,
)


def _run_alembic_upgrade_head(bind: Any) -> None:
    """Apply Alembic migrations to head (or stamp if schema was pre-created in tests)."""
    ini_path = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = AlembicConfig(str(ini_path))
    cfg.attributes["configure_logger"] = False
    tables = set(sa_inspect(bind).get_table_names())
    if "alembic_version" not in tables and "channels" in tables:
        alembic_command.stamp(cfg, "head")
    else:
        alembic_command.upgrade(cfg, "head")


def _resolve_channel(
    session: Session,
    *,
    channel_id: int | None = None,
    market: str | None = None,
    allow_create: bool = False,
) -> Channel:
    if channel_id is not None:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise SystemExit(f"Channel id={channel_id} not found")
        if (
            market is not None
            and (ch.market_region or "").strip().upper() != market.strip().upper()
        ):
            raise SystemExit(
                f"Channel id={channel_id} has market={ch.market_region}, expected {market}"
            )
        return ch

    if market is not None:
        m_norm = market.strip().upper()
        matches = session.scalars(
            select(Channel)
            .where(func.upper(Channel.market_region) == m_norm)
            .order_by(Channel.id.asc())
        ).all()
        if len(matches) > 1:
            raise SystemExit(
                f"Ambiguous market={m_norm}: {len(matches)} channels found; pass --channel-id"
            )
        if len(matches) == 1:
            return matches[0]
        if not allow_create:
            raise SystemExit(
                f"No channel found for market={m_norm}. Run 'plan --market {m_norm}' first."
            )
        is_jp = m_norm == "JP"
        ch = Channel(
            name="OrbitReel JP" if is_jp else "OrbitReel US",
            slug="orbitreel-jp" if is_jp else "orbitreel-us",
            niche="satisfying",
            market_region="JP" if is_jp else "US",
            language="ja" if is_jp else "en",
            timezone="Asia/Tokyo" if is_jp else "America/New_York",
            active=True,
        )
        session.add(ch)
        session.commit()
        session.refresh(ch)
        return ch

    all_channels = session.scalars(select(Channel).order_by(Channel.id.asc())).all()
    if len(all_channels) > 1:
        raise SystemExit(
            f"Ambiguous channel: {len(all_channels)} channels exist; "
            "specify --channel-id or --market US|JP"
        )
    if len(all_channels) == 1:
        return all_channels[0]
    if not allow_create:
        raise SystemExit("No channels found in database. Run 'plan --market US|JP' first.")

    ch = Channel(
        name="OrbitReel US",
        slug="orbitreel-us",
        niche="satisfying",
        market_region="US",
        language="en",
        timezone="America/New_York",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def produce_satisfying_project(
    session_factory: sessionmaker[Session],
    *,
    channel_id: int,
    preferred_variant: str | None = None,
    seed: int | None = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
    max_steps: int = 10,
) -> tuple[SatisfyingPlan, Job, ProductionProject]:
    """Plan, enqueue, and run satisfying worker to awaiting_review (dry_run=True)."""
    with session_factory() as session:
        plan = select_next_satisfying_plan(
            session,
            channel_id,
            preferred_variant=preferred_variant,
            seed=seed,
        )
        idea = CreativeIdea(
            channel_id=channel_id,
            pillar="satisfying",
            title=f"{plan.variant} (seed={plan.seed})",
            hook_question=plan.reason,
            hypothesis=(
                f"family={plan.family}, palette={plan.palette}, scale={plan.harmonic_scale}"
            ),
            simulation_spec_json={
                "template": plan.variant,
                "family": plan.family,
                "palette": plan.palette,
                "harmonic_scale": plan.harmonic_scale,
                "seed": plan.seed,
                "width": int(width),
                "height": int(height),
                "fps": int(fps),
                "duration_s": float(duration_s),
                "dry_run": True,
            },
            status="idea",
        )
        session.add(idea)
        session.commit()
        session.refresh(idea)
        job = enqueue_experiment_job(
            session,
            channel_id=channel_id,
            idea_id=idea.id,
            seed=plan.seed,
        )
        job_id = job.id

    worker = build_experiment_worker(session_factory=session_factory)
    executed = 0
    while executed < max_steps:
        ran_id = worker.run_once()
        if ran_id is None:
            break
        executed += 1
        with session_factory() as session:
            cur = session.get(Job, job_id)
            if cur is not None and (
                cur.step_state == ProductionState.AWAITING_REVIEW.value
                or cur.status == JobStatus.FAILED.value
            ):
                break

    with session_factory() as session:
        final_job = session.get(Job, job_id)
        if final_job is None:
            raise RuntimeError(f"Satisfying job {job_id} disappeared")
        if (
            final_job.status == JobStatus.FAILED.value
            or final_job.step_state != ProductionState.AWAITING_REVIEW.value
        ):
            raise RuntimeError(
                f"Satisfying job {job_id} did not reach awaiting_review "
                f"(status={final_job.status}, step_state={final_job.step_state}, "
                f"error={final_job.error})"
            )
        meta = _get_job_meta(session, job_id)
        proj = session.get(ProductionProject, int(meta["project_id"]))
        if proj is None:
            raise RuntimeError(f"ProductionProject missing for satisfying job {job_id}")
        session.expunge(final_job)
        session.expunge(proj)
        return plan, final_job, proj


def cmd_plan(
    *,
    channel_id: int | None = None,
    market: str | None = None,
    preferred_variant: str | None = None,
    seed: int | None = None,
) -> int:
    with SessionLocal() as session:
        _run_alembic_upgrade_head(session.get_bind())
        ch = _resolve_channel(session, channel_id=channel_id, market=market, allow_create=True)
        plan = select_next_satisfying_plan(
            session,
            ch.id,
            preferred_variant=preferred_variant,
            seed=seed,
        )
        print(json.dumps({"channel_id": ch.id, **plan.model_dump()}, ensure_ascii=False))
    return 0


def cmd_produce(
    *,
    channel_id: int | None = None,
    market: str | None = None,
    preferred_variant: str | None = None,
    seed: int | None = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> int:
    with SessionLocal() as session:
        _run_alembic_upgrade_head(session.get_bind())
        ch = _resolve_channel(session, channel_id=channel_id, market=market, allow_create=True)
        resolved_channel_id = ch.id

    plan, job, proj = produce_satisfying_project(
        SessionLocal,
        channel_id=resolved_channel_id,
        preferred_variant=preferred_variant,
        seed=seed,
        width=width,
        height=height,
        fps=fps,
        duration_s=duration_s,
    )
    payload = {
        "dry_run": True,
        "channel_id": resolved_channel_id,
        "job_id": job.id,
        "step_state": job.step_state,
        "project_id": proj.id,
        "project_status": proj.status,
        "plan": plan.model_dump(),
        "qa_passed": bool((proj.qa_report or {}).get("passed")),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_weekly_report(*, channel_id: int | None = None, market: str | None = None) -> int:
    with SessionLocal() as session:
        _run_alembic_upgrade_head(session.get_bind())
        ch = _resolve_channel(session, channel_id=channel_id, market=market, allow_create=False)
        report = build_weekly_format_report(session, ch.id)
        print(json.dumps(report, ensure_ascii=False))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.satisfying",
        description="OrbitReel Satisfying Physics Pipeline CLI (dry_run=True always)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", help="Select next satisfying physics plan")
    p_plan.add_argument("--channel-id", type=int, default=None)
    p_plan.add_argument("--market", choices=["US", "JP"], default=None)
    p_plan.add_argument("--preferred-variant", type=str, default=None)
    p_plan.add_argument("--seed", type=int, default=None)

    p_prod = sub.add_parser(
        "produce",
        help="Plan, enqueue, and render a satisfying video to awaiting_review (dry_run=True)",
    )
    p_prod.add_argument("--channel-id", type=int, default=None)
    p_prod.add_argument("--market", choices=["US", "JP"], default=None)
    p_prod.add_argument("--preferred-variant", type=str, default=None)
    p_prod.add_argument("--seed", type=int, default=None)
    p_prod.add_argument("--width", type=int, default=1080)
    p_prod.add_argument("--height", type=int, default=1920)
    p_prod.add_argument("--fps", type=int, default=60)
    p_prod.add_argument("--duration-s", type=float, default=20.0)

    p_rep = sub.add_parser("weekly-report", help="Print 7-day satisfying format report")
    p_rep.add_argument("--channel-id", type=int, default=None)
    p_rep.add_argument("--market", choices=["US", "JP"], default=None)

    args = parser.parse_args(argv)
    if args.command == "plan":
        return cmd_plan(
            channel_id=args.channel_id,
            market=args.market,
            preferred_variant=args.preferred_variant,
            seed=args.seed,
        )
    if args.command == "produce":
        return cmd_produce(
            channel_id=args.channel_id,
            market=args.market,
            preferred_variant=args.preferred_variant,
            seed=args.seed,
            width=args.width,
            height=args.height,
            fps=args.fps,
            duration_s=args.duration_s,
        )
    if args.command == "weekly-report":
        return cmd_weekly_report(channel_id=args.channel_id, market=args.market)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
