---
name: daily-mission
description: >-
  Run OrbitReel's complete daily animated video production and YouTube publishing
  workflow when the user says "thực hiện nhiệm vụ hôm nay" or asks to execute
  today's content mission.
---

# Daily Mission (`thực hiện nhiệm vụ hôm nay`) — v6 Dual-Engine (`Flow` + `$0 explainer-video`)

## Dual-Engine Strategy
Combine **Google Flow real-motion AI** (using the monthly 1,000-credit budget) with **`doorlessai/explainer-video`** (`132` deterministic Three.js/Canvas templates at **`$0` AI generation cost**) so channels publish high-volume, visually distinct content every day.

### Track A — Google Flow Real-Motion (`100 credits/day`)
- **Daily Target**: `2 videos/day × 50 credits = 100 credits/day` (`5 clips × 8s` per video via `gflow video i2v --aspect 9:16 --model veo-lite --browser-visibility headed --no-max-credits`).
- **Locked Visual Style**: **Style 3 — Modern HD-2D Isometric Pixel Art** (reference: `cutroom_demos/style_lookbook/style_3_pixel.jpg`, crisp 32-bit pixel clusters, warm volumetric light bloom, varied camera angles/zooms).
- **Content Mix (2 lines/day)**:
  1. **Video 1 — Psychology / What-If Twist**: Fast-paced hook, visual metaphor, surprising twist ending.
  2. **Video 2 — Modern Relatable / Healing Slice-of-Life**: Cozy urban/night atmosphere, relatable everyday emotion or comedic payoff.
- **Character & World Lock**: Generate 5 `9:16` Nano Banana keyframes with strict character/outfit/palette consistency and varied camera angles (low-angle, isometric, macro, over-the-shoulder, pull-back).

### Track B — `doorlessai/explainer-video` (`$0` AI Generation Cost, Unlimited)
- **Daily Target**: `1–2 videos/day` using the `132` deterministic templates in `engines/explainer-video/styles/` (e.g., `kurzgesagt-cosmos`, `domino-chain-3d`, `vox-halftone`, `lemmino-noir-dossier`, `stat-chart-race`, `viral-retention-hook`, `wealth-scale-skyscraper`).
- **Render Pipeline**: Render `9:16` (`1080x1920`, `30fps`) via `CHROME_PATH` + `engines/explainer-video/core/render/render-video.mjs` and verify layout with `readcheck.mjs`.

## Unified Dual-Channel Localization & Auto-Publish (`Public`)
1. **Dual-Language Narration (`gemini-3.8-flash-tts`)**:
   - From each finished visual master (Track A or Track B), synthesize **US English (`en`)** and **JP Japanese (`ja`)** voiceovers via `gemini-3.8-flash-tts` (`Kore` / expressive storytelling style).
2. **Master via Cutroom**:
   - Assemble clips (`1080x1920`, `30fps`, `0.35s` `xfade=fade` for Flow), strip raw Veo audio, mux localized `voice.wav`, mix mood-matched music bed, and polish via **Cutroom** (`--model medium --no-cards`, clean karaoke captions at `y = 0.83`, `scale = 0.90`, `-14 LUFS`).
   - Verify `ffprobe`, `volumedetect`, and visual keyframes before publishing.
3. **Auto-Publish (`Public`) & Report**:
   - Automatically publish the US English edition as **Public** to `B1 @noisewhite-p2b` and the JP Japanese edition as **Public** to `B3 @izkazu` via the connected YouTube OAuth pipeline.
   - Check remaining balance via `gflow credits list` and return a concise Vietnamese report with MP4 paths, YouTube links, and credits remaining.
