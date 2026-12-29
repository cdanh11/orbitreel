"""Deterministic 3-way sorting algorithm race 60 FPS Shorts renderer."""

from __future__ import annotations

import asyncio
import hashlib
import math
import random
import subprocess
import tempfile
import wave
from dataclasses import dataclass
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
    big_o: str
    accent_rgb: tuple[int, int, int]
    states: list[list[int]]
    active_indices: list[tuple[int, int]]
    ops_counts: list[int]
    total_ops: int
    finish_frame: int = 0
    finish_time_s: float = 0.0
    rank: int = 0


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
    a = list(arr)
    states: list[list[int]] = [list(a)]
    active: list[tuple[int, int]] = [(0, 0)]
    ops_counts: list[int] = [0]
    ops = 0

    stack: list[tuple[int, int]] = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        pivot = a[hi]
        i = lo
        for j in range(lo, hi):
            ops += 1
            if a[j] <= pivot:
                a[i], a[j] = a[j], a[i]
                ops += 1
                states.append(list(a))
                active.append((i, j))
                ops_counts.append(ops)
                i += 1
            else:
                states.append(list(a))
                active.append((j, hi))
                ops_counts.append(ops)
        a[i], a[hi] = a[hi], a[i]
        ops += 1
        states.append(list(a))
        active.append((i, hi))
        ops_counts.append(ops)
        stack.append((lo, i - 1))
        stack.append((i + 1, hi))

    return AlgoTrace(
        name="QUICKSORT",
        big_o="O(n log n)",
        accent_rgb=(56, 189, 248),
        states=states,
        active_indices=active,
        ops_counts=ops_counts,
        total_ops=ops,
    )


def _trace_mergesort(arr: list[int]) -> AlgoTrace:
    a = list(arr)
    n = len(a)
    states: list[list[int]] = [list(a)]
    active: list[tuple[int, int]] = [(0, 0)]
    ops_counts: list[int] = [0]
    ops = 0

    width = 1
    while width < n:
        for start in range(0, n, 2 * width):
            mid = min(start + width, n)
            end = min(start + 2 * width, n)
            left = a[start:mid]
            right = a[mid:end]
            li = 0
            ri = 0
            k = start
            while li < len(left) and ri < len(right):
                ops += 1
                if left[li] <= right[ri]:
                    a[k] = left[li]
                    li += 1
                else:
                    a[k] = right[ri]
                    ri += 1
                ops += 1
                states.append(list(a))
                active.append((k, min(end - 1, mid + ri)))
                ops_counts.append(ops)
                k += 1
            while li < len(left):
                a[k] = left[li]
                li += 1
                ops += 1
                states.append(list(a))
                active.append((k, k))
                ops_counts.append(ops)
                k += 1
            while ri < len(right):
                a[k] = right[ri]
                ri += 1
                ops += 1
                states.append(list(a))
                active.append((k, k))
                ops_counts.append(ops)
                k += 1
        width *= 2

    return AlgoTrace(
        name="MERGESORT",
        big_o="O(n log n)",
        accent_rgb=(168, 85, 247),
        states=states,
        active_indices=active,
        ops_counts=ops_counts,
        total_ops=ops,
    )


def _trace_radixsort(arr: list[int]) -> AlgoTrace:
    a = list(arr)
    max_val = max(a) if a else 0
    states: list[list[int]] = [list(a)]
    active: list[tuple[int, int]] = [(0, 0)]
    ops_counts: list[int] = [0]
    ops = 0

    exp = 1
    while max_val // exp > 0:
        buckets: list[list[int]] = [[] for _ in range(10)]
        for idx, val in enumerate(a):
            digit = (val // exp) % 10
            buckets[digit].append(val)
            ops += 1
            if idx % 2 == 0:
                states.append(list(a))
                active.append((idx, idx))
                ops_counts.append(ops)
        out_idx = 0
        for bucket in buckets:
            for val in bucket:
                a[out_idx] = val
                ops += 1
                states.append(list(a))
                active.append((out_idx, out_idx))
                ops_counts.append(ops)
                out_idx += 1
        exp *= 10

    return AlgoTrace(
        name="RADIXSORT",
        big_o="O(n · k)",
        accent_rgb=(52, 211, 153),
        states=states,
        active_indices=active,
        ops_counts=ops_counts,
        total_ops=ops,
    )


async def _synth_voice_async(text: str, out_mp3: Path, voice: str = "en-US-AndrewNeural") -> None:
    comm = edge_tts.Communicate(text=text, voice=voice, rate="+6%")
    await comm.save(str(out_mp3))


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
    n_elements: int,
    wav_path: Path,
) -> None:
    total_samples = int((total_frames / FPS) * SAMPLE_RATE) + SAMPLE_RATE
    audio = np.zeros(total_samples, dtype=np.float32)
    samples_per_frame = SAMPLE_RATE // FPS

    for f_idx in range(total_frames):
        # Pick highest-priority active algorithm still running
        freqs: list[float] = []
        for tr in traces:
            if f_idx <= tr.finish_frame:
                step_idx = min(
                    len(tr.states) - 1,
                    int((f_idx / max(1, tr.finish_frame)) * (len(tr.states) - 1)),
                )
                idx_a, _ = tr.active_indices[step_idx]
                val = tr.states[step_idx][min(len(tr.states[step_idx]) - 1, idx_a)]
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

    # Celebratory chime triad when each algorithm finishes
    chime_notes = [523.25, 659.25, 783.99, 1046.50]
    for tr in traces:
        start = int((tr.finish_frame / FPS) * SAMPLE_RATE)
        dur = int(0.35 * SAMPLE_RATE)
        end = min(total_samples, start + dur)
        if end > start:
            t = np.arange(end - start, dtype=np.float32) / SAMPLE_RATE
            env = np.exp(-t * 9.0) * 0.18
            chime = np.zeros_like(t)
            for note in chime_notes[:3]:
                chime += np.sin(2.0 * math.pi * note * t)
            audio[start:end] += (chime / 3.0) * env

    audio = np.clip(audio, -0.95, 0.95)
    pcm = (audio * 32767.0).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).ravel()
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(stereo.tobytes())


def _caption_chunks(text: str, total_duration_s: float) -> list[tuple[float, float, str]]:
    words = text.split()
    groups: list[str] = []
    for i in range(0, len(words), 5):
        groups.append(" ".join(words[i : i + 5]))
    if not groups:
        return []
    total_chars = sum(len(g) for g in groups) or 1
    t = 0.0
    chunks: list[tuple[float, float, str]] = []
    for g in groups:
        dur = max(0.9, (len(g) / total_chars) * (total_duration_s - 0.3))
        chunks.append((t, min(total_duration_s, t + dur), g))
        t += dur
    return chunks


def render_sorting_race_short(
    output_path: str | Path,
    *,
    seed: int = 20261231,
    n_elements: int = 180,
) -> dict[str, Any]:
    """Render a 1080x1920 60fps 3-way sorting race Short with US English voiceover."""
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

    # Normalize race speed: all 3 run at the same ops/sec rate.
    max_ops = max(tr.total_ops for tr in traces)
    race_duration_s = 22.0
    ops_per_sec = max_ops / race_duration_s
    start_delay_frames = int(2.2 * FPS)  # 2.2s hook + guess setup before bars move

    for tr in traces:
        run_frames = max(60, int((tr.total_ops / ops_per_sec) * FPS))
        tr.finish_frame = start_delay_frames + run_frames
        tr.finish_time_s = round(tr.finish_frame / FPS, 2)

    ranked = sorted(traces, key=lambda t: t.total_ops)
    for rank_idx, tr in enumerate(ranked, start=1):
        tr.rank = rank_idx

    first, second, third = ranked[0], ranked[1], ranked[2]
    narration = (
        f"Three legendary sorting algorithms. {n_elements} shuffled bars. "
        f"Which one finishes first? "
        f"Pick QuickSort, MergeSort, or RadixSort right now. "
        f"Look at {first.name.title()} pulling ahead, finishing first in just "
        f"{first.total_ops:,} operations! "
        f"{second.name.title()} takes second at {second.total_ops:,}, "
        f"and {third.name.title()} closes out at {third.total_ops:,}. "
        f"Comparison sorts hit the O of n log n limit, while RadixSort buckets digits "
        f"straight into place without a single comparison. Follow for the next showdown."
    )

    with tempfile.TemporaryDirectory(prefix="algo_race_") as tmp_str:
        tmp = Path(tmp_str)
        voice_mp3 = tmp / "voice.mp3"
        synth_wav = tmp / "synth.wav"
        silent_mp4 = tmp / "video_only.mp4"

        asyncio.run(_synth_voice_async(narration, voice_mp3))
        voice_dur = _probe_duration_s(ffmpeg_bin, voice_mp3)

        max_finish_frame = max(tr.finish_frame for tr in traces)
        total_duration_s = max(voice_dur + 1.2, (max_finish_frame / FPS) + 4.0)
        total_frames = int(math.ceil(total_duration_s * FPS))

        _generate_synth_audio(traces, total_frames, n_elements, synth_wav)
        chunks = _caption_chunks(narration, voice_dur)
        palette = _bar_palette(n_elements)

        font_title = _load_font(62, bold=True)
        font_sub = _load_font(30, bold=True)
        font_lane = _load_font(38, bold=True)
        font_badge = _load_font(26, bold=True)
        font_ops = _load_font(32, bold=True)
        font_caption = _load_font(40, bold=True)

        # Open ffmpeg rawvideo pipe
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

        rank_labels = {1: "1ST PLACE", 2: "2ND PLACE", 3: "3RD PLACE"}
        rank_colors = {1: (16, 185, 129), 2: (56, 189, 248), 3: (168, 85, 247)}

        for f_idx in range(total_frames):
            t_sec = f_idx / FPS
            frame = bg_base.copy()
            draw = ImageDraw.Draw(frame)

            # Top Hook Header (clean safe zone, zero corner watermarks)
            draw.text(
                (WIDTH // 2, 145),
                "WHICH SORT WINS?",
                fill=(248, 250, 252),
                font=font_title,
                anchor="mm",
            )
            draw.text(
                (WIDTH // 2, 212),
                f"{n_elements} SHUFFLED BARS  ·  SAME OP SPEED  ·  LIVE COUNTERS",
                fill=(56, 189, 248),
                font=font_sub,
                anchor="mm",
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

                # Lane Header
                draw.text(
                    (lane_x0 + 28, ly0 + 36),
                    tr.name,
                    fill=tr.accent_rgb,
                    font=font_lane,
                    anchor="lm",
                )
                draw.rounded_rectangle(
                    [lane_x0 + 275, ly0 + 18, lane_x0 + 420, ly0 + 54],
                    radius=10,
                    fill=(30, 41, 59),
                )
                draw.text(
                    (lane_x0 + 347, ly0 + 36),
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
                    progress = (f_idx - start_delay_frames) / max(
                        1, tr.finish_frame - start_delay_frames
                    )
                    step_idx = min(len(tr.states) - 1, int(progress * (len(tr.states) - 1)))

                cur_ops = tr.ops_counts[step_idx]
                ops_text = f"{cur_ops:,} OPS"
                draw.text(
                    (lane_x1 - 28, ly0 + 36),
                    ops_text,
                    fill=(248, 250, 252),
                    font=font_ops,
                    anchor="rm",
                )

                if done:
                    badge_txt = f"{rank_labels[tr.rank]}  ·  {tr.finish_time_s:.1f}s"
                    bx0 = lane_x1 - 265
                    draw.rounded_rectangle(
                        [bx0, ly0 + 66, lane_x1 - 24, ly0 + 102],
                        radius=10,
                        fill=rank_colors[tr.rank],
                    )
                    draw.text(
                        ((bx0 + lane_x1 - 24) // 2, ly0 + 84),
                        badge_txt,
                        fill=(9, 13, 22),
                        font=font_badge,
                        anchor="mm",
                    )

                # Bars area
                bars_bottom = ly1 - 22
                bars_max_h = lane_h - 115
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

            # Bottom Safe-Zone Captions (above Shorts bottom UI)
            active_cap = ""
            for c_start, c_end, c_txt in chunks:
                if c_start <= t_sec <= c_end:
                    active_cap = c_txt
                    break
            if active_cap:
                draw.rounded_rectangle(
                    [72, 1548, WIDTH - 72, 1692],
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

        # Mix voiceover (lead) + synth audio + loudnorm (-14 LUFS)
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
        subprocess.run(mix_cmd, capture_output=True, text=True, check=True)

    sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
    final_dur = _probe_duration_s(ffmpeg_bin, out_file)

    return {
        "output_path": str(out_file),
        "duration_s": round(final_dur, 2),
        "seed": seed,
        "n_elements": n_elements,
        "finish_order": [tr.name for tr in ranked],
        "ops_by_algo": {tr.name: tr.total_ops for tr in ranked},
        "finish_times_s": {tr.name: tr.finish_time_s for tr in ranked},
        "narration": narration,
        "content_sha256": sha256,
        "dna": {
            "concept_key": "sorting_algorithm_race",
            "mode": "sorting_race",
            "map_variant": "3way_bar_race",
            "layout_structure": "3_lane_stacked_bar_race",
            "topic_summary": (
                f"3-way synchronized race ({n_elements} bars): "
                f"{first.name} ({first.total_ops:,} ops) beats {second.name} & {third.name}."
            ),
            "mechanics": [
                "quicksort_partition",
                "mergesort_divide_conquer",
                "radixsort_lsd_buckets",
                "live_ops_counter",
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
