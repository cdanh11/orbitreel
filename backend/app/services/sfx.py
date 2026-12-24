"""Tạo bộ hiệu ứng âm thanh (SFX) mặc định 100% không bản quyền bằng DSP thuần Python."""

import math
import random
import struct
import wave
from pathlib import Path

from app.core.config import get_settings
from app.core.paths import ASSETS_DIR

SAMPLE_RATE = 44100
SFX_NAMES = ("whoosh", "pop", "ding", "riser")


def _default_sfx_dir() -> Path:
    settings = get_settings()
    return Path(getattr(settings, "sfx_dir", ASSETS_DIR / "sfx"))


def _write_stereo_wav(path: Path, samples: list[tuple[float, float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    for left, right in samples:
        l_clamped = max(-0.98, min(0.98, left))
        r_clamped = max(-0.98, min(0.98, right))
        frames.extend(struct.pack("<hh", int(l_clamped * 32767), int(r_clamped * 32767)))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(frames))


def _synth_whoosh(duration_s: float = 0.48) -> list[tuple[float, float]]:
    """Tiếng lướt gió/chuyển cảnh mềm mượt với nhiễu lọc thông thấp + sweep tần số."""
    n_samples = int(SAMPLE_RATE * duration_s)
    rng = random.Random(101)
    lp_l = 0.0
    lp_r = 0.0
    phase = 0.0
    out: list[tuple[float, float]] = []

    for i in range(n_samples):
        t = i / SAMPLE_RATE
        u = i / max(1, n_samples - 1)
        env = math.sin(math.pi * u) ** 1.6

        # Tần số cắt biến thiên tạo cảm giác không khí lướt qua
        cutoff = 0.04 + 0.22 * (math.sin(math.pi * u) ** 1.4)
        wn_l = rng.uniform(-1.0, 1.0)
        wn_r = rng.uniform(-1.0, 1.0)
        lp_l = lp_l + cutoff * (wn_l - lp_l)
        lp_r = lp_r + cutoff * (wn_r - lp_r)

        # Sweep nhẹ ở dải trầm-trung tạo độ dày
        freq = 130.0 + 340.0 * math.sin(math.pi * u)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        body = 0.22 * math.sin(phase)

        pan = 0.35 + 0.30 * u
        l_val = env * (0.55 * lp_l * (1.2 - pan) + body)
        r_val = env * (0.55 * lp_r * (0.5 + pan) + body)
        out.append((l_val * 0.65, r_val * 0.65))
        _ = t
    return out


def _synth_pop(duration_s: float = 0.16) -> list[tuple[float, float]]:
    """Tiếng pop gọn, ấm áp cho badge/nút bấm/text xuất hiện."""
    n_samples = int(SAMPLE_RATE * duration_s)
    phase = 0.0
    out: list[tuple[float, float]] = []

    for i in range(n_samples):
        t = i / SAMPLE_RATE
        attack = min(1.0, t / 0.004)
        decay = math.exp(-t * 32.0)
        env = attack * decay

        # Pitch rơi nhanh từ 680Hz xuống 210Hz tạo hiệu ứng bọt khí tròn trịa
        freq = 210.0 + 470.0 * math.exp(-t * 48.0)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        val = env * (0.78 * math.sin(phase) + 0.16 * math.sin(2.0 * phase))
        out.append((val * 0.65, val * 0.65))
    return out


def _synth_ding(duration_s: float = 0.90) -> list[tuple[float, float]]:
    """Tiếng chuông nhẹ (chime) trong trẻo để nhấn mạnh điểm nổi bật."""
    n_samples = int(SAMPLE_RATE * duration_s)
    partials = [
        (880.0, 0.55, 3.8),
        (1320.0, 0.26, 5.2),
        (1760.0, 0.16, 6.8),
        (2640.0, 0.08, 9.0),
    ]
    out: list[tuple[float, float]] = []

    for i in range(n_samples):
        t = i / SAMPLE_RATE
        attack = min(1.0, t / 0.006)
        fade_tail = min(1.0, (duration_s - t) / 0.06) if t > duration_s - 0.06 else 1.0
        left = 0.0
        right = 0.0
        for idx, (freq, amp, decay_rate) in enumerate(partials):
            env = attack * fade_tail * math.exp(-t * decay_rate)
            detune = 0.6 if idx % 2 == 0 else -0.6
            left += env * amp * math.sin(2.0 * math.pi * (freq + detune) * t)
            right += env * amp * math.sin(2.0 * math.pi * (freq - detune) * t)
        out.append((left * 0.55, right * 0.55))
    return out


def _synth_riser(duration_s: float = 1.20) -> list[tuple[float, float]]:
    """Tiếng riser nâng cao dần mượt mà trước khi lộ diện sản phẩm/CTA."""
    n_samples = int(SAMPLE_RATE * duration_s)
    rng = random.Random(404)
    lp = 0.0
    phase_a = 0.0
    phase_b = 0.0
    out: list[tuple[float, float]] = []

    for i in range(n_samples):
        u = i / max(1, n_samples - 1)
        # Lớn dần mượt rồi cắt gọn ở đỉnh để tạo điểm rơi sạch
        swell = (u**1.8) * (1.0 if u < 0.94 else max(0.0, (1.0 - u) / 0.06))

        freq = 160.0 * (4.0**u)  # 160Hz -> 640Hz
        phase_a += 2.0 * math.pi * freq / SAMPLE_RATE
        phase_b += 2.0 * math.pi * (freq * 1.5) / SAMPLE_RATE

        cutoff = 0.03 + 0.25 * (u**1.5)
        lp = lp + cutoff * (rng.uniform(-1.0, 1.0) - lp)

        tone = 0.45 * math.sin(phase_a) + 0.22 * math.sin(phase_b)
        shimmer = 0.35 * lp
        l_val = swell * (tone + shimmer * (1.0 - 0.15 * math.sin(u * 8.0)))
        r_val = swell * (tone + shimmer * (1.0 + 0.15 * math.sin(u * 8.0)))
        out.append((l_val * 0.55, r_val * 0.55))
    return out


_SYNTH_BUILDERS = {
    "whoosh": _synth_whoosh,
    "pop": _synth_pop,
    "ding": _synth_ding,
    "riser": _synth_riser,
}


def ensure_default_sfx(sfx_dir: Path | None = None) -> dict[str, Path]:
    """Tạo 4 file SFX WAV chuẩn sạch nếu chưa có trong assets/sfx/."""
    target_dir = Path(sfx_dir) if sfx_dir is not None else _default_sfx_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    paths: dict[str, Path] = {}
    for name, builder in _SYNTH_BUILDERS.items():
        path = target_dir / f"{name}.wav"
        if not path.exists() or path.stat().st_size == 0:
            _write_stereo_wav(path, builder())
        paths[name] = path
    return paths
