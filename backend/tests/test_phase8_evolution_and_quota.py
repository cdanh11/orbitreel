"""Phase 8 tests: YouTube Shorts quota optimizer, Evolution Engine, and Windows autostart."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models.content import Channel
from app.models.mcn import ChannelMetricSnapshot
from app.models.storybook import StorybookEntry, StoryEngineStyle, StoryStatus
from app.publishers import youtube as yt_pub
from app.services.evolution import evolve_storybook_cycle


def _make_mock_youtube_service(video_id: str = "yt_vid_123") -> MagicMock:
    svc = MagicMock()
    insert_req = MagicMock()
    insert_req.next_chunk.return_value = (None, {"id": video_id, "snippet": {"title": "Test"}})
    svc.videos.return_value.insert.return_value = insert_req
    svc.thumbnails.return_value.set.return_value.execute.return_value = {"items": []}
    return svc


def test_youtube_upload_skips_thumbnail_for_short(monkeypatch, tmp_path: Path):
    video_file = tmp_path / "short.mp4"
    video_file.write_bytes(b"fake-mp4-bytes")
    thumb_file = tmp_path / "short.jpg"
    thumb_file.write_bytes(b"fake-jpg-bytes")

    mock_svc = _make_mock_youtube_service("short_123")
    monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
    monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: mock_svc)

    channel = Channel(id=1, name="US Shorts", language="en")
    output = SimpleNamespace(
        id=10,
        path=str(video_file),
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        duration_s=45.0,
    )

    res = yt_pub.upload_scheduled_video(
        channel=channel,
        output=output,
        title="Tiny Arms T-Rex",
        description="Facts",
        tags=["science", "shorts"],
        scheduled_publish_at=None,
        thumbnail_path=thumb_file,
        dry_run=False,
    )

    assert res.success is True
    assert res.post_id == "short_123"
    assert res.raw["is_short"] is True
    assert res.raw["thumbnail_skipped_for_short"] is True
    mock_svc.thumbnails.return_value.set.assert_not_called()


def test_youtube_upload_sets_thumbnail_for_long_16_9(monkeypatch, tmp_path: Path):
    video_file = tmp_path / "long.mp4"
    video_file.write_bytes(b"fake-mp4-bytes")
    thumb_file = tmp_path / "long.jpg"
    thumb_file.write_bytes(b"fake-jpg-bytes")

    mock_svc = _make_mock_youtube_service("long_456")
    monkeypatch.setattr(yt_pub, "_load_credentials", lambda _cid: object())
    monkeypatch.setattr(yt_pub, "build", lambda *_a, **_kw: mock_svc)

    channel = Channel(id=2, name="US Explainer", language="en")
    output = SimpleNamespace(
        id=11,
        path=str(video_file),
        aspect_ratio="16:9",
        width=1920,
        height=1080,
        duration_s=180.0,
    )

    res = yt_pub.upload_scheduled_video(
        channel=channel,
        output=output,
        title="How GPS Works",
        description="Deep dive",
        tags=["gps"],
        scheduled_publish_at=None,
        thumbnail_path=thumb_file,
        dry_run=False,
    )

    assert res.success is True
    assert res.post_id == "long_456"
    assert res.raw["is_short"] is False
    assert res.raw["thumbnail_skipped_for_short"] is False
    mock_svc.thumbnails.return_value.set.assert_called_once()


def test_evolution_engine_classifies_and_endpoints_work(client, session, monkeypatch):
    # Force deterministic offline copy so test never hits live Gemini API
    monkeypatch.setattr(
        "app.services.evolution.get_settings",
        lambda: SimpleNamespace(gemini_api_key=""),
    )
    monkeypatch.setattr(
        "app.services.storybook.discover_storybook_ideas",
        lambda s, language="vi", engine_style="sketchbook_2d", count=1, channel_id=None: [
            _create_replaced_entry(s, language, engine_style, channel_id)
        ],
    )

    top_story = StorybookEntry(
        title="Top Rated Dinosaur Mystery",
        premise="Why T-Rex had tiny arms.",
        category="science",
        language="en",
        aspect_ratio="9:16",
        duration_s=60,
        engine_style=StoryEngineStyle.SKETCHBOOK_2D.value,
        status=StoryStatus.DONE.value,
        last_score=9.1,
        notes_json={"sketch_preset": "colored_pencil"},
    )
    mid_story = StorybookEntry(
        title="Mid Rated Ocean Optics",
        premise="Why the ocean looks blue.",
        category="science",
        language="en",
        aspect_ratio="9:16",
        duration_s=75,
        engine_style=StoryEngineStyle.SKETCHBOOK_2D.value,
        status=StoryStatus.DONE.value,
        last_score=8.0,
        notes_json={"sketch_preset": "colored_pencil"},
    )
    low_story = StorybookEntry(
        title="Low Rated Draft Topic",
        premise="Needs replacement.",
        category="knowledge",
        language="vi",
        aspect_ratio="9:16",
        duration_s=45,
        engine_style=StoryEngineStyle.SKETCHBOOK_2D.value,
        status=StoryStatus.DONE.value,
        last_score=6.2,
        notes_json={},
    )
    ch = Channel(name="US Active", slug="us-active", language="en", active=True)
    session.add(ch)
    session.flush()
    session.add(ChannelMetricSnapshot(channel_id=ch.id, total_views=1200, subscribers=45))
    session.add_all([top_story, mid_story, low_story])
    session.commit()

    resp = client.post("/api/storybook/evolve", json={"max_new": 3})
    assert resp.status_code == 200
    data = resp.json()
    assert data["evaluated"] == 3
    assert data["created"] == 3
    assert data["actions"]["evolve_sequel"] == 1
    assert data["actions"]["remix_style"] == 1
    assert data["actions"]["replace_topic"] == 1

    # Running again should deduplicate sequel & remix
    res2 = evolve_storybook_cycle(session, max_new=3)
    assert res2["actions"]["evolve_sequel"] == 0
    assert res2["actions"]["remix_style"] == 0

    summary_resp = client.get("/api/storybook/evolution-summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["done"] == 3
    assert summary["evolved_generated"] >= 3
    assert summary["avg_gatekeeper_score"] == 7.77
    assert len(summary["top_performers"]) == 3


def _create_replaced_entry(session, language: str, engine_style: str, channel_id: int | None):
    entry = StorybookEntry(
        title="Fresh Replacement Story",
        premise="Grounded replacement topic.",
        category="science",
        language=language,
        aspect_ratio="9:16",
        duration_s=90,
        engine_style=engine_style,
        channel_id=channel_id,
        status=StoryStatus.QUEUED.value,
        notes_json={"source": "curated"},
    )
    session.add(entry)
    session.flush()
    return entry


def test_install_autostart_whatif_runs_cleanly():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "install-autostart.ps1"
    assert script_path.is_file()
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-WhatIf",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
