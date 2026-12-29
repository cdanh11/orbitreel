"""Chạy migration rồi seed dữ liệu mẫu nếu database còn trống."""

import sys

from alembic import command as alembic_command
from alembic.config import Config

from app.core.db import SessionLocal
from app.core.logging import configure_logging
from app.core.paths import BACKEND_DIR
from app.services.seed import seed_if_empty, seed_local_media


def _safe_stdout() -> None:
    """Console Windows mặc định dùng cp1252, in tiếng Việt sẽ crash."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def migrate() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_command.upgrade(cfg, "head")


def bootstrap() -> None:
    _safe_stdout()
    configure_logging(json_logs=False)
    migrate()
    with SessionLocal() as session:
        created = seed_if_empty(session)
        media = seed_local_media(session)
    print(
        f"bootstrap xong, kênh được seed: {created}, "
        f"clip thêm mới: {media['clips']}, nhạc thêm mới: {media['music']}"
    )


if __name__ == "__main__":
    bootstrap()
