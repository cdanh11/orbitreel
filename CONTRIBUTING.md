# Hướng dẫn đóng góp

Tài liệu này dành cho bất kỳ ai chỉnh sửa code trong repo, kể cả chính bạn quay lại sau vài
tháng. Mục tiêu: mọi thay đổi đều chạy được, đọc được và không phá thứ đã có.

> Repo hiện **chưa khởi tạo git**. Trước khi commit lần đầu, chạy `git init` ở thư mục gốc;
> `.gitignore` đã loại trừ `.venv/`, `node_modules/`, `dist/`, `.env`, `data/app.db`, `cache/`,
> `out/`, `tools/*.exe`.

## Bắt đầu

```bat
setup.bat
```

Sau đó mỗi lần làm việc:

```bat
start.bat
```

Nếu chỉ sửa backend và muốn reload tự động, chạy tay:

```bash
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

## Quy trình làm việc

1. Tạo branch từ `main` cho mỗi thay đổi: `git checkout -b feat/provider-pixabay`.
2. Viết code và test **trong cùng một lần thay đổi**. Thêm tính năng mà không có test thì chưa
   coi là xong.
3. Chạy đủ bốn cổng kiểm tra ở mục [Trước khi commit](#trước-khi-commit).
4. Commit nhỏ, mỗi commit một ý. Không trộn refactor và thay đổi hành vi trong cùng một commit.
5. Mở pull request kèm mô tả: vấn đề, cách giải quyết, ảnh chụp hoặc log nếu đổi giao diện.

Không commit trực tiếp vào `main`. Không dùng `--no-verify` hay bỏ qua bước kiểm tra.

## Trước khi commit

| Cổng | Lệnh | Chạy ở đâu | Phải đạt |
| --- | --- | --- | --- |
| Test backend | `uv run --directory backend pytest -q` | Thư mục gốc | Toàn bộ pass |
| Lint Python | `uv run --directory backend ruff check .` | Thư mục gốc | `All checks passed!` |
| Format Python | `uv run --directory backend ruff format .` | Thư mục gốc | Chạy xong không còn file cần sửa |
| Test frontend | `npm test` | `frontend/` | Toàn bộ pass |
| Lint frontend | `npm run lint` | `frontend/` | Không in ra gì (sạch) |
| Build frontend | `npm run build` | `frontend/` | `tsc -b` và `vite build` sạch |

`ruff check . --fix` sửa được phần lớn lỗi import và upgrade syntax; phần còn lại đọc thông
điệp và sửa tay.

## Quy ước code

### Python (backend)

- Python 3.12, dùng cú pháp hiện đại: `X | None`, `list[str]`, `StrEnum`, `match`.
- Ruff cấu hình trong `backend/pyproject.toml`: `line-length = 100`, bộ rule `E,F,I,UP,B`,
  loại trừ `migrations/` (file Alembic tự sinh, không format lại).
- FastAPI yêu cầu gọi `Depends()` ngay trong tham số mặc định, nên ruff được khai báo
  `extend-immutable-calls = ["fastapi.Depends"]` để không báo B008. Đừng tắt rule này.
- Model SQLAlchemy dùng `Mapped[...]` + `mapped_column(...)`, không dùng cú pháp `Column` cũ.
  Cột chung đặt trong `IdMixin` và `TimestampMixin`.
- Route nhận session qua `session: Session = Depends(get_session)`, không tự tạo `SessionLocal()`
  bên trong route.
- Lỗi HTTP ném bằng `HTTPException` với `detail` tiếng Việt, ví dụ `"Không tìm thấy kênh"`.
- Không sinh đường dẫn tuyệt đối. Mọi thư mục lấy từ `app/core/paths.py` hoặc
  `get_settings()`.
- Không in log bằng `print` trong code chạy thật; `print` chỉ dùng ở `bootstrap.py`.

### TypeScript + React (frontend)

- Ba file cấu hình TypeScript: `tsconfig.json` (điều phối), `tsconfig.app.json` (`src/`),
  `tsconfig.node.json` (`vite.config.ts`). Các cờ đang bật: `noUnusedLocals`,
  `noUnusedParameters`, `erasableSyntaxOnly`, `noFallthroughCasesInSwitch`,
  `verbatimModuleSyntax`, `moduleResolution: bundler`.
- `verbatimModuleSyntax` bật nên import kiểu phải viết `import type { ... }`.
- `erasableSyntaxOnly` bật nên không dùng `enum`, namespace hay tham số property.
- Không dùng `any`. Thiếu kiểu thì khai báo `interface` cạnh kiểu dữ liệu của API trong
  `src/lib/api.ts`.
- Gọi API qua hàm trong `src/lib/api.ts`, không gọi `fetch` trực tiếp trong component.
- Trong `useEffect` có tải dữ liệu, dùng cờ `alive` và xoá cờ ở hàm cleanup; đừng `setState`
  đồng bộ ngay trong thân effect (oxlint sẽ báo `react/set-state-in-effect`).
- Đặt tên file component là `PascalCase.tsx`, file tiện ích là `camelCase.ts`, file test là
  `<TênFile>.test.ts(x)` nằm cạnh file được test.
- Class Tailwind viết theo thứ tự: layout → kích thước → viền/nền → chữ → trạng thái. Dùng
  token trong `@theme` (`bg-panel`, `text-ink-mute`, `border-edge`), không viết mã màu trực
  tiếp vào component.

### Ngôn ngữ

- Toàn bộ chuỗi hiển thị cho người dùng, thông điệp lỗi và tài liệu viết bằng **tiếng Việt**.
- Comment trong code viết bằng tiếng Việt, chỉ khi cần giải thích *lý do* (ràng buộc ẩn,
  workaround, hành vi gây ngạc nhiên). Không comment mô tả *code đang làm gì*.
- Tên biến, tên hàm, tên file giữ nguyên tiếng Anh.

## Viết test

### Backend

- Fixture nằm ở `backend/tests/conftest.py`: engine SQLite in-memory với `StaticPool`, bật
  `PRAGMA foreign_keys=ON` qua `event.listens_for(engine, "connect")`, và `client` override
  `app.dependency_overrides[get_session]`.
- Test API dùng `TestClient(create_app())` với database in-memory, không đụng `data/app.db`.
- Đổi cấu hình trong test bằng `monkeypatch.setattr(get_settings(), "music_dir", tmp_path)`.
  Nhớ rằng `get_settings()` được `lru_cache`, nên phải patch thuộc tính của instance.
- Test cần ffmpeg thật phải gate bằng `@pytest.mark.skipif(not requires_ffmpeg(), ...)`, để
  máy chưa cài ffmpeg vẫn chạy được phần còn lại.
- Đừng monkeypatch `ffmpeg._run` khi muốn kiểm tra hành vi ném lỗi: logic `raise` nằm *bên
  trong* `_run`. Muốn test lỗi, gọi `_run` thật với một lệnh chắc chắn fail.
- Sinh file media mẫu bằng stdlib (`wave`) hoặc ffmpeg, không commit binary vào repo.

### Frontend

- Vitest cấu hình trong `vite.config.ts`: `environment: 'jsdom'`,
  `include: ['src/**/*.test.{ts,tsx}']`.
- Test component dùng `@testing-library/react` với `render`/`screen`, query bằng vai trò và
  text thật, không thêm `data-testid` chỉ để phục vụ test.
- Test `fetch` bằng `vi.stubGlobal('fetch', ...)` và dọn dẹp trong `afterEach(vi.unstubAllGlobals)`.
- Ưu tiên test hàm thuần (`formatDuration`, `api`, `slugify` ở backend) và hành vi hiển thị của
  component dùng chung; test trang CRUD ở mức vừa đủ, không test lại những gì backend đã test.

## Thay đổi database

1. Sửa model trong `backend/app/models/`.
2. Sinh migration:
   ```bash
   uv run --directory backend alembic revision --autogenerate -m "mô tả ngắn"
   ```
3. Đọc lại file migration vừa sinh. Autogenerate **không** bắt được mọi thứ (đổi tên cột sẽ
   bị hiểu thành xoá + thêm).
4. Áp dụng: `uv run --directory backend alembic upgrade head`, hoặc chạy
   `uv run --directory backend python -m app.bootstrap`.
5. `migrations/` bị loại khỏi ruff — giữ nguyên format Alembic sinh ra.

SQLite không sửa được nhiều loại ràng buộc tại chỗ, vì vậy `backend/migrations/env.py` đặt
`render_as_batch=True`: Alembic sẽ tạo bảng mới, copy dữ liệu rồi đổi tên. Đừng tắt cờ này.

## Thay đổi API

- Thêm route mới vào `backend/app/api/routes/<tên>.py`, khai báo schema trong
  `backend/app/api/schemas.py`, rồi include vào `backend/app/api/router.py`.
- Mọi route đều nằm dưới prefix `/api` và gắn `tags` để nhóm trong `/docs`.
- Đổi shape của response là đổi contract với frontend: cập nhật `interface` tương ứng trong
  `frontend/src/lib/api.ts` và `docs/API.md` trong cùng một commit.
- Không trả về đường dẫn tuyệt đối của máy người dùng trong response; trả đường dẫn tương đối
  và để frontend ghép với `/media/...`.

## Thay đổi giao diện

Đọc [frontend/README.md](frontend/README.md#hệ-thiết-kế) trước khi thêm bất kỳ màu, khoảng cách
hay hiệu ứng nào. Hệ thiết kế có ràng buộc cụ thể (lưới 4px, một màu nhấn, hai trọng số chữ,
một đường easing). Thêm gradient, shadow mờ, chữ in hoa hay emoji là phá ràng buộc — cần lý do
rõ ràng trong PR.

Khi sửa giao diện, tự kiểm tra bằng:

- Ảnh chụp trang ở hai bề ngang 1280px và 1536px.
- Tab toàn bộ trang để kiểm tra vòng focus.
- `npm run build` để chắc chắn không có lỗi TypeScript.

## Những điều không làm

- Không commit `.env`, khoá API, hay file media có bản quyền không rõ ràng.
- Không commit `data/app.db`, `cache/`, `out/`, `tools/*.exe`.
- Không crawl Pexels. Điều khoản sử dụng của họ cấm scraping; provider Pexels chỉ chạy khi
  có API key hợp lệ.
- Không mount `PROJECT_ROOT` (hay bất kỳ thư mục cha nào chứa `.env`) qua `StaticFiles`.
- Không hạ phiên bản Python khỏi 3.12 hay đổi sang package manager khác mà không có
  quyết định được ghi lại trong [docs/DECISIONS.md](docs/DECISIONS.md).

## Cấu trúc thư mục nên giữ

```
backend/app/api/routes/     chỉ chứa route, không chứa nghiệp vụ phức tạp
backend/app/services/       nghiệp vụ dùng chung giữa các route
backend/app/providers/      adapter gọi API bên ngoài (Phase 2)
backend/app/render/         pipeline ffmpeg (Phase 3)
backend/tests/              một file test cho mỗi nhóm chức năng
frontend/src/components/    component dùng chung từ hai trang trở lên
frontend/src/pages/         mỗi route một file
frontend/src/lib/           client API, hook, tiện ích thuần
```

Một component chỉ dùng ở một trang thì để trong file trang đó, chưa cần tách riêng.
