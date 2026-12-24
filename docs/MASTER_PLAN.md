# OrbitReel · Bản Kế Hoạch Tổng Thể v5.1 (2+1 Dual-Pillar · 30-Topic Brain · Google Flow + Vision Critic)

> **Tài liệu kế hoạch trọng tâm (`v5.1`)**  
> Mục tiêu: Biến OrbitReel thành **hệ thống sản xuất & tự tiến hóa 2+1 mỗi ngày (`2× 2D ASMR` + `1× Open AI Video/Story/Science/Quiz/Roblox`)** cho **2 kênh YouTube live (`B1` US `@noisewhite-p2b` và `B3` JP `@izkazu`)**, kết hợp **Google Flow (`gflow-cli`, 50 credits/ngày, giữ trần an toàn `45/50`)** + **Gemini Vision Gatekeeper (`>= 80/100`)** + **Foley ASMR SFX**.

- **Danh mục 30 chủ đề, lịch 10 ngày & thuật toán tự tiến hóa:** xem chi tiết tại **[docs/CONTENT_BRAIN_30_TOPICS.md](CONTENT_BRAIN_30_TOPICS.md)**.

---

## 1. Chiến lược cốt lõi v5.0

### 1.1. Tách chuyên biệt 2 kênh YouTube đang hoạt động thật (`v5.2`)
- **`B1` (`US` · `en` · `@noisewhite-p2b`)**: **Kênh AI Cinema & Giả Tưởng / Khoa học Liền Mạch (`Google Flow` `50 credits/ngày`, `1,000 credits/tháng`)** — mỗi ngày dồn trọn ngân sách `<= 50` credit cho **1 video AI liền mạch hoàn chỉnh có đầu có cuối** (`video t2v` → trích frame cuối nối chuỗi `video i2v`, `0` hình minh họa rời rạc, chỉ giữ caption sạch bên dưới, không gắn nhãn `ACT 1/2/3`, hỗ trợ cả tập dài nhiều phút khi gom credit).
- **`B3` (`JP` · `ja` · `@izkazu`)**: **Kênh 2D Physics & Material ASMR (`0` Flow credit)** — vận hành **18 chế độ mô phỏng 60 FPS** thuần túy (hạt, chất lỏng, máy ép thủy lực, đàn xylophone, cát trọng lực, đấu trường), âm thanh Hybrid MIDI + Foley.
- **Soft-hide các luồng rời rạc cũ cho Phase 6:** Đặt `active = False` cho 5 kênh chưa dùng (`#1..#3, B2, B4`), tắt lịch thừa trên kênh `#1`, tạm ẩn khỏi UI chính các tab chưa dùng — **không xoá DB**.

### 1.2. Luật kể chuyện 3 hồi bắt buộc ("Có đầu · Có diễn biến · Có bùng nổ kết thúc")
Mọi video ở cả 5 Engine Families (`25–42s`, `1080×1920`) bắt buộc có:
1. **Act 1 (0–15%):** Hook thị giác rõ câu hỏi/mục tiêu ngay giây đầu + thiết lập bản đồ/vật liệu.
2. **Act 2 (15–80%):** Leo thang tốc độ, mật độ (lên tới `1.024–2.048` vật thể), thanh tiến độ live.
3. **Act 3 (80–100%):** **Hoạt cảnh bùng nổ kết thúc / thành phẩm hoàn chỉnh** (Supernova tràn khung, nổ `10x Jackpot`, vỡ vòng cuối, kết tinh cát, lộ 100% tranh pixel, rương vàng hoặc đĩa món ăn bốc khói) + **Sub-Bass Boom & Shimmer Chime**.

---

## 2. Kiến trúc 5 Engine Families (30 Chủ đề → Hàng trăm biến thể)

1. **Family 1 — `exponential_arena` (`#01–#07`):** Nhân đôi `1 → 1.024 / 2.048` vật thể (`ball_multiply`, cổng `×2/×4`, phá 12 vòng kính, bóng phình to, siêu thanh Mach 5, đấu 4 nguyên tố, đảo trọng lực 4 hướng). Dùng **NumPy Vectorized + Spatial Hash Grid** để giữ `60 FPS`.
2. **Family 2 — `material_fluid_lab` (`#08–#14`):** Mô phỏng chất lỏng, vật liệu & thang độ mềm **`0% · 10% · 25% · 50% · 80% · 100%`** (rơi qua gai/bậc, thả 6 nguyên tố vào **Mật ong**, so sánh 6 môi trường *Nước / Dầu / Mật ong / Cát / Nitơ lỏng / Dung nham*, đua độ nhớt, phản ứng 5 nguyên tố, máy ép thủy lực 2D, 256 bóng dính vs nảy).
3. **Family 3 — `map_cascade_engine` (`#15–#20`):** Mê cung bản đồ & toán học (`plinko_maze` + Golden Mega-Ball `10x`, bảng Galton `1.024` hạt, 16 con lắc sóng pha, thác cát 8 lớp màu kết tinh, 180 domino xoắn ốc, bi nảy phím đàn Xylophone).
4. **Family 4 — `arcade_territory_2d` (`#21–#25`):** Giải trí tương tác hút bình luận (`block_breaker` phá tranh pixel bí mật, `territory_war` 4 góc lật ô, `marble_race` 6 màu qua quạt, laser chuỗi gương nổ lõi, gọt lớp cầu đa sắc).
5. **Family 5 — `ai_visual_foley_asmr` (`#26–#30`):** AI Visual + **Style Bible** cố định + **Gemini Vision Gatekeeper (`>= 80/100`)** + **Foley ASMR thật** (`Glass Fruit Cutting` pha lê, `Cozy Midnight Cooking ASMR 2D Anime`, `Voxel/Roblox Mini-Story`, `Impossible Material Slime/Jam`, `Cozy Diorama Build`). Chấm dứt hoàn toàn lỗi ghép ảnh lạc chủ đề.

---

## 3. Lịch 3 Video/Ngày · Chu kỳ Tự tiến hóa 10 Ngày & Quota YouTube

- **Nhịp đăng:** `3` video/ngày/kênh (`07:00` Slot A · `13:00` Slot B · `19:00` Slot C theo giờ VN, kèm đệm hẹn giờ `+18h` để vào đúng khung giờ vàng US/JP).
- **Lệch pha chống trùng lặp:** `B1` (US) và `B3` (JP) chạy lệch pha `+5` ngày, khác `map_variant`, `palette`, thang âm nhạc cụ (`interstellar_dorian`/`pentatonic_warm` vs `hirajoshi_jp`), và ngôn ngữ (`en` vs `ja`).
- **Tự tiến hóa sau mỗi 10 ngày (`Cycle Evolution Engine`):** Cuối ngày 10 đọc số liệu YouTube Analytics thật của 30 video → **Top 10 Evolve** (tăng lên 2048/map khó/Part 2), **Mid 10 Remix** (đổi map/màu/nhạc), **Bottom 10 Replace** (Research Brain sinh 10 ý tưởng/biến thể mới).
- **Quản trị Quota YouTube (`3×2 = 6` upload/ngày):**
  - Bỏ `thumbnails.set` cho video Shorts `9:16` để tiết kiệm `300 units/ngày`.
  - Hỗ trợ file OAuth riêng từng kênh (`data/oauth/client_secrets_channel_<id>.json`) để tách Project GCP thứ 2 cho `B3` khi chạy đủ 6 upload/ngày (tổng `20,000 units/ngày` miễn phí).

---

## 4. Lộ trình triển khai gọn theo 5 Phase (`Phase 5A → 5E`)

| Phase | Tên & Trọng tâm | Việc chính cần làm | Tiêu chí nghiệm thu (Bắt buộc) |
| :--- | :--- | :--- | :--- |
| **5A** | **Thu gọn 2 Kênh & Dọn UI** | Đặt `active=False` 5 kênh thừa, tắt rule `#3..#6`, soft-hide các tab rời rạc khỏi Sidebar/Studio/Automation. | UI sạch đúng `B1 (US)` & `B3 (JP)`; toàn bộ test cũ vẫn xanh. |
| **5B** | **Vectorized `60 FPS` Engine + Act 3 Finale + 1.024–2.048 Vật thể** | Nâng cấp `physics_asmr.py` với NumPy Vectorized + Spatial Hash + Sprite Blit; thêm Act 3 Finale cho 4 mode cũ; xây `ball_multiply` (lên 1024/2048), `pendulum_wave`, `block_breaker`; nâng cấp Boom/Shimmer audio. | Render `1024` bóng `30s 60 FPS` `<90s`; soi khung Act 1/2/3 đẹp mắt; upload thử thật 1 video lên **`B1` (`@noisewhite-p2b`)**. |
| **5C** | **Material/Fluid/Softness Lab (`0–100%`) & Arcade Maps** | Xây Engine Family 2 (`softness_ladder_0_100`, `elements_honey_drop`, `viscosity_race`, `five_elements_reactor`, `hydraulic_press_2d`) + hoàn thiện Family 3–4 (`galton_board`, `gravity_sand`, `territory_war`, `marble_race`, `domino_spiral`, `xylophone_bounce`). | Kiểm tra trực quan biến dạng mềm `0%→100%`, mật ong & phản ứng hạt; upload thật 1 video Family 2/4 lên YouTube. |
| **5D** | **Research Brain v2 + Gemini Vision Critic + Foley AI Visual (`#26–#30`)** | Tạo `app/ai/research.py` (`StyleBible` + 3 hồi) & `app/ai/vision_critic.py` (`>= 80/100`), kho Kitchen & Voxel Foley SFX, pipeline `ai_visual_story` cho **Glass Fruit Cutting**, **Cooking ASMR**, **Voxel/Roblox Story**. | Vision Critic chặn 100% ảnh lạc đề; render & upload thật 1 video **Glass Fruit** hoặc **Cooking/Voxel ASMR** hoàn chỉnh lên YouTube. |
| **5E** | **Bộ não Chu kỳ 10 Ngày (30 Chủ đề × 3 Video/Ngày) & Multi-GCP Quota** | Thêm DB models/Alembic (`topic_catalog`, `content_cycles`, `cycle_slots`), API & trang **Chu kỳ 10 ngày**, engine tự tiến hóa Evolve/Remix/Replace, bỏ `thumbnails.set` trên Shorts + hỗ trợ multi `client_secrets` theo kênh. | Tạo đủ Chu kỳ 10 ngày × 30 slot cho cả `B1` & `B3`; chạy ổn định lịch `07:00 / 13:00 / 19:00` kèm `install-autostart.ps1`. |

### 1.3. Chiến lược Dual-Pillar `2+1` trên `B1` & `B3` (`v5.1`)
- **2 Slot 2D Physics/Cascade ASMR (`07:00` & `13:00`):** 18 chế độ mô phỏng `60 FPS` (`ball_multiply`, `softness_ladder_0_100`, `elements_honey_drop`, `viscosity_race`, `five_elements_reactor`, `hydraulic_press_2d`, `galton_board`, `gravity_sand`, `domino_spiral`, `xylophone_bounce`, `territory_war`, `marble_race`, ...).
- **1 Slot Open AI Visual Story / Science / Quiz / Roblox (`19:00`):** Mở rộng chủ đề tự do qua `app/ai/research.py` (`OPEN_ARCHETYPES` + `StyleBible` 3 hồi) → tạo video/ảnh qua **Google Flow (`gflow-cli` qua Chrome CDP port `9222`, ngân sách `50 credits/ngày`, trần an toàn `45/ngày`)** / fallback ảnh AI / storyboard thủ công → kiểm duyệt chặt qua **Gemini Vision Critic (`app/ai/vision_critic.py >= 80/100`)** → trộn 3 lớp âm thanh (Edge-TTS + `assets/sfx/` Foley Pack + nhạc nền ấm).

### 1.4. Phase 5F (`v5.3`) — Pure-Code `explainer_3d` Engine & YouTube Benchmark Radar (`$0` Flow Credit)
- **Local Engine (`engines/explainer-video/`):** `132` style đồ họa thuần code (Three.js/Canvas, ưu tiên 16 style Khoa học/Không gian/Kỹ thuật 3D như `kurzgesagt-cosmos`, `exploded-3d`, `blackhole-glsl`, `branch-hardware-3d`, `algorithm-manim-canvas`, `astrum-space-odyssey`...) với `0` credit bên thứ 3 và `0` phụ thuộc ảnh stock.
- **Pipeline 4 chặng (`app/render/explainer_pipeline.py`):**
  1. **Stage A (`ExplainerBlueprint`):** Gemini viết kịch bản giữ nhịp retention 3 hồi (`0–3.5s` hook, đổi beat mỗi `4–5s`, 6 BGM hợp lệ) + gói MXH 5 nền tảng.
  2. **Stage B (`tts_align.py`):** Edge-TTS đọc giọng chuẩn ngôn ngữ (`en`/`ja`/`vi`) kèm alignment từng câu (`captions.json` / `.srt`).
  3. **Stage C (`readcheck.mjs` Auto-Repair Loop):** Gemini sinh `index.html` deterministic (`ExplainerStage`, không `Math.random()`, không text đè/tràn khung `st.safe`) → kiểm duyệt headless Chromium `readcheck.mjs` → tự sửa tối đa `3` vòng nếu phát hiện lỗi tràn khung, đè chữ hoặc khung hình tĩnh.
  4. **Stage D (`mix_master.py` + `render-video.mjs`):** Hòa âm 3 lớp (`voice.wav` + Foley SFX + BGM) → quay video headless `16:9` (`1920×1080`) hoặc `9:16` (`1080×1920`) + ảnh poster `.jpg`.
- **YouTube Benchmark Radar (`app/providers/youtube_radar.py`, `0` API quota):** Đọc RSS Atom công khai từ 17 kênh benchmark khoa học/3D (`@kurzgesagt`, `@Animagraffs`, `@ScienceClicEN`, `@3blue1brown`, `@BranchEducation`, `@astrumspace`, `@Lesics`, `@TEDEd`...) + `oEmbed` tự động bắt cặp `style_slug` khi dán link tham khảo trên Studio & Automation (`AutomationKind.EXPLAINER_3D`).

### 1.5. Phase 6 (`v6.0`) — Xưởng Hoạt Hình Tự Động (7-Stage Crew · Storybook Vault · Neo-Brutalist Chibi)
- **Sứ mệnh chính (Primary Mission — Route `/`):** `AnimationFactoryPage` biến OrbitReel thành dây chuyền **Xưởng Hoạt Hình Tự Động** với 3 bước thao tác (`① Chọn chuyện trong Sổ → ② Bấm ▶ Start → ③ Xem & Duyệt`), đặt **ASMR / Veo / Product / Healing** làm nhóm công cụ phụ trợ (`/studio`).
- **Sổ Chuyện (`storybook_entries` — `app/models/storybook.py` & `app/services/storybook.py`):** Lưu trữ backlog chủ đề đa ngôn ngữ (`vi` / `en` / `ja`) kèm 9 chuyện khởi động kiểm chứng được và radar nạp gợi ý tự động (`POST /api/storybook/discover`), hỗ trợ lịch chạy tự động `AutomationKind.STORYBOOK_FACTORY`.
- **Đội AI 7 Chặng & Cổng Gác "Lão Canh Mũi" (`app/services/animation_crew.py`):**
  1. `Storybook` → 2. `Researcher` (`ResearchDossier`) → 3. `Scriptwriter` (`AnimatedScriptDraft`) ↔ 4. **Cổng Gác "Lão Canh Mũi"** (`GatekeeperVerdict` chấm điểm `/10` + kiểm lỗi sự thật, yêu cầu `>= 8.0/10` và `0` lỗi sai sự thật; nếu trượt sẽ đóng dấu đỏ **`TRẢ VỀ`** kèm feedback để Biên Kịch viết lại tối đa 3 lần, tuyệt đối không render kịch bản chưa **`ĐẠT`**) → 5. `Animation Director` → 6. `Audio & Captions` → 7. `Readcheck QA`.
- **2 Engine Hoạt Hình Chủ Lực (`$0` API credit):**
  - **`neo_brutalist_chibi` (`app/render/neo_brutalist_chibi.py`):** Phong cách **Paper-Collage Neo-Brutalist + Chibi Mascot** (`#F3EEE3` giấy kem, viền đen dày `2.5px`, đổ bóng cứng `6px`, pill nghiêng màu pastel, con dấu đỏ kiểm chứng, mascot chibi nhấp nháy mắt & khớp miệng theo phụ đề) trên `ExplainerStage` + `readcheck.mjs` + `tts_align.py` (`9:16` / `16:9`).
  - **`explainer_3d` (`app/render/explainer_pipeline.py`):** Toàn bộ `132` style Three.js/Canvas (`kurzgesagt-cosmos`, `exploded-3d`, v.v.) cho các tập khoa học/lịch sử chuyên sâu.

### 1.6. Phase 6.5 (`v6.5`) — `sketchbook_2d` · Nghiên cứu Có Nguồn · Khóa Giọng Đọc Thật · Guardrails
- **Engine Mặc Định Mới `sketchbook_2d` (`app/render/sketchbook_2d.py`):** Sinh tranh minh họa 2D từng cảnh bằng **Google Flow Nano2 (`0` credit)** (fallback Pollinations.ai) theo **Style Bible** khóa chặt 3 preset (`colored_pencil`, `graphite_pencil`, `inked_cartoon`, tùy chọn `+Veo Hook 10cr` I2V ở cảnh mở đầu), dựng hoạt cảnh trên giấy kem `#F7F2E6` với hiệu ứng nét bút chì mở khung `0.9s`, bút chì gỗ vẽ theo mép mở, **12fps hand-drawn boiling lines**, Ken Burns, phụ đề highlight từng từ và `readcheck.mjs`.
- **Não Nghiên Cứu Có Nguồn (`app/providers/web_research.py`):** Chặng 2 (`Researcher`) truy vấn trực tiếp **Wikipedia API (`vi`/`en`/`ja`) + DuckDuckGo Instant Answer**, lưu danh sách nguồn (`ResearchSource`) vào `ResearchDossier` và bơm thẳng vào prompt của `Scriptwriter` & **Lão Canh Mũi** (`Gatekeeper`) để chặn 100% bịa đặt sự thật (ví dụ: phân biệt chính xác con don sông Trà Khúc thuộc họ hến).
- **Cổng Khóa Giọng Đọc Thật (`app/render/voice_verified.py`):** Thay `tts_align.py` bằng module Python gọi trực tiếp `edge_tts.Communicate` (thử lần lượt `WordBoundary` → `SentenceBoundary` → không boundary và fallback giọng theo `vi`/`en`/`ja`), chuyển WAV `48kHz` stereo và đo **`ffmpeg volumedetect`** bắt buộc **`mean_volume > -35.0 dB`** (ném `VoiceVerificationError` nếu rỗng/câm, tuyệt đối không sinh `anullsrc` im lặng).
- **Chuẩn Unicode Tiếng Việt & Native Audio Mix:** Chuẩn hóa `NFC` giữ nguyên 100% dấu tiếng Việt trên `topic_tag`, `brand_label`, `caption_label`, `callout_note` và phụ đề `.srt`/`captions.json` (cả ở `sketchbook_2d` lẫn `neo_brutalist_chibi`); cài đủ `scipy` để `mix_master.py` chạy hòa âm `-14 LUFS` bản địa.
- **Guardrails & Skill Vận Hành Hàng Ngày (`.agents/`):** Bổ sung rule `.agents/rules/video-quality-guardrails.md` (4 luật thép: không video câm, bắt buộc nguồn kiểm chứng, giữ dấu Unicode, không hộp chữ rỗng) và skill `.agents/skills/daily-mission/SKILL.md` cho quy trình `"thực hiện nhiệm vụ hôm nay"`.

### 1.7. Phase 6.6 (`v6.6`) — Bộ Não Cốt Truyện 5 Hồi & Thời Lượng Linh Hoạt (`Auto / 60s–600s`)
- **Adaptive Duration Brain (`plan_story_pacing` trong `app/services/animation_crew.py`):** Tự động tính thời lượng phù hợp theo độ sâu chủ đề (`science`/`history`/`technology` → `120s` `9:16` / `180s` `16:9`, `mystery`/`geography` → `95s`/`150s`, `culture` → `75s`/`120s`, hoặc tùy chỉnh `30s–600s`) kèm số cảnh mục tiêu (`5–36` cảnh, `~8s/cảnh`) và số dữ kiện nghiên cứu (`6–12` facts + ví dụ so sánh đời thường `analogies`).
- **Cốt Truyện 5 Hồi & Cầu Nối Dẫn Dắt:** Biên kịch bắt buộc viết theo cấu trúc `Hook -> Setup -> Deep Dive (nhân-quả + ví dụ) -> Twist -> Payoff` với cầu nối tự nhiên giữa các cảnh; **Lão Canh Mũi** chấm thêm `story_arc_score` và đóng dấu `TRẢ VỀ` nếu kịch bản khoa học/lịch sử bị vội vàng hoặc đọc như gạch đầu dòng rời rạc.
- **Hỗ trợ Video Dài Trên Toàn Stack:** Nâng giới hạn API `duration_s <= 600` (`routes/storybook.py`, `routes/projects.py`), gom thanh chapter đáy `sketchbook_2d` gọn về `<= 5` hồi khi có trên 6 cảnh, co giãn `render_timeout` theo thời lượng, và bổ sung chọn `Tự động (Auto) / 60s / 120s / 180s / 300s` trên `AnimationFactoryPage.tsx`.

### 1.8. Phase 7 (`v7.0`) — Turnkey Daily Mission & Multi-Tier 2D Illustration Pipeline
- **Nhiệm Vụ Hôm Nay 1 Chạm (`POST /api/storybook/daily-mission`):** `run_daily_mission` trong `app/services/storybook.py` tự kiểm tra hàng đợi `storybook_entries` theo từng kênh active (`B1` US `en`, `B3` JP `ja`), tự nạp thêm chuyện mới nếu `< 2` bài chờ, khởi tạo `ProductionProject(content_type="animation_story")` ở chế độ `duration_mode="auto"`, và đẩy thẳng vào Đội 7 Chặng — đi kèm nút **"⚡ Nhiệm vụ hôm nay"** trên `AnimationFactoryPage.tsx` và skill `.agents/skills/daily-mission/SKILL.md`.
- **Chuỗi Minh Họa 2D Đa Tầng (`sketchbook_2d.py` & `ai_image.py`):** Nâng cấp thứ tự ưu tiên: `Google Flow Nano2 (0cr)` → `Gemini Imagen (generate_gemini_image)` → `Pollinations.ai` → `Wikimedia Sketch` (có bộ lọc loại ảnh ca nhạc/sân khấu/logo và giải nghĩa từ khóa `t-rex` → `Tyrannosaurus rex dinosaur`).
- **Đồng Bộ Autopilot `B1` / `B3`:** Kích hoạt 2 rule `storybook_factory` hàng ngày trên `data/app.db` (`B1` US `16:9` `08:00`, `B3` JP `9:16` `08:30`) làm luồng sản xuất chính.

## Phase 8 (`v8.0`) — Analytics-Driven Evolution & YouTube Quota Optimizer *(Đã hoàn thành)*

- **YouTube Shorts Quota Optimizer** (`backend/app/publishers/youtube.py`): Tự động nhận diện video dọc `9:16` (`<= 65s`) để bỏ qua `thumbnails.set`, tiết kiệm `50 quota units/video`.
- **Analytics-Driven Evolution Engine** (`backend/app/services/evolution.py`):
  - `POST /api/storybook/evolve` & `GET /api/storybook/evolution-summary` (`backend/app/api/routes/storybook.py`).
  - Phân loại video đã xong theo điểm Gatekeeper & trạng thái publish: Top (`>= 8.5` → tạo Phần 2 `evolve_sequel`), Mid (`7.5–8.4` → `remix_style` đổi preset/engine), Low (`< 7.5` → `replace_topic` nạp ý tưởng mới).
  - Cron tự tiến hóa hàng tuần (Chủ nhật `09:00 Asia/Ho_Chi_Minh`) trong `backend/app/services/scheduler.py`.
- **Autostart 24/7 trên Windows**: `scripts/install-autostart.ps1` & `scripts/uninstall-autostart.ps1`.
- **Frontend UI**: Nút `🧬 Tiến hóa chu kỳ` và badge `Điểm TB` / `Đã tiến hóa` / `Tiết kiệm quota` trên `AnimationFactoryPage.tsx`.

## Phase 9 (`v9.0` — Final, chờ tài khoản/token)

- Mở rộng đăng đa nền tảng trực tiếp (**TikTok Content Posting API**, **Meta Graph API** cho Facebook Reels / Instagram Reels) trên nền adapter đã có.
- Kích hoạt gắn link **Affiliate / Dropship** thực tế cho các kênh khi đủ điều kiện bật kiếm tiền.
