"""OR-04: Unicode-safe Video DNA keys, pre-render duplicate check, and post-publish recording."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Channel,
    CreativeFingerprint,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)
from app.publishers import youtube as yt_pub
from app.services import research_brain
from app.services.studio_publish import publish_project_output_idempotent


def test_unicode_concept_key_distinguishes_japanese_and_vietnamese_titles() -> None:
    jp_a = research_brain._slugify_concept("5000個の玉はどこに集まる？")
    jp_b = research_brain._slugify_concept("100万個から1つ探すのに何回？")
    assert jp_a != jp_b
    assert jp_a != "story_short_clip"
    assert jp_b != "story_short_clip"

    vi_a = research_brain._slugify_concept("Nghịch lý ngày sinh")
    vi_b = research_brain._slugify_concept("Nghịch lý Monty Hall")
    assert vi_a != vi_b
    assert "nghịch" in vi_a


def test_check_duplicate_concept_blocks_before_render(session: Session) -> None:
    ch = Channel(name="OR-04 Ch", slug="or04-ch", niche="math", market_region="JP", language="ja")
    session.add(ch)
    session.commit()
    session.refresh(ch)

    research_brain.record_creative_fingerprint(
        session,
        channel_id=ch.id,
        title="5000個の玉はどこに集まる？",
        pillar="probability",
        mode="p3_galton",
        concept_key="p3_galton",
        seed=42,
    )

    dup = research_brain.check_creative_duplicate(
        session,
        ch.id,
        title="5000個の玉はどこに集まる？",
        concept_key="p3_galton",
    )
    assert dup is not None

    with pytest.raises(research_brain.DuplicateConceptError):
        research_brain.check_creative_duplicate(
            session,
            ch.id,
            title="5000個の玉はどこに集まる？",
            concept_key="p3_galton",
            raise_on_duplicate=True,
        )

    other = research_brain.check_creative_duplicate(
        session,
        ch.id,
        title="100万個から1つ探すのに何回？",
        concept_key="a1_binary_search",
    )
    assert other is None


def test_publish_records_creative_fingerprint_in_db(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_file = tmp_path / "or04.mp4"
    payload = b"or04-dna-video-bytes"
    video_file.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    ch = Channel(
        name="OR-04 JP",
        slug="or04-jp",
        niche="math",
        market_region="JP",
        language="ja",
        timezone="Asia/Tokyo",
    )
    session.add(ch)
    session.flush()

    out = Output(
        channel_id=ch.id,
        path=str(video_file),
        duration_s=25.0,
        status=OutputStatus.PICKED.value,
        content_sha256=sha,
        seed=777,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="5000個の玉はどこに集まる？",
        pillar="probability",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        social_package={
            "youtube": {"title": "5000個の玉はどこに集まる？", "caption": "JP", "hashtags": []}
        },
        qa_report={"editorial_decision": "human_approved", "human_approved_sha256": sha},
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="OR-04 test",
            content_sha256=sha,
        )
    )
    session.commit()

    class _FakeInsertReq:
        resumable_uri = "https://upload.example/resumable/or04"

        def next_chunk(self):
            return None, {"id": "yt_or04_1"}

    class _FakeVideos:
        def insert(self, **_kw):
            return _FakeInsertReq()

    class _FakeYT:
        def videos(self):
            return _FakeVideos()

    monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
    monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: _FakeYT())

    rec = publish_project_output_idempotent(
        session=session,
        project=proj,
        channel=ch,
        output=out,
        title="5000個の玉はどこに集まる？",
        description="JP desc",
        tags=[],
        scheduled_dt=None,
        dry_run=False,
    )
    assert rec.status == "scheduled"

    fp = session.scalar(
        select(CreativeFingerprint)
        .where(CreativeFingerprint.channel_id == ch.id, CreativeFingerprint.output_id == out.id)
        .limit(1)
    )
    assert fp is not None
    assert fp.content_sha256 == sha
    assert fp.project_id == proj.id
    assert fp.concept_key != "story_short_clip"
