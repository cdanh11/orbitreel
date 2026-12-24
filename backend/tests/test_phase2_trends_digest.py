"""Tests for Phase 2: trend discovery, trend storyboard, and daily digest."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.orm import Session

from app.ai import GeminiError, generate_trend_storyboard
from app.ai import scripter as scripter_mod
from app.models import Channel, ProductionProject
from app.models.automation import (
    AutomationRule,
    DailyDigest,
    ProductQueueItem,
    TrendTopic,
)
from app.services import digest as digest_mod
from app.services import trends as trends_mod

GOOGLE_TRENDS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
  <channel>
    <item>
      <title>Giá vàng hôm nay</title>
      <ht:approx_traffic>200K+</ht:approx_traffic>
      <description>Giá vàng tăng mạnh</description>
      <ht:news_item>
        <ht:news_item_title>Vàng lập đỉnh mới</ht:news_item_title>
        <ht:news_item_url>https://example.com/vang</ht:news_item_url>
      </ht:news_item>
    </item>
    <item>
      <title>World Cup</title>
      <ht:approx_traffic>2M+</ht:approx_traffic>
    </item>
    <item><title>   </title></item>
  </channel>
</rss>"""

RSS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item><title>Khoa học: sao Hỏa</title><link>https://example.com/a</link>
    <description>&lt;p&gt;Mô tả &lt;b&gt;ngắn&lt;/b&gt;&lt;/p&gt;</description></item>
  <item><title>Tin thứ hai</title><link>https://example.com/b</link></item>
</channel></rss>"""

ATOM_XML = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>Atom item</title><link href="https://example.com/atom"/>
    <summary>Atom summary</summary></entry>
</feed>"""


class _FakeClient:
    """httpx.Client stand-in serving canned bodies by URL substring."""

    routes: dict[str, str | Exception] = {}
    posts: list[tuple[str, dict]] = []

    def __init__(self, **_kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def get(self, url: str) -> httpx.Response:
        for needle, body in self.routes.items():
            if needle in url:
                if isinstance(body, Exception):
                    raise body
                return httpx.Response(200, content=body.encode(), request=httpx.Request("GET", url))
        return httpx.Response(404, request=httpx.Request("GET", url))

    def post(self, url: str, json: dict) -> httpx.Response:
        self.posts.append((url, json))
        return httpx.Response(200, json={"ok": True}, request=httpx.Request("POST", url))


@pytest.fixture()
def fake_http(monkeypatch: pytest.MonkeyPatch):
    _FakeClient.routes = {}
    _FakeClient.posts = []
    monkeypatch.setattr(trends_mod.httpx, "Client", _FakeClient)
    monkeypatch.setattr(digest_mod.httpx, "Client", _FakeClient)
    return _FakeClient


def test_fetch_google_trends_rss_parses_items(fake_http) -> None:
    fake_http.routes = {"trends.google.com": GOOGLE_TRENDS_XML}
    items = trends_mod.fetch_google_trends_rss("vn", limit=10)
    assert [i["title"] for i in items] == ["Giá vàng hôm nay", "World Cup"]
    assert items[0]["score"] == 200_000.0
    assert items[0]["summary"] == "Vàng lập đỉnh mới"
    assert items[0]["url"] == "https://example.com/vang"
    assert items[1]["score"] == 2_000_000.0
    assert all(i["region"] == "VN" and i["source"] == "google_trends" for i in items)
    assert len(trends_mod.fetch_google_trends_rss("VN", limit=1)) == 1


def test_fetch_feeds_handle_rss_atom_and_errors(fake_http) -> None:
    fake_http.routes = {
        "rss.example": RSS_XML,
        "atom.example": ATOM_XML,
        "broken.example": "<not-xml",
        "down.example": httpx.ConnectError("down"),
    }
    rss = trends_mod.fetch_rss_feed("https://rss.example/f", category="khoa-hoc", limit=5)
    assert [i["title"] for i in rss] == ["Khoa học: sao Hỏa", "Tin thứ hai"]
    assert rss[0]["summary"] == "Mô tả ngắn"
    assert rss[0]["category"] == "khoa-hoc"

    atom = trends_mod.fetch_rss_feed("https://atom.example/f")
    assert atom[0]["url"] == "https://example.com/atom"
    assert atom[0]["summary"] == "Atom summary"

    assert trends_mod.fetch_rss_feed("https://broken.example/f") == []
    assert trends_mod.fetch_rss_feed("https://down.example/f") == []
    assert trends_mod.fetch_google_trends_rss("VN") == []


def test_discover_and_store_trends_dedupes(fake_http, session: Session) -> None:
    fake_http.routes = {
        "trends.google.com": GOOGLE_TRENDS_XML,
        "rss.example": RSS_XML,
    }
    session.add(TrendTopic(source="rss", title="  WORLD cup ", summary="old"))
    session.commit()

    result = trends_mod.discover_and_store_trends(
        session,
        regions=("VN",),
        include_rss=False,
        custom_feeds={"https://rss.example/feed": "tech"},
    )
    assert result["total_fetched"] == 4
    assert result["added"] == 3
    titles = {t["title"] for t in result["topics"]}
    assert titles == {"Giá vàng hôm nay", "Khoa học: sao Hỏa", "Tin thứ hai"}

    again = trends_mod.discover_and_store_trends(
        session,
        regions=("VN",),
        include_rss=False,
        custom_feeds={"https://rss.example/feed": "tech"},
    )
    assert again["added"] == 0
    assert again["topics"] == []


def test_discover_survives_total_network_failure(fake_http, session: Session) -> None:
    result = trends_mod.discover_and_store_trends(session)
    assert result == {"added": 0, "total_fetched": 0, "topics": []}


def test_trend_storyboard_offline_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    for lang in ("vi", "en"):
        sb = generate_trend_storyboard("Giá vàng hôm nay", "Giá vàng tăng mạnh", language=lang)
        assert 5 <= len(sb.scenes) <= 6
        assert sb.scenes[0].role == "hook"
        assert sb.scenes[-1].role == "cta"
        assert sb.scenes[0].transition_in == "none"
        assert sb.music_mood == "cinematic"
        assert all(s.visual_query for s in sb.scenes)
        assert all(s.visual_type in ("stock_video", "stock_image") for s in sb.scenes)
        assert all(s.sfx_cue in ("whoosh", "pop", "none") for s in sb.scenes)
        assert sb.social_package.tiktok.title and sb.social_package.x.caption


def test_trend_storyboard_normalizes_gemini_output(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai import SceneDraft, StoryboardResult
    from tests.test_ai_brain import _sample_social_package

    raw = StoryboardResult(
        title="T",
        theme="",
        music_mood="upbeat",
        scenes=[
            SceneDraft(
                role="hook",
                narration_text="a",
                visual_type="product_image",
                preferred_input_index=2,
                transition_in="wipeleft",
                sfx_cue="riser",
                duration_s=10,
            ),
            SceneDraft(role="cta", narration_text="b", visual_query="", duration_s=10),
        ],
        social_package=_sample_social_package(),
    )
    monkeypatch.setattr(scripter_mod, "generate_structured", lambda **_kw: raw)
    sb = generate_trend_storyboard("Chủ đề", duration_s=35)
    assert sb.music_mood == "cinematic"
    assert sb.theme == "trend: Chủ đề"
    first, last = sb.scenes
    assert first.visual_type == "stock_video"
    assert first.preferred_input_index is None
    assert first.transition_in == "none"
    assert first.sfx_cue == "none"
    assert last.visual_query


def _make_channel(session: Session) -> Channel:
    channel = Channel(name="Kênh digest", slug="kenh-digest")
    session.add(channel)
    session.commit()
    return channel


def _project(channel: Channel, status: str, content_type: str, **extra) -> ProductionProject:
    return ProductionProject(
        channel_id=channel.id, title=f"{content_type}-{status}", status=status,
        content_type=content_type, **extra,
    )  # fmt: skip


def test_build_daily_digest_counts_and_upserts(session: Session) -> None:
    channel = _make_channel(session)
    session.add_all(
        [
            _project(channel, "awaiting_review", "healing_random", qa_report={"score": 100}),
            _project(channel, "awaiting_review", "product_affiliate"),
            _project(channel, "approved", "trend_video"),
            _project(channel, "failed", "product_affiliate", error="boom"),
            TrendTopic(source="rss", title="t1"),
            TrendTopic(source="rss", title="t2", status="dismissed"),
            ProductQueueItem(channel_id=channel.id, product_name="p1"),
            ProductQueueItem(channel_id=channel.id, product_name="p2", status="done"),
            AutomationRule(name="r1", channel_id=channel.id, kind="healing_random"),
            AutomationRule(name="r2", channel_id=channel.id, kind="inbox_watch", enabled=False),
        ]
    )
    session.commit()

    data = digest_mod.build_daily_digest(session)
    assert data["projects_created_24h"] == 4
    assert data["pending_review_count"] == 2
    assert data["estimated_review_minutes"] == 2
    assert data["approved_today"] == 1
    assert data["failed_24h"] == 1
    assert data["healing_count_24h"] == 1
    assert data["product_count_24h"] == 2
    assert data["trend_count_24h"] == 1
    assert data["new_trends_count"] == 1
    assert data["queued_products_count"] == 1
    assert data["active_rules_count"] == 1
    assert data["recent_failures"][0]["error"] == "boom"
    assert len(data["ready_items"]) == 2
    assert {i["qa_score"] for i in data["ready_items"]} == {100, None}

    session.add(_project(channel, "awaiting_review", "healing_random"))
    session.commit()
    again = digest_mod.build_daily_digest(session, data["digest_date"])
    assert again["pending_review_count"] == 3
    rows = session.query(DailyDigest).all()
    assert len(rows) == 1
    assert rows[0].summary_json["pending_review_count"] == 3


def test_digest_excludes_old_projects(session: Session) -> None:
    channel = _make_channel(session)
    old = _project(channel, "failed", "healing_random")
    session.add(old)
    session.commit()
    old.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=3)
    session.commit()
    data = digest_mod.build_daily_digest(session)
    assert data["projects_created_24h"] == 0
    assert data["failed_24h"] == 0


def test_send_webhook_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        digest_mod,
        "get_settings",
        lambda: SimpleNamespace(telegram_bot_token="", telegram_chat_id="", discord_webhook_url=""),
    )
    result = digest_mod.send_webhook_notification({"digest_date": "2026-01-01"})
    assert result["sent"] is False
    assert result["channels"] == []


def test_send_webhook_telegram_and_discord(
    fake_http, monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    monkeypatch.setattr(
        digest_mod,
        "get_settings",
        lambda: SimpleNamespace(
            telegram_bot_token="TKN",
            telegram_chat_id="42",
            discord_webhook_url="https://discord.example/hook",
        ),
    )
    channel = _make_channel(session)
    session.add(_project(channel, "awaiting_review", "healing_random"))
    session.commit()
    data = digest_mod.build_daily_digest(session)

    result = digest_mod.send_webhook_notification(data, session=session)
    assert result["sent"] is True
    assert result["channels"] == ["telegram", "discord"]
    urls = [u for u, _ in fake_http.posts]
    assert urls == ["https://api.telegram.org/botTKN/sendMessage", "https://discord.example/hook"]
    assert fake_http.posts[0][1]["chat_id"] == "42"
    assert "Chờ duyệt: 1" in fake_http.posts[0][1]["text"]
    row = session.query(DailyDigest).one()
    assert row.notified_at is not None


def test_send_webhook_failure_hides_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    class Failing(_FakeClient):
        def post(self, url: str, json: dict) -> httpx.Response:
            return httpx.Response(500, request=httpx.Request("POST", url))

    monkeypatch.setattr(digest_mod.httpx, "Client", Failing)
    monkeypatch.setattr(
        digest_mod,
        "get_settings",
        lambda: SimpleNamespace(
            telegram_bot_token="SECRET", telegram_chat_id="1", discord_webhook_url=""
        ),
    )
    result = digest_mod.send_webhook_notification({"digest_date": "2026-01-01"})
    assert result["sent"] is False
    assert "SECRET" not in result["detail"]
