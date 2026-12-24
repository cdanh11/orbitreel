# Mô hình dữ liệu

Database là SQLite một file tại `data/app.db` (`SessionLocal` dùng `expire_on_commit=False`). Schema khai báo bằng SQLAlchemy 2.0 trong `backend/app/models/`, phiên bản hoá bằng Alembic trong `backend/migrations/`.

## Tổng quan 20 bảng hiện có

| Nhóm | Bảng trong `data/app.db` | Vai trò & Trạng thái v5.0 |
| :--- | :--- | :--- |
| Lõi kênh & Media | `channels`, `captions`, `music`, `clips` | Đang hoạt động (`v5.0` tập trung 2 kênh `B1` US & `B3` JP) |
| Legacy Batch | `jobs`, `outputs`, `schedules`, `schedule_logs` | `outputs` dùng chung cho mọi thành phẩm + tracking Drive `archived_at` |
| Studio v2+ | `projects` (`ProductionProject`), `project_scenes` (`ProjectScene`) | **Cốt lõi `v5.0`**: quản lý dự án, `qa_report`, `social_package`, phân cảnh |
| Tự động hoá | `automation_rules`, `trend_topics`, `product_queue`, `daily_digests` | `automation_rules` chạy `physics_asmr` / `ai_visual_story`; `trends` & `product_queue` soft-hide ở v5.0 |
| MCN & YouTube | `publish_records`, `channel_metric_snapshots`, `channel_comments`, `editorial_audits` | **Cốt lõi `v5.0`**: lưu video đã hẹn giờ/đăng, analytics, bình luận, kiểm duyệt 3 lớp |
| Commerce *(Phase 4)* | `monetization_offers`, `offer_click_logs` | Soft-hide ở v5.0, mở lại ở Phase 6 |

## Sơ đồ quan hệ

```
channels 1 ──────── * captions
   │  slug unique        channel_id FK -> channels.id ON DELETE CASCADE
   │
   ├ 1 ──── * clips
   │           unique (provider, source_id)
   │
   ├ 1 ──── * jobs
   │           channel_id FK -> channels.id ON DELETE CASCADE
   │           │
   │           └ 1 ──── * outputs   job_id FK -> jobs.id ON DELETE SET NULL
   │
   └ 1 ──── 0..1 schedules
                channel_id FK -> channels.id ON DELETE CASCADE, unique

music      bảng độc lập, không có khoá ngoại
outputs    FK tới channels (CASCADE), captions (SET NULL), music (SET NULL), jobs (SET NULL)
```

Bảy bảng: `channels`, `captions`, `music`, `clips`, `jobs`, `outputs`, `schedules`. Tất cả đều
được API, worker render hoặc scheduler ghi dữ liệu.

## Quy ước chung

Hai mixin trong `app/models/base.py` được mọi bảng dùng:

```python
class IdMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
```

Vì vậy bảng nào cũng có `id`, `created_at`, `updated_at` và chúng không được liệt kê lại ở
dưới.

Các quy ước khác:

- **Enum lưu dạng chuỗi.** `TemplateKind`, `JobMode`, `JobStatus`, `OutputStatus` là `StrEnum`
  trong Python nhưng cột là `String(n)`. Lý do: thêm giá trị mới không cần migration, và đọc
  database bằng công cụ ngoài vẫn hiểu được. Code luôn so sánh bằng `.value`.
- **Mảng lưu dạng JSON.** `hashtags` là `JSON`, mặc định `list`. SQLite lưu chuỗi JSON.
- **Mặc định ở hai tầng.** `default=` phía Python cho giá trị khi tạo mới qua ORM,
  `server_default` chỉ dùng cho `created_at`/`updated_at`.
- **Khoá ngoại có hành vi xoá rõ ràng**, không để mặc định `NO ACTION`.
- **Không có index phụ** ngoài các unique constraint. Với vài nghìn dòng thì không cần; thêm
  index khi có query thật sự chậm.

## `channels`

Một kênh là một cấu hình sản xuất hoàn chỉnh: nội dung, hình ảnh, âm thanh, kỹ thuật.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `name` | String(120) | không | — | Tên hiển thị |
| `slug` | String(120) | không | — | **unique**, sinh từ `name`, không sửa được qua API |
| `description` | String(500) | không | `""` | |
| `template` | String(40) | không | `"title_card"` | một trong `TemplateKind` |
| `voice_enabled` | Boolean | không | `false` | bật giọng đọc (Phase 5) |
| `voice` | String(80) | có | `null` | mã giọng edge-tts, ví dụ `vi-VN-HoaiMyNeural` |
| `music_mood` | String(60) | có | `null` | khớp với tên thư mục con trong `assets/music/` |
| `source_query` | String(200) | không | `""` | từ khoá tìm clip, viết bằng tiếng Anh |
| `duration_s` | Integer | không | `30` | API ràng buộc 5–180 |
| `width` | Integer | không | `1080` | |
| `height` | Integer | không | `1920` | |
| `fps` | Integer | không | `30` | API ràng buộc 15–60 |
| `accent_color` | String(9) | không | `"#3fb950"` | hex, đủ chỗ cho `#RRGGBBAA` |
| `font_name` | String(80) | không | `"BeVietnamPro-SemiBold"` | tên file font trong `assets/fonts/`, không kèm đuôi |
| `watermark` | Boolean | không | `false` | |
| `active` | Boolean | không | `true` | kênh tắt sẽ không được lịch chạy chọn |

Ràng buộc: `UNIQUE (slug)`.

Relationship: `captions` với `cascade="all, delete-orphan"` và `passive_deletes=True`, để cả ORM
lẫn database cùng lo việc xoá con.

Ba template khả dụng và nhãn hiển thị nằm trong `TEMPLATE_LABELS`:

| `template` | Nhãn |
| --- | --- |
| `title_card` | Title card + caption tĩnh |
| `karaoke` | Phụ đề karaoke từng từ |
| `minimal_hook` | Hook ngắn tối giản |

## `captions`

Một caption là một ý tưởng nội dung gắn với đúng một kênh.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `channel_id` | Integer FK | không | — | `-> channels.id`, `ON DELETE CASCADE` |
| `hook` | String(200) | không | `""` | dòng chữ mở đầu video |
| `text` | String(1000) | không | — | nội dung chính, bắt buộc |
| `hashtags` | JSON | không | `[]` | mảng chuỗi, giữ nguyên dấu `#` |
| `active` | Boolean | không | `true` | caption tắt sẽ không được chọn ngẫu nhiên |
| `used_count` | Integer | không | `0` | tăng mỗi lần được dùng để render |
| `last_used_at` | DateTime | có | `null` | |

`used_count` và `last_used_at` chỉ do pipeline render cập nhật, API không cho client ghi.

## `music`

Danh mục nhạc nền, đồng bộ từ `assets/music/` bằng `POST /api/music/scan`.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `path` | String(500) | không | — | **unique**, đường dẫn tuyệt đối trên đĩa |
| `title` | String(200) | không | — | tên file không kèm đuôi |
| `mood` | String(60) | không | `"calm"` | tên thư mục con chứa file |
| `bpm` | Float | có | `null` | chưa có code nào điền |
| `duration_s` | Float | không | `0.0` | mutagen, fallback ffprobe |
| `license` | String(120) | không | `"royalty-free"` | nhãn tự quản lý, không phải xác nhận pháp lý |
| `used_count` | Integer | không | `0` | |
| `last_used_at` | DateTime | có | `null` | |

`path` unique là cơ chế chống trùng khi scan. Scan so khớp theo `Path.resolve()` để đường dẫn
tương đối/tuyệt đối hoặc khác biệt chữ hoa không tạo bản ghi đôi.

## `clips`

Kho clip đã tải hoặc clip local, một dòng cho mỗi video nguồn.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `provider` | String(40) | không | — | `pixabay` / `coverr` / `pexels` / `local` |
| `source_id` | String(80) | không | — | id của video phía provider |
| `page_url` | String(500) | không | `""` | trang nguồn, để tra giấy phép |
| `file_url` | String(500) | không | `""` | link tải trực tiếp |
| `path` | String(500) | có | `null` | đường dẫn trong `cache/clips/`, null khi chưa tải |
| `query` | String(200) | không | `""` | từ khoá đã dùng để tìm ra clip |
| `orientation` | String(20) | không | `"portrait"` | |
| `duration_s` | Float | không | `0.0` | |
| `width`, `height` | Integer | không | `0` | |
| `downloaded_at` | DateTime | có | `null` | |
| `used_count` | Integer | không | `0` | |
| `last_used_at` | DateTime | có | `null` | |

Ràng buộc: `UNIQUE (provider, source_id)` tên `uq_clip_provider_source`. Đây là chốt chống tải
lại cùng một video hai lần, kể cả khi tìm bằng từ khoá khác nhau.

## `jobs`

Một lần yêu cầu sản xuất.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `channel_id` | Integer FK | không | — | `-> channels.id`, `ON DELETE CASCADE` |
| `mode` | String(20) | không | `"auto"` | `auto` / `manual` / `own_video` |
| `status` | String(20) | không | `"queued"` | `queued` / `running` / `done` / `failed` |
| `progress` | Integer | không | `0` | phần trăm 0–100 |
| `error` | Text | có | `null` | thông điệp lỗi khi `failed` |
| `requested_count` | Integer | không | `1` | số ứng viên muốn tạo |
| `started_at` | DateTime | có | `null` | |
| `finished_at` | DateTime | có | `null` | |

Xoá kênh sẽ xoá job của kênh đó.

## `outputs`

Một file video thành phẩm hoặc ứng viên.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `job_id` | Integer FK | có | `null` | `-> jobs.id`, `ON DELETE SET NULL` |
| `channel_id` | Integer FK | không | — | `-> channels.id`, `ON DELETE CASCADE` |
| `caption_id` | Integer FK | có | `null` | `-> captions.id`, `ON DELETE SET NULL` |
| `music_id` | Integer FK | có | `null` | `-> music.id`, `ON DELETE SET NULL` |
| `candidate_index` | Integer | không | `0` | thứ tự ứng viên trong cùng một job |
| `path` | String(500) | không | — | đường dẫn file trong `out/` |
| `thumbnail_path` | String(500) | có | `null` | |
| `caption_text` | String(1000) | không | `""` | bản copy tại thời điểm render |
| `hashtags` | JSON | không | `[]` | bản copy tại thời điểm render |
| `duration_s` | Float | không | `0.0` | |
| `status` | String(20) | không | `"draft"` | `draft` / `picked` / `published` |
| `published_at` | DateTime | có | `null` | |

Hai điểm thiết kế đáng chú ý:

- `caption_text` và `hashtags` được **copy** chứ không chỉ trỏ qua `caption_id`. Caption có thể
  bị sửa hoặc xoá sau khi video đã xuất, nhưng bài đăng cần đúng nội dung đã dùng.
- `job_id`, `caption_id`, `music_id` đều `SET NULL`: xoá một job hay một bản nhạc không được
  làm mất video đã tạo ra.

## `schedules`

Lịch chạy tự động, mỗi kênh tối đa một dòng.

| Cột | Kiểu | Null | Mặc định | Ghi chú |
| --- | --- | --- | --- | --- |
| `channel_id` | Integer FK | không | — | `-> channels.id`, `ON DELETE CASCADE`, **unique** |
| `cron` | String(60) | không | `"0 6 * * *"` | biểu thức cron 5 trường |
| `enabled` | Boolean | không | `false` | mặc định tắt, phải chủ động bật |
| `requested_count` | Integer | không | `1` | số ứng viên tạo mỗi lần chạy |
| `last_run_at` | DateTime | có | `null` | |
| `next_run_at` | DateTime | có | `null` | apscheduler tính và ghi |

Unique trên `channel_id` khiến bảng này thực chất là phần mở rộng 1-1 của `channels`, tách
riêng để kênh không phải mang cột lịch khi chưa cần.

## Hành vi xoá

| Xoá | Hệ quả |
| --- | --- |
| Một kênh | Caption của kênh bị xoá. Job của kênh bị xoá. Output của kênh bị xoá. Schedule của kênh bị xoá. |
| Một caption | Output tham chiếu tới nó giữ nguyên, `caption_id` thành `null` (nội dung đã copy vẫn còn). |
| Một bản nhạc | Dòng trong `music` mất; file trên đĩa **không** bị xoá; output tham chiếu đặt `music_id = null`. |
| Một job | Output của job giữ nguyên, `job_id` thành `null`. |
| Một clip | Xoá dòng `clips` và file trong `cache/clips/` nếu là clip đã tải. |

Mọi khoá ngoại trong schema đều khai báo `ondelete` tường minh. Nếu bỏ trống, SQLite (khi đã bật
`PRAGMA foreign_keys=ON`) áp dụng `NO ACTION` và sẽ báo lỗi ràng buộc lúc xoá dòng cha — lỗi chỉ
lộ ra khi chạy thật, không lộ ra lúc migrate.

## Dữ liệu seed

`app/services/seed.py` chạy khi bảng `channels` trống, tạo ba kênh và 18 caption. Sau đó
`seed_local_media()` quét `cache/clips/` và `assets/music/`, thêm `Clip`/`Music` local nếu chưa
có. Bước này idempotent theo đường dẫn đã resolve.

Ba kênh mẫu:

| `slug` | `template` | `voice_enabled` | `music_mood` | `source_query` | Caption |
| --- | --- | --- | --- | --- | --- |
| `thien-nhien-chill` | `minimal_hook` | `false` | `calm` | `nature forest sunrise` | 6 |
| `nhac-va-loi` | `karaoke` | `false` | `lofi` | `abstract waves night city` | 6 |
| `review-nhanh` | `title_card` | `true` (`vi-VN-HoaiMyNeural`) | `upbeat` | `workspace desk city` | 6 |

Slug trong seed được **đặt tay** chứ không qua `slugify()`, nên kênh `Nhạc & lời` có slug
`nhac-va-loi` trong khi API tạo kênh từ cùng tên đó sẽ sinh `nhac-loi`.

Seed là dữ liệu thật để bạn sửa dần, không phải placeholder. Hàm `seed_if_empty` trả số kênh đã
tạo và **không** biến đổi hằng `SEED` ở cấp module, nên gọi bao nhiêu lần cũng an toàn.

## Migration

Alembic cấu hình trong `backend/alembic.ini` và `backend/migrations/env.py`, với
`render_as_batch=True` vì SQLite không sửa được nhiều loại ràng buộc tại chỗ.

| Lệnh | Ý nghĩa |
| --- | --- |
| `uv run --directory backend alembic current` | Xem revision hiện tại của database |
| `uv run --directory backend alembic history` | Liệt kê các revision |
| `uv run --directory backend alembic upgrade head` | Áp dụng mọi migration còn thiếu |
| `uv run --directory backend alembic downgrade -1` | Lùi một bậc |
| `uv run --directory backend alembic revision --autogenerate -m "mô tả"` | Sinh migration mới từ thay đổi của model |
| `uv run --directory backend python -m app.bootstrap` | Upgrade head rồi seed |

Danh sách các revision Alembic (đều áp dụng với `render_as_batch=True`):

| Revision | Mô tả |
| --- | --- |
| `eb158a030390` | `initial_schema` — 7 bảng lõi ban đầu |
| `10e69fd113d3` | Thêm `schedule_logs` |
| `9ea78d8c674e` | Thêm `retry_count`, `max_retries` cho `jobs` |
| `b7c2a1d4e5f6` | Thêm `requested_count` cho `schedules` |
| `e625684e19b4` | Thêm `selected_clip_ids`, `own_video_path` |
| `c8d3e2f6a901` | Thêm `source_clip_ids` cho `outputs` |
| `c645a389ecb9` | Thêm `projects`, `project_scenes` & cột archival Google Drive trên `outputs` |
| `5e62ff11cbad` | Thêm `automation_rules`, `trend_topics`, `product_queue`, `daily_digests` |
| `53ceb8e89c9e` | Mở rộng `channels` (MCN `US`/`JP`/`VN`) & thêm `publish_records`, `channel_metric_snapshots`, `channel_comments`, `editorial_audits` |
| `02b92ddd51ca` | Thêm `monetization_offers`, `offer_click_logs` (**head hiện tại**) |

`app/bootstrap.py` ghi đè `script_location` bằng đường dẫn tuyệt đối dựng từ
`paths.BACKEND_DIR`, nên lệnh chạy được từ bất kỳ thư mục làm việc nào.

Migration do Alembic tự sinh nằm trong `extend-exclude` của ruff — không format lại.

## Kiểm tra schema thật

Chạy từ thư mục `backend/`:

```bash
.venv/Scripts/python.exe -c "import sqlite3;c=sqlite3.connect('../data/app.db');print(*[r[0] for r in c.execute('select name from sqlite_master where type=\"table\"')],sep='\n')"
```

Kết quả hiện tại gồm `alembic_version` cùng 20 bảng (`channels`, `captions`, `clips`, `music`, `jobs`, `outputs`, `schedules`, `schedule_logs`, `projects`, `project_scenes`, `automation_rules`, `trend_topics`, `product_queue`, `daily_digests`, `publish_records`, `channel_metric_snapshots`, `channel_comments`, `editorial_audits`, `monetization_offers`, `offer_click_logs`).

Lưu ý khi viết query/worker mới: vì `SessionLocal` bật `expire_on_commit=False`, sau khi chèn/xoá bản ghi con (`ProjectScene`) cần gọi `session.refresh(project, ["scenes"])` trước khi chạy `run_video_qa`.
