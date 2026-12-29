"""Full-bleed 2D Vector Archetype & Palette Engine for Sketchbook2D.

Exports ``build_archetype_engine_js()`` returning raw JavaScript (standard syntax,
no doubled braces) containing:
  - ``STUDIO_PALETTES``: 8 curated cinematic color palettes.
  - ``drawVectorIcon``: 12 detailed multi-path Cubic Bezier vector icons.
  - ``renderArchetypeScene``: 12 distinct full-bleed animated scene renderers
    with strict safe-zone framing (y = 18%..74%), zero empty yellow circles,
    and zero corner badges.
"""

from __future__ import annotations

_ARCHETYPE_ENGINE_JS = r"""
const STUDIO_PALETTES = {
  sunset_amber: {
    bgTop: "#1F1326",
    bgBot: "#3B1D2A",
    accent: "#F59E0B",
    accent2: "#FB7185",
    surface: "rgba(42, 24, 46, 0.86)",
    ink: "#FFF7ED",
    muted: "#FDBA74",
    glow: "rgba(245, 158, 11, 0.34)",
  },
  blueprint_cyan: {
    bgTop: "#081C2E",
    bgBot: "#0F314D",
    accent: "#38BDF8",
    accent2: "#2DD4BF",
    surface: "rgba(12, 41, 66, 0.86)",
    ink: "#F0F9FF",
    muted: "#7DD3FC",
    glow: "rgba(56, 189, 248, 0.32)",
  },
  cosmos_indigo: {
    bgTop: "#0B0F29",
    bgBot: "#1E1B4B",
    accent: "#818CF8",
    accent2: "#F472B6",
    surface: "rgba(26, 24, 68, 0.86)",
    ink: "#EEF2FF",
    muted: "#A5B4FC",
    glow: "rgba(129, 140, 248, 0.34)",
  },
  emerald_forest: {
    bgTop: "#08201B",
    bgBot: "#123B2F",
    accent: "#34D399",
    accent2: "#A3E635",
    surface: "rgba(14, 52, 41, 0.86)",
    ink: "#ECFDF5",
    muted: "#6EE7B7",
    glow: "rgba(52, 211, 153, 0.30)",
  },
  crimson_alert: {
    bgTop: "#1F0B14",
    bgBot: "#3F1220",
    accent: "#FB7185",
    accent2: "#FBBF24",
    surface: "rgba(54, 16, 28, 0.86)",
    ink: "#FFF1F2",
    muted: "#FDA4AF",
    glow: "rgba(251, 113, 133, 0.34)",
  },
  warm_parchment: {
    bgTop: "#F5EFE2",
    bgBot: "#E6DAC3",
    accent: "#D97706",
    accent2: "#0D9488",
    surface: "rgba(255, 252, 244, 0.92)",
    ink: "#1E293B",
    muted: "#64748B",
    glow: "rgba(217, 119, 6, 0.24)",
  },
  deep_ocean: {
    bgTop: "#061527",
    bgBot: "#0C2D48",
    accent: "#22D3EE",
    accent2: "#60A5FA",
    surface: "rgba(10, 38, 64, 0.86)",
    ink: "#ECFEFF",
    muted: "#67E8F9",
    glow: "rgba(34, 211, 238, 0.32)",
  },
  royal_violet: {
    bgTop: "#190E2E",
    bgBot: "#2F1854",
    accent: "#C084FC",
    accent2: "#F59E0B",
    surface: "rgba(42, 21, 74, 0.86)",
    ink: "#FAF5FF",
    muted: "#D8B4FE",
    glow: "rgba(192, 132, 252, 0.32)",
  },
};

function _aeNum(val, fallback) {
  const n = Number(val);
  return Number.isFinite(n) ? n : fallback;
}

function _aeClamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, _aeNum(v, lo)));
}

function _aeLerp(a, b, u) {
  return a + (b - a) * _aeClamp(u, 0, 1);
}

function _aeEaseOutCubic(u) {
  const x = _aeClamp(u, 0, 1);
  return 1 - Math.pow(1 - x, 3);
}

function _aeEaseInOutCubic(u) {
  const x = _aeClamp(u, 0, 1);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

function _aeEaseOutBack(u) {
  const x = _aeClamp(u, 0, 1);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

function _aeStr(val, fallback) {
  if (val === null || val === undefined) return fallback;
  const s = String(val).trim();
  return s.length > 0 ? s : fallback;
}

function _aeAlpha(hexOrColor, alpha) {
  const a = _aeClamp(alpha, 0, 1);
  const s = String(hexOrColor || "#FFFFFF").trim();
  if (s.startsWith("#")) {
    let h = s.slice(1);
    if (h.length === 3) {
      h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    }
    if (h.length === 6) {
      const r = parseInt(h.slice(0, 2), 16);
      const g = parseInt(h.slice(2, 4), 16);
      const b = parseInt(h.slice(4, 6), 16);
      if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) {
        return `rgba(${r}, ${g}, ${b}, ${a})`;
      }
    }
  }
  return s;
}

function _aeFontFamily() {
  return '"Plus Jakarta Sans", "Be Vietnam Pro", "Noto Sans", system-ui, sans-serif';
}

function _aeRoundRect(ctx, x, y, w, h, r) {
  const rr = Math.max(0, Math.min(r, w * 0.5, h * 0.5));
  ctx.beginPath();
  if (typeof ctx.roundRect === "function") {
    ctx.roundRect(x, y, w, h, rr);
  } else {
    ctx.moveTo(x + rr, y);
    ctx.lineTo(x + w - rr, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
    ctx.lineTo(x + w, y + h - rr);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
    ctx.lineTo(x + rr, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
    ctx.lineTo(x, y + rr);
    ctx.quadraticCurveTo(x, y, x + rr, y);
    ctx.closePath();
  }
}

function _aeDrawText(ctx, text, x, y, opts) {
  const str = _aeStr(text, "");
  if (!str) return;
  const o = opts || {};
  const size = _aeNum(o.size, 22);
  const weight = o.weight || 700;
  const color = o.color || "#FFFFFF";
  const align = o.align || "center";
  const baseline = o.baseline || "middle";
  const maxWidth = o.maxWidth || 600;
  ctx.save();
  ctx.font = `${weight} ${size}px ${_aeFontFamily()}`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = baseline;
  if (o.alpha !== undefined) ctx.globalAlpha *= _aeClamp(o.alpha, 0, 1);
  ctx.fillText(str, x, y, maxWidth);
  ctx.restore();
}

function _aeWrapLines(ctx, text, maxWidth, fontSpec, maxLines) {
  const clean = _aeStr(text, "");
  if (!clean) return [];
  ctx.save();
  ctx.font = fontSpec;
  const words = clean.split(/\s+/);
  const lines = [];
  let line = "";
  for (let i = 0; i < words.length; i++) {
    const test = line ? `${line} ${words[i]}` : words[i];
    if (ctx.measureText(test).width <= maxWidth || !line) {
      line = test;
    } else {
      lines.push(line);
      line = words[i];
      if (maxLines && lines.length >= maxLines) break;
    }
  }
  if (line && (!maxLines || lines.length < maxLines)) {
    lines.push(line);
  }
  ctx.restore();
  return lines;
}

function _aeGetPalette(name) {
  if (name && STUDIO_PALETTES[name]) return STUDIO_PALETTES[name];
  return STUDIO_PALETTES.blueprint_cyan;
}

function _aeExtractItemText(item, fallback) {
  if (typeof item === "string") return _aeStr(item, fallback);
  if (item && typeof item === "object") {
    const title = _aeStr(item.label || item.title || item.step || item.era || "", "");
    const val = _aeStr(item.value || item.detail || item.text || "", "");
    if (title && val) return `${title}: ${val}`;
    if (title) return title;
    if (val) return val;
  }
  return fallback;
}

function _aeGetVisual(scene) {
  const s = scene && typeof scene === "object" ? scene : {};
  const v = s.visual && typeof s.visual === "object" ? s.visual : {};
  const rawCallouts = Array.isArray(v.callout_items) ? v.callout_items : [];
  const callouts = rawCallouts
    .map((it, idx) => _aeExtractItemText(it, `Key Factor ${idx + 1}`))
    .filter(Boolean);
  while (callouts.length < 3) {
    const fallbacks = ["Primary Structure", "Force & Leverage", "Energy Efficiency"];
    callouts.push(fallbacks[callouts.length]);
  }

  const rawSteps = Array.isArray(v.timeline_steps) ? v.timeline_steps : [];
  const steps = rawSteps
    .map((it, idx) => _aeExtractItemText(it, `Phase ${idx + 1}`))
    .filter(Boolean);
  while (steps.length < 3) {
    const fallbacks = ["Origin Stage", "Evolution Shift", "Peak Form"];
    steps.push(fallbacks[steps.length]);
  }

  return {
    archetype: _aeStr(v.visual_archetype || v.archetype, "anatomy_xray_callout"),
    paletteName: _aeStr(v.palette_mood || v.palette, "blueprint_cyan"),
    icon: _aeStr(v.subject_icon || v.icon, "trex").toLowerCase(),
    heroTitle: _aeStr(v.hero_title || s.caption_label, "Key Insight"),
    leftLabel: _aeStr(v.left_label, "Baseline"),
    leftValue: _aeStr(v.left_value, "1x"),
    rightLabel: _aeStr(v.right_label, "Peak Scale"),
    rightValue: _aeStr(v.right_value, "12x"),
    calloutItems: callouts.slice(0, 4),
    timelineSteps: steps.slice(0, 4),
    mythText: _aeStr(v.myth_text, "Common assumption misses the hidden mechanics."),
    factText: _aeStr(v.fact_text, "Evidence reveals an optimized biological design."),
    statNumber: _aeStr(v.stat_number, "12,800"),
    statUnit: _aeStr(v.stat_unit, "N BITE FORCE"),
  };
}

function _aeDrawBackdrop(ctx, W, H, pal, t, styleMode) {
  ctx.save();
  const grad = ctx.createLinearGradient(0, 0, W * 0.25, H);
  grad.addColorStop(0, pal.bgTop);
  grad.addColorStop(1, pal.bgBot);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);

  const glowX = W * (0.5 + 0.08 * Math.sin(t * 0.4));
  const glowY = H * 0.44;
  const rad = ctx.createRadialGradient(glowX, glowY, 10, glowX, glowY, Math.max(W, H) * 0.58);
  rad.addColorStop(0, pal.glow);
  rad.addColorStop(1, "rgba(0, 0, 0, 0)");
  ctx.fillStyle = rad;
  ctx.fillRect(0, 0, W, H);

  if (styleMode === "grid") {
    ctx.strokeStyle = _aeAlpha(pal.accent, 0.09);
    ctx.lineWidth = 1;
    const step = Math.round(Math.min(W, H) / 14);
    for (let x = 0; x < W; x += step) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, H);
      ctx.stroke();
    }
    for (let y = 0; y < H; y += step) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }
  } else {
    // Subtle drifting diamond/sparkle motes (never empty circles)
    ctx.fillStyle = _aeAlpha(pal.ink, 0.14);
    for (let i = 0; i < 14; i++) {
      const mx = ((i * 197.3 + t * (8 + (i % 4) * 3)) % (W + 40)) - 20;
      const my = ((i * 311.7 + Math.sin(t * 0.8 + i) * 18) % (H * 0.78)) + H * 0.12;
      const sz = 2.5 + (i % 3) * 1.5;
      ctx.beginPath();
      ctx.moveTo(mx, my - sz);
      ctx.lineTo(mx + sz * 0.7, my);
      ctx.lineTo(mx, my + sz);
      ctx.lineTo(mx - sz * 0.7, my);
      ctx.closePath();
      ctx.fill();
    }
  }
  ctx.restore();
}

function drawVectorIcon(ctx, iconName, cx, cy, size, color, accent, t) {
  const s = Math.max(16, _aeNum(size, 120));
  const u = s / 100;
  const col = color || "#F8FAFC";
  const acc = accent || "#38BDF8";
  const time = _aeNum(t, 0);
  const name = _aeStr(iconName, "bolt").toLowerCase();

  ctx.save();
  ctx.translate(_aeNum(cx, 0), _aeNum(cy, 0));
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  if (name === "trex") {
    const jawBob = Math.sin(time * 4.2) * 2.5 * u;
    // Full-body T-Rex silhouette with dorsal spikes, tail, hind leg & tiny arms
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(-48 * u, 16 * u);
    ctx.bezierCurveTo(-36 * u, 20 * u, -20 * u, 12 * u, -8 * u, 10 * u);
    ctx.bezierCurveTo(-6 * u, 26 * u, -12 * u, 38 * u, -4 * u, 44 * u);
    ctx.lineTo(8 * u, 44 * u);
    ctx.bezierCurveTo(6 * u, 32 * u, 8 * u, 20 * u, 10 * u, 10 * u);
    ctx.bezierCurveTo(18 * u, 8 * u, 24 * u, 2 * u, 28 * u, -8 * u);
    // Tiny arm
    ctx.lineTo(35 * u, -3 * u);
    ctx.lineTo(32 * u, 2 * u);
    ctx.lineTo(25 * u, -2 * u);
    // Neck & lower jaw
    ctx.bezierCurveTo(28 * u, -16 * u, 28 * u, -22 * u, 44 * u, -20 * u + jawBob);
    ctx.lineTo(42 * u, -24 * u + jawBob);
    ctx.lineTo(26 * u, -25 * u);
    // Upper jaw & snout
    ctx.lineTo(46 * u, -29 * u);
    ctx.bezierCurveTo(48 * u, -38 * u, 38 * u, -44 * u, 24 * u, -42 * u);
    ctx.bezierCurveTo(14 * u, -40 * u, 10 * u, -28 * u, 4 * u, -18 * u);
    // Back & tail
    ctx.bezierCurveTo(-12 * u, -14 * u, -32 * u, 2 * u, -48 * u, 16 * u);
    ctx.closePath();
    ctx.fill();

    // Dorsal ridge spikes
    ctx.fillStyle = acc;
    for (let i = 0; i < 5; i++) {
      const sx = (-28 + i * 9) * u;
      const sy = (-2 - i * 4.5) * u;
      ctx.beginPath();
      ctx.moveTo(sx - 3 * u, sy + 2 * u);
      ctx.lineTo(sx, sy - 7 * u);
      ctx.lineTo(sx + 3.5 * u, sy + 1 * u);
      ctx.closePath();
      ctx.fill();
    }

    // Teeth & Eye
    ctx.fillStyle = "#FFFFFF";
    for (let k = 0; k < 4; k++) {
      const tx = (29 + k * 4.2) * u;
      ctx.beginPath();
      ctx.moveTo(tx, -29 * u);
      ctx.lineTo(tx + 1.6 * u, -24.5 * u);
      ctx.lineTo(tx + 3.2 * u, -29 * u);
      ctx.closePath();
      ctx.fill();
    }
    ctx.beginPath();
    ctx.arc(28 * u, -36 * u, 2.5 * u, 0, Math.PI * 2);
    ctx.fill();
  } else if (name === "skull") {
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(-26 * u, 6 * u);
    ctx.bezierCurveTo(-36 * u, -16 * u, -28 * u, -44 * u, 0, -44 * u);
    ctx.bezierCurveTo(28 * u, -44 * u, 36 * u, -16 * u, 26 * u, 6 * u);
    ctx.bezierCurveTo(22 * u, 16 * u, 18 * u, 20 * u, 18 * u, 32 * u);
    ctx.lineTo(-18 * u, 32 * u);
    ctx.bezierCurveTo(-18 * u, 20 * u, -22 * u, 16 * u, -26 * u, 6 * u);
    ctx.closePath();
    ctx.fill();

    // Eye sockets & nasal cavity
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.ellipse(-12 * u, -8 * u, 8 * u, 9 * u, -0.15, 0, Math.PI * 2);
    ctx.ellipse(12 * u, -8 * u, 8 * u, 9 * u, 0.15, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.moveTo(0, 2 * u);
    ctx.lineTo(-5 * u, 13 * u);
    ctx.lineTo(5 * u, 13 * u);
    ctx.closePath();
    ctx.fill();

    // Articulated teeth
    ctx.strokeStyle = acc;
    ctx.lineWidth = 2.4 * u;
    for (let i = -2; i <= 2; i++) {
      ctx.beginPath();
      ctx.moveTo(i * 6 * u, 21 * u);
      ctx.lineTo(i * 6 * u, 31 * u);
      ctx.stroke();
    }
  } else if (name === "brain") {
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(0, -34 * u);
    ctx.bezierCurveTo(-24 * u, -38 * u, -42 * u, -18 * u, -36 * u, 4 * u);
    ctx.bezierCurveTo(-34 * u, 20 * u, -16 * u, 26 * u, -4 * u, 24 * u);
    ctx.lineTo(-4 * u, 36 * u);
    ctx.lineTo(6 * u, 36 * u);
    ctx.lineTo(6 * u, 24 * u);
    ctx.bezierCurveTo(20 * u, 26 * u, 36 * u, 18 * u, 38 * u, 0);
    ctx.bezierCurveTo(40 * u, -20 * u, 24 * u, -38 * u, 0, -34 * u);
    ctx.closePath();
    ctx.fill();

    // Gyri folds
    ctx.strokeStyle = acc;
    ctx.lineWidth = 3 * u;
    ctx.beginPath();
    ctx.moveTo(0, -32 * u);
    ctx.lineTo(0, 22 * u);
    ctx.moveTo(-22 * u, -14 * u);
    ctx.bezierCurveTo(-10 * u, -22 * u, -8 * u, -4 * u, -20 * u, 4 * u);
    ctx.moveTo(22 * u, -14 * u);
    ctx.bezierCurveTo(10 * u, -22 * u, 8 * u, -4 * u, 20 * u, 4 * u);
    ctx.stroke();
  } else if (name === "gear") {
    const drawCog = (gx, gy, rOuter, rInner, teeth, rot, fillC, holeC) => {
      ctx.save();
      ctx.translate(gx, gy);
      ctx.rotate(rot);
      ctx.fillStyle = fillC;
      ctx.beginPath();
      const step = (Math.PI * 2) / teeth;
      for (let i = 0; i < teeth; i++) {
        const a0 = i * step;
        const a1 = a0 + step * 0.22;
        const a2 = a0 + step * 0.48;
        const a3 = a0 + step * 0.72;
        if (i === 0) ctx.moveTo(Math.cos(a0) * rInner, Math.sin(a0) * rInner);
        ctx.lineTo(Math.cos(a1) * rOuter, Math.sin(a1) * rOuter);
        ctx.lineTo(Math.cos(a2) * rOuter, Math.sin(a2) * rOuter);
        ctx.lineTo(Math.cos(a3) * rInner, Math.sin(a3) * rInner);
      }
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = holeC;
      ctx.beginPath();
      ctx.arc(0, 0, rInner * 0.44, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    };
    drawCog(-10 * u, -6 * u, 30 * u, 22 * u, 8, time * 0.9, col, acc);
    drawCog(22 * u, 20 * u, 20 * u, 14 * u, 6, -time * 1.2 + 0.3, acc, col);
  } else if (name === "wave") {
    const shift = Math.sin(time * 2.6) * 4 * u;
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(-44 * u, 26 * u);
    ctx.bezierCurveTo(-36 * u, -24 * u, -4 * u, -42 * u, 20 * u, -22 * u + shift);
    ctx.bezierCurveTo(32 * u, -12 * u, 22 * u, 4 * u, 8 * u, -2 * u + shift);
    ctx.bezierCurveTo(0, -6 * u, 4 * u, 14 * u, 44 * u, 18 * u);
    ctx.lineTo(44 * u, 34 * u);
    ctx.lineTo(-44 * u, 34 * u);
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = acc;
    ctx.lineWidth = 3.5 * u;
    ctx.beginPath();
    ctx.moveTo(-34 * u, 22 * u);
    ctx.bezierCurveTo(-18 * u, -10 * u, 2 * u, -20 * u, 18 * u, -10 * u + shift);
    ctx.stroke();
  } else if (name === "rocket") {
    const flicker = Math.sin(time * 18) * 4 * u;
    // Exhaust flame
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.moveTo(-10 * u, 24 * u);
    ctx.bezierCurveTo(-12 * u, 38 * u, 0, 48 * u + flicker, 0, 48 * u + flicker);
    ctx.bezierCurveTo(0, 48 * u + flicker, 12 * u, 38 * u, 10 * u, 24 * u);
    ctx.closePath();
    ctx.fill();

    // Fins
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.moveTo(-14 * u, 6 * u);
    ctx.lineTo(-30 * u, 26 * u);
    ctx.lineTo(-12 * u, 22 * u);
    ctx.closePath();
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(14 * u, 6 * u);
    ctx.lineTo(30 * u, 26 * u);
    ctx.lineTo(12 * u, 22 * u);
    ctx.closePath();
    ctx.fill();

    // Fuselage
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(0, -44 * u);
    ctx.bezierCurveTo(22 * u, -22 * u, 20 * u, 8 * u, 12 * u, 24 * u);
    ctx.lineTo(-12 * u, 24 * u);
    ctx.bezierCurveTo(-20 * u, 8 * u, -22 * u, -22 * u, 0, -44 * u);
    ctx.closePath();
    ctx.fill();

    // Porthole
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.arc(0, -10 * u, 8 * u, 0, Math.PI * 2);
    ctx.fill();
  } else if (name === "globe") {
    ctx.strokeStyle = col;
    ctx.lineWidth = 3.2 * u;
    ctx.beginPath();
    ctx.arc(0, 0, 36 * u, 0, Math.PI * 2);
    ctx.stroke();

    // Meridians & parallels
    ctx.beginPath();
    ctx.ellipse(0, 0, 18 * u, 36 * u, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-36 * u, 0);
    ctx.lineTo(36 * u, 0);
    ctx.moveTo(-30 * u, -16 * u);
    ctx.bezierCurveTo(-10 * u, -12 * u, 10 * u, -12 * u, 30 * u, -16 * u);
    ctx.moveTo(-30 * u, 16 * u);
    ctx.bezierCurveTo(-10 * u, 12 * u, 10 * u, 12 * u, 30 * u, 16 * u);
    ctx.stroke();

    // Orbital ring
    ctx.strokeStyle = acc;
    ctx.lineWidth = 3 * u;
    ctx.beginPath();
    ctx.ellipse(0, 0, 46 * u, 14 * u, -0.32 + Math.sin(time) * 0.05, 0, Math.PI * 2);
    ctx.stroke();
  } else if (name === "dna") {
    const phase = time * 2.2;
    ctx.lineWidth = 3.5 * u;
    for (let i = -3; i <= 3; i++) {
      const y = i * 11 * u;
      const xOff = Math.sin(phase + i * 0.7) * 22 * u;
      ctx.strokeStyle = _aeAlpha(acc, 0.75);
      ctx.beginPath();
      ctx.moveTo(-xOff, y);
      ctx.lineTo(xOff, y);
      ctx.stroke();
    }
    ctx.strokeStyle = col;
    ctx.lineWidth = 4.2 * u;
    ctx.beginPath();
    for (let i = -3; i <= 3; i++) {
      const y = i * 11 * u;
      const x = Math.sin(phase + i * 0.7) * 22 * u;
      if (i === -3) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.strokeStyle = acc;
    ctx.beginPath();
    for (let i = -3; i <= 3; i++) {
      const y = i * 11 * u;
      const x = -Math.sin(phase + i * 0.7) * 22 * u;
      if (i === -3) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  } else if (name === "prism") {
    // Incoming white beam
    ctx.strokeStyle = col;
    ctx.lineWidth = 4 * u;
    ctx.beginPath();
    ctx.moveTo(-46 * u, 8 * u);
    ctx.lineTo(-10 * u, -4 * u);
    ctx.stroke();

    // Refracted spectrum rays
    const rays = ["#F87171", "#FBBF24", "#34D399", "#38BDF8", "#A78BFA"];
    for (let i = 0; i < rays.length; i++) {
      ctx.strokeStyle = rays[i];
      ctx.lineWidth = 3 * u;
      ctx.beginPath();
      ctx.moveTo(10 * u, -2 * u + i * 2 * u);
      ctx.lineTo(46 * u, (-14 + i * 9) * u);
      ctx.stroke();
    }

    // Crystal triangle
    ctx.fillStyle = _aeAlpha(acc, 0.28);
    ctx.strokeStyle = col;
    ctx.lineWidth = 3.5 * u;
    ctx.beginPath();
    ctx.moveTo(0, -38 * u);
    ctx.lineTo(32 * u, 28 * u);
    ctx.lineTo(-32 * u, 28 * u);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (name === "train") {
    // Sleek locomotive body
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(-42 * u, 16 * u);
    ctx.lineTo(-42 * u, -14 * u);
    ctx.bezierCurveTo(-42 * u, -22 * u, -34 * u, -24 * u, -20 * u, -24 * u);
    ctx.lineTo(14 * u, -24 * u);
    ctx.bezierCurveTo(32 * u, -24 * u, 44 * u, -4 * u, 44 * u, 16 * u);
    ctx.closePath();
    ctx.fill();

    // Windshield & stripe
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.moveTo(12 * u, -18 * u);
    ctx.lineTo(28 * u, -14 * u);
    ctx.lineTo(34 * u, -2 * u);
    ctx.lineTo(12 * u, -2 * u);
    ctx.closePath();
    ctx.fill();

    // Wheels
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.arc(-24 * u, 24 * u, 8 * u, 0, Math.PI * 2);
    ctx.arc(0, 24 * u, 8 * u, 0, Math.PI * 2);
    ctx.arc(24 * u, 24 * u, 8 * u, 0, Math.PI * 2);
    ctx.fill();
  } else if (name === "castle") {
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.rect(-34 * u, -16 * u, 16 * u, 50 * u);
    ctx.rect(-18 * u, -4 * u, 36 * u, 38 * u);
    ctx.rect(18 * u, -16 * u, 16 * u, 50 * u);
    ctx.fill();

    // Battlements & roofs
    ctx.fillStyle = acc;
    ctx.beginPath();
    ctx.moveTo(-38 * u, -16 * u);
    ctx.lineTo(-26 * u, -38 * u);
    ctx.lineTo(-14 * u, -16 * u);
    ctx.moveTo(14 * u, -16 * u);
    ctx.lineTo(26 * u, -38 * u);
    ctx.lineTo(38 * u, -16 * u);
    ctx.fill();

    // Arched gate
    ctx.beginPath();
    ctx.moveTo(-10 * u, 34 * u);
    ctx.lineTo(-10 * u, 14 * u);
    ctx.arc(0, 14 * u, 10 * u, Math.PI, 0);
    ctx.lineTo(10 * u, 34 * u);
    ctx.closePath();
    ctx.fill();
  } else {
    // bolt (default high-voltage lightning bolt)
    const pulse = 1 + Math.sin(time * 8) * 0.04;
    ctx.scale(pulse, pulse);
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(8 * u, -44 * u);
    ctx.lineTo(-24 * u, 4 * u);
    ctx.lineTo(-2 * u, 4 * u);
    ctx.lineTo(-12 * u, 44 * u);
    ctx.lineTo(26 * u, -6 * u);
    ctx.lineTo(4 * u, -6 * u);
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = acc;
    ctx.lineWidth = 3 * u;
    ctx.stroke();
  }

  ctx.restore();
}

function _renderDramaticScaleCompare(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const enter = _aeEaseOutCubic(sceneLocal / 0.55);
  const topY = H * 0.20;
  const botY = H * 0.72;
  const midY = (topY + botY) * 0.5;
  const stageH = botY - topY;

  // Architectural scale grid lines
  ctx.save();
  ctx.strokeStyle = _aeAlpha(pal.muted, 0.22);
  ctx.lineWidth = 1.5;
  for (let i = 0; i <= 5; i++) {
    const gy = _aeLerp(topY, botY - stageH * 0.14, i / 5);
    ctx.beginPath();
    ctx.moveTo(W * 0.08, gy);
    ctx.lineTo(W * 0.92, gy);
    ctx.stroke();
  }

  // Baseline floor
  const floorY = botY - stageH * 0.14;
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(W * 0.08, floorY);
  ctx.lineTo(W * 0.92, floorY);
  ctx.stroke();

  // Giant hero silhouette on left/center-left vs tiny reference on right
  const heroX = isPortrait ? W * 0.34 : W * 0.32;
  const refX = isPortrait ? W * 0.72 : W * 0.68;
  const heroSize = Math.min(W * 0.44, stageH * 0.64) * enter;
  const refSize = heroSize * 0.26;

  drawVectorIcon(
    ctx, v.icon, heroX, floorY - heroSize * 0.46, heroSize, pal.accent, pal.accent2, t
  );
  drawVectorIcon(ctx, "bolt", refX, floorY - refSize * 0.55, refSize, pal.ink, pal.muted, t);

  // Animated laser measuring bars
  const barProg = _aeEaseOutCubic((sceneLocal - 0.15) / 0.5);
  const heroTop = floorY - heroSize * 0.88;
  const refTop = floorY - refSize * 0.95;

  ctx.strokeStyle = pal.accent2;
  ctx.lineWidth = 2.5;
  ctx.setLineDash([8, 6]);
  ctx.beginPath();
  ctx.moveTo(heroX - heroSize * 0.45, _aeLerp(floorY, heroTop, barProg));
  ctx.lineTo(heroX - heroSize * 0.45, floorY);
  ctx.moveTo(refX + refSize * 0.8, _aeLerp(floorY, refTop, barProg));
  ctx.lineTo(refX + refSize * 0.8, floorY);
  ctx.stroke();
  ctx.setLineDash([]);

  // Comparison cards at bottom of safe stage
  const cardW = isPortrait ? W * 0.39 : W * 0.28;
  const cardH = isPortrait ? 104 : 92;
  const cardY = floorY + 14;

  const drawCard = (cx, label, val, borderC) => {
    ctx.save();
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = borderC;
    ctx.lineWidth = 2.5;
    _aeRoundRect(ctx, cx - cardW * 0.5, cardY, cardW, cardH, 16);
    ctx.fill();
    ctx.stroke();
    _aeDrawText(ctx, label.toUpperCase(), cx, cardY + 28, {
      size: isPortrait ? 18 : 16,
      weight: 700,
      color: pal.muted,
      maxWidth: cardW - 20,
    });
    _aeDrawText(ctx, val, cx, cardY + 66, {
      size: isPortrait ? 30 : 28,
      weight: 900,
      color: pal.ink,
      maxWidth: cardW - 20,
    });
    ctx.restore();
  };

  drawCard(heroX, v.leftLabel, v.leftValue, pal.accent);
  drawCard(refX, v.rightLabel, v.rightValue, pal.accent2);

  // Ratio badge in upper-right of stage
  const badgeX = isPortrait ? W * 0.72 : W * 0.68;
  const badgeY = midY - stageH * 0.22;
  ctx.fillStyle = pal.accent2;
  _aeRoundRect(ctx, badgeX - 78, badgeY - 24, 156, 48, 24);
  ctx.fill();
  _aeDrawText(ctx, `${v.leftValue} vs ${v.rightValue}`, badgeX, badgeY, {
    size: 20,
    weight: 900,
    color: "#0F172A",
    maxWidth: 140,
  });
  ctx.restore();
}

function _renderAnatomyXrayCallout(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const enter = _aeEaseOutCubic(sceneLocal / 0.5);
  const cx = W * 0.5;
  const cy = isPortrait ? H * 0.39 : H * 0.44;
  const frameR = Math.min(W, H) * (isPortrait ? 0.24 : 0.20);

  ctx.save();
  // Glowing X-ray cutaway frame
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 3;
  ctx.fillStyle = _aeAlpha(pal.surface, 0.72);
  _aeRoundRect(ctx, cx - frameR, cy - frameR, frameR * 2, frameR * 2, 26);
  ctx.fill();
  ctx.stroke();

  // Animated scanline sweep inside X-ray box
  const scanY = cy - frameR + ((t * 90) % (frameR * 2));
  ctx.strokeStyle = _aeAlpha(pal.accent2, 0.55);
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(cx - frameR + 10, scanY);
  ctx.lineTo(cx + frameR - 10, scanY);
  ctx.stroke();

  drawVectorIcon(ctx, v.icon, cx, cy, frameR * 1.35 * enter, pal.ink, pal.accent, t);

  // 3 animated leader lines + callout cards
  const items = v.calloutItems.slice(0, 3);
  const cardW = isPortrait ? W * 0.27 : W * 0.23;
  const cardH = isPortrait ? 84 : 78;

  for (let i = 0; i < items.length; i++) {
    const prog = _aeEaseOutCubic((sceneLocal - 0.15 - i * 0.12) / 0.38);
    if (prog <= 0.01) continue;
    let tx, ty, ax, ay;
    if (isPortrait) {
      tx = W * (0.2 + i * 0.3);
      ty = H * 0.65;
      ax = cx + (i - 1) * frameR * 0.55;
      ay = cy + frameR * 0.55;
    } else {
      const isRight = i !== 0;
      tx = isRight ? W * 0.80 : W * 0.20;
      ty = i === 0 ? H * 0.44 : i === 1 ? H * 0.31 : H * 0.58;
      ax = cx + (isRight ? frameR * 0.72 : -frameR * 0.72);
      ay = cy + (i === 1 ? -frameR * 0.4 : i === 2 ? frameR * 0.4 : 0);
    }

    ctx.save();
    ctx.globalAlpha = prog;
    ctx.strokeStyle = pal.accent2;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(_aeLerp(ax, tx, prog), _aeLerp(ay, ty, prog));
    ctx.stroke();

    ctx.fillStyle = pal.accent2;
    ctx.beginPath();
    ctx.arc(ax, ay, 5, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 2;
    _aeRoundRect(ctx, tx - cardW * 0.5, ty - cardH * 0.5, cardW, cardH, 14);
    ctx.fill();
    ctx.stroke();

    const fontSpec = `700 ${isPortrait ? 17 : 18}px ${_aeFontFamily()}`;
    const lines = _aeWrapLines(ctx, items[i], cardW - 18, fontSpec, 2);
    for (let li = 0; li < lines.length; li++) {
      _aeDrawText(ctx, lines[li], tx, ty + (li - (lines.length - 1) * 0.5) * 22, {
        size: isPortrait ? 17 : 18,
        weight: 700,
        color: pal.ink,
        maxWidth: cardW - 18,
      });
    }
    ctx.restore();
  }
  ctx.restore();
}

function _renderPhysicsFulcrumBalance(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const cx = W * 0.5;
  const pivotY = H * 0.54;
  const tilt = Math.sin(t * 1.6) * 0.16 * _aeEaseOutCubic(sceneLocal / 0.5);
  const beamW = isPortrait ? W * 0.72 : W * 0.56;

  ctx.save();
  // Center-of-gravity vertical dashed guide
  ctx.strokeStyle = _aeAlpha(pal.muted, 0.35);
  ctx.setLineDash([6, 6]);
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(cx, H * 0.24);
  ctx.lineTo(cx, H * 0.68);
  ctx.stroke();
  ctx.setLineDash([]);

  // Fulcrum triangle
  ctx.fillStyle = pal.accent;
  ctx.beginPath();
  ctx.moveTo(cx, pivotY);
  ctx.lineTo(cx - 46, pivotY + 68);
  ctx.lineTo(cx + 46, pivotY + 68);
  ctx.closePath();
  ctx.fill();

  // Tilting beam + weighted blocks
  ctx.save();
  ctx.translate(cx, pivotY);
  ctx.rotate(tilt);

  ctx.fillStyle = pal.ink;
  _aeRoundRect(ctx, -beamW * 0.5, -10, beamW, 20, 10);
  ctx.fill();

  const boxW = isPortrait ? 160 : 190;
  const boxH = 92;
  const leftX = -beamW * 0.36;
  const rightX = beamW * 0.36;

  const drawWeight = (wx, label, val, fillC) => {
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = fillC;
    ctx.lineWidth = 3;
    _aeRoundRect(ctx, wx - boxW * 0.5, -boxH - 12, boxW, boxH, 16);
    ctx.fill();
    ctx.stroke();
    _aeDrawText(ctx, label, wx, -boxH * 0.62 - 12, {
      size: 18,
      weight: 700,
      color: pal.muted,
      maxWidth: boxW - 20,
    });
    _aeDrawText(ctx, val, wx, -boxH * 0.28 - 12, {
      size: 26,
      weight: 900,
      color: pal.ink,
      maxWidth: boxW - 20,
    });
  };

  drawWeight(leftX, v.leftLabel, v.leftValue, pal.accent);
  drawWeight(rightX, v.rightLabel, v.rightValue, pal.accent2);
  ctx.restore();

  // Force vector arrows
  const arrowPulse = 10 * Math.sin(t * 3.5);
  ctx.strokeStyle = pal.accent2;
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(cx - beamW * 0.36, H * 0.27);
  ctx.lineTo(cx - beamW * 0.36, H * 0.35 + arrowPulse);
  ctx.moveTo(cx + beamW * 0.36, H * 0.35 - arrowPulse);
  ctx.lineTo(cx + beamW * 0.36, H * 0.27);
  ctx.stroke();
  ctx.restore();
}

function _renderEnergyTradeoffBars(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const enter = _aeEaseOutCubic(sceneLocal / 0.55);
  const tubeW = isPortrait ? 120 : 140;
  const tubeH = H * 0.36;
  const topY = H * 0.26;
  const lx = isPortrait ? W * 0.28 : W * 0.32;
  const rx = isPortrait ? W * 0.72 : W * 0.68;

  const flow = 0.25 + 0.55 * _aeEaseInOutCubic((Math.sin(t * 1.4) + 1) * 0.5);
  const leftFill = (1 - flow * 0.65) * enter;
  const rightFill = (0.28 + flow * 0.68) * enter;

  ctx.save();
  // Connecting curved energy pipe
  ctx.strokeStyle = _aeAlpha(pal.accent, 0.45);
  ctx.lineWidth = 18;
  ctx.beginPath();
  ctx.moveTo(lx + tubeW * 0.5, topY + tubeH * 0.72);
  ctx.bezierCurveTo(
    W * 0.5, topY + tubeH * 0.92,
    W * 0.5, topY + tubeH * 0.52,
    rx - tubeW * 0.5, topY + tubeH * 0.72
  );
  ctx.stroke();

  // Flowing energy particles along pipe
  for (let i = 0; i < 6; i++) {
    const u = ((t * 0.75 + i / 6) % 1);
    const px = _aeLerp(lx + tubeW * 0.5, rx - tubeW * 0.5, u);
    const py = topY + tubeH * 0.72 + Math.sin(u * Math.PI * 2) * 26;
    ctx.fillStyle = pal.accent2;
    ctx.beginPath();
    ctx.arc(px, py, 6, 0, Math.PI * 2);
    ctx.fill();
  }

  const drawTube = (tx, fillFrac, label, val, barColor) => {
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = _aeAlpha(pal.ink, 0.4);
    ctx.lineWidth = 3;
    _aeRoundRect(ctx, tx - tubeW * 0.5, topY, tubeW, tubeH, 24);
    ctx.fill();
    ctx.stroke();

    const fillH = Math.max(16, (tubeH - 12) * _aeClamp(fillFrac, 0.05, 0.96));
    ctx.fillStyle = barColor;
    _aeRoundRect(ctx, tx - tubeW * 0.5 + 6, topY + tubeH - fillH - 6, tubeW - 12, fillH, 18);
    ctx.fill();

    _aeDrawText(ctx, label, tx, topY + tubeH + 34, {
      size: 20,
      weight: 700,
      color: pal.muted,
      maxWidth: tubeW + 60,
    });
    _aeDrawText(ctx, val, tx, topY + tubeH + 66, {
      size: 28,
      weight: 900,
      color: pal.ink,
      maxWidth: tubeW + 60,
    });
  };

  drawTube(lx, leftFill, v.leftLabel, v.leftValue, pal.accent);
  drawTube(rx, rightFill, v.rightLabel, v.rightValue, pal.accent2);
  ctx.restore();
}

function _renderPackActionDiagram(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const cx = W * 0.5;
  const cy = isPortrait ? H * 0.41 : H * 0.44;
  const orbitR = Math.min(W, H) * (isPortrait ? 0.24 : 0.20);

  ctx.save();
  // Expanding danger radar rings
  for (let r = 0; r < 3; r++) {
    const phase = (t * 0.6 + r * 0.33) % 1;
    ctx.strokeStyle = _aeAlpha(pal.accent2, (1 - phase) * 0.55);
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(cx, cy, orbitR * (0.35 + phase * 0.85), 0, Math.PI * 2);
    ctx.stroke();
  }

  // Central target
  drawVectorIcon(ctx, "skull", cx, cy, orbitR * 0.55, pal.ink, pal.accent2, t);

  // 3 orbiting silhouettes + impact flashes
  for (let i = 0; i < 3; i++) {
    const ang = t * 0.85 + (i * Math.PI * 2) / 3;
    const ax = cx + Math.cos(ang) * orbitR;
    const ay = cy + Math.sin(ang) * orbitR * 0.82;

    ctx.strokeStyle = _aeAlpha(pal.accent, 0.65);
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 6]);
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(cx, cy);
    ctx.stroke();
    ctx.setLineDash([]);

    drawVectorIcon(ctx, v.icon, ax, ay, orbitR * 0.46, pal.accent, pal.accent2, t + i);
  }

  // Bottom comparison badges
  const badgeY = H * 0.67;
  const bw = isPortrait ? W * 0.38 : W * 0.28;
  const drawBadge = (bx, lbl, val, c) => {
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = c;
    ctx.lineWidth = 2.5;
    _aeRoundRect(ctx, bx - bw * 0.5, badgeY - 36, bw, 72, 16);
    ctx.fill();
    ctx.stroke();
    _aeDrawText(ctx, `${lbl}: ${val}`, bx, badgeY, {
      size: 20,
      weight: 800,
      color: pal.ink,
      maxWidth: bw - 20,
    });
  };
  drawBadge(isPortrait ? W * 0.28 : W * 0.33, v.leftLabel, v.leftValue, pal.accent);
  drawBadge(isPortrait ? W * 0.72 : W * 0.67, v.rightLabel, v.rightValue, pal.accent2);
  ctx.restore();
}

function _renderTimelineEvolution(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const steps = v.timelineSteps.slice(0, 4);
  const count = steps.length;
  const startX = W * 0.14;
  const endX = W * 0.86;
  const baseY = H * 0.45;
  const amp = isPortrait ? 48 : 38;

  ctx.save();
  // Curved glowing timeline track
  ctx.strokeStyle = _aeAlpha(pal.muted, 0.38);
  ctx.lineWidth = 6;
  ctx.beginPath();
  for (let i = 0; i <= 40; i++) {
    const u = i / 40;
    const x = _aeLerp(startX, endX, u);
    const y = baseY + Math.sin(u * Math.PI * 2) * amp;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();

  // Traveling spark
  const sparkU = _aeClamp((sceneLocal * 0.32) % 1, 0, 1);
  const sx = _aeLerp(startX, endX, sparkU);
  const sy = baseY + Math.sin(sparkU * Math.PI * 2) * amp;
  ctx.fillStyle = pal.accent2;
  ctx.beginPath();
  ctx.arc(sx, sy, 10, 0, Math.PI * 2);
  ctx.fill();

  const cardW = isPortrait ? W * 0.24 : W * 0.18;
  const cardH = 88;
  for (let i = 0; i < count; i++) {
    const u = count === 1 ? 0.5 : i / (count - 1);
    const nx = _aeLerp(startX, endX, u);
    const ny = baseY + Math.sin(u * Math.PI * 2) * amp;
    const lit = sparkU >= u - 0.08 || sceneLocal > 0.3 + i * 0.25;

    ctx.fillStyle = lit ? pal.accent : pal.surface;
    ctx.strokeStyle = pal.ink;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(nx, ny, 16, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    const dir = i % 2 === 0 ? -1 : 1;
    const cy = ny + dir * (isPortrait ? 86 : 78);
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = lit ? pal.accent2 : _aeAlpha(pal.muted, 0.4);
    ctx.lineWidth = 2;
    _aeRoundRect(ctx, nx - cardW * 0.5, cy - cardH * 0.5, cardW, cardH, 14);
    ctx.fill();
    ctx.stroke();

    const stepFont = `700 ${isPortrait ? 16 : 17}px ${_aeFontFamily()}`;
    const lines = _aeWrapLines(ctx, steps[i], cardW - 16, stepFont, 2);
    for (let li = 0; li < lines.length; li++) {
      _aeDrawText(ctx, lines[li], nx, cy + (li - (lines.length - 1) * 0.5) * 20, {
        size: isPortrait ? 16 : 17,
        weight: 700,
        color: pal.ink,
        maxWidth: cardW - 16,
      });
    }
  }
  ctx.restore();
}

function _renderSplitMythVsFact(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const enter = _aeEaseOutCubic(sceneLocal / 0.45);
  const topY = H * 0.19;
  const botY = H * 0.73;
  const midY = (topY + botY) * 0.5;
  const slashOff = isPortrait ? 32 : 56;

  ctx.save();
  // Left Myth panel (cool dark navy)
  ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
  ctx.beginPath();
  ctx.moveTo(W * 0.06, topY);
  ctx.lineTo(W * 0.5 + slashOff, topY);
  ctx.lineTo(W * 0.5 - slashOff, botY);
  ctx.lineTo(W * 0.06, botY);
  ctx.closePath();
  ctx.fill();

  // Right Fact panel (warm gold/emerald tint)
  ctx.fillStyle = _aeAlpha(pal.surface, 0.94);
  ctx.beginPath();
  ctx.moveTo(W * 0.5 + slashOff, topY);
  ctx.lineTo(W * 0.94, topY);
  ctx.lineTo(W * 0.94, botY);
  ctx.lineTo(W * 0.5 - slashOff, botY);
  ctx.closePath();
  ctx.fill();

  // Glowing divider slash
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(W * 0.5 + slashOff, topY);
  ctx.lineTo(W * 0.5 - slashOff, botY);
  ctx.stroke();

  // Animated red X on left
  const lx = W * 0.27;
  const rx = W * 0.73;
  const iconY = topY + (botY - topY) * 0.26;
  ctx.strokeStyle = "#F43F5E";
  ctx.lineWidth = 10;
  ctx.lineCap = "round";
  const xs = 30 * enter;
  ctx.beginPath();
  ctx.moveTo(lx - xs, iconY - xs);
  ctx.lineTo(lx + xs, iconY + xs);
  ctx.moveTo(lx + xs, iconY - xs);
  ctx.lineTo(lx - xs, iconY + xs);
  ctx.stroke();

  // Animated emerald checkmark on right
  ctx.strokeStyle = "#10B981";
  ctx.beginPath();
  ctx.moveTo(rx - 32 * enter, iconY + 4);
  ctx.lineTo(rx - 6 * enter, iconY + 28 * enter);
  ctx.lineTo(rx + 36 * enter, iconY - 26 * enter);
  ctx.stroke();

  _aeDrawText(ctx, "MYTH", lx, iconY + 62, { size: 22, weight: 900, color: "#FB7185" });
  _aeDrawText(ctx, "FACT", rx, iconY + 62, { size: 22, weight: 900, color: "#34D399" });

  const textW = isPortrait ? W * 0.34 : W * 0.32;
  const splitFont = `700 ${isPortrait ? 19 : 21}px ${_aeFontFamily()}`;
  const mythLines = _aeWrapLines(ctx, v.mythText, textW, splitFont, 4);
  for (let i = 0; i < mythLines.length; i++) {
    _aeDrawText(ctx, mythLines[i], lx, midY + 48 + i * 28, {
      size: isPortrait ? 19 : 21,
      weight: 700,
      color: "#E2E8F0",
      maxWidth: textW,
    });
  }

  const factLines = _aeWrapLines(ctx, v.factText, textW, splitFont, 4);
  for (let i = 0; i < factLines.length; i++) {
    _aeDrawText(ctx, factLines[i], rx, midY + 48 + i * 28, {
      size: isPortrait ? 19 : 21,
      weight: 700,
      color: pal.ink,
      maxWidth: textW,
    });
  }
  ctx.restore();
}

function _renderMicroZoomLens(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const cx = W * 0.5 + Math.sin(t * 1.1) * 28;
  const cy = isPortrait ? H * 0.40 : H * 0.44;
  const lensR = Math.min(W, H) * (isPortrait ? 0.21 : 0.19);

  ctx.save();
  // Background icon silhouette
  drawVectorIcon(ctx, v.icon, W * 0.5, cy, lensR * 1.7, _aeAlpha(pal.muted, 0.35), pal.accent, t);

  // Clipped magnifying lens interior (animated energy waves + muscle/gear detail)
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, lensR, 0, Math.PI * 2);
  ctx.clip();

  ctx.fillStyle = pal.bgTop;
  ctx.fillRect(cx - lensR, cy - lensR, lensR * 2, lensR * 2);

  for (let k = -3; k <= 3; k++) {
    ctx.strokeStyle = k % 2 === 0 ? pal.accent : pal.accent2;
    ctx.lineWidth = 4;
    ctx.beginPath();
    for (let x = -lensR; x <= lensR; x += 12) {
      const wy = cy + k * 24 + Math.sin(x * 0.04 + t * 3 + k) * 10;
      if (x === -lensR) ctx.moveTo(cx + x, wy);
      else ctx.lineTo(cx + x, wy);
    }
    ctx.stroke();
  }
  drawVectorIcon(ctx, v.icon, cx, cy, lensR * 1.15, pal.ink, pal.accent2, t);
  ctx.restore();

  // Lens rim, handle & glass reflection glare
  ctx.strokeStyle = pal.ink;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.arc(cx, cy, lensR, 0, Math.PI * 2);
  ctx.stroke();

  ctx.strokeStyle = _aeAlpha("#FFFFFF", 0.45);
  ctx.lineWidth = 5;
  ctx.beginPath();
  ctx.arc(cx, cy, lensR * 0.84, -2.5, -1.6);
  ctx.stroke();

  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 14;
  ctx.beginPath();
  ctx.moveTo(cx + lensR * 0.72, cy + lensR * 0.72);
  ctx.lineTo(cx + lensR * 1.25, cy + lensR * 1.25);
  ctx.stroke();

  // Bottom callout tags
  const tags = v.calloutItems.slice(0, 3);
  const tagW = isPortrait ? W * 0.27 : W * 0.22;
  for (let i = 0; i < tags.length; i++) {
    const tx = W * (0.2 + i * 0.3);
    const ty = H * 0.67;
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 2;
    _aeRoundRect(ctx, tx - tagW * 0.5, ty - 26, tagW, 52, 14);
    ctx.fill();
    ctx.stroke();
    _aeDrawText(ctx, tags[i], tx, ty, {
      size: 16,
      weight: 700,
      color: pal.ink,
      maxWidth: tagW - 16,
    });
  }
  ctx.restore();
}

function _renderWorldMapRadar(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const cx = W * 0.5;
  const cy = H * 0.43;
  const mapW = W * 0.82;
  const mapH = H * 0.36;

  ctx.save();
  // Stylized vector continents
  ctx.fillStyle = _aeAlpha(pal.accent, 0.22);
  ctx.strokeStyle = _aeAlpha(pal.accent, 0.55);
  ctx.lineWidth = 2;
  const continents = [
    [cx - mapW * 0.28, cy - mapH * 0.12, mapW * 0.18, mapH * 0.26],
    [cx + mapW * 0.04, cy - mapH * 0.18, mapW * 0.24, mapH * 0.24],
    [cx + mapW * 0.22, cy + mapH * 0.16, mapW * 0.14, mapH * 0.18],
  ];
  for (let i = 0; i < continents.length; i++) {
    const c = continents[i];
    _aeRoundRect(ctx, c[0] - c[2] * 0.5, c[1] - c[3] * 0.5, c[2], c[3], 24);
    ctx.fill();
    ctx.stroke();
  }

  // Sweeping radar beam
  const radarR = Math.min(mapW, mapH) * 0.46;
  const ang = t * 1.4;
  ctx.strokeStyle = _aeAlpha(pal.accent2, 0.4);
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(cx, cy, radarR, 0, Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = _aeAlpha(pal.accent2, 0.16);
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  ctx.arc(cx, cy, radarR, ang, ang + 0.55);
  ctx.closePath();
  ctx.fill();

  // Travel arc connecting 2 pinned locations
  const p1x = cx - mapW * 0.24;
  const p1y = cy - mapH * 0.06;
  const p2x = cx + mapW * 0.22;
  const p2y = cy + mapH * 0.06;

  ctx.strokeStyle = pal.accent2;
  ctx.lineWidth = 3.5;
  ctx.setLineDash([10, 8]);
  ctx.beginPath();
  ctx.moveTo(p1x, p1y);
  ctx.quadraticCurveTo(cx, cy - mapH * 0.36, p2x, p2y);
  ctx.stroke();
  ctx.setLineDash([]);

  const drawPin = (px, py, lbl, val) => {
    const pulse = 10 + Math.sin(t * 4) * 4;
    ctx.strokeStyle = pal.accent2;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(px, py, pulse, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = pal.accent2;
    ctx.beginPath();
    ctx.arc(px, py, 6, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 2;
    _aeRoundRect(ctx, px - 92, py + 22, 184, 62, 14);
    ctx.fill();
    ctx.stroke();
    _aeDrawText(ctx, lbl, px, py + 42, { size: 15, weight: 700, color: pal.muted, maxWidth: 164 });
    _aeDrawText(ctx, val, px, py + 66, { size: 20, weight: 900, color: pal.ink, maxWidth: 164 });
  };
  drawPin(p1x, p1y, v.leftLabel, v.leftValue);
  drawPin(p2x, p2y, v.rightLabel, v.rightValue);
  ctx.restore();
}

function _renderStepProcessPipeline(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const steps = v.timelineSteps.slice(0, 3);
  const cardW = isPortrait ? W * 0.68 : W * 0.24;
  const cardH = isPortrait ? 118 : 168;

  ctx.save();
  for (let i = 0; i < 3; i++) {
    const cx = isPortrait ? W * 0.5 : W * (0.20 + i * 0.30);
    const cy = isPortrait ? H * (0.29 + i * 0.17) : H * 0.45;
    const enter = _aeEaseOutBack((sceneLocal - i * 0.14) / 0.4);

    if (i < 2) {
      const nx = isPortrait ? W * 0.5 : W * (0.20 + (i + 1) * 0.30);
      const ny = isPortrait ? H * (0.29 + (i + 1) * 0.17) : H * 0.45;
      ctx.strokeStyle = _aeAlpha(pal.accent, 0.5);
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(nx, ny);
      ctx.stroke();

      const tokU = (t * 0.8 + i * 0.3) % 1;
      ctx.fillStyle = pal.accent2;
      ctx.beginPath();
      ctx.arc(_aeLerp(cx, nx, tokU), _aeLerp(cy, ny, tokU), 8, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(enter, enter);
    ctx.fillStyle = pal.surface;
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 3;
    _aeRoundRect(ctx, -cardW * 0.5, -cardH * 0.5, cardW, cardH, 20);
    ctx.fill();
    ctx.stroke();

    drawVectorIcon(ctx, "gear", -cardW * 0.34, 0, 44, pal.accent, pal.accent2, t + i);
    _aeDrawText(ctx, `STEP ${i + 1}`, 16, -22, { size: 15, weight: 800, color: pal.accent2 });
    const lines = _aeWrapLines(ctx, steps[i], cardW * 0.62, `700 18px ${_aeFontFamily()}`, 2);
    for (let li = 0; li < lines.length; li++) {
      _aeDrawText(ctx, lines[li], 16, 8 + li * 22, {
        size: 18,
        weight: 700,
        color: pal.ink,
        maxWidth: cardW * 0.62,
      });
    }
    ctx.restore();
  }
  ctx.restore();
}

function _renderKineticStatSpotlight(ctx, v, pal, W, H, t, sceneLocal, voiceAmp, isPortrait) {
  const cx = W * 0.5;
  const cy = H * 0.44;
  const amp = _aeClamp(voiceAmp, 0, 1);
  const countU = _aeEaseOutCubic(sceneLocal / 0.85);
  const ringR = Math.min(W, H) * (isPortrait ? 0.25 : 0.22);

  ctx.save();
  // Volumetric spotlight cone
  const cone = ctx.createLinearGradient(cx, H * 0.14, cx, H * 0.72);
  cone.addColorStop(0, _aeAlpha(pal.accent, 0.34));
  cone.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = cone;
  ctx.beginPath();
  ctx.moveTo(cx - 40, H * 0.14);
  ctx.lineTo(cx + 40, H * 0.14);
  ctx.lineTo(cx + ringR * 1.6, H * 0.72);
  ctx.lineTo(cx - ringR * 1.6, H * 0.72);
  ctx.closePath();
  ctx.fill();

  // Rotating orbital progress rings
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.arc(cx, cy, ringR, t * 0.7, t * 0.7 + Math.PI * 1.45 * countU);
  ctx.stroke();

  ctx.strokeStyle = pal.accent2;
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.arc(cx, cy, ringR * 0.84, -t * 0.9, -t * 0.9 + Math.PI * 1.25 * countU);
  ctx.stroke();

  // Animated count-up number if numeric
  const rawNum = v.statNumber;
  const parsed = parseFloat(rawNum.replace(/[^0-9.]/g, ""));
  let displayNum = rawNum;
  if (Number.isFinite(parsed) && parsed > 0) {
    const val = Math.round(parsed * countU);
    displayNum = val.toLocaleString("en-US");
  }

  _aeDrawText(ctx, displayNum, cx, cy - 12, {
    size: isPortrait ? 64 : 72,
    weight: 900,
    color: pal.ink,
    maxWidth: ringR * 1.65,
  });
  _aeDrawText(ctx, v.statUnit.toUpperCase(), cx, cy + 40, {
    size: isPortrait ? 20 : 22,
    weight: 800,
    color: pal.accent2,
    maxWidth: ringR * 1.5,
  });

  // Audio-reactive equalizer bars at base of stage
  const barCount = 15;
  const eqY = H * 0.68;
  for (let i = 0; i < barCount; i++) {
    const bx = cx + (i - (barCount - 1) * 0.5) * 20;
    const bh = 12 + (0.25 + amp * 0.75) * (18 + Math.abs(Math.sin(t * 7 + i * 0.8)) * 34);
    ctx.fillStyle = i % 2 === 0 ? pal.accent : pal.accent2;
    _aeRoundRect(ctx, bx - 5, eqY - bh, 10, bh, 5);
    ctx.fill();
  }
  ctx.restore();
}

function _renderEpicPayoffHorizon(ctx, v, pal, W, H, t, sceneLocal, isPortrait) {
  const enter = _aeEaseOutCubic(sceneLocal / 0.6);
  const horY = H * 0.56;
  const cx = W * 0.5;

  ctx.save();
  // Rising volumetric sunbeams
  ctx.fillStyle = _aeAlpha(pal.accent, 0.14);
  for (let i = -2; i <= 2; i++) {
    ctx.beginPath();
    ctx.moveTo(cx, horY);
    ctx.lineTo(cx + i * 160 - 50, H * 0.18);
    ctx.lineTo(cx + i * 160 + 50, H * 0.18);
    ctx.closePath();
    ctx.fill();
  }

  // Layered parallax mountain ridges
  const drawRidge = (yOff, amp, freq, fillC) => {
    ctx.fillStyle = fillC;
    ctx.beginPath();
    ctx.moveTo(0, H * 0.74);
    for (let x = 0; x <= W; x += 40) {
      const y = horY + yOff - Math.abs(Math.sin(x * freq + t * 0.12)) * amp;
      ctx.lineTo(x, y);
    }
    ctx.lineTo(W, H * 0.74);
    ctx.closePath();
    ctx.fill();
  };
  drawRidge(12, 95, 0.0045, _aeAlpha(pal.accent2, 0.25));
  drawRidge(48, 65, 0.0065, _aeAlpha(pal.bgBot, 0.92));

  // Hero crest icon
  drawVectorIcon(ctx, v.icon, cx, H * 0.36, Math.min(W, H) * 0.18 * enter, pal.ink, pal.accent, t);

  // Glowing takeaway banner
  const banW = isPortrait ? W * 0.80 : W * 0.56;
  const banH = 84;
  const banY = H * 0.63;
  ctx.fillStyle = pal.surface;
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 3;
  _aeRoundRect(ctx, cx - banW * 0.5, banY - banH * 0.5, banW, banH, 20);
  ctx.fill();
  ctx.stroke();

  _aeDrawText(ctx, v.heroTitle, cx, banY, {
    size: isPortrait ? 24 : 26,
    weight: 900,
    color: pal.ink,
    maxWidth: banW - 36,
  });
  ctx.restore();
}

function renderArchetypeScene(ctx, scene, W, H, t, sceneLocal, p, voiceAmp, isPortrait) {
  if (!ctx) return;
  const safeW = Math.max(100, _aeNum(W, 1080));
  const safeH = Math.max(100, _aeNum(H, 1920));
  const safeT = _aeNum(t, 0);
  const safeLocal = Math.max(0, _aeNum(sceneLocal, 0));
  const safeAmp = _aeClamp(voiceAmp, 0, 1);
  const portrait = Boolean(isPortrait);

  const v = _aeGetVisual(scene);
  const pal = _aeGetPalette(v.paletteName);

  ctx.save();
  const useGrid =
    v.archetype === "dramatic_scale_compare" ||
    v.archetype === "anatomy_xray_callout" ||
    v.archetype === "world_map_radar";
  _aeDrawBackdrop(ctx, safeW, safeH, pal, safeT, useGrid ? "grid" : "motes");

  switch (v.archetype) {
    case "dramatic_scale_compare":
      _renderDramaticScaleCompare(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "anatomy_xray_callout":
      _renderAnatomyXrayCallout(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "physics_fulcrum_balance":
      _renderPhysicsFulcrumBalance(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "energy_tradeoff_bars":
      _renderEnergyTradeoffBars(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "pack_action_diagram":
      _renderPackActionDiagram(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "timeline_evolution":
      _renderTimelineEvolution(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "split_myth_vs_fact":
      _renderSplitMythVsFact(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "micro_zoom_lens":
      _renderMicroZoomLens(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "world_map_radar":
      _renderWorldMapRadar(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "step_process_pipeline":
      _renderStepProcessPipeline(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    case "kinetic_stat_spotlight":
      _renderKineticStatSpotlight(ctx, v, pal, safeW, safeH, safeT, safeLocal, safeAmp, portrait);
      break;
    case "epic_payoff_horizon":
      _renderEpicPayoffHorizon(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
    default:
      _renderAnatomyXrayCallout(ctx, v, pal, safeW, safeH, safeT, safeLocal, portrait);
      break;
  }
  ctx.restore();
}
"""


def build_archetype_engine_js() -> str:
    """Return raw JS with STUDIO_PALETTES, drawVectorIcon, and renderArchetypeScene."""
    return _ARCHETYPE_ENGINE_JS.strip() + "\n"
