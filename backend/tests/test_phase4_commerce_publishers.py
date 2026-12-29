"""Tests for Phase 4 commerce offers, /r/{slug} tracking, 5-platform adapters & maintenance."""

import io
import zipfile
from types import SimpleNamespace

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models import (
    Channel,
    ChannelComment,
    MonetizationOffer,
    OfferClickLog,
    Output,
    ProductionProject,
)
from app.publishers import PUBLISHER_REGISTRY, SUPPORTED_PLATFORMS, get_publisher
from app.services import commerce as commerce_service
from app.services import scheduler


def test_all_five_publishers_registered_and_auth_checks(client, monkeypatch):
    for plat in SUPPORTED_PLATFORMS:
        assert plat in PUBLISHER_REGISTRY
        pub = get_publisher(plat)
        assert pub is not None
        dry = pub.publish(
            SimpleNamespace(id=1, caption_text="Hi", hashtags=["#a"]), {"_dry_run": True}
        )
        if plat == "youtube":
            # YouTube requires _channel in publish() or dry_run via upload_scheduled_video
            assert dry.platform == "youtube"
        else:
            assert dry.success is True
            assert dry.platform == plat

    settings = get_settings()
    monkeypatch.setattr(settings, "meta_access_token", "tok")
    monkeypatch.setattr(settings, "meta_page_id", "pg1")
    monkeypatch.setattr(settings, "instagram_business_id", "ig1")
    monkeypatch.setattr(settings, "tiktok_access_token", "tt1")
    monkeypatch.setattr(settings, "x_bearer_token", "xb1")

    assert get_publisher("facebook").check_auth()[0] is True
    assert get_publisher("instagram").check_auth()[0] is True
    assert get_publisher("tiktok").check_auth()[0] is True
    assert get_publisher("x").check_auth()[0] is True

    resp = client.get("/api/commerce/publishers")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 5
    assert {item["platform"] for item in data} == set(SUPPORTED_PLATFORMS)


def test_offers_crud_redirect_tracking_and_monetization_block(
    client, session, create_channel, monkeypatch
):
    monkeypatch.setattr(get_settings(), "public_base_url", "https://links.orbitreel.com")
    ch_us = create_channel(
        name="US Affiliate",
        market_region="US",
        language="en",
        monetization_mode="affiliate_cta",
    )
    ch_jp = create_channel(
        name="JP Dropship",
        market_region="JP",
        language="ja",
        monetization_mode="dropship_cta",
    )

    # Create offer for US channel
    o1 = client.post(
        "/api/commerce/offers",
        json={
            "channel_id": ch_us["id"],
            "name": "BenQ ScreenBar Halo",
            "network": "amazon",
            "slug": "screenbar-halo",
            "destination_url": "https://example.com/screenbar",
            "cta_text": "Shop on Amazon",
            "market_region": "US",
        },
    )
    assert o1.status_code == 201, o1.text
    d1 = o1.json()
    assert d1["slug"] == "screenbar-halo"
    assert "affiliate" in d1["disclosure_text"].lower()
    assert d1["tracked_url"].endswith("/r/screenbar-halo")

    # JP global offer auto-gets PR disclosure
    o2 = client.post(
        "/api/commerce/offers",
        json={
            "name": "Zen Desk Lamp",
            "network": "dropship",
            "slug": "zen-lamp-jp",
            "destination_url": "https://example.jp/lamp",
            "market_region": "JP",
        },
    )
    assert o2.status_code == 201
    assert "【PR】" in o2.json()["disclosure_text"]

    # Build monetization block for US channel
    ch_us_row = session.get(Channel, ch_us["id"])
    block = commerce_service.build_monetization_block(session, ch_us_row)
    assert "/r/screenbar-halo" in block["description_footer"]
    assert block["description_footer"].index("Disclosure:") < block["description_footer"].index(
        "/r/screenbar-halo"
    )
    assert "Shop on Amazon" in block["pinned_comment"]
    assert len(block["offers_used"]) == 1

    # Build monetization block for JP channel
    ch_jp_row = session.get(Channel, ch_jp["id"])
    jp_block = commerce_service.build_monetization_block(session, ch_jp_row)
    assert "/r/zen-lamp-jp" in jp_block["description_footer"]

    # Click tracking redirect /r/{slug}
    r_resp = client.get(
        "/r/screenbar-halo",
        headers={"referer": "https://youtube.com/", "user-agent": "PytestAgent"},
        follow_redirects=False,
    )
    assert r_resp.status_code == 302
    assert r_resp.headers["location"] == "https://example.com/screenbar"

    session.expire_all()
    offer_row = session.get(MonetizationOffer, d1["id"])
    assert offer_row.click_count == 1
    assert offer_row.last_clicked_at is not None
    logs = session.scalars(
        select(OfferClickLog).where(OfferClickLog.offer_id == offer_row.id)
    ).all()
    assert len(logs) == 1

    # Deactivate offer -> /r/{slug} returns 404
    upd = client.patch(f"/api/commerce/offers/{d1['id']}", json={"active": False})
    assert upd.status_code == 200
    assert client.get("/r/screenbar-halo", follow_redirects=False).status_code == 404

    # List & Delete
    assert len(client.get("/api/commerce/offers").json()) == 2
    assert client.delete(f"/api/commerce/offers/{d1['id']}").status_code == 204
    assert client.delete(f"/api/commerce/offers/{o2.json()['id']}").status_code == 204


def test_export_bundle_and_regenerate_thumbnail_and_maintenance(
    client, session, create_channel, tmp_path, monkeypatch
):
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path / "cache")
    monkeypatch.setattr(get_settings(), "out_dir", tmp_path / "out")
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "cache" / "projects")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "out").mkdir(parents=True, exist_ok=True)
    (tmp_path / "cache").mkdir(parents=True, exist_ok=True)

    ch = create_channel(name="Bundle Ch", market_region="US", language="en")
    mp4_path = tmp_path / "out" / "demo.mp4"
    mp4_path.write_bytes(b"fake-mp4-data")
    jpg_path = tmp_path / "out" / "demo.jpg"
    Image.new("RGB", (640, 360), color=(30, 80, 120)).save(jpg_path, format="JPEG")

    output = Output(
        channel_id=ch["id"],
        path=str(mp4_path),
        thumbnail_path=str(jpg_path),
        caption_text="Demo output",
        hashtags=["#demo"],
        duration_s=15.0,
    )
    session.add(output)
    session.flush()

    proj = ProductionProject(
        channel_id=ch["id"],
        title="Desk Setup Guide",
        aspect_ratio="16:9",
        language="en",
        output_id=output.id,
        social_package={
            "tiktok": {"title": "TT", "caption": "TT cap", "hashtags": ["#tt"], "cta": "Follow"},
            "youtube": {
                "title": "YT",
                "caption": "YT cap",
                "hashtags": ["#yt"],
                "cta": "Subscribe",
                "thumbnail_text": "DESK UPGRADE",
            },
            "pinned_comment": "Shop here: http://127.0.0.1:8000/r/desk",
        },
    )
    session.add(proj)
    session.commit()

    # Export ZIP bundle
    zip_resp = client.post(f"/api/commerce/projects/{proj.id}/export-bundle")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = set(zf.namelist())
        assert "demo.mp4" in names
        assert "demo.jpg" in names
        assert "captions_5_platforms.txt" in names
        txt = zf.read("captions_5_platforms.txt").decode("utf-8")
        assert "YT cap" in txt
        assert "pinned" in txt.lower()

    # Regenerate CTR thumbnail (uses jpg_path since mp4_path is dummy bytes; let's prefer jpg_path)
    mp4_path.unlink()  # remove dummy mp4 so regenerate uses valid jpg_path
    thumb_resp = client.post(
        f"/api/commerce/projects/{proj.id}/regenerate-thumbnail",
        json={"headline": "3 DESK UPGRADES", "badge_text": "US TECH"},
    )
    assert thumb_resp.status_code == 200, thumb_resp.text
    t_data = thumb_resp.json()
    assert t_data["thumbnail_url"].startswith("/media/out/")
    with Image.open(t_data["path"]) as im:
        assert im.size == (1280, 720)

    # Maintenance status & run
    st_resp = client.get("/api/commerce/maintenance/status")
    assert st_resp.status_code == 200
    assert "free_disk_gb" in st_resp.json()

    run_resp = client.post("/api/commerce/maintenance/run")
    assert run_resp.status_code == 200
    assert "backup" in run_resp.json()
    assert "cleanup" in run_resp.json()


def test_scheduler_maintenance_and_comments_jobs(engine, session, monkeypatch):
    ch = Channel(
        name="Auto Comments Ch",
        slug="auto-comments-ch",
        language="en",
        niche="tech",
        oauth_connected=True,
        active=True,
    )
    session.add(ch)
    session.flush()
    cmt = ChannelComment(
        channel_id=ch.id,
        remote_video_id="v1",
        video_title="Desk Tour",
        remote_comment_id="c_auto_1",
        author_name="Viewer",
        text="Nice monitor!",
        ai_suggested_reply="",
        reply_status="new",
    )
    session.add(cmt)
    session.commit()

    maint_called = []
    monkeypatch.setattr(
        "app.services.maintenance.run_daily_maintenance",
        lambda: maint_called.append(True) or {"ok": True},
    )
    scheduler._run_daily_maintenance_job()
    assert maint_called == [True]

    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr("app.publishers.youtube.sync_channel_comments", lambda *_a, **_kw: [])
    monkeypatch.setattr(
        "app.ai.scripter.generate_comment_reply",
        lambda **_kw: "Thank you so much!",
    )
    scheduler._run_youtube_comments_sync_job()

    session.expire_all()
    updated = session.get(ChannelComment, cmt.id)
    assert updated.ai_suggested_reply == "Thank you so much!"
