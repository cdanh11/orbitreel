---
name: daily-mission
description: >-
  Run OrbitReel's daily $0 local simulation video production and Admin Review
  Queue staging workflow when the user says "thực hiện nhiệm vụ hôm nay" or asks
  to execute today's content mission.
---

# Daily Mission (`thực hiện nhiệm vụ hôm nay`) — `$0` Local Simulation & Admin Review Queue

## Strategy
Use **`doorlessai/explainer-video`** (`132` deterministic Three.js/Canvas templates at **`$0` AI generation cost**) combined with local **Cutroom** mastering, then stage finished videos into the **Admin Review Queue (`awaiting_review`)** for human inspection before any publishing.

### Track — `doorlessai/explainer-video` (`$0` AI Generation Cost)
- **Daily Target**: `1–2 videos/day` using the `132` deterministic templates in `engines/explainer-video/styles/` (e.g., `kurzgesagt-cosmos`, `domino-chain-3d`, `vox-halftone`, `lemmino-noir-dossier`, `stat-chart-race`, `viral-retention-hook`, `wealth-scale-skyscraper`).
- **Render Pipeline**: Render `9:16` (`1080x1920`, `30fps`) via `CHROME_PATH` + `engines/explainer-video/core/render/render-video.mjs` and verify layout with `readcheck.mjs`.

## Dual-Channel Localization & Admin Review Queue (`awaiting_review`)
1. **Dual-Language Narration (`gemini-3.8-flash-tts`)**:
   - From each finished visual master, synthesize **US English (`en`)** and **JP Japanese (`ja`)** voiceovers via `gemini-3.8-flash-tts` (`Kore` / expressive storytelling style).
2. **Master via Cutroom**:
   - Assemble clips (`1080x1920`, `30fps`), mux localized `voice.wav`, mix mood-matched music bed, and polish via **Cutroom** (`--model medium --no-cards`, clean karaoke captions at `y = 0.83`, `scale = 0.90`, `-14 LUFS`).
   - Verify `ffprobe`, `volumedetect`, and visual keyframes before staging.
3. **Stage to Admin Review Queue (`awaiting_review`) & Report**:
   - Stage the rendered US English and JP Japanese editions into the **Admin Review Queue** with status `awaiting_review` (do **not** auto-publish as `Public` to YouTube).
   - Return a concise Vietnamese report with clickable local `.mp4` paths, QA check results, and queue status (`awaiting_review`) so an operator can review and approve them in the Admin Review Queue.

### Pacing & Anti-Monotony Rule
- **`explainer-video` Pacing**: Prefer multi-stage / continuous physical-progression templates (`domino-chain-3d`, `crash-physics-3d`, `wealth-scale-skyscraper`, `stat-chart-race`, `kurzgesagt-cosmos`, multi-beat explainers) over single-object ambient shaders (`blackhole-glsl`, `quantum-fluid-shader`). Never slow rendered footage past `setpts=1.15*PTS`; match script word count to native animation length or combine multiple complementary scenes.
- **Creative Log & Anti-Repetition**: After every run, record its mode/prompt/arena/palette/scale fingerprint in `data/autopilot_12h_state.json`, and check recent entries before starting the next video so consecutive videos always vary in mechanic, arena shape, or visual theme.
- **Local Spot-Check**: Always include clickable local `.mp4` links in the final report for optional spot-checking prior to Admin Review Queue approval.
