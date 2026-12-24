"""Deterministic Neo-Brutalist Paper-Collage + Animated Chibi Mascot Video Renderer.

Powered by engines/explainer-video (ExplainerStage + readcheck.mjs + render-video.mjs +
tts_align.py + mix_master.py). Produces deterministic 9:16 and 16:9 HTML5 Canvas renders
with Vietnamese/English/Japanese font support, spring-animated layouts, procedural chibi
mascot rig, and word-synced bold captions.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Literal

from PIL import Image
from pydantic import BaseModel, Field

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.render.explainer_pipeline import (
    VALID_BGMS,
    VALID_SFX,
    _build_subprocess_env,
    _run_cmd,
    _synthesize_fallback_mix_wav,
)
from app.render.voice_verified import synthesize_verified_voiceover

logger = logging.getLogger(__name__)

LayoutType = Literal[
    "hook_stat_card",
    "story_fact_cards",
    "comparison_split",
    "map_journey",
    "gatekeeper_stamp",
    "cta_outro",
]
PillColorType = Literal["yellow", "coral", "mint", "lavender"]
MascotMoodType = Literal["excited", "thinking", "pointing", "surprised", "proud", "stamp"]

_CHIBI_VOICES: dict[str, str] = {
    "vi": "vi-VN-NamMinhNeural",
    "en": "en-US-ChristopherNeural",
    "ja": "ja-JP-KeitaNeural",
}


class ChibiBeat(BaseModel):
    beat_index: int
    start_s: float
    end_s: float
    layout: LayoutType
    headline: str
    highlight_pill: str = ""
    pill_color: PillColorType = "yellow"
    bullet_cards: list[str] = Field(default_factory=list)
    stat_primary: str = ""
    stat_secondary: str = ""
    stamp_text: str = ""
    mascot_mood: MascotMoodType = "excited"
    sfx_cue: str = "pop"


class NeoBrutalistRenderResult(BaseModel):
    output_path: Path
    thumbnail_path: Path
    srt_path: Path | None
    html_path: Path
    width: int
    height: int
    duration_s: float
    readcheck_passed: bool


def _normalize_lang(language: str | None) -> str:
    code = (language or "vi").strip().lower().split("-")[0]
    if code in _CHIBI_VOICES:
        return code
    return "en"


def _voice_for_lang(language: str) -> str:
    return _CHIBI_VOICES.get(_normalize_lang(language), _CHIBI_VOICES["en"])


def _normalize_aspect(aspect_ratio: str) -> str:
    raw = (aspect_ratio or "9:16").strip().lower().replace("x", ":")
    if raw in ("9:16", "portrait", "vertical", "shorts"):
        return "9:16"
    return "16:9"


def _rescale_beats(beats: list[ChibiBeat], actual_dur: float) -> list[ChibiBeat]:
    if not beats:
        return [
            ChibiBeat(
                beat_index=0,
                start_s=0.0,
                end_s=round(max(2.0, actual_dur), 3),
                layout="hook_stat_card",
                headline="Story Explainer",
                mascot_mood="excited",
            )
        ]

    raw_durs = [max(1.5, float(b.end_s - b.start_s)) for b in beats]
    total_raw = sum(raw_durs) or max(2.0, actual_dur)
    scale = actual_dur / total_raw

    scaled: list[ChibiBeat] = []
    cursor = 0.0
    for idx, beat in enumerate(beats):
        span = raw_durs[idx] * scale
        s0 = round(cursor, 3)
        cursor = actual_dur if idx == len(beats) - 1 else cursor + span
        s1 = round(cursor, 3)
        sfx = beat.sfx_cue if beat.sfx_cue in VALID_SFX else "pop"
        scaled.append(
            beat.model_copy(
                update={
                    "beat_index": idx,
                    "start_s": s0,
                    "end_s": s1,
                    "sfx_cue": sfx,
                }
            )
        )
    return scaled


def _simplify_beats_for_retry(beats: list[ChibiBeat]) -> list[ChibiBeat]:
    """Tighten copy lengths on a readcheck retry to guarantee zero clipping/collision."""
    simplified: list[ChibiBeat] = []
    for beat in beats:
        bullets = [b.strip()[:44] for b in beat.bullet_cards[:3] if b.strip()]
        simplified.append(
            beat.model_copy(
                update={
                    "headline": beat.headline.strip()[:46],
                    "highlight_pill": beat.highlight_pill.strip()[:26],
                    "bullet_cards": bullets,
                    "stat_primary": beat.stat_primary.strip()[:20],
                    "stat_secondary": beat.stat_secondary.strip()[:36],
                    "stamp_text": beat.stamp_text.strip()[:18],
                }
            )
        )
    return simplified


def _fallback_captions_from_beats(beats: list[ChibiBeat], narration: str) -> list[dict[str, Any]]:
    if not beats:
        return []
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?。！？])\s+", (narration or "").strip())
        if s.strip()
    ]
    if sentences and len(sentences) >= len(beats):
        dur = max(1.0, beats[-1].end_s)
        total_chars = sum(len(s) for s in sentences) or 1
        cues: list[dict[str, Any]] = []
        cursor = 0.0
        for idx, sent in enumerate(sentences):
            span = (len(sent) / total_chars) * dur
            s0 = round(cursor, 3)
            cursor = dur if idx == len(sentences) - 1 else cursor + span
            cues.append({"start": s0, "end": round(cursor, 3), "text": sent})
        return cues

    return [
        {
            "start": float(b.start_s),
            "end": float(b.end_s),
            "text": b.headline or b.highlight_pill or f"Beat {b.beat_index + 1}",
        }
        for b in beats
    ]


def _build_events(beats: list[ChibiBeat]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for idx, b in enumerate(beats):
        sfx = b.sfx_cue if b.sfx_cue in VALID_SFX else "pop"
        t_ev = round(float(b.start_s) + (0.12 if idx == 0 else 0.06), 3)
        events.append({"t": t_ev, "sfx": sfx, "gain": 0.65})
        if b.layout == "gatekeeper_stamp" and b.stamp_text.strip():
            t_stamp = round(float(b.start_s) + min(0.85, (b.end_s - b.start_s) * 0.35), 3)
            events.append({"t": t_stamp, "sfx": "stamp", "gain": 0.78})
    return events


def _safe_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _nfc(text: str | None) -> str:
    return unicodedata.normalize("NFC", (text or "").strip())


def build_neo_brutalist_chibi_html(
    *,
    beats: list[ChibiBeat],
    captions: list[dict[str, Any]],
    duration_s: float,
    aspect_ratio: str,
    brand_label: str,
    topic_tag: str,
    narration: str,
    language: str,
    bgm: str = "bento_warm",
    fps: int = 30,
) -> str:
    """Build a self-contained deterministic ES-module HTML stage for Neo-Brutalist Chibi."""
    norm_aspect = _normalize_aspect(aspect_ratio)
    norm_bgm = bgm if bgm in VALID_BGMS else "bento_warm"
    safe_dur = max(2.0, float(duration_s))
    safe_fps = max(15, min(60, int(fps)))
    lang_code = _normalize_lang(language)

    beats_payload = [
        {
            "beat_index": int(b.beat_index),
            "start": float(b.start_s),
            "end": float(b.end_s),
            "layout": b.layout,
            "headline": _nfc(b.headline),
            "highlight_pill": _nfc(b.highlight_pill),
            "pill_color": b.pill_color,
            "bullet_cards": [_nfc(str(x)) for x in b.bullet_cards if str(x).strip()],
            "stat_primary": _nfc(b.stat_primary),
            "stat_secondary": _nfc(b.stat_secondary),
            "stamp_text": _nfc(b.stamp_text),
            "mascot_mood": b.mascot_mood,
            "sfx_cue": b.sfx_cue if b.sfx_cue in VALID_SFX else "pop",
        }
        for b in beats
    ]
    chapters_payload = [
        {
            "start": b["start"],
            "end": b["end"],
            "title": (b["highlight_pill"] or b["headline"] or f"Beat {idx + 1}")[:22],
        }
        for idx, b in enumerate(beats_payload)
    ]
    captions_payload = []
    for c in captions or []:
        cue: dict[str, Any] = {
            "start": float(c.get("start", 0.0)),
            "end": float(c.get("end", 0.0)),
            "text": str(c.get("text", "")).strip(),
        }
        if isinstance(c.get("words"), list) and c["words"]:
            cue["words"] = [
                {
                    "text": str(w.get("text", "")).strip(),
                    "start": float(w.get("start", cue["start"])),
                    "end": float(w.get("end", cue["end"])),
                }
                for w in c["words"]
                if str(w.get("text", "")).strip()
            ]
        if cue["text"]:
            captions_payload.append(cue)

    events_payload = _build_events(beats)
    import_map_json = '{"imports":{"three":"/node_modules/three/build/three.module.js"}}'
    safe_brand = _nfc(brand_label) or "STORY LAB"
    safe_topic = _nfc(topic_tag) or "EXPLAINER"
    safe_title = _nfc(brand_label) or _nfc(topic_tag) or "Neo-Brutalist Chibi"

    config_json = _safe_json(
        {
            "id": "neo-brutalist-chibi",
            "title": safe_title,
            "aspect": norm_aspect,
            "fps": safe_fps,
            "duration": round(safe_dur, 3),
            "bgm": norm_bgm,
            "language": lang_code,
            "brandLabel": safe_brand[:28],
            "topicTag": safe_topic[:30],
            "narration": _nfc(narration),
            "beats": beats_payload,
            "chapters": chapters_payload,
            "captions": captions_payload,
            "events": events_payload,
        }
    )

    return f"""<!doctype html>
<html lang="{lang_code}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <script type="importmap">{import_map_json}</script>
</head>
<body>
<script type="module">
  import * as THREE from "three";
  import {{ ExplainerStage }} from "/core/runtime/stage.js";
  import {{
    TAU, lerp, clamp, smoothstep, Easing, createRng, withAlpha, spring, springStagger
  }} from "/core/runtime/motion.js";

  const CFG = {config_json};
  const FONT = '"Segoe UI", "Arial", sans-serif';

  const INK = "#1A1A1A";
  const PAPER = "#F3EEE3";
  const CARD_BG = "#FFFDF8";
  const STAMP_RED = "#D92D20";
  const PILL_HEX = {{
    yellow: "#FFE45E",
    coral: "#FF8FA3",
    mint: "#8CE99A",
    lavender: "#C8B6FF",
  }};
  const CIRCLE_COLORS = ["#FFE45E", "#FF8FA3", "#8CE99A", "#C8B6FF", "#A5D8FF", "#FFD8A8"];

  const st = new ExplainerStage({{
    id: CFG.id,
    title: CFG.title,
    aspect: CFG.aspect,
    fps: CFG.fps,
    duration: CFG.duration,
    bg: PAPER,
    chapters: CFG.chapters,
    captions: CFG.captions,
    events: CFG.events,
  }});
  st.meta.bgm = CFG.bgm;
  st.meta.narration = CFG.narration;
  st.meta.events = CFG.events;

  // Keep THREE referenced cleanly for importmap parity
  const _vecRef = new THREE.Vector2(1, 0);

  // Deterministic background floating circles & paper grain specks
  const rng = createRng("neo-brutalist-chibi:" + CFG.title + ":" + CFG.topicTag);
  const floatCircles = Array.from({{ length: 14 }}, (_, idx) => ({{
    x: 0.06 + rng() * 0.88,
    y: 0.06 + rng() * 0.88,
    r: 22 + rng() * 58,
    color: CIRCLE_COLORS[idx % CIRCLE_COLORS.length],
    ampX: 10 + rng() * 24,
    ampY: 12 + rng() * 28,
    spdX: 0.45 + rng() * 0.55,
    spdY: 0.4 + rng() * 0.6,
    phase: rng() * TAU,
    hollow: idx % 4 === 0,
  }}));

  // Offscreen deterministic paper grain tile (256x256)
  const grainCanvas = document.createElement("canvas");
  grainCanvas.width = 256;
  grainCanvas.height = 256;
  const gctx = grainCanvas.getContext("2d");
  gctx.fillStyle = PAPER;
  gctx.fillRect(0, 0, 256, 256);
  const grng = createRng("paper-grain-v1");
  for (let i = 0; i < 1600; i++) {{
    const gx = Math.floor(grng() * 256);
    const gy = Math.floor(grng() * 256);
    const dark = grng() > 0.48;
    gctx.fillStyle = dark ? "rgba(26,26,26,0.032)" : "rgba(255,255,255,0.06)";
    gctx.fillRect(gx, gy, 2, 2);
  }}
  for (let i = 0; i < 42; i++) {{
    gctx.strokeStyle = "rgba(130,112,92,0.055)";
    gctx.lineWidth = 1;
    const fx = grng() * 256;
    const fy = grng() * 256;
    const ang = grng() * TAU;
    gctx.beginPath();
    gctx.moveTo(fx, fy);
    gctx.lineTo(fx + Math.cos(ang) * 10, fy + Math.sin(ang) * 10);
    gctx.stroke();
  }}
  const grainPattern = st.ctx.createPattern(grainCanvas, "repeat");

  function drawBrutalistRect(ctx, x, y, w, h, opts = {{}}) {{
    const {{
      fill = CARD_BG,
      border = INK,
      borderWidth = 3.5,
      shadow = 6,
      shadowColor = INK,
      radius = 18,
    }} = opts;
    ctx.save();
    if (shadow > 0) {{
      ctx.beginPath();
      ctx.roundRect(x + shadow, y + shadow, w, h, radius);
      ctx.fillStyle = shadowColor;
      ctx.fill();
    }}
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, radius);
    ctx.fillStyle = fill;
    ctx.fill();
    if (borderWidth > 0) {{
      ctx.strokeStyle = border;
      ctx.lineWidth = borderWidth;
      ctx.stroke();
    }}
    ctx.restore();
  }}

  function wrapLines(ctx, text, maxWidth, font, maxLines = 3) {{
    const clean = String(text || "").trim();
    if (!clean) return [];
    ctx.save();
    ctx.font = font;
    const words = clean.split(/\\s+/);
    const lines = [];
    let cur = words[0] || "";
    for (let i = 1; i < words.length; i++) {{
      const cand = cur + " " + words[i];
      if (ctx.measureText(cand).width <= maxWidth) {{
        cur = cand;
      }} else {{
        lines.push(cur);
        cur = words[i];
        if (lines.length >= maxLines - 1) {{
          const rest = words.slice(i + 1);
          if (rest.length) cur = cur + " " + rest.join(" ");
          break;
        }}
      }}
    }}
    if (cur) lines.push(cur);
    ctx.restore();
    return lines.slice(0, maxLines);
  }}

  function drawWrappedLines(lines, x, y, lineH, maxWidth, opts = {{}}) {{
    for (let i = 0; i < lines.length; i++) {{
      st.drawText(lines[i], x, y + i * lineH, {{
        family: FONT,
        maxWidth,
        ...opts,
      }});
    }}
  }}

  function drawBackground(ctx, W, H, t) {{
    ctx.fillStyle = grainPattern || PAPER;
    ctx.fillRect(0, 0, W, H);

    // Subtle paper dot grid
    const step = st.isPortrait ? 44 : 48;
    ctx.fillStyle = "rgba(26,26,26,0.065)";
    for (let gx = step * 0.5; gx < W; gx += step) {{
      for (let gy = step * 0.5; gy < H; gy += step) {{
        ctx.fillRect(gx - 1, gy - 1, 2.2, 2.2);
      }}
    }}

    // Floating pastel neo-brutalist circles with 2.5px #1A1A1A borders
    for (let i = 0; i < floatCircles.length; i++) {{
      const c = floatCircles[i];
      const cx = c.x * W + Math.sin(t * c.spdX + c.phase) * c.ampX;
      const cy = c.y * H + Math.cos(t * c.spdY + c.phase * 1.3) * c.ampY;
      const rad = c.r * (st.isPortrait ? 0.92 : 1.05);
      ctx.save();
      ctx.globalAlpha = 0.62;
      ctx.beginPath();
      ctx.arc(cx + 3, cy + 3, rad, 0, TAU);
      ctx.fillStyle = "rgba(26,26,26,0.16)";
      ctx.fill();

      ctx.beginPath();
      ctx.arc(cx, cy, rad, 0, TAU);
      if (!c.hollow) {{
        ctx.fillStyle = c.color;
        ctx.fill();
      }}
      ctx.strokeStyle = INK;
      ctx.lineWidth = 2.5;
      ctx.stroke();
      ctx.restore();
    }}
  }}

  function drawHeaderBlock(ctx, beat, enter, box, P) {{
    const pillColor = PILL_HEX[beat.pill_color] || PILL_HEX.yellow;
    const cx = box.x + box.w * 0.5;
    let curY = box.y;

    if (beat.highlight_pill) {{
      const pfs = P ? 26 : 24;
      ctx.save();
      ctx.font = `900 ${{pfs}}px ${{FONT}}`;
      const maxPillText = box.w - 84;
      const tw = Math.min(maxPillText, ctx.measureText(beat.highlight_pill).width);
      const pw = tw + 48;
      const ph = P ? 50 : 46;
      const scale = lerp(0.75, 1.0, enter);
      ctx.translate(cx, curY + ph * 0.5);
      ctx.scale(scale, scale);
      ctx.rotate(-0.032);
      drawBrutalistRect(ctx, -pw * 0.5, -ph * 0.5, pw, ph, {{
        fill: pillColor,
        border: INK,
        borderWidth: 3,
        shadow: 5,
        shadowColor: INK,
        radius: 12,
      }});
      ctx.restore();

      st.drawText(beat.highlight_pill, cx, curY + ph * 0.5, {{
        size: pfs,
        weight: 900,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        maxWidth: maxPillText,
        alpha: clamp(enter, 0, 1),
        role: "pill",
      }});
      curY += ph + (P ? 26 : 18);
    }}

    if (beat.headline) {{
      const hfs = P ? 48 : 44;
      const lh = P ? 58 : 52;
      const lines = wrapLines(ctx, beat.headline, box.w - 24, `900 ${{hfs}}px ${{FONT}}`, 2);
      const slideY = lerp(16, 0, enter);
      drawWrappedLines(lines, P ? cx : box.x + 8, curY + slideY, lh, box.w - 24, {{
        size: hfs,
        weight: 900,
        color: INK,
        align: P ? "center" : "left",
        baseline: "top",
        alpha: clamp(enter, 0, 1),
        role: "headline",
      }});
    }}
  }}

  function drawChibiMascot(ctx, cx, cy, scale, mood, t, isTalking, enter) {{
    ctx.save();
    const pop = lerp(0.72, 1.0, clamp(enter, 0, 1.15));
    const breathX = 1 + Math.sin(t * 3.4) * 0.024;
    const breathY = 1 - Math.sin(t * 3.4) * 0.024;
    const bobY = Math.sin(t * 3.4 - 0.6) * 5;
    const tilt = mood === "thinking"
      ? -0.07
      : mood === "excited"
        ? Math.sin(t * 5) * 0.045
        : Math.sin(t * 2.1) * 0.02;

    // Ground shadow
    ctx.beginPath();
    ctx.ellipse(cx, cy + 126 * scale, 82 * scale, 16 * scale, 0, 0, TAU);
    ctx.fillStyle = "rgba(26,26,26,0.22)";
    ctx.fill();

    ctx.translate(cx, cy + bobY);
    ctx.scale(scale * pop * breathX, scale * pop * breathY);
    ctx.rotate(tilt);

    const outline = 3.6;

    // Headband fluttering tails (behind head)
    const flutter1 = Math.sin(t * 8.2) * 10;
    const flutter2 = Math.cos(t * 7.1 + 1.1) * 9;
    ctx.save();
    ctx.fillStyle = "#E63946";
    ctx.strokeStyle = INK;
    ctx.lineWidth = outline;
    ctx.lineJoin = "round";
    // Upper tail
    ctx.beginPath();
    ctx.moveTo(58, -68);
    ctx.quadraticCurveTo(96, -86 + flutter1, 124, -64 + flutter1 * 1.2);
    ctx.lineTo(114, -48 + flutter1);
    ctx.quadraticCurveTo(86, -64 + flutter1 * 0.6, 56, -54);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Lower tail
    ctx.beginPath();
    ctx.moveTo(58, -58);
    ctx.quadraticCurveTo(92, -52 + flutter2, 118, -30 + flutter2 * 1.1);
    ctx.lineTo(104, -20 + flutter2);
    ctx.quadraticCurveTo(82, -38 + flutter2 * 0.5, 54, -46);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Legs & shoes
    ctx.fillStyle = "#2B2D42";
    ctx.strokeStyle = INK;
    ctx.lineWidth = outline;
    ctx.beginPath();
    ctx.roundRect(-34, 78, 24, 42, 10);
    ctx.roundRect(10, 78, 24, 42, 10);
    ctx.fill();
    ctx.stroke();

    // Warm-brown tunic body
    ctx.fillStyle = "#8D5B4C";
    ctx.beginPath();
    ctx.moveTo(-46, 20);
    ctx.quadraticCurveTo(-56, 78, -48, 92);
    ctx.lineTo(48, 92);
    ctx.quadraticCurveTo(56, 78, 46, 20);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Cream collar & belt
    ctx.fillStyle = PAPER;
    ctx.beginPath();
    ctx.moveTo(-24, 18);
    ctx.lineTo(0, 38);
    ctx.lineTo(24, 18);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = INK;
    ctx.fillRect(-48, 66, 96, 11);
    ctx.fillStyle = PILL_HEX.yellow;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.roundRect(-11, 63, 22, 17, 4);
    ctx.fill();
    ctx.stroke();

    // Left arm
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = outline;
    ctx.fillStyle = "#8D5B4C";
    const lArmRot = mood === "proud"
      ? -0.35
      : mood === "surprised"
        ? -0.95
        : Math.sin(t * 3.4) * 0.08;
    ctx.translate(-44, 34);
    ctx.rotate(lArmRot);
    ctx.beginPath();
    ctx.roundRect(-24, -6, 28, 48, 13);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#FFD8BE";
    ctx.beginPath();
    ctx.arc(-10, 42, 12, 0, TAU);
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Right arm (mood-specific action)
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = outline;
    ctx.translate(44, 34);
    let rArmRot = -0.15;
    if (mood === "excited") rArmRot = -2.1 + Math.sin(t * 10) * 0.25;
    else if (mood === "pointing") rArmRot = -2.35 + Math.sin(t * 4) * 0.07;
    else if (mood === "thinking") rArmRot = -1.65;
    else if (mood === "surprised") rArmRot = -2.4 + Math.sin(t * 8) * 0.1;
    else if (mood === "proud") rArmRot = -1.85;
    else if (mood === "stamp") rArmRot = -0.8 + Math.sin(clamp(enter, 0, 1) * Math.PI) * -0.9;
    ctx.rotate(rArmRot);
    ctx.fillStyle = "#8D5B4C";
    ctx.beginPath();
    ctx.roundRect(-4, -6, 28, 50, 13);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#FFD8BE";
    ctx.beginPath();
    ctx.arc(10, 44, 12, 0, TAU);
    ctx.fill();
    ctx.stroke();

    // Mood props in right hand
    if (mood === "thinking") {{
      // Magnifier
      ctx.strokeStyle = INK;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(14, 48);
      ctx.lineTo(36, 72);
      ctx.stroke();
      ctx.fillStyle = "rgba(165,216,255,0.65)";
      ctx.beginPath();
      ctx.arc(46, 82, 18, 0, TAU);
      ctx.fill();
      ctx.stroke();
    }} else if (mood === "stamp") {{
      // Rubber stamper
      ctx.fillStyle = STAMP_RED;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(0, 48, 22, 18, 5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = INK;
      ctx.fillRect(-6, 64, 34, 8);
    }}
    ctx.restore();

    // Back bob hair silhouette
    ctx.fillStyle = "#1F242D";
    ctx.strokeStyle = INK;
    ctx.lineWidth = outline;
    ctx.beginPath();
    ctx.arc(0, -44, 72, Math.PI * 0.85, Math.PI * 2.15);
    ctx.quadraticCurveTo(78, 12, 54, 24);
    ctx.lineTo(-54, 24);
    ctx.quadraticCurveTo(-78, 12, -68, -20);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Head (warm skin)
    ctx.fillStyle = "#FFD8BE";
    ctx.beginPath();
    ctx.arc(0, -34, 58, 0, TAU);
    ctx.fill();
    ctx.stroke();

    // Front hair bangs
    ctx.fillStyle = "#1F242D";
    ctx.beginPath();
    ctx.arc(0, -44, 62, Math.PI * 1.04, Math.PI * 1.96);
    ctx.lineTo(54, -40);
    ctx.lineTo(34, -56);
    ctx.lineTo(18, -36);
    ctx.lineTo(0, -54);
    ctx.lineTo(-18, -36);
    ctx.lineTo(-38, -56);
    ctx.lineTo(-54, -38);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Red headband
    ctx.fillStyle = "#E63946";
    ctx.beginPath();
    ctx.roundRect(-62, -74, 124, 18, 9);
    ctx.fill();
    ctx.stroke();
    // Headband knot
    ctx.beginPath();
    ctx.arc(54, -64, 10, 0, TAU);
    ctx.fill();
    ctx.stroke();

    // Rosy cheeks
    ctx.fillStyle = "rgba(255,143,163,0.58)";
    ctx.beginPath();
    ctx.ellipse(-34, -18, 11, 6.5, 0, 0, TAU);
    ctx.ellipse(34, -18, 11, 6.5, 0, 0, TAU);
    ctx.fill();

    // Blinking eyes
    const blinkCycle = t % 3.4;
    const isBlinking = blinkCycle > 3.24 && blinkCycle < 3.38;

    ctx.strokeStyle = INK;
    ctx.fillStyle = INK;
    ctx.lineWidth = 3.4;
    ctx.lineCap = "round";
    if (mood === "proud" || isBlinking) {{
      // Happy closed arcs
      ctx.beginPath();
      ctx.arc(-22, -28, 9, Math.PI * 1.1, Math.PI * 1.9);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(22, -28, 9, Math.PI * 1.1, Math.PI * 1.9);
      ctx.stroke();
    }} else {{
      const eyeR = mood === "surprised" ? 10.5 : 8.8;
      ctx.beginPath();
      ctx.arc(-22, -30, eyeR, 0, TAU);
      ctx.arc(22, -30, eyeR, 0, TAU);
      ctx.fill();
      // White sparkle highlights
      ctx.fillStyle = "#FFFFFF";
      ctx.beginPath();
      ctx.arc(-25, -33, 3.2, 0, TAU);
      ctx.arc(19, -33, 3.2, 0, TAU);
      ctx.fill();
    }}

    // Mood-specific brows
    ctx.strokeStyle = INK;
    ctx.lineWidth = 3.2;
    if (mood === "stamp") {{
      ctx.beginPath();
      ctx.moveTo(-33, -46); ctx.lineTo(-12, -41);
      ctx.moveTo(33, -46); ctx.lineTo(12, -41);
      ctx.stroke();
    }} else if (mood === "thinking") {{
      ctx.beginPath();
      ctx.moveTo(-32, -45); ctx.lineTo(-14, -45);
      ctx.moveTo(14, -49); ctx.lineTo(32, -45);
      ctx.stroke();
    }} else if (mood === "surprised") {{
      ctx.beginPath();
      ctx.arc(-22, -46, 10, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(22, -46, 10, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
    }} else {{
      ctx.beginPath();
      ctx.moveTo(-31, -44); ctx.quadraticCurveTo(-22, -50, -13, -44);
      ctx.moveTo(13, -44); ctx.quadraticCurveTo(22, -50, 31, -44);
      ctx.stroke();
    }}

    // Talking mouth synced to caption activity
    ctx.strokeStyle = INK;
    ctx.lineWidth = 3.2;
    if (isTalking) {{
      const open = 4 + Math.abs(Math.sin(t * 14.5) * Math.cos(t * 5.7)) * 11;
      ctx.fillStyle = "#C94A5A";
      ctx.beginPath();
      ctx.ellipse(0, -8, 10, open, 0, 0, TAU);
      ctx.fill();
      ctx.stroke();
    }} else if (mood === "surprised") {{
      ctx.fillStyle = "#C94A5A";
      ctx.beginPath();
      ctx.arc(0, -8, 7, 0, TAU);
      ctx.fill();
      ctx.stroke();
    }} else if (mood === "thinking") {{
      ctx.beginPath();
      ctx.moveTo(-8, -8);
      ctx.lineTo(9, -10);
      ctx.stroke();
    }} else {{
      ctx.beginPath();
      ctx.arc(0, -13, 12, 0.2 * Math.PI, 0.8 * Math.PI);
      ctx.stroke();
    }}

    // Mood floating accent icon (non-text vector graphic)
    if (mood === "excited") {{
      const sp = 0.7 + 0.3 * Math.sin(t * 9);
      ctx.fillStyle = PILL_HEX.yellow;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.arc(-76, -86, 9 * sp, 0, TAU);
      ctx.fill();
      ctx.stroke();
    }} else if (mood === "thinking") {{
      ctx.fillStyle = "#FFFFFF";
      ctx.strokeStyle = INK;
      ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.arc(68, -94, 6, 0, TAU); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.arc(82, -110, 10, 0, TAU); ctx.fill(); ctx.stroke();
    }}

    ctx.restore();
  }}

  function drawStampOverlay(ctx, text, cx, cy, localT, P) {{
    if (!text) return;
    const slamT = localT - 0.32;
    if (slamT <= 0) return;
    const sp = spring(slamT, {{ stiffness: 260, damping: 16 }});
    const sc = lerp(2.15, 1.0, clamp(sp, 0, 1.08));
    const fs = P ? 44 : 40;
    ctx.save();
    ctx.font = `900 ${{fs}}px ${{FONT}}`;
    const maxW = P ? 460 : 420;
    const tw = Math.min(maxW, ctx.measureText(text).width);
    const sw = tw + 56;
    const sh = fs + 36;

    ctx.translate(cx, cy);
    ctx.rotate(-0.13);
    ctx.scale(sc, sc);
    ctx.globalAlpha = clamp(slamT / 0.12, 0, 0.94);

    // Double neo-brutalist rubber stamp frame
    ctx.fillStyle = "rgba(255,245,245,0.92)";
    ctx.strokeStyle = STAMP_RED;
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.roundRect(-sw * 0.5, -sh * 0.5, sw, sh, 12);
    ctx.fill();
    ctx.stroke();

    ctx.lineWidth = 2.4;
    ctx.beginPath();
    ctx.roundRect(-sw * 0.5 + 8, -sh * 0.5 + 8, sw - 16, sh - 16, 7);
    ctx.stroke();

    st.drawText(text.toUpperCase(), 0, 0, {{
      size: fs,
      weight: 900,
      family: FONT,
      color: STAMP_RED,
      align: "center",
      baseline: "middle",
      maxWidth: maxW,
      role: "stamp",
    }});
    ctx.restore();
  }}

  // --- 6 ANIMATED NEO-BRUTALIST LAYOUTS ---

  function drawLayoutHookStat(ctx, beat, localT, stageBox, P) {{
    const cardEnter = spring(localT, {{ stiffness: 170, damping: 18 }});
    const pillColor = PILL_HEX[beat.pill_color] || PILL_HEX.yellow;
    const pad = P ? 24 : 20;
    const cardW = stageBox.w;
    const cardH = Math.min(P ? 520 : 400, stageBox.h);
    const cardX = stageBox.x;
    const cardY = stageBox.y + (stageBox.h - cardH) * 0.32 + lerp(48, 0, cardEnter);

    drawBrutalistRect(ctx, cardX, cardY, cardW, cardH, {{
      fill: CARD_BG,
      border: INK,
      borderWidth: 4,
      shadow: 8,
      radius: 24,
    }});

    // Top colored accent bar inside card
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(cardX + 18, cardY + 18, cardW - 36, 18, 9);
    ctx.fillStyle = pillColor;
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 2.5;
    ctx.stroke();
    ctx.restore();

    const statMain = beat.stat_primary || beat.headline.slice(0, 16) || "100%";
    st.drawText(statMain, cardX + cardW * 0.5, cardY + cardH * 0.42, {{
      size: P ? 108 : 96,
      weight: 900,
      family: FONT,
      color: INK,
      align: "center",
      baseline: "middle",
      maxWidth: cardW - 64,
      alpha: clamp(cardEnter, 0, 1),
      role: "stat",
    }});

    if (beat.stat_secondary) {{
      const subEnter = springStagger(localT, 1, 0.14, 0.12, {{ stiffness: 180, damping: 18 }});
      const bw = Math.min(cardW - 80, P ? 760 : 720);
      const bh = P ? 76 : 66;
      const bx = cardX + (cardW - bw) * 0.5;
      const by = cardY + cardH - bh - 36;
      drawBrutalistRect(ctx, bx, by, bw, bh, {{
        fill: pillColor,
        border: INK,
        borderWidth: 3,
        shadow: 5,
        radius: 14,
      }});
      st.drawText(beat.stat_secondary, bx + bw * 0.5, by + bh * 0.5, {{
        size: P ? 32 : 28,
        weight: 800,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        maxWidth: bw - 36,
        alpha: clamp(subEnter, 0, 1),
        role: "body",
      }});
    }}

    // Optional mini bullet chips below card if space permits
    if (beat.bullet_cards.length && cardY + cardH + 115 <= stageBox.y + stageBox.h) {{
      const items = beat.bullet_cards.slice(0, 2);
      const gap = 20;
      const itemW = (cardW - gap * (items.length - 1)) / items.length;
      const itemY = cardY + cardH + 28;
      const itemH = 82;
      items.forEach((txt, idx) => {{
        const se = springStagger(localT, idx + 2, 0.12, 0.14, {{ stiffness: 180, damping: 18 }});
        const ix = cardX + idx * (itemW + gap);
        drawBrutalistRect(ctx, ix, itemY + lerp(22, 0, se), itemW, itemH, {{
          fill: CIRCLE_COLORS[(idx + 2) % CIRCLE_COLORS.length],
          border: INK,
          borderWidth: 3,
          shadow: 5,
          radius: 16,
        }});
        st.drawText(txt, ix + itemW * 0.5, itemY + itemH * 0.5 + lerp(22, 0, se), {{
          size: P ? 26 : 24,
          weight: 800,
          family: FONT,
          color: INK,
          align: "center",
          baseline: "middle",
          maxWidth: itemW - pad * 2,
          alpha: clamp(se, 0, 1),
          role: "body",
        }});
      }});
    }}
  }}

  function drawLayoutFactCards(ctx, beat, localT, stageBox, P) {{
    const fallbackItems = [beat.stat_primary, beat.stat_secondary].filter(Boolean);
    const items = (beat.bullet_cards.length ? beat.bullet_cards : fallbackItems).slice(0, 3);
    if (!items.length) {{
      drawLayoutHookStat(ctx, beat, localT, stageBox, P);
      return;
    }}
    const gap = P ? 26 : 20;
    const cardH = Math.min(P ? 195 : 148, (stageBox.h - gap * (items.length - 1)) / items.length);
    const totalH = items.length * cardH + (items.length - 1) * gap;
    const startY = stageBox.y + Math.max(0, (stageBox.h - totalH) * 0.35);
    const badgePalette = [PILL_HEX.yellow, PILL_HEX.mint, PILL_HEX.coral, PILL_HEX.lavender];

    items.forEach((txt, idx) => {{
      const se = springStagger(localT, idx, 0.06, 0.14, {{ stiffness: 175, damping: 18 }});
      const slideX = lerp(idx % 2 === 0 ? -42 : 42, 0, se);
      const y = startY + idx * (cardH + gap);
      drawBrutalistRect(ctx, stageBox.x + slideX, y, stageBox.w, cardH, {{
        fill: CARD_BG,
        border: INK,
        borderWidth: 3.5,
        shadow: 6,
        radius: 20,
      }});

      const bSize = P ? 70 : 58;
      const bx = stageBox.x + slideX + 24;
      const by = y + (cardH - bSize) * 0.5;
      drawBrutalistRect(ctx, bx, by, bSize, bSize, {{
        fill: badgePalette[idx % badgePalette.length],
        border: INK,
        borderWidth: 3,
        shadow: 4,
        radius: 14,
      }});
      st.drawText(`0${{idx + 1}}`, bx + bSize * 0.5, by + bSize * 0.5, {{
        size: P ? 30 : 26,
        weight: 900,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        alpha: clamp(se, 0, 1),
        role: "badge",
      }});

      const textX = bx + bSize + 26;
      const maxTW = stageBox.w - (bSize + 78);
      const fs = P ? 32 : 28;
      const lh = P ? 40 : 34;
      const lines = wrapLines(ctx, txt, maxTW, `800 ${{fs}}px ${{FONT}}`, 2);
      const blockH = lines.length * lh;
      const ty = y + (cardH - blockH) * 0.5 + lh * 0.1;
      drawWrappedLines(lines, textX, ty, lh, maxTW, {{
        size: fs,
        weight: 800,
        color: INK,
        align: "left",
        baseline: "top",
        alpha: clamp(se, 0, 1),
        role: "body",
      }});
    }});
  }}

  function drawLayoutComparison(ctx, beat, localT, stageBox, P) {{
    const gap = P ? 34 : 38;
    const colW = (stageBox.w - gap) * 0.5;
    const cardH = Math.min(P ? 580 : 450, stageBox.h);
    const y = stageBox.y + (stageBox.h - cardH) * 0.32;
    const leftE = spring(localT, {{ stiffness: 170, damping: 18 }});
    const rightE = springStagger(localT, 1, 0.1, 0.12, {{ stiffness: 170, damping: 18 }});

    const leftX = stageBox.x + lerp(-36, 0, leftE);
    const rightX = stageBox.x + colW + gap + lerp(36, 0, rightE);

    const sides = [
      {{
        x: leftX,
        fill: "#FFE8EC",
        headerBg: PILL_HEX.coral,
        stat: beat.stat_primary || "TRƯỚC",
        bullets: beat.bullet_cards.filter((_, i) => i % 2 === 0).slice(0, 2),
        enter: leftE,
      }},
      {{
        x: rightX,
        fill: "#E6FAEC",
        headerBg: PILL_HEX.mint,
        stat: beat.stat_secondary || "SAU",
        bullets: beat.bullet_cards.filter((_, i) => i % 2 === 1).slice(0, 2),
        enter: rightE,
      }},
    ];

    sides.forEach((s) => {{
      drawBrutalistRect(ctx, s.x, y, colW, cardH, {{
        fill: s.fill,
        border: INK,
        borderWidth: 3.5,
        shadow: 7,
        radius: 22,
      }});
      const hh = P ? 96 : 82;
      drawBrutalistRect(ctx, s.x + 16, y + 16, colW - 32, hh, {{
        fill: s.headerBg,
        border: INK,
        borderWidth: 3,
        shadow: 4,
        radius: 14,
      }});
      st.drawText(s.stat, s.x + colW * 0.5, y + 16 + hh * 0.5, {{
        size: P ? 38 : 34,
        weight: 900,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        maxWidth: colW - 56,
        alpha: clamp(s.enter, 0, 1),
        role: "stat",
      }});

      const bList = s.bullets.length ? s.bullets : ["—"];
      const fs = P ? 28 : 25;
      const lh = P ? 36 : 32;
      let cy = y + hh + 56;
      bList.forEach((txt) => {{
        const lines = wrapLines(ctx, txt, colW - 48, `700 ${{fs}}px ${{FONT}}`, 2);
        drawWrappedLines(lines, s.x + colW * 0.5, cy, lh, colW - 48, {{
          size: fs,
          weight: 700,
          color: INK,
          align: "center",
          baseline: "top",
          alpha: clamp(s.enter, 0, 1),
          role: "body",
        }});
        cy += lines.length * lh + 32;
      }});
    }});

    // Center VS badge
    const vsE = springStagger(localT, 2, 0.14, 0.1, {{ stiffness: 220, damping: 16 }});
    const vcx = stageBox.x + stageBox.w * 0.5;
    const vcy = y + 60;
    const vr = (P ? 38 : 34) * lerp(0.5, 1.0, clamp(vsE, 0, 1.1));
    ctx.save();
    ctx.beginPath();
    ctx.arc(vcx + 4, vcy + 4, vr, 0, TAU);
    ctx.fillStyle = INK;
    ctx.fill();
    ctx.beginPath();
    ctx.arc(vcx, vcy, vr, 0, TAU);
    ctx.fillStyle = PILL_HEX.yellow;
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 3.5;
    ctx.stroke();
    ctx.restore();
    st.drawText("VS", vcx, vcy, {{
      size: P ? 26 : 24,
      weight: 900,
      family: FONT,
      color: INK,
      align: "center",
      baseline: "middle",
      alpha: clamp(vsE, 0, 1),
      role: "badge",
    }});
  }}

  function drawLayoutMapJourney(ctx, beat, localT, beatDur, stageBox, P) {{
    const fallbackSteps = [
      beat.stat_primary || "Điểm 1",
      beat.stat_secondary || "Điểm 2",
      "Đích đến",
    ];
    const steps = (beat.bullet_cards.length ? beat.bullet_cards : fallbackSteps).slice(0, 3);
    const cardW = stageBox.w;
    const cardH = Math.min(P ? 620 : 460, stageBox.h);
    const x = stageBox.x;
    const y = stageBox.y + (stageBox.h - cardH) * 0.3;
    const enter = spring(localT, {{ stiffness: 170, damping: 18 }});

    drawBrutalistRect(ctx, x, y, cardW, cardH, {{
      fill: "#FFFDF5",
      border: INK,
      borderWidth: 3.5,
      shadow: 7,
      radius: 22,
    }});

    const n = steps.length;
    const pts = [];
    for (let i = 0; i < n; i++) {{
      const frac = n === 1 ? 0.5 : i / (n - 1);
      const px = x + 120 + frac * (cardW - 240);
      const py = y + cardH * (i % 2 === 0 ? 0.34 : 0.64);
      pts.push({{ x: px, y: py }});
    }}

    // Winding dashed road
    if (pts.length > 1) {{
      ctx.save();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5;
      ctx.setLineDash([14, 10]);
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i++) {{
        const prev = pts[i - 1];
        const cur = pts[i];
        const midX = (prev.x + cur.x) * 0.5;
        ctx.bezierCurveTo(midX, prev.y, midX, cur.y, cur.x, cur.y);
      }}
      ctx.stroke();
      ctx.restore();
    }}

    // Animated glider dot along path
    const p = clamp(localT / Math.max(0.4, beatDur * 0.8), 0, 1);
    if (pts.length > 1) {{
      const segF = p * (pts.length - 1);
      const si = Math.min(pts.length - 2, Math.floor(segF));
      const lt = segF - si;
      const gx = lerp(pts[si].x, pts[si + 1].x, lt);
      const gy = lerp(pts[si].y, pts[si + 1].y, lt);
      ctx.save();
      ctx.beginPath();
      ctx.arc(gx, gy, 13, 0, TAU);
      ctx.fillStyle = STAMP_RED;
      ctx.fill();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.restore();
    }}

    // Waypoint nodes + labels (alternating above/below so zero collisions)
    const nodeColors = [PILL_HEX.yellow, PILL_HEX.mint, PILL_HEX.coral, PILL_HEX.lavender];
    pts.forEach((pt, idx) => {{
      const se = springStagger(localT, idx, 0.08, 0.16, {{ stiffness: 190, damping: 17 }});
      const r = (P ? 30 : 26) * lerp(0.4, 1.0, clamp(se, 0, 1.1));
      ctx.save();
      ctx.beginPath();
      ctx.arc(pt.x + 3, pt.y + 3, r, 0, TAU);
      ctx.fillStyle = INK;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, r, 0, TAU);
      ctx.fillStyle = nodeColors[idx % nodeColors.length];
      ctx.fill();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.restore();

      st.drawText(`${{idx + 1}}`, pt.x, pt.y, {{
        size: P ? 26 : 22,
        weight: 900,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        alpha: clamp(se, 0, 1),
        role: "badge",
      }});

      const labelW = Math.min(280, (cardW - 80) / Math.max(1, n));
      const labelH = P ? 78 : 68;
      const above = idx % 2 === 0;
      const ly = above ? pt.y - r - labelH - 18 : pt.y + r + 18;
      const lx = clamp(pt.x - labelW * 0.5, x + 20, x + cardW - labelW - 20);
      drawBrutalistRect(ctx, lx, ly, labelW, labelH, {{
        fill: CARD_BG,
        border: INK,
        borderWidth: 2.8,
        shadow: 4,
        radius: 12,
      }});
      const fs = P ? 23 : 20;
      const lines = wrapLines(ctx, steps[idx], labelW - 22, `800 ${{fs}}px ${{FONT}}`, 2);
      const lh = fs + 6;
      const ty = ly + (labelH - lines.length * lh) * 0.5;
      drawWrappedLines(lines, lx + labelW * 0.5, ty, lh, labelW - 22, {{
        size: fs,
        weight: 800,
        color: INK,
        align: "center",
        baseline: "top",
        alpha: clamp(se * enter, 0, 1),
        role: "body",
      }});
    }});
  }}

  function drawLayoutGatekeeperStamp(ctx, beat, localT, stageBox, P) {{
    const enter = spring(localT, {{ stiffness: 180, damping: 18 }});
    const cardW = stageBox.w;
    const cardH = Math.min(P ? 590 : 450, stageBox.h);
    const x = stageBox.x;
    const y = stageBox.y + (stageBox.h - cardH) * 0.3 + lerp(36, 0, enter);

    drawBrutalistRect(ctx, x, y, cardW, cardH, {{
      fill: CARD_BG,
      border: INK,
      borderWidth: 4,
      shadow: 8,
      radius: 20,
    }});

    // Dossier top header strip
    const headerH = P ? 68 : 58;
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(x, y, cardW, headerH, [18, 18, 0, 0]);
    ctx.fillStyle = INK;
    ctx.fill();
    ctx.restore();

    const docHeader = beat.stat_primary || "VERDICT DOSSIER";
    st.drawText(docHeader, x + 28, y + headerH * 0.5, {{
      size: P ? 26 : 23,
      weight: 800,
      family: FONT,
      color: PILL_HEX.yellow,
      align: "left",
      baseline: "middle",
      maxWidth: cardW - 56,
      alpha: clamp(enter, 0, 1),
      role: "badge",
    }});

    const fallbackRows = [beat.stat_secondary || beat.headline];
    const rows = (beat.bullet_cards.length ? beat.bullet_cards : fallbackRows).slice(0, 3);
    const fs = P ? 30 : 26;
    const lh = P ? 38 : 34;
    let cy = y + headerH + 38;
    rows.forEach((row, idx) => {{
      const se = springStagger(localT, idx, 0.08, 0.12, {{ stiffness: 180, damping: 18 }});
      ctx.save();
      ctx.fillStyle = PILL_HEX.coral;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 2.5;
      ctx.fillRect(x + 30, cy + 8, 16, 16);
      ctx.strokeRect(x + 30, cy + 8, 16, 16);
      ctx.restore();

      const lines = wrapLines(ctx, row, cardW - 96, `800 ${{fs}}px ${{FONT}}`, 2);
      drawWrappedLines(lines, x + 64, cy, lh, cardW - 96, {{
        size: fs,
        weight: 800,
        color: INK,
        align: "left",
        baseline: "top",
        alpha: clamp(se, 0, 1),
        role: "body",
      }});
      cy += lines.length * lh + 26;
    }});

    drawStampOverlay(
      ctx,
      beat.stamp_text || "APPROVED",
      x + cardW * 0.56,
      y + cardH * 0.74,
      localT,
      P,
    );
  }}

  function drawLayoutCtaOutro(ctx, beat, localT, t, stageBox, P) {{
    const enter = spring(localT, {{ stiffness: 170, damping: 16 }});
    const pillColor = PILL_HEX[beat.pill_color] || PILL_HEX.yellow;
    const cardW = stageBox.w;
    const cardH = Math.min(P ? 540 : 420, stageBox.h);
    const x = stageBox.x;
    const y = stageBox.y + (stageBox.h - cardH) * 0.3;

    // Decorative rotating sunburst behind CTA card
    ctx.save();
    ctx.translate(x + cardW * 0.5, y + cardH * 0.5);
    ctx.rotate(t * 0.25);
    const rays = 14;
    for (let i = 0; i < rays; i++) {{
      const a0 = (i / rays) * TAU;
      const a1 = a0 + TAU / (rays * 2.4);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, Math.min(cardW, cardH) * 0.62, a0, a1);
      ctx.closePath();
      ctx.fillStyle = withAlpha(pillColor, 0.24);
      ctx.fill();
    }}
    ctx.restore();

    drawBrutalistRect(ctx, x, y + lerp(32, 0, enter), cardW, cardH, {{
      fill: CARD_BG,
      border: INK,
      borderWidth: 4,
      shadow: 8,
      radius: 26,
    }});

    const mainText = beat.stat_primary || beat.headline;
    st.drawText(mainText, x + cardW * 0.5, y + cardH * 0.34, {{
      size: P ? 56 : 50,
      weight: 900,
      family: FONT,
      color: INK,
      align: "center",
      baseline: "middle",
      maxWidth: cardW - 64,
      alpha: clamp(enter, 0, 1),
      role: "stat",
    }});

    const subText = beat.stat_secondary || beat.bullet_cards[0] || "";
    if (subText) {{
      st.drawText(subText, x + cardW * 0.5, y + cardH * 0.54, {{
        size: P ? 30 : 27,
        weight: 700,
        family: FONT,
        color: "#333333",
        align: "center",
        baseline: "middle",
        maxWidth: cardW - 72,
        alpha: clamp(enter, 0, 1),
        role: "body",
      }});
    }}

    // Pulsing CTA button pill
    const ctaLabel = beat.stamp_text || beat.highlight_pill || "FOLLOW NOW";
    const pulse = 1 + Math.sin(t * 6.0) * 0.035;
    const bw = Math.min(cardW - 100, P ? 560 : 520);
    const bh = P ? 84 : 74;
    const bx = x + (cardW - bw) * 0.5;
    const by = y + cardH - bh - 34;
    ctx.save();
    ctx.translate(bx + bw * 0.5, by + bh * 0.5);
    ctx.scale(pulse, pulse);
    drawBrutalistRect(ctx, -bw * 0.5, -bh * 0.5, bw, bh, {{
      fill: pillColor,
      border: INK,
      borderWidth: 3.5,
      shadow: 6,
      radius: 999,
    }});
    ctx.restore();
    st.drawText(ctaLabel, bx + bw * 0.5, by + bh * 0.5, {{
      size: P ? 34 : 30,
      weight: 900,
      family: FONT,
      color: INK,
      align: "center",
      baseline: "middle",
      maxWidth: bw - 48,
      alpha: clamp(enter, 0, 1),
      role: "cta",
    }});
  }}

  function drawBrutalistCaptions(ctx, t, W, H, P) {{
    const cues = CFG.captions;
    if (!cues || !cues.length) return false;
    const active = cues.find((c) => t >= c.start && t < c.end);
    if (!active || !active.text) return false;

    const enter = Easing.easeOutCubic(clamp((t - active.start) / 0.14, 0, 1));
    const exit = Easing.easeOutCubic(clamp((active.end - t) / 0.12, 0, 1));
    const alpha = Math.min(enter, exit);
    const lift = lerp(10, 0, enter);

    const fs = P ? 40 : 34;
    const lh = P ? 48 : 42;
    const maxW = P ? W - 136 : W - 260;
    const lines = wrapLines(ctx, active.text, maxW, `900 ${{fs}}px ${{FONT}}`, 2);
    if (!lines.length) return false;

    ctx.save();
    ctx.font = `900 ${{fs}}px ${{FONT}}`;
    const widest = Math.min(maxW, Math.max(...lines.map((l) => ctx.measureText(l).width)));
    const padX = P ? 32 : 30;
    const padY = P ? 18 : 16;
    const boxW = widest + padX * 2;
    const boxH = lines.length * lh + padY * 2;
    const cy = P ? H - 154 : H - 86;
    const bx = W * 0.5 - boxW * 0.5;
    const by = cy - boxH * 0.5 + lift;

    ctx.globalAlpha = alpha;
    drawBrutalistRect(ctx, bx, by, boxW, boxH, {{
      fill: CARD_BG,
      border: INK,
      borderWidth: 3.5,
      shadow: 6,
      radius: 18,
    }});

    // Word-sync highlight pill behind the active word on single-line captions
    if (lines.length === 1 && Array.isArray(active.words) && active.words.length) {{
      const activeWord = active.words.find((w) => t >= w.start && t <= w.end);
      if (activeWord && activeWord.text) {{
        const fullLine = lines[0];
        const idx = fullLine.toLowerCase().indexOf(activeWord.text.toLowerCase());
        if (idx >= 0) {{
          const lineW = ctx.measureText(fullLine).width;
          const scaleFit = lineW > maxW ? maxW / lineW : 1;
          const prefixW = ctx.measureText(fullLine.slice(0, idx)).width * scaleFit;
          const wordSlice = fullLine.slice(idx, idx + activeWord.text.length);
          const wordW = ctx.measureText(wordSlice).width * scaleFit;
          const startX = W * 0.5 - (lineW * scaleFit) * 0.5;
          ctx.fillStyle = PILL_HEX.yellow;
          ctx.beginPath();
          ctx.roundRect(startX + prefixW - 6, by + padY - 2, wordW + 12, lh + 2, 8);
          ctx.fill();
        }}
      }}
    }}
    ctx.restore();

    const startTextY = by + padY + lh * 0.5;
    for (let i = 0; i < lines.length; i++) {{
      st.drawText(lines[i], W * 0.5, startTextY + i * lh, {{
        size: fs,
        weight: 900,
        family: FONT,
        color: INK,
        align: "center",
        baseline: "middle",
        maxWidth: maxW,
        alpha,
        role: "caption",
      }});
    }}
    return true;
  }}

  function resolveBeat(t) {{
    const list = CFG.beats;
    if (!list.length) return {{ beat: null, localT: t, dur: CFG.duration }};
    for (let i = 0; i < list.length; i++) {{
      const b = list[i];
      if (t >= b.start && (t < b.end || i === list.length - 1)) {{
        return {{ beat: b, localT: Math.max(0, t - b.start), dur: Math.max(0.5, b.end - b.start) }};
      }}
    }}
    const last = list[list.length - 1];
    return {{
      beat: last,
      localT: Math.max(0, t - last.start),
      dur: Math.max(0.5, last.end - last.start),
    }};
  }}

  st.start((t) => {{
    const {{ W, H, isPortrait: P }} = st;
    const ctx = st.ctx;
    const {{ beat, localT, dur }} = resolveBeat(t);
    const enter = spring(localT, {{ stiffness: 185, damping: 18 }});

    // Subtle stamp micro-shake on gatekeeper_stamp impact
    let shake = 0;
    if (beat && beat.layout === "gatekeeper_stamp" && localT >= 0.34 && localT <= 0.62) {{
      shake = (1 - (localT - 0.34) / 0.28) * 10;
    }}

    st.useCamera({{ zoom: 1, shake, t, seed: 42 + _vecRef.x }}, (g) => {{
      drawBackground(g, W, H, t);

      if (beat) {{
        const headerBox = P
          ? {{ x: 56, y: 64, w: W - 112 }}
          : {{ x: 72, y: 48, w: 1260 }};
        const stageBox = P
          ? {{ x: 56, y: 296, w: W - 112, h: 932 }}
          : {{ x: 72, y: 240, w: 1260, h: 633 }};

        drawHeaderBlock(g, beat, enter, headerBox, P);

        if (beat.layout === "hook_stat_card") {{
          drawLayoutHookStat(g, beat, localT, stageBox, P);
        }} else if (beat.layout === "story_fact_cards") {{
          drawLayoutFactCards(g, beat, localT, stageBox, P);
        }} else if (beat.layout === "comparison_split") {{
          drawLayoutComparison(g, beat, localT, stageBox, P);
        }} else if (beat.layout === "map_journey") {{
          drawLayoutMapJourney(g, beat, localT, dur, stageBox, P);
        }} else if (beat.layout === "gatekeeper_stamp") {{
          drawLayoutGatekeeperStamp(g, beat, localT, stageBox, P);
        }} else {{
          drawLayoutCtaOutro(g, beat, localT, t, stageBox, P);
        }}

        const isTalking = CFG.captions.some((c) => t >= c.start && t < c.end);
        const mascotX = P ? W * 0.5 : 1612;
        const mascotY = P ? 1420 : 590;
        const mascotScale = P ? 1.18 : 1.48;
        const mood = beat.mascot_mood || "excited";
        drawChibiMascot(g, mascotX, mascotY, mascotScale, mood, t, isTalking, enter);
      }}
    }});

    drawBrutalistCaptions(ctx, t, W, H, P);
    st.drawChapterRail(t, CFG.chapters, {{
      accent: STAMP_RED,
      track: "rgba(26,26,26,0.16)",
      textColor: "rgba(26,26,26,0.55)",
      activeTextColor: INK,
      height: 6,
    }});
  }});
</script>
</body>
</html>
"""


def render_neo_brutalist_chibi(
    *,
    beats: list[ChibiBeat],
    narration: str,
    title: str,
    brand_label: str,
    topic_tag: str,
    aspect_ratio: str,
    language: str,
    voice_enabled: bool = True,
    fps: int = 30,
    bgm: str = "bento_warm",
    out_dir: Path,
    work_dir: Path,
    filename_prefix: str,
) -> NeoBrutalistRenderResult:
    """Render a Neo-Brutalist Paper-Collage + Chibi mascot video via engines/explainer-video."""
    settings = get_settings()
    engine_dir = Path(settings.explainer_engine_dir)
    norm_aspect = _normalize_aspect(aspect_ratio)
    width, height = (1080, 1920) if norm_aspect == "9:16" else (1920, 1080)
    out_fps = max(15, min(60, int(fps)))
    lang_code = _normalize_lang(language)
    norm_bgm = bgm if bgm in VALID_BGMS else "bento_warm"

    out_dir = Path(out_dir)
    work_dir = Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    sub_env = _build_subprocess_env()
    base_timeout = int(getattr(settings, "explainer_render_timeout_s", 420) or 420)
    est_dur = max(15.0, float(beats[-1].end_s) if beats else 15.0)
    render_timeout = max(base_timeout, int(est_dur * 7) + 120)

    raw_prefix = (filename_prefix or "chibi").strip()
    prefix = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_prefix).strip("-") or "chibi"
    mp4_path = out_dir / f"{prefix}.mp4"
    webp_path = out_dir / f"{prefix}.poster.webp"
    thumbnail_path = out_dir / f"{prefix}.jpg"
    srt_path = out_dir / f"{prefix}.srt"

    voice_wav_path = work_dir / "voice.wav"
    captions_json_path = work_dir / "captions.json"
    html_path = work_dir / "index.html"

    # 1. Verified Edge-TTS synthesis + alignment
    initial_dur = max(4.0, float(beats[-1].end_s) if beats else 15.0)
    actual_dur = initial_dur
    captions: list[dict[str, Any]] = []
    clean_narration = _nfc(narration)

    if voice_enabled and clean_narration:
        voice_res = synthesize_verified_voiceover(
            text=clean_narration,
            language=lang_code,
            out_wav=voice_wav_path,
            out_json=captions_json_path,
            out_srt=srt_path,
            rate="+8%",
        )
        if voice_res.duration_s > 0.5:
            actual_dur = round(voice_res.duration_s + 0.8, 3)
        captions = list(voice_res.cues or [])

    # 2. Rescale beats to actual narration duration (+0.8s tail)
    scaled_beats = _rescale_beats(beats, actual_dur)
    if not captions:
        captions = _fallback_captions_from_beats(scaled_beats, clean_narration)

    # 3. Write HTML and run readcheck.mjs (retry once with simplified copy if it fails)
    readcheck_script = engine_dir / "core" / "render" / "readcheck.mjs"
    active_beats = scaled_beats
    readcheck_passed = False

    for attempt in range(2):
        html_text = build_neo_brutalist_chibi_html(
            beats=active_beats,
            captions=captions,
            duration_s=actual_dur,
            aspect_ratio=norm_aspect,
            brand_label=brand_label or title,
            topic_tag=topic_tag,
            narration=clean_narration,
            language=lang_code,
            bgm=norm_bgm,
            fps=out_fps,
        )
        html_path.write_text(html_text, encoding="utf-8")
        try:
            _run_cmd(
                ["node", str(readcheck_script), str(html_path), "--aspect", norm_aspect],
                cwd=engine_dir,
                env=sub_env,
                timeout_s=min(render_timeout, 180),
                label="readcheck.mjs",
            )
            readcheck_passed = True
            break
        except RuntimeError as exc:
            logger.warning("readcheck.mjs failed on attempt %d/2: %s", attempt + 1, str(exc)[-500:])
            if attempt == 0:
                active_beats = _simplify_beats_for_retry(active_beats)
                continue
            raise RuntimeError(
                f"Neo-Brutalist Chibi readcheck.mjs failed after retry: {exc}"
            ) from exc

    # 4. Mix audio -14 LUFS (mix_master.py with pure-NumPy fallback)
    events = _build_events(active_beats)
    events_json_path = work_dir / "events.json"
    events_json_path.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")

    mix_wav_path = work_dir / "mix.wav"
    mix_script = engine_dir / "core" / "audio" / "mix_master.py"
    mix_cmd = [
        sys.executable,
        str(mix_script),
        "--duration",
        f"{actual_dur:.3f}",
        "--bgm",
        norm_bgm,
        "--events-json",
        str(events_json_path),
        "--out",
        str(mix_wav_path),
    ]
    if voice_enabled and voice_wav_path.exists() and voice_wav_path.stat().st_size > 0:
        mix_cmd.extend(["--voice", str(voice_wav_path)])

    try:
        mix_proc = _run_cmd(
            mix_cmd,
            cwd=engine_dir,
            env=sub_env,
            timeout_s=min(render_timeout, 240),
            label="mix_master.py",
        )
        try:
            mix_meta = json.loads(mix_proc.stdout.strip().splitlines()[-1])
            if isinstance(mix_meta, dict) and mix_meta.get("duration"):
                actual_dur = max(actual_dur, float(mix_meta["duration"]))
        except Exception:
            pass
    except RuntimeError as exc:
        logger.warning("mix_master.py failed (%s); falling back to NumPy/FFmpeg mixer", exc)
        actual_dur = _synthesize_fallback_mix_wav(
            duration_s=actual_dur,
            bgm_style=norm_bgm,
            events=events,
            voice_wav_path=voice_wav_path if voice_enabled else None,
            out_wav_path=mix_wav_path,
            work_dir=work_dir,
        )

    # 5. Render video MP4 + WebP poster via render-video.mjs
    render_script = engine_dir / "core" / "render" / "render-video.mjs"
    _run_cmd(
        [
            "node",
            str(render_script),
            str(html_path),
            "--aspect",
            norm_aspect,
            "--fps",
            str(out_fps),
            "--duration",
            f"{actual_dur:.3f}",
            "--audio",
            str(mix_wav_path),
            "--out",
            str(mp4_path),
            "--poster",
            str(webp_path),
        ],
        cwd=engine_dir,
        env=sub_env,
        timeout_s=render_timeout,
        label="render-video.mjs",
    )

    # 6. Convert WebP poster to JPG thumbnail
    if webp_path.exists():
        with Image.open(webp_path) as poster_im:
            poster_im.convert("RGB").save(thumbnail_path, format="JPEG", quality=92)
    elif not thumbnail_path.exists():
        Image.new("RGB", (width, height), (243, 238, 227)).save(
            thumbnail_path, format="JPEG", quality=90
        )

    probed_dur = actual_dur
    probed_w = width
    probed_h = height
    if mp4_path.exists():
        try:
            info = ff.probe(mp4_path)
            probed_dur = info.duration or actual_dur
            probed_w = info.width or width
            probed_h = info.height or height
        except Exception as exc:
            logger.warning("ff.probe failed on %s: %s", mp4_path, exc)

    return NeoBrutalistRenderResult(
        output_path=mp4_path,
        thumbnail_path=thumbnail_path,
        srt_path=srt_path if srt_path.exists() else None,
        html_path=html_path,
        width=probed_w,
        height=probed_h,
        duration_s=probed_dur,
        readcheck_passed=readcheck_passed,
    )
