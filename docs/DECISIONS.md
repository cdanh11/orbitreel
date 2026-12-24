# Quyết định kỹ thuật

Mỗi quyết định được ghi theo dạng ADR rút gọn: bối cảnh, lựa chọn, hệ quả. Mục đích là để sáu
tháng sau còn biết *tại sao* code có hình dạng như bây giờ, và biết cái giá đã trả là gì.

Ngày ghi nhận của toàn bộ quyết định dưới đây là 2026-11-19. Trạng thái "Đã áp dụng" nghĩa là
code hiện tại đang theo quyết định đó.

---

## ADR-001 — Giao diện web thay vì CLI

**Bối cảnh.** Tool cũ chạy dạng script dòng lệnh. Nhu cầu mới là quản lý nhiều kênh, xem trước
ứng viên, duyệt thành phẩm — những việc cần nhìn thấy nhiều thứ cùng lúc.

**Quyết định.** Xây ứng dụng web cục bộ: backend FastAPI, frontend React chạy ở
`http://localhost:5173`.

**Hệ quả.** Thêm một tiến trình và một bộ toolchain Node. Đổi lại: thêm trang mới rẻ, hiển thị
trạng thái job và xem trước video trực tiếp trong trình duyệt dễ hơn nhiều so với in ra console.
CLI vẫn giữ vai trò phụ qua `app/bootstrap.py` và các lệnh `uv run`.

---

## ADR-002 — Chạy hoàn toàn cục bộ, không xác thực

**Bối cảnh.** Một người dùng, một máy, dữ liệu không nhạy cảm ngoài khoá API.

**Quyết định.** uvicorn bind `127.0.0.1`, không có đăng nhập, không có phân quyền, CORS giới
hạn ở một origin duy nhất.

**Hệ quả.** Không phải viết và bảo trì auth. Cái giá: nếu ai đó đổi `API_HOST` sang `0.0.0.0`
thì toàn bộ API mở ra mạng nội bộ. Điều này được ghi rõ trong [SECURITY.md](../SECURITY.md)
thay vì phòng ngừa bằng code.

---

## ADR-003 — Chỉ mount ba thư mục media

**Bối cảnh.** Cần phát video và nhạc qua HTTP. Cách tiện nhất là mount `PROJECT_ROOT`.

**Quyết định.** Mount đúng ba thư mục `/media/out`, `/media/cache`, `/media/assets`. Không
mount thư mục gốc.

**Hệ quả.** `.env` (chứa khoá API), `data/app.db` và mã nguồn không đọc được qua HTTP. Chi phí:
muốn phục vụ thư mục mới thì phải thêm một mount, và đường dẫn URL dài hơn một bậc.

---

## ADR-004 — SQLite + Alembic, `render_as_batch=True`

**Bối cảnh.** Dữ liệu ở quy mô vài nghìn dòng, một tiến trình ghi tại một thời điểm.

**Quyết định.** SQLite một file `data/app.db`. Schema phiên bản hoá bằng Alembic, bật
`render_as_batch=True` trong `migrations/env.py`.

**Hệ quả.** Không cần server database, sao lưu là chép một file. `render_as_batch` bắt buộc vì
SQLite không sửa được nhiều loại ràng buộc tại chỗ — Alembic sẽ tạo bảng mới, copy dữ liệu, đổi
tên. Cái giá: migration trên bảng lớn sẽ chậm, và không có concurrent write thật sự.

Test dùng `Base.metadata.create_all` với SQLite in-memory thay vì chạy migration, nên **migration
lệch model sẽ không bị test phát hiện**. Bù lại `start.bat` chạy `alembic upgrade head` mỗi lần
khởi động.

---

## ADR-005 — Enum Python là `StrEnum`, cột database là `String`

**Bối cảnh.** Cần `TemplateKind`, `JobMode`, `JobStatus`, `OutputStatus` vừa an toàn kiểu trong
code vừa dễ đọc trong database.

**Quyết định.** Dùng `StrEnum` ở tầng Python, nhưng cột lưu `String(n)` chứ không dùng
`sa.Enum`. Code so sánh bằng `.value`, trường pydantic nhận `str` thường.

**Hệ quả.** Thêm giá trị enum mới không cần migration. Đọc `data/app.db` bằng công cụ ngoài
thấy chuỗi dễ hiểu. Cái giá: database không chặn được giá trị lạ — việc validate nằm ở API
(`VALID_TEMPLATES` trong `routes/channels.py`).

Chuyển từ `class X(str, Enum)` sang `StrEnum` là do ruff UP042; an toàn vì không chỗ nào dựa
vào hành vi `str` của enum ngoài `.value`.

---

## ADR-006 — Pixabay là nguồn chính, Coverr dự phòng, Pexels chỉ khi có key, không crawl

**Bối cảnh.** Tool cũ tải video bằng cách cào trang web. Ba nguồn được xem xét: Pixabay
(100 request/60 giây, có `orientation=vertical`), Coverr (50 lượt/giờ, khoá qua header
`x-api-key`), Pexels (đang tạm dừng cấp API key mới).

**Quyết định.** Pixabay là provider chính, Coverr là dự phòng khi Pixabay hết hạn mức, Pexels
là adapter chỉ hoạt động khi có key hợp lệ. **Không crawl Pexels.**

**Hệ quả.** Điều khoản sử dụng của Pexels cấm scraping và robots của họ chặn; crawl sẽ đưa
project vào vùng vi phạm ToS và dễ vỡ khi HTML đổi. Cái giá: nếu không xin được key Pexels thì
chỉ có hai nguồn, ít đa dạng hơn. Bảng `clips` có cột `provider` nên thêm nguồn mới không cần
đổi schema.

---

## ADR-007 — ffmpeg static trong `tools/`, không yêu cầu cài hệ thống

**Bối cảnh.** Render video cần ffmpeg có `libx264`, `aac` và các filter `overlay`, `subtitles`,
`loudnorm`, `sidechaincompress`, `scale`, `crop`. Bản ffmpeg hệ thống có thể thiếu filter.

**Quyết định.** `scripts/install-ffmpeg.ps1` tải bản essentials của gyan.dev về `tools/`. Hai
binary nằm trong `.gitignore`. `.env` cho phép trỏ sang binary khác qua `FFMPEG_PATH`.
`doctor` kiểm tra cả encoder lẫn filter chứ không chỉ kiểm tra file có tồn tại.

**Hệ quả.** Môi trường tái lập được, và thiếu năng lực được phát hiện ngay ở Phase 0 thay vì
giữa lúc render ở Phase 3. Cái giá: ~100 MB trên đĩa và phụ thuộc một URL bên ngoài.

---

## ADR-008 — Route đồng bộ, việc nặng chạy trong thread

**Bối cảnh.** ffmpeg là tiến trình con, provider là HTTP ra ngoài. Cả hai đều chậm.

**Quyết định.** Route FastAPI viết dạng `def` thường (đồng bộ), FastAPI tự chạy chúng trong
threadpool. Không dùng `async def` cho route có thao tác chặn.

**Hệ quả.** Code dễ đọc, test được bằng `TestClient` không cần event loop. Khi Phase 3 thêm
render, job sẽ chạy trong thread nền và ghi tiến độ vào `jobs.progress`, client poll qua
`GET /api/jobs/{id}`. Cái giá: không tận dụng được HTTP client bất đồng bộ — ở quy mô một người
dùng thì không quan trọng.

---

## ADR-009 — Không có state manager phía frontend

**Bối cảnh.** React 19, chín trang, mỗi trang tự quản lý dữ liệu của mình.

**Quyết định.** Chỉ dùng `useState` cục bộ và một client `fetch` mỏng trong `src/lib/api.ts`.
Không Redux/Zustand/React Query.

**Hệ quả.** Ít khái niệm, ít code boilerplate. Cái giá: mỗi trang tự viết lại mẫu
`loading/error/data` và không có cache dùng chung — hiện đã có `useDoctor` là hook tái sử dụng
duy nhất. Khi Phase 6 cần chia sẻ trạng thái ứng viên giữa các trang, đây là điểm phải xét lại.

---

## ADR-010 — Áp dụng hệ thiết kế unslop

**Bối cảnh.** Giao diện ban đầu theo template Vite/Tailwind, nhiều màu, nhiều hiệu ứng, không
nhất quán. Repo `unslop` được clone về `D:\Study\S1Y4\unslop` làm chuẩn.

**Quyết định.** Viết lại toàn bộ trang và component theo redline của unslop: nền graphite tối
năm bậc (`#0f0f10` → `#2a2a2c`), ba vai trò mực chữ (`#ededed`, `#a1a1a6`, `#85858b`), **một**
màu nhấn hổ phách `#e0a458`, lưới 4px, bo góc 8/12/16 theo cấp, **một** đường easing
`cubic-bezier(0.22,1,0.36,1)` ở 150ms, **hai** trọng số chữ 400/500, không gradient, không glow,
không emoji, không chữ in hoa, không nghiêng.

**Hệ quả.** Giao diện nhất quán và đọc được lâu. Cái giá: mọi thay đổi sau này phải nằm trong
ràng buộc đó; thêm màu thứ hai hay hiệu ứng thứ hai là phá hệ thống và cần lý do rõ ràng. Token
nằm trong `@theme` của `src/index.css`, component chỉ dùng token (`bg-panel`, `text-ink-mute`).

---

## ADR-011 — Font nạp cục bộ, không dùng CDN

**Bối cảnh.** Giao diện cần Be Vietnam Pro; video cũng cần font này để phủ chữ tiếng Việt.

**Quyết định.** Commit TTF trong `assets/fonts/` (SIL OFL 1.1) và chép hai trọng số
Regular/Medium sang `frontend/public/fonts/`, nạp bằng `@font-face` với `font-display: swap`.

**Hệ quả.** Tool chạy được khi không có mạng, và cùng một font dùng cho cả UI lẫn video. Cái
giá: repo nặng thêm vài trăm KB. Chỉ nạp hai trọng số vì hệ thiết kế chỉ dùng hai trọng số.

Trước đây `@theme` khai báo `--font-sans: "Be Vietnam Pro"` nhưng không có `@font-face` nào,
nên trình duyệt âm thầm rơi về `system-ui` — lỗi này đã được sửa và kiểm chứng bằng
`document.fonts.check()`.

---

## ADR-012 — `uv` cho Python, PEP 735 `[dependency-groups]` cho công cụ dev

**Bối cảnh.** Cần môi trường Python 3.12 tái lập được trên Windows, không bắt người dùng cài
Python trước.

**Quyết định.** Dùng `uv` (tự tải Python 3.12, tạo `backend/.venv`, khoá bằng `uv.lock`).
pytest và ruff nằm trong `[dependency-groups] dev` chứ không phải
`[project.optional-dependencies]`.

**Hệ quả.** `uv sync --directory backend` cài đủ cả công cụ dev trong một lệnh. Trước đó hai
package này nằm trong optional-dependencies nên `uv sync` thường bỏ qua, dẫn tới `pytest: command
not found`. Cái giá còn lại: `backend/.gitignore` vẫn đang loại trừ `uv.lock` (mặc định template
uv dành cho thư viện) — với một ứng dụng thì nên commit lock file; việc này chưa làm.

---

## ADR-013 — ruff cho cả lint và format, oxlint cho frontend

**Bối cảnh.** Cần một bộ công cụ nhanh, ít cấu hình.

**Quyết định.** Backend dùng ruff với bộ rule `E,F,I,UP,B`, `line-length = 100`, loại trừ
`migrations/`. Frontend dùng oxlint với plugin `react`, `typescript`, `oxc`, bật
`react/rules-of-hooks` ở mức error.

**Hệ quả.** Một lệnh `ruff check . --fix` thay được isort + flake8 + một phần pyupgrade;
`ruff format` thay black. oxlint chạy nhanh hơn eslint nhiều và không cần plugin resolve.
Cái giá: ít rule chuyên sâu hơn eslint; nếu cần rule phức tạp sẽ phải bổ sung.

---

## ADR-014 — Test chạy trên dữ liệu in-memory, test cần ffmpeg được skip

**Bối cảnh.** Test không được phá `data/app.db` của người dùng, và phải chạy được trên máy
chưa cài ffmpeg.

**Quyết định.** Backend: SQLite `:memory:` với `StaticPool`, bật `PRAGMA foreign_keys=ON` qua
listener `connect`, override `get_session`. Test cần binary thật gắn
`pytest.mark.skipif(not ...resolve_ffmpeg().exists())`. Frontend: vitest + jsdom +
Testing Library, stub `fetch` bằng `vi.stubGlobal`.

**Hệ quả.** 55 test backend chạy trong ~4 giây và không để lại dấu vết. Cái giá: hành vi
khoá ngoại và `ON DELETE` của SQLite thật chỉ được mô phỏng; và test không phủ migration.

---

## ADR-015 — `start.bat` migrate và seed trước khi khởi động uvicorn

**Bối cảnh.** Người dùng mở tool bằng một cú nhấp; không ai nhớ chạy `alembic upgrade head`.

**Quyết định.** Cửa sổ backend chạy `python -m app.bootstrap` (migrate + seed nếu trống) rồi mới
đến uvicorn. Cả hai bước idempotent.

**Hệ quả.** Lần đầu có ngay ba kênh và 18 caption để nhìn thấy giao diện hoạt động; các lần sau
bootstrap chỉ in "kênh được seed: 0". Cái giá: mỗi lần khởi động tốn thêm khoảng một giây, và
lỗi migration sẽ chặn backend khởi động (đây là chủ ý — thà thấy lỗi ngay).

---

## ADR-016 — Mood nhạc lấy từ tên thư mục

**Bối cảnh.** Kênh cần chọn nhạc theo tâm trạng (`calm`, `lofi`, `upbeat`). Phân tích audio để
suy ra mood là việc lớn và không đáng tin.

**Quyết định.** `POST /api/music/scan` gán `mood` bằng tên thư mục con chứa file; file nằm ngay
trong `assets/music/` nhận `calm`.

**Hệ quả.** Không cần model hay thư viện phân tích audio; bạn kiểm soát hoàn toàn việc phân
loại. Cái giá: phải tự sắp xếp thư mục, và một file chỉ có một mood. `bpm` để trống vì chưa có
code nào điền.

---

## ADR-017 — `outputs` copy nội dung caption thay vì chỉ tham chiếu

**Bối cảnh.** Video đã xuất cần đi kèm đúng caption và hashtag đã dùng. Caption gốc có thể bị
sửa hoặc xoá sau đó.

**Quyết định.** `outputs` có cả `caption_id` (FK, `ON DELETE SET NULL`) **và** hai cột copy
`caption_text`, `hashtags`.

**Hệ quả.** Bài đăng luôn tái lập được nội dung, kể cả khi caption gốc đã đổi. Cái giá: dữ liệu
trùng lặp; sửa caption không cập nhật các output cũ (đây là hành vi mong muốn).

---

## ADR-018 — Chuỗi tiếng Việt, định danh tiếng Anh

**Bối cảnh.** Bạn đọc và dùng tool bằng tiếng Việt; code cần nhất quán với hệ sinh thái.

**Quyết định.** Toàn bộ chuỗi hiển thị cho người dùng, thông điệp lỗi, tài liệu viết bằng tiếng
Việt. Tên biến, hàm, file, cột database, commit message giữ tiếng Anh. Comment trong code viết
bằng tiếng Việt, chỉ khi cần giải thích lý do.

**Hệ quả.** `detail` trong lỗi HTTP là tiếng Việt (`"Không tìm thấy kênh"`), trong khi lỗi
pydantic tự sinh vẫn là tiếng Anh (`"Input should be greater than or equal to 5"`). Chấp nhận
sự pha trộn này vì viết lại validator message cho mọi trường là chi phí không tương xứng.

---

## ADR-019 — Thu gọn về 2 kênh YouTube sống (`US` + `JP`), soft-hide module rời rạc (`v5.0`)

**Bối cảnh.** Giai đoạn v4 mở rộng quá nhanh sang 7 kênh, Product Affiliate, Inbox Watch, Dropship Offers và nhiều nguồn RSS khiến chất lượng từng video bị loãng.

**Quyết định.** Từ kế hoạch `v5.0` ([MASTER_PLAN.md](MASTER_PLAN.md)), chỉ giữ hoạt động **2 kênh YouTube thật đã nối OAuth (`B1` US `@noisewhite-p2b` và `B3` JP `@izkazu`)**. Tạm ẩn ở UI và tắt lịch chạy các kênh/luồng rời rạc (soft-hide `active = False`, **không** xoá bảng DB).

**Hệ quả.** Tập trung toàn bộ công sức vào chất lượng giữ chân người xem. Khi 2 kênh ổn định retention sau 14 ngày (Phase 6), bật lại Affiliate/Dropship và các kênh tiếp theo mà không phải viết lại schema.

---

## ADR-020 — Luật kể chuyện 3 hồi bắt buộc (Hook → Leo thang → Act 3 Bùng nổ kết thúc)

**Bối cảnh.** Video thử nghiệm đầu (`#12`, `plinko_maze` 30s) chạy mượt nhưng kết thúc bình thường khi hết giờ, thiếu khoảnh khắc cao trào thỏa mãn ở 5 giây cuối.

**Quyết định.** Mọi video ở cả 2 trụ cột đều phải có **Act 1 (Hook 0–15%)**, **Act 2 (Leo thang rõ tiến độ 15–80%)**, và **Act 3 (Hoạt cảnh bùng nổ kết thúc / thành phẩm hoàn chỉnh 80–100%)**.

**Hệ quả.** Tạo lý do rõ ràng để người xem ở lại hết video (tăng average percentage viewed & replay rate).

---

## ADR-021 — Trụ cột 1: 2D Procedural ASMR `60 FPS` (9 cơ chế) pipe thẳng vào FFmpeg

**Bối cảnh.** Ghép ảnh stock + chữ 3 dòng dễ trùng lặp, khó giữ chân và tốn quota tìm media.

**Quyết định.** Tự dựng engine mô phỏng vật lý 2D (`app/render/physics_asmr.py`) bằng NumPy + Pillow, tổng hợp âm thanh nhạc cụ stereo 48kHz khớp từng va chạm, vẽ nội bộ (2/3 target size khi >1280px) + ghép bloom bằng `ImageChops.add`, pipe raw `rgb24` vào FFmpeg upscale `Lanczos` (`-preset veryfast -crf 19`). Mở rộng lên 9 cơ chế đa dạng (thêm `ball_multiply`, `pendulum_wave`, `block_breaker`, `territory_war`, `gravity_sand`).

**Hệ quả.** Nội dung nguyên bản 100%, chi phí API \$0, tốc độ render `30s 60 FPS` đạt ~`77s` trên CPU thay vì >300s.

---

## ADR-022 — Trụ cột 2: Research Brain v2 + Gemini Vision Gatekeeper thay tìm stock mù

**Bối cảnh.** Tìm stock theo từ khóa đơn thuần gây lỗi nghiêm trọng (ví dụ video thiên nhiên dính ảnh bản đồ dự báo thời tiết từ Wikimedia).

**Quyết định.** Dựng lớp **Research & Style Bible** (`app/ai/research.py`) cho Cooking ASMR & Voxel/Roblox Story, bắt buộc mọi ảnh đầu vào đi qua **Gemini Vision Gatekeeper** (`app/ai/vision_critic.py`, ngưỡng `>= 80/100`) và kết hợp **Foley ASMR SFX** (`chop`, `sizzle`, `pop`, `level_up`...) thay cho giọng đọc dàn trải.

**Hệ quả.** Loại bỏ hoàn toàn ảnh lạc đề/rác AI; nhất quán phong cách giữa mọi phân cảnh trong cùng 1 video.

---

## ADR-023 — YouTube OAuth 2.0 PKCE + Đệm hẹn giờ `18h` + Refresh Scene trước QA

**Bối cảnh.** `google-auth-oauthlib 1.5` mặc định bật PKCE, còn `SessionLocal` đặt `expire_on_commit=False` khiến quan hệ `project.scenes` vừa thêm có thể bị rỗng trong bộ nhớ nếu không refresh.

**Quyết định.** Lưu `code_verifier` PKCE theo kênh trong `data/oauth/.pkce_channel_<id>.txt` và dọn sau `exchange_code`; đặt `OAUTHLIB_RELAX_TOKEN_SCOPE=1`; bắt buộc gọi `session.refresh(project, ["scenes"])` trước khi chấm `run_video_qa`; mọi video tự duyệt đều lên lịch công chiếu sau tối thiểu `18 giờ` (`SCHEDULED_BUFFER_HOURS`).

**Hệ quả.** Kết nối nhiều Brand/Gmail ổn định không mất token, QA luôn chấm đủ `100/100`, và Admin luôn có cửa sổ kiểm duyệt trước khi video public.

---

## ADR-024 — Bộ não 30 Chủ đề · Chu kỳ Tự tiến hóa 10 Ngày · Vectorized 2.048 Vật thể & Multi-GCP Quota

**Bối cảnh.** Chạy lặp lại 4 kiểu thả bóng đơn giản dễ gây nhàm chán; đồng thời kế hoạch `3` video/ngày × `2` kênh (`= 6` upload/ngày) sẽ chạm sát trần quota miễn phí `10,000 units/ngày` của 1 Google Cloud Project (`6 × 1,600 = 9,600` chưa tính `thumbnails.set`), còn vòng lặp va chạm Python thuần sẽ chậm khi tăng lên `1.024–2.048` bóng.

**Quyết định.**
1. Xây danh mục **30 chủ đề đa dạng thuộc 5 Engine Families** ([CONTENT_BRAIN_30_TOPICS.md](CONTENT_BRAIN_30_TOPICS.md)), chạy theo **Chu kỳ 10 ngày × 3 video/ngày/kênh** (lệch pha +5 ngày giữa US và JP) với cơ chế tự động **Top 10 Evolve / Mid 10 Remix / Bottom 10 Replace** dựa trên YouTube Analytics.
2. Vector hóa vật lý + Spatial Hash Grid bằng NumPy + Sprite Blit để chạy mượt **1.024–2.048 vật thể ở 60 FPS**.
3. Tắt `thumbnails.set` trên YouTube Shorts `9:16` (tiết kiệm `300 units/ngày`) và hỗ trợ cấu hình `client_secrets_channel_<id>.json` riêng theo kênh để phân tải `10,000 units/ngày/kênh` hoàn toàn miễn phí.

**Hệ quả.** Mỗi ngày 3 video mang 3 hương vị khác nhau, sau mỗi 10 ngày tự loại chủ đề yếu và nâng cấp chủ đề thắng mà không chạm trần quota hay quá tải CPU.

---

## Những quyết định còn để ngỏ

| Vấn đề | Ghi chú |
| --- | --- |
| Commit `uv.lock` hay không | Đang bị `backend/.gitignore` loại trừ; khuyến nghị là commit vì đây là ứng dụng |
| Xin YouTube API Compliance Audit | Project OAuth chưa Audit có thể giữ video ở `Private` khi publish API; cân nhắc nộp đơn miễn phí ở Phase 5D nếu video không tự chuyển sang `Public` khi tới giờ `publishAt` |
| Bật `strict` cho TypeScript | `tsconfig.app.json` đang bật chặt unused/syntax; kiểm tra lại trước khi mở rộng Phase 6 |
| Mở rộng TikTok / Facebook / IG / X live | Hiện hỗ trợ export gói `.zip` + adapter chuẩn bị; kết nối OAuth chính thức dời sang Phase 6 |

Khi chốt bất kỳ mục nào, thêm một ADR mới ở trên và gạch mục đó khỏi bảng này.
