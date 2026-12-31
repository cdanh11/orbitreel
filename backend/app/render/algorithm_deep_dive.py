"""Tier-B Deep-Dive Renderer: Live Code Execution + Pointer Trace + Big-O Proof."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import random
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.render.algorithm_race import (
    FPS,
    HEIGHT,
    WIDTH,
    _bar_palette,
    _build_word_boundary_captions,
    _load_font,
    _probe_duration_s,
    _synth_voice_with_timings_async,
)

HOARE_CODE_LINES: tuple[str, ...] = (
    "def hoare_quicksort(a, lo, hi):",
    "    if lo >= hi: return",
    "    pivot = a[(lo + hi) // 2]",
    "    i, j = lo - 1, hi + 1",
    "    while True:",
    "        i += 1",
    "        while a[i] < pivot: i += 1",
    "        j -= 1",
    "        while a[j] > pivot: j -= 1",
    "        if i >= j: break",
    "        a[i], a[j] = a[j], a[i]",
    "    hoare_quicksort(a, lo, j)",
    "    hoare_quicksort(a, j + 1, hi)",
)


@dataclass
class DeepDiveStep:
    array: list[int]
    lo: int
    hi: int
    pivot_val: int | None
    i: int | None
    j: int | None
    active_line: int
    event_label: str
    accesses: int
    comparisons: int
    swaps: int
    done: bool = False


def _load_mono_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\consolab.ttf",
        r"C:\Windows\Fonts\lucon.ttf",
        r"C:\Windows\Fonts\courbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return _load_font(size, bold=True)


def trace_hoare_quicksort_deep_dive(arr: list[int]) -> tuple[list[DeepDiveStep], dict[str, int]]:
    """Record exact line-by-line Hoare QuickSort trace with pointers & counters."""
    a = list(arr)
    acc = 0
    cmp_c = 0
    swaps = 0
    steps: list[DeepDiveStep] = []

    def snap(
        lo: int,
        hi: int,
        pivot_val: int | None,
        i: int | None,
        j: int | None,
        line: int,
        label: str,
        *,
        done: bool = False,
    ) -> None:
        steps.append(
            DeepDiveStep(
                array=list(a),
                lo=lo,
                hi=hi,
                pivot_val=pivot_val,
                i=i,
                j=j,
                active_line=line,
                event_label=label,
                accesses=acc,
                comparisons=cmp_c,
                swaps=swaps,
                done=done,
            )
        )

    stack: list[tuple[int, int]] = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        mid = (lo + hi) // 2
        pivot = a[mid]
        acc += 1
        snap(lo, hi, pivot, None, None, 3, f"Pick pivot = a[{mid}] = {pivot} in [{lo}..{hi}]")

        i = lo - 1
        j = hi + 1
        snap(lo, hi, pivot, lo, hi, 4, f"Init pointers i={lo}, j={hi}")

        while True:
            while True:
                i += 1
                vi = a[i]
                acc += 1
                cmp_c += 1
                j_disp = j if j <= hi else hi
                if vi >= pivot:
                    snap(lo, hi, pivot, i, j_disp, 7, f"Stop i={i}: a[{i}]={vi} >= {pivot}")
                    break
                snap(lo, hi, pivot, i, j_disp, 7, f"Scan i={i}: a[{i}]={vi} < {pivot}")

            while True:
                j -= 1
                vj = a[j]
                acc += 1
                cmp_c += 1
                if vj <= pivot:
                    snap(lo, hi, pivot, i, j, 9, f"Stop j={j}: a[{j}]={vj} <= {pivot}")
                    break
                snap(lo, hi, pivot, i, j, 9, f"Scan j={j}: a[{j}]={vj} > {pivot}")

            if i >= j:
                snap(
                    lo,
                    hi,
                    pivot,
                    i,
                    j,
                    10,
                    f"Crossed (i={i} >= j={j}) -> split [{lo}..{j}] & [{j + 1}..{hi}]",
                )
                break

            a[i], a[j] = vj, vi
            acc += 2
            swaps += 1
            snap(lo, hi, pivot, i, j, 11, f"Swap a[{i}]={vj} <-> a[{j}]={vi} (swap #{swaps})")

        stack.append((j + 1, hi))
        stack.append((lo, j))

    snap(0, len(a) - 1, None, None, None, 2, "All partitions sorted!", done=True)
    summary = {"accesses": acc, "comparisons": cmp_c, "swaps": swaps, "steps": len(steps)}
    return steps, summary


def render_deep_dive_frame(
    step: DeepDiveStep,
    *,
    caption: str = "",
    palette: list[tuple[int, int, int]] | None = None,
) -> Image.Image:
    """Render one 1080x1920 Code + Live Pointer Trace + Big-O frame."""
    n = len(step.array)
    pal = palette or _bar_palette(n)

    img = Image.new("RGB", (WIDTH, HEIGHT), (9, 13, 22))
    draw = ImageDraw.Draw(img)
    for gy in range(0, HEIGHT, 80):
        draw.line([(0, gy), (WIDTH, gy)], fill=(16, 23, 38), width=1)
    for gx in range(0, WIDTH, 80):
        draw.line([(gx, 0), (gx, HEIGHT)], fill=(16, 23, 38), width=1)

    font_title = _load_font(52, bold=True)
    font_sub = _load_font(24, bold=True)
    font_stat = _load_font(26, bold=True)
    font_val = _load_font(22, bold=True)
    font_ptr = _load_font(22, bold=True)
    font_event = _load_font(25, bold=True)
    font_code = _load_mono_font(25)
    font_bigo_h = _load_font(22, bold=True)
    font_bigo_v = _load_font(32, bold=True)
    font_cap = _load_font(36, bold=True)

    # Header
    draw.text(
        (WIDTH // 2, 108),
        "HOW HOARE QUICKSORT WORKS",
        fill=(248, 250, 252),
        font=font_title,
        anchor="mm",
    )
    draw.text(
        (WIDTH // 2, 162),
        "LIVE CODE TRACE  ·  POINTERS i, j & PIVOT  ·  BIG-O PROOF",
        fill=(56, 189, 248),
        font=font_sub,
        anchor="mm",
    )

    # Top Panel: Live Annotated Array (y=205..735)
    px0, px1 = 48, WIDTH - 48
    py0, py1 = 205, 735
    draw.rounded_rectangle(
        [px0, py0, px1, py1],
        radius=20,
        fill=(15, 23, 42),
        outline=(52, 211, 153) if step.done else (45, 58, 82),
        width=3 if step.done else 2,
    )

    # Live counters & event pill inside Top Panel
    draw.text(
        (px0 + 24, py0 + 32),
        f"RANGE [{step.lo}..{step.hi}]" if not step.done else "ARRAY SORTED",
        fill=(52, 211, 153) if step.done else (251, 191, 36),
        font=font_stat,
        anchor="lm",
    )
    draw.text(
        (px1 - 24, py0 + 32),
        f"{step.accesses} ACC  ·  {step.comparisons} CMP  ·  {step.swaps} SWAPS",
        fill=(226, 232, 240),
        font=font_stat,
        anchor="rm",
    )

    # Bars
    area_x0, area_x1 = px0 + 32, px1 - 32
    bar_bottom = py1 - 92
    bar_max_h = 310
    slot_w = (area_x1 - area_x0) / max(1, n)
    bar_w = int(slot_w * 0.72)

    if step.pivot_val is not None:
        piv_y = bar_bottom - int((step.pivot_val / max(1, n)) * bar_max_h)
        for dx in range(area_x0, area_x1, 18):
            draw.line([(dx, piv_y), (min(area_x1, dx + 10), piv_y)], fill=(251, 191, 36), width=2)
        draw.text(
            (area_x1 - 4, piv_y - 14),
            f"PIVOT = {step.pivot_val}",
            fill=(251, 191, 36),
            font=font_ptr,
            anchor="rb",
        )

    for idx, val in enumerate(step.array):
        cx = int(area_x0 + (idx + 0.5) * slot_w)
        bx0 = cx - bar_w // 2
        bx1 = cx + bar_w // 2
        bh = max(14, int((val / max(1, n)) * bar_max_h))
        by = bar_bottom - bh

        in_range = step.lo <= idx <= step.hi
        if step.done:
            col = (52, 211, 153)
        elif step.i == idx:
            col = (56, 189, 248)
        elif step.j == idx:
            col = (244, 114, 182)
        elif in_range:
            col = pal[val - 1]
        else:
            r, g, b = pal[val - 1]
            col = (r // 3, g // 3, b // 3)

        draw.rectangle([bx0, by, bx1, bar_bottom], fill=col)
        draw.text(
            (cx, by - 14),
            str(val),
            fill=(248, 250, 252) if in_range else (100, 116, 139),
            font=font_val,
            anchor="mm",
        )

        # Pointer tags i & j
        if step.i == idx and step.j == idx:
            draw.rounded_rectangle(
                [cx - 22, bar_bottom + 8, cx + 22, bar_bottom + 38],
                radius=6,
                fill=(251, 191, 36),
            )
            draw.text((cx, bar_bottom + 23), "i,j", fill=(9, 13, 22), font=font_ptr, anchor="mm")
        elif step.i == idx:
            draw.rounded_rectangle(
                [cx - 16, bar_bottom + 8, cx + 16, bar_bottom + 38],
                radius=6,
                fill=(56, 189, 248),
            )
            draw.text((cx, bar_bottom + 23), "i", fill=(9, 13, 22), font=font_ptr, anchor="mm")
        elif step.j == idx:
            draw.rounded_rectangle(
                [cx - 16, bar_bottom + 8, cx + 16, bar_bottom + 38],
                radius=6,
                fill=(244, 114, 182),
            )
            draw.text((cx, bar_bottom + 23), "j", fill=(9, 13, 22), font=font_ptr, anchor="mm")

    # Event pill
    draw.rounded_rectangle([px0 + 24, py1 - 46, px1 - 24, py1 - 12], radius=10, fill=(30, 41, 59))
    draw.text(
        (WIDTH // 2, py1 - 29),
        step.event_label,
        fill=(248, 250, 252),
        font=font_event,
        anchor="mm",
    )

    # Middle Panel: Syntax-Highlighted Executing Code (y=755..1335)
    cy0, cy1 = 755, 1335
    draw.rounded_rectangle(
        [px0, cy0, px1, cy1],
        radius=20,
        fill=(12, 18, 32),
        outline=(45, 58, 82),
        width=2,
    )
    draw.text(
        (px0 + 24, cy0 + 28),
        "PYTHON · HOARE PARTITION",
        fill=(148, 163, 184),
        font=font_sub,
        anchor="lm",
    )

    line_h = 39
    code_top = cy0 + 58
    for line_no, code_str in enumerate(HOARE_CODE_LINES, start=1):
        ly = code_top + (line_no - 1) * line_h
        is_active = line_no == step.active_line
        if is_active:
            draw.rounded_rectangle(
                [px0 + 14, ly - 2, px1 - 14, ly + line_h - 4],
                radius=8,
                fill=(23, 52, 84),
            )
            draw.rectangle([px0 + 14, ly - 2, px0 + 22, ly + line_h - 4], fill=(56, 189, 248))
        draw.text(
            (px0 + 36, ly + 17),
            f"{line_no:02d}",
            fill=(56, 189, 248) if is_active else (71, 85, 105),
            font=font_code,
            anchor="lm",
        )
        draw.text(
            (px0 + 86, ly + 17),
            code_str,
            fill=(248, 250, 252) if is_active else (148, 163, 184),
            font=font_code,
            anchor="lm",
        )

    # Bottom Panel: Big-O Proof Card (y=1355..1545)
    by0, by1 = 1355, 1545
    draw.rounded_rectangle(
        [px0, by0, px1, by1],
        radius=20,
        fill=(15, 23, 42),
        outline=(45, 58, 82),
        width=2,
    )
    cols = [
        ("AVG TIME", "O(n log n)", (52, 211, 153)),
        ("WORST TIME", "O(n²)", (251, 191, 36)),
        ("AUX SPACE", "O(log n)", (56, 189, 248)),
    ]
    col_w = (px1 - px0) // 3
    for c_idx, (lbl, val, accent) in enumerate(cols):
        cx = px0 + int((c_idx + 0.5) * col_w)
        draw.text((cx, by0 + 42), lbl, fill=(148, 163, 184), font=font_bigo_h, anchor="mm")
        draw.text((cx, by0 + 88), val, fill=accent, font=font_bigo_v, anchor="mm")

    draw.text(
        (WIDTH // 2, by1 - 36),
        "Hoare scans from both ends — ~3x fewer swaps than Lomuto",
        fill=(203, 213, 225),
        font=font_sub,
        anchor="mm",
    )

    if caption:
        draw.rounded_rectangle(
            [64, 1568, WIDTH - 64, 1700],
            radius=20,
            fill=(15, 23, 42),
            outline=(56, 189, 248),
            width=2,
        )
        draw.text((WIDTH // 2, 1634), caption, fill=(248, 250, 252), font=font_cap, anchor="mm")

    return img


def render_hoare_deep_dive_short(
    output_path: str | Path,
    *,
    seed: int = 20261231,
    n_elements: int = 16,
    voice_enabled: bool = True,
) -> dict[str, Any]:
    """Render a full 60fps Code+Trace+BigO Hoare QuickSort Deep-Dive Short."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())

    rng = random.Random(seed)
    arr = list(range(1, n_elements + 1))
    rng.shuffle(arr)
    steps, summary = trace_hoare_quicksort_deep_dive(arr)
    palette = _bar_palette(n_elements)

    narration = (
        f"How does Hoare QuickSort actually work in code? "
        f"Watch pointers i and j scan from both ends toward the midpoint pivot. "
        f"Whenever i hits a value larger than pivot and j hits a smaller one, they swap. "
        f"On these {n_elements} integers, Hoare finishes in just {summary['swaps']} swaps, "
        f"{summary['comparisons']} comparisons, and {summary['accesses']} array accesses — "
        f"roughly three times fewer swaps than Lomuto. "
        f"Average time is O of n log n, with O of log n stack space."
    )

    with tempfile.TemporaryDirectory(prefix="hoare_dd_") as tmp_str:
        tmp = Path(tmp_str)
        voice_mp3 = tmp / "voice.mp3"
        silent_mp4 = tmp / "video_only.mp4"

        if voice_enabled:
            word_timings = asyncio.run(_synth_voice_with_timings_async(narration, voice_mp3))
            voice_dur = _probe_duration_s(ffmpeg_bin, voice_mp3)
        else:
            word_timings = []
            voice_dur = 0.0
        total_duration_s = max(voice_dur + 1.0, 24.0)
        total_frames = int(math.ceil(total_duration_s * FPS))
        chunks = _build_word_boundary_captions(narration, word_timings, voice_dur)

        encode_cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{WIDTH}x{HEIGHT}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(silent_mp4),
        ]
        proc = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None

        active_frames = int((total_duration_s - 2.0) * FPS)
        for f_idx in range(total_frames):
            t_sec = f_idx / FPS
            s_idx = min(len(steps) - 1, int((f_idx / max(1, active_frames)) * (len(steps) - 1)))
            cap = ""
            for cs, ce, ct in chunks:
                if cs <= t_sec <= ce:
                    cap = ct
                    break
            frame = render_deep_dive_frame(steps[s_idx], caption=cap, palette=palette)
            proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {stderr_bytes.decode(errors='ignore')}")

        if voice_enabled:
            mix_cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(silent_mp4),
                "-i",
                str(voice_mp3),
                "-filter_complex",
                "[1:a]apad,loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(out_file),
            ]
        else:
            mix_cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(silent_mp4),
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(out_file),
            ]
        subprocess.run(mix_cmd, capture_output=True, text=True, check=True)

    sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
    final_dur = _probe_duration_s(ffmpeg_bin, out_file)
    proof = {
        "schema_version": "1.0",
        "seed": seed,
        "n_elements": n_elements,
        "algorithm": "Hoare QuickSort",
        "verified_sorted": steps[-1].array == list(range(1, n_elements + 1)),
        "metrics": summary,
        "time_complexity": {"best": "O(n log n)", "average": "O(n log n)", "worst": "O(n^2)"},
        "space_complexity": "O(log n) stack",
        "reference_code": "\n".join(HOARE_CODE_LINES),
        "video_sha256": sha256,
    }
    proof_path = out_file.with_suffix(".proof.json")
    proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")

    return {
        "output_path": str(out_file),
        "proof_path": str(proof_path),
        "duration_s": round(final_dur, 2),
        "summary": summary,
        "content_sha256": sha256,
    }
