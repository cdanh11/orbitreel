"""CLI entrypoint for the Experiment Pipeline: `python -m app.experiment seed|enqueue|run`."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Base, Channel, CreativeIdea
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.ideas_bank import seed_ideas_into_db


def _ensure_channel(session, *, channel_id: int | None = None, market: str = "US") -> Channel:
    if channel_id is not None:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise SystemExit(f"Channel id={channel_id} not found")
        return ch
    existing = session.scalar(select(Channel).order_by(Channel.id.asc()).limit(1))
    if existing is not None:
        return existing

    is_jp = market.strip().upper() == "JP"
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


def cmd_seed(*, channel_id: int | None = None, market: str = "US") -> int:
    with SessionLocal() as session:
        Base.metadata.create_all(session.get_bind())
        ch = _ensure_channel(session, channel_id=channel_id, market=market)
        inserted = seed_ideas_into_db(session, ch.id)
        print(f"Seeded {inserted} ideas for channel={ch.id} ({ch.slug})")
    return 0


def cmd_enqueue(*, idea_code: str, seed: int = 101, channel_id: int | None = None) -> int:
    code_norm = idea_code.strip().upper()
    with SessionLocal() as session:
        stmt = select(CreativeIdea).order_by(CreativeIdea.id.asc())
        if channel_id is not None:
            stmt = stmt.where(CreativeIdea.channel_id == channel_id)
        ideas = session.scalars(stmt).all()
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
            raise SystemExit(f"Idea code={code_norm!r} not found. Run 'seed' first.")
        job = enqueue_experiment_job(
            session,
            channel_id=target.channel_id,
            idea_id=target.id,
            seed=seed,
        )
        print(
            f"Enqueued job={job.id} mode={job.mode} step_state={job.step_state} "
            f"idea={code_norm} channel={target.channel_id}"
        )
    return 0


def cmd_run(*, max_steps: int = 20) -> int:
    worker = build_experiment_worker(session_factory=SessionLocal)
    executed = 0
    while executed < max_steps:
        job_id = worker.run_once()
        if job_id is None:
            break
        executed += 1
        print(f"Executed step {executed} on job={job_id}")
    print(f"Experiment worker finished ({executed} steps executed)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.experiment",
        description="OrbitReel Experiment Pipeline CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Seed 24 ideas from orbitreel_ideas.json")
    p_seed.add_argument("--channel-id", type=int, default=None)
    p_seed.add_argument("--market", choices=["US", "JP"], default="US")

    p_enq = sub.add_parser("enqueue", help="Enqueue an experiment job by idea code (e.g. P3)")
    p_enq.add_argument("--idea", required=True, help="Idea code such as P3, A1, V1")
    p_enq.add_argument("--seed", type=int, default=101)
    p_enq.add_argument("--channel-id", type=int, default=None)

    p_run = sub.add_parser("run", help="Run experiment worker until awaiting_review or idle")
    p_run.add_argument("--max-steps", type=int, default=20)

    args = parser.parse_args(argv)
    if args.command == "seed":
        return cmd_seed(channel_id=args.channel_id, market=args.market)
    if args.command == "enqueue":
        return cmd_enqueue(idea_code=args.idea, seed=args.seed, channel_id=args.channel_id)
    if args.command == "run":
        return cmd_run(max_steps=args.max_steps)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
