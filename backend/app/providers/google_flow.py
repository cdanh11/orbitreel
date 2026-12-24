"""Google Flow provider (gflow-cli over Chrome CDP) with daily credit ceiling & safe fallback."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_LEDGER_LOCK = threading.Lock()
_PROBE_CACHE_TTL_S = 60.0
_AUTH_CACHE: dict[str, Any] = {"ts": 0.0, "cli": "", "val": (False, "")}
_CREDITS_CACHE: dict[str, Any] = {"ts": 0.0, "cli": "", "val": None}


@dataclass
class FlowAssetResult:
    """Outcome of a Google Flow image/video generation request."""

    ok: bool
    path: Path | None = None
    media_type: str = "image"
    credits_used: int = 0
    dry_run: bool = False
    fallback_reason: str = ""
    source: str = "google_flow"


def _today_key() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _resolve_ledger_path(ledger_path: Path | None = None) -> Path:
    if ledger_path is not None:
        return Path(ledger_path)
    return get_settings().data_dir / "flow_credits.json"


def _read_ledger_unlocked(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_ledger_unlocked(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def get_flow_credit_summary(ledger_path: Path | None = None) -> dict[str, Any]:
    """Return today's Flow credit usage (`date`, `limit`, `used`, `remaining`, `entries`)."""
    settings = get_settings()
    limit = max(0, int(settings.flow_daily_credit_limit))
    today = _today_key()
    path = _resolve_ledger_path(ledger_path)

    with _LEDGER_LOCK:
        data = _read_ledger_unlocked(path)
        day_rec = data.get(today)
        if not isinstance(day_rec, dict):
            used = 0
            entries: list[dict[str, Any]] = []
        else:
            used = max(0, int(day_rec.get("used", 0)))
            raw_entries = day_rec.get("entries", [])
            entries = list(raw_entries) if isinstance(raw_entries, list) else []

    remaining = max(0, limit - used)
    return {
        "date": today,
        "limit": limit,
        "used": used,
        "remaining": remaining,
        "entries": entries,
    }


def can_spend_flow_credits(cost: int, ledger_path: Path | None = None) -> bool:
    """Check whether `cost` credits fits within today's remaining Flow budget."""
    cost_i = max(0, int(cost))
    summary = get_flow_credit_summary(ledger_path=ledger_path)
    return (summary["used"] + cost_i) <= summary["limit"]


def record_flow_credits(
    cost: int,
    label: str = "veo",
    ledger_path: Path | None = None,
) -> dict[str, Any]:
    """Thread-safely record spent Flow credits into today's ledger and return updated summary."""
    settings = get_settings()
    limit = max(0, int(settings.flow_daily_credit_limit))
    cost_i = max(0, int(cost))
    today = _today_key()
    path = _resolve_ledger_path(ledger_path)

    with _LEDGER_LOCK:
        data = _read_ledger_unlocked(path)
        day_rec = data.get(today)
        if not isinstance(day_rec, dict):
            day_rec = {"used": 0, "entries": []}
        used = max(0, int(day_rec.get("used", 0))) + cost_i
        entries = (
            list(day_rec.get("entries", [])) if isinstance(day_rec.get("entries"), list) else []
        )
        entries.append(
            {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "label": str(label),
                "cost": cost_i,
            }
        )
        data[today] = {"used": used, "entries": entries}
        _write_ledger_unlocked(path, data)

    return {
        "date": today,
        "limit": limit,
        "used": used,
        "remaining": max(0, limit - used),
        "entries": entries,
    }


def _locate_gflow_binary() -> str:
    settings = get_settings()
    cli_name = (settings.flow_cli_bin or "gflow").strip() or "gflow"
    found = shutil.which(cli_name)
    if found:
        return found

    local_bin = Path.home() / ".local" / "bin"
    for candidate in (local_bin / f"{cli_name}.exe", local_bin / cli_name, local_bin / "gflow.exe"):
        if candidate.exists():
            return str(candidate)
    return ""


def _probe_cdp(port: int) -> bool:
    url = f"http://127.0.0.1:{int(port)}/json/version"
    try:
        with httpx.Client(timeout=1.5) as client:
            resp = client.get(url)
            return resp.status_code == 200 and bool(resp.text.strip())
    except Exception:
        return False


def _probe_gflow_auth(cli_path: str) -> tuple[bool, str]:
    """Check whether `gflow auth status` reports an active logged-in session (cached 60s)."""
    if not cli_path:
        return False, "gflow_cli_not_installed"
    now = time.monotonic()
    if _AUTH_CACHE["cli"] == cli_path and (now - float(_AUTH_CACHE["ts"])) < _PROBE_CACHE_TTL_S:
        return _AUTH_CACHE["val"]
    try:
        proc = subprocess.run(
            [cli_path, "auth", "status"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        res = (False, f"auth_probe_error: {exc}")
        _AUTH_CACHE.update({"ts": now, "cli": cli_path, "val": res})
        return res

    raw = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
    lowered = raw.lower()
    if proc.returncode != 0:
        res = (False, raw[:180] or f"auth_status_exit_{proc.returncode}")
    elif (
        "cookies_present: false" in lowered
        or "has no session" in lowered
        or "not signed in" in lowered
        or "expired" in lowered
    ):
        res = (False, raw[:180] or "gflow_auth_required")
    else:
        res = (True, raw.splitlines()[-1][:120] if raw else "authenticated")
    _AUTH_CACHE.update({"ts": now, "cli": cli_path, "val": res})
    return res


def _probe_live_credits(cli_path: str) -> int | None:
    """Query live Flow account credit balance via `gflow credits user` (cached 60s)."""
    if not cli_path:
        return None
    now = time.monotonic()
    if (
        _CREDITS_CACHE["cli"] == cli_path
        and (now - float(_CREDITS_CACHE["ts"])) < _PROBE_CACHE_TTL_S
    ):
        return _CREDITS_CACHE["val"]
    val: int | None = None
    try:
        proc = subprocess.run(
            [cli_path, "credits", "user"],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        if proc.returncode == 0:
            raw = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            m = re.search(r"Credits:\s*(\d+)", raw, flags=re.IGNORECASE)
            if m:
                val = int(m.group(1))
    except (subprocess.TimeoutExpired, OSError, ValueError):
        val = None
    _CREDITS_CACHE.update({"ts": now, "cli": cli_path, "val": val})
    return val


def check_flow_status(ledger_path: Path | None = None) -> dict[str, Any]:
    """Check Flow enablement, gflow binary installation, auth/CDP readiness, and daily budget."""
    settings = get_settings()
    enabled = bool(settings.flow_enabled)
    cli_path = _locate_gflow_binary()
    installed = bool(cli_path)
    cdp_port = int(settings.flow_cdp_port)
    auth_logged_in = _probe_gflow_auth(cli_path)[0] if (enabled and installed) else False
    cdp_connected = _probe_cdp(cdp_port) if (enabled and installed) else False
    live_credits = (
        _probe_live_credits(cli_path) if (enabled and installed and auth_logged_in) else None
    )
    summary = get_flow_credit_summary(ledger_path=ledger_path)

    reason = "ready"
    if not enabled:
        reason = "flow_disabled"
    elif not installed:
        reason = "gflow_cli_not_installed"
    elif not (auth_logged_in or cdp_connected):
        reason = "gflow_auth_required"
    elif summary["remaining"] <= 0:
        reason = "daily_credit_limit_reached"

    ready = bool(
        enabled and installed and (auth_logged_in or cdp_connected) and summary["remaining"] > 0
    )
    return {
        "enabled": enabled,
        "installed": installed,
        "cli_path": cli_path,
        "auth_logged_in": auth_logged_in,
        "cdp_connected": cdp_connected,
        "cdp_port": cdp_port,
        "daily_limit": summary["limit"],
        "used_today": summary["used"],
        "remaining_today": summary["remaining"],
        "live_account_credits": live_credits,
        "ready": ready,
        "reason": reason,
    }


def _extract_json_payload(stdout_txt: str) -> dict[str, Any] | None:
    """Parse final JSON object from potentially noisy gflow stdout (warning lines + result)."""
    raw = (stdout_txt or "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # Scan backwards from each newline-anchored '{' for the final multi-line JSON response
    for idx in range(len(raw) - 1, -1, -1):
        if raw[idx] == "{" and (idx == 0 or raw[idx - 1] in ("\n", "\r")):
            try:
                parsed = json.loads(raw[idx:])
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                continue
    return None


def _resolve_flow_project_id(cli_path: str, ledger_path: Path | None = None) -> str:
    """Return a reusable Flow project UUID (bypassing UI drift on scratch new-project clicks)."""
    settings = get_settings()
    explicit = (getattr(settings, "flow_project_id", "") or "").strip()
    if explicit:
        return explicit

    cache_dir = ledger_path.parent if ledger_path is not None else settings.data_dir
    cache_file = cache_dir / "flow_project_id.txt"
    if cache_file.exists():
        saved = cache_file.read_text(encoding="utf-8", errors="ignore").strip()
        if re.fullmatch(r"[0-9a-fA-F-]{16,64}", saved):
            return saved

    def _query_first_id() -> str:
        try:
            proc = subprocess.run(
                [cli_path, "project", "list", "--output", "id"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                for line in (proc.stdout or "").splitlines():
                    cand = line.strip()
                    if re.fullmatch(r"[0-9a-fA-F-]{16,64}", cand):
                        return cand
        except (subprocess.TimeoutExpired, OSError):
            pass
        return ""

    pid = _query_first_id()
    if not pid:
        try:
            subprocess.run(
                [cli_path, "data", "sync", "--names"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            pid = _query_first_id()
        except (subprocess.TimeoutExpired, OSError):
            pass

    if pid:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(pid, encoding="utf-8")
    return pid


def _run_gflow_command(
    args: list[str],
    out_file: Path,
    timeout_s: int,
    cdp_port: int,
    use_cdp: bool = False,
    project_cache_dir: Path | None = None,
) -> tuple[bool, str]:
    env = os.environ.copy()
    if use_cdp and cdp_port > 0:
        env.setdefault("GFLOW_CLI_CDP_URL", f"http://127.0.0.1:{int(cdp_port)}")
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=max(10, int(timeout_s)),
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "gflow_timeout"
    except OSError as exc:
        return False, f"gflow_exec_error: {exc}"

    payload = _extract_json_payload(proc.stdout or "")
    if isinstance(payload, dict) and project_cache_dir is not None:
        pid = str(payload.get("project_id") or "").strip()
        if re.fullmatch(r"[0-9a-fA-F-]{16,64}", pid):
            cache_file = project_cache_dir / "flow_project_id.txt"
            if not cache_file.exists():
                project_cache_dir.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(pid, encoding="utf-8")

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:240]
        return False, f"gflow_exit_{proc.returncode}: {detail}"

    if out_file.exists() and out_file.stat().st_size > 1024:
        return True, ""

    if isinstance(payload, dict):
        cand = (
            payload.get("local_path")
            or payload.get("path")
            or payload.get("file")
            or payload.get("out_file")
            or payload.get("output_path")
        )
        if not cand and isinstance(payload.get("images"), list) and payload["images"]:
            first_img = payload["images"][0]
            if isinstance(first_img, dict):
                cand = first_img.get("local_path") or first_img.get("path")
        if not cand and isinstance(payload.get("files"), list) and payload["files"]:
            cand = payload["files"][0]
        if not cand and isinstance(payload.get("media"), list) and payload["media"]:
            first_m = payload["media"][0]
            if isinstance(first_m, dict):
                cand = first_m.get("local_path") or first_m.get("path")
        if cand and Path(str(cand)).exists() and Path(str(cand)).stat().st_size > 1024:
            shutil.copyfile(str(cand), str(out_file))
            return True, ""

    return False, "gflow_empty_output"


def extract_last_frame(video_path: Path, dest_png: Path) -> Path:
    """Extract the crisp final frame from a video clip for seamless I2V chaining."""
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    for seek_flag in (["-sseof", "-0.15"], ["-ss", "0"]):
        cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            *seek_flag,
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-y",
            str(dest_png),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            if proc.returncode == 0 and dest_png.exists() and dest_png.stat().st_size > 1024:
                return dest_png
        except (subprocess.TimeoutExpired, OSError):
            continue
    raise RuntimeError(f"Failed to extract seed last frame from {video_path}")


def _generate_flow_asset(
    prompt: str,
    dest_dir: Path,
    media_type: str,
    aspect_ratio: str,
    cost: int,
    dry_run: bool,
    ledger_path: Path | None,
    initial_frame_path: Path | None = None,
) -> FlowAssetResult:
    clean_prompt = " ".join((prompt or "").split())[:600]
    if not clean_prompt:
        return FlowAssetResult(
            ok=False,
            media_type=media_type,
            dry_run=dry_run,
            fallback_reason="empty_prompt",
        )

    if initial_frame_path is not None and not Path(initial_frame_path).exists():
        return FlowAssetResult(
            ok=False,
            media_type=media_type,
            dry_run=dry_run,
            fallback_reason=f"missing_initial_frame: {initial_frame_path}",
        )

    if not can_spend_flow_credits(cost, ledger_path=ledger_path):
        return FlowAssetResult(
            ok=False,
            media_type=media_type,
            dry_run=dry_run,
            fallback_reason="daily_credit_limit_reached",
        )

    dest_dir.mkdir(parents=True, exist_ok=True)
    seed_tag = str(initial_frame_path) if initial_frame_path is not None else "t2v"
    digest = hashlib.sha1(
        f"{media_type}:{aspect_ratio}:{seed_tag}:{clean_prompt}".encode()
    ).hexdigest()[:12]
    ext = ".mp4" if media_type == "video" else ".png"
    out_file = dest_dir / f"flow_{media_type}_{digest}{ext}"

    if dry_run:
        return FlowAssetResult(
            ok=True,
            path=out_file,
            media_type=media_type,
            credits_used=cost,
            dry_run=True,
        )

    status = check_flow_status(ledger_path=ledger_path)
    if not status["enabled"]:
        return FlowAssetResult(ok=False, media_type=media_type, fallback_reason="flow_disabled")
    if not status["installed"]:
        return FlowAssetResult(
            ok=False, media_type=media_type, fallback_reason="gflow_cli_not_installed"
        )
    if not (status.get("auth_logged_in") or status.get("cdp_connected")):
        return FlowAssetResult(ok=False, media_type=media_type, fallback_reason=status["reason"])

    settings = get_settings()
    cli_path = str(status["cli_path"])
    aspect = aspect_ratio if aspect_ratio in ("9:16", "16:9", "1:1") else "9:16"
    cache_dir = ledger_path.parent if ledger_path is not None else settings.data_dir
    project_id = _resolve_flow_project_id(cli_path, ledger_path=ledger_path)

    if media_type == "video" and initial_frame_path is not None:
        cmd = [
            cli_path,
            "video",
            "i2v",
            "--initial-frame",
            str(initial_frame_path),
            clean_prompt,
            "--model",
            (getattr(settings, "flow_video_model", "") or "veo-lite").strip(),
            "--aspect",
            aspect if aspect in ("9:16", "16:9") else "9:16",
            "--count",
            "1",
            "--max-credits",
            str(max(10, int(cost))),
            "--out-file",
            str(out_file),
            "--json",
        ]
    elif media_type == "video":
        cmd = [
            cli_path,
            "video",
            "t2v",
            clean_prompt,
            "--model",
            (getattr(settings, "flow_video_model", "") or "veo-lite").strip(),
            "--aspect",
            aspect if aspect in ("9:16", "16:9") else "9:16",
            "--count",
            "1",
            "--max-credits",
            str(max(10, int(cost))),
            "--out-file",
            str(out_file),
            "--json",
        ]
    else:
        cmd = [
            cli_path,
            "image",
            "t2i",
            clean_prompt,
            "--model",
            (getattr(settings, "flow_image_model", "") or "nano2").strip(),
            "--aspect",
            aspect,
            "-n",
            "1",
            "--out-file",
            str(out_file),
            "--json",
        ]
    if project_id:
        cmd.extend(["--project", project_id])

    ok, err_reason = _run_gflow_command(
        cmd,
        out_file=out_file,
        timeout_s=int(settings.flow_timeout_s),
        cdp_port=int(settings.flow_cdp_port),
        use_cdp=bool(status.get("cdp_connected") and not status.get("auth_logged_in")),
        project_cache_dir=cache_dir,
    )
    if not ok:
        out_file.unlink(missing_ok=True)
        logger.warning("Google Flow %s fallback (%s)", media_type, err_reason)
        return FlowAssetResult(
            ok=False,
            media_type=media_type,
            fallback_reason=err_reason,
        )

    label = "veo" if media_type == "video" else "imagen"
    record_flow_credits(cost, label=label, ledger_path=ledger_path)
    return FlowAssetResult(
        ok=True,
        path=out_file,
        media_type=media_type,
        credits_used=cost,
        dry_run=False,
    )


def generate_flow_video(
    prompt: str,
    dest_dir: Path,
    aspect_ratio: str = "9:16",
    dry_run: bool = False,
    ledger_path: Path | None = None,
) -> FlowAssetResult:
    """Generate a 9:16 video clip via Google Flow Veo, enforcing daily credit ceiling."""
    cost = max(0, int(get_settings().flow_veo_credit_cost))
    return _generate_flow_asset(
        prompt=prompt,
        dest_dir=dest_dir,
        media_type="video",
        aspect_ratio=aspect_ratio,
        cost=cost,
        dry_run=dry_run,
        ledger_path=ledger_path,
    )


def generate_flow_video_i2v(
    prompt: str,
    initial_frame_path: Path,
    dest_dir: Path,
    aspect_ratio: str = "9:16",
    dry_run: bool = False,
    ledger_path: Path | None = None,
) -> FlowAssetResult:
    """Continue seamlessly from a seed frame via `gflow video i2v` using Veo."""
    cost = max(0, int(get_settings().flow_veo_credit_cost))
    return _generate_flow_asset(
        prompt=prompt,
        dest_dir=dest_dir,
        media_type="video",
        aspect_ratio=aspect_ratio,
        cost=cost,
        dry_run=dry_run,
        ledger_path=ledger_path,
        initial_frame_path=Path(initial_frame_path),
    )


def generate_flow_image(
    prompt: str,
    dest_dir: Path,
    aspect_ratio: str = "9:16",
    dry_run: bool = False,
    ledger_path: Path | None = None,
) -> FlowAssetResult:
    """Generate a 9:16 image via Google Flow Imagen, enforcing daily credit ceiling."""
    cost = max(0, int(get_settings().flow_image_credit_cost))
    return _generate_flow_asset(
        prompt=prompt,
        dest_dir=dest_dir,
        media_type="image",
        aspect_ratio=aspect_ratio,
        cost=cost,
        dry_run=dry_run,
        ledger_path=ledger_path,
    )
