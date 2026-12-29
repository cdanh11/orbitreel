"""Targeted offline unit tests for core services and video_gen providers."""

from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.locks import FileLock, LockAcquisitionError
from app.models import Channel, Output, ProductionProject, ProjectStatus, PublishRecord, SystemAlert
from app.providers.base import ProviderError
from app.providers.video_gen import (
    LocalSimulationProvider,
    OfficialVeoOrImportProvider,
    VideoGenTicket,
)
from app.services import alerts, autopilot_12h, youtube_reconcile


def _make_channel(
    session: Session,
    *,
    name: str = "Test Channel",
    slug: str | None = None,
    market_region: str = "US",
    youtube_channel_id: str | None = "UC_TEST_1",
) -> Channel:
    ch = Channel(
        name=name,
        slug=slug or name.lower().replace(" ", "-"),
        description="Unit test channel",
        template="title_card",
        voice_enabled=False,
        music_mood="calm",
        source_query="test",
        duration_s=30,
        accent_color="#3fb950",
        active=True,
        market_region=market_region,
        youtube_channel_id=youtube_channel_id,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


# ---------------------------------------------------------------------------
# 1. youtube_reconcile.py
# ---------------------------------------------------------------------------


def test_reconcile_skips_when_credentials_missing(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = _make_channel(session)
    monkeypatch.setattr(youtube_reconcile, "_load_credentials", lambda _cid: None)

    result = youtube_reconcile.reconcile_channel_uploads(ch, session)

    assert result == {
        "channel_id": ch.id,
        "skipped": True,
        "reason": "not_connected",
        "total_fetched": 0,
        "created": 0,
        "updated": 0,
    }


def test_reconcile_pagination_backfill_and_idempotency(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = _make_channel(session)
    monkeypatch.setattr(youtube_reconcile, "_load_credentials", lambda _cid: object())

    playlist_pages = [
        {
            "items": [
                {"contentDetails": {"videoId": "vid1"}},
                {"snippet": {"resourceId": {"videoId": "vid2"}}},
            ],
            "nextPageToken": "PAGE_2",
        },
        {
            "items": [
                {"contentDetails": {"videoId": "vid3"}},
                {"contentDetails": {"videoId": "vid1"}},  # duplicate should be ignored
            ],
        },
    ]
    video_items_state = {
        "items": [
            {
                "id": "vid1",
                "snippet": {"title": "Public Video", "publishedAt": "2026-12-01T10:00:00Z"},
                "status": {"privacyStatus": "public"},
            },
            {
                "id": "vid2",
                "snippet": {"title": "Scheduled Video", "publishedAt": "2026-12-02T10:00:00Z"},
                "status": {"privacyStatus": "private", "publishAt": "2026-12-30T12:00:00Z"},
            },
            {
                "id": "vid3",
                "snippet": {"title": "Unlisted Video", "publishedAt": "2026-12-03T10:00:00Z"},
                "status": {"privacyStatus": "unlisted"},
            },
        ]
    }

    class _FakeExec:
        def __init__(self, payload):
            self._payload = payload

        def execute(self):
            return self._payload

    class _FakeChannels:
        def list(self, **_kwargs):
            return _FakeExec(
                {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU_UPLOADS_1"}}}]}
            )

    class _FakePlaylistItems:
        def __init__(self):
            self.calls = 0

        def list(self, **kwargs):
            idx = 0 if kwargs.get("pageToken") is None else 1
            self.calls += 1
            return _FakeExec(playlist_pages[idx])

    class _FakeVideos:
        def list(self, **_kwargs):
            return _FakeExec(video_items_state)

    fake_playlist = _FakePlaylistItems()
    fake_yt = SimpleNamespace(
        channels=lambda: _FakeChannels(),
        playlistItems=lambda: fake_playlist,
        videos=lambda: _FakeVideos(),
    )
    monkeypatch.setattr(youtube_reconcile, "build", lambda *_a, **_kw: fake_yt)

    # First run: creates 3 records
    res1 = youtube_reconcile.reconcile_channel_uploads(ch, session, max_results=10)
    assert res1 == {
        "channel_id": ch.id,
        "uploads_playlist_id": "UU_UPLOADS_1",
        "total_fetched": 3,
        "created": 3,
        "updated": 0,
    }
    assert fake_playlist.calls == 2

    records = {
        r.remote_video_id: r
        for r in session.query(PublishRecord).filter(PublishRecord.channel_id == ch.id).all()
    }
    assert records["vid1"].status == "published"
    assert records["vid1"].visibility == "public"
    assert records["vid2"].status == "scheduled"
    assert records["vid2"].visibility == "scheduled"
    assert records["vid2"].scheduled_publish_at is not None
    assert records["vid3"].status == "published"
    assert records["vid3"].visibility == "unlisted"

    # Second run with identical data: idempotent (0 created, 0 updated)
    res2 = youtube_reconcile.reconcile_channel_uploads(ch, session, max_results=10)
    assert res2["created"] == 0
    assert res2["updated"] == 0

    # Third run with updated title: updates 1 record
    video_items_state["items"][0]["snippet"]["title"] = "Public Video Updated"
    res3 = youtube_reconcile.reconcile_channel_uploads(ch, session, max_results=10)
    assert res3["created"] == 0
    assert res3["updated"] == 1
    session.refresh(records["vid1"])
    assert records["vid1"].title == "Public Video Updated"


def test_reconcile_channel_not_found_and_no_uploads_playlist(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch = _make_channel(session, youtube_channel_id=None)
    monkeypatch.setattr(youtube_reconcile, "_load_credentials", lambda _cid: object())

    class _FakeExec:
        def __init__(self, payload):
            self._payload = payload

        def execute(self):
            return self._payload

    fake_yt_empty = SimpleNamespace(
        channels=lambda: SimpleNamespace(list=lambda **_kw: _FakeExec({"items": []}))
    )
    monkeypatch.setattr(youtube_reconcile, "build", lambda *_a, **_kw: fake_yt_empty)
    res_missing = youtube_reconcile.reconcile_channel_uploads(ch, session)
    assert res_missing["skipped"] is True
    assert res_missing["reason"] == "channel_not_found"

    fake_yt_no_pl = SimpleNamespace(
        channels=lambda: SimpleNamespace(
            list=lambda **_kw: _FakeExec({"items": [{"contentDetails": {"relatedPlaylists": {}}}]})
        )
    )
    monkeypatch.setattr(youtube_reconcile, "build", lambda *_a, **_kw: fake_yt_no_pl)
    res_no_pl = youtube_reconcile.reconcile_channel_uploads(ch, session)
    assert res_no_pl["skipped"] is True
    assert res_no_pl["reason"] == "no_uploads_playlist"


# ---------------------------------------------------------------------------
# 2. autopilot_12h.py
# ---------------------------------------------------------------------------


def test_file_lock_contention(tmp_path: Path) -> None:
    lock_file = tmp_path / "test.lock"
    lock1 = FileLock(lock_file, blocking=False)
    lock2 = FileLock(lock_file, blocking=False)

    assert lock1.acquire() is True
    with pytest.raises(LockAcquisitionError):
        lock2.acquire()
    assert lock2.try_acquire() is False

    lock1.release()
    assert lock2.try_acquire() is True
    lock2.release()


def test_autopilot_run_asmr_batch_lock_contention_disabled_and_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = tmp_path / "autopilot_state.json"
    lock_path = tmp_path / "autopilot.lock"
    monkeypatch.setattr(autopilot_12h, "STATE_PATH", state_path)
    monkeypatch.setattr(autopilot_12h, "LOCK_PATH", lock_path)

    # 1. Contention: held lock -> already_running
    holder = FileLock(lock_path, blocking=False)
    holder.acquire()
    try:
        res_locked = autopilot_12h.run_asmr_batch(force=True)
        assert res_locked == {"skipped": True, "reason": "already_running"}
    finally:
        holder.release()

    # 2. Disabled
    autopilot_12h.save_state({**autopilot_12h._default_state(), "enabled": False})
    res_disabled = autopilot_12h.run_asmr_batch(force=False)
    assert res_disabled == {"skipped": True, "reason": "disabled"}

    # 3. Within 12h window
    recent_ts = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    autopilot_12h.save_state(
        {**autopilot_12h._default_state(), "enabled": True, "last_asmr_run_at": recent_ts}
    )
    res_window = autopilot_12h.run_asmr_batch(force=False)
    assert res_window["skipped"] is True
    assert res_window["reason"] == "within_12h_window"


def test_autopilot_run_asmr_batch_stages_awaiting_review(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_channel(session, name="US ASMR", market_region="US", youtube_channel_id="UC_US")
    _make_channel(session, name="JP ASMR", market_region="JP", youtube_channel_id="UC_JP")

    state_path = tmp_path / "autopilot_state.json"
    lock_path = tmp_path / "autopilot.lock"
    out_root = tmp_path / "out"
    monkeypatch.setattr(autopilot_12h, "STATE_PATH", state_path)
    monkeypatch.setattr(autopilot_12h, "LOCK_PATH", lock_path)
    monkeypatch.setattr(
        autopilot_12h,
        "get_settings",
        lambda: SimpleNamespace(out_dir=out_root),
    )

    SessionFactory = sessionmaker(
        bind=session.get_bind(), autoflush=False, expire_on_commit=False, future=True
    )

    @contextmanager
    def _test_session_local():
        with SessionFactory() as db:
            yield db

    monkeypatch.setattr(autopilot_12h, "SessionLocal", _test_session_local)

    def _fake_render(_cfg, output_dir: Path, channel_slug: str):
        output_dir.mkdir(parents=True, exist_ok=True)
        raw_mp4 = output_dir / f"raw_{channel_slug}.mp4"
        raw_mp4.write_bytes(b"fake-mp4-bytes-" + channel_slug.encode())
        return SimpleNamespace(output_path=str(raw_mp4))

    monkeypatch.setattr(autopilot_12h, "render_physics_asmr", _fake_render)
    monkeypatch.setattr(
        autopilot_12h,
        "_verify_media",
        lambda _p: {
            "duration_s": 32.0,
            "mean_volume_db": -14.2,
            "width": 1080,
            "height": 1920,
            "fps": 60.0,
        },
    )

    autopilot_12h.save_state({**autopilot_12h._default_state(), "enabled": True})
    result = autopilot_12h.run_asmr_batch(force=False)

    assert result["status"] == ProjectStatus.AWAITING_REVIEW.value
    assert result["us_project_id"] is not None
    assert result["jp_project_id"] is not None
    assert Path(result["us_file"]).is_file()
    assert Path(result["jp_file"]).is_file()

    projects = session.query(ProductionProject).all()
    assert len(projects) == 2
    assert all(p.status == ProjectStatus.AWAITING_REVIEW.value for p in projects)
    outputs = session.query(Output).all()
    assert len(outputs) == 2

    saved_state = autopilot_12h.load_state()
    assert saved_state["last_asmr_run_at"] is not None
    assert saved_state["asmr_rotation_index"] == 1


def test_verify_media_pass_and_fail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mp4 = tmp_path / "sample.mp4"
    mp4.write_bytes(b"00")
    monkeypatch.setattr(
        autopilot_12h,
        "get_settings",
        lambda: SimpleNamespace(
            resolve_ffprobe=lambda: Path("ffprobe"),
            resolve_ffmpeg=lambda: Path("ffmpeg"),
        ),
    )

    # Pass case
    probe_ok = {
        "format": {"duration": "32.0"},
        "streams": [
            {
                "codec_type": "video",
                "width": 1080,
                "height": 1920,
                "r_frame_rate": "60/1",
                "avg_frame_rate": "60/1",
            }
        ],
    }
    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_kw: json.dumps(probe_ok))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(stderr="[Parsed_volumedetect] mean_volume: -14.5 dB\n"),
    )
    qa = autopilot_12h._verify_media(mp4)
    assert qa == {
        "duration_s": 32.0,
        "mean_volume_db": -14.5,
        "width": 1080,
        "height": 1920,
        "fps": 60.0,
    }

    # Fail: missing video stream
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda *_a, **_kw: json.dumps({"format": {"duration": "32.0"}, "streams": []}),
    )
    with pytest.raises(RuntimeError, match="missing video stream"):
        autopilot_12h._verify_media(mp4)

    # Fail: invalid dimensions/fps
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda *_a, **_kw: json.dumps(
            {
                "format": {"duration": "32.0"},
                "streams": [
                    {"codec_type": "video", "width": 0, "height": 0, "r_frame_rate": "0/0"}
                ],
            }
        ),
    )
    with pytest.raises(RuntimeError, match="invalid video stream"):
        autopilot_12h._verify_media(mp4)

    # Fail: short duration / too quiet
    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_kw: json.dumps(probe_ok))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(stderr="mean_volume: -50.0 dB\n"),
    )
    with pytest.raises(RuntimeError, match="mean_volume="):
        autopilot_12h._verify_media(mp4)


# ---------------------------------------------------------------------------
# 3. alerts.py
# ---------------------------------------------------------------------------


def test_alerts_lifecycle_and_webhook_dispatch(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No-op webhook when settings are empty
    monkeypatch.setattr(
        alerts,
        "get_settings",
        lambda: SimpleNamespace(
            telegram_bot_token="",
            telegram_chat_id="",
            discord_webhook_url="",
        ),
    )
    a1 = alerts.raise_alert(session, "warning", "quota", "Low quota", "Only 10% left")
    a2 = alerts.raise_alert(session, "critical", "auth", "Token expired", send_webhook=False)
    assert isinstance(a1, SystemAlert)
    assert a1.resolved is False

    noop_res = alerts._dispatch_alert_webhooks(a1)
    assert noop_res == {"sent": False, "channels": []}

    active = alerts.list_active_alerts(session, limit=10)
    assert [a.id for a in active] == [a2.id, a1.id]

    resolved = alerts.resolve_alert(session, a1.id)
    assert resolved is not None
    assert resolved.resolved is True
    assert resolved.resolved_at is not None
    assert alerts.resolve_alert(session, 999999) is None

    remaining = alerts.list_active_alerts(session, limit=10)
    assert [a.id for a in remaining] == [a2.id]

    # Mocked Telegram + Discord dispatch
    posted: list[tuple[str, dict]] = []

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class _FakeHttpxClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return None

        def post(self, url: str, json: dict):
            posted.append((url, json))
            return _FakeResponse()

    monkeypatch.setattr(
        alerts,
        "get_settings",
        lambda: SimpleNamespace(
            telegram_bot_token="123:ABC",
            telegram_chat_id="999",
            discord_webhook_url="https://discord.example/hook",
        ),
    )
    monkeypatch.setattr(alerts.httpx, "Client", _FakeHttpxClient)

    a3 = alerts.raise_alert(session, "error", "pipeline", "Render crashed", "exit code 1")
    assert a3.id is not None
    assert len(posted) == 2
    assert posted[0][0] == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert posted[0][1]["chat_id"] == "999"
    assert "Render crashed" in posted[0][1]["text"]
    assert posted[1][0] == "https://discord.example/hook"
    assert "Render crashed" in posted[1][1]["content"]


# ---------------------------------------------------------------------------
# 4. providers/video_gen.py
# ---------------------------------------------------------------------------


def test_local_simulation_provider_submit_poll_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Custom renderer path
    def _custom_renderer(_spec: dict, dest: Path) -> Path:
        dest.write_bytes(b"rendered-bytes")
        return dest

    prov_custom = LocalSimulationProvider(renderer=_custom_renderer)
    t1 = prov_custom.submit({"prompt": "neon"}, "k1")
    assert t1.status == "queued"
    assert t1.ticket_id == "sim-k1"
    t1_polled = prov_custom.poll(t1)
    assert t1_polled.status == "succeeded"
    assert prov_custom.poll(t1_polled) is t1_polled
    res1 = prov_custom.fetch(t1_polled, tmp_path / "out1.mp4")
    assert res1.output_path.read_bytes() == b"rendered-bytes"
    assert res1.metadata["mode"] == "custom_renderer"

    # Local source_path copy
    src = tmp_path / "src.mp4"
    src.write_bytes(b"src-video")
    prov_plain = LocalSimulationProvider()
    t2 = prov_plain.submit({"source_path": str(src), "contains_synthetic_media": True}, "k2")
    res2 = prov_plain.fetch(prov_plain.poll(t2), tmp_path / "out2.mp4")
    assert res2.output_path.read_bytes() == b"src-video"
    assert res2.contains_synthetic_media is True
    assert res2.metadata["mode"] == "local_copy"

    # FFmpeg lavfi fallback (mocked)
    fake_ffmpeg = tmp_path / "ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"exe")
    monkeypatch.setattr(
        "app.providers.video_gen.get_settings",
        lambda: SimpleNamespace(resolve_ffmpeg=lambda: fake_ffmpeg),
    )

    def _fake_ffmpeg_run(cmd, **_kw):
        Path(cmd[-1]).write_bytes(b"lavfi-mp4")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_ffmpeg_run)
    t3 = prov_plain.submit({"duration_s": 2.0}, "k3")
    res3 = prov_plain.fetch(prov_plain.poll(t3), tmp_path / "out3.mp4")
    assert res3.output_path.read_bytes() == b"lavfi-mp4"
    assert res3.metadata["mode"] == "ffmpeg_lavfi"

    # Missing ffmpeg raises ProviderError
    monkeypatch.setattr(
        "app.providers.video_gen.get_settings",
        lambda: SimpleNamespace(resolve_ffmpeg=lambda: tmp_path / "missing_ffmpeg"),
    )
    with pytest.raises(ProviderError, match="requires spec"):
        prov_plain.fetch(prov_plain.poll(t3), tmp_path / "out4.mp4")


def test_official_veo_or_import_provider(tmp_path: Path) -> None:
    prov = OfficialVeoOrImportProvider()

    with pytest.raises(ProviderError, match="requires spec\\['import_path'\\]"):
        prov.submit({}, "k_missing")

    with pytest.raises(ProviderError, match="Import video not found"):
        prov.submit({"import_path": str(tmp_path / "nope.mp4")}, "k_nope")

    src = tmp_path / "veo_import.mp4"
    src.write_bytes(b"veo-data")
    ticket = prov.submit({"import_path": str(src)}, "k_ok")
    assert ticket.status == "succeeded"
    assert ticket.ticket_id == "import-k_ok"
    assert prov.poll(ticket) is ticket

    res = prov.fetch(ticket, tmp_path / "dest" / "veo_out.mp4")
    assert res.output_path.read_bytes() == b"veo-data"
    assert res.contains_synthetic_media is True
    assert res.metadata["mode"] == "import"

    not_ready = VideoGenTicket(
        provider=prov.name,
        ticket_id="import-bad",
        status="queued",
        idempotency_key="k_bad",
    )
    with pytest.raises(ProviderError, match="not ready for fetch"):
        prov.fetch(not_ready, tmp_path / "bad.mp4")
