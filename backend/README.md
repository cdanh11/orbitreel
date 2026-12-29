# Backend

API FastAPI cho xưởng video: quản lý kênh, caption, kho nhạc và kiểm tra môi trường. Chạy bằng
Python 3.12 trong môi trường ảo do `uv` quản lý.

Tài liệu tổng quan ở [../README.md](../README.md). Kiến trúc và luồng dữ liệu ở
[../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## Chạy

Mọi lệnh dưới đây chạy từ **thư mục gốc repo**.

```bash
uv sync --directory backend                                        # cài thư viện + công cụ dev
uv run --directory backend python -m app.bootstrap                 # migrate + seed
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Bản có reload khi phát triển:

```bash
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Chạy từ trong `backend/` thì dùng thẳng python của venv:

```bat
.venv\Scripts\python.exe -m app.bootstrap
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

`start.bat` ở thư mục gốc làm cả hai bước: bootstrap rồi uvicorn, trong một cửa sổ riêng.

Sau khi chạy:

| URL | Nội dung |
| --- | --- |
| http://127.0.0.1:8000/api/health | `{"status":"ok"}` |
| http://127.0.0.1:8000/api/doctor | Báo cáo 14 mục kiểm tra môi trường |
| http://127.0.0.1:8000/docs | Swagger UI, thử endpoint trực tiếp |
| http://127.0.0.1:8000/redoc | ReDoc |
| http://127.0.0.1:8000/openapi.json | OpenAPI schema |

Danh sách endpoint đầy đủ: [../docs/API.md](../docs/API.md).

## Kiểm tra chất lượng

```bash
uv run --directory backend pytest -q                    # 55 passed
uv run --directory backend ruff check .                 # All checks passed!
uv run --directory backend ruff format --check .        # 48 files already formatted
```

Sửa lỗi rồi format:

```bash
uv run --directory backend ruff check . --fix
uv run --directory backend ruff format .
```

Chiến lược test, fixture và các bẫy đã gặp: [../docs/TESTING.md](../docs/TESTING.md).

## Cấu trúc

```
backend/
  pyproject.toml      khai báo dependency, [dependency-groups] dev, cấu hình ruff + pytest
  uv.lock             khoá phiên bản (đang bị .gitignore loại trừ, xem ADR-012)
  alembic.ini         cấu hình Alembic, script_location = %(here)s/migrations
  .python-version     3.12
  app/
    main.py           create_app(): CORS, include router, mount /media
    bootstrap.py      migrate() + seed_if_empty(), chạy được bằng python -m app.bootstrap
    core/
      paths.py        PROJECT_ROOT và các thư mục runtime, ensure_runtime_dirs()
      config.py       Settings (pydantic-settings), get_settings() có lru_cache
      db.py           engine SQLite, SessionLocal, dependency get_session()
      ffmpeg.py       wrapper subprocess: version, encoders, filters, probe, audio_duration, run_ffmpeg
    models/
      base.py         Base, IdMixin, TimestampMixin
      content.py      Channel, Caption, Music, Clip, TemplateKind, TEMPLATE_LABELS
      production.py   Job, Output, Schedule, JobMode, JobStatus, OutputStatus
    api/
      router.py       api_router prefix /api
      schemas.py      schema pydantic + slugify()
      routes/         channels.py, captions.py, music.py, doctor.py
    services/
      seed.py         SEED (3 kênh, 18 caption) và seed_if_empty()
    providers/        trống — adapter nguồn clip, Phase 2
    render/           trống — pipeline ffmpeg, Phase 3
  migrations/
    env.py            render_as_batch=True, target_metadata = Base.metadata
    versions/         eb158a030390_initial_schema.py
  tests/              conftest.py + 7 file test, 55 test
```

Chiều phụ thuộc: `api -> services -> models`, mọi lớp đều dùng được `core`. `core` không import
ngược lên trên.

## Database

```bash
uv run --directory backend alembic current                                   # eb158a030390 (head)
uv run --directory backend alembic history
uv run --directory backend alembic upgrade head
uv run --directory backend alembic downgrade -1
uv run --directory backend alembic revision --autogenerate -m "mô tả ngắn"
```

File database thật: `../data/app.db`. Test dùng SQLite in-memory nên không đụng file này.
Chi tiết bảng, cột, ràng buộc và hành vi xoá: [../docs/DATA_MODEL.md](../docs/DATA_MODEL.md).

Đổi model thì luôn sinh migration và **đọc lại file vừa sinh**: autogenerate hiểu đổi tên cột
thành xoá + thêm, sẽ làm mất dữ liệu nếu áp dụng mù.

## Cấu hình

`Settings` trong `app/core/config.py` đọc `.env` ở thư mục gốc repo. Toàn bộ biến:

| Biến | Mặc định | Dùng ở đâu |
| --- | --- | --- |
| `APP_NAME` | `Video Tool` | tiêu đề FastAPI |
| `API_HOST` | `127.0.0.1` | thông tin khởi động |
| `API_PORT` | `8000` | thông tin khởi động |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | `allow_origins` của CORS |
| `PIXABAY_API_KEY` | `""` | doctor; provider Phase 2 |
| `COVERR_API_KEY` | `""` | doctor; provider Phase 2 |
| `PEXELS_API_KEY` | `""` | doctor; provider Phase 2 |
| `FFMPEG_PATH` | `null` | `resolve_ffmpeg()`, mặc định `tools/ffmpeg.exe` |
| `FFPROBE_PATH` | `null` | `resolve_ffprobe()`, mặc định `tools/ffprobe.exe` |
| `DATA_DIR`, `CACHE_DIR`, `OUT_DIR`, `MUSIC_DIR`, `TOOLS_DIR` | từ `paths.py` | cho phép dời thư mục dữ liệu |
| `DEFAULT_VOICE` | `vi-VN-NamMinhNeural` | TTS Phase 5 |
| `TTS_ENABLED` | `true` | TTS Phase 5 |

`extra="ignore"` nên biến lạ trong `.env` không làm backend fail. `get_settings()` được
`lru_cache`, nghĩa là đổi `.env` phải khởi động lại tiến trình.

## Doctor

`GET /api/doctor` gom 9 hàm kiểm tra thành 14 mục (ba mục năng lực ffmpeg chỉ xuất hiện khi
`tools/ffmpeg.exe` tồn tại):

| Nhóm | Hàm | Mục |
| --- | --- | --- |
| Runtime | `_check_python` | phiên bản Python, `warn` nếu khác 3.12.x |
| Binary | `_check_ffmpeg_binaries` | `ffmpeg.exe`, `ffprobe.exe`; fallback tìm trong `PATH` |
| Năng lực | `_check_ffmpeg_capabilities` | phiên bản, encoder (`libx264`, `aac`), filter (`overlay`, `subtitles`, `loudnorm`, `sidechaincompress`, `scale`, `crop`) |
| Khoá | `_check_api_keys` | pixabay, coverr, pexels — chỉ báo số ký tự, không báo nội dung |
| Hệ thống | `_check_writable` | ghi thử một file vào `data/`, `cache/`, `out/` |
| Hệ thống | `_check_disk` | `warn` nếu còn trống dưới 2 GB |
| Nội dung | `_check_fonts` | đếm `.ttf`/`.otf` trong `assets/fonts/` |
| Nội dung | `_check_music` | đếm file âm thanh trong `assets/music/` |
| Dữ liệu | `_check_database` | `data/app.db` có tồn tại và bao nhiêu KB |

`overall` là mức tệ nhất trong các mục. Thêm mục mới: viết hàm `_check_*` trả
`_item(key, label, status, detail)` rồi đưa vào list `checks` trong `doctor()`.

## Dependency

Khai báo trong `pyproject.toml`. Cột "dùng ở đâu" phản ánh trạng thái hiện tại.

| Package | Dùng ở đâu |
| --- | --- |
| `fastapi` | toàn bộ tầng API |
| `uvicorn[standard]` | ASGI server |
| `sqlalchemy` | model và query |
| `alembic` | migration |
| `pydantic` | schema request/response |
| `pydantic-settings` | đọc `.env` |
| `mutagen` | đọc thời lượng và tag nhạc trong `routes/music.py` |
| `httpx` | `TestClient` của starlette cần nó; sẽ là HTTP client của provider ở Phase 2 |
| `pillow` | chưa import — dành cho thumbnail ở Phase 3/7 |
| `python-multipart` | chưa import — dành cho upload video ở Phase 6 |
| `apscheduler` | chưa import — dành cho lịch chạy ở Phase 7 |
| `edge-tts` | chưa import — dành cho giọng đọc ở Phase 5 |
| `pyyaml` | chưa import — dành cho cấu hình template chữ ở Phase 4 |
| `python-dotenv` | chưa import trực tiếp; `pydantic-settings` đã tự đọc `.env` |
| `pytest`, `ruff` | nhóm dev, cài cùng `uv sync` |

Cài sẵn dependency cho phase sau là chủ ý: tới phase đó chỉ viết code, không phải chờ cài đặt.
Nếu muốn siết, xoá những dòng chưa dùng rồi thêm lại đúng phase.

## Quy ước

- Python 3.12, cú pháp hiện đại: `X | None`, `list[str]`, `StrEnum`.
- Route nhận session qua `Depends(get_session)`, không tự mở `SessionLocal()`.
- Lỗi nghiệp vụ ném `HTTPException(status_code=..., detail="tiếng Việt")`.
- Đường dẫn luôn lấy từ `app/core/paths.py` hoặc `get_settings()`, không hardcode.
- Gọi tiến trình con chỉ qua `app/core/ffmpeg.py`: list args, có timeout, không `shell=True`.
- `line-length = 100`. `migrations/` bị loại khỏi ruff.
- Thêm endpoint mới: viết route trong `app/api/routes/`, schema trong `app/api/schemas.py`,
  include vào `app/api/router.py`, thêm test trong `tests/`, cập nhật `../docs/API.md`.

Chi tiết đầy đủ: [../CONTRIBUTING.md](../CONTRIBUTING.md).

## Chưa có gì

- `app/providers/` và `app/render/` là package trống. Chưa tạo được video.
- Chưa có route cho `clips`, `jobs`, `outputs`, `schedules` dù bảng đã tồn tại.
- Chưa có scheduler chạy nền, chưa có TTS.
- Chưa có xác thực — xem [../SECURITY.md](../SECURITY.md).
