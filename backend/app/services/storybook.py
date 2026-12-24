"""Storybook factory: curated starter stories and idea discovery."""

import logging
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.storybook import StorybookEntry, StoryEngineStyle, StoryStatus

logger = logging.getLogger(__name__)

_SKETCH = StoryEngineStyle.SKETCHBOOK_2D.value
_CHIBI = StoryEngineStyle.NEO_BRUTALIST_CHIBI.value
_EXPLAINER = StoryEngineStyle.EXPLAINER_3D.value


def _story(
    title: str,
    premise: str,
    language: str,
    engine_style: str,
    duration_s: int,
    category: str = "knowledge",
) -> dict[str, Any]:
    return {
        "title": title,
        "premise": premise,
        "language": language,
        "engine_style": engine_style,
        "aspect_ratio": "9:16" if engine_style in (_SKETCH, _CHIBI) else "16:9",
        "duration_s": duration_s,
        "category": category,
    }


STARTER_STORIES: list[dict[str, Any]] = [
    _story(
        "Vì sao khủng long T-Rex có hai cánh tay ngắn cũn?",
        "Khủng long bạo chúa T-Rex dài tới 12 mét nhưng hai tay chỉ dài khoảng 1 mét — "
        "tương đương tay người trưởng thành. Các nhà cổ sinh vật học giả thuyết đôi tay ngắn "
        "giúp tránh bị đồng loại cắn khi săn mồi hoặc hỗ trợ đứng dậy.",
        "vi", _SKETCH, 110, "science",
    ),
    _story(
        "Vì sao con don chỉ có ở sông Trà Khúc, Quảng Ngãi?",
        "Con don là loài nhuyễn thể hai mảnh vỏ họ Hến sống tập trung ở vùng cát pha bùn "
        "hạ lưu sông Trà Khúc, Quảng Ngãi. Nhờ độ mặn lợ đặc trưng khi sông gặp biển, "
        "thịt don ngọt thanh và trở thành đặc sản trứ danh.",
        "vi", _SKETCH, 75, "culture",
    ),
    _story(
        "Bức Trường Lũy dài 127 km bí ẩn nhất lịch sử Việt Nam",
        "Trường Lũy Quảng Ngãi là hệ thống phòng thủ bằng đá và đất, kéo dài khoảng 127 km "
        "qua Quảng Ngãi và Bình Định, được xây dựng từ thế kỷ 16 đến 19.",
        "vi", _SKETCH, 120, "history",
    ),
    _story(
        "Why Did T-Rex Have Such Tiny Arms?",
        "A 12-meter Tyrannosaurus rex had arms barely 1 meter long. Paleontologists suggest "
        "tiny arms avoided accidental bites during group feeding while its skull did the work.",
        "en", _SKETCH, 110, "science",
    ),
    _story(
        "なぜティラノサウルスの腕はあんなに短いのか？",
        "全長約12メートルのティラノサウルスの前肢はわずか約1メートルでした。"
        "大きな頭と顎に進化の資源を集中し、捕食時の噛み合いを防ぐためだったと考えられています。",
        "ja", _SKETCH, 95, "science",
    ),
    _story(
        "Tại sao nước biển mặn nhưng sông suối lại ngọt?",
        "Nước mưa hòa tan khoáng chất từ đá và đất, đưa muối ra biển qua sông. "
        "Nước bốc hơi từ biển còn muối thì ở lại nên biển ngày càng mặn.",
        "vi", _EXPLAINER, 120, "science",
    ),
    _story(
        "Why Do Ships Disappear Inside the Mariana Trench?",
        "The Mariana Trench is the deepest known place in Earth's oceans, nearly 11,000 meters "
        "deep. Explore why myths of vanishing ships fade against what pressure and sonar reveal.",
        "en", _CHIBI, 95, "mystery",
    ),
    _story(
        "How a Single Prism Splits White Light Into 7 Colors",
        "White light is a mix of wavelengths. A glass prism bends each wavelength by a slightly "
        "different angle (dispersion), as Isaac Newton showed in the 1660s.",
        "en", _EXPLAINER, 120, "science",
    ),
    _story(
        "Why the Roman Empire Never Conquered Scotland",
        "Rome pushed into Caledonia and fought at Mons Graupius, yet built Hadrian's Wall and "
        "the Antonine Wall as frontiers instead of holding the Highlands.",
        "en", _EXPLAINER, 150, "history",
    ),
    _story(
        "なぜ日本の新幹線は平均遅延1分未満なのか？",
        "東海道新幹線の年間平均遅延は1分に満たない水準として知られています。"
        "緻密なダイヤ管理、専用線路、徹底した保守点検がその背景です。",
        "ja", _CHIBI, 90, "technology",
    ),
    _story(
        "なぜ地球の海はしょっぱいのか？",
        "雨が岩石の塩分やミネラルを溶かして川に運び、海に流れ込みます。"
        "水は蒸発しますが塩は残るため、海は塩辛くなりました。",
        "ja", _EXPLAINER, 120, "science",
    ),
    _story(
        "How One Forgotten Mistake Built Modern GPS",
        "GPS relies on atomic clocks in satellites. Because of relativity, those clocks must be "
        "corrected for speed and gravity, or positions would drift by kilometers each day.",
        "en", _EXPLAINER, 140, "technology",
    ),
]


def ensure_starter_stories(session: Session) -> int:
    """Seed curated stories only when the table is empty. Returns rows inserted."""
    existing = session.scalar(select(func.count()).select_from(StorybookEntry)) or 0
    if existing:
        return 0
    for idx, data in enumerate(STARTER_STORIES):
        session.add(
            StorybookEntry(
                **data,
                priority=len(STARTER_STORIES) - idx,
                status=StoryStatus.QUEUED.value,
                notes_json={"source": "starter"},
            )
        )
    session.commit()
    return len(STARTER_STORIES)


class _GeneratedIdea(BaseModel):
    title: str
    premise: str = ""
    category: str = "knowledge"


class _GeneratedIdeas(BaseModel):
    ideas: list[_GeneratedIdea] = Field(default_factory=list)


def _norm(title: str) -> str:
    return " ".join(title.casefold().split())


def discover_storybook_ideas(
    session: Session,
    language: str = "vi",
    engine_style: str = StoryEngineStyle.SKETCHBOOK_2D.value,
    count: int = 5,
    channel_id: int | None = None,
) -> list[StorybookEntry]:
    """Discover new story ideas (RSS benchmark + Gemini, curated fallback), de-duped by title."""
    count = max(1, count)
    is_short = engine_style in (_SKETCH, _CHIBI)
    aspect = "9:16" if is_short else "16:9"
    duration = 45 if is_short else 75

    existing = {_norm(t) for t in session.scalars(select(StorybookEntry.title))}
    candidates: list[dict[str, Any]] = []

    try:
        from app.ai.gemini import generate_structured

        prompt = (
            f"Propose {count + 3} fresh, original short-video story ideas in language '{language}' "
            f"for a '{engine_style}' 2D animated knowledge channel. Use only well-known, "
            "verifiable facts; no invented statistics and no external social benchmark copying. "
            "Each: catchy question-style title, 1-2 sentence factual premise, short category."
        )
        generated = generate_structured(prompt, _GeneratedIdeas)
        for idea in generated.ideas:
            if idea.title.strip():
                candidates.append(
                    {
                        "title": idea.title.strip()[:240],
                        "premise": idea.premise.strip(),
                        "category": (idea.category or "knowledge").strip()[:60],
                        "source": "gemini",
                    }
                )
    except Exception as exc:
        logger.warning("Storybook AI discovery failed, using curated fallback: %s", exc)

    # Curated offline fallback: same language/style first, then the rest.
    pool = sorted(
        STARTER_STORIES,
        key=lambda s: (s["language"] != language, s["engine_style"] != engine_style),
    )
    for s in pool:
        candidates.append(
            {
                "title": s["title"],
                "premise": s["premise"],
                "category": s["category"],
                "source": "curated",
            }
        )

    created: list[StorybookEntry] = []
    for cand in candidates:
        if len(created) >= count:
            break
        key = _norm(cand["title"])
        if key in existing:
            continue
        existing.add(key)
        entry = StorybookEntry(
            title=cand["title"],
            premise=cand["premise"],
            category=cand["category"],
            language=language,
            aspect_ratio=aspect,
            duration_s=duration,
            engine_style=engine_style,
            channel_id=channel_id,
            status=StoryStatus.QUEUED.value,
            notes_json={"source": cand["source"]},
        )
        session.add(entry)
        created.append(entry)
    session.commit()
    for entry in created:
        session.refresh(entry)
    return created


def run_daily_mission(
    session: Session,
    *,
    max_per_channel: int = 1,
    include_vi_demo: bool = False,
    enqueue: bool = True,
) -> dict[str, Any]:
    """Ensure backlog + launch today's Storybook Animation Factory runs for active channels."""
    from app.models.content import Channel
    from app.models.project import ProductionProject, ProjectStatus
    from app.services.studio import build_story_brief, enqueue_project

    ensure_starter_stories(session)
    active_channels = session.scalars(
        select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc())
    ).all()

    replenished = 0
    launched_items: list[dict[str, Any]] = []
    per_ch = max(1, min(3, int(max_per_channel)))

    targets: list[tuple[Channel, str]] = [
        (ch, (ch.language or "en").strip().lower()) for ch in active_channels
    ]
    if include_vi_demo and active_channels and all(lang != "vi" for _, lang in targets):
        targets.append((active_channels[0], "vi"))

    for ch, lang in targets:
        queued_for_lang = session.scalars(
            select(StorybookEntry)
            .where(
                StorybookEntry.status == StoryStatus.QUEUED.value,
                StorybookEntry.language == lang,
            )
            .order_by(StorybookEntry.priority.desc(), StorybookEntry.id.asc())
        ).all()

        if len(queued_for_lang) < 2:
            added = discover_storybook_ideas(
                session,
                language=lang,
                engine_style=_SKETCH,
                count=3,
                channel_id=ch.id,
            )
            replenished += len(added)
            queued_for_lang = session.scalars(
                select(StorybookEntry)
                .where(
                    StorybookEntry.status == StoryStatus.QUEUED.value,
                    StorybookEntry.language == lang,
                )
                .order_by(StorybookEntry.priority.desc(), StorybookEntry.id.asc())
            ).all()

        for story in queued_for_lang[:per_ch]:
            aspect = story.aspect_ratio or ch.aspect_ratio or ("16:9" if lang == "en" else "9:16")
            project = ProductionProject(
                channel_id=ch.id,
                title=f"Animation Story · {story.title}"[:200],
                content_type="animation_story",
                source_mode="daily_mission",
                status=ProjectStatus.DRAFT.value,
                progress=0,
                language=story.language or lang,
                aspect_ratio=aspect,
                approval_mode=getattr(ch, "approval_mode", None) or "review_output",
                voice_enabled=True,
                brief_json=build_story_brief(story),
                input_assets=[],
            )
            session.add(project)
            session.flush()
            story.status = StoryStatus.IN_PROGRESS.value
            story.project_id = project.id
            launched_items.append(
                {
                    "channel_id": ch.id,
                    "channel_name": ch.name,
                    "story": story,
                    "project": project,
                }
            )

    session.commit()
    for item in launched_items:
        session.refresh(item["story"])
        session.refresh(item["project"])
        if enqueue:
            enqueue_project(item["project"].id)

    return {
        "launched": len(launched_items),
        "replenished": replenished,
        "items": launched_items,
    }
