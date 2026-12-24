# Bảo mật

Công cụ này chạy hoàn toàn trên máy của bạn, một người dùng, không có xác thực. Tài liệu này
ghi rõ ranh giới bảo mật mà code hiện tại đang giữ, những giả định bạn phải tự chịu trách
nhiệm, và cách báo lỗ hổng.

## Phạm vi đe doạ

| Giả định | Chi tiết |
| --- | --- |
| Ai dùng được máy thì dùng được tool | Không có đăng nhập, không phân quyền |
| Backend chỉ phục vụ máy cục bộ | uvicorn bind `127.0.0.1`, không bind `0.0.0.0` |
| Trình duyệt và backend cùng một máy | Vite proxy `/api`, `/media` sang `127.0.0.1:8000` |
| Dữ liệu không rời khỏi máy | Chỉ có request tới API của Pixabay/Coverr/Pexels (Phase 2) và TTS (Phase 5) |

Nếu bạn đổi `API_HOST` sang `0.0.0.0` hoặc đặt tool sau một reverse proxy công khai, mọi đảm
bảo bên dưới mất hiệu lực: bất kỳ ai truy cập được đều xoá/sửa kênh và đọc toàn bộ file trong
ba thư mục media. Đừng làm vậy khi chưa tự thêm lớp xác thực.

## Khoá API

- Khoá nằm trong `.env` ở thư mục gốc. File này được liệt kê trong `.gitignore`.
- `.env.example` đi kèm repo **không chứa khoá thật**, chỉ có key trống và comment hướng dẫn.
- Backend đọc `.env` qua `pydantic-settings` với `extra="ignore"`, không in giá trị khoá ra
  log. `GET /api/doctor` chỉ báo `đã cấu hình (N ký tự)`, không trả nội dung khoá.
- Khoá được truyền cho provider qua header/query của request HTTPS tới chính domain của nhà
  cung cấp, không đi qua bên thứ ba.

Nếu bạn lỡ commit khoá: thu hồi khoá trên trang quản lý của nhà cung cấp trước, rồi mới xoá
khỏi lịch sử git. Đổi khoá luôn rẻ hơn là dò lịch sử.

## Phục vụ file tĩnh

`backend/app/main.py` mount đúng ba thư mục:

```python
app.mount("/media/out", StaticFiles(directory=str(settings.out_dir)), name="out")
app.mount("/media/cache", StaticFiles(directory=str(settings.cache_dir)), name="cache")
app.mount("/media/assets", StaticFiles(directory=str(settings.music_dir.parent)), name="assets")
```

`PROJECT_ROOT` **cố tình không được mount**. Mount thư mục gốc sẽ cho phép đọc `.env` (chứa
khoá API), `data/app.db` và toàn bộ mã nguồn qua một request GET. Nếu cần phục vụ thêm thư mục
mới, mount đúng thư mục đó, không mount cha của nó.

## CORS

`CORSMiddleware` chỉ cho phép một origin duy nhất lấy từ `settings.frontend_origin`
(mặc định `http://localhost:5173`). `allow_methods` và `allow_headers` để `*` vì origin đã bị
giới hạn; nếu bạn thêm origin công khai, phải siết lại hai giá trị này.

## Gọi tiến trình ngoài

Mọi lời gọi ffmpeg/ffprobe đi qua `app/core/ffmpeg.py`:

- `subprocess.run(cmd, ...)` với `cmd` là **list**, không dùng `shell=True`. Ký tự đặc biệt
  trong tên file không bị shell diễn giải.
- `capture_output=True`, `encoding="utf-8"`, `errors="replace"` để log tiếng Việt không vỡ.
- Có `timeout` ở mọi lời gọi: 60s cho version/encoder/filter, 120s cho probe, 600s mặc định
  cho `_run`, 1800s cho `run_ffmpeg`. Không có lệnh nào treo vô hạn.
- Mã thoát khác 0 ném `FFmpegError(message, stderr)`; stderr được giữ lại để hiển thị, không
  được nuốt.

Đường dẫn binary lấy từ `settings.resolve_ffmpeg()`/`resolve_ffprobe()`. Nếu bạn đặt
`FFMPEG_PATH` trong `.env` thì bạn đang tin chính file `.env` của mình — đừng để người khác
ghi được file đó.

Khi thêm lời gọi tiến trình mới (Phase 3 render), giữ nguyên ba quy tắc: list args, có
timeout, không `shell=True`.

## Truy vấn database

Mọi truy vấn dùng SQLAlchemy Core/ORM với tham số được bind (`select(...).where(...)`), không
nối chuỗi SQL tay. Không có raw SQL trong `backend/app/`.

## Đầu vào từ người dùng

- Schema pydantic kiểm tra độ dài và khoảng giá trị: `name` 1–120 ký tự, `text` 1–1000 ký tự,
  `duration_s` 5–180, `fps` 15–60, `width`/`height` ≥ 240.
- `template` được đối chiếu với tập giá trị của `TemplateKind`, sai thì trả 422.
- Chuỗi do người dùng nhập **không** được đưa vào tên file. `slugify()` chỉ giữ `[a-z0-9-]`
  và fallback về `"kenh"` nếu kết quả rỗng, nên slug không chứa ký tự đường dẫn.
- Endpoint quét nhạc (`POST /api/music/scan`) chỉ đọc trong `settings.music_dir`, lọc theo
  tập đuôi `.mp3 .m4a .wav .flac .ogg`; không nhận đường dẫn từ request.

Chưa có endpoint upload nào. Khi Phase 6 thêm upload video, bắt buộc: kiểm tra phần mở rộng
và MIME, từ chối đường dẫn chứa `..`, sinh tên file mới bằng `uuid` thay vì dùng tên client
gửi lên, và giới hạn kích thước.

## XSS và nội dung hiển thị

Frontend render bằng React, mọi chuỗi đi qua JSX escaping. Không có chỗ nào dùng
`dangerouslySetInnerHTML`. Caption, hook và hashtag là văn bản người dùng nhập và được hiển thị
nguyên trạng; đừng chuyển sang `innerHTML` khi cần format.

## Chuỗi cung ứng

- Backend có `backend/uv.lock`, frontend có `frontend/package-lock.json`. Lưu ý
  `backend/.gitignore` đang loại trừ `uv.lock` (mặc định của template uv dành cho thư viện);
  với một ứng dụng thì nên commit lock file, xem [docs/DECISIONS.md](docs/DECISIONS.md).
- ffmpeg binary tải từ `https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip`
  bởi `scripts/install-ffmpeg.ps1`, không vào git. Nếu bạn không tin nguồn đó, tự tải bản
  build từ trang chủ ffmpeg và đặt vào `tools/`.
- Font Be Vietnam Pro được commit trong `assets/fonts/` kèm giấy phép OFL, không tải lúc chạy.

## Những thứ công cụ này không làm

- Không tự đăng bài lên mạng xã hội. Mọi upload do bạn thực hiện thủ công.
- Không crawl. Chỉ dùng API chính thức. Pexels bị chặn crawl theo điều khoản của họ, nên
  provider Pexels chỉ hoạt động khi có key.
- Không gửi dữ liệu của bạn đi đâu ngoài các API bạn tự cấu hình khoá.
- Không kiểm tra bản quyền nhạc. Trường `music.license` mặc định `royalty-free` chỉ là nhãn
  quản lý; bạn phải tự chắc chắn có quyền dùng file nhạc trước khi xuất bản video.

## Báo lỗ hổng

Repo này chưa có kênh bảo mật riêng. Nếu bạn phát hiện vấn đề (đọc được file ngoài ba thư mục
media, khoá API bị lộ ra log, lệnh ffmpeg bị tiêm tham số), hãy:

1. Không mở issue công khai kèm cách khai thác chi tiết.
2. Liên hệ trực tiếp người bảo trì repo, mô tả bước tái hiện và phiên bản code.
3. Nếu vấn đề nằm ở thư viện bên thứ ba (FastAPI, SQLAlchemy, ffmpeg...), kiểm tra advisory
   của thư viện đó trước — thường đã có bản vá.
