"""Deterministic 3-way sorting algorithm race 60 FPS Shorts renderer (CS-accurate)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import random
import subprocess
import tempfile
import wave
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings

WIDTH = 1080
HEIGHT = 1920
FPS = 60
SAMPLE_RATE = 44100


@dataclass
class AlgoTrace:
    name: str
    display_name: str
    big_o: str
    accent_rgb: tuple[int, int, int]
    states: list[list[int]]
    active_indices: list[tuple[int, int]]
    access_counts: list[int]
    cmp_counts: list[int]
    total_accesses: int
    total_comparisons: int
    finish_frame: int = 0
    finish_time_s: float = 0.0
    rank: int = 0


class _TrackedMetrics:
    def __init__(self) -> None:
        self.accesses = 0
        self.comparisons = 0

    def compare(self, a: int, b: int) -> bool:
        self.comparisons += 1
        return a <= b


class _TrackedArray:
    """Instrumented array counting every read and write uniformly."""

    def __init__(self, data: list[int], metrics: _TrackedMetrics) -> None:
        self.data = list(data)
        self.metrics = metrics

    def get(self, idx: int) -> int:
        self.metrics.accesses += 1
        return self.data[idx]

    def set(self, idx: int, val: int) -> None:
        self.metrics.accesses += 1
        self.data[idx] = val


@lru_cache(maxsize=64)
def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _hsv_to_rgb(h: float, s: float, v: float) -> tuple[int, int, int]:
    i = int(h * 6.0)
    f = (h * 6.0) - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    i %= 6
    if i == 0:
        r, g, b = v, t, p
    elif i == 1:
        r, g, b = q, v, p
    elif i == 2:
        r, g, b = p, v, t
    elif i == 3:
        r, g, b = p, q, v
    elif i == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return int(r * 255), int(g * 255), int(b * 255)


def _bar_palette(n: int) -> list[tuple[int, int, int]]:
    colors: list[tuple[int, int, int]] = []
    for val in range(1, n + 1):
        frac = (val - 1) / max(1, n - 1)
        hue = 0.52 - 0.44 * frac  # cyan -> blue -> violet -> magenta -> amber
        if hue < 0.0:
            hue += 1.0
        colors.append(_hsv_to_rgb(hue, 0.88, 0.96))
    return colors


def _trace_quicksort(arr: list[int]) -> AlgoTrace:
    """Hoare-partition QuickSort (midpoint pivot, zero redundant re-reads)."""
    metrics = _TrackedMetrics()
    a = _TrackedArray(arr, metrics)
    states: list[list[int]] = [list(a.data)]
    active: list[tuple[int, int]] = [(0, 0)]
    access_counts: list[int] = [0]
    cmp_counts: list[int] = [0]

    def record(i0: int, i1: int) -> None:
        states.append(list(a.data))
        active.append((i0, i1))
        access_counts.append(metrics.accesses)
        cmp_counts.append(metrics.comparisons)

    stack: list[tuple[int, int]] = [(0, len(a.data) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        pivot = a.get((lo + hi) // 2)
        i = lo - 1
        j = hi + 1
        while True:
            while True:
                i += 1
                vi = a.get(i)
                metrics.comparisons += 1
                if vi >= pivot:
                    break
            while True:
                j -= 1
                vj = a.get(j)
                metrics.comparisons += 1
                if vj <= pivot:
                    break
            if i >= j:
                break
            a.set(i, vj)
            a.set(j, vi)
            record(i, j)
        stack.append((lo, j))
        stack.append((j + 1, hi))

    record(0, max(0, len(a.data) - 1))

    return AlgoTrace(
        name="QUICKSORT · HOARE",
        display_name="Hoare QuickSort",
        big_o="Avg O(n log n) · O(log n)",
        accent_rgb=(56, 189, 248),
        states=states,
        active_indices=active,
        access_counts=access_counts,
        cmp_counts=cmp_counts,
        total_accesses=metrics.accesses,
        total_comparisons=metrics.comparisons,
    )


def _trace_mergesort(arr: list[int]) -> AlgoTrace:
    metrics = _TrackedMetrics()
    n = len(arr)
    main_arr = _TrackedArray(arr, metrics)
    aux_arr = _TrackedArray(arr, metrics)
    src, dst = main_arr, aux_arr

    states: list[list[int]] = [list(main_arr.data)]
    active: list[tuple[int, int]] = [(0, 0)]
    access_counts: list[int] = [0]
    cmp_counts: list[int] = [0]

    def record(view_arr: list[int], i0: int, i1: int) -> None:
        states.append(list(view_arr))
        active.append((i0, i1))
        access_counts.append(metrics.accesses)
        cmp_counts.append(metrics.comparisons)

    width = 1
    while width < n:
        for start in range(0, n, 2 * width):
            mid = min(start + width, n)
            end = min(start + 2 * width, n)
            li = start
            ri = mid
            k = start

            lv = src.get(li) if li < mid else 0
            rv = src.get(ri) if ri < end else 0
            while li < mid and ri < end:
                if metrics.compare(lv, rv):
                    dst.set(k, lv)
                    record(dst.data, k, li)
                    li += 1
                    if li < mid:
                        lv = src.get(li)
                else:
                    dst.set(k, rv)
                    record(dst.data, k, ri)
                    ri += 1
                    if ri < end:
                        rv = src.get(ri)
                k += 1

            while li < mid:
                dst.set(k, lv)
                record(dst.data, k, li)
                li += 1
                k += 1
                if li < mid:
                    lv = src.get(li)

            while ri < end:
                dst.set(k, rv)
                record(dst.data, k, ri)
                ri += 1
                k += 1
                if ri < end:
                    rv = src.get(ri)

        src, dst = dst, src
        width *= 2

    if src is not main_arr:
        for idx in range(n):
            main_arr.set(idx, src.get(idx))
            record(main_arr.data, idx, idx)

    return AlgoTrace(
        name="MERGESORT · PING-PONG",
        display_name="Ping-Pong MergeSort",
        big_o="O(n log n) · O(n) aux",
        accent_rgb=(168, 85, 247),
        states=states,
        active_indices=active,
        access_counts=access_counts,
        cmp_counts=cmp_counts,
        total_accesses=metrics.accesses,
        total_comparisons=metrics.comparisons,
    )


def _trace_radixsort(arr: list[int]) -> AlgoTrace:
    """LSD Counting-Sort RadixSort in Base-16 (4-bit shifts, 0 comparisons)."""
    metrics = _TrackedMetrics()
    n = len(arr)
    main_arr = _TrackedArray(arr, metrics)
    aux_arr = _TrackedArray(arr, metrics)
    src, dst = main_arr, aux_arr
    max_val = max(arr) if arr else 0

    states: list[list[int]] = [list(main_arr.data)]
    active: list[tuple[int, int]] = [(0, 0)]
    access_counts: list[int] = [0]
    cmp_counts: list[int] = [0]

    def record(view_arr: list[int], i0: int, i1: int) -> None:
        states.append(list(view_arr))
        active.append((i0, i1))
        access_counts.append(metrics.accesses)
        cmp_counts.append(metrics.comparisons)

    shift = 0
    while (max_val >> shift) > 0:
        count = _TrackedArray([0] * 16, metrics)
        for i in range(n):
            val = src.get(i)
            digit = (val >> shift) & 0xF
            count.set(digit, count.get(digit) + 1)
            if i % 2 == 0:
                record(src.data, i, i)

        for d in range(1, 16):
            count.set(d, count.get(d) + count.get(d - 1))

        for i in range(n - 1, -1, -1):
            val = src.get(i)
            digit = (val >> shift) & 0xF
            pos = count.get(digit) - 1
            count.set(digit, pos)
            dst.set(pos, val)
            record(dst.data, pos, i)

        src, dst = dst, src
        shift += 4

    if src is not main_arr:
        for idx in range(n):
            main_arr.set(idx, src.get(idx))
            record(main_arr.data, idx, idx)

    return AlgoTrace(
        name="RADIXSORT · LSD B16",
        display_name="Base-16 RadixSort",
        big_o="O(d(n+b)) · B16",
        accent_rgb=(52, 211, 153),
        states=states,
        active_indices=active,
        access_counts=access_counts,
        cmp_counts=cmp_counts,
        total_accesses=metrics.accesses,
        total_comparisons=metrics.comparisons,
    )


def _step_index_for_budget(trace: AlgoTrace, budget: int) -> int:
    """Return latest trace step index whose cumulative accesses <= budget."""
    idx = bisect_right(trace.access_counts, budget) - 1
    return max(0, min(len(trace.states) - 1, idx))


async def _synth_voice_with_timings_async(
    text: str,
    out_mp3: Path,
    voice: str = "en-US-AndrewNeural",
) -> list[dict[str, Any]]:
    comm = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate="+6%",
        boundary="WordBoundary",
    )
    timings: list[dict[str, Any]] = []
    with out_mp3.open("wb") as fh:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                fh.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                word = str(chunk.get("text") or "").strip()
                if word:
                    timings.append(
                        {
                            "word": word,
                            "start": start_s,
                            "end": start_s + max(0.05, dur_s),
                        }
                    )
    return timings


def _build_word_boundary_captions(
    text: str,
    timings: list[dict[str, Any]],
    total_duration_s: float,
) -> list[tuple[float, float, str]]:
    """Group word-boundary timings into balanced 4-6 word lines with no 1-word orphans."""
    if timings:
        groups: list[list[dict[str, Any]]] = []
        idx = 0
        n = len(timings)
        while idx < n:
            take = 5
            if n - (idx + take) == 1:
                take = 6  # merge trailing single-word orphan into previous chunk
            elif n - idx <= 6:
                take = n - idx
            groups.append(timings[idx : idx + take])
            idx += take

        chunks: list[tuple[float, float, str]] = []
        for g_idx, grp in enumerate(groups):
            start_s = grp[0]["start"]
            end_s = groups[g_idx + 1][0]["start"] if g_idx + 1 < len(groups) else grp[-1]["end"]
            line = " ".join(w["word"] for w in grp)
            chunks.append((start_s, max(start_s + 0.35, end_s), line))
        return chunks

    words = text.split()
    lines: list[str] = []
    idx = 0
    while idx < len(words):
        take = 5
        if len(words) - (idx + take) == 1:
            take = 6
        elif len(words) - idx <= 6:
            take = len(words) - idx
        lines.append(" ".join(words[idx : idx + take]))
        idx += take
    if not lines:
        return []
    total_chars = sum(len(g) for g in lines) or 1
    t = 0.0
    fallback: list[tuple[float, float, str]] = []
    for g in lines:
        dur = max(0.8, (len(g) / total_chars) * max(1.0, total_duration_s - 0.2))
        fallback.append((t, min(total_duration_s, t + dur), g))
        t += dur
    return fallback


def _probe_duration_s(ffmpeg_or_probe: str | Path, media_path: Path) -> float:
    probe = str(ffmpeg_or_probe).replace("ffmpeg", "ffprobe")
    cmd = [
        probe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())


def _generate_synth_audio(
    traces: list[AlgoTrace],
    total_frames: int,
    start_delay_frames: int,
    accesses_per_sec: float,
    n_elements: int,
    wav_path: Path,
) -> None:
    total_samples = int((total_frames / FPS) * SAMPLE_RATE) + SAMPLE_RATE
    audio = np.zeros(total_samples, dtype=np.float32)
    samples_per_frame = SAMPLE_RATE // FPS

    for f_idx in range(start_delay_frames, total_frames):
        budget = int(((f_idx - start_delay_frames) / FPS) * accesses_per_sec)
        freqs: list[float] = []
        for tr in traces:
            if f_idx <= tr.finish_frame:
                step_idx = _step_index_for_budget(tr, budget)
                idx_a, _ = tr.active_indices[step_idx]
                arr_state = tr.states[step_idx]
                val = arr_state[min(len(arr_state) - 1, idx_a)]
                freq = 220.0 + (val / max(1, n_elements)) * 980.0
                freqs.append(freq)

        if freqs:
            start = f_idx * samples_per_frame
            end = min(total_samples, start + samples_per_frame * 2)
            t = np.arange(end - start, dtype=np.float32) / SAMPLE_RATE
            env = np.exp(-t * 38.0) * 0.085
            wave_sum = np.zeros_like(t)
            for fq in freqs[:2]:
                wave_sum += np.sin(2.0 * math.pi * fq * t)
            audio[start:end] += (wave_sum / max(1, len(freqs[:2]))) * env

    chime_notes = [523.25, 659.25, 783.99]
    for tr in traces:
        start = int((tr.finish_frame / FPS) * SAMPLE_RATE)
        dur = int(0.35 * SAMPLE_RATE)
        end = min(total_samples, start + dur)
        if end > start:
            t = np.arange(end - start, dtype=np.float32) / SAMPLE_RATE
            env = np.exp(-t * 9.0) * 0.18
            chime = np.zeros_like(t)
            for note in chime_notes:
                chime += np.sin(2.0 * math.pi * note * t)
            audio[start:end] += (chime / len(chime_notes)) * env

    audio = np.clip(audio, -0.95, 0.95)
    pcm = (audio * 32767.0).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).ravel()
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(stereo.tobytes())


_REFERENCE_CODES: dict[str, dict[str, Any]] = {
    "QUICKSORT · HOARE": {
        "variant": "Hoare Partition QuickSort (midpoint pivot)",
        "time_complexity": {"best": "O(n log n)", "average": "O(n log n)", "worst": "O(n^2)"},
        "space_complexity": "O(log n) stack",
        "reference_code": (
            "pivot = a[(lo + hi) // 2]\n"
            "i, j = lo - 1, hi + 1\n"
            "while True:\n"
            "    i += 1\n"
            "    while a[i] < pivot: i += 1\n"
            "    j -= 1\n"
            "    while a[j] > pivot: j -= 1\n"
            "    if i >= j: break\n"
            "    a[i], a[j] = a[j], a[i]"
        ),
    },
    "MERGESORT · PING-PONG": {
        "variant": "Bottom-Up Ping-Pong Dual-Buffer MergeSort",
        "time_complexity": {"best": "O(n log n)", "average": "O(n log n)", "worst": "O(n log n)"},
        "space_complexity": "O(n) auxiliary buffer",
        "reference_code": (
            "width = 1\n"
            "while width < n:\n"
            "    for start in range(0, n, 2 * width):\n"
            "        merge(src, dst, start, min(start+width, n), min(start+2*width, n))\n"
            "    src, dst = dst, src\n"
            "    width *= 2"
        ),
    },
    "RADIXSORT · LSD B16": {
        "variant": "LSD Counting-Sort RadixSort (Base-16, 4-bit shift)",
        "time_complexity": {
            "best": "O(d(n + b))",
            "average": "O(d(n + b))",
            "worst": "O(d(n + b))",
        },
        "space_complexity": "O(n + b), b=16",
        "reference_code": (
            "shift = 0\n"
            "while (max_val >> shift) > 0:\n"
            "    count = [0] * 16\n"
            "    for x in src: count[(x >> shift) & 0xF] += 1\n"
            "    # prefix sums + stable right-to-left scatter into dst\n"
            "    src, dst = dst, src; shift += 4"
        ),
    },
}


def build_proof_manifest(
    *,
    seed: int,
    n_elements: int,
    ranked: list[AlgoTrace],
    video_sha256: str = "",
) -> dict[str, Any]:
    """Build a reproducible machine-verifiable CS proof manifest."""
    expected = list(range(1, n_elements + 1))
    algos: list[dict[str, Any]] = []
    for tr in ranked:
        meta = _REFERENCE_CODES.get(tr.name, {})
        algos.append(
            {
                "name": tr.name,
                "display_name": tr.display_name,
                "variant": meta.get("variant", tr.name),
                "rank": tr.rank,
                "accesses": tr.total_accesses,
                "comparisons": tr.total_comparisons,
                "finish_time_s": tr.finish_time_s,
                "verified_sorted": tr.states[-1] == expected,
                "time_complexity": meta.get("time_complexity", {}),
                "space_complexity": meta.get("space_complexity", ""),
                "reference_code": meta.get("reference_code", ""),
            }
        )
    return {
        "schema_version": "1.0",
        "seed": seed,
        "n_elements": n_elements,
        "measurement_unit": "total_array_accesses_reads_plus_writes",
        "verified_sorted": all(a["verified_sorted"] for a in algos),
        "algorithms": algos,
        "video_sha256": video_sha256,
    }


def render_sorting_race_short(
    output_path: str | Path,
    *,
    seed: int = 20261231,
    n_elements: int = 180,
    voice_enabled: bool = True,
) -> dict[str, Any]:
    """Render a 1080x1920 60fps CS-accurate 3-way sorting race Short."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())

    rng = random.Random(seed)
    base_arr = list(range(1, n_elements + 1))
    rng.shuffle(base_arr)

    traces = [
        _trace_quicksort(base_arr),
        _trace_mergesort(base_arr),
        _trace_radixsort(base_arr),
    ]

    max_accesses = max(tr.total_accesses for tr in traces)
    start_delay_frames = int(3.0 * FPS)  # 3.0s hook + guess setup before bars move
    race_duration_s = 20.0
    accesses_per_sec = max_accesses / race_duration_s

    for tr in traces:
        run_frames = max(60, int(round((tr.total_accesses / accesses_per_sec) * FPS)))
        tr.finish_frame = start_delay_frames + run_frames
        tr.finish_time_s = round((tr.finish_frame - start_delay_frames) / FPS, 2)

    ranked = sorted(traces, key=lambda t: t.total_accesses)
    for rank_idx, tr in enumerate(ranked, start=1):
        tr.rank = rank_idx

    first, second, third = ranked[0], ranked[1], ranked[2]
    narration = (
        f"Three classic sorting algorithms. {n_elements} integers. "
        f"Measured by total array accesses, every read and write. "
        f"Which one finishes first? Pick QuickSort, MergeSort, or RadixSort. "
        f"Watch the race: {first.display_name} wins in {first.total_accesses:,} accesses "
        f"with {first.total_comparisons:,} comparisons! "
        f"{second.display_name} takes second at {second.total_accesses:,}, "
        f"and {third.display_name} finishes third at {third.total_accesses:,}. "
        f"Comparison sorts cannot beat the Omega of n log n comparison lower bound, "
        f"while Base-16 RadixSort groups bounded integers by bit-shifts with zero comparisons. "
        f"Follow for the next algorithm test."
    )

    with tempfile.TemporaryDirectory(prefix="algo_race_") as tmp_str:
        tmp = Path(tmp_str)
        voice_mp3 = tmp / "voice.mp3"
        synth_wav = tmp / "synth.wav"
        silent_mp4 = tmp / "video_only.mp4"

        if voice_enabled:
            word_timings = asyncio.run(_synth_voice_with_timings_async(narration, voice_mp3))
            voice_dur = _probe_duration_s(ffmpeg_bin, voice_mp3)
        else:
            word_timings = []
            voice_dur = 0.0

        max_finish_frame = max(tr.finish_frame for tr in traces)
        total_duration_s = max(voice_dur + 1.0, (max_finish_frame / FPS) + 3.5)
        total_frames = int(math.ceil(total_duration_s * FPS))

        _generate_synth_audio(
            traces,
            total_frames,
            start_delay_frames,
            accesses_per_sec,
            n_elements,
            synth_wav,
        )
        chunks = _build_word_boundary_captions(narration, word_timings, voice_dur)
        palette = _bar_palette(n_elements)

        font_title = _load_font(62, bold=True)
        font_sub = _load_font(27, bold=True)
        font_lane = _load_font(36, bold=True)
        font_badge = _load_font(23, bold=True)
        font_ops = _load_font(30, bold=True)
        font_cmp = _load_font(22, bold=True)
        font_caption = _load_font(37, bold=True)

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

        bg_base = Image.new("RGB", (WIDTH, HEIGHT), (9, 13, 22))
        bg_draw = ImageDraw.Draw(bg_base)
        for gy in range(0, HEIGHT, 80):
            bg_draw.line([(0, gy), (WIDTH, gy)], fill=(17, 24, 39), width=1)
        for gx in range(0, WIDTH, 80):
            bg_draw.line([(gx, 0), (gx, HEIGHT)], fill=(17, 24, 39), width=1)

        lane_y_starts = [305, 705, 1105]
        lane_h = 372
        lane_x0, lane_x1 = 54, WIDTH - 54
        inner_x0, inner_x1 = lane_x0 + 24, lane_x1 - 24
        bar_area_w = inner_x1 - inner_x0
        bar_step = bar_area_w / n_elements
        bar_w = max(2, int(math.floor(bar_step)) - 1)

        rank_labels = {1: "1ST", 2: "2ND", 3: "3RD"}
        rank_colors = {1: (16, 185, 129), 2: (56, 189, 248), 3: (168, 85, 247)}

        for f_idx in range(total_frames):
            t_sec = f_idx / FPS
            frame = bg_base.copy()
            draw = ImageDraw.Draw(frame)

            draw.text(
                (WIDTH // 2, 145),
                "WHICH SORT WINS?",
                fill=(248, 250, 252),
                font=font_title,
                anchor="mm",
            )
            draw.text(
                (WIDTH // 2, 212),
                f"{n_elements} INTEGERS  ·  EQUAL ARRAY-ACCESS SPEED  ·  READS + WRITES",
                fill=(56, 189, 248),
                font=font_sub,
                anchor="mm",
            )

            budget = (
                int(((f_idx - start_delay_frames) / FPS) * accesses_per_sec)
                if f_idx >= start_delay_frames
                else 0
            )

            for idx, tr in enumerate(traces):
                ly0 = lane_y_starts[idx]
                ly1 = ly0 + lane_h
                done = f_idx >= tr.finish_frame
                border_col = rank_colors[tr.rank] if done else (45, 58, 82)
                draw.rounded_rectangle(
                    [lane_x0, ly0, lane_x1, ly1],
                    radius=22,
                    fill=(15, 23, 42),
                    outline=border_col,
                    width=3 if done else 2,
                )

                # Left header: Algorithm name + Big-O badge below/beside cleanly
                draw.text(
                    (lane_x0 + 26, ly0 + 34),
                    tr.name,
                    fill=tr.accent_rgb,
                    font=font_lane,
                    anchor="lm",
                )
                draw.rounded_rectangle(
                    [lane_x0 + 26, ly0 + 62, lane_x0 + 310, ly0 + 96],
                    radius=9,
                    fill=(30, 41, 59),
                )
                draw.text(
                    (lane_x0 + 168, ly0 + 79),
                    tr.big_o,
                    fill=(203, 213, 225),
                    font=font_badge,
                    anchor="mm",
                )

                if f_idx < start_delay_frames:
                    step_idx = 0
                elif done:
                    step_idx = len(tr.states) - 1
                else:
                    step_idx = _step_index_for_budget(tr, budget)

                cur_acc = tr.access_counts[step_idx]
                cur_cmp = tr.cmp_counts[step_idx]
                draw.text(
                    (lane_x1 - 26, ly0 + 32),
                    f"{cur_acc:,} ACC",
                    fill=(248, 250, 252),
                    font=font_ops,
                    anchor="rm",
                )
                draw.text(
                    (lane_x1 - 26, ly0 + 68),
                    f"{cur_cmp:,} CMP",
                    fill=(148, 163, 184),
                    font=font_cmp,
                    anchor="rm",
                )

                if done:
                    badge_txt = f"{rank_labels[tr.rank]}  ·  {tr.finish_time_s:.1f}s"
                    bx0, bx1 = lane_x0 + 330, lane_x0 + 520
                    draw.rounded_rectangle(
                        [bx0, ly0 + 62, bx1, ly0 + 96],
                        radius=9,
                        fill=rank_colors[tr.rank],
                    )
                    draw.text(
                        ((bx0 + bx1) // 2, ly0 + 79),
                        badge_txt,
                        fill=(9, 13, 22),
                        font=font_badge,
                        anchor="mm",
                    )

                bars_bottom = ly1 - 20
                bars_max_h = lane_h - 118
                arr_state = tr.states[step_idx]
                act_a, act_b = tr.active_indices[step_idx]
                sweep_progress = (f_idx - tr.finish_frame) / (0.65 * FPS) if done else -1.0

                for b_i, val in enumerate(arr_state):
                    bx = int(inner_x0 + b_i * bar_step)
                    bh = max(4, int((val / n_elements) * bars_max_h))
                    by = bars_bottom - bh
                    if done and sweep_progress >= 0.0:
                        if sweep_progress <= 1.0 and (b_i / n_elements) <= sweep_progress:
                            col = (52, 211, 153)
                        else:
                            col = palette[val - 1]
                    elif (not done) and (f_idx >= start_delay_frames) and b_i in (act_a, act_b):
                        col = (255, 255, 255)
                    else:
                        col = palette[val - 1]
                    draw.rectangle([bx, by, bx + bar_w, bars_bottom], fill=col)

            active_cap = ""
            for c_start, c_end, c_txt in chunks:
                if c_start <= t_sec <= c_end:
                    active_cap = c_txt
                    break
            if active_cap:
                draw.rounded_rectangle(
                    [64, 1548, WIDTH - 64, 1692],
                    radius=22,
                    fill=(15, 23, 42),
                    outline=(56, 189, 248),
                    width=2,
                )
                draw.text(
                    (WIDTH // 2, 1620),
                    active_cap,
                    fill=(248, 250, 252),
                    font=font_caption,
                    anchor="mm",
                )

            proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg rawvideo failed: {stderr_bytes.decode(errors='ignore')}")

        if voice_enabled:
            mix_cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(silent_mp4),
                "-i",
                str(voice_mp3),
                "-i",
                str(synth_wav),
                "-filter_complex",
                (
                    "[1:a]volume=1.0,apad[v];"
                    "[2:a]volume=0.35[s];"
                    "[v][s]amix=inputs=2:duration=first:dropout_transition=2,"
                    "loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
                ),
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
                "-i",
                str(synth_wav),
                "-filter_complex",
                "[1:a]volume=0.35,loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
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
        subprocess.run(mix_cmd, capture_output=True, text=True, check=True)

    sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
    final_dur = _probe_duration_s(ffmpeg_bin, out_file)
    proof = build_proof_manifest(
        seed=seed,
        n_elements=n_elements,
        ranked=ranked,
        video_sha256=sha256,
    )
    proof_path = out_file.with_suffix(".proof.json")
    proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")

    return {
        "output_path": str(out_file),
        "proof_path": str(proof_path),
        "duration_s": round(final_dur, 2),
        "seed": seed,
        "n_elements": n_elements,
        "finish_order": [tr.name for tr in ranked],
        "accesses_by_algo": {tr.name: tr.total_accesses for tr in ranked},
        "comparisons_by_algo": {tr.name: tr.total_comparisons for tr in ranked},
        "finish_times_s": {tr.name: tr.finish_time_s for tr in ranked},
        "narration": narration,
        "content_sha256": sha256,
        "dna": {
            "concept_key": "sorting_algorithm_race",
            "mode": "sorting_race",
            "map_variant": "3way_bar_race",
            "layout_structure": "3_lane_stacked_bar_race",
            "topic_summary": (
                f"CS-accurate 3-way parity race ({n_elements} ints, equal array-access speed): "
                f"{first.display_name} ({first.total_accesses:,} acc, "
                f"{first.total_comparisons:,} cmp) beats "
                f"{second.display_name} & {third.display_name}."
            ),
            "mechanics": [
                "quicksort_hoare_partition",
                "mergesort_pingpong_aux",
                "radixsort_lsd_base16",
                "tracked_array_accesses",
                "equal_access_speed_bisect",
                "pitch_mapped_synth",
            ],
            "composition": {
                "layout_structure": "3_lane_stacked_bar_race",
                "map_variant": "3way_bar_race",
                "resolution": f"{WIDTH}x{HEIGHT}",
                "fps": FPS,
                "voice": "en-US-AndrewNeural",
                "hook_start_s": 0.0,
            },
            "provider": "algorithm_race",
        },
    }
