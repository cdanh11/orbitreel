"""Tests for Google Drive archival service, outputs archival API, and publisher base."""

import hashlib
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.models import Channel, Output
from app.publishers import (
    PUBLISHER_REGISTRY,
    SUPPORTED_PLATFORMS,
    PublishResult,
    SocialPublisherBase,
    get_publisher,
    list_publisher_status,
    register_publisher,
)
from app.services import archival


def _make_channel(session) -> Channel:
    ch = Channel(name="Archival Test", slug="archival-test", active=True)
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def _make_output(session, channel_id: int, mp4_path, jpg_path, days_old: int) -> Output:
    created = datetime.utcnow() - timedelta(days=days_old)
    out = Output(
        channel_id=channel_id,
        path=str(mp4_path),
        thumbnail_path=str(jpg_path),
        caption_text="Test caption",
        hashtags=["test"],
        duration_s=15.0,
        created_at=created,
        updated_at=created,
    )
    session.add(out)
    session.commit()
    session.refresh(out)
    return out


def test_archive_dry_run_preserves_files(session, tmp_path):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "old.mp4"
    old_jpg = tmp_path / "old.jpg"
    fresh_mp4 = tmp_path / "fresh.mp4"
    fresh_jpg = tmp_path / "fresh.jpg"
    for p in (old_mp4, old_jpg, fresh_mp4, fresh_jpg):
        p.write_bytes(b"data")

    old_out = _make_output(session, ch.id, old_mp4, old_jpg, days_old=10)
    _make_output(session, ch.id, fresh_mp4, fresh_jpg, days_old=2)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=True)
    assert res["dry_run"] is True
    assert res["found"] == 1
    assert res["archived"] == 0
    assert res["candidates"][0]["output_id"] == old_out.id
    assert old_mp4.exists()
    assert old_jpg.exists()
    assert fresh_mp4.exists()


def test_archive_unauthenticated_gdrive_keeps_local_mp4(session, tmp_path, monkeypatch):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "old.mp4"
    old_jpg = tmp_path / "old.jpg"
    old_mp4.write_bytes(b"video")
    old_jpg.write_bytes(b"thumb")
    old_out = _make_output(session, ch.id, old_mp4, old_jpg, days_old=10)

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="not authenticated")
        if cmd[1:3] == ["auth", "status"]:
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"authenticated": False}),
                stderr="",
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["found"] == 1
    assert res["archived"] == 0
    assert res["skipped"] == 1
    assert res["errors"]
    assert old_mp4.exists()
    assert old_jpg.exists()
    session.refresh(old_out)
    assert old_out.archived_at is None
    assert old_out.drive_file_id is None


def test_archive_missing_gdrive_binary_keeps_local_mp4(session, tmp_path, monkeypatch):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "old.mp4"
    old_jpg = tmp_path / "old.jpg"
    old_mp4.write_bytes(b"video")
    old_jpg.write_bytes(b"thumb")
    _make_output(session, ch.id, old_mp4, old_jpg, days_old=9)

    def fake_run(*_args, **_kwargs):
        raise FileNotFoundError("gdrive not found")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 0
    assert res["skipped"] == 1
    assert old_mp4.exists()


def test_archive_success_updates_db_and_deletes_only_mp4(session, tmp_path, monkeypatch):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "old.mp4"
    old_jpg = tmp_path / "old.jpg"
    old_mp4.write_bytes(b"video-bytes")
    old_jpg.write_bytes(b"thumb-bytes")
    old_out = _make_output(session, ch.id, old_mp4, old_jpg, days_old=12)

    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(
                returncode=0,
                stdout="Used:  6.4 GB\nLimit: 5120.0 GB\nTrash: 0 B\n",
                stderr="",
            )
        if cmd[1:3] == ["auth", "status"]:
            raise AssertionError("auth status fallback should not run when quota succeeds")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout="[]", stderr="")
        if cmd[1:3] == ["mutate", "mkdir"]:
            folder_name = cmd[3]
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"id": f"folder_{folder_name}"}),
                stderr="",
            )
        if cmd[1:3] == ["mutate", "upload"]:
            assert cmd[3] == str(old_mp4)
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"id": "drive_file_123"}),
                stderr="",
            )
        if cmd[1:3] == ["readonly", "meta"]:
            assert cmd[3] == "drive_file_123"
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {
                        "id": "drive_file_123",
                        "size": str(len(b"video-bytes")),
                        "md5Checksum": hashlib.md5(b"video-bytes").hexdigest(),
                    }
                ),
                stderr="",
            )
        if cmd[1:3] == ["readonly", "url"]:
            assert cmd[3] == "drive_file_123"
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"url": "https://drive.google.com/file/d/drive_file_123/view"}),
                stderr="",
            )
        raise AssertionError(f"Unexpected gdrive cmd: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["found"] == 1
    assert res["archived"] == 1
    assert res["archived_ids"] == [old_out.id]
    assert not old_mp4.exists()
    assert old_jpg.exists()  # Thumbnail must be kept!

    session.refresh(old_out)
    assert old_out.drive_file_id == "drive_file_123"
    assert old_out.drive_url == "https://drive.google.com/file/d/drive_file_123/view"
    assert old_out.archived_at is not None


def test_archive_upload_error_preserves_local_mp4(session, tmp_path, monkeypatch):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "old.mp4"
    old_jpg = tmp_path / "old.jpg"
    old_mp4.write_bytes(b"video-bytes")
    old_jpg.write_bytes(b"thumb-bytes")
    old_out = _make_output(session, ch.id, old_mp4, old_jpg, days_old=12)

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 1 GB\nLimit: 15 GB\n", stderr="")
        if cmd[1:3] == ["auth", "status"]:
            return SimpleNamespace(returncode=0, stdout='{"authenticated":true}', stderr="")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout='[{"id": "root_1"}]', stderr="")
        if cmd[1:3] == ["mutate", "upload"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="network error")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 0
    assert res["skipped"] == 1
    assert old_mp4.exists()
    session.refresh(old_out)
    assert old_out.archived_at is None


def test_outputs_archival_endpoints(client, session, tmp_path, monkeypatch):
    ch = _make_channel(session)
    old_mp4 = tmp_path / "expired.mp4"
    old_jpg = tmp_path / "expired.jpg"
    old_mp4.write_bytes(b"12345")
    old_jpg.write_bytes(b"thumb")
    _make_output(session, ch.id, old_mp4, old_jpg, days_old=8)

    monkeypatch.setattr(archival, "check_gdrive_auth", lambda: (False, "not logged in"))

    status_resp = client.get("/api/outputs/archival-status?retention_days=7")
    assert status_resp.status_code == 200
    data = status_resp.json()
    assert data["pending_archival_count"] == 1
    assert data["gdrive_authenticated"] is False

    dry_resp = client.post("/api/outputs/archive-expired?retention_days=7&dry_run=true")
    assert dry_resp.status_code == 200
    assert dry_resp.json()["found"] == 1
    assert dry_resp.json()["archived"] == 0
    assert old_mp4.exists()


def test_check_gdrive_auth_quota_and_fallback(monkeypatch):
    monkeypatch.setattr(archival.shutil, "which", lambda _name: r"C:\tools\gdrive.CMD")

    # 1. readonly quota succeeds -> connected without calling auth status
    def fake_quota_ok(cmd, **_kwargs):
        assert cmd[0] == r"C:\tools\gdrive.CMD"
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 6.4 GB\nLimit: 5120 GB\n", stderr="")
        raise AssertionError(f"Should not fall back when quota succeeds: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_quota_ok)
    ok, detail = archival.check_gdrive_auth()
    assert ok is True
    assert detail == "Đã kết nối Google Drive"

    # 2. readonly quota fails -> falls back to auth status -> unauthenticated
    seen = []

    def fake_quota_fail_auth_false(cmd, **_kwargs):
        seen.append(cmd)
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="not logged in")
        if cmd[1:3] == ["auth", "status"]:
            return SimpleNamespace(returncode=0, stdout='{"authenticated":false}', stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_quota_fail_auth_false)
    ok, detail = archival.check_gdrive_auth()
    assert ok is False
    assert "Chưa đăng nhập" in detail
    assert len(seen) == 2

    # 3. readonly quota has no quota info -> falls back to auth status -> authenticated=True
    def fake_quota_empty_auth_true(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[1:3] == ["auth", "status"]:
            return SimpleNamespace(returncode=0, stdout='{"authenticated":true}', stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_quota_empty_auth_true)
    ok, detail = archival.check_gdrive_auth()
    assert ok is True


def test_publisher_registry_contract():
    orig = dict(PUBLISHER_REGISTRY)
    try:

        @register_publisher
        class DummyTikTok(SocialPublisherBase):
            platform = "tiktok"

            def check_auth(self) -> tuple[bool, str]:
                return True, "ok"

            def publish(self, output, social_meta) -> PublishResult:
                return PublishResult(success=True, platform=self.platform, post_id="1")

        pub = get_publisher("tiktok")
        assert pub is not None
        assert pub.publish(None, {}).success is True
        statuses = list_publisher_status()
        assert set(statuses.keys()) == set(SUPPORTED_PLATFORMS)
        assert statuses["tiktok"]["authenticated"] is True
    finally:
        PUBLISHER_REGISTRY.clear()
        PUBLISHER_REGISTRY.update(orig)
