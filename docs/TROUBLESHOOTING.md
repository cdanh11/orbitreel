# Xử lý sự cố

Tra cứu theo triệu chứng. Mỗi mục nêu nguyên nhân thật và cách xử lý đã kiểm chứng trên
Windows 11, Git Bash và cmd.

## Ba bước chẩn đoán chung

1. Mở trang **Cài đặt** hoặc gọi `GET /api/doctor`. Mục nào `fail` là nguyên nhân gốc; mục
   `warn` là thứ nên sửa nhưng không chặn.
2. Đọc cửa sổ **video-tool backend**. Traceback Python và log uvicorn nằm ở đó, không nằm trong
   trình duyệt.
3. Kiểm tra tiến trình và cổng:
   ```bat
   netstat -ano | findstr :8000
   netstat -ano | findstr :5173
   tasklist | findstr <PID>
   ```

## Cài đặt

### `setup.bat` báo chưa có uv và winget cũng fail

`setup.bat` cài uv bằng `winget install --id=astral-sh.uv -e`. Nếu winget bị chặn bởi policy
hoặc chưa đăng nhập Microsoft Store:

```bat
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Sau đó mở cmd mới và chạy lại `setup.bat`. Kiểm tra bằng `uv --version`.

### `setup.bat` không tải được ffmpeg

`scripts/install-ffmpeg.ps1` tải `ffmpeg-release-essentials.zip` từ gyan.dev và bỏ qua nếu
`tools/ffmpeg.exe` đã tồn tại. Nếu mạng chặn hoặc file zip hỏng:

1. Xoá file zip tạm trong `%TEMP%` nếu có.
2. Tự tải bản build essentials từ https://www.gyan.dev/ffmpeg/builds/.
3. Giải nén và chép `ffmpeg.exe`, `ffprobe.exe` vào `tools/`.
4. Hoặc trỏ tới bản đã có sẵn trong `.env`:
   ```
   FFMPEG_PATH=D:\ffmpeg\bin\ffmpeg.exe
   FFPROBE_PATH=D:\ffmpeg\bin\ffprobe.exe
   ```

Kiểm tra: `tools\ffmpeg.exe -version` phải in ra dòng phiên bản.

### `npm install` báo lỗi từ `AppData\Roaming\npm`

Shim npm trong `%AppData%\npm` có thể bị hỏng và được ưu tiên hơn bản cài cùng Node. `start.bat`
đã tự chèn đường dẫn Node thật vào đầu `PATH` khi phát hiện `npm --version` fail. Nếu bạn chạy
tay, làm tương tự trong phiên đó:

```bat
set "PATH=<thư mục chứa npm thật>;%PATH%"
npm --version
```

Cách sửa dứt điểm: xoá shim hỏng trong `%AppData%\npm` sau khi đã sao lưu. **Hỏi trước khi xoá**
— thư mục đó có thể chứa package global bạn đang dùng.

## Khởi động

### `start.bat` in "Chua khoi tao moi truong" rồi thoát

`backend\.venv\Scripts\python.exe` chưa tồn tại. Chạy `setup.bat` trước. Nếu `setup.bat` đã chạy
nhưng venv vẫn thiếu, tạo tay:

```bat
uv sync --directory backend
```

### Cửa sổ backend mở rồi đóng ngay

Đọc dòng lỗi trước khi cửa sổ biến mất bằng cách chạy tay trong một cmd thường:

```bat
cd backend
.venv\Scripts\python.exe -m app.bootstrap
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Ba nguyên nhân hay gặp: cổng 8000 đã bị chiếm (`[Errno 10048] address already in use`), thiếu
thư viện (`ModuleNotFoundError` -> chạy lại `uv sync --directory backend`), migration lỗi
(`alembic` traceback).

### Cổng 8000 hoặc 5173 đã bị chiếm

```bat
netstat -ano | findstr :8000
taskkill /PID <PID> /F
```

Nếu Vite không lấy được 5173 nó sẽ tự chuyển sang 5174. Ứng dụng vẫn chạy vì request `/api` đi
qua proxy của Vite, nhưng `FRONTEND_ORIGIN` trong `.env` sẽ không khớp nếu bạn gọi thẳng backend
từ một origin khác.

### `bootstrap` crash với `UnicodeEncodeError` khi redirect output

`app/bootstrap.py` in ra dòng tiếng Việt `bootstrap xong, kênh được seed: N`. Trong cửa sổ cmd
thường thì không sao (Python dùng UTF-8 khi ghi ra console Windows), nhưng nếu redirect stdout
sang file hoặc pipe trong một số shell, Python rơi về mã cp1252 và ném:

```
UnicodeEncodeError: 'charmap' codec can't encode characters in position 21-23
```

Migration và seed **đã chạy xong** trước dòng print đó, nên dữ liệu vẫn đúng — chỉ có mã thoát
là khác 0, và trong chuỗi `&&` của `start.bat` thì uvicorn sẽ không được khởi động.

Xử lý:

```bat
set PYTHONUTF8=1
```

hoặc chạy với cờ tương đương:

```bash
uv run --directory backend python -X utf8 -m app.bootstrap
```

### Đổi code backend nhưng hành vi không đổi

`start.bat` khởi động uvicorn **không kèm `--reload`**. Mọi thay đổi trong `backend/app/` chỉ có
hiệu lực sau khi đóng cửa sổ backend và chạy lại `start.bat`. Muốn reload tự động khi phát
triển:

```bash
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Đây là lý do `GET /api/doctor` có thể trả kết quả của phiên bản code cũ — kiểm tra bằng cách đối
chiếu số mục trong `checks` với số hàm `_check_*` trong `backend/app/api/routes/doctor.py`.

## Giao diện

### Trang trắng, console báo lỗi `fetch`

Backend chưa chạy hoặc đang ở cổng khác. Dòng lỗi đỏ trên trang Cài đặt là message thô của
`TypeError: Failed to fetch`. Kiểm tra:

```bash
curl http://127.0.0.1:8000/api/health
```

Phải trả `{"status":"ok"}`.

### `curl http://127.0.0.1:5173` không kết nối được nhưng trình duyệt vào được

Vite dev server bind theo hostname `localhost`. Dùng:

```bash
curl http://localhost:5173
```

Ngược lại, backend chỉ bind `127.0.0.1` nên `curl http://localhost:8000/api/health` có thể fail
trên máy phân giải `localhost` sang IPv6 (`::1`).

### Chữ tiếng Việt trong giao diện hiển thị bằng font hệ thống

Font Be Vietnam Pro được nạp từ `frontend/public/fonts/` qua hai rule `@font-face` trong
`src/index.css` (trọng số 400 và 500). Kiểm tra:

1. Hai file `BeVietnamPro-Regular.ttf` và `BeVietnamPro-Medium.ttf` có trong
   `frontend/public/fonts/`.
2. Tab Network có request `/fonts/BeVietnamPro-Regular.ttf` trả 200.
3. Trong console: `document.fonts.check('400 14px "Be Vietnam Pro"')` phải trả `true`.

Nếu file mới được thêm vào, hard refresh (Ctrl+F5) vì trình duyệt cache font.

### Sửa giao diện nhưng không thấy đổi

Vite hot-reload thường áp dụng ngay. Nếu không:

- Kiểm tra cửa sổ frontend có báo lỗi biên dịch không.
- Ctrl+F5 để bỏ qua cache.
- `npm run build` rồi `npm run preview` để xem bản production thật.

## Dữ liệu

### Nhạc quét vào nhưng `duration_s` bằng 0

mutagen không đọc được thời lượng của một số file, điển hình là `.wav` (nó trả về container
`WAVE` với `info` là `None`). Code đã có fallback sang `ffprobe -show_entries format=duration`.
Nếu vẫn bằng 0:

1. `doctor` mục `ffprobe.exe` phải là `ok`.
2. Thử tay: `tools\ffprobe.exe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 <file>`.
3. File hỏng hoặc codec lạ — mở bằng trình phát nhạc để kiểm tra.

### Nhạc nhận sai mood

`mood` lấy từ **tên thư mục con** chứa file:

```
assets/music/lofi/morning.mp3    -> mood "lofi"
assets/music/morning.mp3         -> mood "calm"
```

Đổi mood bằng cách chuyển file sang thư mục khác rồi chạy `POST /api/music/scan` (nút **Quét
thư mục nhạc** trên trang Nhạc). Scan đồng bộ hai chiều nên dòng cũ sẽ bị xoá và dòng mới được
thêm.

### Xoá nhạc trên trang Nhạc rồi quét lại thì nó quay về

`DELETE /api/music/{id}` chỉ xoá dòng trong database, **không xoá file trên đĩa**. Muốn nó biến
mất hẳn, xoá file trong `assets/music/` rồi quét lại.

### Slug kênh không như mong đợi

`slugify()` bỏ dấu và gộp mọi ký tự không phải `[a-z0-9]` thành một dấu gạch:

| Tên | Slug sinh ra |
| --- | --- |
| `Nhạc & lời` | `nhac-loi` |
| `Review nhanh 2026` | `review-nhanh-2026` |
| `!!!` | `kenh` |

Kênh seed thứ hai có slug `nhac-va-loi` vì seed đặt slug **bằng tay** trong
`app/services/seed.py`, không qua `slugify()`. API không cho phép client gửi slug, nên kênh bạn
tạo qua giao diện luôn theo bảng trên. Slug không đổi được qua PATCH.

### `database is locked`

Một tiến trình khác đang ghi vào `data/app.db` — thường là hai cửa sổ backend mở cùng lúc, hoặc
một công cụ xem SQLite đang giữ khoá ghi. Đóng tiến trình thừa, kiểm tra bằng
`netstat -ano | findstr :8000`.

### Muốn bắt đầu lại từ đầu với dữ liệu mẫu

Database là file duy nhất `data/app.db`. Đóng backend, đổi tên file để giữ bản cũ
(`ren data\app.db app.db.bak`), rồi chạy lại `start.bat` — `app.bootstrap` sẽ migrate và seed ba
kênh cùng 18 caption. **Không xoá file khi chưa hỏi**, và nhớ `out/` cùng `cache/` không bị ảnh
hưởng.

### `alembic: Target database is not up to date`

Có migration chưa áp dụng. Chạy:

```bash
uv run --directory backend alembic upgrade head
```

Nếu bạn vừa sinh migration mới và autogenerate than phiền, chắc chắn model đã được import trong
`app/models/__init__.py` — Alembic chỉ thấy bảng nào được import vào `Base.metadata`.

## Test và lint

### Test ffmpeg bị skip

```
s....  [ 44%]
```

Năm test cần `tools/ffmpeg.exe` bị skip theo thiết kế. Cài ffmpeg (xem mục cài đặt) rồi chạy lại
để phủ đủ. Bốn test parse vẫn chạy bình thường vì dùng output mẫu.

### `StarletteDeprecationWarning` khi chạy pytest

```
Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
```

Thông báo của thư viện, không ảnh hưởng kết quả. Bỏ qua cho tới khi FastAPI chuyển hẳn sang
client mới.

### `UnicodeEncodeError: 'charmap' codec can't encode character` khi chạy script

Console Windows mặc định dùng cp1252. Đặt biến môi trường cho phiên đó:

```bash
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe <script>
```

Hoặc trong cmd: `chcp 65001` rồi chạy lại.

### ruff báo `B008` ở mọi chỗ có `Depends()`

FastAPI bắt buộc gọi `Depends()` ngay trong tham số mặc định. Repo đã khai báo trong
`backend/pyproject.toml`:

```toml
[tool.ruff.lint.flake8-bugbear]
extend-immutable-calls = ["fastapi.Depends"]
```

Nếu bạn vẫn thấy B008, kiểm tra mình đang chạy ruff từ thư mục `backend/` (nơi có
`pyproject.toml`) chứ không phải từ thư mục cha.

### `npm run lint` báo `react/set-state-in-effect`

Bạn đang `setState` đồng bộ trong thân `useEffect`. Đổi sang mẫu có cờ `alive`:

```tsx
useEffect(() => {
  let alive = true
  fetchData()
    .then((next) => { if (alive) setState(next) })
    .catch(() => { if (alive) setError('...') })
  return () => { alive = false }
}, [])
```

### `npm run build` fail với lỗi TS

Ba cờ đang bật sẽ bắt lỗi mà dev server bỏ qua: `noUnusedLocals`, `noUnusedParameters`,
`erasableSyntaxOnly`. Xoá biến không dùng, và đừng dùng `enum` hay tham số property trong
TypeScript — dùng `const` object hoặc union type.

## Khoá API

### `doctor` báo `warn` cho cả ba khoá

Chưa có `.env` hoặc `.env` trống. Chép `.env.example` thành `.env` ở thư mục gốc rồi điền khoá,
sau đó **khởi động lại backend** (Settings đọc `.env` một lần lúc import qua `lru_cache`).

Hiện tại ba khoá chỉ ảnh hưởng tới mục `warn` trong doctor; chưa có provider nào gọi API thật
cho tới Phase 2.

### Khoá đã điền nhưng vẫn `warn`

1. File phải là `.env` nằm ở **thư mục gốc repo**, không phải trong `backend/`.
2. Không có dấu cách quanh `=` và không bọc giá trị trong dấu nháy.
3. Khởi động lại backend.
4. Đối chiếu `doctor`: mục đã nhận khoá sẽ báo `đã cấu hình (N ký tự)` — so số ký tự với khoá
   thật để biết có bị thừa khoảng trắng hay không.

## Vẫn không sửa được

Thu thập bốn thứ này trước khi hỏi:

1. Toàn bộ JSON của `GET /api/doctor`.
2. Traceback trong cửa sổ backend.
3. Lỗi trong console trình duyệt và tab Network (status của request `/api/...`).
4. Kết quả của `uv --version`, `node --version`, `tools\ffmpeg.exe -version`.
