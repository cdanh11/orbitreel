# Tham chiếu API

Backend FastAPI phục vụ tại `http://127.0.0.1:8000`. Tài liệu tương tác Swagger UI ở
`/docs`, ReDoc ở `/redoc`, OpenAPI JSON ở `/openapi.json`.

## Quy ước chung

| Mục | Giá trị |
| --- | --- |
| Prefix | Mọi endpoint nghiệp vụ nằm dưới `/api` |
| Kiểu nội dung | `application/json` cho cả request và response |
| Mã hoá | UTF-8, tiếng Việt có dấu trả về nguyên trạng (`ensure_ascii=False`) |
| Khoá chính | `id` số nguyên tự tăng |
| Thời gian | ISO 8601 không kèm múi giờ, ví dụ `2026-11-19T03:16:02.829365` |
| Xác thực | Không có |

### Mã trạng thái

| Mã | Khi nào |
| --- | --- |
| 200 | GET thành công, PATCH thành công |
| 201 | POST tạo mới tài nguyên |
| 204 | DELETE thành công, không có body |
| 404 | Không tìm thấy tài nguyên theo `id`, hoặc kênh cha không tồn tại |
| 422 | Body sai ràng buộc của pydantic, hoặc `template` không hợp lệ |
| 500 | Lỗi không mong đợi — xem log cửa sổ backend |

### Hai dạng lỗi

Lỗi nghiệp vụ do code ném ra có `detail` là chuỗi tiếng Việt:

```json
{"detail": "Không tìm thấy kênh"}
```

Lỗi validate do pydantic sinh ra có `detail` là mảng, mỗi phần tử chỉ rõ trường và lý do:

```json
{
  "detail": [
    {
      "type": "greater_than_equal",
      "loc": ["body", "duration_s"],
      "msg": "Input should be greater than or equal to 5",
      "input": 2,
      "ctx": {"ge": 5}
    }
  ]
}
```

Frontend bọc cả hai dạng vào `ApiError(status, message)`; `message` là body thô nên khi hiển thị
cho người dùng cần đọc `detail` nếu có.

---

## Hệ thống

### `GET /api/health`

Kiểm tra backend đang sống. Không chạm database.

```json
{"status": "ok"}
```

### `GET /api/doctor`

Báo cáo môi trường. Chạy kiểm tra thật mỗi lần gọi (gọi ffmpeg, ghi file thử vào ba thư mục,
đếm dung lượng) nên chậm hơn các endpoint khác khoảng vài trăm mili giây.

```json
{
  "overall": "warn",
  "project_root": "D:\\Projects\\video-tool",
  "checks": [
    {"key": "python", "label": "Python", "status": "ok",
     "detail": "3.12.16 - đúng phiên bản khuyến nghị"},
    {"key": "ffmpeg", "label": "ffmpeg.exe", "status": "ok",
     "detail": "D:\\Projects\\video-tool\\tools\\ffmpeg.exe"},
    {"key": "ffprobe", "label": "ffprobe.exe", "status": "ok",
     "detail": "D:\\Projects\\video-tool\\tools\\ffprobe.exe"},
    {"key": "ffmpeg_version", "label": "Phiên bản ffmpeg", "status": "ok",
     "detail": "ffmpeg version 9.0.2-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers"},
    {"key": "encoders", "label": "Encoder", "status": "ok",
     "detail": "libx264, aac"},
    {"key": "filters", "label": "Filter", "status": "ok",
     "detail": "đủ overlay, subtitles, loudnorm, sidechaincompress, scale, crop"},
    {"key": "pixabay", "label": "Pixabay API key", "status": "ok",
     "detail": "đã cấu hình (34 ký tự)"},
    {"key": "coverr", "label": "Coverr API key", "status": "ok",
     "detail": "đã cấu hình (32 ký tự)"},
    {"key": "pexels", "label": "Pexels API key", "status": "warn",
     "detail": "chưa có - Pexels đang tạm dừng cấp key, provider này chỉ chạy khi có key"},
    {"key": "writable", "label": "Quyền ghi thư mục", "status": "ok",
     "detail": "data, cache, out"},
    {"key": "disk", "label": "Dung lượng còn trống", "status": "ok",
     "detail": "43.3 GB trên ổ D:"},
    {"key": "fonts", "label": "Font tiếng Việt", "status": "ok",
     "detail": "BeVietnamPro-Bold.ttf, BeVietnamPro-ExtraBold.ttf, BeVietnamPro-Medium.ttf, BeVietnamPro-Regular.ttf, BeVietnamPro-SemiBold.ttf"},
    {"key": "music", "label": "Kho nhạc nền", "status": "warn",
     "detail": "D:\\Projects\\video-tool\\assets\\music trống - video sẽ không có âm thanh"},
    {"key": "database", "label": "Database", "status": "ok",
     "detail": "D:\\Projects\\video-tool\\data\\app.db (64 KB)"}
  ],
  "counts": {"ok": 12, "warn": 2, "fail": 0}
}
```

`status` của mỗi mục là `ok`, `warn` hoặc `fail`. `overall` là mức tệ nhất: có bất kỳ `fail`
nào thì `overall = "fail"`, không có `fail` nhưng có `warn` thì `overall = "warn"`.

Ba mục `ffmpeg_version`, `encoders`, `filters` chỉ xuất hiện khi `tools/ffmpeg.exe` tồn tại;
trên máy chưa cài ffmpeg, `checks` sẽ có 11 mục.

Khoá API **không bao giờ được trả về nội dung**, chỉ trả số ký tự.

---

## Kênh

### `GET /api/channels`

Danh sách kênh, sắp xếp theo `id` tăng dần.

```bash
curl http://127.0.0.1:8000/api/channels
```

```json
[
  {
    "name": "Thiên nhiên chill",
    "description": "Reel phong cảnh dịu nhẹ, hook ngắn, không giọng đọc",
    "template": "minimal_hook",
    "voice_enabled": false,
    "voice": null,
    "music_mood": "calm",
    "source_query": "nature forest sunrise",
    "duration_s": 30,
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "accent_color": "#3fb950",
    "font_name": "BeVietnamPro-SemiBold",
    "watermark": false,
    "active": true,
    "id": 1,
    "slug": "thien-nhien-chill",
    "caption_count": 6
  }
]
```

`caption_count` được đếm riêng cho từng kênh nên đây là N+1 query; ở quy mô vài chục kênh thì
không đáng kể, nếu sau này cần tối ưu thì đổi thành một query `group by`.

### `POST /api/channels`

Tạo kênh. Trả `201`.

Body tối thiểu chỉ cần `name`; các trường còn lại nhận giá trị mặc định:

| Trường | Kiểu | Mặc định | Ràng buộc |
| --- | --- | --- | --- |
| `name` | string | — | bắt buộc, 1–120 ký tự |
| `description` | string | `""` | tối đa 500 |
| `template` | string | `"title_card"` | phải thuộc `title_card` / `karaoke` / `minimal_hook` |
| `voice_enabled` | bool | `false` | |
| `voice` | string \| null | `null` | |
| `music_mood` | string \| null | `null` | |
| `source_query` | string | `""` | tối đa 200 |
| `duration_s` | int | `30` | 5–180 |
| `width` | int | `1080` | ≥ 240 |
| `height` | int | `1920` | ≥ 240 |
| `fps` | int | `30` | 15–60 |
| `accent_color` | string | `"#3fb950"` | tối đa 9 |
| `font_name` | string | `"BeVietnamPro-SemiBold"` | tối đa 80 |
| `watermark` | bool | `false` | |
| `active` | bool | `true` | |

```bash
curl -X POST http://127.0.0.1:8000/api/channels \
  -H "Content-Type: application/json" \
  -d '{"name":"Sáng sớm cafe","source_query":"coffee morning","music_mood":"calm"}'
```

Slug được sinh từ `name` bằng `slugify()`: bỏ dấu tiếng Việt qua NFKD, giữ `[a-z0-9]`, gộp mọi
chuỗi ký tự khác thành một dấu gạch, cắt gạch ở hai đầu. Nếu rỗng thì dùng `"kenh"`.

| `name` | `slug` |
| --- | --- |
| `Thiên nhiên chill` | `thien-nhien-chill` |
| `Nhạc & lời` | `nhac-loi` |
| `Sáng sớm cafe` | `sang-som-cafe` |
| `!!!` | `kenh` |

Slug trùng thì tự thêm hậu tố số: kênh thứ hai tên `Kênh trùng tên` nhận `kenh-trung-ten-2`,
kênh thứ ba nhận `kenh-trung-ten-3`. Client không gửi được slug.

Lỗi `template`:

```bash
curl -X POST http://127.0.0.1:8000/api/channels \
  -H "Content-Type: application/json" \
  -d '{"name":"Test","template":"khong-co-that"}'
```

```json
{"detail": "Template không hợp lệ: khong-co-that"}
```

### `GET /api/channels/{id}`

Một kênh, cùng shape với phần tử của danh sách. `404` nếu không có:

```json
{"detail": "Không tìm thấy kênh"}
```

### `PATCH /api/channels/{id}`

Cập nhật từng phần: chỉ trường nào có mặt trong body mới bị ghi đè (`exclude_unset=True`).
Trả `200` với kênh sau khi sửa.

```bash
curl -X PATCH http://127.0.0.1:8000/api/channels/1 \
  -H "Content-Type: application/json" \
  -d '{"duration_s":45,"active":false}'
```

- `slug` không đổi được qua PATCH, kể cả khi đổi `name`.
- `template` sai vẫn trả `422` với thông điệp như POST.
- `width`, `height`, `fps` không có trong `ChannelUpdate` — muốn đổi kích thước khung thì sửa
  trực tiếp database hoặc mở rộng schema.
- `404` nếu `id` không tồn tại.

### `DELETE /api/channels/{id}`

Trả `204`, không body. Caption của kênh bị xoá theo (`ON DELETE CASCADE`). Gọi lần hai với cùng
`id` trả `404`.

### `GET /api/channels/templates`

Danh sách template chữ, thứ tự đúng bằng thứ tự khai báo trong `TemplateKind`. Route này phải
nằm **trước** `/api/channels/{channel_id}` trong file để `templates` không bị hiểu là `id`.

```json
[
  {"id": "title_card", "label": "Title card + caption tĩnh"},
  {"id": "karaoke", "label": "Phụ đề karaoke từng từ"},
  {"id": "minimal_hook", "label": "Hook ngắn tối giản"}
]
```

---

## Caption

### `GET /api/channels/{channel_id}/captions`

Caption của một kênh, sắp xếp theo `id` tăng dần. Trả `404` với `detail` `"Không tìm thấy kênh"`
nếu kênh cha không tồn tại — không trả mảng rỗng, để client phân biệt được "kênh sai" với
"kênh chưa có caption".

```json
[
  {
    "hook": "Hít vào thật sâu",
    "text": "Có những buổi sáng không cần lý do để đẹp, chỉ cần bạn chịu dừng lại ba giây.",
    "hashtags": ["#thiennhien", "#chill", "#binhyen"],
    "active": true,
    "id": 1,
    "channel_id": 1,
    "used_count": 0,
    "last_used_at": null
  }
]
```

### `POST /api/channels/{channel_id}/captions`

Trả `201`.

| Trường | Kiểu | Mặc định | Ràng buộc |
| --- | --- | --- | --- |
| `hook` | string | `""` | tối đa 200 |
| `text` | string | — | bắt buộc, 1–1000 ký tự |
| `hashtags` | array[string] | `[]` | |
| `active` | bool | `true` | |

```bash
curl -X POST http://127.0.0.1:8000/api/channels/1/captions \
  -H "Content-Type: application/json" \
  -d '{"hook":"Thử một lần","text":"Không cần hoàn hảo, chỉ cần bắt đầu.","hashtags":["#chill"]}'
```

Thiếu `text` trả `422` dạng mảng của pydantic với `"loc": ["body", "text"]`. `used_count` và
`last_used_at` do hệ thống cập nhật, client không gửi được.

### `PATCH /api/captions/{caption_id}`

Cập nhật từng phần: `hook`, `text`, `hashtags`, `active`. Trả `200`. `404` với
`detail` `"Không tìm thấy caption"`.

Lưu ý route caption nằm ở gốc (`/api/captions/{id}`), không lồng dưới kênh, vì client luôn có
sẵn `id` sau khi liệt kê.

### `DELETE /api/captions/{caption_id}`

Trả `204`. Lần hai trả `404`.

---

## Nhạc

### `GET /api/music`

Danh sách nhạc đã quét, sắp xếp theo `title`. Collation mặc định của SQLite là so sánh nhị
phân, nên chữ hoa xếp trước chữ thường.

Kho nhạc trống thì trả `[]`. Với một file `assets/music/lofi/that-sang-lofi.wav` dài 3 giây:

```json
[
  {
    "id": 1,
    "path": "D:\\Projects\\video-tool\\assets\\music\\lofi\\that-sang-lofi.wav",
    "title": "that-sang-lofi",
    "mood": "lofi",
    "bpm": null,
    "duration_s": 3.0,
    "license": "royalty-free",
    "used_count": 0
  }
]
```

`path` là đường dẫn tuyệt đối trên máy bạn — endpoint này chỉ phục vụ giao diện cục bộ. Khi
phát file, frontend dùng `/media/assets/...`, không dùng `path`.

### `POST /api/music/scan`

Quét đệ quy `assets/music/`, đối chiếu với database và đồng bộ hai chiều.

```json
{"added": 1, "removed": 0, "total": 1}
```

Hành vi cụ thể:

- Đuôi được nhận: `.mp3`, `.m4a`, `.wav`, `.flac`, `.ogg` (không phân biệt hoa thường). File
  khác đuôi bị bỏ qua.
- `title` lấy từ tên file không kèm đuôi.
- `mood` lấy từ **tên thư mục con chứa file**; file nằm ngay trong `assets/music/` nhận mood
  `"calm"`.
- `duration_s` đọc bằng mutagen; nếu mutagen không trả thời lượng (thường gặp với `.wav`) thì
  fallback sang `ffprobe -show_entries format=duration`. Nếu ffprobe cũng lỗi thì ghi `0.0`.
- So khớp theo đường dẫn đã `resolve()`, nên idempotent: quét lần hai liên tiếp trả
  `{"added": 0, "removed": 0, "total": n}`.
- File đã bị xoá trên đĩa thì dòng tương ứng bị xoá khỏi database (`removed`).
- Scan **không xoá file nào trên đĩa**.

Thời lượng được đọc cho từng file mới nên scan một kho nhạc lớn sẽ chậm; đây là thao tác thủ
công, không chạy định kỳ.

### `DELETE /api/music/{id}`

Trả `204`. Chỉ xoá dòng trong database, **file nhạc vẫn nằm trên đĩa** và sẽ được thêm lại ở
lần scan kế tiếp. `404` với `detail` `"Không tìm thấy bản nhạc"`.

---

## File tĩnh

Ba mount riêng, phục vụ bằng `StaticFiles`:

| Đường dẫn | Thư mục | Nội dung |
| --- | --- | --- |
| `/media/out/` | `out/` | Video thành phẩm (Phase 7 mới có file) |
| `/media/cache/` | `cache/` | Clip đã tải, gồm `cache/clips/` |
| `/media/assets/` | `assets/` | Nhạc trong `assets/music/`, font trong `assets/fonts/` |

Ví dụ: `assets/music/lofi/that-sang-lofi.wav` đọc được ở
`http://127.0.0.1:8000/media/assets/music/lofi/that-sang-lofi.wav`.

`PROJECT_ROOT` cố tình không được mount để `.env`, `data/app.db` và mã nguồn không đọc được qua
HTTP. Xem [SECURITY.md](../SECURITY.md).

---

## Thử nhanh bằng curl

Backend phải đang chạy (`start.bat` hoặc `uv run --directory backend uvicorn app.main:app
--host 127.0.0.1 --port 8000`).

```bash
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/doctor
curl http://127.0.0.1:8000/api/channels
curl http://127.0.0.1:8000/api/channels/1/captions
curl http://127.0.0.1:8000/api/clips
curl http://127.0.0.1:8000/api/jobs
curl http://127.0.0.1:8000/api/outputs
curl http://127.0.0.1:8000/api/dashboard/stats
curl -X POST http://127.0.0.1:8000/api/jobs/quick-start -H "Content-Type: application/json" -d "{}"
curl http://127.0.0.1:8000/api/schedules
```

Frontend dev server cũng proxy hai prefix này, nên `curl http://localhost:5173/api/channels`
cho cùng kết quả khi Vite đang chạy.

Lưu ý trên Windows: `curl http://127.0.0.1:5173` có thể trả về lỗi kết nối trong khi
`http://localhost:5173` hoạt động, vì Vite bind theo hostname. Backend thì ngược lại, chỉ bind
`127.0.0.1`.

---

## Nhóm endpoint đã có

Các nhóm dưới đây đã hoạt động; schema đầy đủ xem tại `http://127.0.0.1:8000/docs` hoặc
`backend/app/api/routes/`:

| Nhóm | Route chính |
| --- | --- |
| Clip | `GET /api/clips`, `POST /api/clips/fetch`, `DELETE /api/clips/{id}` |
| Job *(Legacy)* | `GET/POST /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs/quick-start`, `DELETE /api/jobs/{id}` |
| Thành phẩm | `GET /api/outputs`, `GET /api/outputs/archival-status`, `POST /api/outputs/archive-now`, `POST /api/outputs/{id}/mark-published`, `DELETE /api/outputs/{id}` |
| Dashboard | `GET /api/dashboard/stats?days=30` |
| Lịch chạy *(Legacy)* | `GET/POST /api/schedules`, `POST /api/schedules/start|stop`, `GET /api/schedules/status` |

Nếu đặt `SCHEDULER_API_KEY`, ba endpoint scheduler yêu cầu header `X-Scheduler-Key`.

---

## Hệ sinh thái API OrbitReel (v2 → v5.0)

### 1. AI Studio & 2D Physics ASMR (`routes/projects.py`)

| Method & Path | Mô tả | Ghi chú v5.0 |
| :--- | :--- | :--- |
| `GET /api/projects` | Liệt kê dự án (`channel_id`, `status`, `content_type`) | Hoạt động |
| `GET /api/projects/{id}` | Chi tiết dự án, `qa_report`, `social_package`, `scenes` | Hoạt động |
| `POST /api/projects/physics-asmr` | Tạo & render video **2D Physics ASMR 60 FPS** (`plinko_maze`, `ring_escape`, `growing_ball`, `ball_duel`; Phase 5B mở rộng thêm `ball_multiply`, `pendulum_wave`, `block_breaker`, `territory_war`, `gravity_sand`) | **Trụ cột 1 chính** |
| `POST /api/projects/ai-visual` *(Phase 5C)* | Tạo & render **AI Visual Storytelling & Foley ASMR** (`cooking_asmr`, `voxel_story`) có Gemini Vision Gatekeeper | **Trụ cột 2 (kế hoạch 5C)** |
| `POST /api/projects` / `/random-healing` / `/scan-inbox` | Tạo dự án sản phẩm / Healing / quét `inbox/` | Soft-hide ở v5.0 |
| `POST /api/projects/{id}/approve` / `reject` / `run` / `DELETE` | Duyệt, từ chối, chạy lại hoặc xoá dự án | Hoạt động |
| `POST /api/projects/{id}/thumbnail/regenerate` & `GET /export-bundle` | Tạo lại CTR Thumbnail hoặc tải gói `.zip` 5 nền tảng | Hoạt động |

### 2. Tự động hóa & Hàng đợi (`routes/automation.py`)

| Method & Path | Mô tả |
| :--- | :--- |
| `GET /api/automation/admin-summary` | Tổng hợp nhanh số bài chờ duyệt, đang chạy, sản lượng ngày |
| `GET/POST/PATCH/DELETE /api/automation/rules` | Quản lý `AutomationRule` (`physics_asmr`, `healing_random`, `trend_video`, `product_queue`, `inbox_watch`) |
| `POST /api/automation/rules/{id}/run-now` | Kích hoạt chạy ngay 1 quy tắc |
| `GET /api/automation/digest` & `POST /digest/notify` | Tổng hợp Daily Digest và đẩy Telegram/Discord webhook |
| `GET/POST /api/automation/trends*` & `/product-queue*` | Săn trend & hàng đợi sản phẩm *(Soft-hide ở v5.0)* |

### 3. MCN & YouTube OAuth 2.0 (`routes/mcn.py`, `routes/youtube.py`)

| Method & Path | Mô tả |
| :--- | :--- |
| `GET /api/mcn/overview` | Journey Clock, KPI mở kiếm tiền YPP (1.000 sub / 4.000h / 10M Shorts), tình trạng 2 kênh live |
| `POST /api/mcn/seed-fleet` & `POST /localize-batch` | Seed đội hình kênh & tạo batch đa thị trường |
| `GET /api/mcn/audits` & `GET /api/mcn/publish-queue` | Nhật ký kiểm duyệt 3 lớp và hàng đợi đã lên lịch / đã đăng |
| `GET /api/youtube/status` & `GET /api/youtube/auth-url/{channel_id}` | Trạng thái `client_secrets.json` và link OAuth PKCE từng kênh |
| `GET /api/youtube/oauth-callback` | Callback nhận `code` + đọc `.pkce_channel_<id>.txt`, lưu token `data/oauth/channel_<id>.json` |
| `POST /api/youtube/sync` | Đồng bộ View, Sub, Watch-Hours từ YouTube Data & Analytics API |
| `POST /api/youtube/publish/{project_id}` | Upload `.mp4` + thumbnail lên YouTube ở chế độ `scheduled` (`publishAt` +18h) |
| `GET /api/youtube/comments`, `POST .../sync|suggest-reply|reply|ignore` | Đồng bộ bình luận, AI gợi ý & trả lời trực tiếp |

### 4. Commerce & Bảo trì (`routes/commerce.py` & `main.py`)

| Method & Path | Mô tả | Ghi chú v5.0 |
| :--- | :--- | :--- |
| `GET /r/{slug}` | Tracked 302 Affiliate/Offer redirect | Giữ hoạt động |
| `GET/POST/PATCH/DELETE /api/commerce/offers*` | Quản lý link Affiliate/Dropship & CTR | Soft-hide ở v5.0 |
| `GET /api/commerce/publishers` | Tình trạng 5 adapter MXH (`youtube`, `tiktok`, `facebook`, `instagram`, `x`) | Giữ kiểm tra |
| `GET /api/commerce/maintenance/status` & `POST /run` | Trạng thái backup SQLite (`data/backups/`) & dọn cache tạm | Hoạt động 03:30 hằng ngày |
