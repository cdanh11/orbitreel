"""Deterministic Week 1 experiment templates (P3 Galton, A1 Binary Search, V1 Brachistochrone)."""

from __future__ import annotations

import hashlib
import json
import math
import random
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.core.config import get_settings
from app.render.algorithm_race import _load_font


def _encode_frames_to_mp4(
    frames: list[Image.Image],
    out_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
) -> tuple[str, float]:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    for frame in frames:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {stderr_bytes.decode(errors='ignore')}")
    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    duration_s = round(len(frames) / max(1, fps), 2)
    return sha256, duration_s


def render_p3_galton(
    spec: dict[str, Any],
    seed: int,
    video_path: Path,
    proof_path: Path,
) -> dict[str, Any]:
    """Simulate 12-row Galton board with 5,000 balls and render proof-locked video."""
    rows = int(spec.get("rows", 12))
    balls = int(spec.get("balls", 5000))
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 12.0))
    total_frames = max(6, int(round(duration_s * fps)))

    rng = random.Random(seed)
    bins = [0] * (rows + 1)
    for _ in range(balls):
        pos = sum(1 for _ in range(rows) if rng.random() >= 0.5)
        bins[pos] += 1

    center_idx = rows // 2
    center_pct = round(100.0 * bins[center_idx] / max(1, balls), 1)
    theory_center_pct = round(100.0 * math.comb(rows, center_idx) / (2**rows), 1)
    rendered_labels = {
        "title": "GALTON BOARD",
        "balls": f"{balls:,} balls · {rows} rows",
        "center_pct": f"{center_pct:.1f}%",
        "theory_pct": f"Theory {theory_center_pct:.1f}%",
    }

    proof = {
        "template": "p3_galton",
        "seed": seed,
        "rows": rows,
        "balls": balls,
        "bins": bins,
        "center_bin_pct": center_pct,
        "theory_center_pct": theory_center_pct,
        "rendered_labels": rendered_labels,
    }
    proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")

    f_title = _load_font(max(18, width // 18), bold=True)
    f_sub = _load_font(max(12, width // 34), bold=True)
    f_stat = _load_font(max(14, width // 24), bold=True)

    max_bin = max(bins) or 1
    frames: list[Image.Image] = []
    for f_idx in range(total_frames):
        progress = min(1.0, (f_idx + 1) / max(1, int(total_frames * 0.85)))
        img = Image.new("RGB", (width, height), (10, 14, 24))
        draw = ImageDraw.Draw(img)

        draw.text(
            (width // 2, int(height * 0.10)),
            rendered_labels["title"],
            fill=(248, 250, 252),
            font=f_title,
            anchor="mm",
        )
        draw.text(
            (width // 2, int(height * 0.16)),
            rendered_labels["balls"],
            fill=(56, 189, 248),
            font=f_sub,
            anchor="mm",
        )

        # Draw histogram bars scaled by progress
        chart_x0 = int(width * 0.08)
        chart_x1 = int(width * 0.92)
        chart_y1 = int(height * 0.78)
        chart_h = int(height * 0.42)
        bar_w = max(4, (chart_x1 - chart_x0) // len(bins) - 4)
        for i, count in enumerate(bins):
            bx0 = chart_x0 + i * ((chart_x1 - chart_x0) // len(bins)) + 2
            bh = int((count * progress / max_bin) * chart_h)
            col = (16, 185, 129) if i == center_idx else (59, 130, 246)
            draw.rectangle([bx0, chart_y1 - bh, bx0 + bar_w, chart_y1], fill=col)

        draw.text(
            (width // 2, int(height * 0.86)),
            f"Center: {rendered_labels['center_pct']} ({rendered_labels['theory_pct']})",
            fill=(16, 185, 129),
            font=f_stat,
            anchor="mm",
        )
        frames.append(img)

    sha256, actual_dur = _encode_frames_to_mp4(
        frames, video_path, width=width, height=height, fps=fps
    )
    return {
        "duration_s": actual_dur,
        "content_sha256": sha256,
        "proof": proof,
        "dna": {"concept_key": "p3_galton_board", "mode": "p3_galton"},
    }


def render_a1_binary_search(
    spec: dict[str, Any],
    seed: int,
    video_path: Path,
    proof_path: Path,
) -> dict[str, Any]:
    """Simulate Binary Search vs Linear Search on N=1,000,000 items."""
    n = int(spec.get("n", 1_000_000))
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 12.0))
    total_frames = max(6, int(round(duration_s * fps)))

    rng = random.Random(seed)
    target = rng.randint(1, n)
    lo, hi = 1, n
    trace: list[dict[str, int]] = []
    found_target = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        trace.append({"step": len(trace) + 1, "lo": lo, "hi": hi, "mid": mid})
        if mid == target:
            found_target = mid
            break
        if mid < target:
            lo = mid + 1
        else:
            hi = mid - 1

    binary_steps = len(trace)
    linear_steps = target
    rendered_labels = {
        "title": "1 IN 1,000,000",
        "binary_steps": f"{binary_steps} guesses",
        "linear_steps": f"Linear: {linear_steps:,}",
    }

    proof = {
        "template": "a1_binary_search",
        "seed": seed,
        "n": n,
        "target": target,
        "found_target": found_target,
        "binary_steps": binary_steps,
        "linear_steps": linear_steps,
        "trace": trace,
        "rendered_labels": rendered_labels,
    }
    proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")

    f_title = _load_font(max(18, width // 18), bold=True)
    f_sub = _load_font(max(12, width // 34), bold=True)
    f_stat = _load_font(max(14, width // 24), bold=True)

    frames: list[Image.Image] = []
    for f_idx in range(total_frames):
        step_idx = min(len(trace) - 1, int((f_idx / max(1, total_frames - 1)) * len(trace)))
        cur = trace[step_idx]
        img = Image.new("RGB", (width, height), (11, 15, 25))
        draw = ImageDraw.Draw(img)

        draw.text(
            (width // 2, int(height * 0.10)),
            rendered_labels["title"],
            fill=(248, 250, 252),
            font=f_title,
            anchor="mm",
        )
        draw.text(
            (width // 2, int(height * 0.16)),
            f"Target #{target:,}",
            fill=(56, 189, 248),
            font=f_sub,
            anchor="mm",
        )

        bar_x0, bar_x1 = int(width * 0.08), int(width * 0.92)
        bar_y0, bar_y1 = int(height * 0.42), int(height * 0.48)
        draw.rectangle([bar_x0, bar_y0, bar_x1, bar_y1], fill=(30, 41, 59))
        span_x0 = bar_x0 + int((cur["lo"] / n) * (bar_x1 - bar_x0))
        span_x1 = max(span_x0 + 4, bar_x0 + int((cur["hi"] / n) * (bar_x1 - bar_x0)))
        draw.rectangle([span_x0, bar_y0, span_x1, bar_y1], fill=(16, 185, 129))

        draw.text(
            (width // 2, int(height * 0.62)),
            f"Binary Search: {rendered_labels['binary_steps']}",
            fill=(16, 185, 129),
            font=f_stat,
            anchor="mm",
        )
        draw.text(
            (width // 2, int(height * 0.70)),
            rendered_labels["linear_steps"],
            fill=(248, 113, 113),
            font=f_sub,
            anchor="mm",
        )
        frames.append(img)

    sha256, actual_dur = _encode_frames_to_mp4(
        frames, video_path, width=width, height=height, fps=fps
    )
    return {
        "duration_s": actual_dur,
        "content_sha256": sha256,
        "proof": proof,
        "dna": {"concept_key": "a1_binary_search", "mode": "a1_binary_search"},
    }


def _solve_cycloid_params(dx: float, dy: float) -> tuple[float, float]:
    """Solve x = R(theta - sin(theta)), y = R(1 - cos(theta)) for (R, theta)."""
    lo, hi = 1e-4, 2.0 * math.pi - 1e-4
    target_ratio = dx / max(1e-9, dy)
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        ratio = (mid - math.sin(mid)) / max(1e-12, 1.0 - math.cos(mid))
        if ratio < target_ratio:
            lo = mid
        else:
            hi = mid
    theta = 0.5 * (lo + hi)
    radius = dy / max(1e-12, 1.0 - math.cos(theta))
    return radius, theta


def render_v1_brachistochrone(
    spec: dict[str, Any],
    seed: int,
    video_path: Path,
    proof_path: Path,
) -> dict[str, Any]:
    """Compute frictionless Brachistochrone vs Straight Ramp times and render video."""
    dx_m = float(spec.get("dx_m", 2.0))
    dy_m = float(spec.get("dy_m", 1.0))
    g = 9.81
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 12.0))
    total_frames = max(6, int(round(duration_s * fps)))

    radius, theta_end = _solve_cycloid_params(dx_m, dy_m)
    cycloid_time_s = round(math.sqrt(radius / g) * theta_end, 2)
    straight_len = math.hypot(dx_m, dy_m)
    straight_time_s = round(math.sqrt((2.0 * straight_len * straight_len) / (g * dy_m)), 2)

    rendered_labels = {
        "title": "BRACHISTOCHRONE",
        "cycloid_time": f"{cycloid_time_s:.2f}s",
        "straight_time": f"{straight_time_s:.2f}s",
    }
    proof = {
        "template": "v1_brachistochrone",
        "seed": seed,
        "dx_m": dx_m,
        "dy_m": dy_m,
        "g": g,
        "cycloid_time_s": cycloid_time_s,
        "straight_time_s": straight_time_s,
        "rendered_labels": rendered_labels,
    }
    proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")

    f_title = _load_font(max(18, width // 18), bold=True)
    f_sub = _load_font(max(12, width // 34), bold=True)
    f_stat = _load_font(max(14, width // 24), bold=True)

    x0, y0 = int(width * 0.14), int(height * 0.30)
    x1, y1 = int(width * 0.86), int(height * 0.62)
    cyc_pts = [
        (
            x0
            + int(
                ((radius * ((i / 40.0 * theta_end) - math.sin(i / 40.0 * theta_end))) / dx_m)
                * (x1 - x0)
            ),
            y0 + int(((radius * (1.0 - math.cos(i / 40.0 * theta_end))) / dy_m) * (y1 - y0)),
        )
        for i in range(41)
    ]

    frames: list[Image.Image] = []
    for f_idx in range(total_frames):
        t_sim = (f_idx / max(1, total_frames - 1)) * straight_time_s
        img = Image.new("RGB", (width, height), (12, 16, 28))
        draw = ImageDraw.Draw(img)

        draw.text(
            (width // 2, int(height * 0.10)),
            rendered_labels["title"],
            fill=(248, 250, 252),
            font=f_title,
            anchor="mm",
        )
        draw.text(
            (width // 2, int(height * 0.16)),
            f"{dx_m:.1f}m across · {dy_m:.1f}m drop",
            fill=(56, 189, 248),
            font=f_sub,
            anchor="mm",
        )

        # Straight ramp & cycloid ramp
        draw.line([(x0, y0), (x1, y1)], fill=(248, 113, 113), width=4)
        draw.line(cyc_pts, fill=(16, 185, 129), width=5)

        p_str = min(1.0, (t_sim / max(0.01, straight_time_s)) ** 2)
        sx = int(x0 + p_str * (x1 - x0))
        sy = int(y0 + p_str * (y1 - y0))
        draw.ellipse([sx - 10, sy - 10, sx + 10, sy + 10], fill=(248, 113, 113))

        p_cyc = min(1.0, t_sim / max(0.01, cycloid_time_s))
        c_idx = min(len(cyc_pts) - 1, int(p_cyc * (len(cyc_pts) - 1)))
        cx, cy = cyc_pts[c_idx]
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=(16, 185, 129))

        draw.text(
            (width // 2, int(height * 0.76)),
            (
                f"Cycloid: {rendered_labels['cycloid_time']}  vs  "
                f"Straight: {rendered_labels['straight_time']}"
            ),
            fill=(16, 185, 129),
            font=f_stat,
            anchor="mm",
        )
        frames.append(img)

    sha256, actual_dur = _encode_frames_to_mp4(
        frames, video_path, width=width, height=height, fps=fps
    )
    return {
        "duration_s": actual_dur,
        "content_sha256": sha256,
        "proof": proof,
        "dna": {"concept_key": "v1_brachistochrone", "mode": "v1_brachistochrone"},
    }
