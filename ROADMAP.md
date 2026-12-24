# Lộ trình phát triển OrbitReel

Nguyên tắc xuyên suốt của đồ án: **mỗi phase kết thúc bằng sản phẩm chạy được và đã kiểm chứng thực tế**, tập trung giữ chân người xem trước khi mở rộng quy mô.

- **Kế hoạch tổng thể v5.0:** [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md)
- **Bộ não 30 Chủ đề & Chu kỳ Tự tiến hóa 10 Ngày:** [docs/CONTENT_BRAIN_30_TOPICS.md](docs/CONTENT_BRAIN_30_TOPICS.md)

---

## Tổng quan các giai đoạn

| Giai đoạn | Trọng tâm | Trạng thái | Kết quả đã / sẽ kiểm chứng |
| :--- | :--- | :--- | :--- |
| **Phase 0–1** | Hạ tầng lõi & Studio v1 | ✅ Xong | `setup.bat`/`start.bat`, SQLite + Alembic, FFmpeg wrapper, Doctor, Seed |
| **Phase 2** | Tự động hóa & UI Obsidian Pro | ✅ Xong | `AutomationRule`, Trends, Digest webhook, `ReviewWorkbench` (J/K/A/R/C) |
| **Phase 3** | OrbitReel MCN & YouTube OAuth 2.0 | ✅ Xong | YouTube OAuth PKCE kết nối thật 2 kênh **`B1` US** (`@noisewhite-p2b`) và **`B3` JP** (`@izkazu`) |
| **Phase 4** | Thumbnail CTR, 5-Platform, Bảo trì & 2D ASMR v1 | ✅ Xong | Archive Google Drive 7 ngày, Auto-Backup DB, engine `physics_asmr.py` v1 (4 mode `60 FPS`) & upload thật `B1` (`2F0vvodeQXI`) + `B3` (`HcP-QvawkWQ`) |
| **Phase 5** | **v5.0 Content Brain (2 Kênh · 30 Chủ đề · 10 Ngày · 3 Video/Ngày)** | 🟡 Đang lập kế hoạch | 5 Engine Families (`1024–2048` bóng, Softness `0–100%`, Chất lỏng/Nguyên tố, Arcade, Glass Fruit / Cooking / Voxel + Vision Critic), chu kỳ tự tiến hóa 10 ngày |
| **Phase 6** | Mở rộng đa kênh & Thương mại hóa *(sau Phase 5E)* | ⏳ Chờ đo retention | Bật lại `B2`/`B4`, Affiliate/Shopee/Amazon, Dropship CTA, TikTok/FB/IG/X |

---

## Chi tiết Phase 5 (`v5.0` — 5 bước dứt điểm)

### Phase 5A — Thu gọn về 2 kênh (`US` `B1` & `JP` `B3`) & Dọn UI
- Soft-hide (`active=False`) 5 kênh chưa dùng (`#1..#3, B2, B4`), tắt quy tắc thừa trên kênh `#1`.
- Ẩn tạm các luồng dàn trải trên UI chính (Product Affiliate, Inbox Watch, Commerce Offers, Trends Stock, Slideshow 3 dòng).

### Phase 5B — Vectorized `60 FPS` Engine + Act 3 Finale + 1.024–2.048 Vật thể
- Vector hóa vật lý + Spatial Hash Grid + Sprite Blit trong `physics_asmr.py` để render `1.024–2.048` bóng ở `60 FPS` (`<90s/video`).
- Bổ sung **hoạt cảnh bùng nổ kết thúc (Act 3)** cho 4 mode cũ (`plinko_maze`, `ring_escape`, `growing_ball`, `ball_duel`) + **Sub-Bass Boom & Shimmer Chime**.
- Xây thêm `ball_multiply` (`1 → 1024 / 2048`), `pendulum_wave`, `block_breaker`.

### Phase 5C — Material / Fluid / Softness Lab (`0%–100%`) & Arcade Maps
- Xây các engine thuộc Family 2–4: **Thang độ mềm `0% · 10% · 25% · 50% · 80% · 100%`**, **Thả 6 nguyên tố vào Mật ong / Nước / Cát / Nitơ lỏng / Dung nham**, **Máy ép thủy lực 2D**, **Bảng Galton 1024 hạt**, **Thác cát 8 lớp màu**, **Territory War 4 góc**, **Marble Race 6 màu**.

### Phase 5D — Research Brain v2 + Gemini Vision Gatekeeper + AI Visual (`#26–#30`)
- Xây dựng `app/ai/research.py` (Style Bible bất biến + 3 hồi) và `app/ai/vision_critic.py` (`>= 80/100`), chặn 100% ảnh lạc đề.
- Mở rộng `sfx.py` + `assets/sfx/` với Kitchen & Voxel Foley thật.
- Triển khai **Glass Fruit Cutting**, **Cozy Midnight Cooking ASMR (2D Anime)**, **Voxel/Roblox 3-Act Mini-Story**, **Impossible Material Slime/Jam**, **Diorama Room Build**.

### Phase 5E — Bộ não Lịch 10 Ngày (30 Chủ đề × 3 Video/Ngày) & Multi-GCP Quota
- Thêm bảng `topic_catalog`, `content_cycles`, `cycle_slots` + thuật toán cuối ngày 10 tự động **Top 10 Evolve / Mid 10 Remix / Bottom 10 Replace** từ YouTube Analytics.
- Hỗ trợ 3 slot/ngày (`07:00`, `13:00`, `19:00`) lệch pha +5 ngày giữa `B1` (`US`) và `B3` (`JP`).
- Tối ưu quota YouTube API (`6 upload/ngày`): bỏ `thumbnails.set` trên Shorts `9:16` và hỗ trợ `client_secrets_channel_<id>.json` tách riêng GCP Project nếu cần (`20,000 units/ngày`).
