"""Procedural 2.5D/3D HTML5 Canvas scene generator for 5W1H explainer briefs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_VALID_ASPECTS = ("9:16", "16:9")
_NUMBER_RE = re.compile(
    r"[-+]?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|km/h|mph|km|m|s|ms|min|hr|hrs|x|°C|°F))?"
)


def _safe_json_for_html(value: Any) -> str:
    """Serialize JSON safely for embedding inside an inline <script> tag."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _extract_callout(text: str, index: int) -> str:
    """Extract a concise numeric/unit callout from beat text or fall back to beat index."""
    match = _NUMBER_RE.search(text)
    if match:
        return match.group(0).strip()
    return f"BEAT 0{index + 1}"


def _normalize_beats(brief_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize script_beats into structured {label, text, callout, duration_s} dicts."""
    raw_beats = brief_dict.get("script_beats") or []
    default_labels = ("WHO", "WHAT", "WHERE", "WHEN", "WHY", "HOW")
    normalized: list[dict[str, Any]] = []

    for idx, item in enumerate(raw_beats):
        fallback_label = default_labels[idx % len(default_labels)]
        if isinstance(item, dict):
            label = str(
                item.get("label")
                or item.get("w5h")
                or item.get("title")
                or item.get("beat")
                or fallback_label
            ).strip()
            text = str(
                item.get("text")
                or item.get("narration")
                or item.get("line")
                or item.get("caption")
                or ""
            ).strip()
            callout = str(
                item.get("callout")
                or item.get("metric")
                or item.get("stat")
                or item.get("value")
                or ""
            ).strip()
            raw_dur = item.get("duration_s") or item.get("duration") or 3.5
            try:
                dur = max(2.2, min(8.0, float(raw_dur)))
            except (TypeError, ValueError):
                dur = 3.5
        else:
            label = fallback_label
            text = str(item or "").strip()
            callout = ""
            dur = 3.5

        if not text:
            continue
        if not callout:
            callout = _extract_callout(text, idx)
        normalized.append(
            {
                "label": label.upper()[:16],
                "text": text,
                "callout": callout[:24],
                "duration_s": dur,
            }
        )

    if not normalized:
        question = str(brief_dict.get("curiosity_question") or "How does it work?").strip()
        normalized.append(
            {
                "label": "WHY",
                "text": question,
                "callout": "5W1H",
                "duration_s": 4.0,
            }
        )
    return normalized


def _build_timeline(brief_dict: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """Build deterministic timeline segments (hook -> beats -> payoff) and total duration."""
    question = str(
        brief_dict.get("curiosity_question")
        or brief_dict.get("title")
        or "Why does this happen?"
    ).strip()
    beats = _normalize_beats(brief_dict)
    payoff = str(
        brief_dict.get("payoff")
        or brief_dict.get("reveal")
        or brief_dict.get("answer")
        or brief_dict.get("conclusion")
        or beats[-1]["text"]
    ).strip()

    hook_dur = 2.8
    payoff_dur = 3.2
    segments: list[dict[str, Any]] = [
        {
            "kind": "hook",
            "label": "CURIOSITY",
            "text": question,
            "callout": "?",
            "start": 0.0,
            "end": hook_dur,
        }
    ]
    cursor = hook_dur
    for beat in beats:
        end = cursor + float(beat["duration_s"])
        segments.append(
            {
                "kind": "beat",
                "label": beat["label"],
                "text": beat["text"],
                "callout": beat["callout"],
                "start": cursor,
                "end": end,
            }
        )
        cursor = end

    segments.append(
        {
            "kind": "payoff",
            "label": "PAYOFF",
            "text": payoff,
            "callout": "ANSWER",
            "start": cursor,
            "end": cursor + payoff_dur,
        }
    )
    total_duration = round(cursor + payoff_dur, 3)

    meta = {
        "id": str(brief_dict.get("style_id") or brief_dict.get("id") or "explainer-5w1h"),
        "title": str(brief_dict.get("title") or question),
        "question": question,
        "payoff": payoff,
        "duration": total_duration,
        "segments": segments,
        "accent": str(brief_dict.get("accent_color") or "#38bdf8"),
    }
    return meta, total_duration


def generate_5w1h_scene_html(
    brief_dict: dict[str, Any],
    out_html: Path,
    *,
    aspect: str = "9:16",
) -> tuple[Path, float]:
    """Generate a self-contained deterministic HTML5 Canvas 2.5D/3D 5W1H explainer scene.

    Implements ``window.READY = true``, ``window.DUR``, ``window.EXPLAINER_META``, and
    ``window.seekTo(t)`` for ``engines/explainer-video/core/render/render-video.mjs``.
    """
    if aspect not in _VALID_ASPECTS:
        raise ValueError(f"Unsupported aspect ratio {aspect!r}; expected one of {_VALID_ASPECTS}")

    meta, total_duration = _build_timeline(brief_dict)
    meta["aspect"] = aspect

    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)

    meta_json = _safe_json_for_html(meta)
    title_json = _safe_json_for_html(meta["title"])

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{meta["title"]}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: 100%; height: 100%; overflow: hidden; background: #060b16; }}
    canvas {{ display: block; width: 100%; height: 100%; }}
  </style>
</head>
<body>
<canvas id="stage"></canvas>
<script>
(() => {{
  const META = {meta_json};
  const DEFAULT_ASPECT = {json.dumps(aspect)};
  const params = new URLSearchParams(window.location.search);
  const activeAspect = (params.get("aspect") || DEFAULT_ASPECT) === "16:9" ? "16:9" : "9:16";
  const W = activeAspect === "9:16" ? 1080 : 1920;
  const H = activeAspect === "9:16" ? 1920 : 1080;

  const canvas = document.getElementById("stage");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const smoothstep = (e0, e1, x) => {{
    const t = clamp((x - e0) / Math.max(1e-6, e1 - e0), 0, 1);
    return t * t * (3 - 2 * t);
  }};

  // Deterministic 3D icosahedron vertices & edges for procedural wireframe backdrop
  const PHI = (1 + Math.sqrt(5)) / 2;
  const RAW_VERTS = [
    [-1,  PHI, 0], [ 1,  PHI, 0], [-1, -PHI, 0], [ 1, -PHI, 0],
    [ 0, -1,  PHI], [ 0,  1,  PHI], [ 0, -1, -PHI], [ 0,  1, -PHI],
    [ PHI, 0, -1], [ PHI, 0,  1], [-PHI, 0, -1], [-PHI, 0,  1]
  ].map(([x, y, z]) => {{
    const len = Math.hypot(x, y, z);
    return [x / len, y / len, z / len];
  }});

  const EDGES = [];
  for (let i = 0; i < RAW_VERTS.length; i++) {{
    for (let j = i + 1; j < RAW_VERTS.length; j++) {{
      const dx = RAW_VERTS[i][0] - RAW_VERTS[j][0];
      const dy = RAW_VERTS[i][1] - RAW_VERTS[j][1];
      const dz = RAW_VERTS[i][2] - RAW_VERTS[j][2];
      if (Math.hypot(dx, dy, dz) < 1.15) EDGES.push([i, j]);
    }}
  }}

  const PARTICLES = Array.from({{ length: 48 }}, (_, i) => {{
    const a = (i * 137.508) * Math.PI / 180;
    const r = 0.25 + ((i * 29) % 70) / 100;
    const y = (((i * 53) % 100) / 100) * 2 - 1;
    const speed = 0.25 + ((i * 17) % 40) / 100;
    return {{ a, r, y, speed, size: 2 + (i % 4) }};
  }});

  function project3D(x, y, z, rx, ry, cx, cy, scale) {{
    const cosY = Math.cos(ry), sinY = Math.sin(ry);
    const x1 = x * cosY - z * sinY;
    const z1 = x * sinY + z * cosY;
    const cosX = Math.cos(rx), sinX = Math.sin(rx);
    const y2 = y * cosX - z1 * sinX;
    const z2 = y * sinX + z1 * cosX;
    const fov = 3.2;
    const p = fov / (fov + z2 + 1.4);
    return [cx + x1 * scale * p, cy + y2 * scale * p, z2, p];
  }}

  function wrapLines(text, maxWidth, font) {{
    ctx.font = font;
    const words = String(text || "").split(/\\s+/).filter(Boolean);
    const lines = [];
    let current = "";
    for (const w of words) {{
      const test = current ? current + " " + w : w;
      if (ctx.measureText(test).width <= maxWidth) {{
        current = test;
      }} else {{
        if (current) lines.push(current);
        current = w;
      }}
    }}
    if (current) lines.push(current);
    return lines;
  }}

  function drawRoundedRect(x, y, w, h, r) {{
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }}

  function findSegment(t) {{
    const segs = META.segments;
    for (let i = 0; i < segs.length; i++) {{
      if (t <= segs[i].end || i === segs.length - 1) {{
        return {{ seg: segs[i], index: i }};
      }}
    }}
    return {{ seg: segs[0], index: 0 }};
  }}

  function renderFrame(tRaw) {{
    const dur = META.duration;
    const t = clamp(Number(tRaw) || 0, 0, dur);
    const accent = META.accent || "#38bdf8";

    // 1. Deep atmospheric background
    const bgGrad = ctx.createRadialGradient(
      W * 0.5, H * 0.36, 40, W * 0.5, H * 0.5, Math.max(W, H) * 0.85
    );
    bgGrad.addColorStop(0, "#102542");
    bgGrad.addColorStop(0.55, "#081224");
    bgGrad.addColorStop(1, "#040812");
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, W, H);

    // 2. Topographic orbital contour rings
    const cx = W * 0.5;
    const cy = activeAspect === "9:16" ? H * 0.38 : H * 0.46;
    const baseR = Math.min(W, H) * 0.28;
    ctx.save();
    for (let rIdx = 0; rIdx < 6; rIdx++) {{
      const pulse = Math.sin(t * 1.1 + rIdx * 0.7) * 10;
      const rx = baseR * (0.65 + rIdx * 0.24) + pulse;
      const ry = rx * (0.34 + 0.04 * Math.cos(t * 0.6 + rIdx));
      ctx.beginPath();
      ctx.ellipse(cx, cy, rx, ry, t * 0.08 * (rIdx % 2 === 0 ? 1 : -1), 0, Math.PI * 2);
      ctx.strokeStyle = rIdx % 2 === 0 ? "rgba(56, 189, 248, 0.14)" : "rgba(129, 140, 248, 0.10)";
      ctx.lineWidth = 2;
      ctx.stroke();
    }}
    ctx.restore();

    // 3. 3D Wireframe Polyhedron
    const rx = 0.45 + t * 0.35;
    const ry = t * 0.55;
    const projected = RAW_VERTS.map(([x, y, z]) =>
      project3D(x, y, z, rx, ry, cx, cy, baseR * 1.25)
    );

    ctx.save();
    ctx.shadowColor = accent;
    ctx.shadowBlur = 18;
    ctx.lineWidth = 2.5;
    for (const [a, b] of EDGES) {{
      const pa = projected[a];
      const pb = projected[b];
      const depthAlpha = clamp(0.18 + (pa[3] + pb[3]) * 0.35, 0.12, 0.78);
      ctx.strokeStyle = `rgba(56, 189, 248, ${{depthAlpha.toFixed(3)}})`;
      ctx.beginPath();
      ctx.moveTo(pa[0], pa[1]);
      ctx.lineTo(pb[0], pb[1]);
      ctx.stroke();
    }}
    for (const p of projected) {{
      ctx.fillStyle = "#e0f2fe";
      ctx.beginPath();
      ctx.arc(p[0], p[1], 4.5 * p[3], 0, Math.PI * 2);
      ctx.fill();
    }}
    ctx.restore();

    // 4. Floating data particles
    ctx.save();
    for (const pt of PARTICLES) {{
      const ang = pt.a + t * pt.speed;
      const px = cx + Math.cos(ang) * baseR * 1.45 * pt.r;
      const py = cy + Math.sin(ang * 0.7) * baseR * 0.9 + pt.y * 120;
      ctx.fillStyle = "rgba(186, 230, 253, 0.32)";
      ctx.beginPath();
      ctx.arc(px, py, pt.size, 0, Math.PI * 2);
      ctx.fill();
    }}
    ctx.restore();

    // 5. Active segment state & Shorts safe zone layout
    const {{ seg, index }} = findSegment(t);
    const segDur = Math.max(0.1, seg.end - seg.start);
    const segLocal = clamp((t - seg.start) / segDur, 0, 1);
    const enter = smoothstep(0.0, 0.16, segLocal);
    const exit = 1.0 - smoothstep(0.88, 1.0, segLocal);
    const alpha = clamp(enter * (index === META.segments.length - 1 ? 1.0 : exit + 0.15), 0, 1);
    const slideY = (1 - enter) * 28;

    const safeX = activeAspect === "9:16" ? 84 : 160;
    const safeTop = activeAspect === "9:16" ? 230 : 110;
    const safeBottom = activeAspect === "9:16" ? H - 250 : H - 120;
    const contentW = W - safeX * 2;

    // Top progress bar & beat indicator (inside safe zone)
    const barW = contentW;
    const barH = 10;
    ctx.save();
    drawRoundedRect(safeX, safeTop, barW, barH, 5);
    ctx.fillStyle = "rgba(255, 255, 255, 0.12)";
    ctx.fill();
    const totalProgress = clamp(t / Math.max(0.001, dur), 0, 1);
    drawRoundedRect(safeX, safeTop, Math.max(12, barW * totalProgress), barH, 5);
    ctx.fillStyle = accent;
    ctx.fill();

    // 5W1H pill badge
    const badgeY = safeTop + 34;
    ctx.font = "700 44px Inter, Segoe UI, Arial, sans-serif";
    const labelText = seg.label;
    const badgeW = Math.max(200, ctx.measureText(labelText).width + 64);
    const badgeH = 68;
    drawRoundedRect(safeX, badgeY, badgeW, badgeH, 18);
    ctx.fillStyle = seg.kind === "payoff" ? "rgba(16, 185, 129, 0.24)" : "rgba(56, 189, 248, 0.20)";
    ctx.fill();
    ctx.strokeStyle = seg.kind === "payoff" ? "#34d399" : accent;
    ctx.lineWidth = 2.5;
    ctx.stroke();
    ctx.fillStyle = "#f8fafc";
    ctx.textBaseline = "middle";
    ctx.fillText(labelText, safeX + 32, badgeY + badgeH * 0.52);

    // Dynamic data/counter callout pill on right
    const calloutText = String(seg.callout || "");
    const calloutW = Math.max(180, ctx.measureText(calloutText).width + 56);
    drawRoundedRect(W - safeX - calloutW, badgeY, calloutW, badgeH, 18);
    ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
    ctx.fill();
    ctx.strokeStyle = "rgba(248, 250, 252, 0.28)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = seg.kind === "payoff" ? "#34d399" : "#fde047";
    ctx.fillText(calloutText, W - safeX - calloutW + 28, badgeY + badgeH * 0.52);
    ctx.restore();

    // 6. Kinetic Typography Card in lower-middle safe zone (>= 44px font)
    ctx.save();
    ctx.globalAlpha = alpha;
    const headlineSize = activeAspect === "9:16" ? 64 : 58;
    const headlineFont = `800 ${{headlineSize}}px Inter, Segoe UI, Arial, sans-serif`;
    const lines = wrapLines(seg.text, contentW - 72, headlineFont);
    const lineH = headlineSize * 1.28;
    const cardH = Math.max(240, lines.length * lineH + 96);
    const baseCardY = (activeAspect === "9:16" ? H * 0.58 : H * 0.56) + slideY;
    const cardY = Math.min(safeBottom - cardH - 40, baseCardY);

    drawRoundedRect(safeX, cardY, contentW, cardH, 28);
    ctx.fillStyle = "rgba(6, 13, 28, 0.82)";
    ctx.fill();
    ctx.strokeStyle = seg.kind === "payoff"
      ? "rgba(52, 211, 153, 0.55)"
      : "rgba(56, 189, 248, 0.40)";
    ctx.lineWidth = 2.5;
    ctx.stroke();

    ctx.font = headlineFont;
    ctx.fillStyle = "#f8fafc";
    ctx.textBaseline = "top";
    ctx.shadowColor = "rgba(0, 0, 0, 0.65)";
    ctx.shadowBlur = 14;
    let textY = cardY + 48;
    for (const line of lines) {{
      ctx.fillText(line, safeX + 36, textY);
      textY += lineH;
    }}
    ctx.restore();

    // 7. Bottom curiosity question ticker (when in beats/payoff)
    if (seg.kind !== "hook") {{
      ctx.save();
      const qFont = "600 44px Inter, Segoe UI, Arial, sans-serif";
      ctx.font = qFont;
      ctx.fillStyle = "rgba(226, 232, 240, 0.72)";
      ctx.textBaseline = "bottom";
      const qLines = wrapLines(META.question, contentW, qFont);
      ctx.fillText(qLines[0] || META.question, safeX, safeBottom);
      ctx.restore();
    }}
  }}

  window.EXPLAINER_META = {{
    id: META.id,
    title: {title_json},
    duration: META.duration,
    aspect: activeAspect
  }};
  window.DUR = META.duration;
  window.seekTo = (t) => {{
    renderFrame(t);
  }};
  window.seekTo(0);
  window.READY = true;
}})();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")
    return out_html, total_duration
