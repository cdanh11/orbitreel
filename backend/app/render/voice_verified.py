"""Verified Edge-TTS voiceover synthesis with non-silent audio and UTF-8 caption verification."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

import edge_tts
from pydantic import BaseModel, Field

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_DEFAULT_VOICES: dict[str, tuple[str, str]] = {
    "vi": ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"),
    "en": ("en-US-AndrewNeural", "en-US-ChristopherNeural"),
    "ja": ("ja-JP-KeitaNeural", "ja-JP-NanamiNeural"),
}

_MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-+]?\d+(?:\.\d+)?)\s*dB", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+")
_WS_RE = re.compile(r"\s+")
_TICKS_PER_SEC = 10_000_000.0
_MAX_WORDS_PER_CUE = 7
_MIN_MEAN_VOLUME_DB = -35.0


class VoiceVerificationError(RuntimeError):
    """Raised when TTS synthesis fails or produces silent/corrupt audio."""


class VerifiedVoiceResult(BaseModel):
    wav_path: Path
    json_path: Path
    srt_path: Path
    engine: str
    voice: str
    duration_s: float
    mean_volume_db: float
    cues: list[dict[str, Any]] = Field(default_factory=list)


def _normalize_lang(language: str | None) -> str:
    code = (language or "vi").strip().lower().split("-")[0]
    if code in _DEFAULT_VOICES:
        return code
    return "en"


def _run_coro_sync(coro_fn: Any) -> Any:
    """Run an async coroutine safely whether or not an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_fn())

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_fn())).result()


async def _stream_edge_tts(
    text: str,
    voice: str,
    rate: str,
    boundary: str | None,
    mp3_path: Path,
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    kwargs: dict[str, Any] = {"voice": voice, "rate": rate}
    if boundary is not None:
        kwargs["boundary"] = boundary

    comm = edge_tts.Communicate(text, **kwargs)
    word_events: list[dict[str, Any]] = []
    sent_events: list[dict[str, Any]] = []
    audio_chunks: list[bytes] = []

    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            data = chunk.get("data")
            if data:
                audio_chunks.append(data)
        elif ctype == "WordBoundary":
            t_text = unicodedata.normalize("NFC", str(chunk.get("text") or "")).strip()
            if t_text:
                start_s = float(chunk.get("offset", 0)) / _TICKS_PER_SEC
                dur_s = max(0.05, float(chunk.get("duration", 0)) / _TICKS_PER_SEC)
                word_events.append(
                    {"text": t_text, "start": start_s, "end": start_s + dur_s}
                )
        elif ctype == "SentenceBoundary":
            t_text = unicodedata.normalize("NFC", str(chunk.get("text") or "")).strip()
            if t_text:
                start_s = float(chunk.get("offset", 0)) / _TICKS_PER_SEC
                dur_s = max(0.1, float(chunk.get("duration", 0)) / _TICKS_PER_SEC)
                sent_events.append(
                    {"text": t_text, "start": start_s, "end": start_s + dur_s}
                )

    raw_audio = b"".join(audio_chunks)
    if not raw_audio:
        return 0, word_events, sent_events

    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    mp3_path.write_bytes(raw_audio)
    return len(raw_audio), word_events, sent_events


def _probe_duration(ffprobe_bin: Path, wav_path: Path) -> float:
    proc = subprocess.run(
        [
            str(ffprobe_bin),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if proc.returncode != 0:
        raise VoiceVerificationError(f"ffprobe failed on {wav_path}: {proc.stderr.strip()}")
    try:
        dur = float((proc.stdout or "").strip())
    except ValueError as exc:
        raise VoiceVerificationError(
            f"Invalid ffprobe duration for {wav_path}: {proc.stdout!r}"
        ) from exc
    if dur <= 0.05:
        raise VoiceVerificationError(f"Synthesized audio duration too short ({dur:.3f}s)")
    return dur


def _measure_mean_volume_db(ffmpeg_bin: Path, wav_path: Path) -> float:
    proc = subprocess.run(
        [
            str(ffmpeg_bin),
            "-hide_banner",
            "-i",
            str(wav_path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    combined = (proc.stderr or "") + "\n" + (proc.stdout or "")
    match = _MEAN_VOL_RE.search(combined)
    if not match:
        raise VoiceVerificationError(
            f"Could not parse mean_volume from ffmpeg volumedetect for {wav_path}"
        )
    return float(match.group(1))


def _chunk_words(words: list[str], max_words: int = _MAX_WORDS_PER_CUE) -> list[list[str]]:
    return [words[i : i + max_words] for i in range(0, len(words), max_words)]


def _split_span_into_cues(
    text: str,
    start_s: float,
    end_s: float,
) -> list[dict[str, Any]]:
    clean = unicodedata.normalize("NFC", _WS_RE.sub(" ", text).strip())
    if not clean:
        return []
    tokens = clean.split(" ")
    groups = _chunk_words(tokens, _MAX_WORDS_PER_CUE)
    span = max(0.2, end_s - start_s)
    total_chars = sum(sum(len(w) for w in g) for g in groups) or len(groups)

    cues: list[dict[str, Any]] = []
    cursor = start_s
    for idx, grp in enumerate(groups):
        grp_chars = sum(len(w) for w in grp) or 1
        grp_dur = (grp_chars / total_chars) * span
        c_start = round(cursor, 3)
        cursor = end_s if idx == len(groups) - 1 else cursor + grp_dur
        c_end = round(max(c_start + 0.08, cursor), 3)

        word_list: list[dict[str, Any]] = []
        w_cursor = c_start
        w_total = sum(len(w) for w in grp) or len(grp)
        for w_idx, w in enumerate(grp):
            w_dur = (max(1, len(w)) / w_total) * max(0.08, c_end - c_start)
            w_start = round(w_cursor, 3)
            w_cursor = c_end if w_idx == len(grp) - 1 else w_cursor + w_dur
            word_list.append(
                {
                    "text": w,
                    "start": w_start,
                    "end": round(max(w_start + 0.03, w_cursor), 3),
                }
            )
        cues.append({"start": c_start, "end": c_end, "text": " ".join(grp), "words": word_list})
    return cues


def _build_cues(
    clean_text: str,
    duration_s: float,
    word_events: list[dict[str, Any]],
    sent_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if word_events:
        cues: list[dict[str, Any]] = []
        for idx in range(0, len(word_events), _MAX_WORDS_PER_CUE):
            chunk = word_events[idx : idx + _MAX_WORDS_PER_CUE]
            c_start = round(max(0.0, float(chunk[0]["start"])), 3)
            c_end = round(min(duration_s, max(c_start + 0.08, float(chunk[-1]["end"]))), 3)
            cues.append(
                {
                    "start": c_start,
                    "end": c_end,
                    "text": " ".join(w["text"] for w in chunk),
                    "words": [
                        {
                            "text": w["text"],
                            "start": round(float(w["start"]), 3),
                            "end": round(float(w["end"]), 3),
                        }
                        for w in chunk
                    ],
                }
            )
        if cues:
            return cues

    if sent_events:
        cues = []
        for ev in sent_events:
            s0 = max(0.0, float(ev["start"]))
            s1 = min(duration_s, max(s0 + 0.15, float(ev["end"])))
            cues.extend(_split_span_into_cues(str(ev["text"]), s0, s1))
        if cues:
            return cues

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(clean_text) if s.strip()]
    if not sentences:
        sentences = [clean_text]
    total_chars = sum(len(s) for s in sentences) or 1
    cues = []
    cursor = 0.0
    for idx, sent in enumerate(sentences):
        span = (len(sent) / total_chars) * duration_s
        s0 = cursor
        cursor = duration_s if idx == len(sentences) - 1 else cursor + span
        cues.extend(_split_span_into_cues(sent, s0, cursor))
    return cues


def _format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _write_srt(cues: list[dict[str, Any]], srt_path: Path) -> None:
    lines: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        start_ts = _format_srt_ts(float(cue["start"]))
        end_ts = _format_srt_ts(float(cue["end"]))
        lines.append(f"{idx}\n{start_ts} --> {end_ts}\n{cue['text']}\n")
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text("\n".join(lines), encoding="utf-8")


def synthesize_verified_voiceover(
    *,
    text: str,
    language: str,
    out_wav: Path,
    out_json: Path,
    out_srt: Path,
    rate: str = "+8%",
    voice_override: str | None = None,
) -> VerifiedVoiceResult:
    """Synthesize non-silent Edge-TTS voiceover, verify volume, and write UTF-8 captions."""
    clean_text = unicodedata.normalize("NFC", _WS_RE.sub(" ", (text or "").strip()))
    if not clean_text:
        raise VoiceVerificationError("Cannot synthesize empty narration text")

    lang = _normalize_lang(language)
    primary, fallback = _DEFAULT_VOICES[lang]
    voices_to_try: list[str] = []
    if voice_override and voice_override.strip():
        voices_to_try.append(voice_override.strip())
    for v in (primary, fallback):
        if v not in voices_to_try:
            voices_to_try.append(v)

    out_wav = Path(out_wav)
    out_json = Path(out_json)
    out_srt = Path(out_srt)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp3 = out_wav.with_suffix(".tmp.mp3")

    boundary_modes: tuple[str | None, ...] = ("WordBoundary", "SentenceBoundary", None)
    used_voice = ""
    word_events: list[dict[str, Any]] = []
    sent_events: list[dict[str, Any]] = []
    last_error: Exception | None = None
    got_audio = False

    try:
        for voice in voices_to_try:
            for boundary in boundary_modes:
                try:
                    nbytes, w_ev, s_ev = _run_coro_sync(
                        lambda v=voice, b=boundary: _stream_edge_tts(
                            clean_text, v, rate, b, tmp_mp3
                        )
                    )
                    if nbytes > 0 and tmp_mp3.exists() and tmp_mp3.stat().st_size > 0:
                        used_voice = voice
                        word_events = w_ev
                        sent_events = s_ev
                        got_audio = True
                        break
                except Exception as exc:
                    last_error = exc
                    logger.warning(
                        "edge-tts attempt failed (voice=%s, boundary=%s): %s",
                        voice,
                        boundary,
                        exc,
                    )
            if got_audio:
                break

        if not got_audio:
            raise VoiceVerificationError(
                f"All Edge-TTS attempts failed or returned empty audio: {last_error}"
            )

        settings = get_settings()
        ffmpeg_bin = settings.resolve_ffmpeg()
        ffprobe_bin = settings.resolve_ffprobe()

        conv = subprocess.run(
            [
                str(ffmpeg_bin),
                "-y",
                "-i",
                str(tmp_mp3),
                "-ar",
                "48000",
                "-ac",
                "2",
                str(out_wav),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if conv.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
            raise VoiceVerificationError(
                f"ffmpeg MP3->WAV conversion failed: {conv.stderr.strip()}"
            )

        duration_s = _probe_duration(ffprobe_bin, out_wav)
        mean_volume_db = _measure_mean_volume_db(ffmpeg_bin, out_wav)
        if mean_volume_db <= _MIN_MEAN_VOLUME_DB:
            raise VoiceVerificationError(
                f"Synthesized voiceover is silent/too quiet (mean_volume={mean_volume_db:.1f} dB)"
            )

        cues = _build_cues(clean_text, duration_s, word_events, sent_events)
        cap_payload = {
            "engine": "edge-tts",
            "voice": used_voice,
            "language": lang,
            "duration": round(duration_s, 3),
            "mean_volume_db": round(mean_volume_db, 2),
            "cues": cues,
        }
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(cap_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        _write_srt(cues, out_srt)

        return VerifiedVoiceResult(
            wav_path=out_wav,
            json_path=out_json,
            srt_path=out_srt,
            engine="edge-tts",
            voice=used_voice,
            duration_s=round(duration_s, 3),
            mean_volume_db=round(mean_volume_db, 2),
            cues=cues,
        )
    finally:
        if tmp_mp3.exists():
            try:
                tmp_mp3.unlink()
            except OSError:
                pass


def synthesize_experiment_voice(
    text: str,
    output_dir: Path,
    *,
    language: str = "en",
    voice_override: str | None = None,
    rate: str = "+0%",
) -> VerifiedVoiceResult:
    """Single verified TTS entrypoint (event-loop safe + loudness gated)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    return synthesize_verified_voiceover(
        text=text,
        out_wav=out_dir / "voice.wav",
        out_json=out_dir / "voice.json",
        out_srt=out_dir / "voice.srt",
        language=language,
        voice_override=voice_override,
        rate=rate,
    )
