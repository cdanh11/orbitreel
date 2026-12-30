"""OR-02b: Fail-closed hardening tests for studio.py fake scores and all publish gates."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Channel,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)
from app.publishers.youtube import YouTubePublisher
from app.services import studio as studio_svc
from app.services.studio_publish import (
    FallbackContentPublishError,
    schedule_youtube_publish_for_project,
)


def test_studio_ai_visual_story_no_fake_vision_or_quality_scores(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = Channel(
        name="OR-02b AI Story",
        slug="or02b-story",
        niche="science",
        market_region="US",
        language="en",
    )
    session.add(ch)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="Unscored Story",
        status=ProjectStatus.DRAFT.value,
        aspect_ratio="9:16",
        language="en",
        brief_json={
            "topic": "Black hole mystery",
            "use_flow": False,
            "run_vision_critic": False,
            "use_gemini_vision": False,
        },
    )
    session.add(proj)
    session.commit()
    session.refresh(proj)

    fake_video = tmp_path / "story.mp4"
    fake_video.write_bytes(b"fake-story-mp4")

    blueprint = SimpleNamespace(
        title="Black Hole Mystery",
        archetype="science_story",
        topic="Black hole mystery",
        hook_question="What happens inside?",
        quiz_answer="",
        style_bible=SimpleNamespace(
            model_dump=lambda: {
                "visual_style": "cinematic",
                "color_palette": "deep blue",
                "lighting": "dramatic",
                "camera_language": "slow push",
                "character_or_subject": "event horizon",
            }
        ),
        scenes=[
            SimpleNamespace(
                scene_index=0,
                role="hook",
                narration_text="What happens inside a black hole?",
                on_screen_text="Inside a Black Hole",
                badge_label=None,
                badge_value=None,
                asset_preference="ai_image",
                visual_prompt="A glowing accretion disk",
                motion_effect="zoom_in",
                foley_cue="whoosh",
                duration_s=10.0,
            )
        ],
        social_package={
            "youtube": {
                "title": "Inside a Black Hole",
                "caption": "Science story",
                "hashtags": ["science"],
            }
        },
    )

    monkeypatch.setattr(studio_svc, "generate_creative_blueprint", lambda **_kw: blueprint)
    monkeypatch.setattr(
        studio_svc,
        "render_ai_visual_story",
        lambda *_a, **_kw: SimpleNamespace(
            output_path=fake_video,
            thumbnail_path=None,
            duration_s=10.0,
            width=1080,
            height=1920,
            avg_vision_score=0.0,
            flow_credits_used=0,
            scenes_report=[{"scene_index": 0}],  # No vision_score key -> must NOT fake 90
        ),
    )
    monkeypatch.setattr(
        studio_svc,
        "run_video_qa",
        lambda **_kw: {"passed": True, "score": 100, "issues": []},
    )

    done = studio_svc._process_ai_visual_story_project(session, proj, ch, get_settings())
    assert done.audience_analysis["vision_scores"] == [0]
    assert done.scenes[0].asset_attribution == "Vision 0/100"

    latest_audit = session.scalar(
        select(EditorialAudit)
        .where(EditorialAudit.project_id == done.id)
        .order_by(EditorialAudit.id.desc())
        .limit(1)
    )
    assert latest_audit is not None
    assert latest_audit.decision in ("needs_review", "needs_admin_review")
    assert latest_audit.safety_score == 0
    assert (done.qa_report or {}).get("editorial_decision") in (
        "needs_review",
        "needs_admin_review",
    )


def test_needs_review_and_is_fallback_block_all_publish_paths(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_file = tmp_path / "blocked.mp4"
    video_file.write_bytes(b"blocked-video-bytes")
    sha = hashlib.sha256(b"blocked-video-bytes").hexdigest()

    ch = Channel(
        name="OR-02b Gate",
        slug="or02b-gate",
        niche="tech",
        market_region="US",
        language="en",
        timezone="America/New_York",
    )
    session.add(ch)
    session.flush()

    out = Output(
        channel_id=ch.id,
        path=str(video_file),
        duration_s=15.0,
        status=OutputStatus.PICKED.value,
        content_sha256=sha,
    )
    session.add(out)
    session.flush()

    # Project with NO is_fallback flag, ONLY EditorialAudit(decision="needs_review")
    proj_review = ProductionProject(
        channel_id=ch.id,
        title="Needs Review Project",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        brief_json={},
        social_package={"youtube": {"title": "Needs Review Project", "caption": "Cap"}},
        qa_report={"editorial_decision": "needs_review"},
    )
    session.add(proj_review)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj_review.id,
            stage="final_gate",
            topic_score=0,
            rpm_score=0,
            safety_score=0,
            policy_flags=["ai_audit_unavailable"],
            decision="needs_review",
            reasoning="Offline fallback",
        )
    )

    # Project with is_fallback=True
    proj_fb = ProductionProject(
        channel_id=ch.id,
        title="Fallback Project",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        brief_json={"is_fallback": True},
        social_package={"youtube": {"title": "Fallback Project", "caption": "Cap"}},
    )
    session.add(proj_fb)
    session.commit()

    monkeypatch.setattr(get_settings(), "api_auth_token", "or02b-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "or02b-token"}) as client:
        for pid in (proj_review.id, proj_fb.id):
            resp = client.post(f"/api/youtube/publish/{pid}", json={"dry_run": True})
            assert resp.status_code == 422, resp.text
    app.dependency_overrides.clear()

    for proj in (proj_review, proj_fb):
        with pytest.raises(FallbackContentPublishError):
            schedule_youtube_publish_for_project(
                session=session,
                project=proj,
                channel=ch,
                output=out,
                caption_text="Cap",
                hashtags=[],
                thumbnail_path=None,
                buffer_hours=6,
            )
        pub_res = YouTubePublisher().publish(
            out,
            {
                "_channel": ch,
                "_session": session,
                "_project": proj,
                "_dry_run": True,
                "youtube": {"title": proj.title, "caption": "Cap"},
            },
        )
        assert pub_res.success is False


def test_script_edit_cannot_bypass_needs_review_or_is_fallback(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_file = tmp_path / "edited.mp4"
    video_file.write_bytes(b"edited-video-bytes")
    sha = hashlib.sha256(b"edited-video-bytes").hexdigest()

    ch = Channel(
        name="OR-02b Edit",
        slug="or02b-edit",
        niche="tech",
        market_region="US",
        language="en",
        timezone="America/New_York",
    )
    session.add(ch)
    session.flush()

    out = Output(
        channel_id=ch.id,
        path=str(video_file),
        duration_s=15.0,
        status=OutputStatus.PICKED.value,
        content_sha256=sha,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="Passed Before Edit",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        brief_json={"is_fallback": True},
        script_json={"is_fallback": True, "title": "Old"},
        social_package={"is_fallback": True, "youtube": {"title": "Old", "caption": "Old"}},
        qa_report={"editorial_decision": "passed"},
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="final_gate",
            topic_score=90,
            rpm_score=80,
            safety_score=95,
            policy_flags=[],
            decision="passed",
            reasoning="Passed before edit",
        )
    )
    session.commit()

    monkeypatch.setattr(get_settings(), "api_auth_token", "or02b-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "or02b-token"}) as client:
        # Attacker/user edits script trying to clear is_fallback in script_json & social_package
        patch_resp = client.patch(
            f"/api/projects/{proj.id}/script",
            json={
                "title": "Bypassed Title",
                "script_json": {"is_fallback": False, "title": "Bypassed Title"},
                "social_package": {"youtube": {"title": "Bypassed Title", "caption": "Clean"}},
            },
        )
        assert patch_resp.status_code == 200, patch_resp.text

        session.refresh(proj)
        assert (proj.script_json or {}).get("is_fallback") is True
        assert (proj.qa_report or {}).get("editorial_decision") == "needs_review"

        latest_audit = session.scalar(
            select(EditorialAudit)
            .where(EditorialAudit.project_id == proj.id)
            .order_by(EditorialAudit.id.desc())
            .limit(1)
        )
        assert latest_audit is not None
        assert latest_audit.decision == "needs_review"

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text
    app.dependency_overrides.clear()
