"""CLI entrypoint for the Experiment Pipeline: `python -m app.experiment seed|enqueue|run`."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect

from app.core.db import SessionLocal
from app.models import Channel, CreativeIdea, Job, JobMode, JobStatus
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.ideas_bank import seed_ideas_into_db
from app.services.production_engine import ProductionState


def _run_alembic_upgrade_head(bind) -> None:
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
    session,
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
                f"No channel found for market={m_norm}. Run 'seed --market {m_norm}' first."
            )
        is_jp = m_norm == "JP"
        ch = Channel(
            name="OrbitReel JP" if is_jp else "OrbitReel US",
            slug="orbitreel-jp" if is_jp else "orbitreel-us",
            niche="math",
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
        raise SystemExit("No channels found in database. Run 'seed' first.")

    ch = Channel(
        name="OrbitReel US",
        slug="orbitreel-us",
        niche="math",
        market_region="US",
        language="en",
        timezone="America/New_York",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def cmd_seed(*, channel_id: int | None = None, market: str | None = None) -> int:
    with SessionLocal() as session:
        _run_alembic_upgrade_head(session.get_bind())
        ch = _resolve_channel(session, channel_id=channel_id, market=market, allow_create=True)
        inserted = seed_ideas_into_db(session, ch.id)
        print(f"Seeded {inserted} ideas for channel={ch.id} ({ch.slug}, market={ch.market_region})")
    return 0


def cmd_enqueue(
    *,
    idea_code: str,
    seed: int = 101,
    channel_id: int | None = None,
    market: str | None = None,
) -> int:
    code_norm = idea_code.strip().upper()
    with SessionLocal() as session:
        ch = _resolve_channel(session, channel_id=channel_id, market=market, allow_create=False)
        ideas = session.scalars(
            select(CreativeIdea)
            .where(CreativeIdea.channel_id == ch.id)
            .order_by(CreativeIdea.id.asc())
        ).all()
        target = next(
            (
                i
                for i in ideas
                if str((i.simulation_spec_json or {}).get("code") or "").strip().upper()
                == code_norm
            ),
            None,
        )
        if target is None:
            raise SystemExit(
                f"Idea code={code_norm!r} not found for channel={ch.id} ({ch.slug}). "
                "Run 'seed' first."
            )
        job = enqueue_experiment_job(
            session,
            channel_id=ch.id,
            idea_id=target.id,
            seed=seed,
        )
        print(
            f"Enqueued job={job.id} mode={job.mode} step_state={job.step_state} "
            f"idea={code_norm} channel={ch.id} ({ch.market_region})"
        )
    return 0


def cmd_run(*, max_steps: int = 20) -> int:
    worker = build_experiment_worker(session_factory=SessionLocal)
    executed = 0
    touched_job_ids: list[int] = []
    while executed < max_steps:
        job_id = worker.run_once()
        if job_id is None:
            break
        executed += 1
        if job_id not in touched_job_ids:
            touched_job_ids.append(job_id)
        with SessionLocal() as session:
            job = session.get(Job, job_id)
            if job is not None:
                print(
                    f"Step {executed}: job={job.id} status={job.status} "
                    f"step_state={job.step_state} error={job.error or '-'}"
                )
            else:
                print(f"Step {executed}: job={job_id} (missing)")

    failed = False
    with SessionLocal() as session:
        check_ids = touched_job_ids
        if not check_ids:
            latest = session.scalars(
                select(Job)
                .where(Job.mode == JobMode.EXPERIMENT_PIPELINE.value)
                .order_by(Job.id.desc())
                .limit(10)
            ).all()
            check_ids = [j.id for j in latest]

        for jid in check_ids:
            job = session.get(Job, jid)
            if job is None:
                continue
            if job.status == JobStatus.FAILED.value or (
                job.step_state != ProductionState.AWAITING_REVIEW.value and jid in touched_job_ids
            ):
                failed = True
                print(
                    f"ERROR job={job.id} status={job.status} step_state={job.step_state} "
                    f"error={job.error or 'did not reach awaiting_review'}"
                )

    print(f"Experiment worker finished ({executed} steps executed)")
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.experiment",
        description="OrbitReel Experiment Pipeline CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Seed 24 ideas from orbitreel_ideas.json")
    p_seed.add_argument("--channel-id", type=int, default=None)
    p_seed.add_argument("--market", choices=["US", "JP"], default=None)

    p_enq = sub.add_parser("enqueue", help="Enqueue an experiment job by idea code (e.g. P3)")
    p_enq.add_argument("--idea", required=True, help="Idea code such as P3, A1, V1")
    p_enq.add_argument("--seed", type=int, default=101)
    p_enq.add_argument("--channel-id", type=int, default=None)
    p_enq.add_argument("--market", choices=["US", "JP"], default=None)

    p_run = sub.add_parser("run", help="Run experiment worker until awaiting_review or idle")
    p_run.add_argument("--max-steps", type=int, default=20)

    args = parser.parse_args(argv)
    if args.command == "seed":
        return cmd_seed(channel_id=args.channel_id, market=args.market)
    if args.command == "enqueue":
        return cmd_enqueue(
            idea_code=args.idea,
            seed=args.seed,
            channel_id=args.channel_id,
            market=args.market,
        )
    if args.command == "run":
        return cmd_run(max_steps=args.max_steps)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
