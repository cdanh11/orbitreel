"""S1-2: Localized EN/JA public metadata (no Vietnamese leakage) and ja_reviewed=true gate."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import edge_tts
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import (
    Channel,
    CreativeIdea,
    EditorialAudit,
    ProductionProject,
    ProjectStatus,
)
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.ideas_bank import DEFAULT_IDEAS_JSON, seed_ideas_into_db
from app.services.studio_publish import (
    FallbackContentPublishError,
    publish_project_output_idempotent,
)

_VIETNAMESE_DIACRITICS_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)


def test_orbitreel_ideas_json_has_en_ja_explanations_and_choices() -> None:
    payload = json.loads(Path(DEFAULT_IDEAS_JSON).read_text(encoding="utf-8"))
    ideas = {item["code"]: item for item in payload["ideas"]}
    assert len(ideas) == 24
    for code, item in ideas.items():
        assert item.get("explanation_en"), f"{code} missing explanation_en"
        assert item.get("explanation_ja"), f"{code} missing explanation_ja"
        assert len(item.get("choices_ja") or []) == 3, f"{code} missing choices_ja"
        assert item.get("ja_reviewed") is False, f"{code} ja_reviewed must default false"

    assert (
        ideas["P3"]["explanation_en"]
        == "There are far more paths to the middle than to the edges."
    )
    assert (
        ideas["P3"]["explanation_ja"]
        == "端よりも中央へ向かう道のほうが、ずっと多いからです。"
    )
    assert ideas["P3"]["choices_ja"] == ["A. 均等", "B. 中央", "C. 両端"]
    assert (
        ideas["A1"]["explanation_en"]
        == "Each guess halves the range, so 20 guesses are enough for a million."
    )
    assert (
        ideas["A1"]["explanation_ja"]
        == "1回ごとに候補が半分になるので、100万個でも20回で足ります。"
    )
    assert (
        ideas["V1"]["explanation_en"]
        == "The curve drops steeply first and gains speed early. No friction."
    )
    assert (
        ideas["V1"]["explanation_ja"]
        == "曲線は最初に急降下して早く加速します（摩擦なし）。"
    )


@pytest.mark.parametrize("market,lang", [("US", "en"), ("JP", "ja")])
def test_experiment_worker_public_metadata_has_zero_vietnamese(
    session: Session, tmp_path: Path, market: str, lang: str
) -> None:
    ch = Channel(
        name=f"S1-2 {market}",
        slug=f"s1-2-{market.lower()}",
        niche="math",
        market_region=market,
        language=lang,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    assert seed_ideas_into_db(session, ch.id) == 24
    idea = next(
        i
        for i in session.scalars(select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)).all()
        if (i.simulation_spec_json or {}).get("code") == "P3"
    )
    assert not _VIETNAMESE_DIACRITICS_RE.search(idea.title)
    assert not _VIETNAMESE_DIACRITICS_RE.search(idea.hook_question)
    assert not _VIETNAMESE_DIACRITICS_RE.search(idea.hypothesis)

    job = enqueue_experiment_job(session, channel_id=ch.id, idea_id=idea.id, seed=101)
    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    worker = build_experiment_worker(session_factory=factory, output_root=tmp_path / "out")
    assert worker.run_once() == job.id

    proj = session.scalar(
        select(ProductionProject).where(ProductionProject.channel_id == ch.id).limit(1)
    )
    assert proj is not None
    yt = (proj.social_package or {}).get("youtube") or {}
    assert not _VIETNAMESE_DIACRITICS_RE.search(str(yt.get("title") or ""))
    assert not _VIETNAMESE_DIACRITICS_RE.search(str(yt.get("caption") or ""))
    assert all(not _VIETNAMESE_DIACRITICS_RE.search(str(t)) for t in (yt.get("hashtags") or []))


def test_ja_project_requires_ja_reviewed_true_before_publish(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = Channel(
        name="S1-2 JP Gate",
        slug="s1-2-jp-gate",
        niche="math",
        market_region="JP",
        language="ja",
        timezone="Asia/Tokyo",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    assert seed_ideas_into_db(session, ch.id) == 24
    idea = next(
        i
        for i in session.scalars(select(CreativeIdea).where(CreativeIdea.channel_id == ch.id)).all()
        if (i.simulation_spec_json or {}).get("code") == "P3"
    )
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    mp3_bytes = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.2",
            "-f",
            "mp3",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    ).stdout

    class _FakeComm:
        def __init__(self, *_a, **_kw) -> None:
            pass

        async def stream(self):
            yield {"type": "audio", "data": mp3_bytes}

    monkeypatch.setattr(edge_tts, "Communicate", _FakeComm)
    idea.simulation_spec_json = {
        **(idea.simulation_spec_json or {}),
        "fps": 10,
        "width": 360,
        "height": 640,
        "duration_s": 2.0,
        "voice_enabled": True,
    }
    session.commit()

    job = enqueue_experiment_job(session, channel_id=ch.id, idea_id=idea.id, seed=101)
    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    worker = build_experiment_worker(session_factory=factory, output_root=tmp_path / "out")
    for _ in range(4):
        assert worker.run_once() == job.id

    session.expire_all()
    proj = session.scalar(
        select(ProductionProject).where(ProductionProject.channel_id == ch.id).limit(1)
    )
    assert proj is not None
    from app.models import Output

    out = session.get(Output, proj.output_id)
    assert out is not None
    proj.status = ProjectStatus.APPROVED.value
    proj.qa_report = {
        **(proj.qa_report or {}),
        "editorial_decision": "human_approved",
        "human_approved_sha256": out.content_sha256,
    }
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="Approved without ja_reviewed",
            content_sha256=out.content_sha256,
        )
    )
    session.commit()

    # Blocked when ja_reviewed=False
    with pytest.raises(FallbackContentPublishError, match="ja_reviewed"):
        publish_project_output_idempotent(
            session=session,
            project=proj,
            channel=ch,
            output=out,
            title=proj.title,
            description="JP",
            tags=[],
            scheduled_dt=None,
            dry_run=True,
        )

    # Allowed once ja_reviewed=True
    proj.brief_json = {**(proj.brief_json or {}), "ja_reviewed": True}
    session.commit()
    rec = publish_project_output_idempotent(
        session=session,
        project=proj,
        channel=ch,
        output=out,
        title=proj.title,
        description="JP",
        tags=[],
        scheduled_dt=None,
        dry_run=True,
    )
    assert rec.status == "simulated"
