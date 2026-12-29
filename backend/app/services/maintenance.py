"""Bảo trì hệ thống 24/7: sao lưu SQLite trực tuyến và dọn cache tạm cũ."""

import fnmatch
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.paths import DATA_DIR, PROJECT_ROOT


def _resolve_cutroom_demos_dir(settings: object) -> Path:
    explicit = getattr(settings, "cutroom_demos_dir", None)
    if explicit is not None:
        return Path(explicit)
    data_dir = Path(getattr(settings, "data_dir", DATA_DIR))
    if data_dir == DATA_DIR:
        return PROJECT_ROOT / "cutroom_demos"
    return data_dir.parent / "cutroom_demos"


def _dir_size_bytes(directory: Path) -> int:
    if not directory.exists():
        return 0
    total = 0
    for item in directory.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def backup_sqlite_db(keep_days: int | None = None) -> dict[str, object]:
    """Sao lưu SQLite bằng sqlite3.Connection.backup() và xoá bản cũ quá keep_days."""
    settings = get_settings()
    retention = settings.db_backup_keep_days if keep_days is None else keep_days
    db_path = settings.data_dir / "app.db"
    backup_dir = settings.data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    backup_path = backup_dir / f"app-{datetime.now().strftime('%Y-%m-%d')}.db"
    created = False
    if db_path.exists():
        with closing(sqlite3.connect(str(db_path))) as src:
            with closing(sqlite3.connect(str(backup_path))) as dst:
                src.backup(dst)
        created = True

    pruned = 0
    cutoff = time.time() - max(0, retention) * 86400
    for old_file in sorted(backup_dir.glob("app-*.db")):
        if old_file == backup_path and created:
            continue
        try:
            if old_file.stat().st_mtime < cutoff:
                old_file.unlink()
                pruned += 1
        except OSError:
            continue

    remaining = list(backup_dir.glob("app-*.db"))
    size_bytes = backup_path.stat().st_size if backup_path.exists() else 0
    return {
        "backup_path": str(backup_path) if backup_path.exists() else None,
        "size_bytes": size_bytes,
        "total_backups": len(remaining),
        "pruned": pruned,
    }


def cleanup_temp_caches(older_than_days: int | None = None) -> dict[str, int]:
    """Xoá file tạm trong cache/tmp và cache/projects/*/tmp quá older_than_days."""
    settings = get_settings()
    max_age_days = settings.tmp_cleanup_days if older_than_days is None else older_than_days
    cutoff = time.time() - max(0, max_age_days) * 86400

    tmp_roots: list[Path] = [settings.cache_dir / "tmp"]
    projects_dir = settings.cache_dir / "projects"
    if projects_dir.is_dir():
        tmp_roots.extend(p for p in projects_dir.glob("*/tmp") if p.is_dir())

    removed_files = 0
    freed_bytes = 0
    for root in tmp_roots:
        if not root.is_dir():
            continue
        for item in sorted(root.rglob("*"), reverse=True):
            try:
                if item.is_file():
                    stat = item.stat()
                    if stat.st_mtime <= cutoff:
                        item.unlink()
                        removed_files += 1
                        freed_bytes += stat.st_size
                elif item.is_dir() and not any(item.iterdir()):
                    item.rmdir()
            except OSError:
                continue

    return {"removed_files": removed_files, "freed_bytes": freed_bytes}


def get_disk_usage_report() -> dict[str, object]:
    """Measure data/, cache/, out/, cutroom_demos/ in MB/GB vs settings.disk_cap_gb."""
    settings = get_settings()
    cutroom_demos_dir = _resolve_cutroom_demos_dir(settings)
    disk_cap_gb = float(getattr(settings, "disk_cap_gb", 10.0))

    targets: dict[str, Path] = {
        "data": Path(settings.data_dir),
        "cache": Path(settings.cache_dir),
        "out": Path(settings.out_dir),
        "cutroom_demos": cutroom_demos_dir,
    }

    directories: dict[str, dict[str, object]] = {}
    total_bytes = 0
    for key, path in targets.items():
        size_bytes = _dir_size_bytes(path)
        total_bytes += size_bytes
        directories[key] = {
            "path": str(path),
            "bytes": size_bytes,
            "mb": round(size_bytes / (1024 * 1024), 2),
            "gb": round(size_bytes / (1024**3), 3),
        }

    total_mb = round(total_bytes / (1024 * 1024), 2)
    total_gb = round(total_bytes / (1024**3), 3)
    usage_pct = round((total_gb / disk_cap_gb) * 100, 2) if disk_cap_gb > 0 else 0.0
    return {
        "disk_cap_gb": disk_cap_gb,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "total_gb": total_gb,
        "usage_pct": usage_pct,
        "over_cap": total_gb > disk_cap_gb,
        "directories": directories,
    }


def _is_protected_master(path: Path, out_dir: Path, cache_dir: Path) -> bool:
    """Strictly preserve final_*.mp4 masters, out/ outputs, and cache/projects/*/assets/*."""
    if fnmatch.fnmatch(path.name, "final_*.mp4"):
        return True
    try:
        path.resolve().relative_to(out_dir.resolve())
        return True
    except ValueError:
        pass
    try:
        rel_cache = path.resolve().relative_to(cache_dir.resolve())
        parts = rel_cache.parts
        if len(parts) >= 4 and parts[0] == "projects" and parts[2] == "assets":
            return True
    except ValueError:
        pass
    return False


def _is_intermediate_artifact(path: Path) -> bool:
    """Return True if path matches intermediate/raw media patterns."""
    name = path.name
    if fnmatch.fnmatch(name, "final_*.mp4"):
        return False
    patterns = (
        "raw_*.mp4",
        "assembled_*.mp4",
        "clip_*.mp4",
        "*.wav",
        "shot_*.png",
        "cutroom_temp*",
    )
    if any(fnmatch.fnmatch(name, pat) for pat in patterns):
        return True
    return any(fnmatch.fnmatch(part, "cutroom_temp*") for part in path.parts)


def cleanup_intermediate_media(
    dry_run: bool = False,
    cache_max_age_days: int = 7,
) -> dict[str, object]:
    """Safely clean intermediate artifacts in cutroom_demos/ and cache/ while preserving final_*.mp4 and out/."""
    settings = get_settings()
    cache_dir = Path(settings.cache_dir)
    out_dir = Path(settings.out_dir)
    cutroom_demos_dir = _resolve_cutroom_demos_dir(settings)
    cutoff = time.time() - max(0, cache_max_age_days) * 86400

    removed_files = 0
    freed_bytes = 0
    preserved_final_count = 0
    by_root: dict[str, dict[str, int]] = {
        "cutroom_demos": {"removed_files": 0, "freed_bytes": 0},
        "cache": {"removed_files": 0, "freed_bytes": 0},
    }

    scan_roots: list[tuple[str, Path, bool]] = [
        ("cutroom_demos", cutroom_demos_dir, False),
        ("cache", cache_dir, True),
    ]

    for root_key, root_dir, allow_stale_cache in scan_roots:
        if not root_dir.is_dir():
            continue
        for item in sorted(root_dir.rglob("*"), reverse=True):
            try:
                if item.is_file():
                    if fnmatch.fnmatch(item.name, "final_*.mp4"):
                        preserved_final_count += 1
                        continue
                    if _is_protected_master(item, out_dir, cache_dir):
                        continue

                    should_remove = _is_intermediate_artifact(item)
                    if not should_remove and allow_stale_cache:
                        if item.stat().st_mtime <= cutoff:
                            should_remove = True

                    if should_remove:
                        size = item.stat().st_size
                        if not dry_run:
                            item.unlink()
                        removed_files += 1
                        freed_bytes += size
                        by_root[root_key]["removed_files"] += 1
                        by_root[root_key]["freed_bytes"] += size
                elif item.is_dir() and not dry_run and not any(item.iterdir()):
                    item.rmdir()
            except OSError:
                continue

    return {
        "dry_run": dry_run,
        "removed_files": removed_files,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "freed_gb": round(freed_bytes / (1024**3), 3),
        "preserved_final_count": preserved_final_count,
        "by_root": by_root,
    }


def get_maintenance_status() -> dict[str, object]:
    """Trả về thống kê sao lưu DB, dung lượng cache/out và ổ đĩa trống."""
    settings = get_settings()
    backup_dir = settings.data_dir / "backups"
    backups = (
        sorted(backup_dir.glob("app-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        if backup_dir.is_dir()
        else []
    )
    latest_backup_at = (
        datetime.fromtimestamp(backups[0].stat().st_mtime).isoformat(timespec="seconds")
        if backups
        else None
    )
    disk_target = settings.data_dir if settings.data_dir.exists() else PROJECT_ROOT
    free_disk_gb = round(shutil.disk_usage(disk_target).free / (1024**3), 2)
    return {
        "backup_count": len(backups),
        "latest_backup_at": latest_backup_at,
        "cache_mb": round(_dir_size_bytes(settings.cache_dir) / (1024 * 1024), 2),
        "out_mb": round(_dir_size_bytes(settings.out_dir) / (1024 * 1024), 2),
        "free_disk_gb": free_disk_gb,
        "backup_dir": str(backup_dir),
    }


def run_daily_maintenance() -> dict[str, object]:
    """Chạy sao lưu SQLite và dọn cache tạm hằng ngày."""
    backup = backup_sqlite_db()
    cleanup = cleanup_temp_caches()
    intermediate_cleanup = cleanup_intermediate_media(dry_run=False)
    return {
        "backup": backup,
        "cleanup": cleanup,
        "intermediate_cleanup": intermediate_cleanup,
        "status": get_maintenance_status(),
    }
