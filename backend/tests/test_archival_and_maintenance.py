"""Tests for Drive archival checksum verification, disk usage report, and safe cleanup."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models import Channel, Output
from app.services import archival, maintenance


def _seed_expired_output(session, tmp_path: Path) -> tuple[Output, Path, Path]:
    ch = Channel(name="Verify Channel", slug="verify-channel", active=True)
    session.add(ch)
    session.commit()
    session.refresh(ch)

    mp4_path = tmp_path / "expired_video.mp4"
    jpg_path = tmp_path / "expired_video.jpg"
    mp4_path.write_bytes(b"exact-mp4-payload-bytes")
    jpg_path.write_bytes(b"thumb-bytes")

    created = datetime.utcnow() - timedelta(days=10)
    out = Output(
        channel_id=ch.id,
        path=str(mp4_path),
        thumbnail_path=str(jpg_path),
        caption_text="Test",
        hashtags=["test"],
        duration_s=10.0,
        created_at=created,
        updated_at=created,
    )
    session.add(out)
    session.commit()
    session.refresh(out)
    return out, mp4_path, jpg_path


@pytest.mark.parametrize(
    "meta_payload",
    [
        {"id": "drive_1", "size": "999999"},
        {
            "id": "drive_1",
            "size": str(len(b"exact-mp4-payload-bytes")),
            "md5Checksum": "0" * 32,
        },
        {"id": "drive_1"},
    ],
)
def test_archive_metadata_mismatch_or_missing_preserves_local_mp4(
    session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, meta_payload: dict
) -> None:
    out, mp4_path, jpg_path = _seed_expired_output(session, tmp_path)

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 1 GB\nLimit: 15 GB\n", stderr="")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout='[{"id": "folder_1"}]', stderr="")
        if cmd[1:3] == ["mutate", "upload"]:
            return SimpleNamespace(returncode=0, stdout='{"id": "drive_1"}', stderr="")
        if cmd[1:3] == ["readonly", "info"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps(meta_payload), stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 0
    assert res["skipped"] == 1
    assert res["errors"]
    assert mp4_path.exists()
    assert jpg_path.exists()

    session.refresh(out)
    assert out.archived_at is None
    assert out.drive_file_id is None


def test_archive_metadata_verified_deletes_local_mp4(
    session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, mp4_path, jpg_path = _seed_expired_output(session, tmp_path)
    expected_md5 = hashlib.md5(b"exact-mp4-payload-bytes").hexdigest()

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 1 GB\nLimit: 15 GB\n", stderr="")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout='[{"id": "folder_1"}]', stderr="")
        if cmd[1:3] == ["mutate", "upload"]:
            return SimpleNamespace(returncode=0, stdout='{"id": "drive_ok"}', stderr="")
        if cmd[1:3] == ["readonly", "info"]:
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {
                        "id": "drive_ok",
                        "size": len(b"exact-mp4-payload-bytes"),
                        "md5Checksum": expected_md5,
                    }
                ),
                stderr="",
            )
        if cmd[1:3] == ["readonly", "url"]:
            return SimpleNamespace(
                returncode=0,
                stdout='{"url": "https://drive.google.com/file/d/drive_ok/view"}',
                stderr="",
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 1
    assert res["skipped"] == 0
    assert not mp4_path.exists()
    assert jpg_path.exists()

    session.refresh(out)
    assert out.drive_file_id == "drive_ok"
    assert out.archived_at is not None


def test_disk_usage_report_and_cleanup_intermediate_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    cache_dir = tmp_path / "cache"
    out_dir = tmp_path / "out"
    demos_dir = tmp_path / "cutroom_demos"
    for d in (data_dir, cache_dir, out_dir, demos_dir):
        d.mkdir(parents=True)

    (data_dir / "app.db").write_bytes(b"d" * 1000)
    (out_dir / "final_output.mp4").write_bytes(b"o" * 2000)

    # Intermediate artifacts in cutroom_demos
    demo_proj = demos_dir / "demo_a"
    demo_proj.mkdir()
    raw_mp4 = demo_proj / "raw_en_voice.mp4"
    assembled_mp4 = demo_proj / "assembled_en.mp4"
    clip_mp4 = demo_proj / "clip_01.mp4"
    stem_wav = demo_proj / "voice_en.wav"
    shot_png = demo_proj / "shot_01.png"
    temp_file = demo_proj / "cutroom_temp_01" / "scratch.mp4"
    temp_file.parent.mkdir()
    final_master = demo_proj / "final_demo_a.mp4"

    for f in (raw_mp4, assembled_mp4, clip_mp4, stem_wav, shot_png, temp_file):
        f.write_bytes(b"x" * 500)
    final_master.write_bytes(b"m" * 3000)

    # Stale vs fresh cache files
    stale_cache = cache_dir / "tts" / "old.mp3"
    stale_cache.parent.mkdir(parents=True)
    stale_cache.write_bytes(b"s" * 400)
    old_ts = time.time() - 10 * 86400
    os.utime(stale_cache, (old_ts, old_ts))

    fresh_cache = cache_dir / "tts" / "new.mp3"
    fresh_cache.write_bytes(b"n" * 400)

    fake_settings = SimpleNamespace(
        data_dir=data_dir,
        cache_dir=cache_dir,
        out_dir=out_dir,
        cutroom_demos_dir=demos_dir,
        disk_cap_gb=10.0,
        db_backup_keep_days=14,
        tmp_cleanup_days=3,
    )
    monkeypatch.setattr(maintenance, "get_settings", lambda: fake_settings)

    before = maintenance.get_disk_usage_report()
    assert before["disk_cap_gb"] == 10.0
    assert before["total_bytes"] == 1000 + 2000 + (6 * 500 + 3000) + 800
    assert set(before["directories"].keys()) == {"data", "cache", "out", "cutroom_demos"}

    dry = maintenance.cleanup_intermediate_media(dry_run=True)
    assert dry["dry_run"] is True
    assert dry["removed_files"] == 7
    assert dry["freed_bytes"] == 6 * 500 + 400
    assert raw_mp4.exists()
    assert stale_cache.exists()

    cleaned = maintenance.cleanup_intermediate_media(dry_run=False)
    assert cleaned["dry_run"] is False
    assert cleaned["removed_files"] == 7
    assert cleaned["freed_bytes"] == 6 * 500 + 400
    assert cleaned["preserved_final_count"] == 1

    for f in (raw_mp4, assembled_mp4, clip_mp4, stem_wav, shot_png, temp_file, stale_cache):
        assert not f.exists()
    assert final_master.exists()
    assert (out_dir / "final_output.mp4").exists()
    assert fresh_cache.exists()
