"""Tests for OrbitReel MCN fleet, 3-layer studio gates, YouTube OAuth, and chunked xfade."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.ai.base import (
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
)
from app.ai.editorial import ScriptComplianceVerdict
from app.core.config import get_settings
from app.models import (
    Channel,
    ChannelComment,
    EditorialAudit,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers import PUBLISHER_REGISTRY, get_publisher
from app.publishers import youtube as yt_pub
from app.render import scene_pipeline
from app.services import mcn as mcn_service
from app.services import scheduler, studio


def _sample_social() -> SocialPackage:
    meta = SocialPlatformMeta(
        title="OrbitReel Video",
        caption="Video description",
        hashtags=["#orbitreel", "#tech"],
        cta="Subscribe for more",
        thumbnail_text="WATCH",
    )
    return SocialPackage(tiktok=meta, youtube=meta, facebook=meta, instagram=meta, x=meta)


def test_mcn_seed_fleet_overview_monetization_and_localize_batch(client, session, monkeypatch):
    enqueued = []
    monkeypatch.setattr(
        "app.services.studio.enqueue_project", lambda pid, **kw: enqueued.append(pid)
    )

    seed_resp = client.post("/api/mcn/seed-fleet")
    assert seed_resp.status_code == 200, seed_resp.text
    seed_data = seed_resp.json()
    assert seed_data["created"] == 4
    fleet = seed_data["fleet"]
    assert [c["fleet_code"] for c in fleet] == ["B1", "B2", "B3", "B4"]

    # Idempotent second call
    seed_resp2 = client.post("/api/mcn/seed-fleet")
    assert seed_resp2.status_code == 200
    assert len(seed_resp2.json()["fleet"]) == 4

    # Monetization update on B1
    b1_id = fleet[0]["id"]
    mon_resp = client.patch(
        f"/api/mcn/channels/{b1_id}/monetization",
        json={
            "monetization_mode": "affiliate_cta",
            "monetization_config": {"cta_text": "Grab via link in bio", "cta_url": "https://ex.io"},
        },
    )
    assert mon_resp.status_code == 200
    assert mon_resp.json()["monetization_mode"] == "affiliate_cta"

    # Localize batch across B1 (US), B3 (JP), B4 (VN)
    batch_resp = client.post(
        "/api/mcn/localize-batch",
        json={
            "master_topic": "3 Desk Habits That Save 1 Hour Daily",
            "topic_summary": "Minimalist desk workflow across markets",
            "channel_ids": [fleet[0]["id"], fleet[2]["id"], fleet[3]["id"]],
            "target_format": "shorts",
            "auto_run": True,
        },
    )
    assert batch_resp.status_code == 201, batch_resp.text
    batch_data = batch_resp.json()
    assert batch_data["created"] == 3
    assert len(enqueued) == 3
    langs = [p["language"] for p in batch_data["projects"]]
    assert langs == ["en", "ja", "vi"]

    # Longform batch
    long_resp = client.post(
        "/api/mcn/localize-batch",
        json={
            "master_topic": "Complete AI Desk Deep Dive",
            "channel_ids": [b1_id],
            "target_format": "longform",
            "auto_run": False,
        },
    )
    assert long_resp.status_code == 201
    assert long_resp.json()["projects"][0]["content_type"] == "longform_video"
    assert long_resp.json()["projects"][0]["aspect_ratio"] == "16:9"

    # Overview + audits + publish queue
    ov = client.get("/api/mcn/overview")
    assert ov.status_code == 200
    ov_json = ov.json()
    assert len(ov_json["fleet"]) == 4
    assert ov_json["ypp_targets"]["subscribers"] == 1000
    assert "journey" in ov_json
    assert "editorial" in ov_json

    assert client.get("/api/mcn/audits").status_code == 200
    assert client.get("/api/mcn/publish-queue").status_code == 200


def test_compute_next_golden_slot_respects_buffer():
    for tz in ("America/New_York", "Asia/Tokyo", "Asia/Ho_Chi_Minh"):
        slot = mcn_service.compute_next_golden_slot(tz, buffer_hours=18)
        now_utc = datetime.now(UTC).replace(tzinfo=None)
        assert slot >= now_utc + timedelta(hours=17, minutes=59)


def test_youtube_oauth_sync_publish_and_comments_api(
    client, session, create_channel, tmp_path, monkeypatch
):
    monkeypatch.setattr(get_settings(), "oauth_dir", tmp_path / "oauth")
    monkeypatch.setattr(get_settings(), "youtube_client_secrets_path", None)

    ch = create_channel(
        name="US Gadgets",
        market_region="US",
        timezone="America/New_York",
        language="en",
        fleet_code="B1",
    )

    # 1. Registry check
    assert "youtube" in PUBLISHER_REGISTRY
    assert get_publisher("youtube") is not None

    # 2. Status when unconfigured
    st = client.get("/api/youtube/status")
    assert st.status_code == 200
    assert st.json()["oauth_configured"] is False
    assert client.get(f"/api/youtube/auth-url/{ch['id']}").status_code == 422

    # 3. Simulated OAuth flow + real upload mock
    secrets = tmp_path / "oauth" / "client_secrets.json"
    secrets.parent.mkdir(parents=True, exist_ok=True)
    secrets.write_text('{"installed":{"client_id":"cid"}}', encoding="utf-8")

    class FakeCreds:
        expired = False
        refresh_token = "ref"

        def to_json(self):
            return json.dumps({"token": "tok", "refresh_token": "ref"})

    class FakeFlow:
        credentials = FakeCreds()

        def authorization_url(self, **_kw):
            return "https://accounts.google.com/o/oauth2/auth?state=1", "state"

        def fetch_token(self, code=""):
            assert code == "auth_code_123"

    monkeypatch.setattr(yt_pub.Flow, "from_client_secrets_file", lambda *_a, **_kw: FakeFlow())
    monkeypatch.setattr(
        yt_pub,
        "build",
        lambda *_a, **_kw: SimpleNamespace(
            channels=lambda: SimpleNamespace(
                list=lambda **_k: SimpleNamespace(
                    execute=lambda: {
                        "items": [{"id": "UC_TEST_1", "snippet": {"customUrl": "@usgadgets"}}]
                    }
                )
            )
        ),
    )

    auth_resp = client.get(f"/api/youtube/auth-url/{ch['id']}")
    assert auth_resp.status_code == 200
    assert "accounts.google.com" in auth_resp.json()["url"]

    from urllib.parse import parse_qs, urlparse

    oauth_state = parse_qs(urlparse(auth_resp.json()["url"]).query)["state"][0]
    assert oauth_state != str(ch["id"])
    bad_cb = client.get(f"/api/youtube/oauth-callback?code=auth_code_123&state={ch['id']}")
    assert bad_cb.status_code == 422
    cb_resp = client.get(f"/api/youtube/oauth-callback?code=auth_code_123&state={oauth_state}")
    assert cb_resp.status_code == 200
    assert cb_resp.json()["connected"] is True
    assert cb_resp.json()["youtube_channel_id"] == "UC_TEST_1"

    # 4. Sync simulated metrics (remove token to test fallback cleanly)
    (tmp_path / "oauth" / f"channel_{ch['id']}.json").unlink()
    sync_resp = client.post(f"/api/youtube/sync?channel_id={ch['id']}")
    assert sync_resp.status_code == 200
    assert sync_resp.json()["synced"] == 1

    # 5. Dry-run scheduled publish
    out_file = tmp_path / "video.mp4"
    out_file.write_bytes(b"mp4bytes")
    import hashlib

    from app.models import EditorialAudit, Output

    output = Output(
        channel_id=ch["id"],
        path=str(out_file),
        caption_text="Demo caption",
        hashtags=["#ai"],
        duration_s=20.0,
        content_sha256=hashlib.sha256(b"mp4bytes").hexdigest(),
    )
    session.add(output)
    session.flush()
    proj = ProductionProject(
        channel_id=ch["id"],
        title="Demo YT Video",
        status="approved",
        output_id=output.id,
        social_package={
            "youtube": {"title": "YT Title", "caption": "YT Desc", "hashtags": ["#ai"]}
        },
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="MCN test seed",
            content_sha256=output.content_sha256,
        )
    )
    session.commit()

    pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.json()["status"] == "simulated"
    dup_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
    assert dup_resp.status_code == 409
    assert "dryrun_" in pub_resp.json()["remote_video_id"]

    # 6. Comments suggest-reply, reply, ignore
    c1 = ChannelComment(
        channel_id=ch["id"],
        remote_video_id="vid1",
        video_title="Desk Setup",
        remote_comment_id="cmt_1",
        author_name="Alex",
        text="What monitor lamp is that?",
    )
    c2 = ChannelComment(
        channel_id=ch["id"],
        remote_video_id="vid1",
        video_title="Desk Setup",
        remote_comment_id="cmt_2",
        author_name="Spammer",
        text="check my profile",
    )
    session.add_all([c1, c2])
    session.commit()

    monkeypatch.setattr(
        "app.api.routes.youtube.generate_comment_reply",
        lambda **_kw: "Thanks Alex! It is a warm LED light bar.",
    )
    sug = client.post(f"/api/youtube/comments/{c1.id}/suggest-reply")
    assert sug.status_code == 200
    assert "LED light bar" in sug.json()["ai_suggested_reply"]

    rep = client.post(
        f"/api/youtube/comments/{c1.id}/reply",
        json={"reply_text": "Thanks Alex!"},
    )
    assert rep.status_code == 200
    assert rep.json()["reply_status"] == "replied"

    ign = client.post(f"/api/youtube/comments/{c2.id}/ignore")
    assert ign.status_code == 200
    assert ign.json()["reply_status"] == "ignored"


def test_studio_layer2_rejection_and_layer3_auto_approve_with_schedule(
    engine, session, tmp_path, monkeypatch
):
    ch = Channel(
        name="Auto Gate Ch",
        slug="auto-gate-ch",
        market_region="US",
        timezone="America/New_York",
        language="en",
        fleet_code="B1",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)

    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

    # Case A: Layer 2 rejects hard-blocked script
    proj_bad = ProductionProject(
        channel_id=ch.id,
        title="xổ số hôm nay",
        content_type="trend_video",
        brief_json={"topic_title": "xổ số hôm nay"},
    )
    session.add(proj_bad)
    session.commit()
    monkeypatch.setattr(
        studio,
        "generate_trend_storyboard",
        lambda **_kw: StoryboardResult(
            title="Dự đoán xổ số",
            theme="blocked",
            music_mood="chill",
            scenes=[
                SceneDraft(
                    role="hook",
                    narration_text="Soi cầu xổ số lô đề hôm nay",
                    on_screen_text="XỔ SỐ",
                    visual_type="stock_image",
                    visual_query="numbers",
                    visual_prompt="numbers",
                    duration_s=5.0,
                )
            ],
            social_package=_sample_social(),
        ),
    )

    res_bad = studio.process_project(proj_bad.id, session_factory=SessionMaker)
    assert res_bad is not None
    assert res_bad.status == ProjectStatus.REJECTED.value

    # Case B: Longform 16:9 passes Layer 2 & Layer 3 -> auto_approved + PublishRecord scheduled
    proj_ok = ProductionProject(
        channel_id=ch.id,
        title="Deep Work Desk Setup",
        content_type="longform_video",
        aspect_ratio="16:9",
        language="en",
        approval_mode="review_output",
        voice_enabled=True,
        brief_json={"master_topic": "Deep Work Desk Setup", "duration_s": 180},
    )
    session.add(proj_ok)
    session.commit()

    monkeypatch.setattr(
        studio,
        "generate_longform_storyboard",
        lambda **_kw: (
            StoryboardResult(
                title="Deep Work Desk Setup Guide",
                theme="productivity",
                music_mood="chill",
                scenes=[
                    SceneDraft(
                        role="hook",
                        narration_text="A clean desk reduces cognitive load.",
                        on_screen_text="CLEAN DESK",
                        visual_type="stock_image",
                        visual_query="minimalist desk",
                        visual_prompt="minimalist desk",
                        duration_s=60.0,
                    ),
                    SceneDraft(
                        role="chapter_1",
                        narration_text="Start with warm task lighting.",
                        on_screen_text="LIGHTING",
                        visual_type="stock_image",
                        visual_query="desk lamp",
                        visual_prompt="desk lamp",
                        duration_s=60.0,
                    ),
                ],
                social_package=_sample_social(),
            ),
            [{"title": "Intro", "scene_index": 0}, {"title": "Lighting", "scene_index": 1}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "audit_script_compliance",
        lambda *_a, **_kw: ScriptComplianceVerdict(
            safety_score=96,
            quality_score=90,
            policy_flags=[],
            decision="passed",
            reasoning="Clean",
        ),
    )
    img_path = tmp_path / "desk.jpg"
    Image.new("RGB", (64, 64), (40, 60, 80)).save(img_path)
    tts_path = tmp_path / "tts.mp3"
    tts_path.write_bytes(b"tts")
    out_mp4 = tmp_path / "long.mp4"
    out_jpg = tmp_path / "long.jpg"
    out_mp4.write_bytes(b"mp4")
    out_jpg.write_bytes(b"jpg")

    def fake_sourcing(db, p):
        for s in p.scenes:
            s.asset_path = str(img_path)
            s.asset_source = "pixabay_image"
            s.asset_license = "Pixabay"
        db.commit()

    monkeypatch.setattr(studio, "source_assets_for_project", fake_sourcing)
    monkeypatch.setattr(studio, "ensure_default_sfx", lambda: {})
    monkeypatch.setattr(studio, "_pick_studio_music", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        studio,
        "synthesize_tts_with_timings",
        lambda *_a, **_kw: SimpleNamespace(
            path=tts_path,
            duration_s=3.0,
            word_timings=[{"word": "Desk", "start_ms": 0, "end_ms": 300}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "render_project_video",
        lambda *_a, **_kw: SimpleNamespace(
            output_path=out_mp4,
            thumbnail_path=out_jpg,
            duration_s=120.0,
            width=1920,
            height=1080,
            scene_timings=[
                {"start_s": 0.0, "duration_s": 60.0},
                {"start_s": 59.65, "duration_s": 60.0},
            ],
        ),
    )
    monkeypatch.setattr(
        studio,
        "run_video_qa",
        lambda *_a, **_kw: {"passed": True, "score": 98, "checks": []},
    )
    monkeypatch.setattr(studio, "is_channel_connected", lambda _cid: False)

    res_ok = studio.process_project(proj_ok.id, session_factory=SessionMaker)
    assert res_ok is not None
    assert res_ok.status == ProjectStatus.AWAITING_REVIEW.value
    assert "00:00 Intro" in res_ok.social_package["youtube"]["caption"]
    assert "01:00 Lighting" in res_ok.social_package["youtube"]["caption"]

    session.expire_all()
    pub = session.scalar(select(PublishRecord).where(PublishRecord.project_id == proj_ok.id))
    assert pub is None
    audits = session.scalars(
        select(EditorialAudit).where(EditorialAudit.project_id == proj_ok.id)
    ).all()
    assert len(audits) == 2


def test_chunked_xfade_and_japanese_font_helper(tmp_path, monkeypatch):
    # Verify >8 scenes split into chunks of 6
    clips = [tmp_path / f"scene_{i:02d}.mp4" for i in range(10)]
    for c in clips:
        c.write_bytes(b"mp4")
    starts = [i * 4.65 for i in range(10)]
    specs = [("fade", 0.35, starts[i]) for i in range(1, 10)]

    ffmpeg_calls = []

    def fake_ffmpeg(args):
        ffmpeg_calls.append(args)
        Path(args[-1]).write_bytes(b"chunk")
        return ""

    monkeypatch.setattr(scene_pipeline.ff, "run_ffmpeg", fake_ffmpeg)
    chunk_clips, chunk_specs = scene_pipeline._concat_scenes_xfade(
        clips, starts, specs, 30, tmp_path
    )
    assert len(chunk_clips) == 2
    assert len(chunk_specs) == 1
    assert len(ffmpeg_calls) == 2

    # Japanese ASS font & no-space word joining check
    ass_out = scene_pipeline._build_ass_subtitles(
        scenes=[
            {
                "narration_text": "静かな朝",
                "on_screen_text": "静かな朝",
                "word_timings": [
                    {"word": "静か", "start_ms": 0, "end_ms": 400},
                    {"word": "な朝", "start_ms": 400, "end_ms": 800},
                ],
            }
        ],
        scene_timings=[
            {"start_s": 0.0, "duration_s": 4.0, "tts_path": "t.mp3", "tts_start_s": 0.1}
        ],
        profile=scene_pipeline.get_aspect_profile("9:16"),
        accent_color="#f59e0b",
        ass_path=tmp_path / "ja.ass",
        language="ja",
    )
    assert ass_out is not None and ass_out.exists()
    content = ass_out.read_text(encoding="utf-8")
    assert "な朝" in content
    assert "静か な朝" not in content


def test_scheduler_youtube_sync_job(engine, session, monkeypatch):
    ch = Channel(name="Connected YT", slug="connected-yt", active=True, oauth_connected=True)
    session.add(ch)
    session.commit()

    synced = []
    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(
        "app.publishers.youtube.sync_channel_metrics",
        lambda c, _s: synced.append(c.id),
    )
    scheduler._run_youtube_sync_job()
    assert synced == [ch.id]


def test_youtube_oauth_pkce_code_verifier_roundtrip(tmp_path, monkeypatch, session):
    oauth_dir = tmp_path / "oauth"
    oauth_dir.mkdir(parents=True, exist_ok=True)
    secrets = oauth_dir / "client_secrets.json"
    secrets.write_text('{"web":{"client_id":"cid","client_secret":"sec"}}', encoding="utf-8")

    monkeypatch.setattr(get_settings(), "oauth_dir", oauth_dir)
    monkeypatch.setattr(get_settings(), "youtube_client_secrets_path", secrets)
    yt_pub._PENDING_CODE_VERIFIERS.clear()

    ch = Channel(name="PKCE YT", slug="pkce-yt", active=True)
    session.add(ch)
    session.commit()

    recorded_calls = []

    class FakeCreds:
        def to_json(self):
            return json.dumps({"token": "tok", "refresh_token": "ref"})

    class FakeFlow:
        credentials = FakeCreds()

        def __init__(self, **kwargs):
            self.code_verifier = kwargs.get("code_verifier")

        def authorization_url(self, **_kw):
            self.code_verifier = "pkce_secret_verifier_xyz"
            return "https://accounts.google.com/o/oauth2/auth?state=pkce", "pkce"

        def fetch_token(self, code=""):
            assert code == "auth_code_pkce"
            assert self.code_verifier == "pkce_secret_verifier_xyz"

    def fake_from_secrets(_path, **_kw):
        recorded_calls.append(_kw)
        return FakeFlow(**_kw)

    monkeypatch.setattr(yt_pub.Flow, "from_client_secrets_file", fake_from_secrets)
    monkeypatch.setattr(
        yt_pub,
        "build",
        lambda *_a, **_kw: SimpleNamespace(
            channels=lambda: SimpleNamespace(
                list=lambda **_k: SimpleNamespace(
                    execute=lambda: {
                        "items": [{"id": "UC_PKCE", "snippet": {"customUrl": "@pkce"}}]
                    }
                )
            )
        ),
    )

    auth_url = yt_pub.build_auth_url(ch.id)
    assert "accounts.google.com" in auth_url
    pkce_file = oauth_dir / f".pkce_channel_{ch.id}.txt"
    assert pkce_file.exists()
    assert pkce_file.read_text(encoding="utf-8") == "pkce_secret_verifier_xyz"

    # Simulate server restart losing in-memory dict before callback
    yt_pub._PENDING_CODE_VERIFIERS.clear()

    res = yt_pub.exchange_code(ch.id, "auth_code_pkce", session=session)
    assert res["connected"] is True
    assert res["youtube_channel_id"] == "UC_PKCE"
    assert recorded_calls[-1]["code_verifier"] == "pkce_secret_verifier_xyz"
    assert recorded_calls[-1]["autogenerate_code_verifier"] is False
    assert not pkce_file.exists()
