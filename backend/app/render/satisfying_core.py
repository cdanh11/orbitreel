"""240 Hz Chipmunk2D (pymunk) physics harness, numpy sprite compositor, and causal audio."""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pymunk
from PIL import Image, ImageDraw

from app.core.config import get_settings

# C4 major pentatonic + Lydian extensions (Hz) for musical collision pitch mapping
_PENTATONIC_LYDIAN_HZ: tuple[float, ...] = (
    261.63,  # C4
    293.66,  # D4
    329.63,  # E4
    369.99,  # F#4 (Lydian #4)
    392.00,  # G4
    440.00,  # A4
    493.88,  # B4
    523.25,  # C5
    587.33,  # D5
    659.25,  # E5
    739.99,  # F#5
    783.99,  # G5
    880.00,  # A5
    1046.50,  # C6
)

_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


@dataclass(frozen=True, slots=True)
class SimConfig:
    """Configuration for a 240 Hz sub-stepped pymunk simulation and render."""

    width: int = 1080
    height: int = 1920
    fps: int = 60
    substeps: int = 4
    iterations: int = 30
    damping: float = 0.998
    gravity: tuple[float, float] = (0.0, 980.0)
    duration_s: float = 10.0
    seed: int = 42


@dataclass(frozen=True, slots=True)
class CollisionEvent:
    """Causal collision event recorded directly from pymunk post_solve."""

    t_sec: float
    x_norm: float
    y_norm: float
    impulse: float
    kind: str = "ball_wall"


@dataclass(slots=True)
class HitFlash:
    """Visual hit-flash spawned strictly from a CollisionEvent."""

    x: float
    y: float
    age_s: float = 0.0
    max_age_s: float = 0.22
    color: tuple[int, int, int] = (255, 240, 180)
    max_radius: float = 34.0


def _resolve_ffmpeg_bin() -> str:
    try:
        return str(get_settings().resolve_ffmpeg())
    except Exception:
        return "ffmpeg"


def create_space(
    gravity: tuple[float, float] = (0.0, 980.0),
    iterations: int = 30,
    damping: float = 0.998,
) -> pymunk.Space:
    """Create a configured pymunk Space tuned for zero-tunneling 240 Hz sub-stepping."""
    space = pymunk.Space()
    space.gravity = gravity
    space.iterations = iterations
    space.damping = damping
    return space


def step_space(space: pymunk.Space, fps: int = 60, substeps: int = 4) -> None:
    """Advance the pymunk space by one video frame using sub-steps (default 240 Hz)."""
    n_sub = max(1, int(substeps))
    dt = 1.0 / (float(fps) * float(n_sub))
    for _ in range(n_sub):
        space.step(dt)


def add_beveled_divider(
    space: pymunk.Space,
    x: float,
    y_top: float,
    y_bot: float,
    half_w: float,
    elasticity: float = 0.35,
    friction: float = 0.15,
) -> list[pymunk.Shape]:
    """Add a vertical divider with a triangular/roof bevel cap so balls never balance on top."""
    bevel_h = max(half_w * 1.5, 8.0)
    # Tiny sub-pixel apex offset prevents exact 0.0-velocity vertical equilibrium on center hits.
    apex_x = float(x) + 0.02
    verts = [
        (apex_x, float(y_top) - bevel_h),
        (float(x) + float(half_w), float(y_top)),
        (float(x) + float(half_w), float(y_bot)),
        (float(x) - float(half_w), float(y_bot)),
        (float(x) - float(half_w), float(y_top)),
    ]
    shape = pymunk.Poly(space.static_body, verts)
    shape.elasticity = float(elasticity)
    shape.friction = float(friction)
    shape.collision_type = 2  # divider tag
    space.add(shape)
    return [shape]


def _classify_collision(arbiter: pymunk.Arbiter) -> str:
    s0, s1 = arbiter.shapes
    b0, b1 = arbiter.bodies
    if b0.body_type == pymunk.Body.DYNAMIC and b1.body_type == pymunk.Body.DYNAMIC:
        return "ball_ball"
    types = {s0.collision_type, s1.collision_type}
    if 2 in types:
        return "ball_divider"
    if 3 in types:
        return "ball_peg"
    return "ball_wall"


def attach_collision_recorder(
    space: pymunk.Space,
    width: int,
    height: int,
    get_time_fn: Callable[[], float],
    min_impulse: float = 5.0,
) -> list[CollisionEvent]:
    """Attach a pymunk post_solve handler that records causal CollisionEvent items."""
    events: list[CollisionEvent] = []
    w = max(1.0, float(width))
    h = max(1.0, float(height))

    def _on_post_solve(arbiter: pymunk.Arbiter, _space: pymunk.Space, _data: Any) -> None:
        imp = float(arbiter.total_impulse.length)
        if imp < min_impulse:
            return
        cps = arbiter.contact_point_set
        if cps.points:
            pt = cps.points[0].point_a
        else:
            pt = arbiter.bodies[0].position
        x_norm = min(1.0, max(0.0, float(pt.x) / w))
        y_norm = min(1.0, max(0.0, float(pt.y) / h))
        events.append(
            CollisionEvent(
                t_sec=float(get_time_fn()),
                x_norm=x_norm,
                y_norm=y_norm,
                impulse=imp,
                kind=_classify_collision(arbiter),
            )
        )

    space.on_collision(post_solve=_on_post_solve)
    return events


def make_ball_sprite(
    radius: int,
    color_rgb: tuple[int, int, int],
    glow_rgb: tuple[int, int, int] | None = None,
) -> np.ndarray:
    """Pre-render an antialiased RGBA uint8 ball sprite once for fast numpy compositing."""
    r = max(2, int(radius))
    pad = max(2, r // 3)
    size = (r + pad) * 2
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = cy = size // 2

    if glow_rgb is not None:
        glow_r = r + pad - 1
        draw.ellipse(
            (cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r),
            fill=(glow_rgb[0], glow_rgb[1], glow_rgb[2], 65),
        )

    draw.ellipse(
        (cx - r, cy - r, cx + r, cy + r),
        fill=(color_rgb[0], color_rgb[1], color_rgb[2], 255),
    )

    # Subtle specular highlight
    hl_r = max(1, r // 3)
    hx = cx - r // 3
    hy = cy - r // 3
    draw.ellipse((hx - hl_r, hy - hl_r, hx + hl_r, hy + hl_r), fill=(255, 255, 255, 110))
    return np.asarray(img, dtype=np.uint8)


def blit_sprite(canvas_rgb: np.ndarray, sprite_rgba: np.ndarray, cx: int, cy: int) -> None:
    """Alpha-blend an RGBA uint8 sprite onto a (H, W, 3) uint8 RGB canvas in-place."""
    sh, sw, _ = sprite_rgba.shape
    ch, cw, _ = canvas_rgb.shape
    x0 = int(cx) - sw // 2
    y0 = int(cy) - sh // 2
    x1 = x0 + sw
    y1 = y0 + sh

    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(cw, x1)
    dy1 = min(ch, y1)
    if dx0 >= dx1 or dy0 >= dy1:
        return

    sx1 = sx0 + (dx1 - dx0)
    sy1 = sy0 + (dy1 - dy0)

    src = sprite_rgba[sy0:sy1, sx0:sx1]
    alpha = src[:, :, 3:4].astype(np.uint16)
    dst = canvas_rgb[dy0:dy1, dx0:dx1].astype(np.uint16)
    blended = (src[:, :, :3].astype(np.uint16) * alpha + dst * (255 - alpha)) // 255
    canvas_rgb[dy0:dy1, dx0:dx1] = blended.astype(np.uint8)


def create_playfield_frame(
    width: int,
    height: int,
    bg_rgb: tuple[int, int, int] = (10, 14, 24),
) -> np.ndarray:
    """Allocate a clean (H, W, 3) uint8 RGB playfield buffer with zero text."""
    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[:, :] = bg_rgb
    return frame


def render_hit_flashes(canvas_rgb: np.ndarray, flashes: list[HitFlash]) -> None:
    """Render causal hit-flash glows onto canvas_rgb in-place."""
    ch, cw, _ = canvas_rgb.shape
    for fl in flashes:
        progress = fl.age_s / max(1e-4, fl.max_age_s)
        if progress >= 1.0:
            continue
        fade = 1.0 - progress
        rad = max(2, int(fl.max_radius * (0.35 + 0.65 * progress)))
        x0 = max(0, int(fl.x) - rad)
        y0 = max(0, int(fl.y) - rad)
        x1 = min(cw, int(fl.x) + rad + 1)
        y1 = min(ch, int(fl.y) + rad + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        yy, xx = np.ogrid[y0:y1, x0:x1]
        dist2 = (xx - fl.x) ** 2 + (yy - fl.y) ** 2
        mask = dist2 <= rad * rad
        falloff = np.where(mask, (1.0 - np.sqrt(dist2) / rad) * fade * 0.65, 0.0)
        patch = canvas_rgb[y0:y1, x0:x1].astype(np.float32)
        color = np.array(fl.color, dtype=np.float32)
        patch += falloff[:, :, None] * color[None, None, :]
        canvas_rgb[y0:y1, x0:x1] = np.clip(patch, 0, 255).astype(np.uint8)


class FFmpegStreamWriter:
    """Streams raw RGB24 numpy frames directly into ffmpeg stdin without buffering Images."""

    def __init__(
        self,
        out_path: Path,
        width: int = 1080,
        height: int = 1920,
        fps: int = 60,
        crf: int = 18,
        preset: str = "fast",
    ) -> None:
        self.out_path = Path(out_path)
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        cmd = [
            _resolve_ffmpeg_bin(),
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            str(self.fps),
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(self.out_path),
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._closed = False

    def write_frame(self, frame_rgb: np.ndarray) -> None:
        if self._closed or self._proc.stdin is None:
            raise RuntimeError("FFmpegStreamWriter is already closed")
        if frame_rgb.shape != (self.height, self.width, 3) or frame_rgb.dtype != np.uint8:
            raise ValueError(
                f"Expected ({self.height}, {self.width}, 3) uint8, "
                f"got {frame_rgb.shape} {frame_rgb.dtype}"
            )
        self._proc.stdin.write(frame_rgb.tobytes())

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._proc.stdin is not None:
            self._proc.stdin.close()
        stderr_bytes = self._proc.stderr.read() if self._proc.stderr is not None else b""
        rc = self._proc.wait(timeout=120)
        if rc != 0:
            err = stderr_bytes.decode("utf-8", errors="replace")[-1200:]
            raise RuntimeError(f"ffmpeg stream encode failed (rc={rc}): {err}")

    def __enter__(self) -> FFmpegStreamWriter:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def _synth_grain_tone(
    t: np.ndarray,
    freq: float,
    kind: str,
) -> np.ndarray:
    if kind == "ball_peg":
        # Glass harmonic partials (1, 2.76, 5.40)
        env = np.exp(-t * 18.0) * (1.0 - np.exp(-t * 450.0))
        sig = (
            0.65 * np.sin(2.0 * math.pi * freq * t)
            + 0.25 * np.sin(2.0 * math.pi * freq * 2.756 * t)
            + 0.10 * np.sin(2.0 * math.pi * freq * 5.404 * t)
        )
        return sig * env
    if kind == "ball_ball":
        # Crisp percussive grain click + short woody body
        env = np.exp(-t * 32.0) * (1.0 - np.exp(-t * 700.0))
        sig = 0.75 * np.sin(2.0 * math.pi * freq * t) + 0.25 * np.sin(
            2.0 * math.pi * freq * 3.0 * t
        )
        return sig * env
    # Default: warm marimba (fundamental + 4x overtone)
    env = np.exp(-t * 14.0) * (1.0 - np.exp(-t * 380.0))
    sig = 0.80 * np.sin(2.0 * math.pi * freq * t) + 0.20 * np.sin(2.0 * math.pi * freq * 4.0 * t)
    return sig * env


def synthesize_collision_audio(
    events: Sequence[CollisionEvent],
    duration_s: float,
    sample_rate: int = 44100,
    out_wav: Path | None = None,
) -> Path:
    """Synthesize stereo pentatonic/Lydian marimba/glass/grain audio from CollisionEvents."""
    n_samples = max(1, int(round(float(duration_s) * int(sample_rate))))
    stereo = np.zeros((n_samples, 2), dtype=np.float32)

    note_len = int(0.32 * sample_rate)
    t_note = np.arange(note_len, dtype=np.float32) / float(sample_rate)
    n_notes = len(_PENTATONIC_LYDIAN_HZ)

    for ev in events:
        start_idx = int(round(ev.t_sec * sample_rate))
        if start_idx < 0 or start_idx >= n_samples:
            continue
        end_idx = min(n_samples, start_idx + note_len)
        seg_len = end_idx - start_idx
        if seg_len <= 0:
            continue

        # Map x_norm/y_norm to pentatonic/Lydian pitch
        pitch_pos = 0.65 * ev.x_norm + 0.35 * (1.0 - ev.y_norm)
        note_idx = min(n_notes - 1, max(0, int(round(pitch_pos * (n_notes - 1)))))
        freq = _PENTATONIC_LYDIAN_HZ[note_idx]

        # Map impulse to amplitude and x_norm to equal-power stereo pan
        amp = float(math.tanh(max(0.0, ev.impulse) / 280.0)) * 0.42
        pan_angle = min(1.0, max(0.0, ev.x_norm)) * (math.pi / 2.0)
        gain_l = math.cos(pan_angle) * amp
        gain_r = math.sin(pan_angle) * amp

        tone = _synth_grain_tone(t_note[:seg_len], freq, ev.kind).astype(np.float32)
        stereo[start_idx:end_idx, 0] += tone * gain_l
        stereo[start_idx:end_idx, 1] += tone * gain_r

    # Gentle soft-clip limiting
    stereo = np.tanh(stereo * 0.9)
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


def mux_audio_loudnorm(
    video_path: Path,
    wav_path: Path,
    out_path: Path,
    duration_s: float,
) -> Path:
    """Mux WAV audio onto MP4 using 2-pass FFmpeg loudnorm (I=-14, TP=-1.5, LRA=11)."""
    ffmpeg_bin = _resolve_ffmpeg_bin()
    video_path = Path(video_path)
    wav_path = Path(wav_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Pass 1: measure loudness stats
    p1 = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(wav_path),
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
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
    af_filter = "loudnorm=I=-14:TP=-1.5:LRA=11"
    match = _LOUDNORM_JSON_RE.search(p1.stderr)
    if match:
        stats = json.loads(match.group(0))
        input_i = str(stats.get("input_i", "-inf"))
        if input_i != "-inf" and "-inf" not in str(stats.get("input_tp", "")):
            af_filter = (
                "loudnorm=I=-14:TP=-1.5:LRA=11:linear=true"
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
            af_filter,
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
