"""Tests for Phase 2 automation rules, trends discovery, product queue, digest, and scheduler."""

import io
from types import SimpleNamespace

from PIL import Image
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
    AutomationKind,
    AutomationRule,
    Channel,
    ProductionProject,
    ProductQueueItem,
    ProjectStatus,
    QueueItemStatus,
    TrendStatus,
    TrendTopic,
)
from app.services import scheduler, studio


def _png_bytes(color=(100, 160, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _sample_social() -> SocialPackage:
    meta = SocialPlatformMeta(
        title="Trend Title",
        caption="Trend Caption",
        hashtags=["#trend", "#ai"],
        cta="Theo dõi ngay",
        thumbnail_text="TREND",
    )
    return SocialPackage(tiktok=meta, youtube=meta, facebook=meta, instagram=meta, x=meta)


def test_admin_summary_and_digest_endpoints(client, session, create_channel, monkeypatch):
    ch = create_channel(name="Summary Ch")
    session.add_all(
        [
            ProductionProject(
                channel_id=ch["id"],
                title="Pending 1",
                status=ProjectStatus.AWAITING_REVIEW.value,
            ),
            ProductionProject(
                channel_id=ch["id"],
                title="Running 1",
                status=ProjectStatus.RENDERING.value,
            ),
            ProductionProject(
                channel_id=ch["id"],
                title="Approved 1",
                status=ProjectStatus.APPROVED.value,
            ),
            TrendTopic(source="rss", region="VN", title="New Trend", status=TrendStatus.NEW.value),
            ProductQueueItem(
                channel_id=ch["id"],
                product_name="Queued Prod",
                status=QueueItemStatus.QUEUED.value,
            ),
            AutomationRule(
                name="Rule 1",
                channel_id=ch["id"],
                kind=AutomationKind.HEALING_RANDOM.value,
                enabled=True,
            ),
        ]
    )
    session.commit()

    summary_resp = client.get("/api/automation/admin-summary")
    assert summary_resp.status_code == 200
    s = summary_resp.json()
    assert s["pending_review_count"] == 1
    assert s["running_count"] == 1
    assert s["today_created"] == 3
    assert s["today_approved"] == 1
    assert s["new_trends_count"] == 1
    assert s["queued_products_count"] == 1
    assert s["active_rules_count"] == 1

    digest_resp = client.get("/api/automation/digest")
    assert digest_resp.status_code == 200
    d = digest_resp.json()
    assert d["pending_review_count"] == 1
    assert "telegram_configured" in d
    assert "discord_configured" in d

    monkeypatch.setattr(
        "app.api.routes.automation.send_webhook_notification",
        lambda *_a, **_kw: {"sent": False, "channels": [], "detail": "Chưa cấu hình"},
    )
    notify_resp = client.post("/api/automation/digest/notify")
    assert notify_resp.status_code == 200
    assert notify_resp.json()["sent"] is False


def test_automation_rules_crud_and_scheduler_sync(client, create_channel, monkeypatch):
    ch = create_channel(name="Rule Ch")
    synced = []
    removed = []
    monkeypatch.setattr(
        "app.api.routes.automation.sync_automation_rule", lambda r: synced.append(r.id)
    )
    monkeypatch.setattr(
        "app.api.routes.automation.remove_automation_rule", lambda rid: removed.append(rid)
    )

    # Invalid cron -> 422
    bad = client.post(
        "/api/automation/rules",
        json={
            "name": "Bad Cron",
            "channel_id": ch["id"],
            "kind": "healing_random",
            "cron": "not a cron",
        },
    )
    assert bad.status_code == 422

    # Create
    created = client.post(
        "/api/automation/rules",
        json={
            "name": "Morning Healing",
            "channel_id": ch["id"],
            "kind": "healing_random",
            "cron": "0 6 * * *",
            "videos_per_run": 2,
        },
    )
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["next_run_at"] is not None
    assert synced == [rule["id"]]

    # List & Patch
    listed = client.get("/api/automation/rules")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    patched = client.patch(
        f"/api/automation/rules/{rule['id']}",
        json={"enabled": False, "videos_per_run": 3},
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert patched.json()["videos_per_run"] == 3
    assert patched.json()["next_run_at"] is None

    # Delete
    deleted = client.delete(f"/api/automation/rules/{rule['id']}")
    assert deleted.status_code == 204
    assert removed == [rule["id"]]


def test_run_automation_rule_all_kinds(client, session, create_channel, tmp_path, monkeypatch):
    ch = create_channel(name="Auto Ch")
    enqueued = []
    monkeypatch.setattr(studio, "enqueue_project", lambda pid, **kw: enqueued.append(pid))
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")
    monkeypatch.setattr(get_settings(), "inbox_dir", tmp_path / "inbox")

    # 1. healing_random
    r_heal = client.post(
        "/api/automation/rules",
        json={
            "name": "Heal",
            "channel_id": ch["id"],
            "kind": "healing_random",
            "videos_per_run": 2,
        },
    ).json()
    run_heal = client.post(f"/api/automation/rules/{r_heal['id']}/run-now")
    assert run_heal.status_code == 200
    assert run_heal.json()["status"] == "success"
    assert run_heal.json()["created_count"] == 2

    # 2. inbox_watch
    item_dir = tmp_path / "inbox" / "watch-prod"
    item_dir.mkdir(parents=True)
    (item_dir / "img.png").write_bytes(_png_bytes())
    (item_dir / "brief.txt").write_text("Sạc dự phòng 20000mAh", encoding="utf-8")
    r_inbox = client.post(
        "/api/automation/rules",
        json={"name": "Inbox", "channel_id": ch["id"], "kind": "inbox_watch"},
    ).json()
    run_inbox = client.post(f"/api/automation/rules/{r_inbox['id']}/run-now")
    assert run_inbox.status_code == 200
    assert run_inbox.json()["created_count"] == 1

    # 3. product_queue (priority order)
    q1 = client.post(
        "/api/automation/product-queue",
        data={"channel_id": ch["id"], "product_name": "Low Priority", "priority": 1},
        files=[("files", ("a.png", _png_bytes(), "image/png"))],
    ).json()
    q2 = client.post(
        "/api/automation/product-queue",
        data={"channel_id": ch["id"], "product_name": "High Priority", "priority": 10},
        files=[("files", ("b.png", _png_bytes(), "image/png"))],
    ).json()
    r_pq = client.post(
        "/api/automation/rules",
        json={"name": "PQ", "channel_id": ch["id"], "kind": "product_queue", "videos_per_run": 1},
    ).json()
    run_pq = client.post(f"/api/automation/rules/{r_pq['id']}/run-now")
    assert run_pq.status_code == 200
    assert run_pq.json()["created_count"] == 1

    session.expire_all()
    high_row = session.get(ProductQueueItem, q2["id"])
    low_row = session.get(ProductQueueItem, q1["id"])
    assert high_row.status == QueueItemStatus.DONE.value
    assert high_row.project_id is not None
    assert low_row.status == QueueItemStatus.QUEUED.value

    # 4. trend_video (discovers when empty, creates project, marks topic produced)
    def fake_discover(db, **_kw):
        t = TrendTopic(
            source="google_trends",
            region="VN",
            title="AI Video Automation 2026",
            summary="Xu hướng mới",
            score=100000.0,
            status=TrendStatus.NEW.value,
        )
        db.add(t)
        db.commit()
        return {"added": 1, "total_fetched": 1, "topics": [{"id": t.id, "title": t.title}]}

    monkeypatch.setattr("app.services.trends.discover_and_store_trends", fake_discover)
    r_trend = client.post(
        "/api/automation/rules",
        json={"name": "Trend", "channel_id": ch["id"], "kind": "trend_video", "videos_per_run": 1},
    ).json()
    run_trend = client.post(f"/api/automation/rules/{r_trend['id']}/run-now")
    assert run_trend.status_code == 200
    assert run_trend.json()["created_count"] == 1
    assert len(enqueued) == 5


def test_trends_and_product_queue_endpoints(client, session, create_channel, tmp_path, monkeypatch):
    ch = create_channel(name="Trends Ch")
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path / "cache")
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "cache" / "projects")
    monkeypatch.setattr("app.api.routes.automation.enqueue_project", lambda *a, **kw: None)

    def fake_discover(db, **_kw):
        t1 = TrendTopic(
            source="google_trends",
            region="VN",
            title="Xu hướng công nghệ",
            summary="Tóm tắt xu hướng",
            score=50000.0,
        )
        t2 = TrendTopic(
            source="rss",
            region="VN",
            title="Bản tin khoa học",
            summary="Chi tiết khoa học",
            score=10.0,
        )
        db.add_all([t1, t2])
        db.commit()
        return {
            "added": 2,
            "total_fetched": 2,
            "topics": [{"id": t1.id}, {"id": t2.id}],
        }

    monkeypatch.setattr("app.api.routes.automation.discover_and_store_trends", fake_discover)
    disc_resp = client.post("/api/automation/trends/discover", json={"regions": ["VN"]})
    assert disc_resp.status_code == 200
    assert disc_resp.json()["added"] == 2
    t1_id = disc_resp.json()["topics"][0]["id"]
    t2_id = disc_resp.json()["topics"][1]["id"]

    # List trends
    list_resp = client.get("/api/automation/trends?status=new")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 2

    # Produce trend video
    prod_resp = client.post(
        f"/api/automation/trends/{t1_id}/produce",
        json={"channel_id": ch["id"], "auto_run": True},
    )
    assert prod_resp.status_code == 201
    assert prod_resp.json()["content_type"] == "trend_video"

    # Dismiss trend
    dis_resp = client.post(f"/api/automation/trends/{t2_id}/dismiss")
    assert dis_resp.status_code == 200
    assert dis_resp.json()["status"] == TrendStatus.DISMISSED.value

    # Product queue CRUD
    pq_resp = client.post(
        "/api/automation/product-queue",
        data={"channel_id": ch["id"], "product_name": "Bàn phím cơ", "price": "799k"},
        files=[("files", ("kb.png", _png_bytes(), "image/png"))],
    )
    assert pq_resp.status_code == 201
    pq_id = pq_resp.json()["id"]
    assert len(pq_resp.json()["image_urls"]) == 1

    assert len(client.get("/api/automation/product-queue").json()) == 1
    assert client.delete(f"/api/automation/product-queue/{pq_id}").status_code == 204
    assert client.get("/api/automation/product-queue").json() == []


def test_process_project_trend_video_flow(engine, session, tmp_path, monkeypatch):
    ch = Channel(name="Trend Worker", slug="trend-worker", active=True)
    session.add(ch)
    session.commit()
    session.refresh(ch)

    proj = ProductionProject(
        channel_id=ch.id,
        title="Pin thể rắn là gì?",
        content_type="trend_video",
        approval_mode="review_output",
        voice_enabled=True,
        brief_json={"topic_title": "Pin thể rắn là gì?", "topic_summary": "Công nghệ pin mới"},
    )
    session.add(proj)
    session.commit()
    session.refresh(proj)

    monkeypatch.setattr(
        studio,
        "generate_trend_storyboard",
        lambda **_kw: StoryboardResult(
            title="Pin Thể Rắn Sắp Thay Đổi Xe Điện?",
            theme="tech_trend",
            music_mood="cinematic",
            scenes=[
                SceneDraft(
                    role="hook",
                    narration_text="Pin thể rắn sạc đầy trong 10 phút có thật không?",
                    on_screen_text="SẠC ĐẦY 10 PHÚT?",
                    visual_type="stock_video",
                    visual_query="electric car battery tech",
                    visual_prompt="futuristic battery",
                    motion_effect="zoom_in",
                    transition_in="fade",
                    sfx_cue="whoosh",
                    duration_s=5.0,
                )
            ],
            social_package=_sample_social(),
        ),
    )

    clip_path = tmp_path / "tech.mp4"
    clip_path.write_bytes(b"video")
    tts_mp3 = tmp_path / "tts.mp3"
    tts_mp3.write_bytes(b"tts")
    out_mp4 = tmp_path / "trend.mp4"
    out_jpg = tmp_path / "trend.jpg"
    out_mp4.write_bytes(b"mp4-content")
    out_jpg.write_bytes(b"jpg-content")

    def fake_sourcing(db, p):
        for s in p.scenes:
            s.asset_path = str(clip_path)
            s.asset_source = "pixabay"
            s.asset_license = "Pixabay Content License"
        db.commit()

    monkeypatch.setattr(studio, "source_assets_for_project", fake_sourcing)
    monkeypatch.setattr(studio, "ensure_default_sfx", lambda: {})
    monkeypatch.setattr(studio, "_pick_studio_music", lambda *_a, **_kw: None)
    monkeypatch.setattr(studio, "is_channel_connected", lambda _cid: False)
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
    monkeypatch.setattr(
        studio,
        "synthesize_tts_with_timings",
        lambda *_a, **_kw: SimpleNamespace(
            path=tts_mp3,
            duration_s=3.5,
            word_timings=[{"word": "Pin", "start_ms": 0, "end_ms": 300}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "render_project_video",
        lambda *_a, **_kw: SimpleNamespace(
            output_path=out_mp4,
            thumbnail_path=out_jpg,
            duration_s=5.0,
            width=1080,
            height=1920,
            scene_timings=[{"start_s": 0.0, "duration_s": 5.0}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "run_video_qa",
        lambda *_a, **_kw: {"passed": True, "score": 100, "checks": []},
    )

    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    done = studio.process_project(proj.id, session_factory=SessionMaker)
    assert done is not None
    assert done.status == ProjectStatus.AWAITING_REVIEW.value
    assert done.title == "Pin Thể Rắn Sắp Thay Đổi Xe Điện?"
    assert done.output_id is not None


def test_scheduler_daily_digest_job_runs_cleanly(engine, monkeypatch):
    called = []
    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(
        "app.services.digest.build_daily_digest",
        lambda _s: called.append("build") or {"digest_date": "2026-12-14"},
    )
    monkeypatch.setattr(
        "app.services.digest.send_webhook_notification",
        lambda data, session=None: (
            called.append(("notify", data["digest_date"], session is not None)) or {"sent": False}
        ),
    )
    scheduler._run_daily_digest_job()
    assert called == ["build", ("notify", "2026-12-14", True)]
