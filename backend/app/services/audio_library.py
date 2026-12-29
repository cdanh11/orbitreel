"""Xây dựng thư viện nhạc nền và âm thanh chữa lành 100% không bản quyền."""

import logging
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.paths import MUSIC_DIR

logger = logging.getLogger(__name__)

OPENVERSE_AUDIO_API_URL = "https://api.openverse.org/v1/audio/"
_USER_AGENT = "VideoTool/1.0 (https://localhost/video-tool)"
_MIN_TRACK_DURATION_S = 25.0
_AUDIO_MOODS = ("healing", "chill", "upbeat", "cinematic")


def _default_music_dir() -> Path:
    return Path(getattr(get_settings(), "music_dir", MUSIC_DIR))


def _build_chord_expr(chords: list[list[float]], duration_s: float, detune_hz: float) -> str:
    """Tạo biểu thức FFmpeg aevalsrc chuyển hợp âm mượt theo 4 đoạn thời gian."""
    seg = duration_s / max(1, len(chords))
    parts: list[str] = []
    for idx, freqs in enumerate(chords):
        t0 = idx * seg
        t1 = (idx + 1) * seg
        fade_s = min(1.5, seg * 0.25)
        # Envelope tam giác bo tròn cho từng hợp âm (fade in/out mượt)
        env = (
            f"if(between(t,{t0:.2f},{t1:.2f}),"
            f"min(1,(t-{t0:.2f})/{fade_s:.2f})*min(1,({t1:.2f}-t)/{fade_s:.2f}),0)"
        )
        tones = "+".join(f"0.22*sin(2*PI*{(f + detune_hz):.2f}*t)" for f in freqs)
        parts.append(f"({env})*({tones})")
    return "+".join(parts)


_STYLE_PRESETS: dict[str, dict] = {
    "healing_forest_stream_pad": {
        "chords": [
            [146.83, 220.00, 293.66, 369.99],
            [196.00, 246.94, 293.66, 440.00],
            [123.47, 185.00, 246.94, 329.63],
            [110.00, 164.81, 220.00, 329.63],
        ],
        "noise_amp": 0.14,
        "noise_lp": 620,
        "tremolo_f": 0.22,
        "chime_freqs": (587.33, 880.00),
        "chime_period": 4.2,
    },
    "healing_mountain_dawn": {
        "chords": [
            [98.00, 146.83, 196.00, 293.66],
            [98.00, 164.81, 246.94, 329.63],
            [130.81, 196.00, 246.94, 392.00],
            [110.00, 164.81, 220.00, 293.66],
        ],
        "noise_amp": 0.08,
        "noise_lp": 420,
        "tremolo_f": 0.14,
        "chime_freqs": (523.25, 783.99),
        "chime_period": 5.0,
    },
    "healing_evening_rain": {
        "chords": [
            [130.81, 196.00, 246.94, 293.66],
            [110.00, 164.81, 246.94, 329.63],
            [87.31, 130.81, 196.00, 261.63],
            [98.00, 146.83, 196.00, 329.63],
        ],
        "noise_amp": 0.16,
        "noise_lp": 780,
        "tremolo_f": 0.28,
        "chime_freqs": (659.25, 987.77),
        "chime_period": 4.6,
    },
    "healing_bamboo_breeze": {
        "chords": [
            [164.81, 246.94, 329.63, 440.00],
            [146.83, 220.00, 293.66, 392.00],
            [130.81, 196.00, 261.63, 329.63],
            [110.00, 164.81, 220.00, 293.66],
        ],
        "noise_amp": 0.11,
        "noise_lp": 540,
        "tremolo_f": 0.18,
        "chime_freqs": (659.25, 880.00),
        "chime_period": 4.0,
    },
    "chill_midnight_rhodes": {
        "chords": [
            [174.61, 207.65, 261.63, 311.13],
            [116.54, 174.61, 207.65, 293.66],
            [155.56, 233.08, 293.66, 349.23],
            [130.81, 196.00, 233.08, 293.66],
        ],
        "noise_amp": 0.04,
        "noise_lp": 480,
        "tremolo_f": 0.35,
        "chime_freqs": (523.25, 698.46),
        "chime_period": 3.2,
    },
    "chill_sunset_breeze": {
        "chords": [
            [110.00, 164.81, 220.00, 261.63],
            [174.61, 220.00, 261.63, 329.63],
            [130.81, 196.00, 246.94, 329.63],
            [196.00, 246.94, 293.66, 329.63],
        ],
        "noise_amp": 0.05,
        "noise_lp": 520,
        "tremolo_f": 0.25,
        "chime_freqs": (587.33, 783.99),
        "chime_period": 3.5,
    },
    "chill_quiet_study": {
        "chords": [
            [174.61, 220.00, 261.63, 349.23],
            [130.81, 196.00, 261.63, 329.63],
            [146.83, 220.00, 261.63, 349.23],
            [116.54, 174.61, 233.08, 293.66],
        ],
        "noise_amp": 0.04,
        "noise_lp": 440,
        "tremolo_f": 0.20,
        "chime_freqs": (523.25, 659.25),
        "chime_period": 3.8,
    },
    "upbeat_morning_pulse": {
        "chords": [
            [130.81, 196.00, 261.63, 329.63],
            [196.00, 246.94, 293.66, 392.00],
            [110.00, 164.81, 220.00, 329.63],
            [174.61, 220.00, 261.63, 349.23],
        ],
        "noise_amp": 0.03,
        "noise_lp": 600,
        "tremolo_f": 1.60,
        "chime_freqs": (659.25, 783.99),
        "chime_period": 1.0,
    },
    "cinematic_warm_horizon": {
        "chords": [
            [73.42, 146.83, 220.00, 261.63],
            [116.54, 174.61, 233.08, 293.66],
            [87.31, 174.61, 220.00, 261.63],
            [130.81, 196.00, 261.63, 329.63],
        ],
        "noise_amp": 0.05,
        "noise_lp": 420,
        "tremolo_f": 0.16,
        "chime_freqs": (440.00, 587.33),
        "chime_period": 4.8,
    },
}


def synthesize_ambient_track(dest_path: Path, style: str, duration_s: float = 48.0) -> Path:
    """Tổng hợp 1 track stereo MP3 ấm áp, dịu nhẹ bằng FFmpeg lavfi DSP."""
    preset = _STYLE_PRESETS[style]
    chords = preset["chords"]
    left_pad = _build_chord_expr(chords, duration_s, detune_hz=0.35)
    right_pad = _build_chord_expr(chords, duration_s, detune_hz=-0.35)

    cf1, cf2 = preset["chime_freqs"]
    period = preset["chime_period"]
    chime_l = f"0.08*exp(-2.2*mod(t,{period}))*sin(2*PI*{cf1}*t)"
    chime_r = f"0.08*exp(-2.2*mod(t+{period / 2:.2f},{period}))*sin(2*PI*{cf2}*t)"

    expr_l = f"({left_pad})+{chime_l}"
    expr_r = f"({right_pad})+{chime_r}"
    fade_out_st = max(1.0, duration_s - 3.5)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    ff.run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            f"anoisesrc=d={duration_s:.2f}:c=pink:r=44100:a={preset['noise_amp']}",
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc='{expr_l}|{expr_r}':s=44100:d={duration_s:.2f}",
            "-filter_complex",
            (
                f"[0:a]lowpass=f={preset['noise_lp']},"
                f"tremolo=f={preset['tremolo_f']}:d=0.42[nat];"
                "[1:a]lowpass=f=1350,aecho=0.8:0.86:210|360:0.36|0.24[pad];"
                "[nat][pad]amix=inputs=2:normalize=0,"
                f"afade=t=in:d=2.5,afade=t=out:st={fade_out_st:.2f}:d=3.5[out]"
            ),
            "-map",
            "[out]",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(dest_path),
        ]
    )
    return dest_path


CURATED_SYNTH_TRACKS: dict[str, list[tuple[str, str, float]]] = {
    "healing": [
        ("healing_forest_stream_pad.mp3", "healing_forest_stream_pad", 52.0),
        ("healing_mountain_dawn.mp3", "healing_mountain_dawn", 50.0),
        ("healing_evening_rain.mp3", "healing_evening_rain", 48.0),
        ("healing_bamboo_breeze.mp3", "healing_bamboo_breeze", 48.0),
    ],
    "chill": [
        ("chill_midnight_rhodes.mp3", "chill_midnight_rhodes", 48.0),
        ("chill_sunset_breeze.mp3", "chill_sunset_breeze", 50.0),
        ("chill_quiet_study.mp3", "chill_quiet_study", 46.0),
    ],
    "upbeat": [
        ("upbeat_morning_pulse.mp3", "upbeat_morning_pulse", 45.0),
    ],
    "cinematic": [
        ("cinematic_warm_horizon.mp3", "cinematic_warm_horizon", 48.0),
    ],
}

OPENVERSE_AUDIO_QUERIES: dict[str, list[str]] = {
    "healing": ["ambient nature meditation", "forest water calm"],
    "chill": ["ambient chill lofi", "soft piano calm"],
    "upbeat": ["upbeat acoustic positive"],
    "cinematic": ["cinematic ambient pad"],
}


def fetch_openverse_audio(
    mood: str,
    dest_dir: Path,
    queries: list[str],
    max_tracks: int = 2,
    max_attempts: int = 2,
) -> list[Path]:
    """Tìm và tải nhạc CC0 / Public Domain từ Openverse Audio API, convert sang MP3 chuẩn."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []
    headers = {"User-Agent": _USER_AGENT}
    attempts = 0

    for query in queries:
        if len(downloaded) >= max_tracks or attempts >= max_attempts:
            break
        try:
            with httpx.Client(timeout=5.0, headers=headers) as client:
                resp = client.get(
                    OPENVERSE_AUDIO_API_URL,
                    params={
                        "q": query,
                        "license_type": "commercial,modification",
                        "page_size": 20,
                    },
                )
            if resp.status_code != 200:
                logger.warning("Openverse Audio trả HTTP %s cho '%s'", resp.status_code, query)
                continue
            results = resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Không truy cập được Openverse Audio (%s): %s", query, exc)
            continue

        for item in results:
            if len(downloaded) >= max_tracks or attempts >= max_attempts:
                break
            lic = str(item.get("license") or "").strip().lower()
            if lic not in ("cc0", "pdm"):
                continue
            audio_url = item.get("url") or ""
            if not audio_url:
                continue
            raw_dur = float(item.get("duration") or 0)
            dur_s = raw_dur / 1000.0 if raw_dur > 1000 else raw_dur
            if dur_s and dur_s < _MIN_TRACK_DURATION_S:
                continue

            item_id = str(item.get("id") or "").replace("-", "")[:12] or "track"
            target_mp3 = dest_dir / f"openverse_{mood}_{item_id}.mp3"
            if target_mp3.exists() and target_mp3.stat().st_size > 0:
                if target_mp3 not in downloaded:
                    downloaded.append(target_mp3)
                continue

            attempts += 1
            suffix = Path(urlparse(audio_url).path).suffix.lower() or ".mp3"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp_audio:
                tmp_path = Path(tmp_audio.name)
            try:
                deadline = time.monotonic() + 5.0
                max_bytes = 15 * 1024 * 1024
                written = 0
                with httpx.Client(
                    timeout=httpx.Timeout(connect=3.0, read=4.0, write=4.0, pool=4.0),
                    follow_redirects=True,
                    headers=headers,
                ) as client:
                    with client.stream("GET", audio_url) as dl_resp:
                        dl_resp.raise_for_status()
                        with open(tmp_path, "wb") as out_f:
                            for chunk in dl_resp.iter_bytes(chunk_size=16384):
                                if time.monotonic() > deadline:
                                    raise TimeoutError("Download quá 10s")
                                written += len(chunk)
                                if written > max_bytes:
                                    raise ValueError("File audio quá lớn (>15MB)")
                                out_f.write(chunk)

                ff.run_ffmpeg(
                    [
                        "-i",
                        str(tmp_path),
                        "-vn",
                        "-t",
                        "90",
                        "-c:a",
                        "libmp3lame",
                        "-b:a",
                        "192k",
                        "-ar",
                        "44100",
                        "-ac",
                        "2",
                        str(target_mp3),
                    ]
                )
                actual_dur = ff.audio_duration(target_mp3)
                if actual_dur < _MIN_TRACK_DURATION_S:
                    target_mp3.unlink(missing_ok=True)
                    continue
                downloaded.append(target_mp3)
                logger.info(
                    "Đã tải nhạc Openverse %s (%s, %.1fs)", target_mp3.name, lic, actual_dur
                )
            except Exception as exc:
                target_mp3.unlink(missing_ok=True)
                logger.debug("Bỏ qua audio Openverse %s: %s", audio_url, exc)
            finally:
                tmp_path.unlink(missing_ok=True)

    return downloaded


def _non_placeholder_tracks(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file()
        and p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac")
        and not p.stem.startswith("placeholder_")
        and p.stat().st_size > 0
    )


def ensure_audio_library(
    music_dir: Path | None = None,
    fetch_remote: bool = True,
    synthesize_if_missing: bool = True,
) -> dict[str, list[Path]]:
    """Đảm bảo thư viện nhạc nền sạch, không bản quyền đầy đủ 4 mood trong assets/music/."""
    base_dir = Path(music_dir) if music_dir is not None else _default_music_dir()
    result: dict[str, list[Path]] = {}

    if synthesize_if_missing:
        for mood in _AUDIO_MOODS:
            mood_dir = base_dir / mood
            mood_dir.mkdir(parents=True, exist_ok=True)
            for filename, style, dur_s in CURATED_SYNTH_TRACKS.get(mood, []):
                out_path = mood_dir / filename
                if not out_path.exists() or out_path.stat().st_size == 0:
                    synthesize_ambient_track(out_path, style=style, duration_s=dur_s)

    remote_deadline = time.monotonic() + 18.0
    for mood in _AUDIO_MOODS:
        mood_dir = base_dir / mood
        mood_dir.mkdir(parents=True, exist_ok=True)
        existing = _non_placeholder_tracks(mood_dir)
        if fetch_remote and len(existing) < 4 and time.monotonic() < remote_deadline:
            queries = OPENVERSE_AUDIO_QUERIES.get(mood, [])
            fetch_openverse_audio(
                mood=mood,
                dest_dir=mood_dir,
                queries=queries,
                max_tracks=max(1, 4 - len(existing)),
            )

        result[mood] = _non_placeholder_tracks(mood_dir)

    return result
