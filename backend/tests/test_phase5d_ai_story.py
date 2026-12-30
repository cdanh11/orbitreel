"""Tests for Phase 5D Research Brain, Vision Critic, Google Flow, Foley SFX & Studio."""

from __future__ import annotations

import wave
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
from sqlalchemy.orm import sessionmaker

from app.ai.research import OPEN_ARCHETYPES, generate_creative_blueprint
from app.ai.vision_critic import VisionVerdict, evaluate_visual_asset
from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models import Channel, ProductionProject, ProjectStatus, PublishRecord
from app.providers import google_flow
from app.render.ai_story_pipeline import render_ai_visual_story
from app.render.foley_pack import FOLEY_CUES, ensure_foley_sfx_pack
from app.render.qa import run_video_qa
from app.services import studio


def test_generate_creative_blueprint_archetypes_and_offline_fallback(monkeypatch):
    monkeypatch.setattr("app.ai.research.gemini.collect_api_keys", lambda: [])

    quiz_bp = generate_creative_blueprint(
        topic="Bowling Ball vs Feather in Vacuum",
        archetype="quick_quiz",
        language="en",
        duration_s=30,
        voice_enabled=True,
    )
    assert quiz_bp.archetype == "quick_quiz"
    assert len(quiz_bp.scenes) >= 4
    assert {sc.act for sc in quiz_bp.scenes} == {1, 2, 3}
    assert any(sc.countdown_s > 0 for sc in quiz_bp.scenes)
    assert "youtube" in quiz_bp.social_package
    assert "tiktok" in quiz_bp.social_package

    roblox_bp = generate_creative_blueprint(
        topic="Roblox Noob builds 1-block wooden shelter vs Mega Flood",
        archetype="roblox_lego_story",
        language="vi",
        duration_s=32,
        voice_enabled=True,
    )
    assert roblox_bp.archetype == "roblox_lego_story"
    assert len(roblox_bp.scenes) >= 4
    assert all(sc.visual_prompt for sc in roblox_bp.scenes)

    auto_bp = generate_creative_blueprint(topic="", archetype="auto", language="ja", seed=7)
    assert auto_bp.archetype in OPEN_ARCHETYPES
    assert len(auto_bp.scenes) >= 4


def test_evaluate_visual_asset_rejects_blank_and_passes_mocked_gemini(tmp_path, monkeypatch):
    blank_path = tmp_path / "blank.jpg"
    Image.new("RGB", (360, 640), (24, 24, 24)).save(blank_path)
    blank_v = evaluate_visual_asset(blank_path, "glowing neon fortress", use_gemini=False)
    assert blank_v.passed is False
    assert blank_v.score < 80

    low_res_path = tmp_path / "low_res.jpg"
    Image.new("RGB", (160, 160), (200, 90, 40)).save(low_res_path)
    low_v = evaluate_visual_asset(low_res_path, "glowing neon fortress", use_gemini=False)
    assert low_v.passed is False
    assert low_v.score < 80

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

    monkeypatch.setattr("app.ai.vision_critic.gemini.collect_api_keys", lambda: ["fake-key"])
    monkeypatch.setattr(
        "app.ai.vision_critic.gemini.generate_structured",
        lambda *_a, **_kw: VisionVerdict(
            score=92,
            prompt_match=93,
            style_consistency=91,
            visual_quality=92,
            no_artifacts=94,
            passed=True,
            issues=[],
            improved_prompt="",
            reasoning="mocked_gemini_pass",
        ),
    )
    rich_v = evaluate_visual_asset(
        rich_path, "glowing neon fortress", threshold=80, use_gemini=True
    )
    assert rich_v.passed is True
    assert rich_v.score >= 80


def test_google_flow_credit_cap_dry_run_and_offline_cdp(tmp_path, monkeypatch):
    ledger = tmp_path / "flow_credits.json"
    monkeypatch.setattr(get_settings(), "flow_enabled", True)
    monkeypatch.setattr("app.providers.google_flow._locate_gflow_binary", lambda: "gflow")
    monkeypatch.setattr("app.providers.google_flow._probe_cdp", lambda _port: False)
    monkeypatch.setattr(
        "app.providers.google_flow._probe_gflow_auth", lambda _cli: (False, "no session")
    )
    monkeypatch.setattr("app.providers.google_flow._probe_live_credits", lambda _cli: None)

    status = google_flow.check_flow_status(ledger_path=ledger)
    assert status["daily_limit"] == 50
    assert status["used_today"] == 0
    assert status["remaining_today"] == 50
    assert status["auth_logged_in"] is False
    assert status["cdp_connected"] is False
    assert status["ready"] is False

    dry = google_flow.generate_flow_video(
        "Isometric lego shelter under neon rain",
        tmp_path / "flow_out",
        dry_run=True,
        ledger_path=ledger,
    )
    assert dry.ok is True
    assert dry.dry_run is True
    assert dry.credits_used == 10

    seed_img = tmp_path / "seed.png"
    Image.new("RGB", (720, 1280), (40, 80, 120)).save(seed_img)
    dry_i2v = google_flow.generate_flow_video_i2v(
        "Continuing seamlessly across brass clockwork bridge",
        seed_img,
        tmp_path / "flow_out",
        dry_run=True,
        ledger_path=ledger,
    )
    assert dry_i2v.ok is True
    assert dry_i2v.dry_run is True
    assert dry_i2v.credits_used == 10
    assert google_flow.get_flow_credit_summary(ledger_path=ledger)["used"] == 0

    offline_img = google_flow.generate_flow_image(
        "Vacuum chamber glass cylinder",
        tmp_path / "flow_out",
        dry_run=False,
        ledger_path=ledger,
    )
    assert offline_img.ok is False
    assert offline_img.fallback_reason == "gflow_auth_required"

    # Saved Playwright gflow auth login session enables Flow even without CDP 9222
    monkeypatch.setattr(
        "app.providers.google_flow._probe_gflow_auth", lambda _cli: (True, "authenticated")
    )
    monkeypatch.setattr("app.providers.google_flow._probe_live_credits", lambda _cli: 1019)
    authed_status = google_flow.check_flow_status(ledger_path=ledger)
    assert authed_status["auth_logged_in"] is True
    assert authed_status["cdp_connected"] is False
    assert authed_status["live_account_credits"] == 1019
    assert authed_status["ready"] is True

    summary = google_flow.record_flow_credits(50, label="veo_batch", ledger_path=ledger)
    assert summary["used"] == 50
    assert summary["remaining"] == 0
    assert google_flow.can_spend_flow_credits(15, ledger_path=ledger) is False

    capped = google_flow.generate_flow_video(
        "Over credit limit prompt",
        tmp_path / "flow_out",
        dry_run=False,
        ledger_path=ledger,
    )
    assert capped.ok is False
    assert capped.fallback_reason == "daily_credit_limit_reached"


def test_ensure_foley_sfx_pack_valid_stereo_wavs(tmp_path):
    sfx_map = ensure_foley_sfx_pack(sfx_dir=tmp_path / "sfx")
    assert set(FOLEY_CUES).issubset(sfx_map.keys())
    for cue in FOLEY_CUES:
        wav_path = sfx_map[cue]
        assert wav_path.exists() and wav_path.stat().st_size > 8_000
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 48000
            frames = wf.getnframes()
            assert frames > 2_000
            pcm = np.frombuffer(wf.readframes(frames), dtype=np.int16)
            assert int(np.max(np.abs(pcm))) > 500


def test_ai_story_strict_real_ai_refuses_python_fallback(tmp_path, monkeypatch):
    import pytest

    monkeypatch.setattr("app.ai.research.gemini.collect_api_keys", lambda: [])
    bp = generate_creative_blueprint(
        topic="Quick Physics Quiz: Bowling Ball vs Feather in Vacuum",
        archetype="quick_quiz",
        language="en",
        duration_s=10,
        voice_enabled=False,
    )
    with pytest.raises(RuntimeError, match="gflow"):
        render_ai_visual_story(
            bp,
            output_dir=tmp_path / "strict_out",
            width=360,
            height=640,
            fps=24,
            use_flow=False,
            use_ai_image_network=False,
            use_gemini_vision=False,
        )


def test_render_ai_visual_story_offline_qa_100(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ai.research.gemini.collect_api_keys", lambda: [])
    bp = generate_creative_blueprint(
        topic="Quick Physics Quiz: Bowling Ball vs Feather in Vacuum",
        archetype="quick_quiz",
        language="en",
        duration_s=10,
        voice_enabled=False,
    )
    res = render_ai_visual_story(
        bp,
        output_dir=tmp_path / "story_out",
        channel_slug="test-quiz",
        width=360,
        height=640,
        fps=24,
        use_flow=False,
        run_vision_critic=True,
        use_ai_image_network=False,
        use_gemini_vision=False,
        allow_procedural_fallback=True,
    )
    assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
    assert res.thumbnail_path.exists() and res.thumbnail_path.stat().st_size > 1_000
    assert res.avg_vision_score == 0.0
    assert len(res.scenes_report) == len(bp.scenes)
    info = ff.probe(res.output_path)
    assert info.width == 360 and info.height == 640
    assert info.has_audio is True
    qa = run_video_qa(
        video_path=res.output_path,
        scenes=res.scenes_report,
        expected_w=360,
        expected_h=640,
        expected_duration_s=res.duration_s,
    )
    assert qa["passed"] is True
    assert qa["score"] == 100


def test_ai_story_api_flow_status_automation_and_studio_worker(
    client, engine, session, create_channel, tmp_path, monkeypatch
):
    ch_data = create_channel(name="US AI Story Test", language="en", market_region="US")
    monkeypatch.setattr(get_settings(), "out_dir", tmp_path / "out")
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    monkeypatch.setattr("app.providers.google_flow._probe_cdp", lambda _port: False)
    monkeypatch.setattr(
        "app.providers.google_flow._probe_gflow_auth", lambda _cli: (False, "no session")
    )
    monkeypatch.setattr("app.ai.research.gemini.collect_api_keys", lambda: [])

    # 1. Flow status endpoint
    flow_resp = client.get("/api/projects/flow-status")
    assert flow_resp.status_code == 200
    flow_json = flow_resp.json()
    assert flow_json["daily_limit"] == 50
    assert flow_json["ready"] is False

    # 2. POST /api/projects/ai-story
    enq: list[int] = []
    monkeypatch.setattr("app.api.routes.projects.enqueue_project", lambda pid: enq.append(pid))
    resp = client.post(
        "/api/projects/ai-story",
        json={
            "channel_id": ch_data["id"],
            "topic": "Roblox Noob builds 1-block shelter vs Mega Flood",
            "archetype": "roblox_lego_story",
            "language": "en",
            "duration_s": 28,
            "voice_enabled": False,
            "use_flow": False,
            "auto_run": True,
        },
    )
    assert resp.status_code == 201
    proj_json = resp.json()
    assert proj_json["content_type"] == "ai_visual_story"
    assert proj_json["brief_json"]["archetype"] == "roblox_lego_story"
    assert enq == [proj_json["id"]]

    # 3. AutomationRule(kind="ai_visual_story")
    monkeypatch.setattr("app.services.studio.enqueue_project", lambda pid: enq.append(pid))
    monkeypatch.setattr("app.api.routes.automation.sync_automation_rule", lambda _r: None)
    rule_resp = client.post(
        "/api/automation/rules",
        json={
            "name": "Evening AI Story 2+1",
            "channel_id": ch_data["id"],
            "kind": "ai_visual_story",
            "cron": "0 19 * * *",
            "language": "en",
            "aspect_ratio": "9:16",
            "voice_enabled": False,
            "config_json": {
                "archetype": "quick_quiz",
                "topic": "What happens if Earth stopped spinning?",
                "use_flow": False,
                "voice_enabled": False,
                "duration_s": 28,
            },
        },
    )
    assert rule_resp.status_code == 201
    rule_id = rule_resp.json()["id"]
    run_resp = client.post(f"/api/automation/rules/{rule_id}/run-now")
    assert run_resp.status_code == 200
    assert run_resp.json()["created_count"] == 1

    # 4. Studio processing end-to-end (fast 360x640 offline render -> QA -> schedule)
    proj = session.get(ProductionProject, proj_json["id"])
    assert proj is not None
    proj.brief_json = {
        **(proj.brief_json or {}),
        "duration_s": 10,
        "fps": 24,
        "use_flow": False,
        "use_ai_image_network": False,
        "use_gemini_vision": False,
    }
    session.commit()

    monkeypatch.setattr(
        studio, "get_aspect_profile", lambda _r: SimpleNamespace(width=360, height=640)
    )
    monkeypatch.setattr(studio, "is_channel_connected", lambda _cid: False)
    orig_render = render_ai_visual_story
    monkeypatch.setattr(
        studio,
        "render_ai_visual_story",
        lambda *a, **kw: orig_render(*a, **{**kw, "allow_procedural_fallback": True}),
    )

    ch = session.get(Channel, ch_data["id"])
    assert ch is not None
    processed = studio.process_project(
        proj.id,
        session_factory=sessionmaker(bind=engine, autoflush=False, expire_on_commit=False),
    )
    assert processed is not None
    assert processed.status == ProjectStatus.AWAITING_REVIEW.value
    assert processed.qa_report["score"] == 100
    assert processed.qa_report["editorial_safety_score"] == 0
    assert processed.qa_report["editorial_decision"] == "needs_admin_review"
    assert processed.audience_analysis["avg_vision_score"] == 0.0
    assert len(processed.scenes) >= 4
    pub = session.query(PublishRecord).filter(PublishRecord.project_id == proj.id).first()
    assert pub is None


def test_fantasy_blueprint_and_clean_caption_overlay_no_act_badges(monkeypatch):
    from app.render.ai_story_pipeline import _draw_scene_overlays, _load_story_font

    monkeypatch.setattr("app.ai.research.gemini.collect_api_keys", lambda: [])

    bp = generate_creative_blueprint(
        topic="Crystal fox awakens inside a frozen clockwork city",
        archetype="fantasy_story",
        language="en",
        duration_s=24,
        voice_enabled=True,
        use_flow_video=True,
        seed=5,
    )
    assert bp.archetype == "fantasy_story"
    assert len(bp.scenes) == 3
    assert all(sc.asset_preference == "flow_video" for sc in bp.scenes)

    # Confirm clean bottom-only overlay renders without ACT 1/2/3 clutter
    captured_texts: list[str] = []
    from PIL import ImageDraw as PILImageDraw

    orig_text = PILImageDraw.ImageDraw.text

    def _spy_text(self, xy, text, *args, **kwargs):
        captured_texts.append(str(text))
        return orig_text(self, xy, text, *args, **kwargs)

    PILImageDraw.ImageDraw.text = _spy_text
    try:
        fonts = {
            "badge": _load_story_font("en", 16, bold=True),
            "title": _load_story_font("en", 20, bold=True),
            "countdown": _load_story_font("en", 26, bold=True),
            "subtitle": _load_story_font("en", 18, bold=True),
        }
        canvas = Image.new("RGB", (360, 640), (15, 25, 45))
        out = _draw_scene_overlays(canvas, bp.scenes[0], bp, 1.0, 8.0, 360, 640, fonts)
        assert out.size == (360, 640)
    finally:
        PILImageDraw.ImageDraw.text = orig_text

    joined = " | ".join(captured_texts)
    assert "ACT 1" not in joined and "ACT 2" not in joined and "ACT 3" not in joined
    assert "solitary spark" in joined or len(captured_texts) > 0
