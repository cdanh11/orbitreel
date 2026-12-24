# Kiểm thử

## Triết lý

Test tồn tại để bắt lỗi trước khi bạn gặp nó, không phải để lấy số. Ba nguyên tắc đang áp dụng:

1. **Test hành vi quan sát được**, không test cách code được viết bên trong. Đổi implementation
   mà test vẫn pass là đúng.
2. **Test phải chạy được trên máy yếu và máy chưa cài ffmpeg.** Test cần binary thật được gate
   bằng `skipif`, không fail.
3. **Không test nào đụng dữ liệu thật.** Backend test chạy trên SQLite in-memory; không có test
   nào mở `data/app.db`, `cache/` hay `out/`.

## Chạy test

### Backend — 55 test

```bash
uv run --directory backend pytest -q
```

```
55 passed, 1 warning in 3.81s
```

Cách khác, chạy từ trong `backend/`:

```bash
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest tests/test_channels_api.py -v
.venv\Scripts\python.exe -m pytest -k slugify -v
```

Cấu hình pytest nằm trong `backend/pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
```

Warning duy nhất là `StarletteDeprecationWarning` về `httpx` trong `fastapi.testclient`. Đây là
thông báo của thư viện, không phải lỗi của project; bỏ qua được.

### Frontend — 18 test

```bash
cd frontend
npm test          # vitest run
npm run test:watch
```

```
Test Files  4 passed (4)
     Tests  18 passed (18)
```

Cấu hình nằm trong `frontend/vite.config.ts`:

```ts
test: {
  environment: 'jsdom',
  include: ['src/**/*.test.{ts,tsx}'],
}
```

### Lint và build

| Lệnh | Chạy ở đâu | Kết quả hiện tại |
| --- | --- | --- |
| `uv run --directory backend ruff check .` | thư mục gốc | `All checks passed!` |
| `uv run --directory backend ruff format --check .` | thư mục gốc | `48 files already formatted` |
| `npm run lint` | `frontend/` | 0 error; còn 4 warning `react(set-state-in-effect)` đã biết |
| `npm run build` | `frontend/` | `tsc -b` và `vite build` sạch |

Lint và build là một phần của cổng kiểm tra: `tsc -b` bắt được lỗi kiểu mà test không phủ.

## Backend

### Fixture

Toàn bộ nằm trong `backend/tests/conftest.py`.

| Fixture | Làm gì |
| --- | --- |
| `engine` | Tạo engine SQLite `:memory:` với `StaticPool` (mọi connection dùng chung một database), bật `PRAGMA foreign_keys=ON` qua `event.listens_for(engine, "connect")`, rồi `Base.metadata.create_all` |
| `session` | Một `Session` bound vào `engine` |
| `client` | `TestClient(create_app())` với `app.dependency_overrides[get_session] = lambda: session` |
| `create_channel` | Hàm POST `/api/channels` nhận kwargs, trả dict JSON, để test không lặp lại payload |
| `CHANNEL_PAYLOAD` | Dict payload kênh hợp lệ tối thiểu |

Hai chi tiết dễ sai:

- `StaticPool` là bắt buộc. Không có nó, mỗi connection mới mở một database in-memory khác và
  test sẽ thấy bảng rỗng.
- `PRAGMA foreign_keys=ON` phải đặt trong listener `connect`, vì SQLite **tắt** kiểm tra khoá
  ngoại theo mặc định. Không bật thì test cascade (`xoá kênh -> caption mất`) sẽ pass giả.

Fixture `engine` tạo bảng bằng `Base.metadata.create_all`, **không chạy Alembic**. Nghĩa là
test không phát hiện migration bị lệch so với model. Đây là đánh đổi có ý thức: chạy migration
cho mỗi test chậm hơn nhiều. Bù lại, `alembic upgrade head` được chạy thật mỗi lần
`start.bat` khởi động.

### Các file test

| File | Số test | Phủ gì |
| --- | --- | --- |
| `test_schemas.py` | 9 | `slugify` với 6 ca (có dấu, ký tự đặc biệt, khoảng trắng thừa, rỗng), mặc định của `ChannelCreate`, ràng buộc `duration_s >= 5`, `CaptionCreate` bắt buộc `text` |
| `test_channels_api.py` | 11 | Thứ tự danh sách template, sinh slug, slug trùng thêm hậu tố `-2`, template sai -> 422, duration sai -> 422, list/get/404, PATCH giữ slug, PATCH template sai -> 422, DELETE 204 rồi 404, `caption_count` đúng |
| `test_captions_api.py` | 8 | 404 khi kênh không tồn tại, tạo 201, thiếu `text` -> 422, sắp xếp theo `id`, PATCH từng trường, 404, DELETE 204/404, xoá kênh cascade về 0 caption |
| `test_music_api.py` | 7 | Sinh file `.wav` bằng stdlib `wave`, scan đọc mood từ thư mục con và duration, scan lần hai idempotent, xoá file trên đĩa thì scan loại dòng, bỏ qua `.txt`, file ở gốc nhận mood `calm`, DELETE 204/404 và không xoá file |
| `test_doctor.py` | 5 | `/api/health`, shape của báo cáo và `counts` cộng đúng tổng, khoá đã cấu hình -> `ok`, khoá thiếu -> `warn`, một mục `fail` kéo `overall` xuống `fail`, thư mục nhạc trống -> `warn` |
| `test_seed.py` | 6 | Ba kênh đúng slug, 18 caption, đủ ba template, chỉ kênh review bật giọng đọc, mọi caption `active`, seed lần hai trả 0, `SEED` không bị biến đổi |
| `test_ffmpeg.py` | 9 | Parse danh sách encoder/filter từ output thật, không nhầm dòng header, tên có dấu gạch (`libvpx-vp9`), `_run` ném `FFmpegError` kèm mã thoát, và các test gate bằng ffmpeg: năng lực bắt buộc, `probe()` video thật, `probe()` từ chối file chỉ có tiếng, `audio_duration()`, `run_ffmpeg()` báo thiếu file đầu vào |

### Mẫu viết test API

```python
def test_create_channel_generates_slug(client: TestClient) -> None:
    response = client.post("/api/channels", json={"name": "Thiên nhiên chill"})
    assert response.status_code == 201
    body = response.json()
    assert body["slug"] == "thien-nhien-chill"
    assert body["caption_count"] == 0
    assert body["duration_s"] == 30
```

```python
def test_create_channel_deduplicates_slug(
    client: TestClient, create_channel: CreateChannel
) -> None:
    create_channel(name="Kênh trùng tên")
    second = create_channel(name="Kênh trùng tên")
    assert second["slug"] == "kenh-trung-ten-2"
```

```python
def test_create_channel_rejects_short_duration(client: TestClient) -> None:
    response = client.post("/api/channels", json={"name": "Kênh lỗi", "duration_s": 2})
    assert response.status_code == 422
```

`CreateChannel = Callable[..., dict[str, object]]` khai báo ở đầu file test để mypy/pyright không
phàn nàn về fixture trả hàm.

### Đổi cấu hình trong test

`get_settings()` được `lru_cache`, nên không tạo instance mới — patch thuộc tính của instance
đang có:

```python
def test_scan_reads_music_dir(client: TestClient, monkeypatch: pytest.MonkeyPatch,
                              tmp_path: Path) -> None:
    monkeypatch.setattr(get_settings(), "music_dir", tmp_path)
```

Tương tự với `doctor_route.MUSIC_DIR`, hằng số mà module doctor import trực tiếp từ `paths`.

### Test cần ffmpeg

```python
requires_ffmpeg = pytest.mark.skipif(
    not get_settings().resolve_ffmpeg().exists(), reason="thiếu ffmpeg.exe trong tools/"
)

@requires_ffmpeg
def test_probe_reads_generated_clip(tmp_path: Path) -> None:
    ...
```

Mark này khai báo ngay trong `backend/tests/test_ffmpeg.py`. Máy chưa có `tools/ffmpeg.exe` sẽ
skip năm test cần binary thật; bốn test parse (dùng output mẫu và `_fake_run`) vẫn chạy.

### Hai cái bẫy đã gặp

- **Đừng monkeypatch `ffmpeg._run` khi muốn kiểm tra lỗi.** Logic `raise FFmpegError` nằm *bên
  trong* `_run`; patch nó nghĩa là bỏ qua đúng phần cần test và test sẽ pass giả. Muốn kiểm tra
  hành vi ném lỗi, gọi `_run` thật với một lệnh chắc chắn fail, ví dụ
  `[sys.executable, "-c", "import sys; sys.exit(1)"]`.
- **Đừng nhúng tiếng Việt vào `python -c` trên Windows.** Console mặc định dùng cp1252 và chuỗi
  sẽ bị mangle. Dùng marker ASCII trong lệnh con, và đặt `PYTHONIOENCODING=utf-8` khi cần in
  tiếng Việt ra stdout.

## Frontend

### Các file test

| File | Số test | Phủ gì |
| --- | --- | --- |
| `src/lib/format.test.ts` | 3 | `formatDuration`: phút và giây luôn hai chữ số, làm tròn giây lẻ (95.6 -> `1:36`), giữ phút vượt 60 (3600 -> `60:00`) |
| `src/lib/api.test.ts` | 3 | `api()` ghép prefix `/api`, truyền `method`/`body` nguyên trạng, ném `ApiError` kèm status và nội dung lỗi |
| `src/components/StatusDot.test.tsx` | 4 | Ba trạng thái -> đúng nhãn và đúng class màu (`bg-pos`/`bg-warn`/`bg-neg`), nhãn giữ một dòng để cột thẳng hàng |
| `src/components/PageShell.test.tsx` | 4 | `PageShell` render tiêu đề/phụ đề/actions, không render phần tử thừa khi thiếu props; `EmptyState` render lời dẫn/chi tiết/nhãn và vẽ khung 9:16 với ba vạch vùng an toàn |

### Stub `fetch`

```ts
function stubFetch(response: { ok: boolean; status: number; body: unknown }) {
  const fetchMock = vi.fn(async () => ({
    ok: response.ok,
    status: response.status,
    json: async () => response.body,
    text: async () =>
      typeof response.body === 'string' ? response.body : JSON.stringify(response.body),
  }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})
```

Stub trả object tối giản có `ok`/`status`/`json`/`text` chứ không dựng `Response` thật, vì
`api()` chỉ dùng bốn thứ đó. `unstubAllGlobals` trong `afterEach` là bắt buộc — quên là test
file khác nhận fetch giả.

### Query theo vai trò và text

```tsx
render(
  <PageShell title="Kho nhạc" subtitle="Nhạc nền trong assets/music" actions={<button>Quét</button>}>
    <p>Nội dung trang</p>
  </PageShell>,
)

expect(screen.getByRole('heading', { level: 1, name: 'Kho nhạc' })).toBeTruthy()
expect(screen.getByRole('button', { name: 'Quét' })).toBeTruthy()
```

Không thêm `data-testid` chỉ để test. Nếu một phần tử không query được bằng role/text thì đó
thường là dấu hiệu markup thiếu ngữ nghĩa — sửa markup, không thêm testid.

### Test class Tailwind

Test component trong project này có kiểm tra class (`bg-pos`, `aspect-9/16`, `border-dashed`).
Đây là chủ ý: hệ thiết kế là ràng buộc thật (màu trạng thái, tỉ lệ khung), không phải chi tiết
implementation. Nhưng chỉ assert những class mang ý nghĩa thiết kế, không assert toàn bộ chuỗi
class.

Khi query phần tử con bên trong một khung, scope lại:

```ts
const frame = container.querySelector('.aspect-9\\/16')
expect(frame?.querySelectorAll('.border-dashed')).toHaveLength(3)
```

Query `.border-dashed` trên toàn `container` sẽ đếm luôn viền của chính `EmptyState`.

## Chưa được phủ

Nói rõ để không ảo tưởng về độ an toàn:

| Khoảng trống | Vì sao | Khi nào cần lấp |
| --- | --- | --- |
| Pipeline render | Chưa có code | Phase 3 — test bằng `probe()` trên file thật |
| Provider Pixabay/Coverr/Pexels | Chưa có code | Phase 2 — cần stub HTTP, không gọi API thật trong test |
| Bốn trang Factory/Clips/Outputs/Schedule | Chỉ render `EmptyState`, không có logic | Khi trang có chức năng thật |
| `ChannelsPage`, `CaptionsPage`, `MusicPage`, `SettingsPage`, `DashboardPage` | Test trang CRUD chi phí cao, logic nằm ở backend đã được test | Khi trang có logic phức tạp (lọc, phân trang, optimistic update) |
| Migration Alembic | Test chạy `create_all`, không chạy migration | Khi có migration thứ hai |
| E2E (Playwright/Cypress) | Chưa cần cho tool một người dùng | Khi có luồng nhiều bước khó test đơn vị |
| Coverage threshold | Chưa bật công cụ đo | Khi độ phủ thấp trở thành vấn đề thật |

## Thêm test cho tính năng mới

1. Backend: tạo `backend/tests/test_<nhóm>.py`, dùng fixture `client`/`session` có sẵn.
2. Viết test cho **đường thành công trước**, rồi tới lỗi 404/422, rồi tới hành vi biên
   (idempotent, cascade, thứ tự sắp xếp).
3. Nếu thêm endpoint mới, thêm ít nhất: tạo -> đọc lại được, sửa -> đọc lại thấy thay đổi,
   xoá -> đọc lại 404, và id không tồn tại -> 404.
4. Frontend: test hàm thuần trước (nhanh, bền), test component dùng chung sau.
5. Chạy cả hai suite và bốn lệnh lint/build trước khi commit.
