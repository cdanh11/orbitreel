"""TTS (Text-to-Speech) với edge-tts: sinh giọng đọc tiếng Việt, cache theo nội dung."""

import asyncio
import hashlib
import json
import logging
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import edge_tts

from app.core.config import get_settings
from app.models import Channel

logger = logging.getLogger(__name__)

TTS_CACHE_DIR = get_settings().cache_dir / "tts"
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_VOICE = "vi-VN-NamMinhNeural"
AVAILABLE_VOICES = [
    "vi-VN-NamMinhNeural",
    "vi-VN-HoaiMyNeural",
    "en-US-AndrewNeural",
    "en-US-AriaNeural",
    "en-US-GuyNeural",
    "en-US-JennyNeural",
    "ja-JP-NanamiNeural",
    "ja-JP-KeitaNeural",
]


def default_voice_for_language(language: str) -> str:
    """Chọn giọng đọc mặc định theo mã ngôn ngữ (vi, en, ja)."""
    code = (language or "vi").strip().lower().split("-")[0]
    if code == "ja":
        return "ja-JP-NanamiNeural"
    if code == "en":
        return "en-US-AndrewNeural"
    return DEFAULT_VOICE


@dataclass
class TTSResult:
    path: Path
    duration_s: float
    cached: bool


@dataclass
class TimedTTSResult:
    path: Path
    duration_s: float
    cached: bool
    word_timings: list[dict]


def _get_cache_key(text: str, voice: str, rate: str = "+0%", volume: str = "+0%") -> str:
    """Tạo cache key từ nội dung và tham số."""
    content = f"{text}|{voice}|{rate}|{volume}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def _get_cache_path(cache_key: str) -> Path:
    return TTS_CACHE_DIR / f"{cache_key}.mp3"


def _get_timings_cache_path(cache_key: str) -> Path:
    return TTS_CACHE_DIR / f"{cache_key}.timings.json"


def _sanitize_tts_text(text: str) -> str:
    """Loại bỏ emoji/ký tự điều khiển dễ gây lỗi Edge TTS, giữ nguyên dấu tiếng Việt."""
    cleaned_chars: list[str] = []
    for ch in text:
        code = ord(ch)
        if code > 0xFFFF or 0x2600 <= code <= 0x27BF or code in {0xFE0F, 0x200D}:
            continue
        if code < 32 and ch not in ("\n", "\r", "\t"):
            continue
        cleaned_chars.append(ch)
    cleaned = " ".join("".join(cleaned_chars).split())
    return cleaned or text.strip()


def _candidate_voices(primary_voice: str) -> list[str]:
    """Trả về giọng chính kèm các giọng dự phòng cùng ngôn ngữ từ AVAILABLE_VOICES."""
    lang_prefix = primary_voice.split("-", 1)[0].lower() if "-" in primary_voice else ""
    candidates = [primary_voice]
    for v in AVAILABLE_VOICES:
        if v == primary_voice:
            continue
        if not lang_prefix or v.split("-", 1)[0].lower() == lang_prefix:
            candidates.append(v)
    return candidates


def interpolate_word_timings(text: str, duration_s: float) -> list[dict]:
    """Nội suy timing cho từng từ theo tỷ lệ độ dài ký tự khi thiếu WordBoundary."""
    words = [w for w in text.split() if w]
    if not words:
        return []
    total_ms = max(100, int(round(duration_s * 1000)))
    weights = [max(1, len(w)) for w in words]
    total_weight = sum(weights)

    timings: list[dict] = []
    cursor_ms = 0
    for idx, (word, weight) in enumerate(zip(words, weights, strict=True)):
        if idx == len(words) - 1:
            end_ms = total_ms
        else:
            span = max(40, int(round(total_ms * weight / total_weight)))
            remaining_words = len(words) - idx - 1
            end_ms = min(total_ms - remaining_words * 40, cursor_ms + span)
        end_ms = max(cursor_ms + 20, end_ms)
        timings.append({"word": word, "start_ms": cursor_ms, "end_ms": end_ms})
        cursor_ms = end_ms
    return timings


async def _communicate_with_timings(
    text: str,
    voice: str,
    rate: str,
    volume: str,
    out_path: Path,
) -> list[dict]:
    """Gọi edge_tts.Communicate bất đồng bộ để lưu audio và thu thập WordBoundary."""
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=rate,
        volume=volume,
        boundary="WordBoundary",
    )
    audio_chunks: list[bytes] = []
    word_timings: list[dict] = []
    async for chunk in communicate.stream():
        chunk_type = chunk.get("type")
        if chunk_type == "audio":
            data = chunk.get("data")
            if data:
                audio_chunks.append(data)
        elif chunk_type == "WordBoundary":
            word_text = str(chunk.get("text", "")).strip()
            if not word_text:
                continue
            offset_ticks = float(chunk.get("offset", 0.0))
            dur_ticks = float(chunk.get("duration", 0.0))
            start_ms = max(0, int(round(offset_ticks / 10_000)))
            end_ms = max(start_ms + 50, int(round((offset_ticks + dur_ticks) / 10_000)))
            word_timings.append(
                {
                    "word": word_text,
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                }
            )
    if not audio_chunks:
        raise RuntimeError("edge-tts không trả về dữ liệu audio")
    out_path.write_bytes(b"".join(audio_chunks))
    return word_timings


def _run_async(coro):
    """Chạy coroutine an toàn dù đang ở trong hay ngoài event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def synthesize_tts_with_timings(
    text: str,
    voice: str = DEFAULT_VOICE,
    rate: str = "+0%",
    volume: str = "+0%",
) -> TimedTTSResult:
    """Sinh file TTS bằng edge-tts kèm WordBoundary timings (cache .mp3 + .timings.json)."""
    cache_key = _get_cache_key(text, voice, rate, volume)
    cache_path = _get_cache_path(cache_key)
    timings_path = _get_timings_cache_path(cache_key)

    if cache_path.exists() and cache_path.stat().st_size > 1024 and timings_path.exists():
        try:
            cached_timings = json.loads(timings_path.read_text(encoding="utf-8"))
            if isinstance(cached_timings, list):
                duration = _probe_audio_duration(cache_path)
                if duration > 0.1:
                    logger.info("Timed TTS cache hit: %s", cache_path)
                    return TimedTTSResult(
                        path=cache_path,
                        duration_s=duration,
                        cached=True,
                        word_timings=cached_timings,
                    )
        except (OSError, json.JSONDecodeError):
            pass

    logger.info("Sinh Timed TTS mới: voice=%s, text_len=%d", voice, len(text))
    tts_text = _sanitize_tts_text(text)

    last_error: Exception | None = None
    voice_plan: list[tuple[str, int]] = []
    for idx, candidate in enumerate(_candidate_voices(voice)):
        voice_plan.append((candidate, 3 if idx == 0 else 2))

    for candidate_voice, max_attempts in voice_plan:
        for attempt in range(max_attempts):
            try:
                word_timings = _run_async(
                    _communicate_with_timings(tts_text, candidate_voice, rate, volume, cache_path)
                )
                if not cache_path.exists() or cache_path.stat().st_size < 1024:
                    raise RuntimeError("edge-tts không trả về audio hợp lệ")
                duration = _probe_audio_duration(cache_path)
                if duration <= 0.1:
                    raise RuntimeError("edge-tts trả về audio rỗng")
                if not word_timings:
                    word_timings = interpolate_word_timings(tts_text, duration)
                timings_path.write_text(
                    json.dumps(word_timings, ensure_ascii=False),
                    encoding="utf-8",
                )
                logger.info(
                    "Timed TTS sinh xong: %s (voice=%s, %.1fs, %d words)",
                    cache_path,
                    candidate_voice,
                    duration,
                    len(word_timings),
                )
                return TimedTTSResult(
                    path=cache_path,
                    duration_s=duration,
                    cached=False,
                    word_timings=word_timings,
                )
            except Exception as exc:
                last_error = exc if isinstance(exc, RuntimeError) else RuntimeError(str(exc))
            cache_path.unlink(missing_ok=True)
            timings_path.unlink(missing_ok=True)
            logger.warning(
                "Timed TTS thất bại (voice=%s, lần %d/%d): %s",
                candidate_voice,
                attempt + 1,
                max_attempts,
                last_error,
            )
            if attempt + 1 < max_attempts:
                time.sleep(0.8 * (attempt + 1))

    raise last_error or RuntimeError("edge-tts thất bại")


def get_tts_duration(text: str, voice: str = DEFAULT_VOICE) -> float:
    """Ước lượng duration TTS (chars per second ~ 15 cho tiếng Việt)."""
    return max(1.0, len(text) / 15.0)


def synthesize_tts(
    text: str,
    voice: str = DEFAULT_VOICE,
    rate: str = "+0%",
    volume: str = "+0%",
) -> TTSResult:
    """
    Sinh file TTS bằng edge-tts, có cache.
    Trả về (path, duration_s, cached).
    """
    cache_key = _get_cache_key(text, voice, rate, volume)
    cache_path = _get_cache_path(cache_key)

    if cache_path.exists():
        if cache_path.stat().st_size > 1024:
            logger.info("TTS cache hit: %s", cache_path)
            duration = _probe_audio_duration(cache_path)
            if duration > 0.1:
                return TTSResult(path=cache_path, duration_s=duration, cached=True)
        logger.warning("Cache TTS hỏng, xoá và sinh lại: %s", cache_path)
        cache_path.unlink(missing_ok=True)

    logger.info("Sinh TTS mới: voice=%s, text_len=%d", voice, len(text))

    last_error: Exception | None = None
    for attempt in range(3):
        try:
            cmd = [
                sys.executable,
                "-m",
                "edge_tts",
                "--voice",
                voice,
                "--rate",
                rate,
                "--volume",
                volume,
                "--text",
                text,
                "--write-media",
                str(cache_path),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode != 0:
                raise RuntimeError(f"edge-tts failed: {result.stderr.strip()[-500:]}")
            if not cache_path.exists() or cache_path.stat().st_size < 1024:
                raise RuntimeError("edge-tts không trả về audio hợp lệ")
            duration = _probe_audio_duration(cache_path)
            if duration <= 0.1:
                raise RuntimeError("edge-tts trả về audio rỗng")
            logger.info("TTS sinh xong: %s (%.1fs)", cache_path, duration)
            return TTSResult(path=cache_path, duration_s=duration, cached=False)
        except subprocess.TimeoutExpired as exc:
            last_error = RuntimeError("edge-tts timeout")
            last_error.__cause__ = exc
        except FileNotFoundError as exc:
            raise RuntimeError("edge-tts không tìm thấy. Cần cài: pip install edge-tts") from exc
        except RuntimeError as exc:
            last_error = exc
        cache_path.unlink(missing_ok=True)
        if attempt < 2:
            logger.warning("TTS lần %d thất bại, thử lại: %s", attempt + 1, last_error)
            time.sleep(1.5 * (attempt + 1))

    raise last_error or RuntimeError("edge-tts thất bại")


def _probe_audio_duration(path: Path) -> float:
    """Đọc duration file audio bằng ffprobe."""
    from app.core import ffmpeg as ff

    try:
        return ff.audio_duration(path)
    except ff.FFmpegError:
        text = ""
        if path.suffix == ".txt":
            text = path.read_text(encoding="utf-8", errors="ignore")
        return get_tts_duration(text)


def get_available_voices() -> list[str]:
    """Lấy danh sách voice tiếng Việt có sẵn."""
    return AVAILABLE_VOICES.copy()


def should_generate_tts(channel: Channel, caption_text: str) -> bool:
    """Kiểm tra có nên sinh TTS không."""
    if not channel.voice_enabled:
        return False
    if not caption_text or not caption_text.strip():
        return False
    return True


def get_voice_for_channel(channel: Channel) -> str:
    """Lấy voice cho kênh, fallback về default."""
    if channel.voice and channel.voice in AVAILABLE_VOICES:
        return channel.voice
    return DEFAULT_VOICE
