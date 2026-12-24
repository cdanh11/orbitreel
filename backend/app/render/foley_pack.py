"""Procedural stereo 48kHz Foley SFX pack generator for AI Story & ASMR pipelines."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from app.core.paths import SFX_DIR

FOLEY_CUES: tuple[str, ...] = (
    "crystal_slice",
    "ice_crunch",
    "pan_sizzle",
    "knife_chop",
    "brick_snap",
    "coin_burst",
    "countdown_tick",
    "reveal_chime",
    "level_up",
    "lab_bubble",
)

_LEGACY_CUES: tuple[str, ...] = ("ding", "pop", "riser", "whoosh")


def _write_stereo_wav(path: Path, stereo: np.ndarray, sample_rate: int = 48000) -> None:
    peak = float(np.max(np.abs(stereo)))
    if peak > 1e-5:
        stereo = stereo * (0.86 / max(peak, 0.86))
    pcm16 = np.clip(stereo * 32767.0, -32768.0, 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())


def _mono_to_stereo(mono: np.ndarray, spread: float = 0.10, delay_samp: int = 18) -> np.ndarray:
    out = np.empty((len(mono), 2), dtype=np.float32)
    out[:, 0] = mono * (1.0 - spread * 0.5)
    out[:, 1] = np.roll(mono, delay_samp) * (1.0 + spread * 0.5)
    return out


def _synth_cue(cue: str, sr: int, rng: np.random.Generator) -> np.ndarray:
    if cue == "crystal_slice":
        n = int(0.42 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        nz = rng.standard_normal(n).astype(np.float32)
        hp = nz - np.roll(nz, 1) * 0.85
        f_sw = 2600.0 + 3800.0 * (1.0 - np.exp(-16.0 * t))
        ph = 2.0 * np.pi * np.cumsum(f_sw) / float(sr)
        slice_tone = np.sin(ph) * np.minimum(1.0, t / 0.004) * np.exp(-14.0 * t)
        shimmer = 0.35 * np.sin(2.0 * np.pi * 4186.0 * t) * np.exp(-16.0 * t) + 0.25 * np.sin(
            2.0 * np.pi * 5587.0 * t
        ) * np.exp(-20.0 * t)
        crackle = 0.26 * hp * np.exp(-28.0 * t)
        return _mono_to_stereo((0.55 * slice_tone + shimmer + crackle) * 0.72, 0.18, 24)

    if cue == "ice_crunch":
        n = int(0.32 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        nz = rng.standard_normal(n).astype(np.float32)
        hp = nz - np.roll(nz, 1) * 0.88 - np.roll(nz, 3) * 0.25
        bursts = np.zeros(n, dtype=np.float32)
        for off in (0.0, 0.045, 0.095, 0.145):
            idx0 = int(off * sr)
            if idx0 < n:
                tb = t[: n - idx0]
                bursts[idx0:] += np.exp(-95.0 * tb) * (
                    0.6 * hp[: n - idx0] + 0.4 * np.sin(2.0 * np.pi * 3450.0 * tb)
                )
        return _mono_to_stereo(bursts * 0.65, 0.22, 32)

    if cue == "pan_sizzle":
        n = int(0.65 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        nz = rng.standard_normal(n).astype(np.float32)
        hp = nz - np.roll(nz, 1) * 0.75
        pops = (np.abs(rng.standard_normal(n).astype(np.float32)) > 2.05).astype(np.float32)
        env = np.minimum(1.0, t / 0.03) * np.exp(-3.2 * t)
        sizzle = (0.32 * hp + 0.52 * hp * pops) * env
        return _mono_to_stereo(sizzle * 0.65, 0.25, 40)

    if cue == "knife_chop":
        n = int(0.18 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        nz = rng.standard_normal(n).astype(np.float32)
        thud = np.sin(2.0 * np.pi * 240.0 * t) * np.exp(-42.0 * t)
        wood = 0.55 * np.sin(2.0 * np.pi * 680.0 * t) * np.exp(-55.0 * t) + 0.35 * np.sin(
            2.0 * np.pi * 1180.0 * t
        ) * np.exp(-75.0 * t)
        snap = 0.30 * (nz - np.roll(nz, 1) * 0.7) * np.exp(-120.0 * t)
        return _mono_to_stereo((0.5 * thud + wood + snap) * 0.75, 0.08, 12)

    if cue == "brick_snap":
        n = int(0.16 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        att = np.minimum(1.0, t / 0.001)
        snap = att * (
            0.60 * np.sin(2.0 * np.pi * 1240.0 * t) * np.exp(-78.0 * t)
            + 0.45 * np.sin(2.0 * np.pi * 2480.0 * t) * np.exp(-105.0 * t)
            + 0.28 * np.sin(2.0 * np.pi * 420.0 * t) * np.exp(-48.0 * t)
        )
        return _mono_to_stereo(snap * 0.78, 0.08, 10)

    if cue == "coin_burst":
        n = int(0.50 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        out = np.zeros(n, dtype=np.float32)
        for k, (delay, f1, f2) in enumerate(
            ((0.0, 987.77, 1318.51), (0.07, 1174.66, 1567.98), (0.14, 1318.51, 1975.53))
        ):
            idx0 = int(delay * sr)
            if idx0 < n:
                tc = t[: n - idx0]
                sw = int(0.055 * sr)
                freq = np.where(np.arange(len(tc)) < sw, f1, f2)
                tone = np.sin(2.0 * np.pi * freq * tc) + 0.25 * np.sin(4.0 * np.pi * freq * tc)
                out[idx0:] += (
                    (0.45 - k * 0.05) * tone * np.minimum(1.0, tc / 0.002) * np.exp(-12.0 * tc)
                )
        return _mono_to_stereo(out * 0.65, 0.20, 26)

    if cue == "countdown_tick":
        n = int(0.14 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        tick = np.minimum(1.0, t / 0.001) * (
            0.65 * np.sin(2.0 * np.pi * 1567.98 * t) * np.exp(-62.0 * t)
            + 0.30 * np.sin(2.0 * np.pi * 3135.96 * t) * np.exp(-90.0 * t)
        )
        return _mono_to_stereo(tick * 0.72, 0.06, 8)

    if cue == "reveal_chime":
        n = int(0.75 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        out = np.zeros(n, dtype=np.float32)
        for idx_n, (delay, freq) in enumerate(
            ((0.0, 523.25), (0.06, 659.25), (0.12, 783.99), (0.18, 1046.50), (0.24, 1567.98))
        ):
            idx0 = int(delay * sr)
            if idx0 < n:
                tn = t[: n - idx0]
                env = np.minimum(1.0, tn / 0.004) * np.exp(-6.5 * tn)
                tone = (
                    np.sin(2.0 * np.pi * freq * tn) + 0.28 * np.sin(4.0 * np.pi * freq * tn)
                ) * env
                out[idx0:] += tone * (0.36 - idx_n * 0.03)
        return _mono_to_stereo(out * 0.72, 0.24, 34)

    if cue == "level_up":
        n = int(0.55 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        out = np.zeros(n, dtype=np.float32)
        for idx_n, (delay, freq) in enumerate(
            ((0.0, 440.0), (0.075, 554.37), (0.15, 659.25), (0.225, 880.0))
        ):
            idx0 = int(delay * sr)
            if idx0 < n:
                tn = t[: n - idx0]
                env = np.minimum(1.0, tn / 0.003) * np.exp(-9.5 * tn)
                out[idx0:] += (
                    (np.sin(2.0 * np.pi * freq * tn) + 0.24 * np.sin(4.0 * np.pi * freq * tn))
                    * env
                    * (0.38 - idx_n * 0.03)
                )
        return _mono_to_stereo(out * 0.72, 0.18, 20)

    # Default: lab_bubble
    n = int(0.36 * sr)
    t = np.arange(n, dtype=np.float32) / float(sr)
    out = np.zeros(n, dtype=np.float32)
    for delay, f0, f1 in ((0.0, 210.0, 640.0), (0.11, 290.0, 780.0), (0.21, 340.0, 920.0)):
        idx0 = int(delay * sr)
        if idx0 < n:
            tb = t[: n - idx0]
            sweep = np.minimum(1.0, tb / 0.055)
            freq = f0 + (f1 - f0) * (sweep**1.5)
            ph = 2.0 * np.pi * np.cumsum(freq) / float(sr)
            env = np.minimum(1.0, tb / 0.004) * np.exp(-28.0 * np.maximum(0.0, tb - 0.02))
            out[idx0:] += np.sin(ph) * env * 0.45
    return _mono_to_stereo(out * 0.75, 0.14, 16)


def ensure_foley_sfx_pack(sfx_dir: Path | None = None, force: bool = False) -> dict[str, Path]:
    """Ensure all 10 procedural 48kHz stereo Foley WAVs exist and return cue -> Path mapping."""
    target_dir = Path(sfx_dir) if sfx_dir is not None else SFX_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(5400)
    sample_rate = 48000

    result: dict[str, Path] = {}
    for cue in FOLEY_CUES:
        wav_path = target_dir / f"{cue}.wav"
        if force or not wav_path.exists() or wav_path.stat().st_size < 1024:
            stereo = _synth_cue(cue, sample_rate, rng)
            _write_stereo_wav(wav_path, stereo, sample_rate=sample_rate)
        result[cue] = wav_path

    for legacy in _LEGACY_CUES:
        legacy_path = target_dir / f"{legacy}.wav"
        if legacy_path.exists() and legacy_path.stat().st_size > 0:
            result[legacy] = legacy_path

    return result
