"""Tests for high-CTR thumbnails and 24/7 maintenance services."""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.core import ffmpeg as ff
from app.render.thumbnail import generate_ctr_thumbnail
from app.services import maintenance


def _make_sample_image(path: Path, size: tuple[int, int] = (800, 600)) -> Path:
    img = Image.new("RGB", size, (40, 85, 130))
    # Draw contrasting bright block so enhancement/cropping has real pixels
    for x in range(100, min(size[0], 500)):
        for y in range(100, min(size[1], 400)):
            img.putpixel((x, y), (220, 145, 70))
    img.save(path, format="PNG")
    return path


def test_generate_ctr_thumbnail_aspect_ratios_and_languages(tmp_path: Path) -> None:
    src = _make_sample_image(tmp_path / "src.png", size=(1000, 1000))

    # 1. 16:9 English
    out_16_9 = tmp_path / "thumb_en.jpg"
    res_en = generate_ctr_thumbnail(
        src,
        out_16_9,
        "5 AI Desk Gadgets That Actually Save Hours Every Week",
        aspect_ratio="16:9",
        language="en",
        accent_color="#38bdf8",
        badge_text="US TECH",
    )
    assert res_en == out_16_9
    with Image.open(out_16_9) as img:
        assert img.format == "JPEG"
        assert img.size == (1280, 720)

    # 2. 9:16 Vietnamese
    out_9_16 = tmp_path / "thumb_vi.jpg"
    generate_ctr_thumbnail(
        src,
        out_9_16,
        "Bí quyết giữ bàn làm việc gọn gàng mỗi sáng",
        aspect_ratio="9:16",
        language="vi",
        accent_color="#f59e0b",
        badge_text="VN LIFE",
    )
    with Image.open(out_9_16) as img:
        assert img.format == "JPEG"
        assert img.size == (1080, 1920)

    # 3. 9:16 Japanese (spaceless kanji/kana wrapping + TTC font index=0)
    out_ja = tmp_path / "thumb_ja.jpg"
    generate_ctr_thumbnail(
        src,
        out_ja,
        "静かな朝の時間を生み出すミニマル習慣まとめ",
        aspect_ratio="9:16",
        language="ja",
        accent_color="#10b981",
        badge_text="JP HACK",
    )
    with Image.open(out_ja) as img:
        assert img.format == "JPEG"
        assert img.size == (1080, 1920)

    # 4. 1:1 Square
    out_1_1 = tmp_path / "thumb_sq.jpg"
    generate_ctr_thumbnail(
        src,
        out_1_1,
        "Minimalist Setup",
        aspect_ratio="1:1",
        language="en",
    )
    with Image.open(out_1_1) as img:
        assert img.size == (1080, 1080)


def test_generate_ctr_thumbnail_from_video_frame(tmp_path: Path) -> None:
    video_path = tmp_path / "clip.mp4"
    ff.run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "color=c=0x1e3a5f:s=640x360:d=1.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(video_path),
        ]
    )

    out_jpg = tmp_path / "from_video.jpg"
    generate_ctr_thumbnail(
        video_path,
        out_jpg,
        "Video Frame Headline",
        aspect_ratio="16:9",
        language="en",
        badge_text="LIVE",
    )
    assert out_jpg.exists() and out_jpg.stat().st_size > 10_000
    with Image.open(out_jpg) as img:
        assert img.size == (1280, 720)


def test_maintenance_backup_cleanup_and_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    cache_dir = tmp_path / "cache"
    out_dir = tmp_path / "out"
    data_dir.mkdir(parents=True)
    cache_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    # Create a real SQLite DB
    db_path = data_dir / "app.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO demo (name) VALUES ('orbitreel')")
    conn.commit()
    conn.close()

    # Create an expired old backup that should be pruned
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True)
    old_backup = backup_dir / "app-2020-01-01.db"
    old_backup.write_bytes(b"old")
    old_ts = time.time() - 30 * 86400
    os.utime(old_backup, (old_ts, old_ts))

    # Create stale & fresh temp files + protected asset & output files
    stale_tmp = cache_dir / "projects" / "7" / "tmp" / "scene_00.mp4"
    stale_tmp.parent.mkdir(parents=True)
    stale_tmp.write_bytes(b"x" * 2048)
    os.utime(stale_tmp, (old_ts, old_ts))

    fresh_tmp = cache_dir / "tmp" / "fresh.bin"
    fresh_tmp.parent.mkdir(parents=True)
    fresh_tmp.write_bytes(b"fresh")

    protected_asset = cache_dir / "projects" / "7" / "assets" / "hero.jpg"
    protected_asset.parent.mkdir(parents=True)
    protected_asset.write_bytes(b"keep-me")
    os.utime(protected_asset, (old_ts, old_ts))

    protected_out = out_dir / "final.mp4"
    protected_out.write_bytes(b"keep-out")
    os.utime(protected_out, (old_ts, old_ts))

    fake_settings = SimpleNamespace(
        data_dir=data_dir,
        cache_dir=cache_dir,
        out_dir=out_dir,
        db_backup_keep_days=14,
        tmp_cleanup_days=3,
    )
    monkeypatch.setattr(maintenance, "get_settings", lambda: fake_settings)

    summary = maintenance.run_daily_maintenance()
    backup_info = summary["backup"]
    cleanup_info = summary["cleanup"]
    status_info = summary["status"]

    assert backup_info["pruned"] == 1
    assert backup_info["total_backups"] == 1
    assert not old_backup.exists()
    backup_file = Path(str(backup_info["backup_path"]))
    assert backup_file.exists()

    with sqlite3.connect(str(backup_file)) as check_conn:
        row = check_conn.execute("SELECT name FROM demo").fetchone()
        assert row == ("orbitreel",)

    assert cleanup_info["removed_files"] == 1
    assert cleanup_info["freed_bytes"] == 2048
    assert not stale_tmp.exists()
    assert fresh_tmp.exists()
    assert protected_asset.exists()
    assert protected_out.exists()

    assert status_info["backup_count"] == 1
    assert status_info["latest_backup_at"] is not None
    assert status_info["free_disk_gb"] > 0
