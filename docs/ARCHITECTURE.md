# Kiến trúc hệ thống OrbitReel

Tài liệu này mô tả kiến trúc thực tế của **OrbitReel** ở thời điểm hiện tại (`v4.5` — MCN 2 kênh live + 2D Physics ASMR v1) và kiến trúc đích cho **bản tái cấu trúc v5.0 (`Phase 5A–5D`)** ghi chi tiết tại [MASTER_PLAN.md](MASTER_PLAN.md).

## Bức tranh tổng thể

```text
                        +------------------------------------------+
                        |  Trình duyệt  http://localhost:5173      |
                        |  React 19 + TypeScript + Obsidian Pro UI |
                        |  Command Palette, Stealth Mode, Studio   |
                        +------------------+-----------------------+
                                           |
                              Vite dev proxy: /api, /media, /r
                                           |
                                           v
+------------------+      +------------------------------------------+
| setup.bat        |      |  FastAPI  http://127.0.0.1:8000          |
| start.bat        -----> |  create_app() -> CORS -> api_router      |
| install-ffmpeg   |      |  StaticFiles: /media/out|cache|assets    |
+------------------+      +----+----------------+---------------+----+
                               |                |               |
                     Depends(get_session)   subprocess     Google OAuth2 PKCE
                               |                |               |
                               v                v               v
                   +-------------------+ +---------------+ +-------------------+
                   | SQLite data/app.db| | tools/ffmpeg  | | YouTube Data API  |
                   | (20 bảng nghiệp vụ)| | tools/ffprobe | | & Analytics v3    |
                   +-------------------+ +---------------+ +-------------------+

AI Brain:         app/ai/            -> Gemini Interactions API (gemini-4-hydrogen / flash-lite)
                                     -> [Phase 5C] research.py + vision_critic.py (Gate >= 80)
2D ASMR Engine:   app/render/physics_asmr.py -> NumPy/Pillow 60fps + 48kHz audio -> FFmpeg raw pipe
AI Visual Pipe:   app/render/scene_pipeline.py + foley sfx -> Ken Burns + loudnorm -16 LUFS
Lịch tự động:     app/services/scheduler.py -> APScheduler (Cron 07:00 US / 07:30 JP, Sync 6h, Archive 03:00)
Lưu trữ đám mây:  app/services/archival.py  -> sau 7 ngày đẩy Google Drive qua gdrive CLI
```

Hai tiến trình cục bộ giao tiếp qua HTTP JSON (`127.0.0.1:8000` và `localhost:5173`), kết hợp worker nền `studio-worker` (Thread + Queue) và `APScheduler`.

## Backend

### Phân lớp

```text
backend/app/
  core/        paths.py, config.py (Pydantic Settings đọc .env), db.py (expire_on_commit=False), ffmpeg.py
  models/      automation.py, base.py, commerce.py, content.py, mcn.py, production.py, project.py
  ai/          gemini.py, analyzer.py, scripter.py, editorial.py (+ Phase 5C: research.py, vision_critic.py)
  providers/   sourcing.py, ai_image.py, audio_providers.py, pixabay.py, pixabay_image.py, coverr.py, openverse.py, wikimedia.py, pexels.py
  render/      physics_asmr.py (60fps + 48kHz stereo), scene_pipeline.py, qa.py, thumbnail.py, tts.py, templates.py, pipeline.py, thread.py
  publishers/  base.py, youtube.py (OAuth 2.0 PKCE + Scheduled Upload + Sync), social_adapters.py
  services/    studio.py, scheduler.py, mcn.py, archival.py, maintenance.py, digest.py, trends.py, commerce.py, sfx.py, audio_library.py, seed.py
  api/routes/  projects, automation, mcn, youtube, commerce, channels, captions, music, clips, jobs, outputs, dashboard, schedules, doctor
  main.py      create_app(), lifespan, StaticFiles + /r/{slug} redirect
  bootstrap.py Alembic upgrade head + idempotent seed
```

Chiều phụ thuộc chỉ đi một hướng: `api -> services -> models`, và mọi lớp đều được phép dùng
`core`. Không có module nào trong `core` import ngược lên `api`, `models` hay `services`.
`core/ffmpeg.py` chỉ phụ thuộc `core/config.py` để lấy đường dẫn binary.

### Vòng đời một request

```
uvicorn -> FastAPI app
  -> CORSMiddleware (chỉ cho phép settings.frontend_origin)
  -> api_router (prefix /api)
  -> route handler, nhận Session qua Depends(get_session)
  -> pydantic validate body theo schema trong api/schemas.py
  -> truy vấn bằng SQLAlchemy select()
  -> session.commit() với POST/PATCH/DELETE
  -> response_model serialize thành JSON
```

`get_session()` mở session trong `with`, yield cho handler, đóng khi request kết thúc — kể cả
khi handler ném exception. Route không tự tạo `SessionLocal()`.

### Khởi động

`start.bat` gọi theo thứ tự:

1. `python -m app.bootstrap`
   - `migrate()`: dựng `alembic.Config` từ `backend/alembic.ini`, ghi đè `script_location` bằng
     đường dẫn tuyệt đối (để không phụ thuộc thư mục làm việc), chạy `upgrade head`.
   - `seed_if_empty(session)`: chỉ seed khi bảng `channels` trống.
2. `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
   - `app.main` ở cấp module gọi `create_app()`.
   - `create_app()` gọi `ensure_runtime_dirs()` một lần nữa, thêm CORS, include router, mount
     ba thư mục media.
   - `lifespan` gọi `ensure_runtime_dirs()` khi app khởi động, phòng trường hợp import
     `create_app()` từ nơi khác (test chẳng hạn).

Idempotent ở mọi bước: chạy lại bao nhiêu lần cũng ra cùng trạng thái.

### Đường dẫn

`app/core/paths.py` là nguồn sự thật duy nhất về vị trí thư mục:

```python
PROJECT_ROOT = Path(__file__).resolve().parents[3]   # backend/app/core/paths.py -> gốc repo
```

Từ đó suy ra `BACKEND_DIR`, `TOOLS_DIR`, `DATA_DIR`, `CACHE_DIR`, `CLIP_CACHE_DIR`, `OUT_DIR`,
`ASSETS_DIR`, `FONT_DIR`, `MUSIC_DIR`, `FRONTEND_DIR`. Không có đường dẫn tuyệt đối nào được
hardcode trong code, nên repo đặt ở đâu cũng chạy.

`Settings` nhận các thư mục này làm giá trị mặc định, cho phép `.env` ghi đè
(`DATA_DIR=...`). Hai hàm `resolve_ffmpeg()`/`resolve_ffprobe()` trả đường dẫn trong `.env` nếu
có, ngược lại trả `tools/ffmpeg.exe`.

### ffmpeg

`app/core/ffmpeg.py` là lớp mỏng trên `subprocess`, mọi hàm đều đồng bộ:

| Hàm | Dùng để làm gì |
| --- | --- |
| `ffmpeg_version()` | Dòng đầu tiên của `ffmpeg -version`, hiển thị trong doctor |
| `available_encoders()` | Tập tên encoder, parse từ `ffmpeg -encoders` |
| `available_filters()` | Tập tên filter, parse từ `ffmpeg -filters` |
| `probe(path)` | `MediaInfo(duration, width, height, fps, has_audio)` từ ffprobe JSON |
| `audio_duration(path)` | Thời lượng file âm thanh, dự phòng khi mutagen không đọc được |
| `run_ffmpeg(args)` | Chạy lệnh dựng video thật (Phase 3), trả stderr |

Hai hằng số `REQUIRED_ENCODERS = ("libx264", "aac")` và `REQUIRED_FILTERS = ("overlay",
"subtitles", "loudnorm", "sidechaincompress", "scale", "crop")` chính là danh sách năng lực mà
Phase 3–5 cần; doctor đối chiếu danh sách này với binary đang có, nên thiếu encoder sẽ báo
`fail` ngay từ bây giờ chứ không đợi tới lúc render.

`_run()` là chỗ duy nhất gọi `subprocess.run`: list args, `capture_output`, `encoding="utf-8"`,
`errors="replace"`, có timeout, mã thoát khác 0 thì ném `FFmpegError` kèm stderr.

### Doctor

`routes/doctor.py` gom 9 hàm kiểm tra thành một danh sách `checks`, mỗi phần tử là
`{key, label, status, detail}`. `overall` là mức tệ nhất (`fail` > `warn` > `ok`), `counts` là
số mục theo từng trạng thái. Các mục kiểm tra năng lực ffmpeg chỉ chạy khi
`tools/ffmpeg.exe` tồn tại, nhờ đó máy chưa cài ffmpeg vẫn nhận được báo cáo thay vì lỗi 500.

Thông điệp `detail` viết cho người đọc không rành kỹ thuật: thay vì "missing key" là
"chưa có - nguồn clip chính, chế độ auto sẽ không tải được clip".

## Frontend

### Phân lớp

```
frontend/src/
  main.tsx        createRoot + StrictMode + BrowserRouter
  App.tsx         sidebar 3 nhóm + <Routes> 9 route
  index.css       @import tailwindcss, @font-face, @theme token, focus ring
  lib/
    api.ts        hàm api<T>(path, init), ApiError, interface dữ liệu, hàm gọi từng endpoint
    format.ts     formatDuration, formatDateTime, mediaOutUrl, hashtagLabel
    useDoctor.ts  hook nạp báo cáo doctor, có reload()
  components/
    PageShell.tsx PageShell (title/subtitle/actions) + EmptyState
    ui.tsx        Field, Button, TextInput, Select, Toggle, Skeleton
    QuickCreatePanel.tsx  tạo job 3 kênh + thanh tiến độ
    StatusDot.tsx chấm màu + nhãn Ổn/Cảnh báo/Lỗi (có thể tắt nhãn)
    FrameMark.tsx FrameGlyph (logo sidebar) + FrameMark (khung 9:16 có vùng an toàn)
  pages/          một file cho mỗi route
```

Không có state manager. State của mỗi trang là `useState` cục bộ; dữ liệu lấy bằng hàm trong
`lib/api.ts`. `QuickCreatePanel` tự poll trạng thái job trong lúc chạy.

### Gọi API

`api<T>(path, init)` cộng prefix `/api`, ném `ApiError(status, text)` khi `!res.ok`, ngược lại
trả `res.json()`. Mỗi endpoint có một hàm mỏng (`listChannels`, `createChannel`, ...) để component
không phải tự ghép URL và header.

Vite dev server proxy `/api` và `/media` sang `http://127.0.0.1:8000`, nên trong code frontend
không có host tuyệt đối và không gặp vấn đề CORS khi dev.

### Nạp dữ liệu trong effect

Mẫu chuẩn dùng trong `useDoctor.ts`, `ChannelsPage`, `CaptionsPage`, `MusicPage`:

```tsx
useEffect(() => {
  let alive = true
  fetchData()
    .then((next) => { if (alive) setState(next) })
    .catch((exc: unknown) => { if (alive) setError(String(exc)) })
  return () => { alive = false }
}, [])
```

Cờ `alive` tránh `setState` sau khi component unmount. Không gọi hàm async trực tiếp trong
thân effect rồi `setState` đồng bộ — oxlint sẽ báo `react/set-state-in-effect`.

### Trang có dữ liệu

Cả chín trang đều gọi API thật. Trạng thái rỗng dùng `EmptyState` với `lead` (nói rõ chưa có
gì), `detail` (gợi ý bước tiếp theo) và `frameLabel` khi cần thông số kỹ thuật. Không dùng chữ
"Coming soon" hay skeleton giả.

## Luồng dữ liệu chính trong OrbitReel (`v4.5` & định hướng `v5.0`)

### 1. Trụ cột 1 — 2D Procedural ASMR (`physics_asmr`)
```text
POST /api/projects/physics-asmr (hoặc AutomationRule lúc 07:00 / 07:30)
  -> studio._process_physics_asmr_project()
  -> render/physics_asmr.py: mô phỏng 480Hz + vẽ neon 60 FPS + tổng hợp WAV 48kHz
  -> FFmpeg rawvideo pipe scale Lanczos -> out/<ngày>/<slug>/*.mp4 + thumbnail .jpg
  -> run_video_qa() + Smart Auto-Gate (QA >= 90 & Safety >= 90)
  -> [Đạt ngưỡng] upload_scheduled_video() lên YouTube với đệm an toàn +18h -> PublishRecord
  -> [Chưa đạt]   status = awaiting_review để Admin duyệt trên Dashboard
```

### 2. Trụ cột 2 — AI Visual Storytelling & Foley ASMR *(Phase 5C)*
```text
Creative Brief (app/ai/research.py: Style Bible + 3 hồi + Foley SFX)
  -> Sinh ảnh từng cảnh (AI Image / Video)
  -> Gemini Vision Gatekeeper (app/ai/vision_critic.py >= 80/100; loại & sinh lại nếu lệch chủ đề)
  -> scene_pipeline.py: Full-bleed motion + Foley SFX (chop, sizzle, pop...) + Lo-Fi bed (-28 dB) + loudnorm -16 LUFS
  -> run_video_qa() -> Smart Auto-Gate -> upload_scheduled_video() (+18h)
```

*(Luồng Product/Healing/Trend stock cũ vẫn giữ trong code nhưng ở `v5.0` được soft-hide khỏi giao diện chính; xem [MASTER_PLAN.md](MASTER_PLAN.md).)*

## Điểm mở rộng

| Muốn thêm | Sửa ở đâu |
| --- | --- |
| Nguồn clip mới | `app/providers/<tên>.py`, khai báo provider trong bảng `clips.provider` |
| Template chữ mới | thêm thành viên vào `TemplateKind` + nhãn trong `TEMPLATE_LABELS`, implementation trong `app/render/templates.py` |
| Chế độ sản xuất mới | thêm thành viên vào `JobMode`, nhánh xử lý trong pipeline |
| Endpoint mới | `app/api/routes/<tên>.py` + schema + include vào `app/api/router.py` |
| Bảng mới | `app/models/`, import trong `app/models/__init__.py`, sinh migration Alembic |
| Trang mới | `src/pages/<Tên>Page.tsx`, thêm route trong `App.tsx` và mục trong `GROUPS` |
| Mục doctor mới | thêm hàm `_check_*` trong `routes/doctor.py` và đưa vào list `checks` |

## Những thứ cố tình không có

- **Xác thực.** Tool chạy `127.0.0.1` cho một người dùng. Thêm auth sẽ tăng độ phức tạp mà
  không tăng an toàn thực tế; xem [SECURITY.md](../SECURITY.md).
- **Async route.** ffmpeg là tiến trình con, provider là HTTP; cả hai đều chạy nền được bằng
  thread. Route đồng bộ dễ đọc và dễ test với `TestClient`.
- **State manager phía frontend.** State của mỗi trang là cục bộ; chưa cần chia sẻ.
- **Message queue / worker riêng.** Một thread nền trong uvicorn là đủ cho quy mô một máy.
- **Executable một file.** Docker Compose đã có; đóng gói exe vẫn ngoài phạm vi.
