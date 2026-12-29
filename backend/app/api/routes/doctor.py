"""Kiểm tra môi trường: ffmpeg, khoá API, thư mục, font, nhạc."""

import platform
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

from fastapi import APIRouter

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.paths import CACHE_DIR, FONT_DIR, MUSIC_DIR, PROJECT_ROOT
from app.render.templates import resolve_font_for_language

router = APIRouter(tags=["doctor"])

MIN_FREE_GB = 2.0
AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".flac", ".ogg"}
FONT_SUFFIXES = {".ttf", ".otf"}


def _item(key: str, label: str, status: str, detail: str) -> dict[str, str]:
    return {"key": key, "label": label, "status": status, "detail": detail}


def _iter_existing(directory: Path) -> Iterator[Path]:
    return directory.iterdir() if directory.is_dir() else iter(())


def _rglob_existing(directory: Path) -> Iterator[Path]:
    return directory.rglob("*") if directory.is_dir() else iter(())


def _check_python() -> dict[str, str]:
    ok = sys.version_info[:2] == (3, 12)
    return _item(
        "python",
        "Python",
        "ok" if ok else "warn",
        f"{platform.python_version()} - đúng phiên bản khuyến nghị" if ok else "khuyến nghị 3.12.x",
    )


def _check_ffmpeg_binaries() -> list[dict[str, str]]:
    settings = get_settings()
    items = []
    binaries = (
        ("ffmpeg", settings.resolve_ffmpeg()),
        ("ffprobe", settings.resolve_ffprobe()),
    )
    for key, path in binaries:
        label = f"{key}.exe"
        if path.exists():
            items.append(_item(key, label, "ok", str(path)))
        elif on_path := shutil.which(key):
            items.append(_item(key, label, "ok", f"tìm thấy trong PATH: {on_path}"))
        else:
            items.append(_item(key, label, "fail", f"thiếu {path}"))
    return items


def _check_ffmpeg_capabilities() -> list[dict[str, str]]:
    if not get_settings().resolve_ffmpeg().exists():
        return []

    try:
        version = ff.ffmpeg_version()
    except ff.FFmpegError as exc:
        return [_item("ffmpeg_version", "Phiên bản ffmpeg", "fail", str(exc))]

    items = [_item("ffmpeg_version", "Phiên bản ffmpeg", "ok", version)]

    try:
        missing = [e for e in ff.REQUIRED_ENCODERS if e not in ff.available_encoders()]
    except ff.FFmpegError as exc:
        items.append(_item("encoders", "Encoder", "fail", str(exc)))
    else:
        items.append(
            _item(
                "encoders",
                "Encoder",
                "fail" if missing else "ok",
                f"thiếu: {', '.join(missing)}" if missing else ", ".join(ff.REQUIRED_ENCODERS),
            )
        )

    required_filters = (*ff.REQUIRED_FILTERS, *ff.STUDIO_FILTERS)
    try:
        installed_filters = ff.available_filters()
        missing = [f for f in required_filters if f not in installed_filters]
    except ff.FFmpegError as exc:
        items.append(_item("filters", "Filter", "fail", str(exc)))
    else:
        items.append(
            _item(
                "filters",
                "Filter",
                "fail" if missing else "ok",
                f"thiếu: {', '.join(missing)}" if missing else "đủ " + ", ".join(required_filters),
            )
        )

    return items


def _check_api_keys() -> list[dict[str, str]]:
    settings = get_settings()
    items = []
    for key, label, value, missing in (
        (
            "gemini",
            "Gemini API key",
            settings.gemini_api_key,
            "chưa có - cần để phân tích ảnh sản phẩm và viết kịch bản AI",
        ),
        (
            "pixabay",
            "Pixabay API key",
            settings.pixabay_api_key,
            "chưa có - nguồn clip chính, chế độ auto sẽ không tải được clip",
        ),
        (
            "coverr",
            "Coverr API key",
            settings.coverr_api_key,
            "chưa có - mất nguồn dự phòng khi Pixabay chạm hạn mức",
        ),
        (
            "pexels",
            "Pexels API key",
            settings.pexels_api_key,
            "chưa có - Pexels đang tạm dừng cấp key, provider này chỉ chạy khi có key",
        ),
    ):
        if value:
            items.append(_item(key, label, "ok", f"đã cấu hình ({len(value)} ký tự)"))
        else:
            items.append(_item(key, label, "warn", missing))
    return items


def _check_gdrive() -> dict[str, str]:
    found = shutil.which("gdrive")
    if found:
        return _item("gdrive", "Google Drive CLI (gdrive)", "ok", f"tìm thấy trong PATH: {found}")
    return _item(
        "gdrive",
        "Google Drive CLI (gdrive)",
        "warn",
        "chưa có gdrive trong PATH - bỏ qua lưu trữ tự động lên Google Drive",
    )


def _check_writable() -> dict[str, str]:
    settings = get_settings()
    targets = {"data": settings.data_dir, "cache": settings.cache_dir, "out": settings.out_dir}
    problems = []
    for name, directory in targets.items():
        try:
            directory.mkdir(parents=True, exist_ok=True)
            probe_file = directory / ".write_test"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink()
        except OSError as exc:
            problems.append(f"{name}: {exc}")

    if problems:
        return _item("writable", "Quyền ghi thư mục", "fail", "; ".join(problems))
    return _item("writable", "Quyền ghi thư mục", "ok", ", ".join(targets))


def _check_disk() -> dict[str, str]:
    free_gb = shutil.disk_usage(PROJECT_ROOT).free / 1024**3
    return _item(
        "disk",
        "Dung lượng còn trống",
        "ok" if free_gb >= MIN_FREE_GB else "warn",
        f"{free_gb:.1f} GB trên ổ {PROJECT_ROOT.drive}",
    )


def _check_fonts() -> dict[str, str]:
    fonts = sorted(p.name for p in _iter_existing(FONT_DIR) if p.suffix.lower() in FONT_SUFFIXES)
    if fonts:
        return _item("fonts", "Font tiếng Việt", "ok", ", ".join(fonts))
    return _item(
        "fonts",
        "Font tiếng Việt",
        "warn",
        f"{FONT_DIR} trống - cần font hỗ trợ dấu tiếng Việt (Be Vietnam Pro, Inter)",
    )


def _check_music() -> dict[str, str]:
    tracks = [p for p in _rglob_existing(MUSIC_DIR) if p.suffix.lower() in AUDIO_SUFFIXES]
    if tracks:
        return _item("music", "Kho nhạc nền", "ok", f"{len(tracks)} bài")
    return _item("music", "Kho nhạc nền", "warn", f"{MUSIC_DIR} trống - video sẽ không có âm thanh")


def _check_clips() -> dict[str, str]:
    clips_dir = CACHE_DIR / "clips"
    clips = [
        p
        for p in _iter_existing(clips_dir)
        if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}
    ]
    if clips:
        portrait = sum(1 for c in clips if _is_portrait(c))
        return _item("clips", "Kho clip dọc", "ok", f"{len(clips)} clip ({portrait} dọc)")
    return _item(
        "clips", "Kho clip dọc", "warn", f"{clips_dir} trống - chế độ auto cần clip để render"
    )


def _is_portrait(path: Path) -> bool:
    try:
        info = ff.probe(path)
        return info.width < info.height
    except ff.FFmpegError:
        return False


def _check_database() -> dict[str, str]:
    db = get_settings().data_dir / "app.db"
    if db.exists():
        return _item("database", "Database", "ok", f"{db} ({db.stat().st_size / 1024:.0f} KB)")
    return _item("database", "Database", "warn", "chưa khởi tạo")


def _check_youtube_oauth() -> dict[str, str]:
    settings = get_settings()
    secrets_path = settings.resolve_youtube_client_secrets()
    if secrets_path.exists():
        return _item("youtube_oauth", "YouTube OAuth", "ok", f"đã có {secrets_path}")
    return _item(
        "youtube_oauth",
        "YouTube OAuth",
        "warn",
        f"chưa có {secrets_path} - tải client_secrets.json từ Google Cloud để bật đăng YouTube",
    )


def _check_jp_font() -> dict[str, str]:
    font_path = resolve_font_for_language("BeVietnamPro-Bold", "ja")
    if "BeVietnamPro" not in font_path.name and font_path.exists():
        return _item("jp_font", "Font tiếng Nhật (JP)", "ok", str(font_path))
    return _item(
        "jp_font",
        "Font tiếng Nhật (JP)",
        "warn",
        f"chưa có NotoSansJP-Bold.ttf trong {FONT_DIR} hoặc font hệ thống tiếng Nhật",
    )


@router.get("/doctor")
def doctor() -> dict[str, object]:
    checks: list[dict[str, str]] = [
        _check_python(),
        *_check_ffmpeg_binaries(),
        *_check_ffmpeg_capabilities(),
        *_check_api_keys(),
        _check_gdrive(),
        _check_youtube_oauth(),
        _check_writable(),
        _check_disk(),
        _check_fonts(),
        _check_jp_font(),
        _check_music(),
        _check_clips(),
        _check_database(),
    ]

    if any(c["status"] == "fail" for c in checks):
        overall = "fail"
    elif any(c["status"] == "warn" for c in checks):
        overall = "warn"
    else:
        overall = "ok"

    return {
        "overall": overall,
        "project_root": str(PROJECT_ROOT),
        "checks": checks,
        "counts": {s: sum(1 for c in checks if c["status"] == s) for s in ("ok", "warn", "fail")},
    }


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
