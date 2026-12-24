---
name: daily-mission
description: >-
  Run OrbitReel's complete daily animated video production and YouTube publishing
  workflow when the user says "thực hiện nhiệm vụ hôm nay" or asks to execute
  today's content mission.
---

# OrbitReel Daily Mission (`thực hiện nhiệm vụ hôm nay`)

## Steps
1. **Health Check**: Verify `GET http://127.0.0.1:8000/api/health` returns `{"status":"ok"}`. If down, start `uv run --directory backend python -m uvicorn app.main:app --app-dir . --host 127.0.0.1 --port 8000` as a background daemon.
2. **Trigger Turnkey Daily Mission**: Call `POST http://127.0.0.1:8000/api/storybook/daily-mission` with `{"max_per_channel": 1}` — this automatically replenishes Sổ Chuyện (`storybook_entries`) if `< 2` stories remain per active channel language (`B1` US `en`, `B3` JP `ja`), launches 1 `sketchbook_2d` / `explainer_3d` 5-Act story per active channel, and enqueues the 7-Stage Crew workers.
3. **Wait & Hard QA Verification**:
   - Poll `GET /api/projects/{id}` for each launched project until completion.
   - Confirm Gatekeeper score `>= 8.0/10` with zero factual errors (`gatekeeper_history`).
   - Confirm `voice_mean_db > -35 dB` (real Edge-TTS speech, never silent `offline-fallback`).
   - Confirm `readcheck.mjs` passed and visually inspect 3–4 extracted keyframes (`15%`, `40%`, `65%`, `88%`) via `read_file`.
4. **Publish / Schedule & Report**: Approve and schedule verified outputs to connected YouTube channels (`B1 @noisewhite-p2b`, `B3 @izkazu`) and return a concise Vietnamese report with MP4 paths, Gatekeeper scores, and YouTube links/schedule times.
