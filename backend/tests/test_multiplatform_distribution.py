"""Tests for multiplatform content packager, social adapters, commerce, & distribution API."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

from app.core.config import get_settings
from app.models import MonetizationOffer, PublishRecord
from app.publishers.social_adapters import (
    MetaFacebookPublisher,
    MetaInstagramPublisher,
    XPublisher,
)
from app.services import commerce as commerce_service
from app.services.content_packager import generate_multiplatform_package


def test_content_packager_smart_routing_fallback_and_commerce(monkeypatch):
    # Force deterministic fallback by clearing API keys
    monkeypatch.setattr("app.services.content_packager.collect_api_keys", lambda: [])

    asmr_pkg = generate_multiplatform_package(
        title="Midnight Rain on Ceramic Roof — Deep Sleep ASMR",
        content_kind="asmr",
        script_or_summary=(
            "Soft rain droplets tapping on ceramic tiles with warm fireplace crackle."
        ),
        language="en-US",
    )
    assert asmr_pkg["content_kind"] == "asmr"
    assert asmr_pkg["recommended_platforms"] == ["youtube", "facebook_reels", "instagram_reels"]
    assert len(asmr_pkg["youtube"]["title"]) <= 100
    assert len(asmr_pkg["x"]["hook_tweet"]) <= 240
    blog_words = len(asmr_pkg["facebook_blog"]["body"].split())
    assert 0 < blog_words <= 300
    assert "close-mic textures" not in asmr_pkg["facebook_blog"]["body"]
    assert "Full-length uninterrupted session" not in asmr_pkg["x"]["first_reply"]

    offer_block = {
        "yt_pinned": "Shop the mic: https://example.com/mic",
        "fb_pinned": "Grab the mic: https://example.com/mic",
        "x_first_reply": "Gear used: https://example.com/mic",
        "ig_bio_cta": "Link in bio for gear",
    }
    film_pkg = generate_multiplatform_package(
        title="The Clockwork Lighthouse Keeper — 3D Animated Short",
        content_kind="3d_film",
        script_or_summary="A lone automaton keeps an ocean lighthouse running across centuries.",
        language="en-US",
        include_commerce=True,
        offer_block=offer_block,
    )
    assert film_pkg["content_kind"] == "3d_film"
    assert film_pkg["recommended_platforms"] == ["youtube", "facebook_blog", "x"]
    assert len(film_pkg["youtube"]["title"]) <= 100
    assert len(film_pkg["x"]["hook_tweet"]) <= 240
    film_blog_words = len(film_pkg["facebook_blog"]["body"].split())
    assert 0 < film_blog_words <= 300
    assert "Full 4K version + breakdown" not in film_pkg["x"]["first_reply"]
    assert "https://example.com/mic" in film_pkg["youtube"]["description"]
    assert "https://example.com/mic" in film_pkg["facebook_reels"]["caption"]
    assert "https://example.com/mic" in film_pkg["x"]["first_reply"]
    assert "Link in bio for gear" in film_pkg["instagram_reels"]["caption"]


def test_social_adapters_feature_flag_graph_api_and_x_clip(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)

    video_file = tmp_path / "sample.mp4"
    video_file.write_bytes(b"fake-video")
    output = SimpleNamespace(id=42, path=str(video_file), caption_text="Demo", hashtags=["#demo"])

    # 1. Feature flag disabled blocks live publish, but dry_run still works
    monkeypatch.setattr(get_settings(), "social_publish_enabled", False)
    x_pub = XPublisher()
    dry_res = x_pub.publish(output, {"x": {"title": "X Clip"}}, dry_run=True)
    assert dry_res.success is True

    disabled_res = x_pub.publish(output, {"x": {"title": "X Clip"}}, dry_run=False)
    assert disabled_res.success is False
    assert "disabled by feature flag" in (disabled_res.error or "").lower()

    # With feature flag enabled & auth configured, base _publish_graph_api returns NotImplemented
    monkeypatch.setattr(get_settings(), "social_publish_enabled", True)
    monkeypatch.setattr(get_settings(), "x_bearer_token", "x-tok")
    x_not_impl = x_pub.publish(output, {"x": {"title": "X Clip"}}, dry_run=False)
    assert x_not_impl.success is False
    assert x_not_impl.error == "NotImplemented"

    # 2. prepare_x_clip: <= 59.5s should not invoke ffmpeg
    calls: list[list[str]] = []

    def fake_run_short(cmd, **_kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="45.0\n", stderr="")

    monkeypatch.setattr("app.publishers.social_adapters.subprocess.run", fake_run_short)
    out_clip = tmp_path / "trimmed.mp4"
    res_short = XPublisher.prepare_x_clip(video_file, out_clip, max_seconds=59.5)
    assert res_short == video_file
    assert len(calls) == 1  # only ffprobe

    # > 59.5s should invoke ffmpeg
    calls.clear()

    def fake_run_long(cmd, **_kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            return subprocess.CompletedProcess(cmd, 0, stdout="92.3\n", stderr="")
        out_clip.write_bytes(b"trimmed")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("app.publishers.social_adapters.subprocess.run", fake_run_long)
    res_long = XPublisher.prepare_x_clip(video_file, out_clip, max_seconds=59.5)
    assert res_long == out_clip
    assert len(calls) == 2

    # 3. Meta Graph API v21.0 real httpx calls (mocked transport)
    monkeypatch.setattr(get_settings(), "meta_access_token", "meta-tok")
    monkeypatch.setattr(get_settings(), "meta_page_id", "page-123")
    monkeypatch.setattr(get_settings(), "instagram_business_id", "ig-456")

    posted_urls: list[str] = []
    polled_urls: list[str] = []
    ig_status = {"value": "FINISHED"}

    class FakeResp:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_post(self, url, **_kwargs):
        posted_urls.append(url)
        if url.endswith("/media"):
            return FakeResp({"id": "creation_99"})
        if url.endswith("/media_publish"):
            return FakeResp({"id": "ig_media_77"})
        return FakeResp({"id": "fb_post_55"})

    def fake_get(self, url, **_kwargs):
        polled_urls.append(url)
        return FakeResp({"status_code": ig_status["value"]})

    monkeypatch.setattr("app.publishers.social_adapters.httpx.Client.post", fake_post)
    monkeypatch.setattr("app.publishers.social_adapters.httpx.Client.get", fake_get)

    fb_res = MetaFacebookPublisher().publish(
        output,
        {"facebook": {"title": "FB Reel", "caption": "Hello FB", "hashtags": ["#fb"]}},
        dry_run=False,
        mode="graph_api",
    )
    assert fb_res.success is True
    assert fb_res.post_id == "fb_post_55"
    assert any("graph.facebook.com/v21.0/page-123/video_reels" in u for u in posted_urls)

    ig_res = MetaInstagramPublisher().publish(
        output,
        {
            "instagram": {
                "title": "IG Reel",
                "caption": "Hello IG",
                "hashtags": ["#ig"],
                "video_url": "https://cdn.example.com/reel.mp4",
            }
        },
        dry_run=False,
        mode="graph_api",
    )
    assert ig_res.success is True
    assert ig_res.post_id == "ig_media_77"
    assert any("graph.facebook.com/v21.0/ig-456/media" in u for u in posted_urls)
    assert any("graph.facebook.com/v21.0/creation_99" in u for u in polled_urls)
    assert any("graph.facebook.com/v21.0/ig-456/media_publish" in u for u in posted_urls)

    # IG container ERROR status fails cleanly without calling media_publish
    ig_status["value"] = "ERROR"
    posted_urls.clear()
    ig_err = MetaInstagramPublisher().publish(
        output,
        {"instagram": {"caption": "Fail IG", "video_url": "https://cdn.example.com/reel.mp4"}},
        dry_run=False,
    )
    assert ig_err.success is False
    assert "ERROR" in (ig_err.error or "")
    assert not any(u.endswith("/media_publish") for u in posted_urls)


def test_commerce_settings_and_local_vs_public_url(session, create_channel, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)

    assert commerce_service.get_monetization_settings() == {"monetization_auto_inject": False}
    updated = commerce_service.set_monetization_auto_inject(True)
    assert updated == {"monetization_auto_inject": True}
    assert commerce_service.get_monetization_settings() == {"monetization_auto_inject": True}

    ch = create_channel(
        name="Commerce Test Ch",
        market_region="US",
        language="en",
        monetization_mode="affiliate_cta",
    )
    offer = MonetizationOffer(
        channel_id=ch["id"],
        name="Studio Mic",
        network="amazon",
        slug="studio-mic",
        destination_url="https://amazon.com/dp/B000TEST",
        cta_text="Get the Studio Mic",
        market_region="US",
        active=True,
    )
    session.add(offer)
    session.commit()

    from app.models import Channel

    ch_row = session.get(Channel, ch["id"])

    # Localhost -> destination_url directly
    monkeypatch.setattr(get_settings(), "public_base_url", "http://127.0.0.1:8000")
    local_block = commerce_service.build_monetization_block(session, ch_row)
    assert "https://amazon.com/dp/B000TEST" in local_block["description_footer"]
    assert "/r/studio-mic" not in local_block["description_footer"]
    assert local_block["auto_inject_enabled"] is True
    assert local_block["yt_pinned"]
    assert local_block["fb_pinned"]
    assert local_block["x_first_reply"]
    assert local_block["ig_bio_cta"]

    # Public domain -> /r/{slug}
    monkeypatch.setattr(get_settings(), "public_base_url", "https://links.orbitreel.com")
    public_block = commerce_service.build_monetization_block(session, ch_row)
    assert "https://links.orbitreel.com/r/studio-mic" in public_block["description_footer"]


def test_distribution_api_endpoints(client, session, create_channel, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.services.content_packager.collect_api_keys", lambda: [])

    # Commerce settings GET & PATCH
    s_get = client.get("/api/distribution/commerce-settings")
    assert s_get.status_code == 200
    assert s_get.json() == {"monetization_auto_inject": False}

    s_patch = client.patch(
        "/api/distribution/commerce-settings",
        json={"monetization_auto_inject": True},
    )
    assert s_patch.status_code == 200
    assert s_patch.json() == {"monetization_auto_inject": True}

    ch = create_channel(
        name="Dist Ch",
        market_region="US",
        language="en",
        monetization_mode="affiliate_cta",
    )
    session.add(
        MonetizationOffer(
            channel_id=ch["id"],
            name="Desk Lamp",
            network="amazon",
            slug="desk-lamp",
            destination_url="https://example.com/lamp",
            cta_text="Buy Desk Lamp",
            market_region="US",
            active=True,
            click_count=7,
        )
    )
    session.commit()

    # Disabled feature flag -> 403 on stage_queue=True and /mark-published
    monkeypatch.setattr(get_settings(), "social_publish_enabled", False)
    disabled_pkg = client.post(
        "/api/distribution/package",
        json={
            "title": "Disabled Stage",
            "content_kind": "3d_film",
            "channel_id": ch["id"],
            "stage_queue": True,
        },
    )
    assert disabled_pkg.status_code == 403

    disabled_mark = client.post(
        "/api/distribution/mark-published",
        json={"id": "x_20261229T120000Z_1"},
    )
    assert disabled_mark.status_code == 403

    # Auth check when api_auth_token is configured
    monkeypatch.setattr(get_settings(), "social_publish_enabled", True)
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret-token")
    unauth_resp = client.post(
        "/api/distribution/package",
        json={"title": "Unauth", "content_kind": "3d_film", "channel_id": ch["id"]},
    )
    assert unauth_resp.status_code == 401
    monkeypatch.setattr(get_settings(), "api_auth_token", "test-api-key")

    pkg_resp = client.post(
        "/api/distribution/package",
        json={
            "title": "Rainy Neon Cafe — 3D Short",
            "content_kind": "3d_film",
            "script_or_summary": "A quiet robot barista brews coffee at 3AM.",
            "language": "en-US",
            "channel_id": ch["id"],
            "video_path": "out/rainy_cafe.mp4",
            "stage_queue": True,
        },
    )
    assert pkg_resp.status_code == 200, pkg_resp.text
    pkg_data = pkg_resp.json()
    assert pkg_data["recommended_platforms"] == ["youtube", "facebook_blog", "x"]
    assert pkg_data["staged_manifests"] == []
    assert len(pkg_data["publish_record_ids"]) == 3

    q_resp = client.get("/api/distribution/queue")
    assert q_resp.status_code == 200
    q_data = q_resp.json()
    assert set(q_data["platform_counts"].keys()) == {"youtube", "facebook", "instagram", "x"}
    assert q_data["offers_summary"] == {"total_offers": 1, "active_offers": 1, "total_clicks": 7}
    assert q_data["monetization_auto_inject"] is True

    bad_mark = client.post(
        "/api/distribution/mark-published",
        json={"id": "../bad-id"},
    )
    assert bad_mark.status_code == 422

    first_rec_id = pkg_data["publish_record_ids"][0]
    mark_resp = client.post(
        "/api/distribution/mark-published",
        json={
            "id": f"x_20261229T120000Z_{first_rec_id}",
            "publish_record_id": first_rec_id,
            "remote_url": "https://x.com/orbitreel/status/12345",
            "screenshot_path": "data/screenshots/x_12345.png",
        },
    )
    assert mark_resp.status_code == 200
    assert mark_resp.json()["status"] == "published"

    # Verify PublishRecord updated
    rec_rows = session.query(PublishRecord).filter(PublishRecord.status == "published").all()
    assert len(rec_rows) == 1
    assert rec_rows[0].remote_url == "https://x.com/orbitreel/status/12345"
