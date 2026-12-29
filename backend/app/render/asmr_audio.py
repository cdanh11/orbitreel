"""Hybrid MIDI + procedural Foley stereo ASMR audio synthesizer (vectorized NumPy)."""

from __future__ import annotations

import math
import random
import tempfile
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MELODY_NAMES: tuple[str, ...] = (
    "canon_in_d",
    "fur_elise",
    "moonlight_sonata",
    "sakura_jp",
    "interstellar_pulse",
)

# Real recognizable note-by-note frequencies in Hz (48 notes per melody).
MELODIES_HZ: dict[str, list[float]] = {
    # Pachelbel's Canon in D (D major)
    "canon_in_d": [
        739.99,
        659.25,
        587.33,
        554.37,
        493.88,
        440.00,
        493.88,
        554.37,
        587.33,
        554.37,
        493.88,
        440.00,
        392.00,
        369.99,
        392.00,
        329.63,
        293.66,
        369.99,
        440.00,
        392.00,
        369.99,
        293.66,
        369.99,
        329.63,
        293.66,
        493.88,
        587.33,
        440.00,
        392.00,
        493.88,
        440.00,
        392.00,
        369.99,
        587.33,
        554.37,
        587.33,
        739.99,
        587.33,
        880.00,
        987.77,
        783.99,
        880.00,
        739.99,
        587.33,
        493.88,
        392.00,
        440.00,
        554.37,
    ],
    # Beethoven - Für Elise (A minor)
    "fur_elise": [
        659.25,
        622.25,
        659.25,
        622.25,
        659.25,
        493.88,
        587.33,
        523.25,
        440.00,
        261.63,
        329.63,
        440.00,
        493.88,
        329.63,
        415.30,
        493.88,
        523.25,
        329.63,
        659.25,
        622.25,
        659.25,
        622.25,
        659.25,
        493.88,
        587.33,
        523.25,
        440.00,
        261.63,
        329.63,
        440.00,
        493.88,
        329.63,
        523.25,
        493.88,
        440.00,
        493.88,
        523.25,
        587.33,
        659.25,
        392.00,
        698.46,
        659.25,
        587.33,
        349.23,
        659.25,
        587.33,
        523.25,
        329.63,
    ],
    # Beethoven - Moonlight Sonata (C# minor triplet arpeggio motif)
    "moonlight_sonata": [
        207.65,
        277.18,
        329.63,
        207.65,
        277.18,
        329.63,
        207.65,
        277.18,
        329.63,
        207.65,
        277.18,
        329.63,
        220.00,
        277.18,
        329.63,
        220.00,
        293.66,
        369.99,
        207.65,
        261.63,
        369.99,
        207.65,
        277.18,
        329.63,
        207.65,
        277.18,
        311.13,
        185.00,
        261.63,
        311.13,
        207.65,
        277.18,
        329.63,
        415.30,
        415.30,
        440.00,
        207.65,
        277.18,
        329.63,
        415.30,
        369.99,
        415.30,
        246.94,
        329.63,
        415.30,
        493.88,
        440.00,
        369.99,
    ],
    # Sakura Sakura (Japanese pentatonic motif: E-E-F#-E-E-F#-E-F#-G-F#-E-C-B...)
    "sakura_jp": [
        659.25,
        659.25,
        739.99,
        659.25,
        659.25,
        739.99,
        659.25,
        739.99,
        783.99,
        739.99,
        659.25,
        523.25,
        493.88,
        523.25,
        659.25,
        523.25,
        493.88,
        440.00,
        369.99,
        329.63,
        369.99,
        493.88,
        523.25,
        493.88,
        659.25,
        659.25,
        739.99,
        659.25,
        659.25,
        739.99,
        659.25,
        739.99,
        783.99,
        739.99,
        659.25,
        523.25,
        493.88,
        523.25,
        659.25,
        739.99,
        783.99,
        659.25,
        523.25,
        493.88,
        440.00,
        369.99,
        329.63,
        493.88,
    ],
    # Interstellar (Dorian A-E motif)
    "interstellar_pulse": [
        440.00,
        659.25,
        440.00,
        659.25,
        493.88,
        659.25,
        493.88,
        659.25,
        523.25,
        659.25,
        523.25,
        659.25,
        587.33,
        659.25,
        587.33,
        659.25,
        523.25,
        659.25,
        493.88,
        659.25,
        440.00,
        659.25,
        392.00,
        587.33,
        440.00,
        659.25,
        493.88,
        659.25,
        523.25,
        659.25,
        587.33,
        659.25,
        659.25,
        880.00,
        659.25,
        880.00,
        587.33,
        880.00,
        523.25,
        880.00,
        493.88,
        783.99,
        440.00,
        659.25,
        392.00,
        587.33,
        440.00,
        659.25,
    ],
}

_FALLBACK_SCALE_HZ: list[float] = [
    261.63,
    293.66,
    329.63,
    392.00,
    440.00,
    523.25,
    587.33,
    659.25,
    783.99,
    880.00,
]

_FOLEY_NAMES: tuple[str, ...] = (
    "glass_clink",
    "glass_shatter",
    "wood_tock",
    "bubble_bloop",
    "slime_squish",
    "rubber_boing",
    "ice_crack",
    "lava_sizzle",
    "tile_flip",
    "gate_chime",
    "boost_whoosh",
    "hydraulic_hum",
    "electric_zap",
    "sand_crackle",
)


@dataclass
class AudioEvent:
    """Single audio event with optional procedural Foley layer and explicit pitch."""

    time_s: float
    note_idx: int
    x_norm: float = 0.5
    intensity: float = 0.85
    is_chord: bool = False
    event_type: str = "hit"  # "hit" | "chord" | "boom"
    foley: str = ""
    freq_hz: float | None = None


def choose_melody_for_language(
    language: str,
    melody: str = "auto",
    seed: int | None = None,
) -> str:
    """Select an appropriate melody name for language unless explicitly specified."""
    if melody in MELODIES_HZ:
        return melody
    lang = (language or "en").strip().lower()[:2]
    if lang == "ja":
        return "sakura_jp"
    pool = ("canon_in_d", "interstellar_pulse", "fur_elise", "moonlight_sonata")
    if seed is not None:
        return pool[abs(int(seed)) % len(pool)]
    return random.choice(pool)


def _build_foley_bank(sample_rate: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Precompute stereo procedural Foley buffers (shape (N, 2), float32)."""
    bank: dict[str, np.ndarray] = {}

    def _mono_to_stereo(wave_1d: np.ndarray, spread: float = 0.12) -> np.ndarray:
        out = np.empty((len(wave_1d), 2), dtype=np.float32)
        out[:, 0] = wave_1d * (1.0 - spread * 0.5)
        out[:, 1] = wave_1d * (1.0 + spread * 0.5)
        return out

    # 1. glass_clink: bright 2.2k / 3.8k / 5.4k inharmonic ring
    n = int(0.28 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    att = np.minimum(1.0, t / 0.0012)
    clink = att * (
        0.52 * np.sin(2.0 * np.pi * 2240.0 * t) * np.exp(-22.0 * t)
        + 0.34 * np.sin(2.0 * np.pi * 3810.0 * t) * np.exp(-30.0 * t)
        + 0.22 * np.sin(2.0 * np.pi * 5420.0 * t) * np.exp(-42.0 * t)
    )
    bank["glass_clink"] = _mono_to_stereo(clink * 0.42, spread=0.1)

    # 2. glass_shatter: bandpassed crackle + descending glass shards
    n = int(0.46 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    noise = rng.standard_normal(n).astype(np.float32)
    hp_noise = noise - np.roll(noise, 2) * 0.6 - np.roll(noise, 5) * 0.35
    crackle_env = np.minimum(1.0, t / 0.002) * np.exp(-13.0 * t)
    shards = np.zeros(n, dtype=np.float32)
    for k, (f0, f1, delay) in enumerate(
        (
            (4600.0, 2900.0, 0.0),
            (5400.0, 3200.0, 0.03),
            (3900.0, 2200.0, 0.065),
            (6100.0, 3700.0, 0.11),
            (4200.0, 2500.0, 0.16),
        )
    ):
        idx0 = int(delay * sample_rate)
        if idx0 < n:
            ts = t[: n - idx0]
            freq_s = f1 + (f0 - f1) * np.exp(-18.0 * ts)
            ph = 2.0 * np.pi * np.cumsum(freq_s) / float(sample_rate)
            shards[idx0:] += (0.28 - k * 0.03) * np.sin(ph) * np.exp(-24.0 * ts)
    shatter = 0.28 * hp_noise * crackle_env + shards
    st = np.empty((n, 2), dtype=np.float32)
    st[:, 0] = shatter * 0.95 + np.roll(shards, 120) * 0.35
    st[:, 1] = shatter * 0.95 + np.roll(shards, -120) * 0.35
    bank["glass_shatter"] = st * 0.55

    # 3. wood_tock: warm 420-850Hz short click
    n = int(0.11 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    tock = np.minimum(1.0, t / 0.001) * (
        0.65 * np.sin(2.0 * np.pi * 560.0 * t) * np.exp(-46.0 * t)
        + 0.35 * np.sin(2.0 * np.pi * 845.0 * t) * np.exp(-65.0 * t)
        + 0.18 * np.sin(2.0 * np.pi * 425.0 * t) * np.exp(-38.0 * t)
    )
    bank["wood_tock"] = _mono_to_stereo(tock * 0.45, spread=0.05)

    # 4. bubble_bloop: chirp sweep up 180->620Hz in 45ms
    n = int(0.08 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    sweep_t = np.minimum(1.0, t / 0.045)
    f_bloop = 180.0 + 440.0 * (sweep_t**1.6)
    ph = 2.0 * np.pi * np.cumsum(f_bloop) / float(sample_rate)
    env = np.minimum(1.0, t / 0.004) * np.exp(-38.0 * np.maximum(0.0, t - 0.015))
    bloop = np.sin(ph) * env * 0.45
    bank["bubble_bloop"] = _mono_to_stereo(bloop, spread=0.08)

    # 5. slime_squish: low resonant formant + wet noise burst
    n = int(0.16 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    f_form = 135.0 + 175.0 * np.sin(np.pi * np.minimum(1.0, t / 0.09))
    ph = 2.0 * np.pi * np.cumsum(f_form) / float(sample_rate)
    wet_n = rng.standard_normal(n).astype(np.float32)
    wet_smooth = 0.45 * wet_n + 0.35 * np.roll(wet_n, 1) - 0.55 * np.roll(wet_n, 4)
    squish_env = np.minimum(1.0, t / 0.012) * np.exp(-22.0 * t)
    squish = (0.58 * np.sin(ph) + 0.25 * wet_smooth) * squish_env
    bank["slime_squish"] = _mono_to_stereo(squish * 0.44, spread=0.15)

    # 6. rubber_boing: 140->340Hz spring wobble
    n = int(0.24 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    f_boing = 140.0 + 200.0 * (1.0 - np.exp(-22.0 * t)) + 34.0 * np.sin(2.0 * np.pi * 24.0 * t)
    ph = 2.0 * np.pi * np.cumsum(f_boing) / float(sample_rate)
    env = np.minimum(1.0, t / 0.003) * np.exp(-12.5 * t)
    boing = (np.sin(ph) + 0.22 * np.sin(2.0 * ph)) * env
    bank["rubber_boing"] = _mono_to_stereo(boing * 0.38, spread=0.08)

    # 7. ice_crack: sharp 15ms high crack + micro-ticks
    n = int(0.14 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    nz = rng.standard_normal(n).astype(np.float32)
    hi = nz - np.roll(nz, 1) * 0.85
    crack = hi * np.exp(-180.0 * t) * 0.55
    ticks = 0.30 * np.sin(2.0 * np.pi * 3400.0 * t) * np.exp(-130.0 * t) + 0.22 * np.sin(
        2.0 * np.pi * 5100.0 * np.maximum(0.0, t - 0.025)
    ) * np.exp(-150.0 * np.maximum(0.0, t - 0.025)) * (t >= 0.025)
    bank["ice_crack"] = _mono_to_stereo((crack + ticks) * 0.52, spread=0.14)

    # 8. lava_sizzle: filtered hiss + low rumble
    n = int(0.28 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    nz = rng.standard_normal(n).astype(np.float32)
    hiss = (nz - np.roll(nz, 1) * 0.72) * np.minimum(1.0, t / 0.015) * np.exp(-9.0 * t)
    rumble = np.sin(2.0 * np.pi * 78.0 * t) * np.minimum(1.0, t / 0.02) * np.exp(-8.0 * t)
    sizzle = 0.24 * hiss + 0.22 * rumble
    bank["lava_sizzle"] = _mono_to_stereo(sizzle, spread=0.22)

    # 9. tile_flip: crisp tactile tick
    n = int(0.06 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    tick = np.minimum(1.0, t / 0.0008) * (
        0.55 * np.sin(2.0 * np.pi * 1380.0 * t) * np.exp(-95.0 * t)
        + 0.40 * np.sin(2.0 * np.pi * 2760.0 * t) * np.exp(-125.0 * t)
    )
    bank["tile_flip"] = _mono_to_stereo(tick * 0.42, spread=0.06)

    # 10. gate_chime: bright octave shimmer
    n = int(0.32 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    att = np.minimum(1.0, t / 0.003)
    chime = att * (
        0.46 * np.sin(2.0 * np.pi * 1046.50 * t) * np.exp(-11.0 * t)
        + 0.32 * np.sin(2.0 * np.pi * 2093.00 * t) * np.exp(-14.0 * t)
        + 0.18 * np.sin(2.0 * np.pi * 3135.96 * t) * np.exp(-18.0 * t)
    )
    bank["gate_chime"] = _mono_to_stereo(chime * 0.36, spread=0.18)

    # 11. boost_whoosh: rising stereo sweep
    n = int(0.26 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    nz = rng.standard_normal(n).astype(np.float32)
    nz_bp = 0.5 * nz - 0.5 * np.roll(nz, 3)
    f_w = 240.0 + 1350.0 * (t / 0.26) ** 1.5
    ph = 2.0 * np.pi * np.cumsum(f_w) / float(sample_rate)
    env = np.sin(np.pi * np.minimum(1.0, t / 0.26))
    whoosh_l = (0.28 * np.sin(ph) + 0.18 * nz_bp) * env
    whoosh_r = (0.28 * np.sin(ph + 0.4) + 0.18 * np.roll(nz_bp, 18)) * env
    st_w = np.empty((n, 2), dtype=np.float32)
    st_w[:, 0] = whoosh_l * 0.45
    st_w[:, 1] = whoosh_r * 0.45
    bank["boost_whoosh"] = st_w

    # 12. hydraulic_hum: warm 65Hz mechanical compression pulse + crisp sub-crunch harmonic
    n = int(0.24 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    env_h = np.minimum(1.0, t / 0.012) * np.exp(-9.5 * t)
    nz_h = rng.standard_normal(n).astype(np.float32)
    crunch = (nz_h - np.roll(nz_h, 2) * 0.65) * np.minimum(1.0, t / 0.002) * np.exp(-52.0 * t)
    hum = (
        0.58 * np.sin(2.0 * np.pi * 65.0 * t)
        + 0.28 * np.sin(2.0 * np.pi * 130.0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 195.0 * t)
    ) * env_h + 0.22 * crunch
    bank["hydraulic_hum"] = _mono_to_stereo(hum * 0.48, spread=0.08)

    # 13. electric_zap: snappy high-frequency crackling arc + brief FM snap
    n = int(0.14 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    nz_e = rng.standard_normal(n).astype(np.float32)
    arc = (nz_e - np.roll(nz_e, 1) * 0.90) * np.exp(-42.0 * t)
    f_zap = 920.0 + 2300.0 * np.exp(-32.0 * t) + 520.0 * np.sin(2.0 * np.pi * 110.0 * t)
    ph_z = 2.0 * np.pi * np.cumsum(f_zap) / float(sample_rate)
    snap = np.sin(ph_z) * np.minimum(1.0, t / 0.001) * np.exp(-26.0 * t)
    zap_l = (0.45 * snap + 0.30 * arc) * 0.55
    zap_r = (0.45 * snap + 0.30 * np.roll(arc, 14)) * 0.55
    st_z = np.empty((n, 2), dtype=np.float32)
    st_z[:, 0] = zap_l
    st_z[:, 1] = zap_r
    bank["electric_zap"] = st_z

    # 14. sand_crackle: soft granular high-passed micro-shimmer burst
    n = int(0.12 * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    nz_s = rng.standard_normal(n).astype(np.float32)
    hp_s = nz_s - np.roll(nz_s, 1) * 0.88 - np.roll(nz_s, 3) * 0.25
    grain_gate = (np.abs(rng.standard_normal(n).astype(np.float32)) > 1.35).astype(np.float32)
    env_s = np.minimum(1.0, t / 0.006) * np.exp(-22.0 * t)
    shimmer = (0.28 * hp_s + 0.42 * hp_s * grain_gate) * env_s
    st_s = np.empty((n, 2), dtype=np.float32)
    st_s[:, 0] = shimmer * 0.44
    st_s[:, 1] = np.roll(shimmer, 22) * 0.44
    bank["sand_crackle"] = st_s

    return bank


def synthesize_hybrid_asmr_audio(
    events: list[AudioEvent],
    duration_s: float,
    scale_name: str = "pentatonic_warm",
    melody_name: str = "canon_in_d",
    sample_rate: int = 48000,
    wav_path: Path | None = None,
) -> Path:
    """Synthesize Hybrid MIDI melody + crisp procedural Foley + Act 3 Sub-Bass Boom WAV."""
    resolved_melody = melody_name if melody_name in MELODIES_HZ else "canon_in_d"
    melody_notes = MELODIES_HZ[resolved_melody]
    n_melody = len(melody_notes)

    n_samples = max(int(duration_s * sample_rate), sample_rate)
    mix = np.zeros((n_samples, 2), dtype=np.float32)

    # Gentle warm ambient drone bed (-30 dB) matching melody root
    t_full = np.arange(n_samples, dtype=np.float32) / float(sample_rate)
    root_hz = melody_notes[0] * 0.25 if melody_notes[0] > 420.0 else melody_notes[0] * 0.5
    fifth_hz = root_hz * 1.5
    drone = 0.018 * np.sin(2.0 * np.pi * root_hz * t_full) + 0.012 * np.sin(
        2.0 * np.pi * fifth_hz * t_full
    )
    fade_samples = min(int(0.8 * sample_rate), n_samples // 4)
    if fade_samples > 0:
        drone[:fade_samples] *= np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
        drone[-fade_samples:] *= np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
    mix[:, 0] += drone
    mix[:, 1] += drone * 0.96

    # Precomputed envelopes for plucked Kalimba/Harp/Marimba MIDI note
    hit_dur = 0.52
    hit_len = int(hit_dur * sample_rate)
    t_hit = np.arange(hit_len, dtype=np.float32) / float(sample_rate)
    attack = np.minimum(1.0, t_hit / 0.0040)
    env_fund = attack * np.exp(-6.8 * t_hit)
    env_harm2 = attack * np.exp(-13.5 * t_hit)
    env_harm3 = attack * np.exp(-26.0 * t_hit)
    env_click = attack * np.exp(-90.0 * t_hit)

    # Sub-Bass Boom sweep (95 Hz -> 34 Hz over 0.75s) for Act 3 Finale
    boom_len = int(0.75 * sample_rate)
    t_boom = np.arange(boom_len, dtype=np.float32) / float(sample_rate)
    f_sweep = 34.0 + 61.0 * np.exp(-5.6 * t_boom)
    phase_boom = 2.0 * np.pi * np.cumsum(f_sweep) / float(sample_rate)
    env_boom = np.minimum(1.0, t_boom / 0.007) * np.exp(-4.2 * t_boom)
    boom_wave = 0.52 * np.sin(phase_boom) * env_boom

    # Precomputed Foley buffers
    rng = np.random.default_rng(1337 + len(events))
    foley_bank = _build_foley_bank(sample_rate, rng)

    last_note_t = -1.0
    last_foley_t: dict[str, float] = {}

    for ev in sorted(events, key=lambda item: item.time_s):
        if ev.time_s < 0.0 or ev.time_s >= duration_s - 0.03:
            continue

        is_boom = ev.event_type == "boom"
        is_chord = ev.is_chord or ev.event_type == "chord"
        x_clamped = max(0.05, min(0.95, float(ev.x_norm)))
        pan_angle = x_clamped * (math.pi * 0.5)
        gain_l = math.cos(pan_angle)
        gain_r = math.sin(pan_angle)
        intensity = max(0.1, min(1.3, float(ev.intensity)))

        # Layer (c): Boom sub-bass drop
        if is_boom:
            start_b = int(ev.time_s * sample_rate)
            avail_b = min(boom_len, n_samples - start_b)
            if avail_b > 32:
                mix[start_b : start_b + avail_b, 0] += boom_wave[:avail_b]
                mix[start_b : start_b + avail_b, 1] += boom_wave[:avail_b]

        # Layer (b): Procedural Foley voice (if specified)
        foley_key = (ev.foley or "").strip()
        if foley_key in foley_bank:
            prev_ft = last_foley_t.get(foley_key, -1.0)
            if is_boom or (ev.time_s - prev_ft >= 0.014):
                last_foley_t[foley_key] = ev.time_s
                f_buf = foley_bank[foley_key]
                f_start = int(ev.time_s * sample_rate)
                f_avail = min(len(f_buf), n_samples - f_start)
                if f_avail > 16:
                    f_scale = intensity * 0.92
                    mix[f_start : f_start + f_avail, 0] += f_buf[:f_avail, 0] * gain_l * f_scale
                    mix[f_start : f_start + f_avail, 1] += f_buf[:f_avail, 1] * gain_r * f_scale

        # Layer (a): Plucked Kalimba/Harp/Marimba MIDI melody note
        if not is_boom and not is_chord and (ev.time_s - last_note_t < 0.015):
            continue
        last_note_t = ev.time_s

        if is_boom:
            sub_offsets = [
                (0.0, 0, 1.0),
                (0.036, 2, 0.85),
                (0.072, 4, 0.78),
                (0.112, 7, 0.72),
                (0.156, 9, 0.65),
            ]
        elif is_chord:
            sub_offsets = [(0.0, 0, 1.0), (0.038, 2, 0.74), (0.076, 4, 0.58)]
        else:
            sub_offsets = [(0.0, 0, 1.0)]

        base_freq = float(ev.freq_hz) if ev.freq_hz and ev.freq_hz > 20.0 else None

        for idx_sub, (delay_s, note_shift, sub_gain) in enumerate(sub_offsets):
            start_idx = int((ev.time_s + delay_s) * sample_rate)
            if start_idx >= n_samples - 32:
                continue
            avail = min(hit_len, n_samples - start_idx)
            if base_freq is not None:
                # Harmonic ratio shift for chord/boom arpeggios when explicit freq_hz is provided
                ratios = (1.0, 1.25, 1.5, 1.875, 2.0)
                freq = base_freq * ratios[min(idx_sub, len(ratios) - 1)]
            else:
                freq = melody_notes[(ev.note_idx + note_shift) % n_melody]

            tw = t_hit[:avail]
            ph = 2.0 * np.pi * freq * tw
            tone = (
                np.sin(ph) * env_fund[:avail]
                + 0.28 * np.sin(2.0 * ph) * env_harm2[:avail]
                + 0.12 * np.sin(3.0 * ph) * env_harm3[:avail]
                + 0.11 * np.sin(4.0 * ph) * env_click[:avail]
            ) * (0.25 * intensity * sub_gain)

            if is_boom and idx_sub % 2 == 1:
                mix[start_idx : start_idx + avail, 0] += tone * gain_r
                mix[start_idx : start_idx + avail, 1] += tone * gain_l
            else:
                mix[start_idx : start_idx + avail, 0] += tone * gain_l
                mix[start_idx : start_idx + avail, 1] += tone * gain_r

    # 4-tap cross-stereo ambient reverb
    wet = np.zeros_like(mix)
    for idx, (ms, decay) in enumerate(((31, 0.22), (53, 0.16), (79, 0.11), (113, 0.07))):
        d_samples = int(ms * sample_rate / 1000.0)
        if d_samples >= n_samples:
            continue
        src_ch = idx % 2
        dst_ch = 1 - src_ch
        wet[d_samples:, dst_ch] += mix[:-d_samples, src_ch] * decay
        wet[d_samples:, src_ch] += mix[:-d_samples, src_ch] * (decay * 0.55)

    out = np.tanh((mix + wet) * 1.15)
    peak = float(np.max(np.abs(out)))
    if peak > 1e-5:
        out = out * (0.85 / max(peak, 0.85))
    else:
        fallback_f = _FALLBACK_SCALE_HZ[0]
        out[:, 0] += 0.12 * np.sin(2.0 * np.pi * fallback_f * t_full)
        out[:, 1] += 0.12 * np.sin(2.0 * np.pi * fallback_f * t_full)

    pcm16 = np.clip(out * 32767.0, -32768.0, 32767.0).astype("<i2")
    target_wav = wav_path or Path(tempfile.gettempdir()) / f"asmr_{uuid.uuid4().hex[:8]}.wav"
    target_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return target_wav
