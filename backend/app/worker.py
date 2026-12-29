"""Standalone production worker CLI (`python -m app.worker`)."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from app.core.locks import FileLock, LockAcquisitionError
from app.core.paths import DATA_DIR
from app.services.production_engine import ProductionEngine, default_worker_id

logger = logging.getLogger(__name__)

_stop_requested = False


def _handle_signal(signum, _frame) -> None:
    global _stop_requested
    logger.info("Received signal %s, shutting down worker cleanly...", signum)
    _stop_requested = True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="OrbitReel SSOT production worker")
    parser.add_argument("--once", action="store_true", help="Process at most one job and exit")
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=5.0,
        help="Seconds to sleep between idle polls (default: 5.0)",
    )
    parser.add_argument(
        "--worker-id",
        type=str,
        default=default_worker_id(),
        help="Unique worker identifier for DB leases",
    )
    parser.add_argument(
        "--lease-seconds",
        type=int,
        default=300,
        help="Lease duration in seconds (default: 300)",
    )
    parser.add_argument(
        "--single-instance",
        action="store_true",
        help="Acquire an exclusive FileLock so only one worker runs on this host",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    args = build_parser().parse_args(argv)

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    lock: FileLock | None = None
    if args.single_instance:
        lock = FileLock(DATA_DIR / "worker.lock", blocking=False)
        try:
            lock.acquire()
        except LockAcquisitionError as exc:
            logger.error("Another worker instance is already running: %s", exc)
            return 1

    try:
        engine = ProductionEngine(
            worker_id=args.worker_id,
            lease_seconds=args.lease_seconds,
        )
        recovery = engine.startup_recovery()
        logger.info("Worker %s startup recovery: %s", args.worker_id, recovery)

        while not _stop_requested:
            claimed_id = engine.run_once()
            if args.once:
                break
            if claimed_id is None:
                time.sleep(max(0.1, args.poll_interval))
    finally:
        if lock is not None:
            lock.release()

    return 0


if __name__ == "__main__":
    sys.exit(main())
