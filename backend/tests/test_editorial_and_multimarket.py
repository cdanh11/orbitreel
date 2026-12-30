"""Tests for Phase 3 OrbitReel: 3-layer editorial gate, clean trends, and multi-market AI."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.orm import Session

from app.ai import (
    GeminiError,
    SceneDraft,
    ScriptComplianceVerdict,
    StoryboardResult,
    TopicEditorialVerdict,
    audit_script_compliance,
    evaluate_smart_auto_gate,
    evaluate_topic_editorial,
    generate_comment_reply,
    generate_localized_storyboard,
    generate_longform_storyboard,
    is_hard_blocked,
)
from app.ai import editorial as editorial_mod
from app.ai import scripter as scripter_mod
from app.models.automation import TrendTopic
from app.services import trends as trends_mod
from tests.test_ai_brain import _sample_social_package


def _make_storyboard(
    title: str = "5 Smart Desk Upgrades for Focused Mornings",
    narrations: tuple[str, ...] = (
        "Here is a simple desk upgrade that saves twenty minutes daily.",
        "Start by clearing visual clutter and adding warm task lighting.",
    ),
) -> StoryboardResult:
    scenes = [
        SceneDraft(
            role="hook" if i == 0 else "insight",
            narration_text=text,
            on_screen_text=text[:30],
            visual_type="stock_video",
            visual_query="minimalist desk setup",
            transition_in="none" if i == 0 else "fade",
            duration_s=6.0,
        )
        for i, text in enumerate(narrations)
    ]
    return StoryboardResult(
        title=title,
        theme="productivity",
        music_mood="chill",
        scenes=scenes,
        social_package=_sample_social_package("Clean"),
    )


@pytest.mark.parametrize(
    "spam_title",
    [
        "xổ số cà mau ngày 14/12",
        "KQXS Vietlott hôm nay",
        "Best online casino betting strategy",
        "Thuốc tiên chữa khỏi ung thư trong 3 ngày",
        "Guaranteed 10x scam crypto rug pull",
        "Phim 18+ xxx leaked",
    ],
)
def test_layer1_hard_blocks_prohibited_topics_without_llm(
    spam_title: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_if_called(**_kw):
        raise AssertionError("Gemini must not be called for deterministic hard-blocked topics")

    monkeypatch.setattr(editorial_mod, "generate_structured", fail_if_called)

    assert is_hard_blocked(spam_title) is True
    verdict = evaluate_topic_editorial(spam_title, summary="spam", region="VN")
    assert verdict.decision == "rejected"
    assert verdict.safety_score == 0
    assert verdict.policy_flags == ["hard_block_prohibited_topic"]


def test_layer1_clean_topic_online_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = TopicEditorialVerdict(
        topic_score=88,
        rpm_score=91,
        safety_score=98,
        policy_flags=[],
        suggested_markets=["US", "JP", "VN"],
        decision="passed",
        reasoning="Chủ đề công nghệ sạch, RPM cao.",
    )
    monkeypatch.setattr(editorial_mod, "generate_structured", lambda **_kw: expected)
    online = evaluate_topic_editorial("AI Workspace Automation Tools", region="US", niche="AI tech")
    assert online.decision == "passed"
    assert online.rpm_score == 91

    monkeypatch.setattr(
        editorial_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    offline = evaluate_topic_editorial(
        "Minimalist morning habits for better focus and productivity",
        summary="Simple daily routines backed by behavioral science.",
        region="US",
        niche="calm productivity",
    )
    assert offline.decision == "needs_review"
    assert offline.safety_score == 0
    assert "ai_audit_unavailable" in offline.policy_flags
    assert set(offline.suggested_markets) == {"US", "JP", "VN"}


def test_layer2_script_compliance_hard_block_repetition_and_clean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Hard block catches prohibited content inside scene narration
    dirty = _make_storyboard(
        title="Mẹo hay mỗi ngày",
        narrations=("Bấm vào đây để cá độ tài xỉu thắng chắc", "Lãi suất 100% mỗi tuần"),
    )
    dirty_verdict = audit_script_compliance(dirty, language="vi", market_region="VN")
    assert dirty_verdict.decision == "rejected"
    assert dirty_verdict.safety_score == 0
    assert "hard_block_prohibited_topic" in dirty_verdict.policy_flags

    # Offline fallback catches repetitive title
    monkeypatch.setattr(
        editorial_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    clean_sb = _make_storyboard()
    dup_verdict = audit_script_compliance(
        clean_sb,
        language="en",
        market_region="US",
        recent_titles=["5 Smart Desk Upgrades for Focused Mornings"],
    )
    assert dup_verdict.decision == "needs_revision"
    assert "repetitive_topic" in dup_verdict.policy_flags

    # Offline check fails closed to needs_review when Gemini is unavailable
    ok_verdict = audit_script_compliance(
        clean_sb,
        language="en",
        market_region="US",
        recent_titles=["Morning Tea Habits in Kyoto"],
    )
    assert ok_verdict.decision == "needs_review"
    assert ok_verdict.safety_score == 0
    assert "ai_audit_unavailable" in ok_verdict.policy_flags


def test_layer3_smart_auto_gate() -> None:
    clean = ScriptComplianceVerdict(
        safety_score=96,
        quality_score=90,
        policy_flags=[],
        decision="passed",
        reasoning="An toàn",
    )
    approved = evaluate_smart_auto_gate({"passed": True, "score": 95}, clean, 90, 90)
    assert approved.decision == "auto_approved"
    assert approved.qa_score == 95
    assert approved.safety_score == 96

    low_qa = evaluate_smart_auto_gate({"passed": True, "score": 82}, clean, 90, 90)
    assert low_qa.decision == "needs_admin_review"
    assert "82/100" in low_qa.reasoning

    flagged = ScriptComplianceVerdict(
        safety_score=95,
        quality_score=70,
        policy_flags=["repetitive_topic"],
        decision="needs_revision",
        reasoning="Trùng lặp",
    )
    needs_review = evaluate_smart_auto_gate({"passed": True, "score": 100}, flagged, 90, 90)
    assert needs_review.decision == "needs_admin_review"
    assert "repetitive_topic" in needs_review.reasoning

    rejected_comp = ScriptComplianceVerdict(
        safety_score=0,
        quality_score=0,
        policy_flags=["hard_block_prohibited_topic"],
        decision="rejected",
        reasoning="Nội dung bị cấm",
    )
    rejected = evaluate_smart_auto_gate({"passed": True, "score": 100}, rejected_comp, 90, 90)
    assert rejected.decision == "rejected"


def test_trends_discover_multimarket_and_blocks_spam(
    monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    assert "https://www.sciencedaily.com/rss/top/technology.xml" in trends_mod.DEFAULT_RSS_FEEDS
    assert "https://www3.nhk.or.jp/rss/news/cat0.xml" in trends_mod.DEFAULT_RSS_FEEDS

    vn_trends = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>xổ số cà mau ngày</title><description>kqxs</description></item>
      <item><title>Xu hướng bàn làm việc tối giản</title><description>Gọn gàng</description></item>
    </channel></rss>"""
    us_trends = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>Smart AI Desk Lamp</title><description>Gadget</description></item>
    </channel></rss>"""
    jp_rss = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>静かな朝の習慣</title><description>暮らし</description></item>
    </channel></rss>"""

    class FakeHttp:
        def __init__(self, **_kw) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a) -> None:
            return None

        def get(self, url: str) -> httpx.Response:
            body = ""
            if "geo=VN" in url:
                body = vn_trends
            elif "geo=US" in url:
                body = us_trends
            elif "nhk.or.jp" in url:
                body = jp_rss
            if body:
                return httpx.Response(200, content=body.encode(), request=httpx.Request("GET", url))
            return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(trends_mod.httpx, "Client", FakeHttp)

    res = trends_mod.discover_and_store_trends(session)
    assert res["blocked_count"] == 1
    assert res["added"] == 3
    stored = session.query(TrendTopic).all()
    stored_titles = {t.title for t in stored}
    assert "xổ số cà mau ngày" not in stored_titles
    assert {
        "Xu hướng bàn làm việc tối giản",
        "Smart AI Desk Lamp",
        "静かな朝の習慣",
    } == stored_titles
    jp_row = next(t for t in stored if t.title == "静かな朝の習慣")
    assert jp_row.region == "JP"


@pytest.mark.parametrize(
    ("region", "lang", "niche"),
    [
        ("US", "en", "AI Gadgets"),
        ("JP", "ja", "Mindful Hacks"),
        ("VN", "vi", "Đời sống & Healing"),
    ],
)
def test_generate_localized_storyboard_offline_and_online(
    region: str, lang: str, niche: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    sb = generate_localized_storyboard(
        master_topic="Digital Minimalism",
        topic_summary="Reducing notification fatigue for better focus.",
        market_region=region,
        language=lang,
        niche=niche,
        duration_s=35,
        monetization_cta="Check pinned guide",
    )
    assert 5 <= len(sb.scenes) <= 6
    assert sb.scenes[0].transition_in == "none"
    assert all(s.visual_query for s in sb.scenes)
    assert "Check pinned guide" in sb.scenes[-1].narration_text
    assert sb.social_package.youtube.cta == "Check pinned guide"

    # Online mocked path preserves CTA and normalizes scenes
    mock_sb = _make_storyboard(title="Mocked Localized")
    monkeypatch.setattr(scripter_mod, "generate_structured", lambda **_kw: mock_sb)
    online = generate_localized_storyboard(
        master_topic="Digital Minimalism",
        market_region=region,
        language=lang,
        duration_s=30,
        monetization_cta="Link in bio",
    )
    assert online.social_package.youtube.cta == "Link in bio"


def test_generate_longform_storyboard_offline_and_online(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    for region, lang in (("US", "en"), ("JP", "ja"), ("VN", "vi")):
        sb, chapters = generate_longform_storyboard(
            topic_title="The Future of Calm Workspaces",
            topic_summary="How lighting, sound, and automation shape deep focus.",
            market_region=region,
            language=lang,
            duration_s=210,
            monetization_cta="Explore the setup kit below",
        )
        assert 12 <= len(sb.scenes) <= 16
        assert len(chapters) == 4
        assert chapters[0]["scene_index"] == 0
        assert 180.0 <= sum(s.duration_s for s in sb.scenes) <= 240.0
        assert sb.scenes[0].transition_in == "none"
        assert all(s.visual_query for s in sb.scenes)
        assert sb.social_package.youtube.caption

    # Online mocked path with 12 scenes
    scenes = [
        SceneDraft(
            role="chapter",
            narration_text=f"Scene {i} detailed narration",
            on_screen_text=f"Point {i}",
            visual_type="stock_video",
            visual_query="calm workspace focus",
            duration_s=15.0,
        )
        for i in range(12)
    ]
    payload = scripter_mod._LongformStoryboardPayload(
        title="Deep Work Systems",
        theme="longform",
        music_mood="cinematic",
        chapters=[
            scripter_mod._ChapterMarker(title="Intro", scene_index=0),
            scripter_mod._ChapterMarker(title="Part 1", scene_index=3),
            scripter_mod._ChapterMarker(title="Part 2", scene_index=6),
            scripter_mod._ChapterMarker(title="Wrap", scene_index=9),
        ],
        scenes=scenes,
        social_package=_sample_social_package("LF"),
    )
    monkeypatch.setattr(scripter_mod, "generate_structured", lambda **_kw: payload)
    sb_on, ch_on = generate_longform_storyboard("Deep Work Systems", duration_s=180)
    assert len(sb_on.scenes) == 12
    assert len(ch_on) == 4
    assert ch_on[0]["scene_index"] == 0


def test_generate_comment_reply_online_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: scripter_mod._CommentReplyPayload(reply="Thanks for watching!"),
    )
    assert generate_comment_reply("Great tips!", video_title="Focus", language="en") == (
        "Thanks for watching!"
    )

    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    ja_reply = generate_comment_reply("どこで買えますか？", video_title="Desk", language="ja")
    en_reply = generate_comment_reply("Loved this breakdown!", video_title="Focus", language="en")
    vi_reply = generate_comment_reply("Link mua ở đâu vậy bạn?", video_title="Đèn", language="vi")
    assert "ありがとうございます" in ja_reply
    assert "Thank you" in en_reply
    assert "Cảm ơn" in vi_reply
