"""Fail-before -> pass-after test suite for the standalone Content Hunter Brain."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from hunter.cli import main as cli_main  # noqa: E402
from hunter.curiosity import generate_5w1h_angle  # noqa: E402
from hunter.schema import ContentBrief, FeedbackRecord, RawSignal, compute_fingerprint  # noqa: E402
from hunter.scorer import (  # noqa: E402
    DEFAULT_CLICHE_TERMS,
    JUICY_ASMR_TEMPLATES,
    build_brief,
    check_brand_safety,
    compute_cliche_penalty,
    list_available_explainer_styles,
    route_signal,
    score_signal,
)
from hunter.sources import (  # noqa: E402
    CuratedSocialDropAdapter,
    RedditJsonAdapter,
    TrendsAndScienceAdapter,
    YouTubeOutlierAdapter,
)
from hunter.store import BriefStore  # noqa: E402

STYLES_DIR = Path(__file__).resolve().parents[2] / "engines" / "explainer-video" / "styles"


def test_youtube_adapter_returns_empty_without_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    adapter = YouTubeOutlierAdapter(api_key=None)
    assert adapter.fetch(market="US", limit=10) == []


def test_youtube_adapter_filters_outlier_ratio() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "youtube/v3/search" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": {"videoId": "vid_outlier"},
                            "snippet": {
                                "title": "Satisfying Shrinking Ring Escape Simulation",
                                "channelId": "ch_1",
                                "channelTitle": "SmallSim",
                                "publishedAt": "2026-12-30T10:00:00Z",
                            },
                        },
                        {
                            "id": {"videoId": "vid_normal"},
                            "snippet": {
                                "title": "Normal Vlog",
                                "channelId": "ch_2",
                                "channelTitle": "BigChannel",
                                "publishedAt": "2026-12-30T10:00:00Z",
                            },
                        },
                    ]
                },
            )
        if "youtube/v3/videos" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"id": "vid_outlier", "statistics": {"viewCount": "50000"}},
                        {"id": "vid_normal", "statistics": {"viewCount": "10000"}},
                    ]
                },
            )
        if "youtube/v3/channels" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"id": "ch_1", "statistics": {"subscriberCount": "400"}},
                        {"id": "ch_2", "statistics": {"subscriberCount": "50000"}},
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = YouTubeOutlierAdapter(api_key="test-key", client=client)
    signals = adapter.fetch(market="US", limit=10)
    assert len(signals) == 1
    assert signals[0].signal_id == "yt:vid_outlier"
    assert signals[0].outlier_ratio == pytest.approx(50.0)


def test_reddit_json_adapter_parses_subreddits() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "children": [
                        {
                            "data": {
                                "id": "abc123",
                                "title": "Growing ball confinement physics simulation",
                                "permalink": "/r/Simulated/comments/abc123/test/",
                                "score": 4200,
                                "num_comments": 180,
                                "author": "sim_dev",
                                "selftext": "Made with rigid body physics.",
                                "created_utc": 1735600000,
                            }
                        }
                    ]
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = RedditJsonAdapter(subreddits=("Simulated",), client=client)
    signals = adapter.fetch(market="US", limit=5)
    assert len(signals) == 1
    assert signals[0].source == "reddit:r/Simulated"
    assert signals[0].upvotes == 4200


def test_trends_and_science_adapter_parses_rss_and_hn() -> None:
    trends_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Quantum Computing Breakthrough</title>
        <link>https://trends.google.com/example</link>
        <description>Major milestone in quantum error correction</description>
      </item>
    </channel></rss>"""

    science_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Inside a Black Hole Event Horizon</title>
        <link>https://en.wikipedia.org/wiki/Black_hole</link>
        <description>Relativistic physics visualization</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "trends.google.com" in url:
            return httpx.Response(200, text=trends_rss)
        if "topstories.json" in url:
            return httpx.Response(200, json=[101])
        if "item/101.json" in url:
            return httpx.Response(
                200,
                json={
                    "id": 101,
                    "title": "How an LLM Transformer Works Visually",
                    "url": "https://news.ycombinator.com/item?id=101",
                    "score": 850,
                    "descendants": 120,
                    "by": "researcher",
                },
            )
        return httpx.Response(200, text=science_rss)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = TrendsAndScienceAdapter(client=client, hn_limit=1)
    signals = adapter.fetch(market="US", limit=10)
    sources = {s.source for s in signals}
    assert "google_trends" in sources
    assert "hacker_news" in sources
    assert "science_rss" in sources


def test_curated_social_drop_adapter_ingests_cleanly() -> None:
    adapter = CuratedSocialDropAdapter()
    sig = adapter.ingest_drop(
        url="https://x.com/creator/status/123456789",
        notes="Melodic polygon bounce loop with escalating tempo",
        market="JP",
    )
    assert sig.source == "curated_social_drop"
    assert sig.market == "JP"
    assert "x" in sig.tags
    assert "polygon" in sig.summary.lower()


def test_brand_safety_fail_closed_rejects_unsafe_topics() -> None:
    unsafe_signals = [
        RawSignal(signal_id="1", source="reddit", title="Presidential election debate chaos"),
        RawSignal(signal_id="2", source="reddit", title="Graphic gore crash footage"),
        RawSignal(signal_id="3", source="reddit", title="Miracle cure for cancer doctors hate"),
        RawSignal(signal_id="4", source="reddit", title="Nintendo Mario movie full leak"),
    ]
    for sig in unsafe_signals:
        is_safe, score, reasons = check_brand_safety(sig)
        assert not is_safe
        assert score == 0.0
        assert reasons
        breakdown, _ = score_signal(sig)
        assert breakdown.brand_safety == 0.0
        assert breakdown.total == 0.0
        assert build_brief(sig, styles_dir=STYLES_DIR) is None


def test_five_axis_scoring_and_smart_routing() -> None:
    asmr_sig = RawSignal(
        signal_id="asmr-1",
        source="reddit:r/Simulated",
        title="Shrinking ring escape physics simulation with glass shatter",
        summary="Ball bounces faster as the ring shrinks until it shatters",
        upvotes=5000,
        outlier_ratio=8.0,
    )
    breakdown, reasons = score_signal(asmr_sig)
    assert reasons == []
    assert breakdown.brand_safety > 80.0
    assert breakdown.total >= 60.0
    engine, template_id = route_signal(asmr_sig, styles_dir=STYLES_DIR)
    assert engine == "juicy_asmr"
    assert template_id in JUICY_ASMR_TEMPLATES

    explainer_sig = RawSignal(
        signal_id="exp-1",
        source="hacker_news",
        title="Inside a Black Hole: Relativistic Lensing Explained in 3D",
        summary="Astrophysics explainer comparing event horizon geometry",
        upvotes=1200,
    )
    engine2, template_id2 = route_signal(explainer_sig, styles_dir=STYLES_DIR)
    assert engine2 == "explainer_3d"
    assert template_id2 in list_available_explainer_styles(STYLES_DIR)


def test_content_brief_json_roundtrip() -> None:
    sig = RawSignal(
        signal_id="rt-1",
        source="curated_social_drop",
        title="Gravity shatter cascade crystal lattice",
        summary="High-energy crystal lattice collapse simulation",
        upvotes=1500,
    )
    brief = build_brief(sig, min_score=40.0, styles_dir=STYLES_DIR)
    assert brief is not None
    raw_json = brief.model_dump_json()
    restored = ContentBrief.model_validate_json(raw_json)
    assert restored.version == "1.0"
    assert restored.brief_id == brief.brief_id
    assert restored.fingerprint == brief.fingerprint
    assert restored.score.total == pytest.approx(brief.score.total)


def test_60_day_dedup_store(tmp_path: Path) -> None:
    db_path = tmp_path / "hunter.db"
    store = BriefStore(db_path=db_path, dedup_days=60)
    now = datetime(2027, 1, 1, tzinfo=UTC)
    old_time = now - timedelta(days=61)

    sig = RawSignal(
        signal_id="dup-1",
        source="reddit",
        title="Melodic polygon bounce loop",
        upvotes=2000,
    )
    brief = build_brief(sig, min_score=40.0, styles_dir=STYLES_DIR)
    assert brief is not None
    old_brief = brief.model_copy(update={"created_at": old_time})
    store.record_brief(old_brief)

    # Older than 60 days should NOT block
    assert not store.is_duplicate(brief.fingerprint, now=now)

    # Recording a fresh brief SHOULD block within 60 days
    fresh_brief = brief.model_copy(update={"brief_id": "brief_fresh", "created_at": now})
    store.record_brief(fresh_brief)
    assert store.is_duplicate(brief.fingerprint, now=now)
    recent = store.list_recent(days=60, now=now)
    assert any(b.brief_id == "brief_fresh" for b in recent)
    assert compute_fingerprint(
        "Melodic polygon bounce loop", "juicy_asmr", "melodic_polygon_bounce"
    )


def test_cli_ingest_and_propose(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = tmp_path / "cli_hunter.db"

    rc1 = cli_main(
        [
            "ingest",
            "--url",
            "https://www.instagram.com/reel/XYZ999/",
            "--notes",
            "Shrinking ring escape ASMR loop with escalating chimes",
            "--market",
            "US",
            "--db",
            str(db_path),
        ]
    )
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["status"] == "recorded"
    assert out1["brief"]["target_engine"] == "juicy_asmr"

    # Second ingest of same content should be deduplicated
    rc2 = cli_main(
        [
            "ingest",
            "--url",
            "https://www.instagram.com/reel/XYZ999/",
            "--notes",
            "Shrinking ring escape ASMR loop with escalating chimes",
            "--market",
            "US",
            "--db",
            str(db_path),
        ]
    )
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["status"] == "duplicate"

    # Propose should list the recorded brief
    rc3 = cli_main(["propose", "--db", str(db_path), "--market", "US", "--limit", "5"])
    assert rc3 == 0
    out3 = json.loads(capsys.readouterr().out)
    assert len(out3["briefs"]) == 1
    assert out3["briefs"][0]["brief_id"] == out1["brief"]["brief_id"]


def test_cliche_penalty_demotes_black_hole_below_weird_5w1h_topic() -> None:
    assert "black hole" in DEFAULT_CLICHE_TERMS
    assert "nested_ring_multiply_escape" in JUICY_ASMR_TEMPLATES
    assert "dueling_balls_overdrive" in JUICY_ASMR_TEMPLATES

    cliche_sig = RawSignal(
        signal_id="cliche-bh",
        source="hacker_news",
        title="Inside a Black Hole Event Horizon",
        summary="A black hole astrophysics overview",
        upvotes=1200,
    )
    weird_sig = RawSignal(
        signal_id="weird-1",
        source="reddit:r/todayilearned",
        title="Why do wombats poop cubes? The weird physics of their intestines",
        summary="How elastic cartilage shapes cube-like geometry inside a living animal",
        upvotes=1200,
    )

    penalty_bh, matched_bh = compute_cliche_penalty(cliche_sig)
    assert penalty_bh > 0.0
    assert "black hole" in matched_bh

    penalty_weird, matched_weird = compute_cliche_penalty(weird_sig)
    assert penalty_weird == 0.0
    assert matched_weird == []

    score_bh, _ = score_signal(cliche_sig)
    score_weird, _ = score_signal(weird_sig)
    assert score_weird.total > score_bh.total


def test_generate_5w1h_angle_offline_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sig = RawSignal(
        signal_id="cur-1",
        source="reddit:r/explainlikeimfive",
        title="Why does glass shatter faster than sound travels?",
        summary="Crack propagation speed in tempered glass exceeds acoustic waves in air",
        tags=["physics", "curiosity"],
    )
    angle = generate_5w1h_angle(sig, use_llm=True)
    assert angle["curiosity_question"].endswith("?")
    assert angle["angle_type"] in {"why", "where", "how", "what_if", "weird_fact"}
    assert angle["hook_concept"]
    assert angle["escalation_arc"]
    assert angle["climax_payoff"]

    beats = angle["script_beats"]
    assert len(beats) == 4
    assert [b["id"] for b in beats] == ["hook", "mystery", "twist", "payoff"]
    for beat in beats:
        assert beat["title"]
        assert beat["narration"]
        assert beat["visual"]
        assert beat["duration_s"] > 0

    brief = build_brief(sig, min_score=30.0, styles_dir=STYLES_DIR, use_llm=False)
    assert brief is not None
    assert brief.curiosity_question == angle["curiosity_question"]
    assert brief.angle_type == angle["angle_type"]
    assert len(brief.script_beats) == 4
    assert brief.cliche_penalty == 0.0


def test_feedback_store_and_self_learning_adjustments(tmp_path: Path) -> None:
    db_path = tmp_path / "feedback.db"
    store = BriefStore(db_path=db_path)

    store.record_feedback(
        FeedbackRecord(
            brief_id="brief_1",
            decision="approved",
            reason="Great weird biology hook",
            tags=["biology", "deepsea"],
        )
    )
    store.record_feedback(
        FeedbackRecord(
            brief_id="brief_2",
            decision="rejected",
            reason="Too cliche and overdone topic",
            tags=["quantum_hype"],
        )
    )
    store.record_feedback(
        FeedbackRecord(
            brief_id="brief_3",
            decision="rejected",
            reason="Chủ đề quá loãng",
            tags=["crypto_bro"],
        )
    )

    history = store.list_feedback(limit=10)
    assert len(history) == 3

    adjustments = store.get_topic_adjustments()
    deltas = adjustments["topic_deltas"]
    extra_cliches = adjustments["extra_cliches"]

    assert deltas["biology"] > 0.0
    assert deltas["biology"] <= 12.0
    assert deltas["quantum_hype"] < 0.0
    assert deltas["quantum_hype"] >= -25.0
    assert "quantum_hype" in extra_cliches
    assert "crypto_bro" in extra_cliches

    boosted_sig = RawSignal(
        signal_id="fb-sig-1",
        source="reddit:r/askscience",
        title="How deepsea biology survives crushing pressure",
        tags=["biology", "deepsea"],
        upvotes=1000,
    )
    base_score, _ = score_signal(boosted_sig)
    adjusted_score, _ = score_signal(
        boosted_sig,
        topic_deltas=deltas,
        extra_cliches=extra_cliches,
    )
    assert adjusted_score.total > base_score.total

    penalized_sig = RawSignal(
        signal_id="fb-sig-2",
        source="hacker_news",
        title="Why quantum_hype is everywhere",
        tags=["quantum_hype"],
        upvotes=1000,
    )
    penalized_base, _ = score_signal(penalized_sig)
    penalized_adj, _ = score_signal(
        penalized_sig,
        topic_deltas=deltas,
        extra_cliches=extra_cliches,
    )
    assert penalized_adj.total < penalized_base.total


def test_cli_feedback_roundtrip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = tmp_path / "cli_feedback.db"
    rc = cli_main(
        [
            "feedback",
            "--brief-id",
            "brief_abc123",
            "--decision",
            "rejected",
            "--reason",
            "Too cliche",
            "--tags",
            "mars,colonization",
            "--db",
            str(db_path),
        ]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "recorded"
    assert out["feedback"]["brief_id"] == "brief_abc123"
    assert out["feedback"]["decision"] == "rejected"
    assert out["feedback"]["tags"] == ["mars", "colonization"]
    assert "mars" in out["adjustments"]["extra_cliches"]
