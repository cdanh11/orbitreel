"""24-idea bank loader and idempotent seeder for CreativeIdea (status='idea')."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Channel, CreativeIdea

DEFAULT_IDEAS_JSON = Path(__file__).resolve().parents[1] / "data" / "orbitreel_ideas.json"


def load_ideas_json(json_path: Path | None = None) -> list[dict[str, Any]]:
    path = Path(json_path or DEFAULT_IDEAS_JSON)
    payload = json.loads(path.read_text(encoding="utf-8"))
    ideas = payload.get("ideas")
    if not isinstance(ideas, list):
        raise ValueError(f"Invalid ideas JSON format in {path}")
    return [dict(item) for item in ideas]


def seed_ideas_into_db(
    session: Session,
    channel_id: int,
    json_path: Path | None = None,
) -> int:
    """Seed orbitreel_ideas.json into creative_ideas with status='idea' idempotently."""
    channel = session.get(Channel, channel_id)
    is_jp = bool(
        channel
        and (
            (channel.language or "").lower().startswith("ja")
            or (channel.market_region or "").upper() == "JP"
        )
    )

    existing_rows = session.scalars(
        select(CreativeIdea).where(CreativeIdea.channel_id == channel_id)
    ).all()
    existing_codes = {
        str((r.simulation_spec_json or {}).get("code") or "").strip().upper()
        for r in existing_rows
        if (r.simulation_spec_json or {}).get("code")
    }
    existing_titles = {r.title.strip().lower() for r in existing_rows if r.title}

    inserted = 0
    for item in load_ideas_json(json_path):
        code = str(item.get("code") or "").strip().upper()
        title = str(
            (item.get("title_jp") if is_jp else item.get("title_us"))
            or item.get("title_vi")
            or code
        ).strip()
        if (code and code in existing_codes) or (title.lower() in existing_titles):
            continue

        hook = str(
            (item.get("hook_jp") if is_jp else item.get("hook_us"))
            or ""
        ).strip()
        explanation_en = str(item.get("explanation_en") or "").strip()
        explanation_ja = str(item.get("explanation_ja") or "").strip()
        localized_explanation = explanation_ja if is_jp else explanation_en
        choices_en = list(item.get("choices_en") or item.get("choices") or [])
        choices_ja = list(item.get("choices_ja") or choices_en)
        spec = {
            **dict(item.get("simulation_spec") or {}),
            "code": code,
            "title_vi": item.get("title_vi", ""),
            "title_us": item.get("title_us", ""),
            "hook_us": item.get("hook_us", ""),
            "title_jp": item.get("title_jp", ""),
            "hook_jp": item.get("hook_jp", ""),
            "choices": choices_ja if is_jp else choices_en,
            "choices_en": choices_en,
            "choices_ja": choices_ja,
            "explanation_en": explanation_en,
            "explanation_ja": explanation_ja,
            "answer": str(item.get("answer") or ""),
            "ja_reviewed": bool(item.get("ja_reviewed", False)),
        }
        session.add(
            CreativeIdea(
                channel_id=channel_id,
                pillar=str(item.get("pillar") or "general"),
                title=title[:300],
                hook_question=hook,
                hypothesis=localized_explanation,
                simulation_spec_json=spec,
                sources_json=list(item.get("sources") or []),
                brand_safety_score=100,
                status="idea",
            )
        )
        if code:
            existing_codes.add(code)
        existing_titles.add(title.lower())
        inserted += 1

    if inserted:
        session.commit()
    return inserted
