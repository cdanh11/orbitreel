"""Analytics-driven Story Evolution Engine for OrbitReel Storybook."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.content import Channel
from app.models.mcn import ChannelMetricSnapshot, PublishRecord
from app.models.storybook import StorybookEntry, StoryEngineStyle, StoryStatus
from app.services.storybook import discover_storybook_ideas

logger = logging.getLogger(__name__)

_SKETCH_PRESET_CYCLE = ("colored_pencil", "inked_cartoon", "graphite_pencil")


class _EvolvedStoryCopy(BaseModel):
    title: str
    premise: str


def _norm_title(title: str) -> str:
    return " ".join(title.casefold().split())


def _next_sketch_preset(current: str | None) -> str:
    if current in _SKETCH_PRESET_CYCLE:
        idx = _SKETCH_PRESET_CYCLE.index(current)
        return _SKETCH_PRESET_CYCLE[(idx + 1) % len(_SKETCH_PRESET_CYCLE)]
    return _SKETCH_PRESET_CYCLE[1]


def _build_evolved_copy(entry: StorybookEntry, action: str) -> tuple[str, str]:
    """Generate sequel or remix copy via Gemini when available, with deterministic fallback."""
    lang = entry.language or "vi"
    settings = get_settings()
    if settings.gemini_api_key:
        try:
            from app.ai.gemini import generate_structured

            directive = (
                "Write a deeper Part 2 sequel that answers the next big question from this story."
                if action == "evolve_sequel"
                else "Write a fresh remix angle on this topic with a sharper hook."
            )
            prompt = (
                f"{directive}\n"
                f"Language: {lang}\n"
                f"Original Title: {entry.title}\n"
                f"Original Premise: {entry.premise}\n"
                "Return a concise catchy title (max 140 chars) and 1-2 factual sentences."
            )
            generated = generate_structured(prompt, _EvolvedStoryCopy)
            if generated.title.strip() and _norm_title(generated.title) != _norm_title(entry.title):
                return generated.title.strip()[:240], generated.premise.strip()
        except Exception as exc:
            logger.warning("Gemini evolution copy fallback for story %s: %s", entry.id, exc)

    if action == "evolve_sequel":
        if lang == "en":
            return (
                f"{entry.title} — Part 2: Deeper Mysteries",
                f"Following up on '{entry.title}', uncover the lesser-known mechanism, "
                "real-world evidence, and surprising twist behind the phenomenon.",
            )[:2]
        if lang == "ja":
            return (
                f"{entry.title}（続編・深掘り解説）",
                f"「{entry.title}」の続編として、あまり知られていない背景と科学的根拠をさらに詳しく解説します。",
            )
        return (
            f"{entry.title} — Phần 2: Bí mật chưa kể",
            f"Tiếp nối câu chuyện '{entry.title}', khám phá cơ chế ẩn sau "
            "và những bằng chứng bất ngờ nhất.",
        )

    # remix_style
    if lang == "en":
        return (
            f"{entry.title} (Visual Remix)",
            f"A fresh visual retelling of '{entry.title}' focusing on "
            "the key turning point and crisp facts.",
        )
    if lang == "ja":
        return (
            f"{entry.title}（別視点リミックス）",
            f"「{entry.title}」を新しいビジュアルスタイルと視点でテンポよく再構成します。",
        )
    return (
        f"{entry.title} (Góc nhìn mới)",
        f"Kể lại '{entry.title}' theo nhịp dựng và nét vẽ hoàn toàn mới, "
        "tập trung vào nút thắt bất ngờ.",
    )


def _story_effective_score(entry: StorybookEntry, published_project_ids: set[int]) -> float:
    base = float(entry.last_score) if entry.last_score is not None else 7.5
    if entry.project_id and entry.project_id in published_project_ids:
        base += 0.5
    return round(base, 2)


def get_evolution_summary(session: Session) -> dict[str, Any]:
    """Return Storybook evolution KPIs, Gatekeeper average, channel metrics, and top performers."""
    entries = list(session.scalars(select(StorybookEntry).order_by(StorybookEntry.id.desc())))
    counts = {
        "total_stories": len(entries),
        "queued": 0,
        "in_progress": 0,
        "done": 0,
        "failed": 0,
        "evolved_generated": 0,
    }
    scores: list[float] = []
    done_entries: list[StorybookEntry] = []

    for entry in entries:
        if entry.status in counts:
            counts[entry.status] += 1
        if entry.status == StoryStatus.DONE.value:
            done_entries.append(entry)
        if entry.last_score is not None:
            scores.append(float(entry.last_score))
        notes = entry.notes_json or {}
        if isinstance(notes, dict) and notes.get("evolution_action"):
            counts["evolved_generated"] += 1

    avg_score = round(sum(scores) / len(scores), 2) if scores else None

    active_channels = list(session.scalars(select(Channel).where(Channel.active.is_(True))))
    total_views = 0
    total_subs = 0
    for ch in active_channels:
        snap = session.scalar(
            select(ChannelMetricSnapshot)
            .where(ChannelMetricSnapshot.channel_id == ch.id)
            .order_by(ChannelMetricSnapshot.synced_at.desc(), ChannelMetricSnapshot.id.desc())
            .limit(1)
        )
        if snap:
            total_views += int(snap.total_views or 0)
            total_subs += int(snap.subscribers or 0)

    yt_published_count = int(
        session.scalar(
            select(func.count())
            .select_from(PublishRecord)
            .where(PublishRecord.platform == "youtube")
        )
        or 0
    )

    done_sorted = sorted(
        done_entries,
        key=lambda e: (float(e.last_score or 0.0), e.id),
        reverse=True,
    )
    top_performers = [
        {
            "id": e.id,
            "title": e.title,
            "language": e.language,
            "engine_style": e.engine_style,
            "last_score": e.last_score,
            "evolution_action": (e.notes_json or {}).get("evolution_action"),
        }
        for e in done_sorted[:5]
    ]

    return {
        **counts,
        "avg_gatekeeper_score": avg_score,
        "total_channel_views": total_views,
        "total_subscribers": total_subs,
        "shorts_quota_saved_units": yt_published_count * 50,
        "top_performers": top_performers,
    }


def evolve_storybook_cycle(
    session: Session,
    *,
    channel_id: int | None = None,
    max_new: int = 3,
) -> dict[str, Any]:
    """Evaluate done stories and create next-cycle sequels, style remixes, or replacements."""
    max_new = max(1, min(int(max_new), 10))
    stmt = (
        select(StorybookEntry)
        .where(StorybookEntry.status == StoryStatus.DONE.value)
        .order_by(StorybookEntry.updated_at.desc(), StorybookEntry.id.desc())
    )
    if channel_id is not None:
        stmt = stmt.where(StorybookEntry.channel_id == channel_id)
    done_entries = list(session.scalars(stmt))

    published_project_ids = {
        int(pid)
        for pid in session.scalars(
            select(PublishRecord.project_id).where(PublishRecord.status == "published")
        )
        if pid is not None
    }

    existing_titles = {_norm_title(t) for t in session.scalars(select(StorybookEntry.title))}
    actions_count = {
        "evolve_sequel": 0,
        "remix_style": 0,
        "replace_topic": 0,
        "bootstrap_discover": 0,
    }
    created_items: list[StorybookEntry] = []

    if not done_entries:
        discovered = discover_storybook_ideas(
            session,
            language="en",
            engine_style=StoryEngineStyle.SKETCHBOOK_2D.value,
            count=min(max_new, 2),
            channel_id=channel_id,
        )
        for item in discovered:
            notes = dict(item.notes_json or {})
            notes["evolution_action"] = "bootstrap_discover"
            notes["evolution_reason"] = "Chưa có chuyện hoàn thành → tự động nạp ý tưởng mới"
            item.notes_json = notes
            actions_count["bootstrap_discover"] += 1
            created_items.append(item)
        session.commit()
        for item in created_items:
            session.refresh(item)
        return {
            "evaluated": 0,
            "created": len(created_items),
            "actions": actions_count,
            "items": created_items,
        }

    evaluated = 0
    for entry in done_entries:
        if len(created_items) >= max_new:
            break
        evaluated += 1
        score = _story_effective_score(entry, published_project_ids)

        if score >= 8.5:
            action = "evolve_sequel"
            reason = f"Điểm cao ({score:.1f}/10) → mở rộng Phần 2 chuyên sâu"
            title, premise = _build_evolved_copy(entry, action)
            if _norm_title(title) in existing_titles:
                continue
            existing_titles.add(_norm_title(title))
            new_entry = StorybookEntry(
                title=title[:240],
                premise=premise,
                category=entry.category,
                language=entry.language,
                aspect_ratio=entry.aspect_ratio,
                duration_s=min(int(entry.duration_s or 90) + 15, 600),
                engine_style=entry.engine_style,
                explainer_slug=entry.explainer_slug,
                brand_label=entry.brand_label,
                reference_url=entry.reference_url,
                channel_id=entry.channel_id if channel_id is None else channel_id,
                priority=min(int(entry.priority or 0) + 5, 100),
                status=StoryStatus.QUEUED.value,
                notes_json={
                    **(dict(entry.notes_json or {})),
                    "source": "evolution",
                    "evolution_action": action,
                    "parent_story_id": entry.id,
                    "evolution_reason": reason,
                },
            )
            session.add(new_entry)
            created_items.append(new_entry)
            actions_count[action] += 1
        elif score >= 7.5:
            action = "remix_style"
            reason = f"Điểm khá ({score:.1f}/10) → remix phong cách mới"
            title, premise = _build_evolved_copy(entry, action)
            if _norm_title(title) in existing_titles:
                continue
            existing_titles.add(_norm_title(title))
            orig_notes = dict(entry.notes_json or {})
            if entry.engine_style == StoryEngineStyle.SKETCHBOOK_2D.value:
                next_engine = StoryEngineStyle.EXPLAINER_3D.value
                next_aspect = "16:9"
            else:
                next_engine = StoryEngineStyle.SKETCHBOOK_2D.value
                next_aspect = "9:16"
            new_notes = {
                **orig_notes,
                "source": "evolution",
                "evolution_action": action,
                "parent_story_id": entry.id,
                "evolution_reason": reason,
                "sketch_preset": _next_sketch_preset(orig_notes.get("sketch_preset")),
            }
            new_entry = StorybookEntry(
                title=title[:240],
                premise=premise,
                category=entry.category,
                language=entry.language,
                aspect_ratio=next_aspect,
                duration_s=entry.duration_s,
                engine_style=next_engine,
                explainer_slug=entry.explainer_slug,
                brand_label=entry.brand_label,
                reference_url=entry.reference_url,
                channel_id=entry.channel_id if channel_id is None else channel_id,
                priority=int(entry.priority or 0),
                status=StoryStatus.QUEUED.value,
                notes_json=new_notes,
            )
            session.add(new_entry)
            created_items.append(new_entry)
            actions_count[action] += 1
        else:
            action = "replace_topic"
            reason = f"Điểm thấp ({score:.1f}/10) → thay thế bằng chủ đề mới"
            discovered = discover_storybook_ideas(
                session,
                language=entry.language,
                engine_style=entry.engine_style,
                count=1,
                channel_id=entry.channel_id if channel_id is None else channel_id,
            )
            for item in discovered:
                existing_titles.add(_norm_title(item.title))
                notes = dict(item.notes_json or {})
                notes["evolution_action"] = action
                notes["parent_story_id"] = entry.id
                notes["evolution_reason"] = reason
                item.notes_json = notes
                created_items.append(item)
                actions_count[action] += 1

    session.commit()
    for item in created_items:
        session.refresh(item)

    return {
        "evaluated": evaluated,
        "created": len(created_items),
        "actions": actions_count,
        "items": created_items,
    }
