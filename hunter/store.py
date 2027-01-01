"""60-day SQLite/JSONL anti-duplication store for ContentBrief records."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hunter.schema import ContentBrief


class BriefStore:
    """Persistent 60-day deduplication store backed by SQLite (and optional JSONL)."""

    def __init__(
        self,
        db_path: Path | str = Path("data/hunter/briefs.db"),
        *,
        dedup_days: int = 60,
        jsonl_path: Path | str | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.dedup_days = dedup_days
        self.jsonl_path = Path(jsonl_path) if jsonl_path else None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS briefs (
                    brief_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    target_engine TEXT NOT NULL,
                    template_id TEXT NOT NULL,
                    market TEXT NOT NULL,
                    total_score REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_briefs_fp_created
                ON briefs (fingerprint, created_at)
                """
            )

    def is_duplicate(self, fingerprint: str, *, now: datetime | None = None) -> bool:
        """Return True if fingerprint was recorded within the last `dedup_days` days."""
        ref_now = now or datetime.now(UTC)
        cutoff = (ref_now - timedelta(days=self.dedup_days)).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM briefs
                WHERE fingerprint = ? AND created_at >= ?
                LIMIT 1
                """,
                (fingerprint, cutoff),
            ).fetchone()
        return row is not None

    def record_brief(self, brief: ContentBrief) -> None:
        """Persist a ContentBrief to SQLite and optionally append to JSONL."""
        payload = brief.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO briefs (
                    brief_id, fingerprint, target_engine, template_id,
                    market, total_score, created_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    brief.brief_id,
                    brief.fingerprint,
                    brief.target_engine,
                    brief.template_id,
                    brief.market,
                    brief.score.total,
                    brief.created_at.isoformat(),
                    payload,
                ),
            )
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(payload + "\n")

    def list_recent(
        self,
        *,
        days: int = 60,
        limit: int = 50,
        market: str | None = None,
        now: datetime | None = None,
    ) -> list[ContentBrief]:
        """List recent ContentBriefs within `days`, ordered by score and recency."""
        ref_now = now or datetime.now(UTC)
        cutoff = (ref_now - timedelta(days=days)).isoformat()
        query = """
            SELECT payload_json FROM briefs
            WHERE created_at >= ?
        """
        params: list[object] = [cutoff]
        if market is not None:
            query += " AND market = ?"
            params.append(market)
        query += " ORDER BY total_score DESC, created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [ContentBrief.model_validate_json(r[0]) for r in rows]
