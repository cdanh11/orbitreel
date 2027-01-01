"""Note-per-bounce musical sequencer and 2-pass loudnorm audio synthesis."""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import wave
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.render.satisfying_core import CollisionEvent

_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)

# Structured melodic note sequences (Hz)
MELODY_PRESETS: dict[str, tuple[float, ...]] = {
    "pentatonic_arpeggio": (
        261.63,  # C4
        329.63,  # E4
        392.00,  # G4
        493.88,  # B4
        587.33,  # D5
        739.99,  # F#5
        880.00,  # A5
        783.99,  # G5
        659.25,  # E5
        523.25,  # C5
        587.33,  # D5
        783.99,  # G5
        987.77,  # B5
        1046.50,  # C6
    ),
    "bell_cascade": (
        293.66,  # D4
        369.99,  # F#4
        440.00,  # A4
        554.37,  # C#5
        659.25,  # E5
        739.99,  # F#5
        880.00,  # A5
        987.77,  # B5
        1174.66,  # D6
        880.00,  # A5
        739.99,  # F#5
        659.25,  # E5
    ),
    "harmonic_minor": (
        220.00,  # A3
        261.63,  # C4
        329.63,  # E4
        415.30,  # G#4
        440.00,  # A4
        493.88,  # B4
        523.25,  # C5
        659.25,  # E5
        698.46,  # F5
        830.61,  # G#5
        880.00,  # A5
        659.25,  # E5
    ),
    "lofi_chimes": (
        349.23,  # F4
        440.00,  # A4
        523.25,  # C5
        659.25,  # E5
        783.99,  # G5
        880.00,  # A5
        587.33,  # D5
        698.46,  # F5
        783.99,  # G5
        523.25,  # C5
        659.25,  # E5
        440.00,  # A4
    ),
}


def _synth_note_voice(
    t: np.ndarray,
    freq: float,
    melody: str,
    kind: str,
    impulse_norm: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Synthesize a musical note layered with crisp impact transient and sub-bass."""
    # 1. Musical voice tailored to preset
    if melody == "bell_cascade":
        env = np.exp(-t * 9.5) * (1.0 - np.exp(-t * 500.0))
        musical = (
            0.55 * np.sin(2.0 * math.pi * freq * t)
            + 0.28 * np.sin(2.0 * math.pi * freq * 2.0 * t)
            + 0.17 * np.sin(2.0 * math.pi * freq * 3.01 * t) * np.exp(-t * 16.0)
        ) * env
    elif melody == "harmonic_minor":
        env = np.exp(-t * 11.0) * (1.0 - np.exp(-t * 420.0))
        musical = (
            0.62 * np.sin(2.0 * math.pi * freq * t)
            + 0.24 * np.sin(2.0 * math.pi * freq * 2.0 * t)
            + 0.14 * np.sin(2.0 * math.pi * freq * 4.0 * t) * np.exp(-t * 20.0)
        ) * env
    elif melody == "lofi_chimes":
        env = np.exp(-t * 8.0) * (1.0 - np.exp(-t * 260.0))
        musical = (
            0.70 * np.sin(2.0 * math.pi * freq * t)
            + 0.22 * np.sin(2.0 * math.pi * freq * 2.0 * t)
            + 0.08 * np.sin(2.0 * math.pi * freq * 0.5 * t)
        ) * env
    else:
        # pentatonic_arpeggio: crystalline marimba-bell hybrid
        env = np.exp(-t * 10.5) * (1.0 - np.exp(-t * 460.0))
        musical = (
            0.62 * np.sin(2.0 * math.pi * freq * t)
            + 0.25 * np.sin(2.0 * math.pi * freq * 2.756 * t) * np.exp(-t * 18.0)
            + 0.13 * np.sin(2.0 * math.pi * freq * 4.0 * t) * np.exp(-t * 24.0)
        ) * env

    # 2. Crisp glass/wood transient scaled by impulse
    if kind in ("shatter", "climax", "ball_peg"):
        click_env = np.exp(-t * 75.0) * (1.0 - np.exp(-t * 1800.0))
        transient = (
            0.6 * np.sin(2.0 * math.pi * (freq * 3.1) * t)
            + 0.4 * rng.standard_normal(len(t)).astype(np.float32) * 0.35
        ) * click_env
    else:
        # Crisp woody knock
        click_env = np.exp(-t * 95.0) * (1.0 - np.exp(-t * 1600.0))
        transient = np.sin(2.0 * math.pi * 420.0 * t) * click_env

    # 3. Warm sub-bass thump scaled by impulse
    sub_env = np.exp(-t * 22.0) * (1.0 - np.exp(-t * 600.0))
    sub_freq = 58.0 + 28.0 * np.exp(-t * 45.0)
    sub_bass = np.sin(2.0 * math.pi * sub_freq * t) * sub_env

    sig = (
        0.68 * musical
        + (0.22 + 0.18 * impulse_norm) * transient
        + (0.24 + 0.26 * impulse_norm) * sub_bass
    )

    if kind in ("shatter", "climax"):
        # Shimmering octave + fifth crystal chord on fracture/climax
        chord_env = np.exp(-t * 4.5) * (1.0 - np.exp(-t * 350.0))
        chord = (
            0.35 * np.sin(2.0 * math.pi * (freq * 1.5) * t)
            + 0.35 * np.sin(2.0 * math.pi * (freq * 2.0) * t)
            + 0.25 * rng.standard_normal(len(t)).astype(np.float32) * np.exp(-t * 14.0)
        ) * chord_env
        sig = sig + chord * 0.75

    return sig.astype(np.float32)


def synthesize_melody_audio(
    events: Sequence[CollisionEvent],
    duration_s: float,
    *,
    melody: str = "pentatonic_arpeggio",
    sample_rate: int = 44100,
    out_wav: Path | None = None,
    seed: int = 42,
) -> Path:
    """Synthesize note-per-bounce stereo WAV from real pymunk CollisionEvents."""
    scale = MELODY_PRESETS.get(melody, MELODY_PRESETS["pentatonic_arpeggio"])
    n_samples = max(1, int(round(float(duration_s) * int(sample_rate))))
    stereo = np.zeros((n_samples, 2), dtype=np.float32)

    note_len = int(0.55 * sample_rate)
    t_note = (np.arange(note_len, dtype=np.float32) / float(sample_rate))
    rng = np.random.default_rng(seed)

    # Sort chronologically and advance melody note index per real collision
    sorted_events = sorted(events, key=lambda e: e.t_sec)
    note_cursor = 0
    last_trigger_t = -1.0

    for ev in sorted_events:
        if ev.t_sec < 0.0:
            continue
        start_idx = int(round(ev.t_sec * sample_rate))
        if start_idx >= n_samples:
            continue

        # Tiny 10ms coalescing window only for simultaneous same-frame contacts
        is_shatter = ev.kind in ("shatter", "climax")
        if not is_shatter and (ev.t_sec - last_trigger_t) < 0.010:
            continue
        last_trigger_t = ev.t_sec

        freq = scale[note_cursor % len(scale)]
        note_cursor += 1

        end_idx = min(n_samples, start_idx + note_len)
        seg_len = end_idx - start_idx
        if seg_len <= 0:
            continue

        impulse_norm = float(math.tanh(max(0.0, ev.impulse) / 300.0))
        amp = (0.24 + 0.34 * impulse_norm) * (1.25 if is_shatter else 1.0)

        pan = min(1.0, max(0.0, float(ev.x_norm))) * (math.pi * 0.5)
        gain_l = math.cos(pan) * amp
        gain_r = math.sin(pan) * amp

        voice = _synth_note_voice(
            t_note[:seg_len],
            freq=freq,
            melody=melody,
            kind=ev.kind,
            impulse_norm=impulse_norm,
            rng=rng,
        )
        stereo[start_idx:end_idx, 0] += voice * gain_l
        stereo[start_idx:end_idx, 1] += voice * gain_r

    # Subtle stereo shimmer echo (85ms cross-delay) for rich ASMR sustain
    delay_samples = int(0.085 * sample_rate)
    if n_samples > delay_samples:
        stereo[delay_samples:, 0] += stereo[:-delay_samples, 1] * 0.24
        stereo[delay_samples:, 1] += stereo[:-delay_samples, 0] * 0.24

    # Gentle soft-clip limiting + RMS leveling so loudnorm hits -13.8 LUFS with TP <= -2.2 dBTP
    stereo = np.tanh(stereo * 1.25)
    rms = float(np.sqrt(np.mean(stereo * stereo))) if stereo.size else 0.0
    if rms > 1e-5:
        target_rms = 0.185  # ~ -14.6 dBFS RMS
        stereo = stereo * (target_rms / rms)
    stereo = np.tanh(stereo * 0.90)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak > 0.62:
        stereo = stereo * (0.62 / peak)  # <= -4.15 dBFS ceiling
    pcm16 = np.clip(stereo * 32767.0, -32767, 32767).astype(np.int16)

    if out_wav is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        out_path = Path(tmp.name)
        tmp.close()
    else:
        out_path = Path(out_wav)
        out_path.parent.mkdir(parents=True, exist_ok=True)

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())

    return out_path


def _resolve_ffmpeg_bin() -> str:
    try:
        return str(get_settings().resolve_ffmpeg())
    except Exception:
        return "ffmpeg"


def mux_juicy_audio(
    video_path: Path,
    wav_path: Path,
    out_path: Path,
    duration_s: float,
) -> Path:
    """Mux WAV onto MP4 using 2-pass FFmpeg loudnorm (I=-14, TP=-2.5, LRA=11, linear=true)."""
    ffmpeg_bin = _resolve_ffmpeg_bin()
    video_path = Path(video_path)
    wav_path = Path(wav_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    p1 = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(wav_path),
            "-af",
            "loudnorm=I=-13.3:TP=-2.0:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    af_filter = "loudnorm=I=-13.3:TP=-2.0:LRA=11"
    match = _LOUDNORM_JSON_RE.search(p1.stderr)
    if match:
        stats = json.loads(match.group(0))
        input_i = str(stats.get("input_i", "-inf"))
        if input_i != "-inf" and "-inf" not in str(stats.get("input_tp", "")):
            af_filter = (
                "loudnorm=I=-13.3:TP=-2.0:LRA=11:linear=true"
                f":measured_I={stats['input_i']}"
                f":measured_TP={stats['input_tp']}"
                f":measured_LRA={stats['input_lra']}"
                f":measured_thresh={stats['input_thresh']}"
                f":offset={stats['target_offset']}"
            )

    p2 = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(wav_path),
            "-t",
            f"{float(duration_s):.3f}",
            "-c:v",
            "copy",
            "-af",
            f"{af_filter},alimiter=limit=0.66:attack=0.5:release=35:level=disabled",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-movflags",
            "+faststart",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if p2.returncode != 0:
        raise RuntimeError(f"ffmpeg 2-pass loudnorm mux failed: {p2.stderr[-1200:]}")
    return out_path
