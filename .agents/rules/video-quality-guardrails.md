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
