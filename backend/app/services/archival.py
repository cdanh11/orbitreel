"""Archive expired local MP4 outputs to Google Drive using the gdrive CLI."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Channel, Output

logger = logging.getLogger(__name__)


def _extract_json(stdout: str) -> Any:
    text = (stdout or "").strip()
    if not text:
        return {}
    return json.loads(text)


def _extract_id(payload: Any) -> str | None:
    if isinstance(payload, dict):
        if isinstance(payload.get("id"), str) and payload["id"]:
            return payload["id"]
        file_obj = payload.get("file")
        if isinstance(file_obj, dict) and isinstance(file_obj.get("id"), str):
            return file_obj["id"]
    if isinstance(payload, list) and payload:
        return _extract_id(payload[0])
    return None


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("files", "items", "results"):
            val = payload.get(key)
            if isinstance(val, list):
                return [item for item in val if isinstance(item, dict)]
    return []


def _gdrive_bin() -> str:
    """Resolve gdrive binary respecting exact PATH directory order (shim .cmd before raw .exe)."""
    which_hit = shutil.which("gdrive")
    if which_hit and not Path(which_hit).is_file():
        return which_hit
    path_env = os.environ.get("PATH", "")
    for raw_dir in path_env.split(os.pathsep):
        d = raw_dir.strip().strip('"')
        if not d:
            continue
        base = Path(d)
        for name in ("gdrive.cmd", "gdrive.exe", "gdrive.bat", "gdrive"):
            candidate = base / name
            if candidate.is_file():
                return str(candidate)
    return which_hit or "gdrive"


def check_gdrive_auth() -> tuple[bool, str]:
    """Check whether gdrive CLI is installed and connected."""
    gdrive_bin = _gdrive_bin()
    try:
        quota_proc = subprocess.run(
            [gdrive_bin, "readonly", "quota"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except FileNotFoundError:
        return False, "gdrive CLI chưa được cài đặt"
    except Exception as exc:
        return False, f"Không kiểm tra được gdrive CLI: {exc}"

    quota_text = f"{quota_proc.stdout or ''} {quota_proc.stderr or ''}".lower()
    if quota_proc.returncode == 0 and ("used:" in quota_text or "limit:" in quota_text):
        return True, "Đã kết nối Google Drive"

    try:
        proc = subprocess.run(
            [gdrive_bin, "auth", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except FileNotFoundError:
        return False, "gdrive CLI chưa được cài đặt"
    except Exception as exc:
        return False, f"Không kiểm tra được gdrive CLI: {exc}"

    raw_out = (proc.stdout or "").strip()
    raw_err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        return False, raw_err or raw_out or f"gdrive auth status lỗi (code {proc.returncode})"

    try:
        data = _extract_json(raw_out)
        if isinstance(data, dict) and "authenticated" in data:
            if data["authenticated"]:
                return True, "Đã đăng nhập Google Drive"
            return False, "Chưa đăng nhập Google Drive (chạy gdrive auth login)"
    except Exception:
        pass

    lowered = f"{raw_out} {raw_err}".lower()
    if "not logged in" in lowered or "unauthenticated" in lowered:
        return False, "Chưa đăng nhập Google Drive (chạy gdrive auth login)"
    if "authenticated" in lowered or "logged in" in lowered:
        return True, "Đã đăng nhập Google Drive"
    return False, raw_out or raw_err or "Không xác định được trạng thái đăng nhập gdrive"


def _run_gdrive(args: list[str], timeout: int = 300) -> Any:
    cmd = [_gdrive_bin(), *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"gdrive {' '.join(args[:2])} thất bại: {detail}")
    try:
        return _extract_json(proc.stdout)
    except Exception as exc:
        raise RuntimeError(f"gdrive trả về JSON không hợp lệ: {exc}") from exc


def _compute_md5(file_path: Path) -> str:
    digest = hashlib.md5()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_meta_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        file_obj = payload.get("file")
        if isinstance(file_obj, dict):
            return file_obj
        return payload
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return _extract_meta_dict(payload[0])
    return {}


def _verify_drive_upload(file_id: str, mp4_path: Path) -> None:
    """Verify uploaded Drive file size and/or md5Checksum against local MP4."""
    meta_res = _run_gdrive(["readonly", "info", file_id, "--json"], timeout=60)
    meta = _extract_meta_dict(meta_res)
    if not meta:
        raise RuntimeError(f"Drive metadata trống cho {mp4_path.name} ({file_id})")

    raw_size = meta.get("size")
    if raw_size is None:
        raw_size = meta.get("sizeBytes")
    raw_md5 = meta.get("md5Checksum") or meta.get("md5")

    if raw_size is None and not raw_md5:
        raise RuntimeError(
            f"Drive metadata thiếu size và md5Checksum cho {mp4_path.name} ({file_id})"
        )

    if raw_size is not None:
        try:
            remote_size = int(raw_size)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(
                f"Drive metadata size không hợp lệ ({raw_size!r}) cho {mp4_path.name}"
            ) from exc
        local_size = mp4_path.stat().st_size
        if remote_size != local_size:
            raise RuntimeError(
                f"Drive size mismatch cho {mp4_path.name}: local={local_size}, remote={remote_size}"
            )

    if raw_md5:
        local_md5 = _compute_md5(mp4_path)
        remote_md5 = str(raw_md5).strip().lower()
        if remote_md5 != local_md5.lower():
            raise RuntimeError(
                f"Drive md5Checksum mismatch cho {mp4_path.name}: "
                f"local={local_md5}, remote={remote_md5}"
            )


def _find_or_create_folder(name: str, parent_id: str | None = None) -> str:
    search_args = [
        "readonly",
        "search",
        "--name-exact",
        name,
        "--type",
        "folder",
        "--json",
    ]
    if parent_id:
        search_args.extend(["--parent-id", parent_id])
    res = _run_gdrive(search_args, timeout=60)
    for item in _extract_items(res):
        folder_id = item.get("id")
        if isinstance(folder_id, str) and folder_id:
            return folder_id

    mkdir_args = ["mutate", "mkdir", name, "--json"]
    if parent_id:
        mkdir_args.extend(["--parent", parent_id])
    created = _run_gdrive(mkdir_args, timeout=60)
    folder_id = _extract_id(created)
    if not folder_id:
        raise RuntimeError(f"Không lấy được folder ID khi tạo thư mục '{name}'")
    return folder_id


def _find_expired_candidates(
    session: Session,
    retention_days: int,
) -> list[tuple[Output, Channel | None, Path]]:
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    rows = session.scalars(
        select(Output)
        .where(Output.created_at <= cutoff, Output.archived_at.is_(None))
        .order_by(Output.created_at.asc())
    ).all()

    candidates: list[tuple[Output, Channel | None, Path]] = []
    for output in rows:
        if not output.path:
            continue
        mp4_path = Path(output.path)
        if not mp4_path.is_file():
            continue
        channel = session.get(Channel, output.channel_id)
        candidates.append((output, channel, mp4_path))
    return candidates


def _candidate_dict(output: Output, channel: Channel | None, mp4_path: Path) -> dict[str, Any]:
    return {
        "output_id": output.id,
        "path": str(mp4_path),
        "filename": mp4_path.name,
        "channel_id": output.channel_id,
        "channel_slug": channel.slug if channel else f"channel-{output.channel_id}",
        "created_at": output.created_at.isoformat(),
        "size_bytes": mp4_path.stat().st_size,
    }


def get_archival_status(
    session: Session,
    retention_days: int | None = None,
) -> dict[str, Any]:
    """Return archival statistics and gdrive readiness."""
    settings = get_settings()
    days = (
        retention_days
        if retention_days is not None
        else getattr(settings, "local_retention_days", 7)
    )
    total_outputs = session.scalar(select(func.count()).select_from(Output)) or 0
    archived_count = (
        session.scalar(
            select(func.count()).select_from(Output).where(Output.archived_at.is_not(None))
        )
        or 0
    )
    candidates = _find_expired_candidates(session, days)
    candidate_dicts = [_candidate_dict(o, c, p) for o, c, p in candidates]
    pending_bytes = sum(item["size_bytes"] for item in candidate_dicts)

    gdrive_bin = shutil.which("gdrive")
    gdrive_auth, gdrive_detail = check_gdrive_auth()

    return {
        "retention_days": days,
        "archive_folder": getattr(settings, "gdrive_archive_folder", "video-tool-archive"),
        "total_outputs": total_outputs,
        "archived_count": archived_count,
        "pending_archival_count": len(candidate_dicts),
        "pending_bytes": pending_bytes,
        "gdrive_available": gdrive_bin is not None,
        "gdrive_authenticated": gdrive_auth,
        "gdrive_detail": gdrive_detail,
        "candidates": candidate_dicts,
    }


def archive_expired_outputs(
    session: Session,
    retention_days: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Archive outputs older than retention_days to Google Drive and remove local MP4s.

    Thumbnails (.jpg) are preserved on disk. If gdrive is missing or unauthenticated,
    no local files are deleted.
    """
    settings = get_settings()
    days = (
        retention_days
        if retention_days is not None
        else getattr(settings, "local_retention_days", 7)
    )
    candidates = _find_expired_candidates(session, days)
    candidate_dicts = [_candidate_dict(o, c, p) for o, c, p in candidates]

    result: dict[str, Any] = {
        "dry_run": dry_run,
        "retention_days": days,
        "found": len(candidates),
        "archived": 0,
        "skipped": 0,
        "archived_ids": [],
        "errors": [],
        "candidates": candidate_dicts,
    }

    if dry_run or not candidates:
        return result

    auth_ok, auth_detail = check_gdrive_auth()
    if not auth_ok:
        logger.warning("Bỏ qua lưu trữ Drive: %s", auth_detail)
        result["skipped"] = len(candidates)
        result["errors"].append(auth_detail)
        return result

    folder_name = getattr(settings, "gdrive_archive_folder", "video-tool-archive")
    preset_root_id = getattr(settings, "gdrive_archive_folder_id", "") or ""
    try:
        root_folder_id = preset_root_id or _find_or_create_folder(folder_name)
    except Exception as exc:
        logger.warning("Không tìm/tạo được thư mục gốc Drive '%s': %s", folder_name, exc)
        result["skipped"] = len(candidates)
        result["errors"].append(str(exc))
        return result

    date_folder_cache: dict[str, str] = {}
    channel_folder_cache: dict[tuple[str, str], str] = {}

    for output, channel, mp4_path in candidates:
        date_str = output.created_at.strftime("%Y-%m-%d")
        channel_slug = channel.slug if channel else f"channel-{output.channel_id}"
        try:
            date_folder_id = date_folder_cache.get(date_str)
            if not date_folder_id:
                date_folder_id = _find_or_create_folder(date_str, parent_id=root_folder_id)
                date_folder_cache[date_str] = date_folder_id

            cache_key = (date_str, channel_slug)
            target_folder_id = channel_folder_cache.get(cache_key)
            if not target_folder_id:
                target_folder_id = _find_or_create_folder(channel_slug, parent_id=date_folder_id)
                channel_folder_cache[cache_key] = target_folder_id

            upload_res = _run_gdrive(
                ["mutate", "upload", str(mp4_path), "--parent", target_folder_id, "--json"],
                timeout=600,
            )
            file_id = _extract_id(upload_res)
            if not file_id:
                raise RuntimeError(f"Upload thành công nhưng không có file ID cho {mp4_path.name}")

            _verify_drive_upload(file_id, mp4_path)

            url_res = _run_gdrive(["readonly", "url", file_id, "--json"], timeout=60)
            drive_url = None
            if isinstance(url_res, dict):
                drive_url = url_res.get("url") or url_res.get("webViewLink")
            if not drive_url:
                drive_url = f"https://drive.google.com/file/d/{file_id}/view"

            output.drive_file_id = file_id
            output.drive_url = drive_url
            output.archived_at = datetime.utcnow()
            session.commit()

            # Only remove local MP4 after DB commit succeeds; keep thumbnail (.jpg).
            mp4_path.unlink(missing_ok=True)
            result["archived"] += 1
            result["archived_ids"].append(output.id)
            logger.info("Đã lưu trữ output %s lên Drive (%s)", output.id, file_id)
        except Exception as exc:
            session.rollback()
            logger.warning("Lỗi lưu trữ output %s: %s", output.id, exc)
            result["skipped"] += 1
            result["errors"].append(f"Output #{output.id}: {exc}")

    return result
