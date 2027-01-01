"""CLI for the standalone Content Hunter Brain (`python -m hunter scan | ingest | propose`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

from hunter.schema import ContentBrief, FeedbackRecord, RawSignal
from hunter.scorer import build_brief, score_signal
from hunter.sources import (
    CuratedSocialDropAdapter,
    RedditJsonAdapter,
    TrendsAndScienceAdapter,
    YouTubeOutlierAdapter,
)
from hunter.store import BriefStore

DEFAULT_DB_PATH = Path("data/hunter/briefs.db")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hunter", description="Standalone Content Hunter Brain")
    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="Scan live sources and score candidate briefs")
    scan_p.add_argument("--market", choices=["US", "JP"], default="US")
    scan_p.add_argument("--limit", type=int, default=15)
    scan_p.add_argument("--min-score", type=float, default=50.0)
    scan_p.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    scan_p.add_argument("--record", action="store_true", help="Record non-duplicate briefs")

    ingest_p = sub.add_parser("ingest", help="Ingest a curated FB/IG/X URL + notes")
    ingest_p.add_argument("--url", required=True)
    ingest_p.add_argument("--notes", default="")
    ingest_p.add_argument("--title", default=None)
    ingest_p.add_argument("--market", choices=["US", "JP"], default="US")
    ingest_p.add_argument("--min-score", type=float, default=40.0)
    ingest_p.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)

    propose_p = sub.add_parser("propose", help="Propose top non-expired briefs from store")
    propose_p.add_argument("--market", choices=["US", "JP"], default=None)
    propose_p.add_argument("--limit", type=int, default=10)
    propose_p.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)

    fb_p = sub.add_parser("feedback", help="Record human approval/rejection feedback")
    fb_p.add_argument("--brief-id", required=True)
    fb_p.add_argument("--decision", choices=["approved", "rejected"], required=True)
    fb_p.add_argument("--reason", default="")
    fb_p.add_argument("--tags", default="")
    fb_p.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)

    return parser


def _cmd_scan(
    *,
    market: Literal["US", "JP"],
    limit: int,
    min_score: float,
    db_path: Path,
    record: bool,
) -> dict[str, object]:
    adapters = [
        YouTubeOutlierAdapter(),
        RedditJsonAdapter(),
        TrendsAndScienceAdapter(),
    ]
    signals: list[RawSignal] = []
    for adapter in adapters:
        signals.extend(adapter.fetch(market=market, limit=limit))

    store = BriefStore(db_path=db_path)
    adjustments = store.get_topic_adjustments()
    topic_deltas = adjustments["topic_deltas"]
    extra_cliches = adjustments["extra_cliches"]

    briefs: list[ContentBrief] = []
    rejected = 0
    duplicates = 0
    for sig in signals:
        brief = build_brief(
            sig,
            min_score=min_score,
            topic_deltas=topic_deltas,
            extra_cliches=extra_cliches,
        )
        if brief is None:
            rejected += 1
            continue
        if store.is_duplicate(brief.fingerprint):
            duplicates += 1
            continue
        if record:
            store.record_brief(brief)
        briefs.append(brief)

    briefs.sort(key=lambda b: b.score.total, reverse=True)
    return {
        "market": market,
        "signals_collected": len(signals),
        "rejected": rejected,
        "duplicates": duplicates,
        "proposals": [b.model_dump(mode="json") for b in briefs[:limit]],
    }


def _cmd_ingest(
    *,
    url: str,
    notes: str,
    title: str | None,
    market: Literal["US", "JP"],
    min_score: float,
    db_path: Path,
) -> dict[str, object]:
    store = BriefStore(db_path=db_path)
    adjustments = store.get_topic_adjustments()
    topic_deltas = adjustments["topic_deltas"]
    extra_cliches = adjustments["extra_cliches"]

    adapter = CuratedSocialDropAdapter()
    signal = adapter.ingest_drop(url=url, notes=notes, title=title, market=market)
    score, reasons = score_signal(
        signal, topic_deltas=topic_deltas, extra_cliches=extra_cliches
    )
    brief = build_brief(
        signal,
        min_score=min_score,
        topic_deltas=topic_deltas,
        extra_cliches=extra_cliches,
    )
    if brief is None:
        return {
            "status": "rejected",
            "reasons": reasons or ["below_min_score"],
            "score": score.model_dump(mode="json"),
        }

    if store.is_duplicate(brief.fingerprint):
        return {
            "status": "duplicate",
            "fingerprint": brief.fingerprint,
            "brief_id": brief.brief_id,
        }

    store.record_brief(brief)
    return {
        "status": "recorded",
        "brief": brief.model_dump(mode="json"),
    }


def _cmd_propose(
    *, market: Literal["US", "JP"] | None, limit: int, db_path: Path
) -> dict[str, object]:
    store = BriefStore(db_path=db_path)
    briefs = store.list_recent(days=60, limit=limit, market=market)
    return {
        "market": market,
        "count": len(briefs),
        "briefs": [b.model_dump(mode="json") for b in briefs],
    }


def _cmd_feedback(
    *,
    brief_id: str,
    decision: Literal["approved", "rejected"],
    reason: str,
    tags_raw: str,
    db_path: Path,
) -> dict[str, object]:
    tags = [t.strip().lower() for t in tags_raw.split(",") if t.strip()]
    record = FeedbackRecord(
        brief_id=brief_id,
        decision=decision,
        reason=reason,
        tags=tags,
    )
    store = BriefStore(db_path=db_path)
    row_id = store.record_feedback(record)
    return {
        "status": "recorded",
        "id": row_id,
        "feedback": record.model_dump(mode="json"),
        "adjustments": store.get_topic_adjustments(),
    }


def main(argv: list[str] | None = None) -> int:
    """Entrypoint for `python -m hunter`."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        result = _cmd_scan(
            market=args.market,
            limit=args.limit,
            min_score=args.min_score,
            db_path=args.db,
            record=args.record,
        )
    elif args.command == "ingest":
        result = _cmd_ingest(
            url=args.url,
            notes=args.notes,
            title=args.title,
            market=args.market,
            min_score=args.min_score,
            db_path=args.db,
        )
    elif args.command == "propose":
        result = _cmd_propose(
            market=args.market,
            limit=args.limit,
            db_path=args.db,
        )
    elif args.command == "feedback":
        result = _cmd_feedback(
            brief_id=args.brief_id,
            decision=args.decision,
            reason=args.reason,
            tags_raw=args.tags,
            db_path=args.db,
        )
    else:
        parser.error(f"Unknown command: {args.command}")
        return 2

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
