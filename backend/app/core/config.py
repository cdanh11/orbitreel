import glob
import os
import shutil
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import (
    CACHE_DIR,
    DATA_DIR,
    EXPLAINER_ENGINE_DIR,
    INBOX_DIR,
    MUSIC_DIR,
    OAUTH_DIR,
    OUT_DIR,
    PROJECT_ASSETS_DIR,
    PROJECT_ROOT,
    SFX_DIR,
    TOOLS_DIR,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "OrbitReel"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    frontend_origin: str = "http://localhost:5173"

    pexels_api_key: str = ""
    pixabay_api_key: str = ""
    coverr_api_key: str = ""
    freesound_api_key: str = ""
    unsplash_access_key: str = ""

    gemini_api_key: str = ""
    gemini_api_keys: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    ai_image_fallback_enabled: bool = True

    flow_enabled: bool = False
    flow_cli_bin: str = "gflow"
    flow_cdp_port: int = 9222
    flow_daily_credit_limit: int = 50
    flow_video_model: str = "veo-lite"
    flow_image_model: str = "nano2"
    flow_project_id: str = ""
    flow_veo_credit_cost: int = 10
    flow_image_credit_cost: int = 0
    flow_timeout_s: int = 240

    local_retention_days: int = 7
    gdrive_archive_folder: str = "video-tool-archive"
    gdrive_archive_folder_id: str = ""

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    discord_webhook_url: str = ""
    daily_digest_hour: int = 7

    oauth_dir: Path = OAUTH_DIR
    youtube_client_secrets_path: Path | None = None
    youtube_oauth_redirect_uri: str = "http://127.0.0.1:8000/api/youtube/oauth-callback"
    auto_approve_qa_threshold: int = 90
    auto_approve_safety_threshold: int = 90
    scheduled_buffer_hours: int = 18

    public_base_url: str = "http://127.0.0.1:8000"
    db_backup_keep_days: int = 14
    tmp_cleanup_days: int = 3
    social_publish_enabled: bool = False
    experiment_upload_dry_run: bool = True
    commerce_auto_inject: bool = False
    api_auth_token: str = ""
    allow_insecure_dev: bool = False
    max_upload_mb: int = 200
    disk_cap_gb: float = 10.0
    meta_access_token: str = ""
    meta_page_id: str = ""
    instagram_business_id: str = ""
    tiktok_access_token: str = ""
    x_bearer_token: str = ""

    ffmpeg_path: Path | None = None
    ffprobe_path: Path | None = None

    data_dir: Path = DATA_DIR
    cache_dir: Path = CACHE_DIR
    out_dir: Path = OUT_DIR
    music_dir: Path = MUSIC_DIR
    tools_dir: Path = TOOLS_DIR
    inbox_dir: Path = INBOX_DIR
    sfx_dir: Path = SFX_DIR
    project_assets_dir: Path = PROJECT_ASSETS_DIR

    explainer_engine_dir: Path = EXPLAINER_ENGINE_DIR
    explainer_chrome_path: str = ""
    explainer_max_repair_attempts: int = 3
    explainer_render_timeout_s: int = 420
    enable_legacy_renderers: bool = False

    default_voice: str = Field(default="vi-VN-NamMinhNeural")
    tts_enabled: bool = True
    scheduler_api_key: str = Field(default="")
    log_json: bool = Field(default=True)

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'app.db').as_posix()}"

    def resolve_ffmpeg(self) -> Path:
        return self._resolve_binary("ffmpeg", self.ffmpeg_path)

    def resolve_ffprobe(self) -> Path:
        return self._resolve_binary("ffprobe", self.ffprobe_path)

    def resolve_youtube_client_secrets(self) -> Path:
        if self.youtube_client_secrets_path:
            return Path(self.youtube_client_secrets_path)
        return self.oauth_dir / "client_secrets.json"

    def resolve_explainer_chrome(self) -> str:
        """Resolve a local Chrome/Chromium/Edge executable for headless Playwright rendering."""
        for explicit in (self.explainer_chrome_path, os.environ.get("CHROME_PATH", "")):
            candidate = (explicit or "").strip()
            if not candidate:
                continue
            if Path(candidate).is_file():
                return candidate
            found = shutil.which(candidate)
            if found:
                return found

        playwright_roots = [
            Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""))
            if os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
            else None,
            Path.home() / "AppData" / "Local" / "ms-playwright",
        ]
        seen_roots: set[Path] = set()
        for root in playwright_roots:
            if root is None or root in seen_roots:
                continue
            seen_roots.add(root)
            for pattern in (
                str(root / "chromium-*" / "chrome-win64" / "chrome.exe"),
                str(root / "chromium-*" / "chrome-win" / "chrome.exe"),
            ):
                matches = sorted(glob.glob(pattern), reverse=True)
                for match in matches:
                    if Path(match).is_file():
                        return match

        windows_browsers = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            str(
                Path.home()
                / "AppData"
                / "Local"
                / "Google"
                / "Chrome"
                / "Application"
                / "chrome.exe"
            ),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for path_str in windows_browsers:
            if Path(path_str).is_file():
                return path_str

        for binary in ("chrome", "chromium", "msedge"):
            found = shutil.which(binary)
            if found:
                return found

        return ""

    def _resolve_binary(self, name: str, override: Path | None) -> Path:
        """Ưu tiên biến môi trường, rồi tools/, rồi PATH (dùng cho Docker/Linux)."""
        if override:
            return Path(override)
        candidates = (self.tools_dir / f"{name}.exe", self.tools_dir / name)
        for candidate in candidates:
            if candidate.exists():
                return candidate
        found = shutil.which(name)
        if found:
            return Path(found)
        return self.tools_dir / f"{name}.exe"


@lru_cache
def get_settings() -> Settings:
    return Settings()
