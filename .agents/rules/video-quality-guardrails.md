---
description: Mandatory quality guardrails for OrbitReel video generation, research grounding, voiceover verification, and Vietnamese typography.
---

# OrbitReel Video Quality Guardrails

1. **Zero Silent Voiceover (Hard Audio Gate)**:
   - Never accept `tts_align.py` `"engine": "offline-fallback"` (which writes silent `anullsrc` on Windows) when `voice_enabled=True`.
   - Always verify `voice.wav` exists and has real speech energy (`mean_volume > -35 dB` via `ffmpeg volumedetect`). Retry Edge-TTS (e.g., without `WordBoundary` if unsupported on a voice) or fail loudly — never ship a mute video.
2. **Grounded Research Mandatory (Zero Hallucinations)**:
   - Stage 2 Researcher must retrieve real Wikipedia (`vi`/`en`/`ja`) or web snippets before generating a `ResearchDossier`.
   - Gatekeeper (`>= 8.0/10`) must cross-check facts against retrieved sources and stamp `TRẢ VỀ` on any unverified or contradicted claim.
3. **Preserve Full Unicode & Vietnamese Diacritics**:
   - Never ASCII-strip display fields (`topic_tag`, `brand_label`, `headline`, `highlight_pill`, `caption`).
   - Always pass scripts to TTS via UTF-8 `--script-file` (never raw Windows CLI `--text` arguments).
4. **Illustrated Storytelling Bar (No Empty Text Boxes)**:
   - Animated stories must render real subject-specific 2D/3D illustrations (e.g., `sketchbook_2d` colored-pencil/ink scenes via `nano2`/AI Image with stroke reveal & 12fps boiling-line motion, or `explainer_3d` scenes) — never sparse empty text cards.
5. **Clean Full-Content Frame (Zero Corner Badges / Watermarks)**:
   - Never render brand/project watermarks or topic pills in the top-left or top-right corners (remove `• ORBITREEL` and `topic_tag` corner badges in `sketchbook_2d.py` and `neo_brutalist_chibi.py`).
   - Keep the viewport clean and dedicated strictly to animated visual storytelling and synchronized captions.
6. **Professional 2D Animation Craft (No Primitive Geometric Shapes or Off-Topic Photos)**:
   - Never ship characters or scenes built from bare flat circles/rectangles/trapezoids, and never fall back to unrelated real-world Wikimedia photos.
   - All programmatic 2D animation must follow studio explainer standards (Kurzgesagt / TED-Ed / 12 Principles of Animation):
     - **Organic Silhouettes & Cel Shading**: Use layered Cubic Bézier paths (or modular SVG/Lottie rigs) with hard-edged cel shadows, rim highlights, and cohesive atmospheric color palettes.
     - **Multi-Plane Parallax Depth**: Separate sky/backdrop, midground, subject/character, and foreground elements moving at distinct parallax speeds with subtle ambient lighting/particles.
     - **Living Motion**: Apply volume-preserving squash-and-stretch (`Sx * Sy = 1`), spring-damper follow-through on secondary parts (tail, hair, ears, limbs), curved arcs, and ease-in/ease-out timing synced to narration cues.
     - **Clean Full-Bleed Staging**: Dedicate maximum screen area to the animated scene itself rather than shrinking it into a small bordered box.
7. **Multi-Scene Pacing, True Motion & Narration Compensation**:
   - **Prioritize Multi-Scene & True Motion**: Every Short/video (30–45s) should feature **6–10+ distinct visual beats, camera angles, or continuous physical/character progression** (shifting focal action every `2.5–4.5s`) rather than 4–5 repetitive or static scenes.
   - **No Monotonous Single-Object Loops or Artificial Slowdown**: Avoid single-object slow shader loops (e.g., `blackhole-glsl`, `quantum-fluid-shader`) as standalone full Shorts, and never stretch/slow video beyond `setpts > 1.15` to fit an oversized script — fit the narration to the animation's native pacing, or chain multiple distinct dynamic scenes/shots.
   - **Narration Compensation When Scenes Are Limited (`<= 5` scenes)**: If credit budgets or concept constraints require `<= 5` scenes, the spoken narration and captions must actively carry retention — open with a sharp 2-second hook, deliver concrete step-by-step explanations/examples or a clear emotional/plot twist, use expressive vocal pacing, and keep every spoken line crisp and meaningful.
8. **Physics & Counter Integrity (True Per-Event Logic, No Artificial Jumps)**:
   - In all physics, ASMR, and simulation videos (`ball_multiply`, `plinko_maze`, `ring_escape`, `gravity_sand`, etc.), every on-screen counter (`BALLS`, `HITS`, `SCORE`, `GLASS PRESSURE %`) and gate label (`+5`, `×2`, `×3`) must strictly match real physical events happening on screen.
   - Never inject artificial bulk-spawn jumps (such as adding `old_n // 4` or forcing `scheduled_target - old_n` in a single frame when one ball crosses a gate), and never silently mutate a gate's label mid-run (`+5` → `×2`) without an explicit visual upgrade cue.
   - Each ball crossing a gate must spawn only the exact multiplier/addition shown on that gate, and progress bars (`GLASS PRESSURE %`) must advance smoothly in lockstep with real accumulated objects.
9. **Creative Variety & Anti-Repetition Log (ASMR & AI Videos)**:
   - After every ASMR or AI video run, persist a structured fingerprint of the **mode, arena shape, map variant, palette, harmonic scale, prompt/hook, and finale** in `data/autopilot_12h_state.json` (or `creative_log.json`).
   - Before producing the next video, inspect recent logged entries to prevent near-duplicate runs that dilute the channel: similar winning themes are encouraged, but every new video must vary **at least 2–3 dimensions** (mechanic, arena geometry, color palette, musical scale, or Act 3 finale).
   - Never restrict ASMR solely to falling-ball hopper maps — actively rotate and expand **circular/enclosed arena mechanics** (`ring_escape`, `ball_multiply` `escape_gate`, `growing_ball`, `ball_duel`, `pendulum_wave`) alongside cascade/material-lab modes (`gravity_sand`, `domino_spiral`, `xylophone_bounce`, `softness_ladder_0_100`, `elements_honey_drop`, `territory_war`, `marble_race`) and invent fresh variations over time.
10. **Two-Day Mission Buffer & Post-Run Video Preview**:
    - Whenever the user asks to run today's mission, first inspect YouTube for both **Today** and **Tomorrow**: produce and publish/schedule any missing slots for Today (`08:00` / `20:00 Asia/Ho_Chi_Minh`, or immediate Public if already past), **and always produce and schedule Tomorrow's slots (`publishAt`)** as a 1-day safety buffer in case the user forgets tomorrow.
    - Do not block publishing waiting for manual approval, **but always include clickable links to every rendered local `.mp4` and preview image** in the completion report so the user can watch and spot-check quality whenever they wish.
11. **Pre-Flow Image Review, Watermark Removal & Daily Flow Alternating Cadence**:
    - **Pre-Flow Image Review & Watermark Removal**: Always inspect generated images before feeding them to Google Flow i2v, crop out corner Gemini sparkle watermarks (`crop=iw*0.92:ih*0.92:iw*0.03:ih*0.015`) before i2v, and crop out Veo corner badges (`crop=iw*0.94:ih*0.94:iw*0.025:ih*0.015`) during assembly.
    - **Daily Flow Alternating Cadence**: Publish 1 Flow AI video/day on 1 channel alternating daily (`US -> JP -> US...`) using the daily 50-credit budget (can exceed 50 credits, e.g. 60–80, if a story has strong potential). Keep the 1,000 monthly credits as a separate reserve used ONLY when explicitly requested.
