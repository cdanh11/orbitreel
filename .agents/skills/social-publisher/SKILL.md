---
name: social-publisher
description: >-
  Deterministic Browser Agent playbook for publishing and scheduling staged
  multi-platform video manifests (Facebook Reels, Instagram Reels, Facebook
  Video Blog, and X) via Meta Business Suite and x.com, with strict 1-time
  login/2FA/CAPTCHA handoff and screenshot + API verification.
---

# Social Publisher — Browser Agent Playbook

Use this playbook **only when the user is ready to publish/schedule** staged social manifests in a visible browser session. Never attempt to automate or bypass login, 2FA, or CAPTCHA flows.

---

## 1. Reading Staged Manifests

1. Scan `d:\Projects\video-tool\data\social_queue\*.json` (sorted oldest-first by filename timestamp / `created_at`), or query `GET /api/distribution/queue` on the local backend.
2. Process only items whose `status` is `"queued"`. Skip items already marked `"scheduled"` or `"published"`.
3. Inspect key manifest fields:
   - `id`: unique manifest identifier
   - `platform`: `"facebook_reels"` | `"instagram_reels"` | `"facebook_blog"` | `"x"`
   - `content_kind`: `"asmr"` | `"3d_film"`
   - `video_path` / `clip_path`: local MP4 path
   - `scheduled_at`: optional ISO-8601 timestamp (default to **now + 48 hours** for the 2-day buffer if unset)
   - Platform copy fields:
     - **ASMR Reels**: `hook`, `caption`, `hashtags`
     - **Facebook Video Blog**: `title`, `body` (150–300 word story + discussion question)
     - **X**: `hook_tweet` (`<= 240` chars), `first_reply` (CTA/link when enabled; may be empty)

---

## 2. 1-Time Login & 2FA / CAPTCHA Rule (Strict)

Before interacting with any composer:
1. Open the target platform in the **visible browser pane**.
2. If you see a login screen, session expired prompt, 2FA challenge, security checkpoint, or CAPTCHA / anti-bot gate:
   - **PAUSE immediately.**
   - Leave the visible browser pane open.
   - Ask the user to sign in or complete the 2FA/CAPTCHA directly in the browser.
   - **Never** enter credentials from memory, click anti-bot checkboxes, or attempt to bypass authentication.
3. Resume only after the user confirms the session is authenticated.

---

## 3. Meta Business Suite (`https://business.facebook.com`)

### A. ASMR Shorts (`content_kind == "asmr"`) — Cross-Post to Facebook Reels + Instagram Reels

1. Navigate to `https://business.facebook.com/latest/reels_composer` (or click **Create Reel** from Meta Business Suite).
2. Verify authentication (apply **Section 2** if prompted).
3. In **Share to**, select **both** the target **Facebook Page** and connected **Instagram Account** so both **Facebook Reels** and **Instagram Reels** are published in one unified flow.
4. Upload `video_path` (9:16 vertical MP4) and wait for upload & processing to complete (100%).
5. Enter `caption` + `hashtags` (and `hook` if applicable) into the Reels description box.
6. Under **Scheduling options**, select **Schedule** and set the date/time to `scheduled_at` (or **now + 2 days** for the 2-day buffer).
7. Click **Schedule** and wait for the confirmation state / Planner entry.

### B. 3D Short Films (`content_kind == "3d_film"`) — Facebook Video Blog

1. Navigate to `https://business.facebook.com/latest/composer` (or click **Create Post**).
2. Verify authentication (apply **Section 2** if prompted).
3. Select the target **Facebook Page**.
4. Click **Add Video**, upload `video_path`, and wait for processing to finish.
5. Set **Video Title** to `title` and **Post Description** to `body` (the 150–300 word narrative story + closing discussion question).
6. Under **Scheduling options**, select **Schedule** and set the date/time to `scheduled_at` (or **now + 2 days** for the 2-day buffer).
7. Click **Schedule** and verify the scheduled post appears in **Planner / Content**.

---

## 4. X (`https://x.com/compose/post`)

1. Pre-check: verify `clip_path` (or `video_path`) exists on disk and its duration is **`<= 59.5s`** (trimmed by `XPublisher.prepare_x_clip`). Do not upload clips exceeding `59.5s`.
2. Navigate to `https://x.com/compose/post`.
3. Verify authentication (apply **Section 2** if prompted).
4. Attach `clip_path` and wait for the video upload indicator to finish.
5. Paste `hook_tweet` (`<= 240` characters) and click **Post**.
6. Open the newly published post URL (`remote_url`).
7. **First Reply (when enabled)**: if `first_reply` is non-empty, immediately reply to the published post with `first_reply` (containing the CTA/link) and submit.

---

## 5. Verification & Mark-Published Contract

After **every** post or schedule action:
1. **Capture a screenshot** of the confirmation screen, scheduled Planner entry, or live post URL. Save it under `d:\Projects\video-tool\data\social_queue\screenshots\<manifest_id>.png`.
2. Copy the resulting `remote_url` (the live post URL on X, or the Meta Business Suite Content/Planner URL for scheduled items).
3. Call `POST /api/distribution/mark-published` with JSON:
   ```json
   {
     "id": "<manifest_id>",
     "remote_url": "<post_or_planner_url>",
     "screenshot_path": "d:\\Projects\\video-tool\\data\\social_queue\\screenshots\\<manifest_id>.png"
   }
   ```
4. Confirm HTTP `200 OK` before moving to the next manifest in `data/social_queue/`.
