"""Checksum verification tests for archival and dry-run protection for maintenance."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models import Channel, Output, OutputStatus
from app.services import archival, maintenance


def _create_expired_output(session, tmp_path: Path, payload: bytes) -> tuple[Output, Path]:
    ch = Channel(name="Archival Ch", slug="archival-ch")
    session.add(ch)
    session.commit()
    session.refresh(ch)

    mp4 = tmp_path / "expired_video.mp4"
    mp4.write_bytes(payload)
    out = Output(
        channel_id=ch.id,
        path=str(mp4),
        status=OutputStatus.PUBLISHED.value,
        created_at=datetime.utcnow() - timedelta(days=14),
    )
    session.add(out)
    session.commit()
    session.refresh(out)
    return out, mp4


@pytest.mark.parametrize(
    "meta_rc,meta_stdout",
    [
        # size mismatch
        (0, json.dumps({"id": "drv_1", "size": 9999, "md5Checksum": "wrong"})),
        # md5Checksum mismatch
        (
            0,
            json.dumps(
                {
                    "id": "drv_1",
                    "size": len(b"checksum-test-bytes"),
                    "md5Checksum": "00000000000000000000000000000000",
                }
            ),
        ),
        # meta command fails
        (1, ""),
    ],
)
def test_archival_preserves_local_mp4_on_mismatch_or_meta_failure(
    session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, meta_rc: int, meta_stdout: str
) -> None:
    payload = b"checksum-test-bytes"
    out, mp4 = _create_expired_output(session, tmp_path, payload)

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 1 GB\nLimit: 15 GB\n", stderr="")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout='[{"id": "folder_1"}]', stderr="")
        if cmd[1:3] == ["mutate", "upload"]:
            return SimpleNamespace(returncode=0, stdout='{"id": "drv_1"}', stderr="")
        if cmd[1:3] == ["readonly", "info"]:
            return SimpleNamespace(returncode=meta_rc, stdout=meta_stdout, stderr="meta err")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 0
    assert res["skipped"] == 1
    assert mp4.exists()
    session.refresh(out)
    assert out.archived_at is None
    assert out.drive_file_id is None


def test_archival_deletes_local_mp4_only_when_checksum_verified(
    session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"verified-mp4-content"
    out, mp4 = _create_expired_output(session, tmp_path, payload)
    expected_md5 = hashlib.md5(payload).hexdigest()

    def fake_run(cmd, **_kwargs):
        if cmd[1:3] == ["readonly", "quota"]:
            return SimpleNamespace(returncode=0, stdout="Used: 1 GB\nLimit: 15 GB\n", stderr="")
        if cmd[1:3] == ["readonly", "search"]:
            return SimpleNamespace(returncode=0, stdout='[{"id": "folder_1"}]', stderr="")
        if cmd[1:3] == ["mutate", "upload"]:
            return SimpleNamespace(returncode=0, stdout='{"id": "drv_ok"}', stderr="")
        if cmd[1:3] == ["readonly", "info"]:
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {"id": "drv_ok", "size": len(payload), "md5Checksum": expected_md5}
                ),
                stderr="",
            )
        if cmd[1:3] == ["readonly", "url"]:
            return SimpleNamespace(
                returncode=0,
                stdout='{"url": "https://drive.google.com/file/d/drv_ok/view"}',
                stderr="",
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(archival.subprocess, "run", fake_run)

    res = archival.archive_expired_outputs(session, retention_days=7, dry_run=False)
    assert res["archived"] == 1
    assert not mp4.exists()
    session.refresh(out)
    assert out.drive_file_id == "drv_ok"
    assert out.archived_at is not None


def test_maintenance_cleanup_dry_run_preserves_final_mp4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    cache_dir = tmp_path / "cache"
    out_dir = tmp_path / "out"
    demos_dir = tmp_path / "cutroom_demos"
    for d in (data_dir, cache_dir, out_dir, demos_dir):
        d.mkdir(parents=True)

    final_out = out_dir / "final_master.mp4"
    final_out.write_bytes(b"final-out")
    demo_dir = demos_dir / "proj_1"
    demo_dir.mkdir()
    final_demo = demo_dir / "final_proj_1.mp4"
    final_demo.write_bytes(b"final-demo")
    raw_tmp = demo_dir / "raw_en.mp4"
    raw_tmp.write_bytes(b"raw-tmp")

    monkeypatch.setattr(
        maintenance,
        "get_settings",
        lambda: SimpleNamespace(data_dir=data_dir, cache_dir=cache_dir, out_dir=out_dir),
    )

    res = maintenance.cleanup_intermediate_media(dry_run=True, cache_max_age_days=7)
    assert res["dry_run"] is True
    assert final_out.exists()
    assert final_demo.exists()
    assert raw_tmp.exists()
