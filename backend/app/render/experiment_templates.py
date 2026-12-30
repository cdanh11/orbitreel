"""Deterministic 4-beat Week 1 experiment templates (P3, A1, V1) with JP/EN fonts."""

from __future__ import annotations

import hashlib
import json
import math
import random
import subprocess
import tempfile
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.core.paths import FONT_DIR

_LOCALIZED_DEFAULTS: dict[str, dict[str, dict[str, Any]]] = {
    "p3_galton": {
        "en": {
            "title": "Where will 5,000 balls land?",
            "hook": "Every bounce is a 50/50 coin flip.\nThe pile is NOT random.",
            "choices": ["A. Evenly", "B. Center", "C. Edges"],
            "answer_label": "Answer: B · Center",
            "explanation": "There are far more paths to the middle than to the edges.",
            "balls_word": "Balls",
            "countdown_label": "Lock your guess",
        },
        "ja": {
            "title": "5000個の玉はどこに集まる？",
            "hook": "左右はランダム。\nなのに形は決まる。",
            "choices": ["A. 均等", "B. 中央", "C. 両端"],
            "answer_label": "正解: B · 中央",
            "explanation": "端よりも中央へ向かう道のほうが、ずっと多いからです。",
            "balls_word": "玉",
            "countdown_label": "予想してみよう",
        },
    },
    "a1_binary_search": {
        "en": {
            "title": "Find 1 in 1,000,000",
            "hook": "Higher or lower.\nHow many guesses?",
            "choices": ["A. 20", "B. 1,000", "C. 500,000"],
            "answer_label": "Answer: A · 20 guesses",
            "explanation": "Each guess halves the range, so 20 guesses are enough for a million.",
            "guess_word": "Guess",
            "too_high": "Too High ↓",
            "too_low": "Too Low ↑",
            "found": "FOUND!",
            "linear_word": "Linear",
            "countdown_label": "Lock your guess",
        },
        "ja": {
            "title": "100万個から1つ探すのに何回？",
            "hook": "「大きい」か「小さい」だけ。\n何回で当たる？",
            "choices": ["A. 20回", "B. 1,000回", "C. 50万回"],
            "answer_label": "正解: A · 20回",
            "explanation": "1回ごとに候補が半分になるので、100万個でも20回で足ります。",
            "guess_word": "予想",
            "too_high": "大きすぎ ↓",
            "too_low": "小さすぎ ↑",
            "found": "発見！",
            "linear_word": "順番探し",
            "countdown_label": "予想してみよう",
        },
    },
    "v1_brachistochrone": {
        "en": {
            "title": "Which ramp wins?",
            "hook": "Three ramps.\nSame start, same finish.",
            "choices": ["A. Straight", "B. Cycloid", "C. Equal"],
            "answer_label": "Answer: B · Cycloid",
            "explanation": "The curve drops steeply first and gains speed early. No friction.",
            "slow_motion": "SLOW MOTION",
            "straight_word": "Straight",
            "cycloid_word": "Cycloid",
            "steep_word": "Steep Drop",
            "countdown_label": "Lock your guess",
        },
        "ja": {
            "title": "一番速い坂はどれ？",
            "hook": "スタートもゴールも同じ3本の坂。\nどれが最速？",
            "choices": ["A. 直線", "B. 曲線", "C. 同時"],
            "answer_label": "正解: B · 曲線",
            "explanation": "曲線は最初に急降下して早く加速します（摩擦なし）。",
            "slow_motion": "スローモーション",
            "straight_word": "直線",
            "cycloid_word": "サイクロイド曲線",
            "steep_word": "急降下",
            "countdown_label": "予想してみよう",
        },
    },
}


def _norm_lang(lang: str | None) -> str:
    val = (lang or "en").strip().lower()
    if val.startswith("ja"):
        return "ja"
    return "en"


@lru_cache(maxsize=128)
def _load_lang_font(
    size: int, language: str = "en", bold: bool = True
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    lang = _norm_lang(language)
    if lang == "ja":
        candidates = [
            r"C:\Windows\Fonts\YuGothB.ttc" if bold else r"C:\Windows\Fonts\YuGothM.ttc",
            r"C:\Windows\Fonts\YuGothM.ttc",
            r"C:\Windows\Fonts\msgothic.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        ]
    else:
        candidates = [
            str(FONT_DIR / ("BeVietnamPro-Bold.ttf" if bold else "BeVietnamPro-Regular.ttf")),
            r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Wrap text cleanly for both space-separated (EN) and CJK (JA) strings."""
    lines: list[str] = []
    for raw_para in (text or "").splitlines():
        para = raw_para.strip()
        if not para:
            continue
        if " " in para and not any(ord(c) > 0x3000 for c in para):
            words = para.split(" ")
            cur = ""
            for w in words:
                cand = f"{cur} {w}".strip()
                if draw.textlength(cand, font=font) <= max_width:
                    cur = cand
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
        else:
            cur = ""
            for ch in para:
                cand = cur + ch
                if draw.textlength(cand, font=font) <= max_width:
                    cur = cand
                else:
                    if cur:
                        lines.append(cur)
                    cur = ch
            if cur:
                lines.append(cur)
    return lines or [""]


def _draw_wrapped(
    draw: ImageDraw.ImageDraw,
    x_center: int,
    y_top: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    max_width: int,
    line_gap: int = 8,
) -> int:
    lines = _wrap_text(draw, text, font, max_width)
    y = y_top
    for ln in lines:
        bbox = draw.textbbox((0, 0), ln, font=font)
        lh = max(16, bbox[3] - bbox[1])
        draw.text((x_center, y + lh // 2), ln, fill=fill, font=font, anchor="mm")
        y += lh + line_gap
    return y


def _secondary_font_px(width: int) -> int:
    """Secondary text font size (>= 44px at width=1080)."""
    return max(14, int(round(width * 44 / 1080)))


def _title_font_px(width: int) -> int:
    """Primary title font size scaled from 62px at width=1080."""
    return max(20, int(round(width * 62 / 1080)))


def _safe_bounds(width: int, height: int) -> tuple[int, int, int, int, int]:
    sx0 = int(width * 0.055)
    sx1 = int(width * 0.85)
    sy0 = int(height * 0.08)
    sy1 = int(height * 0.82)
    cx = (sx0 + sx1) // 2
    return sx0, sx1, sy0, sy1, cx


def _draw_beat_hook(
    draw: ImageDraw.ImageDraw,
    *,
    width: int,
    height: int,
    lang: str,
    title: str,
    hook: str,
    recorded_texts: set[str],
) -> None:
    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    max_w = (sx1 - sx0) - 40
    sec_px = _secondary_font_px(width)
    f_tag = _load_lang_font(sec_px, lang, bold=True)
    f_title = _load_lang_font(_title_font_px(width), lang, bold=True)
    f_hook = _load_lang_font(sec_px, lang, bold=False)

    tag = "EXPERIMENT" if lang == "en" else "思考実験"
    recorded_texts.update({tag, title, hook})
    draw.rounded_rectangle(
        [
            cx - int(max_w * 0.28),
            sy0 + 20,
            cx + int(max_w * 0.28),
            sy0 + 20 + max(28, height // 42),
        ],
        radius=16,
        fill=(30, 58, 138),
    )
    draw.text(
        (cx, sy0 + 20 + max(14, height // 84)), tag, fill=(147, 197, 253), font=f_tag, anchor="mm"
    )

    y_next = _draw_wrapped(
        draw, cx, sy0 + int((sy1 - sy0) * 0.24), title, f_title, (248, 250, 252), max_w
    )
    _draw_wrapped(draw, cx, y_next + int(height * 0.05), hook, f_hook, (56, 189, 248), max_w)


def _draw_beat_choices(
    draw: ImageDraw.ImageDraw,
    *,
    width: int,
    height: int,
    lang: str,
    title: str,
    choices: list[str],
    countdown_label: str,
    remaining_s: int,
    progress: float,
    recorded_texts: set[str],
) -> None:
    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    max_w = (sx1 - sx0) - 32
    sec_px = _secondary_font_px(width)
    f_title = _load_lang_font(_title_font_px(width) - 6, lang, bold=True)
    f_choice = _load_lang_font(sec_px, lang, bold=True)
    f_cd = _load_lang_font(sec_px, lang, bold=True)

    recorded_texts.add(title)
    recorded_texts.add(countdown_label)
    y_cur = _draw_wrapped(draw, cx, sy0 + 16, title, f_title, (248, 250, 252), max_w)
    y_cur += int(height * 0.03)

    card_h = max(44, int((sy1 - sy0) * 0.11))
    gap = max(12, int((sy1 - sy0) * 0.025))
    for ch in choices[:3]:
        recorded_texts.add(ch)
        draw.rounded_rectangle(
            [sx0 + 16, y_cur, sx1 - 16, y_cur + card_h],
            radius=18,
            fill=(15, 23, 42),
            outline=(56, 189, 248),
            width=3,
        )
        draw.text((cx, y_cur + card_h // 2), ch, fill=(241, 245, 249), font=f_choice, anchor="mm")
        y_cur += card_h + gap

    # Countdown bar + digit
    cd_text = f"{countdown_label}: {remaining_s}"
    recorded_texts.add(cd_text)
    draw.text((cx, sy1 - int(height * 0.09)), cd_text, fill=(250, 204, 21), font=f_cd, anchor="mm")
    bar_x0, bar_x1 = sx0 + 24, sx1 - 24
    bar_y0 = sy1 - int(height * 0.045)
    bar_h = max(8, height // 150)
    draw.rectangle([bar_x0, bar_y0, bar_x1, bar_y0 + bar_h], fill=(30, 41, 59))
    fill_x1 = bar_x0 + int(max(0.0, 1.0 - progress) * (bar_x1 - bar_x0))
    draw.rectangle([bar_x0, bar_y0, fill_x1, bar_y0 + bar_h], fill=(250, 204, 21))


def _draw_beat_reveal(
    draw: ImageDraw.ImageDraw,
    *,
    width: int,
    height: int,
    lang: str,
    answer_label: str,
    metric_line: str,
    explanation: str,
    recorded_texts: set[str],
) -> None:
    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    max_w = (sx1 - sx0) - 36
    sec_px = _secondary_font_px(width)
    f_ans = _load_lang_font(_title_font_px(width) - 4, lang, bold=True)
    f_metric = _load_lang_font(sec_px, lang, bold=True)
    f_exp = _load_lang_font(sec_px, lang, bold=False)

    recorded_texts.update({answer_label, metric_line, explanation})
    box_y0 = sy0 + int((sy1 - sy0) * 0.18)
    box_y1 = sy1 - int((sy1 - sy0) * 0.16)
    draw.rounded_rectangle(
        [sx0 + 12, box_y0, sx1 - 12, box_y1],
        radius=24,
        fill=(15, 23, 42),
        outline=(16, 185, 129),
        width=4,
    )
    y_next = _draw_wrapped(
        draw, cx, box_y0 + int(height * 0.045), answer_label, f_ans, (16, 185, 129), max_w
    )
    y_next = _draw_wrapped(
        draw, cx, y_next + int(height * 0.03), metric_line, f_metric, (56, 189, 248), max_w
    )
    _draw_wrapped(
        draw, cx, y_next + int(height * 0.045), explanation, f_exp, (241, 245, 249), max_w
    )


def _encode_frame_stream_to_mp4(
    frame_iter: Iterable[Image.Image],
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
        "veryfast",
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
    frame_count = 0
    try:
        for frame in frame_iter:
            rgb_frame = frame if frame.mode == "RGB" else frame.convert("RGB")
            proc.stdin.write(rgb_frame.tobytes())
            frame_count += 1
    finally:
        proc.stdin.close()
    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {stderr_bytes.decode(errors='ignore')}")
    hasher = hashlib.sha256()
    with out_path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            hasher.update(chunk)
    sha256 = hasher.hexdigest()
    duration_s = round(frame_count / max(1, fps), 2)
    return sha256, duration_s


def _resolve_localized_copy(spec: dict[str, Any], template: str) -> tuple[str, dict[str, Any]]:
    lang = _norm_lang(spec.get("language"))
    defaults = _LOCALIZED_DEFAULTS[template][lang]
    return lang, {
        "title": str(spec.get("title") or defaults["title"]),
        "hook": str(spec.get("hook") or defaults["hook"]),
        "choices": list(spec.get("choices") or defaults["choices"]),
        "answer_label": str(spec.get("answer_label") or defaults["answer_label"]),
        "explanation": str(spec.get("explanation") or defaults["explanation"]),
        **{
            k: v
            for k, v in defaults.items()
            if k not in {"title", "hook", "choices", "answer_label", "explanation"}
        },
    }


def build_beat_narrations(
    template: str,
    language: str,
    spec: dict[str, Any] | None = None,
    proof: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Return (pre_reveal_text, reveal_text) strictly without pre-reveal spoilers."""
    merged_spec = dict(spec or {})
    merged_spec["language"] = language
    lang, copy = _resolve_localized_copy(merged_spec, template)
    sep = "。" if lang == "ja" else ". "
    hook_clean = " ".join(str(copy["hook"]).splitlines()).strip()
    choices_clean = " / ".join(str(c).strip() for c in copy["choices"][:3])
    pre_reveal = f"{copy['title']}{sep}{hook_clean}{sep}{choices_clean}".strip()
    reveal = f"{copy['answer_label']}{sep}{copy['explanation']}".strip()
    return pre_reveal, reveal


def render_p3_galton(
    spec: dict[str, Any],
    seed: int,
    video_path: Path,
    proof_path: Path,
) -> dict[str, Any]:
    """Simulate 12-row Galton board with 5,000 balls, real falling balls, and 4-beat structure."""
    rows = int(spec.get("rows", 12))
    balls = int(spec.get("balls", 5000))
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 28.0))
    total_frames = max(12, int(round(duration_s * fps)))
    lang, copy = _resolve_localized_copy(spec, "p3_galton")

    rng = random.Random(seed)
    bins = [0] * (rows + 1)
    tracer_paths: list[list[int]] = []
    n_tracers = 84
    for b_idx in range(balls):
        pos = 0
        path = [0]
        for _ in range(rows):
            pos += 1 if rng.random() >= 0.5 else 0
            path.append(pos)
        bins[pos] += 1
        if b_idx < n_tracers:
            tracer_paths.append(path)

    center_idx = rows // 2
    center_pct = round(100.0 * bins[center_idx] / max(1, balls), 1)
    theory_center_pct = round(100.0 * math.comb(rows, center_idx) / (2**rows), 1)
    rendered_labels = {
        "title": copy["title"],
        "balls": f"{copy['balls_word']}: {balls:,}",
        "center_pct": f"{center_pct:.1f}%",
        "theory_pct": f"{theory_center_pct:.1f}%",
    }

    pre_reveal_texts: set[str] = set()
    reveal_texts: set[str] = set()

    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    sec_px = _secondary_font_px(width)
    f_hdr = _load_lang_font(_title_font_px(width) - 8, lang, bold=True)
    f_sub = _load_lang_font(sec_px, lang, bold=True)

    t_hook_end = duration_s * (3.0 / 28.0)
    t_choices_end = duration_s * (7.5 / 28.0)
    t_sim_end = duration_s * (22.5 / 28.0)

    max_bin = max(bins) or 1
    peg_top_y = sy0 + int((sy1 - sy0) * 0.14)
    peg_bot_y = sy0 + int((sy1 - sy0) * 0.54)
    peg_dx = (sx1 - sx0 - 40) / max(1, rows + 1)
    peg_dy = (peg_bot_y - peg_top_y) / max(1, rows)
    chart_x0, chart_x1 = sx0 + 20, sx1 - 20
    chart_y1 = sy1 - 24
    chart_h = int((sy1 - sy0) * 0.30)
    bin_step = (chart_x1 - chart_x0) / len(bins)
    bar_w = max(4, int(bin_step) - 4)

    def _iter_frames() -> Iterable[Image.Image]:
        for f_idx in range(total_frames):
            t_sec = f_idx / max(1, fps)
            img = Image.new("RGB", (width, height), (9, 13, 22))
            draw = ImageDraw.Draw(img)

            if t_sec < t_hook_end:
                _draw_beat_hook(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    hook=copy["hook"],
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_choices_end:
                p_ch = (t_sec - t_hook_end) / max(0.01, t_choices_end - t_hook_end)
                rem = max(1, int(math.ceil((1.0 - p_ch) * 5.0)))
                _draw_beat_choices(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    choices=copy["choices"],
                    countdown_label=copy["countdown_label"],
                    remaining_s=rem,
                    progress=p_ch,
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_sim_end:
                sim_p = min(1.0, (t_sec - t_choices_end) / max(0.01, t_sim_end - t_choices_end))
                sim_hdr = copy["title"]
                landed_total = int(round(sim_p * balls))
                counter_txt = f"{copy['balls_word']}: {landed_total:,} / {balls:,}"
                pre_reveal_texts.update({sim_hdr, counter_txt})
                y_hdr = _draw_wrapped(
                    draw, cx, sy0 + 10, sim_hdr, f_hdr, (248, 250, 252), (sx1 - sx0) - 24
                )
                draw.text(
                    (cx, y_hdr + max(18, height // 85)),
                    counter_txt,
                    fill=(56, 189, 248),
                    font=f_sub,
                    anchor="mm",
                )

                # Draw 12 triangular rows of pegs
                peg_r = max(2, width // 180)
                for r in range(rows):
                    py = int(peg_top_y + r * peg_dy)
                    row_offset = (r * peg_dx) / 2.0
                    for c in range(r + 1):
                        px = int(cx - row_offset + c * peg_dx)
                        draw.ellipse(
                            [px - peg_r, py - peg_r, px + peg_r, py + peg_r],
                            fill=(148, 163, 184),
                        )

                # Animate falling balls bouncing through the pegs
                ball_r = max(3, width // 120)
                for b_i, b_path in enumerate(tracer_paths):
                    launch_p = (b_i / n_tracers) * 0.78
                    local_p = (sim_p - launch_p) / 0.22
                    if 0.0 <= local_p <= 1.0:
                        row_f = local_p * rows
                        r_lo = min(rows - 1, int(row_f))
                        frac = row_f - r_lo
                        c_lo = b_path[r_lo]
                        c_hi = b_path[r_lo + 1]
                        x_lo = cx - (r_lo * peg_dx) / 2.0 + c_lo * peg_dx
                        x_hi = cx - ((r_lo + 1) * peg_dx) / 2.0 + c_hi * peg_dx
                        bx = int(x_lo + frac * (x_hi - x_lo))
                        by = int(
                            peg_top_y
                            + (r_lo + frac) * peg_dy
                            - math.sin(frac * math.pi) * (peg_dy * 0.28)
                        )
                        draw.ellipse(
                            [bx - ball_r, by - ball_r, bx + ball_r, by + ball_r],
                            fill=(250, 204, 21),
                        )

                # Grow histogram bins live (all uniform blue — no spoiler highlight!)
                for i, count in enumerate(bins):
                    bx0 = int(chart_x0 + i * bin_step + 2)
                    bh = int((count * sim_p / max_bin) * chart_h)
                    draw.rectangle([bx0, chart_y1 - bh, bx0 + bar_w, chart_y1], fill=(59, 130, 246))
            else:
                metric_line = (
                    f"{center_pct:.1f}% ({copy['balls_word']}: {bins[center_idx]:,}/{balls:,})"
                )
                _draw_beat_reveal(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    answer_label=copy["answer_label"],
                    metric_line=metric_line,
                    explanation=copy["explanation"],
                    recorded_texts=reveal_texts,
                )

            yield img

    sha256, actual_dur = _encode_frame_stream_to_mp4(
        _iter_frames(), video_path, width=width, height=height, fps=fps
    )
    pre_narration, rev_narration = build_beat_narrations("p3_galton", lang, spec, {})
    proof = {
        "template": "p3_galton",
        "language": lang,
        "seed": seed,
        "rows": rows,
        "pegs_rows": rows,
        "animated_balls_count": n_tracers,
        "balls": balls,
        "bins": bins,
        "center_bin_pct": center_pct,
        "theory_center_pct": theory_center_pct,
        "secondary_font_px": sec_px,
        "t_sim_end_s": round(t_sim_end, 2),
        "pre_reveal_narration": pre_narration,
        "reveal_narration": rev_narration,
        "rendered_labels": rendered_labels,
        "pre_reveal_texts": sorted(pre_reveal_texts),
        "reveal_texts": sorted(reveal_texts),
    }
    proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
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
    """Simulate Binary Search vs Linear Search on N=1,000,000 with per-guess 4-beat visuals."""
    n = int(spec.get("n", 1_000_000))
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 28.0))
    total_frames = max(12, int(round(duration_s * fps)))
    lang, copy = _resolve_localized_copy(spec, "a1_binary_search")

    rng = random.Random(seed)
    target = rng.randint(1, n)
    lo, hi = 1, n
    trace: list[dict[str, Any]] = []
    found_target = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        hint = "found" if mid == target else ("high" if mid > target else "low")
        trace.append({"step": len(trace) + 1, "lo": lo, "hi": hi, "mid": mid, "hint": hint})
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
        "title": copy["title"],
        "binary_steps": f"{binary_steps} {'guesses' if lang == 'en' else '回'}",
        "linear_steps": f"{copy['linear_word']}: {linear_steps:,}",
    }

    pre_reveal_texts: set[str] = set()
    reveal_texts: set[str] = set()

    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    sec_px = _secondary_font_px(width)
    f_hdr = _load_lang_font(_title_font_px(width) - 8, lang, bold=True)
    f_sub = _load_lang_font(sec_px, lang, bold=True)
    f_guess = _load_lang_font(_title_font_px(width) - 4, lang, bold=True)

    t_hook_end = duration_s * (3.0 / 28.0)
    t_choices_end = duration_s * (7.5 / 28.0)
    t_sim_end = duration_s * (22.5 / 28.0)
    zoom_state = {"activated": False, "title_lines": 0}

    def _iter_frames() -> Iterable[Image.Image]:
        for f_idx in range(total_frames):
            t_sec = f_idx / max(1, fps)
            img = Image.new("RGB", (width, height), (11, 15, 25))
            draw = ImageDraw.Draw(img)

            if t_sec < t_hook_end:
                _draw_beat_hook(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    hook=copy["hook"],
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_choices_end:
                p_ch = (t_sec - t_hook_end) / max(0.01, t_choices_end - t_hook_end)
                rem = max(1, int(math.ceil((1.0 - p_ch) * 5.0)))
                _draw_beat_choices(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    choices=copy["choices"],
                    countdown_label=copy["countdown_label"],
                    remaining_s=rem,
                    progress=p_ch,
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_sim_end:
                sim_p = min(1.0, (t_sec - t_choices_end) / max(0.01, t_sim_end - t_choices_end))
                # Advance through steps 0..len(trace)-1; do not reveal final total until Beat 4
                s_idx = min(len(trace) - 1, int(sim_p * len(trace)))
                cur = trace[s_idx]

                sim_hdr = copy["title"]
                target_lbl = f"Target #{target:,}" if lang == "en" else f"目標 #{target:,}"
                guess_lbl = f"{copy['guess_word']} #{cur['step']}: {cur['mid']:,}"
                hint_lbl = (
                    copy["found"]
                    if cur["hint"] == "found"
                    else (copy["too_high"] if cur["hint"] == "high" else copy["too_low"])
                )
                range_lbl = f"[{cur['lo']:,} .. {cur['hi']:,}]"
                lin_checked = max(1, int(sim_p * min(n, target)))
                lin_lbl = f"{copy['linear_word']}: {lin_checked:,}"
                pre_reveal_texts.update(
                    {sim_hdr, target_lbl, guess_lbl, hint_lbl, range_lbl, lin_lbl}
                )

                max_w = (sx1 - sx0) - 24
                zoom_state["title_lines"] = max(
                    zoom_state["title_lines"], len(_wrap_text(draw, sim_hdr, f_hdr, max_w))
                )
                y_hdr = _draw_wrapped(
                    draw, cx, sy0 + 8, sim_hdr, f_hdr, (248, 250, 252), max_w
                )
                draw.text(
                    (cx, y_hdr + max(18, height // 85)),
                    target_lbl,
                    fill=(56, 189, 248),
                    font=f_sub,
                    anchor="mm",
                )

                bar_x0, bar_x1 = sx0 + 20, sx1 - 20
                bar_y0 = sy0 + int((sy1 - sy0) * 0.24)
                bar_h = max(24, height // 44)
                draw.rectangle([bar_x0, bar_y0, bar_x1, bar_y0 + bar_h], fill=(30, 41, 59))
                span_x0 = bar_x0 + int((cur["lo"] / n) * (bar_x1 - bar_x0))
                span_x1 = max(span_x0 + 6, bar_x0 + int((cur["hi"] / n) * (bar_x1 - bar_x0)))
                draw.rectangle([span_x0, bar_y0, span_x1, bar_y0 + bar_h], fill=(16, 185, 129))
                mid_x = bar_x0 + int((cur["mid"] / n) * (bar_x1 - bar_x0))
                draw.line(
                    [(mid_x, bar_y0 - 8), (mid_x, bar_y0 + bar_h + 8)],
                    fill=(250, 204, 21),
                    width=4,
                )

                span_frac = (cur["hi"] - cur["lo"] + 1) / max(1, n)
                if span_frac < 0.12:
                    zoom_state["activated"] = True
                    zoom_factor = max(2, int(round(1.0 / max(1e-6, span_frac))))
                    zoom_lbl = (
                        f"ZOOM x{zoom_factor:,}" if lang == "en" else f"拡大 x{zoom_factor:,}"
                    )
                    pre_reveal_texts.add(zoom_lbl)
                    zy0 = bar_y0 + bar_h + max(18, height // 65)
                    zh = max(22, height // 50)
                    draw.rounded_rectangle(
                        [bar_x0 - 6, zy0 - 8, bar_x1 + 6, zy0 + zh + max(28, height // 52)],
                        radius=12,
                        fill=(15, 23, 42),
                        outline=(56, 189, 248),
                        width=2,
                    )
                    draw.rectangle([bar_x0, zy0, bar_x1, zy0 + zh], fill=(16, 185, 129))
                    rel_mid = (cur["mid"] - cur["lo"]) / max(1, cur["hi"] - cur["lo"])
                    z_mid_x = bar_x0 + int(rel_mid * (bar_x1 - bar_x0))
                    draw.line(
                        [(z_mid_x, zy0 - 5), (z_mid_x, zy0 + zh + 5)],
                        fill=(250, 204, 21),
                        width=4,
                    )
                    draw.text(
                        (cx, zy0 + zh + max(14, height // 95)),
                        zoom_lbl,
                        fill=(56, 189, 248),
                        font=f_sub,
                        anchor="mm",
                    )

                draw.text(
                    (cx, sy0 + int((sy1 - sy0) * 0.52)),
                    guess_lbl,
                    fill=(250, 204, 21),
                    font=f_guess,
                    anchor="mm",
                )
                draw.text(
                    (cx, sy0 + int((sy1 - sy0) * 0.60)),
                    hint_lbl,
                    fill=(16, 185, 129),
                    font=f_hdr,
                    anchor="mm",
                )
                draw.text(
                    (cx, sy0 + int((sy1 - sy0) * 0.68)),
                    range_lbl,
                    fill=(148, 163, 184),
                    font=f_sub,
                    anchor="mm",
                )

                # Linear scan comparison bar
                lin_y0 = sy0 + int((sy1 - sy0) * 0.78)
                draw.rectangle(
                    [bar_x0, lin_y0, bar_x1, lin_y0 + max(14, bar_h // 2)], fill=(30, 41, 59)
                )
                lin_x1 = bar_x0 + max(4, int((lin_checked / n) * (bar_x1 - bar_x0)))
                draw.rectangle(
                    [bar_x0, lin_y0, lin_x1, lin_y0 + max(14, bar_h // 2)], fill=(248, 113, 113)
                )
                draw.text(
                    (cx, lin_y0 + max(28, height // 55)),
                    lin_lbl,
                    fill=(248, 113, 113),
                    font=f_sub,
                    anchor="mm",
                )
            else:
                metric_line = (
                    f"{rendered_labels['binary_steps']}  vs  {rendered_labels['linear_steps']}"
                )
                _draw_beat_reveal(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    answer_label=copy["answer_label"],
                    metric_line=metric_line,
                    explanation=copy["explanation"],
                    recorded_texts=reveal_texts,
                )

            yield img

    sha256, actual_dur = _encode_frame_stream_to_mp4(
        _iter_frames(), video_path, width=width, height=height, fps=fps
    )
    pre_narration, rev_narration = build_beat_narrations("a1_binary_search", lang, spec, {})
    proof = {
        "template": "a1_binary_search",
        "language": lang,
        "seed": seed,
        "n": n,
        "target": target,
        "found_target": found_target,
        "binary_steps": binary_steps,
        "linear_steps": linear_steps,
        "trace": trace,
        "zoom_activated": zoom_state["activated"],
        "title_wrapped_lines": zoom_state["title_lines"],
        "secondary_font_px": sec_px,
        "t_sim_end_s": round(t_sim_end, 2),
        "pre_reveal_narration": pre_narration,
        "reveal_narration": rev_narration,
        "rendered_labels": rendered_labels,
        "pre_reveal_texts": sorted(pre_reveal_texts),
        "reveal_texts": sorted(reveal_texts),
    }
    proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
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
    """Compute frictionless Brachistochrone vs Straight Ramp with slow-motion 4-beat visuals."""
    dx_m = float(spec.get("dx_m", 2.0))
    dy_m = float(spec.get("dy_m", 1.0))
    g = 9.81
    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    duration_s = float(spec.get("duration_s", 28.0))
    total_frames = max(12, int(round(duration_s * fps)))
    lang, copy = _resolve_localized_copy(spec, "v1_brachistochrone")

    radius, theta_end = _solve_cycloid_params(dx_m, dy_m)
    cycloid_time_s = round(math.sqrt(radius / g) * theta_end, 2)
    straight_len = math.hypot(dx_m, dy_m)
    straight_time_s = round(math.sqrt((2.0 * straight_len * straight_len) / (g * dy_m)), 2)

    # Numerical line integral for 3rd ramp: y(u) = dy_m * (1 - (1 - u)^3), x(u) = dx_m * u
    n_int = 2000
    steep_total_t = 0.0
    for k in range(n_int):
        u0, u1 = k / n_int, (k + 1) / n_int
        y0_m = dy_m * (1.0 - (1.0 - u0) ** 3)
        y1_m = dy_m * (1.0 - (1.0 - u1) ** 3)
        ds = math.hypot(dx_m / n_int, y1_m - y0_m)
        v_mid = math.sqrt(2.0 * g * max(0.5 * (y0_m + y1_m), 1e-6))
        steep_total_t += ds / v_mid
    steep_time_s = round(steep_total_t, 2)

    rendered_labels = {
        "title": copy["title"],
        "cycloid_time": f"{cycloid_time_s:.2f}s",
        "steep_time": f"{steep_time_s:.2f}s",
        "straight_time": f"{straight_time_s:.2f}s",
    }

    pre_reveal_texts: set[str] = set()
    reveal_texts: set[str] = set()

    sx0, sx1, sy0, sy1, cx = _safe_bounds(width, height)
    sec_px = _secondary_font_px(width)
    f_hdr = _load_lang_font(_title_font_px(width) - 8, lang, bold=True)
    f_sub = _load_lang_font(sec_px, lang, bold=True)
    f_clock = _load_lang_font(_title_font_px(width) - 4, lang, bold=True)

    t_hook_end = duration_s * (3.0 / 28.0)
    t_choices_end = duration_s * (7.5 / 28.0)
    t_sim_end = duration_s * (22.5 / 28.0)

    x0, y0 = sx0 + 36, sy0 + int((sy1 - sy0) * 0.25)
    x1, y1 = sx1 - 36, sy0 + int((sy1 - sy0) * 0.68)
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
    steep_pts = [
        (
            x0 + int((i / 40.0) * (x1 - x0)),
            y0 + int((1.0 - (1.0 - i / 40.0) ** 3) * (y1 - y0)),
        )
        for i in range(41)
    ]

    def _iter_frames() -> Iterable[Image.Image]:
        for f_idx in range(total_frames):
            t_sec = f_idx / max(1, fps)
            img = Image.new("RGB", (width, height), (12, 16, 28))
            draw = ImageDraw.Draw(img)

            if t_sec < t_hook_end:
                _draw_beat_hook(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    hook=copy["hook"],
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_choices_end:
                p_ch = (t_sec - t_hook_end) / max(0.01, t_choices_end - t_hook_end)
                rem = max(1, int(math.ceil((1.0 - p_ch) * 5.0)))
                _draw_beat_choices(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    title=copy["title"],
                    choices=copy["choices"],
                    countdown_label=copy["countdown_label"],
                    remaining_s=rem,
                    progress=p_ch,
                    recorded_texts=pre_reveal_texts,
                )
            elif t_sec < t_sim_end:
                sim_p = min(1.0, (t_sec - t_choices_end) / max(0.01, t_sim_end - t_choices_end))
                # Cap live clock just below final values so exact finish times stay unspoiled
                t_sim = sim_p * straight_time_s
                clock_val = round(min(straight_time_s - 0.02, t_sim), 2)
                if abs(clock_val - cycloid_time_s) < 0.015:
                    clock_val = round(cycloid_time_s - 0.02, 2)
                clock_txt = f"t = {clock_val:.2f}s"
                slow_txt = copy["slow_motion"]
                sim_hdr = copy["title"]
                pre_reveal_texts.update({slow_txt, sim_hdr, clock_txt})

                draw.rounded_rectangle(
                    [
                        sx0 + 16,
                        sy0 + 12,
                        sx0 + 16 + max(140, width // 3),
                        sy0 + 12 + max(32, height // 40),
                    ],
                    radius=14,
                    fill=(124, 45, 18),
                )
                draw.text(
                    (sx0 + 16 + max(70, width // 6), sy0 + 12 + max(16, height // 80)),
                    slow_txt,
                    fill=(254, 215, 170),
                    font=f_sub,
                    anchor="mm",
                )
                draw.text(
                    (cx, sy0 + int((sy1 - sy0) * 0.11)),
                    sim_hdr,
                    fill=(248, 250, 252),
                    font=f_hdr,
                    anchor="mm",
                )
                draw.text(
                    (cx, sy0 + int((sy1 - sy0) * 0.18)),
                    clock_txt,
                    fill=(250, 204, 21),
                    font=f_clock,
                    anchor="mm",
                )

                # Draw 3 ramps
                draw.line([(x0, y0), (x1, y1)], fill=(248, 113, 113), width=4)
                draw.line(steep_pts, fill=(56, 189, 248), width=4)
                draw.line(cyc_pts, fill=(16, 185, 129), width=5)

                ball_r = max(6, width // 90)
                p_str = min(1.0, (t_sim / max(0.01, straight_time_s)) ** 2)
                sx = int(x0 + p_str * (x1 - x0))
                sy = int(y0 + p_str * (y1 - y0))
                draw.ellipse(
                    [sx - ball_r, sy - ball_r, sx + ball_r, sy + ball_r], fill=(248, 113, 113)
                )

                p_steep = min(1.0, t_sim / max(0.01, steep_time_s))
                st_idx = min(len(steep_pts) - 1, int((p_steep**1.4) * (len(steep_pts) - 1)))
                stx, sty = steep_pts[st_idx]
                draw.ellipse(
                    [stx - ball_r, sty - ball_r, stx + ball_r, sty + ball_r], fill=(56, 189, 248)
                )

                p_cyc = min(1.0, t_sim / max(0.01, cycloid_time_s))
                c_idx = min(len(cyc_pts) - 1, int(p_cyc * (len(cyc_pts) - 1)))
                cx_b, cy_b = cyc_pts[c_idx]
                draw.ellipse(
                    [cx_b - ball_r, cy_b - ball_r, cx_b + ball_r, cy_b + ball_r],
                    fill=(16, 185, 129),
                )

                # 3-ramp legend below the curves
                legend_items = [
                    (copy["cycloid_word"], (16, 185, 129)),
                    (copy["steep_word"], (56, 189, 248)),
                    (copy["straight_word"], (248, 113, 113)),
                ]
                leg_y = sy0 + int((sy1 - sy0) * 0.77)
                leg_step = max(28, height // 36)
                dot_r = max(6, width // 110)
                for idx_l, (lbl_l, col_l) in enumerate(legend_items):
                    pre_reveal_texts.add(lbl_l)
                    ly = leg_y + idx_l * leg_step
                    lx = sx0 + int((sx1 - sx0) * 0.22)
                    draw.ellipse([lx - dot_r, ly - dot_r, lx + dot_r, ly + dot_r], fill=col_l)
                    draw.text((lx + dot_r * 3, ly), lbl_l, fill=col_l, font=f_sub, anchor="lm")
            else:
                metric_line = (
                    f"{copy['cycloid_word']}: {rendered_labels['cycloid_time']} · "
                    f"{copy['steep_word']}: {rendered_labels['steep_time']} · "
                    f"{copy['straight_word']}: {rendered_labels['straight_time']}"
                )
                _draw_beat_reveal(
                    draw,
                    width=width,
                    height=height,
                    lang=lang,
                    answer_label=copy["answer_label"],
                    metric_line=metric_line,
                    explanation=copy["explanation"],
                    recorded_texts=reveal_texts,
                )

            yield img

    sha256, actual_dur = _encode_frame_stream_to_mp4(
        _iter_frames(), video_path, width=width, height=height, fps=fps
    )
    pre_narration, rev_narration = build_beat_narrations("v1_brachistochrone", lang, spec, {})
    proof = {
        "template": "v1_brachistochrone",
        "language": lang,
        "seed": seed,
        "dx_m": dx_m,
        "dy_m": dy_m,
        "g": g,
        "cycloid_time_s": cycloid_time_s,
        "steep_time_s": steep_time_s,
        "straight_time_s": straight_time_s,
        "secondary_font_px": sec_px,
        "ramp_legend": [copy["cycloid_word"], copy["steep_word"], copy["straight_word"]],
        "t_sim_end_s": round(t_sim_end, 2),
        "pre_reveal_narration": pre_narration,
        "reveal_narration": rev_narration,
        "rendered_labels": rendered_labels,
        "pre_reveal_texts": sorted(pre_reveal_texts),
        "reveal_texts": sorted(reveal_texts),
    }
    proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "duration_s": actual_dur,
        "content_sha256": sha256,
        "proof": proof,
        "dna": {"concept_key": "v1_brachistochrone", "mode": "v1_brachistochrone"},
    }


def save_6frame_contact_sheet(
    video_path: Path,
    out_png: Path,
    timestamps_s: tuple[float, ...] = (1.5, 5.5, 12.0, 19.0, 26.0, 32.0),
) -> Path:
    """Extract 6 frames from video_path and save a 3x2 contact sheet PNG for review."""
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    out_png.parent.mkdir(parents=True, exist_ok=True)
    thumbs: list[Image.Image] = []
    with tempfile.TemporaryDirectory(prefix="contact_6_") as tmp_dir:
        for idx, ts in enumerate(timestamps_s):
            frame_jpg = Path(tmp_dir) / f"f_{idx}.jpg"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-q:v",
                    "3",
                    str(frame_jpg),
                ],
                capture_output=True,
                check=True,
            )
            with Image.open(frame_jpg) as im:
                thumbs.append(im.resize((360, 640)).copy())

    sheet = Image.new("RGB", (360 * 3, 640 * 2), (8, 12, 20))
    for i, thumb in enumerate(thumbs[:6]):
        col = i % 3
        row = i // 3
        sheet.paste(thumb, (col * 360, row * 640))
    sheet.save(out_png)
    return out_png
