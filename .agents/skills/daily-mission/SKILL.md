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

### Pacing & Anti-Monotony Rule
- **Track A (Google Flow)**: With `5 clips × 8s`, split or sub-cut dynamic motion beats (varied camera angles, punch-in/reaction beats, or chaining 2+ distinct actions inside each prompt) and **always compensate with high-clarity, hook-first storytelling narration** so the viewer never feels a 5-scene lull.
- **Pre-Flow Image Review, Watermark Crop & Alternating Cadence**: Always inspect generated images before Google Flow i2v, crop out corner Gemini sparkle watermarks (`crop=iw*0.92:ih*0.92:iw*0.03:ih*0.015`) before i2v, and crop out Veo corner badges (`crop=iw*0.94:ih*0.94:iw*0.025:ih*0.015`) during assembly. Publish 1 Flow AI video/day on 1 channel alternating daily (`US -> JP -> US...`) within the daily 50-credit budget (may stretch to ~60–80 credits for high-potential stories), keeping the 1,000 monthly credits strictly as an explicit-request reserve.
- **Track B (`explainer-video`)**: Prefer multi-stage / continuous physical-progression templates (`domino-chain-3d`, `crash-physics-3d`, `wealth-scale-skyscraper`, `stat-chart-race`, `kurzgesagt-cosmos`, multi-beat explainers) over single-object ambient shaders (`blackhole-glsl`, `quantum-fluid-shader`). Never slow rendered footage past `setpts=1.15*PTS`; match script word count to native animation length or combine multiple complementary scenes.
- **Creative Log & Anti-Repetition**: After every ASMR or Flow run, record its mode/prompt/arena/palette/scale fingerprint in `data/autopilot_12h_state.json`, and check recent entries before starting the next video so consecutive videos always vary in mechanic, arena shape (including circular/enclosed arenas, not just falling balls), or visual theme.
- **Two-Day Buffer & Video Preview**: On every mission run, check YouTube for Today + Tomorrow, fill any missing Today slots, **always render + schedule Tomorrow's slots (`publishAt` at `08:00` & `20:00 Asia/Ho_Chi_Minh`)**, and present clickable local `.mp4` links in the final report for optional spot-checking.
