# Nhật ký thay đổi

Định dạng theo [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), phiên bản theo
[Semantic Versioning](https://semver.org/lang/vi/).

---

## [Unreleased — v5.0 Planning]

### Định hướng & Tài liệu mới
- Viết mới [docs/CONTENT_BRAIN_30_TOPICS.md](docs/CONTENT_BRAIN_30_TOPICS.md), nâng cấp [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) và đồng bộ [README.md](README.md), [ROADMAP.md](ROADMAP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DECISIONS.md](docs/DECISIONS.md), [docs/API.md](docs/API.md), [docs/DATA_MODEL.md](docs/DATA_MODEL.md) cho kế hoạch `v5.0` (`Phase 5A → 5E`):
  - Tập trung duy nhất vào 2 kênh YouTube đã kết nối thật (`B1` US `@noisewhite-p2b` và `B3` JP `@izkazu`), soft-hide các luồng dàn trải cho Phase 6.
  - Áp dụng **Luật 3 hồi bắt buộc** có **hoạt cảnh bùng nổ kết thúc (Act 3 Finale)** cho mọi video.
  - Mở rộng lên **30 chủ đề thuộc 5 Engine Families** (`exponential_arena` 1.024–2.048 vật thể, `material_fluid_lab` độ mềm `0–100%` & thả nguyên tố vào mật ong/nước/nitơ/dung nham, `map_cascade_engine`, `arcade_territory_2d`, và `ai_visual_foley_asmr` gồm **Glass Fruit Cutting**, **Cozy Midnight Cooking ASMR**, **Voxel/Roblox Mini-Story**) kèm **Parametric Remix Matrix**.
  - Thiết kế **Bộ não Chu kỳ Tự tiến hóa 10 Ngày** (`3` video/ngày/kênh = `30` chủ đề/chu kỳ, lệch pha +5 ngày, cuối ngày 10 tự động *Top 10 Evolve / 10 Remix / 10 Replace*), Vectorized 2048-object physics và Multi-GCP Project Quota.

---

## [4.5.0] — 2D Physics ASMR v1 & YouTube OAuth Live (`B1` + `B3`)

### Đã bổ sung & kiểm chứng
- Xây dựng engine [backend/app/render/physics_asmr.py](backend/app/render/physics_asmr.py) (`60 FPS`, 4 chế độ `plinko_maze`, `ring_escape`, `growing_ball`, `ball_duel`, tổng hợp âm thanh stereo 48kHz, tối ưu ghép bloom `ImageChops.add` + FFmpeg Lanczos scale rút thời gian render 30s xuống ~77s).
- Tích hợp `POST /api/projects/physics-asmr`, loại quy tắc `physics_asmr`, và UI trong `StudioPage` / `AutomationPage`.
- Sửa OAuth 2.0 PKCE (`_PENDING_CODE_VERIFIERS` + file tạm `.pkce_channel_<id>.txt` + `OAUTHLIB_RELAX_TOKEN_SCOPE=1`) và callback HTML tự quay về `/settings`.
- Sửa lọc vùng `TrendTopic.region.in_(regions)` trong `studio.py` và `session.refresh(project, ["scenes"])` cho `expire_on_commit=False`.
- Đã kết nối thật và hẹn giờ upload thành công trên cả `B1` US (`2F0vvodeQXI`) lẫn `B3` JP (`HcP-QvawkWQ`).

---

## [4.0.0] — OrbitReel MCN Core (Phase 1–4)

### Đã bổ sung
- Phase 1–4 hoàn thiện: AI Studio (`gemini-4-hydrogen` / `gemini-3.5-flash-lite`), Random Healing, Google Drive 7-day archival (`03:00`), Obsidian Studio Pro UI, `AutomationRule` + Daily Digest + Trends, YouTube OAuth 2.0 + MCN Fleet + 3-Layer Editorial Gate, CTR Thumbnail, `MonetizationOffer` + `/r/{slug}` + 5-Platform export bundles + SQLite Daily Backup (`03:30`).

---

## [0.1.0] — Bản gốc (Legacy Archive)

Dự án đang ở giai đoạn 0.x: API chưa ổn định, có thể thay đổi giữa các phiên bản mà không cần
báo trước.

## [Unreleased]

### Đã bổ sung

- Bộ tài liệu đầy đủ ở thư mục gốc và `docs/`: `README.md`, `ROADMAP.md`, `CHANGELOG.md`,
  `CONTRIBUTING.md`, `SECURITY.md`, `docs/ARCHITECTURE.md`, `docs/API.md`,
  `docs/DATA_MODEL.md`, `docs/TESTING.md`, `docs/TROUBLESHOOTING.md`, `docs/DECISIONS.md`,
  cùng README riêng cho `backend/` và `frontend/`.
- Bộ test backend: 55 test pytest trên 7 file trong `backend/tests/`.
- Bộ test frontend: 18 test vitest trên 4 file `*.test.ts(x)` trong `frontend/src/`.
- Chất lượng code: cấu hình ruff (`E,F,I,UP,B`, line-length 100) cho backend và oxlint cho
  frontend.
- Luồng **Tạo video cho 3 kênh**: `POST /api/jobs/quick-start`, panel tiến độ trên Dashboard,
  tự chọn caption/clip/nhạc ngẫu nhiên cho từng kênh.
- Seed tự quét clip trong `cache/clips/` và nhạc trong `assets/music/` khi bootstrap, để máy
  mới cài render được mà không cần khoá API.
- Log JSON có `request_id`, `method`, `path`, `status`, `duration_ms`; middleware trả
  `X-Request-ID` và bắt exception thành response lỗi.
- Đóng gói Docker: `Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`,
  `docker-compose.yml`, healthcheck và volume dữ liệu.
- Trang Thành phẩm hiển thị ảnh xem trước, thông báo copy nội tuyến và nút xoá dùng biến thể
  `danger`.
- Ghi công quy trình rà soát giao diện unslop (CC BY 4.0) trong README.

### Đã thay đổi

- `start.bat` chạy `python -m app.bootstrap` (migration + seed) trước khi khởi động uvicorn,
  để database luôn sẵn sàng khi cửa sổ trình duyệt mở ra.
- Chuyển pytest và ruff từ `[project.optional-dependencies]` sang `[dependency-groups] dev`
  (PEP 735), nhờ đó `uv sync` cài luôn công cụ phát triển.
- `Button` trong `frontend/src/components/ui.tsx`: khôi phục biến thể `danger`, đổi `quiet`
  sang màu trung tính (không còn đỏ khi hover), dùng `danger` cho hành động xoá.
- `ProgressBar` dùng token `bg-pos`, kẹp giá trị 0–100 và animate bằng `transform`; `Skeleton`
  bỏ gradient trỏ tới token không tồn tại.
- Dashboard: thay lưới 8 thẻ bằng khối tổng quan 30 ngày + nhịp sản xuất + bảng theo kênh;
  bỏ `text-ok` không tồn tại, chuẩn hoá padding bảng.
- Trang Lịch chạy bỏ nhãn bật/tắt trùng và bớt trạng thái lặp ở header.
- Đổi tên `StatusBadge.tsx` thành `StatusDot.tsx` cho đúng với thứ nó hiển thị.
- Tách `formatDuration` ra `frontend/src/lib/format.ts` để test được độc lập với component.

### Đã sửa

- `JobOut`, `OutputOut` và `ClipOut` thiếu `from_attributes`, khiến `POST /api/jobs/quick-start`
  trả 500; thêm `model_config = ConfigDict(from_attributes=True)`.
- `render/thread.py` gọi `session.get(job.channel_id)` thiếu model class; sửa thành
  `session.get(Channel, job.channel_id)`.
- drawtext trên Windows: đường dẫn font có dấu `:` bị ffmpeg tách sai, màu ASS không hợp lệ;
  quote/escape đường dẫn và đổi sang `#RRGGBB`. Đường dẫn `movie`/`amovie` cũng được quote.
- Filter nhạc dùng `amovie loop=999` làm ffmpeg treo; tính số vòng theo thời lượng, kẹp 1–20.
- TTS không tìm thấy lệnh `edge-tts` trong venv; gọi `sys.executable -m edge_tts`.
- Cache TTS bị nhiễm file lỗi 1 giây; kiểm tra dung lượng/thời lượng trước khi dùng, xoá file
  dở, thử lại 3 lần khi `NoAudioReceived`.
- Trang Thành phẩm tách URL bằng `/out/` nên hỏng trên Windows; thêm `mediaOutUrl()` chuẩn hoá
  `\` và lấy phần sau `/out/`.
- Hashtag bị nhân đôi dấu `#`; thêm `hashtagLabel()`.
- Bỏ `alert()` khi copy caption, thay bằng thông báo trong trang.
- Bốn trang Factory/Clips/Outputs/Schedule dùng component `Placeholder` đã bị xoá làm hỏng
  build; viết lại bằng `EmptyState`.
- Cảnh báo `react(set-state-in-effect)` của oxlint ở `MusicPage` và `ChannelsPage`: thay
  `void reload()` trong `useEffect` bằng chuỗi `.then/.catch` có cờ `alive`.
- Font Be Vietnam Pro được khai báo trong `@theme` nhưng chưa từng được tải, khiến trình duyệt
  rơi về `system-ui`: thêm hai rule `@font-face` và chép TTF vào `frontend/public/fonts/`.
- `slugify()` sinh slug có hai dấu gạch ngang liên tiếp (`nhac--loi`); viết lại bằng regex gộp
  mọi ký tự không hợp lệ thành một dấu gạch.
- `seed_if_empty()` dùng `item.pop("captions")` làm biến đổi `SEED` ở cấp module, khiến lần
  seed thứ hai trong cùng tiến trình ném `KeyError`; chuyển sang lọc key khi dựng dict.
- Regex đọc danh sách encoder/filter của ffmpeg bỏ sót tên có dấu gạch (`libvpx-vp9`); thêm
  `-` vào lớp ký tự tên.
- mutagen trả thời lượng `None` cho file `.wav`, làm `music.duration_s` bằng 0; thêm
  `ffmpeg.audio_duration()` dùng ffprobe làm phương án dự phòng.
- `doctor` chỉ báo hai khoá API; bổ sung Pexels và viết lại thông điệp thiếu khoá theo hướng
  nói rõ hậu quả.

## [0.1.0] - 2026-11-19

Bản đầu tiên chạy được: cài đặt, khởi động, quản lý kênh/caption/nhạc, kiểm tra môi trường.

### Đã bổ sung

#### Hạ tầng

- `setup.bat`: cài `uv` qua winget nếu thiếu, tải ffmpeg static vào `tools/`, `uv sync` cho
  backend, `npm install` cho frontend.
- `start.bat`: mở backend và frontend trong hai cửa sổ riêng, tự mở trình duyệt.
- `scripts/install-ffmpeg.ps1`: tải `ffmpeg-release-essentials.zip` của gyan.dev, bỏ qua nếu
  `tools/ffmpeg.exe` đã có.
- `.gitignore` loại trừ `.venv/`, `node_modules/`, `dist/`, `.env`, `data/app.db`, `cache/`,
  `out/`, `tools/*.exe`.

#### Backend

- FastAPI với factory `create_app()`, CORS giới hạn ở `settings.frontend_origin`.
- `app/core/paths.py` suy ra `PROJECT_ROOT` và bảy thư mục runtime từ vị trí file;
  `ensure_runtime_dirs()` tự tạo thư mục khi khởi động.
- `app/core/config.py`: `pydantic-settings` đọc `.env`, cache bằng `lru_cache`.
- `app/core/db.py`: engine SQLite với `check_same_thread=False`, dependency `get_session`.
- `app/core/ffmpeg.py`: wrapper gọi ffmpeg/ffprobe qua `subprocess`, ném `FFmpegError` kèm
  stderr khi mã thoát khác 0.
- Mount ba thư mục media: `/media/out`, `/media/cache`, `/media/assets`.
- Bảy model SQLAlchemy: `Channel`, `Caption`, `Music`, `Clip`, `Job`, `Output`, `Schedule`.
- Alembic với `render_as_batch=True` và migration `eb158a030390_initial_schema`.
- `app/services/seed.py`: ba kênh mẫu và 18 caption tiếng Việt, chỉ seed khi database trống.
- Endpoint: `/api/health`, `/api/doctor`, CRUD kênh, CRUD caption, danh sách template,
  danh sách/scan/xoá nhạc.

#### Frontend

- React 19, Vite 8, TypeScript 7, Tailwind 4, react-router-dom 7.
- Chín trang theo ba nhóm điều hướng: Vận hành, Kho nội dung, Hệ thống.
- Client `api()` bọc `fetch`, ném `ApiError` kèm status; Vite proxy `/api` và `/media` sang
  cổng 8000.
- Component dùng chung: `PageShell`, `EmptyState`, `Button`, `Input`, `Field`, `StatusDot`,
  `FrameMark`/`FrameGlyph`.
- Hệ thiết kế: nền graphite tối năm bậc, ba vai trò mực chữ, một màu nhấn hổ phách, lưới 4px,
  bo góc 8/12/16, một đường easing 150ms, hai trọng số chữ 400/500.

#### Kiểm tra môi trường

`GET /api/doctor` chạy 14 mục: phiên bản Python, hai binary ffmpeg/ffprobe, phiên bản ffmpeg,
encoder, filter, ba khoá API, quyền ghi ba thư mục, dung lượng trống, font tiếng Việt, kho
nhạc, database. Mỗi mục trả `ok`/`warn`/`fail` kèm chi tiết tiếng Việt; `overall` là mức tệ
nhất trong các mục.
