# OrbitReel — Automated 2-Channel ASMR & AI Entertainment Studio (`US` & `JP`)

**OrbitReel** là xưởng sản xuất và tự động xuất bản video ngắn (`9:16`, `1080×1920`, `60 FPS`) chạy cục bộ trên Windows, vận hành **bộ não 30 chủ đề × chu kỳ tự tiến hóa 10 ngày (3 video/ngày/kênh)** cho **2 kênh YouTube thật (`US` & `JP`)**.

> **Kế hoạch `v5.0`:** Xem [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) và chi tiết 30 chủ đề + lịch 10 ngày tại [docs/CONTENT_BRAIN_30_TOPICS.md](docs/CONTENT_BRAIN_30_TOPICS.md).

---

## Hai kênh đang vận hành & Năm Engine Families (30 Chủ đề)

| Mã | Kênh | Thị trường | Handle | Nhịp mục tiêu (`v5.0`) |
| :--- | :--- | :--- | :--- | :--- |
| **`B1`** | **US ASMR & AI Shorts** | `US` (`en`) | `@noisewhite-p2b` | `3` video/ngày (`07:00 / 13:00 / 19:00` + đệm 18h) |
| **`B3`** | **JP Mindful & ASMR** | `JP` (`ja`) | `@izkazu` | `3` video/ngày (lệch pha +5 ngày, thang âm `hirajoshi_jp`) |

1. **`exponential_arena` (`#01–#07`):** Bóng nhân đôi/quá tải lên **1.024–2.048 vật thể**, phá 12 vòng kính, bóng phình to, siêu thanh Mach 5, đảo trọng lực (`60 FPS`, \$0 API).
2. **`material_fluid_lab` (`#08–#14`):** Thang **độ mềm `0% · 10% · 25% · 50% · 80% · 100%`**, thả nguyên tố vào **Mật ong / Nước / Cát / Nitơ lỏng / Dung nham**, đua độ nhớt, máy ép thủy lực 2D.
3. **`map_cascade_engine` (`#15–#20`):** Plinko 2D + Golden `10x`, Bảng Galton `1.024` hạt, 16 Con lắc sóng pha, Thác cát 8 lớp màu kết tinh, Domino xoắn ốc, bi nảy đàn Xylophone.
4. **`arcade_territory_2d` (`#21–#25`):** Block Breaker phá tranh pixel, Territory War 4 góc lật ô, Marble Race 6 màu, Laser chuỗi gương, gọt lớp cầu đa sắc.
5. **`ai_visual_foley_asmr` (`#26–#30`, Phase 5D):** **Glass Fruit Cutting** (cắt trái cây pha lê), **Cozy Midnight Cooking ASMR (2D Anime)**, **Voxel/Roblox Mini-Story**, **Impossible Material Slime/Jam**, **Diorama Build** — khóa **Style Bible**, qua **Gemini Vision Gatekeeper (`>= 80/100`)** và đồng bộ **Foley ASMR**.

Mọi video đều tuân thủ **Luật 3 hồi (Hook → Leo thang → Act 3 Bùng nổ kết thúc)** và cuối mỗi chu kỳ 10 ngày bộ não tự phân loại **Top 10 Evolve / 10 Remix / 10 Replace** dựa trên YouTube Analytics. *(Các luồng Affiliate/Dropship/Inbox/Slideshow stock cũ và 5 kênh thừa được soft-hide cho Phase 6.)*

---

## Yêu cầu hệ thống

| Thành phần | Phiên bản | Ghi chú |
| :--- | :--- | :--- |
| Hệ điều hành | Windows 10/11 x64 | Dùng `setup.bat`, `start.bat`, `scripts/install-autostart.ps1` |
| [uv](https://docs.astral.sh/uv/) | `0.13+` | Quản lý Python 3.12 và `backend/.venv` |
| Python | `3.12.x` | `numpy`, `pillow`, `fastapi`, `sqlalchemy`, `alembic`, `google-genai`, `google-api-python-client`, `edge-tts`, `apscheduler` |
| Node.js | `20.19+` / `22+` | Frontend React 19 + Vite + TypeScript + Tailwind 4 |
| `ffmpeg` & `ffprobe` | Bản static có `libx264`, `aac`, `loudnorm` | `scripts/install-ffmpeg.ps1` tải về `tools/` |

---

## Cài đặt & Khởi chạy hằng ngày

### 1. Cài đặt lần đầu
```bat
setup.bat
```
Sao chép `.env.example` thành `.env` ở thư mục gốc (`d:\Projects\video-tool\.env`). Đặt file Google OAuth client (`client_secrets.json`) vào `data/oauth/client_secrets.json` (xem `.gitignore` — **không commit bí mật**).

### 2. Chạy thủ công
```bat
start.bat
```
- **Backend FastAPI:** `http://127.0.0.1:8000` (tự chạy `python -m app.bootstrap` để migrate & seed trước khi bật Uvicorn + APScheduler).
- **Frontend UI (Obsidian Studio Pro):** `http://localhost:5173`.

### 3. Bật tự động cùng Windows (tùy chọn)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
```
Gỡ khi không cần: `scripts\uninstall-autostart.ps1`.

---

## Biến môi trường (`.env`)

| Nhóm | Biến | Ý nghĩa |
| :--- | :--- | :--- |
| Gemini AI | `GEMINI_API_KEY`, `GEMINI_API_KEYS`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL` | Interactions API cho kịch bản, Research Brain & Vision Critic |
| YouTube OAuth | `YOUTUBE_CLIENT_SECRETS_PATH`, `YOUTUBE_OAUTH_REDIRECT_URI` | Mặc định `data/oauth/client_secrets.json` và `http://127.0.0.1:8000/api/youtube/oauth-callback` |
| Tự duyệt & Đệm đăng | `AUTO_APPROVE_QA_THRESHOLD`, `AUTO_APPROVE_SAFETY_THRESHOLD`, `SCHEDULED_BUFFER_HOURS` | Mặc định `90`, `90`, `18` giờ |
| Lưu trữ Google Drive | `LOCAL_RETENTION_DAYS`, `GDRIVE_ARCHIVE_FOLDER` | Mặc định giữ local `7` ngày rồi đẩy lên Drive lúc `03:00` |
| Stock / Audio dự phòng | `PIXABAY_API_KEY`, `COVERR_API_KEY`, `PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY`, `FREESOUND_API_KEY` | Dùng bổ sung khi cần media ngoài |
| Webhook báo cáo | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`, `DAILY_DIGEST_HOUR` | Gửi Daily Digest lúc `07:00` |

---

## Cấu trúc repository

```text
backend/
  app/
    ai/             gemini.py, analyzer.py, scripter.py, editorial.py (+ Phase 5C: research.py, vision_critic.py)
    api/routes/     automation, channels, clips, commerce, dashboard, doctor, jobs, mcn, music, outputs, projects, schedules, youtube
    core/           paths.py, config.py, db.py, ffmpeg.py, logging
    models/         automation.py, commerce.py, content.py, mcn.py, production.py, project.py
    providers/      ai_image.py, audio_providers.py, coverr.py, openverse.py, pexels.py, pixabay*.py, sourcing.py, wikimedia.py
    publishers/     base.py, youtube.py (OAuth 2.0 PKCE + Scheduled Upload + Sync), social_adapters.py
    render/         physics_asmr.py (60fps ASMR + 48kHz audio), scene_pipeline.py, qa.py, thumbnail.py, tts.py, templates.py, pipeline.py
    services/       studio.py, scheduler.py, archival.py, maintenance.py, mcn.py, digest.py, trends.py, commerce.py, sfx.py, audio_library.py, seed.py
  migrations/       Alembic SQLite migrations
  tests/            Suite kiểm thử pytest
frontend/
  src/
    components/     CommandPalette, PageShell, StealthContext, ToastProvider, Icons, ui, studio/*
    lib/            api.ts, format.ts, useDoctor.ts
    pages/          DashboardPage, StudioPage, AutomationPage, AnalyticsPage, CommentsPage, SettingsPage, ChannelsPage, OutputsPage, ...
data/               app.db, backups/, oauth/ (gitignored)
out/                Video .mp4 & thumbnail .jpg xuất xưởng theo ngày/kênh
docs/               MASTER_PLAN.md, ARCHITECTURE.md, API.md, DATA_MODEL.md, DECISIONS.md, TESTING.md, TROUBLESHOOTING.md
```

---

## Tài liệu liên quan

- [docs/CONTENT_BRAIN_30_TOPICS.md](docs/CONTENT_BRAIN_30_TOPICS.md) — Danh mục 30 chủ đề, Ma trận Remix, Lịch 10 ngày & Bộ não tự tiến hóa
- [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) — Kế hoạch tổng thể v5.0 (`Phase 5A → 5E`)
- [ROADMAP.md](ROADMAP.md) — Lộ trình từ Phase 0–4 (đã xong) đến Phase 5 (`v5.0`)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Kiến trúc Backend/Frontend & luồng xử lý thực tế
- [docs/DECISIONS.md](docs/DECISIONS.md) — Các quyết định kỹ thuật (ADR-001 → ADR-024)
- [docs/API.md](docs/API.md) — Tham chiếu các nhóm endpoint `/api/*`
- [docs/DATA_MODEL.md](docs/DATA_MODEL.md) — Mô hình dữ liệu SQLite + Alembic
- [docs/TESTING.md](docs/TESTING.md) & [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — Kiểm thử và xử lý sự cố
- [SECURITY.md](SECURITY.md) — Quy tắc bảo mật cục bộ & OAuth
