"""OR-02 real-entry tests for fail-closed editorial, vision critic, and fallback publish gate."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai import editorial as editorial_mod
from app.ai import scripter as scripter_mod
from app.ai.base import SceneDraft, SocialPackage, SocialPlatformMeta, StoryboardResult
from app.ai.gemini import GeminiError
from app.ai.vision_critic import evaluate_visual_asset
from app.core.config import get_settings
from app.core.db import get_session
from app.main import app
from app.models import Base, Channel, Output, ProductionProject, ProjectStatus


def _dummy_social() -> SocialPackage:
    meta = SocialPlatformMeta(title="T", caption="C", hashtags=["#shorts"])
    return SocialPackage(tiktok=meta, youtube=meta, facebook=meta, instagram=meta, x=meta)


def test_p0_2_audit_script_compliance_fails_closed_without_gemini_key(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("app.ai.gemini.collect_api_keys", lambda: [])
    monkeypatch.setattr(
        editorial_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("missing GEMINI_API_KEY")),
    )

    sb = StoryboardResult(
        title="Mẹo dân gian kỳ diệu",
        theme="health",
        scenes=[
            SceneDraft(role="hook", narration_text="Uống nước lá này khỏi mọi bệnh sau một đêm"),
            SceneDraft(role="body", narration_text="1 + 1 = 3 là sự thật bị che giấu"),
        ],
        social_package=_dummy_social(),
    )

    verdict = editorial_mod.audit_script_compliance(sb, language="vi", market_region="VN")
    assert verdict.decision == "needs_review"
    assert verdict.safety_score == 0
    assert verdict.quality_score == 0
    assert "ai_audit_unavailable" in verdict.policy_flags

    topic_verdict = editorial_mod.evaluate_topic_editorial(
        "Uống nước lá này khỏi mọi bệnh sau một đêm",
        region="VN",
    )
    assert topic_verdict.decision in ("needs_review", "rejected")
    assert topic_verdict.safety_score == 0


def test_vision_critic_fails_closed_without_gemini(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("app.ai.vision_critic.gemini.collect_api_keys", lambda: [])
    rich_path = tmp_path / "rich.jpg"
    img = Image.new("RGB", (720, 1280), (14, 22, 46))
    draw = ImageDraw.Draw(img)
    for idx in range(0, 720, 48):
        draw.rectangle(
            (idx, 120 + (idx % 200), idx + 36, 980),
            fill=((idx * 3) % 255, 220, 255 - (idx % 180)),
            outline=(255, 255, 255),
            width=2,
        )
    img.save(rich_path)

    verdict = evaluate_visual_asset(rich_path, "test prompt", threshold=80, use_gemini=True)
    assert verdict.passed is False
    assert verdict.score == 0
    assert "needs_review" in verdict.issues


def test_scripter_fallback_sets_is_fallback_and_publish_route_blocks_with_422(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    sb = scripter_mod.generate_trend_storyboard(
        topic_title="Test Sorting",
        topic_summary="Test Summary",
        language="en",
    )
    assert sb.is_fallback is True

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    insert_calls = {"count": 0}
    monkeypatch.setattr("app.publishers.youtube._load_credentials", lambda _cid: object())
    monkeypatch.setattr(
        "app.publishers.youtube.build",
        lambda *_a, **_kw: insert_calls.__setitem__("count", insert_calls["count"] + 1),
    )
    monkeypatch.setattr("app.api.routes.youtube.is_channel_connected", lambda _cid: True)

    vid = tmp_path / "fallback.mp4"
    vid.write_bytes(b"FALLBACK_VIDEO_BYTES")

    with SessionLocal() as db:
        ch = Channel(
            name="OrbitReel US",
            slug="us-ai-gadgets",
            language="en",
            market_region="US",
            timezone="America/New_York",
            active=True,
        )
        db.add(ch)
        db.commit()
        db.refresh(ch)

        out = Output(channel_id=ch.id, path=str(vid), duration_s=12.0, status="draft")
        db.add(out)
        db.commit()
        db.refresh(out)

        proj = ProductionProject(
            channel_id=ch.id,
            output_id=out.id,
            title="Fallback Video",
            status=ProjectStatus.APPROVED.value,
            language="en",
            brief_json={"is_fallback": True},
        )
        db.add(proj)
        db.commit()
        db.refresh(proj)
        proj_id = proj.id

    def _override_session():
        with SessionLocal() as s:
            yield s

    monkeypatch.setattr(get_settings(), "api_auth_token", "test-api-key")
    app.dependency_overrides[get_session] = _override_session
    try:
        client = TestClient(app, headers={"X-API-Key": "test-api-key"})
        resp = client.post(f"/api/youtube/publish/{proj_id}", json={"dry_run": False})
        assert resp.status_code == 422, resp.text
        assert insert_calls["count"] == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
