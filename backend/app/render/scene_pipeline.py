"""
Pipeline render đa cảnh cho Studio:
ảnh Ken Burns + badge, video xfade, ASS karaoke/poetic, mix 3 lớp âm thanh.
"""

import logging
import textwrap
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.render.templates import (
    FONT_DIR,
    _escape_ass,
    _escape_filter_path,
    _hex_to_ass_color,
    resolve_font_for_language,
)
from app.render.thumbnail import generate_ctr_thumbnail
from app.render.tts import interpolate_word_timings

logger = logging.getLogger(__name__)

_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_SUPPORTED_XFADE = {"fade", "dissolve", "wipeleft", "slideleft"}


@dataclass(frozen=True)
class AspectProfile:
    width: int
    height: int
    safe_top: int
    safe_bottom: int
    safe_lr: int


ASPECT_PROFILES: dict[str, AspectProfile] = {
    "9:16": AspectProfile(width=1080, height=1920, safe_top=220, safe_bottom=380, safe_lr=110),
    "16:9": AspectProfile(width=1920, height=1080, safe_top=80, safe_bottom=140, safe_lr=120),
    "1:1": AspectProfile(width=1080, height=1080, safe_top=100, safe_bottom=180, safe_lr=90),
}


@dataclass
class ProjectRenderResult:
    output_path: Path
    thumbnail_path: Path
    duration_s: float
    width: int
    height: int
    scene_timings: list[dict[str, Any]]


def get_aspect_profile(aspect_ratio: str | None) -> AspectProfile:
    """Lấy cấu hình khung hình và safe zone theo tỷ lệ."""
    return ASPECT_PROFILES.get(aspect_ratio or "9:16", ASPECT_PROFILES["9:16"])


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _hex_to_rgb(
    hex_color: str, fallback: tuple[int, int, int] = (63, 185, 80)
) -> tuple[int, int, int]:
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            pass
    return fallback


def _load_font(
    filename: str,
    size: int,
    language: str = "vi",
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        resolve_font_for_language(Path(filename).stem, language=language),
        FONT_DIR / filename,
        FONT_DIR / "BeVietnamPro-Bold.ttf",
        FONT_DIR / "BeVietnamPro-SemiBold.ttf",
    ]
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _ass_font_name(font_path: Path) -> str:
    stem = font_path.stem.lower()
    if "notosansjp" in stem:
        return "Noto Sans JP"
    if "yugothb" in stem:
        return "Yu Gothic Bold"
    if "yugoth" in stem:
        return "Yu Gothic"
    if "meiryob" in stem or "meiryo" in stem:
        return "Meiryo"
    if "msgothic" in stem:
        return "MS Gothic"
    return "Be Vietnam Pro"


def _format_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    minutes = (ms % 3_600_000) // 60_000
    seconds = (ms % 60_000) // 1_000
    centis = (ms % 1_000) // 10
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _create_fallback_image(out_path: Path, profile: AspectProfile, index: int) -> Path:
    """Tạo ảnh nền dự phòng khi cảnh chưa có file hợp lệ."""
    palettes = [
        ((24, 34, 46), (48, 72, 92)),
        ((32, 28, 44), (66, 56, 88)),
        ((22, 40, 34), (44, 82, 68)),
    ]
    top_rgb, bot_rgb = palettes[index % len(palettes)]
    img = Image.new("RGB", (profile.width, profile.height), top_rgb)
    draw = ImageDraw.Draw(img)
    for y in range(profile.height):
        t = y / max(1, profile.height - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (profile.width, y)], fill=(r, g, b))
    img.save(out_path, format="PNG")
    return out_path


def _render_badge_png(
    badge: dict[str, Any],
    accent_color: str,
    out_path: Path,
    profile: AspectProfile,
    language: str = "vi",
) -> tuple[Path, int, int, int, int]:
    """Vẽ overlay badge dạng viên thuốc bo tròn bằng Pillow + font theo ngôn ngữ."""
    label = str(badge.get("label") or "").strip()
    value = str(badge.get("value") or "").strip()
    position = str(badge.get("position") or "top_right").strip().lower()
    if not label and not value:
        raise ValueError("Badge trống")

    max_w = max(240, profile.width - 2 * profile.safe_lr)
    scale_factor = 0.85 if profile.width == 1080 and profile.height == 1080 else 1.0
    label_font = _load_font("BeVietnamPro-SemiBold.ttf", int(24 * scale_factor), language=language)
    value_font = _load_font("BeVietnamPro-Bold.ttf", int(34 * scale_factor), language=language)

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)

    pad_x = int(28 * scale_factor)
    pad_y = int(16 * scale_factor)
    gap_y = int(6 * scale_factor) if (label and value) else 0

    label_bbox = draw.textbbox((0, 0), label, font=label_font) if label else (0, 0, 0, 0)
    value_bbox = draw.textbbox((0, 0), value, font=value_font) if value else (0, 0, 0, 0)

    label_w = label_bbox[2] - label_bbox[0]
    label_h = label_bbox[3] - label_bbox[1]
    value_w = value_bbox[2] - value_bbox[0]
    value_h = value_bbox[3] - value_bbox[1]

    text_w = max(label_w, value_w)
    badge_w = min(max_w, text_w + pad_x * 2 + 18)
    badge_h = pad_y * 2 + label_h + value_h + gap_y + 8

    accent_rgb = _hex_to_rgb(accent_color)
    img = Image.new("RGBA", (badge_w, badge_h), (0, 0, 0, 0))
    canvas = ImageDraw.Draw(img)

    radius = min(28, badge_h // 2)
    canvas.rounded_rectangle(
        [(2, 2), (badge_w - 3, badge_h - 3)],
        radius=radius,
        fill=(18, 22, 28, 230),
        outline=(*accent_rgb, 255),
        width=3,
    )
    # Thanh nhấn bên trái
    canvas.rounded_rectangle(
        [(14, 14), (22, badge_h - 15)],
        radius=4,
        fill=(*accent_rgb, 255),
    )

    text_x = pad_x + 12
    cursor_y = pad_y
    if label:
        canvas.text((text_x, cursor_y), label, font=label_font, fill=(215, 222, 232, 255))
        cursor_y += label_h + gap_y
    if value:
        canvas.text((text_x, cursor_y), value, font=value_font, fill=(255, 255, 255, 255))

    img.save(out_path, format="PNG")

    if position == "top_left":
        bx = profile.safe_lr
        by = profile.safe_top + 12
    elif position == "bottom_left":
        bx = profile.safe_lr
        by = profile.height - profile.safe_bottom - badge_h - 150
    elif position == "bottom_right":
        bx = profile.width - profile.safe_lr - badge_w
        by = profile.height - profile.safe_bottom - badge_h - 150
    else:
        bx = profile.width - profile.safe_lr - badge_w
        by = profile.safe_top + 12

    bx = max(profile.safe_lr, min(bx, profile.width - profile.safe_lr - badge_w))
    by = max(profile.safe_top, min(by, profile.height - profile.safe_bottom - badge_h))
    return out_path, badge_w, badge_h, bx, by


def _zoompan_expr(motion: str, total_frames: int, profile: AspectProfile, fps: int) -> str:
    denom = max(1, total_frames - 1)
    motion_norm = (motion or "zoom_in").strip().lower()
    if motion_norm == "zoom_out":
        z = f"1.12-0.12*on/{denom}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion_norm == "pan_left":
        z = "1.12"
        x = f"(iw-iw/zoom)*(1-on/{denom})"
        y = "(ih-ih/zoom)/2"
    elif motion_norm == "pan_right":
        z = "1.12"
        x = f"(iw-iw/zoom)*(on/{denom})"
        y = "(ih-ih/zoom)/2"
    elif motion_norm == "ken_burns":
        z = f"1+0.14*on/{denom}"
        x = f"(iw-iw/zoom)*(0.25+0.5*on/{denom})"
        y = f"(ih-ih/zoom)*(0.25+0.5*on/{denom})"
    elif motion_norm == "static":
        z = "1.0"
        x = "0"
        y = "0"
    else:
        z = f"1+0.12*on/{denom}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"

    return (
        f"zoompan=z='{z}':d={total_frames}:x='{x}':y='{y}'"
        f":s={profile.width}x{profile.height}:fps={fps}"
    )


def _is_video_asset(scene: Any, asset_path: Path) -> bool:
    ext = asset_path.suffix.lower()
    if ext in _VIDEO_EXTS:
        return True
    if ext in _IMAGE_EXTS:
        return False
    visual_type = str(_get_field(scene, "visual_type", "stock_image") or "").lower()
    return visual_type in {"stock_video", "ai_video_slot"}


def _render_scene_clip(
    scene: Any,
    index: int,
    duration_s: float,
    profile: AspectProfile,
    fps: int,
    accent_color: str,
    tmp_dir: Path,
    language: str = "vi",
) -> Path:
    """Render 1 cảnh thành clip trung gian đồng nhất WxH, fps, yuv420p."""
    out_clip = tmp_dir / f"scene_{index:02d}.mp4"
    raw_asset = _get_field(scene, "asset_path")
    asset_path = Path(raw_asset) if raw_asset else None
    if not asset_path or not asset_path.exists():
        logger.warning("Cảnh %d thiếu asset (%s), dùng ảnh nền dự phòng", index, raw_asset)
        asset_path = _create_fallback_image(tmp_dir / f"fallback_{index:02d}.png", profile, index)

    badge_data = _get_field(scene, "overlay_badge")
    badge_info: tuple[Path, int, int, int, int] | None = None
    if isinstance(badge_data, dict) and (badge_data.get("label") or badge_data.get("value")):
        try:
            badge_info = _render_badge_png(
                badge_data,
                accent_color,
                tmp_dir / f"badge_{index:02d}.png",
                profile,
                language=language,
            )
        except Exception as exc:
            logger.warning("Không tạo được badge cảnh %d: %s", index, exc)

    inputs: list[str] = []
    if _is_video_asset(scene, asset_path):
        inputs.extend(["-stream_loop", "-1", "-i", str(asset_path)])
        base_filter = (
            f"[0:v]scale={profile.width}:{profile.height}:force_original_aspect_ratio=increase,"
            f"crop={profile.width}:{profile.height},setsar=1,fps={fps},"
            f"trim=duration={duration_s:.3f},setpts=PTS-STARTPTS[vbase];"
        )
    else:
        inputs.extend(["-i", str(asset_path)])
        total_frames = max(1, int(round(duration_s * fps)))
        motion = str(_get_field(scene, "motion_effect", "zoom_in") or "zoom_in")
        zp = _zoompan_expr(motion, total_frames, profile, fps)
        visual_type = str(_get_field(scene, "visual_type", "stock_image") or "").lower()

        is_extreme_wide_product = False
        if visual_type == "product_image" and profile.height > profile.width:
            try:
                with Image.open(asset_path) as im:
                    iw, ih = im.size
                    if ih > 0 and (iw / ih) > 1.85:
                        is_extreme_wide_product = True
            except OSError:
                pass

        if is_extreme_wide_product:
            base_filter = (
                f"[0:v]split[bg_raw][fg_raw];"
                f"[bg_raw]scale={profile.width}:{profile.height}:force_original_aspect_ratio=increase,"
                f"crop={profile.width}:{profile.height},setsar=1,boxblur=25:5,eq=brightness=-0.10[bg];"
                f"[fg_raw]scale={profile.width}:{profile.height}:force_original_aspect_ratio=decrease,"
                f"setsar=1[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2[canvas];"
                f"[canvas]{zp}[vbase];"
            )
        else:
            # Full-bleed edge-to-edge cover framing (supersampled 1.15x for crisp Ken Burns)
            cover_w = int(profile.width * 1.15)
            cover_h = int(profile.height * 1.15)
            base_filter = (
                f"[0:v]scale={cover_w}:{cover_h}:force_original_aspect_ratio=increase,"
                f"crop={cover_w}:{cover_h},setsar=1,{zp}[vbase];"
            )

    if badge_info is not None:
        badge_path, _, _, bx, by = badge_info
        inputs.extend(["-i", str(badge_path)])
        filter_complex = (
            f"{base_filter}[vbase][1:v]overlay={bx}:{by}:format=auto,format=yuv420p[vout]"
        )
    else:
        filter_complex = f"{base_filter}[vbase]format=yuv420p[vout]"

    args = [
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-r",
        str(fps),
        "-t",
        f"{duration_s:.3f}",
        "-an",
        str(out_clip),
    ]
    ff.run_ffmpeg(args)
    return out_clip


def _chunk_words(timings: list[dict[str, Any]], max_words: int = 4) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in timings:
        word = str(item.get("word") or "").strip()
        if not word:
            continue
        current.append(
            {
                "word": word,
                "start_ms": int(item.get("start_ms", 0)),
                "end_ms": int(item.get("end_ms", 0)),
            }
        )
        ends_clause = word[-1] in {".", ",", "!", "?", ":", ";"}
        if len(current) >= max_words or (ends_clause and len(current) >= 2):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    return chunks


def _build_ass_subtitles(
    scenes: list[Any],
    scene_timings: list[dict[str, Any]],
    profile: AspectProfile,
    accent_color: str,
    ass_path: Path,
    language: str = "vi",
) -> Path | None:
    """Tạo file ASS: karaoke đồng bộ từng từ (có TTS) hoặc chữ thơ fade-in/out (không TTS)."""
    has_tts = any(t.get("tts_path") is not None for t in scene_timings)
    accent_ass = _hex_to_ass_color(accent_color)
    margin_v = profile.safe_bottom + (24 if profile.height >= 1920 else 16)
    margin_l = profile.safe_lr
    font_path = resolve_font_for_language("BeVietnamPro-Bold", language=language)
    ass_font = _ass_font_name(font_path)
    is_ja = (language or "vi").strip().lower().startswith("ja")

    if has_tts:
        font_size = 54 if profile.width == 1080 and profile.height == 1920 else 46
        outline = 4
        primary_color = "&H00FFFFFF&"
        bold_flag = -1
    else:
        font_size = 46 if profile.width == 1080 and profile.height == 1920 else 40
        outline = 2
        primary_color = "&H00F4F4F4&"
        bold_flag = 0

    header = (
        "[Script Info]\n"
        "Title: Studio Subtitles\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {profile.width}\n"
        f"PlayResY: {profile.height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{ass_font},{font_size},{primary_color},&H000000FF,"
        f"&H00000000,&H80000000,{bold_flag},0,0,0,100,100,0.5,0,1,{outline},2,2,"
        f"{margin_l},{margin_l},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events: list[str] = []
    if has_tts:
        for scene, timing in zip(scenes, scene_timings, strict=True):
            tts_start_ms = int(round(timing["tts_start_s"] * 1000))
            raw_timings = list(_get_field(scene, "word_timings") or [])
            if not raw_timings:
                narration = str(_get_field(scene, "narration_text") or "").strip()
                tts_dur = float(timing.get("tts_duration_s") or 0.0)
                if narration and tts_dur > 0:
                    raw_timings = interpolate_word_timings(narration, tts_dur)
            for chunk in _chunk_words(raw_timings, max_words=4):
                for active_idx, active_word in enumerate(chunk):
                    ev_start = tts_start_ms + active_word["start_ms"]
                    if active_idx + 1 < len(chunk):
                        ev_end = tts_start_ms + chunk[active_idx + 1]["start_ms"]
                    else:
                        ev_end = tts_start_ms + active_word["end_ms"]
                    ev_end = max(ev_start + 50, ev_end)

                    parts: list[str] = []
                    for word_idx, w in enumerate(chunk):
                        escaped = _escape_ass(w["word"])
                        if word_idx == active_idx:
                            parts.append(f"{{\\c{accent_ass}}}{escaped}{{\\c&H00FFFFFF&}}")
                        else:
                            parts.append(escaped)
                    line_text = ("" if is_ja else " ").join(parts)
                    events.append(
                        f"Dialogue: 0,{_format_ass_time(ev_start)},{_format_ass_time(ev_end)},"
                        f"Default,,0,0,0,,{line_text}"
                    )
    else:
        wrap_width = 42 if profile.width >= 1920 else 28
        for scene, timing in zip(scenes, scene_timings, strict=True):
            text = str(_get_field(scene, "on_screen_text") or "").strip()
            if not text:
                continue
            start_s = timing["start_s"] + 0.35
            end_s = timing["start_s"] + timing["duration_s"] - 0.35
            if end_s <= start_s + 0.4:
                start_s = timing["start_s"] + 0.1
                end_s = timing["start_s"] + timing["duration_s"] - 0.1
            wrapped = "\\N".join(
                _escape_ass(line) for line in textwrap.wrap(text, width=wrap_width) or [text]
            )
            events.append(
                f"Dialogue: 0,{_format_ass_time(int(start_s * 1000))},"
                f"{_format_ass_time(int(end_s * 1000))},Default,,0,0,0,,"
                f"{{\\fad(450,450)}}{wrapped}"
            )

    if not events:
        return None

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


def _resolve_sfx_path(sfx_dir: Path, cue: str) -> Path | None:
    cue_clean = (cue or "").strip().lower()
    if not cue_clean or cue_clean == "none":
        return None
    for ext in (".wav", ".mp3", ".ogg"):
        candidate = sfx_dir / f"{cue_clean}{ext}"
        if candidate.exists():
            return candidate
    return None


def _concat_scenes_xfade(
    scene_clips: list[Path],
    scene_starts: list[float],
    xfade_specs: list[tuple[str, float, float]],
    target_fps: int,
    tmp_dir: Path,
) -> tuple[list[Path], list[tuple[str, float, float]]]:
    """Khi >8 cảnh (video dài 16:9), ghép xfade theo từng cụm 6 cảnh để tránh tràn RAM."""
    if len(scene_clips) <= 8:
        return scene_clips, xfade_specs

    chunk_size = 6
    chunk_clips: list[Path] = []
    chunk_starts: list[int] = []

    for c_idx, start in enumerate(range(0, len(scene_clips), chunk_size)):
        end = min(len(scene_clips), start + chunk_size)
        chunk_starts.append(start)
        if end - start == 1:
            chunk_clips.append(scene_clips[start])
            continue

        chunk_out = tmp_dir / f"chunk_{c_idx:02d}.mp4"
        c_inputs: list[str] = []
        c_filters: list[str] = []
        for local_i, clip_path in enumerate(scene_clips[start:end]):
            c_inputs.extend(["-i", str(clip_path)])
            c_filters.append(
                f"[{local_i}:v]fps={target_fps},settb=AVTB,format=yuv420p[cv{local_i}];"
            )

        prev_label = "cv0"
        for local_i in range(1, end - start):
            global_i = start + local_i
            trans_name, trans_dur, _global_offset = xfade_specs[global_i - 1]
            local_offset = max(0.0, round(scene_starts[global_i] - scene_starts[start], 3))
            next_label = "cvout" if local_i == (end - start - 1) else f"cvx{local_i}"
            c_filters.append(
                f"[{prev_label}][cv{local_i}]xfade=transition={trans_name}:"
                f"duration={trans_dur:.3f}:offset={local_offset:.3f}[{next_label}];"
            )
            prev_label = next_label

        ff.run_ffmpeg(
            [
                *c_inputs,
                "-filter_complex",
                "".join(c_filters),
                "-map",
                f"[{prev_label}]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-an",
                "-r",
                str(target_fps),
                "-y",
                str(chunk_out),
            ]
        )
        chunk_clips.append(chunk_out)

    chunk_xfade_specs: list[tuple[str, float, float]] = []
    for start in chunk_starts[1:]:
        trans_name, trans_dur, _ = xfade_specs[start - 1]
        chunk_xfade_specs.append((trans_name, trans_dur, scene_starts[start]))

    return chunk_clips, chunk_xfade_specs


def render_project_video(
    project: Any,
    channel: Any,
    music: Any | None = None,
    *,
    fps: int | None = None,
    sfx_dir: Path | None = None,
    out_dir: Path | None = None,
) -> ProjectRenderResult:
    """
    Render dự án đa cảnh thành video hoàn chỉnh + thumbnail:
    1. Render từng cảnh ra intermediate MP4 (Ken Burns + badge cho ảnh, fill+crop cho video).
    2. Ghép cảnh bằng FFmpeg xfade (duration=0.35) và theo dõi timeline chính xác.
    3. Burn phụ đề ASS (Karaoke word-synced khi có TTS, hoặc fade-in/out khi không giọng).
    4. Mix 3 lớp âm thanh (TTS adelay + SFX -14dB + Nhạc sidechaincompress) + loudnorm.
    """
    raw_scenes = list(_get_field(project, "scenes") or [])
    if not raw_scenes:
        raise ValueError("Dự án chưa có cảnh nào để render")
    scenes = sorted(raw_scenes, key=lambda s: int(_get_field(s, "scene_index", 0) or 0))

    aspect_ratio = (
        _get_field(project, "aspect_ratio") or _get_field(channel, "aspect_ratio") or "9:16"
    )
    language = str(_get_field(project, "language") or _get_field(channel, "language") or "vi")
    profile = get_aspect_profile(str(aspect_ratio))
    target_fps = int(fps or _get_field(channel, "fps", 30) or 30)
    accent_color = str(_get_field(channel, "accent_color", "#3fb950") or "#3fb950")

    settings = get_settings()
    project_id = _get_field(project, "id", "adhoc")
    tmp_dir = settings.cache_dir / "projects" / str(project_id) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    proj_voice = _get_field(project, "voice_enabled")
    voice_enabled = (
        bool(proj_voice)
        if proj_voice is not None
        else bool(_get_field(channel, "voice_enabled", False))
    )

    # Bước 1: Tính thời lượng từng cảnh và render intermediate clips
    scene_durs: list[float] = []
    scene_tts_files: list[Path | None] = []
    scene_tts_durs: list[float] = []
    scene_clips: list[Path] = []

    for idx, scene in enumerate(scenes):
        base_dur = float(_get_field(scene, "duration_s", 5.0) or 5.0)
        tts_raw = _get_field(scene, "tts_audio_path")
        tts_path = Path(tts_raw) if voice_enabled and tts_raw else None
        if tts_path and not tts_path.exists():
            tts_path = None

        tts_dur = float(_get_field(scene, "tts_duration_s", 0.0) or 0.0)
        if tts_path and tts_dur <= 0.0:
            try:
                tts_dur = ff.audio_duration(tts_path)
            except ff.FFmpegError:
                tts_dur = 0.0

        dur = max(base_dur, 1.5)
        if tts_path and tts_dur > 0:
            dur = max(dur, tts_dur + 0.65)

        scene_durs.append(round(dur, 3))
        scene_tts_files.append(tts_path)
        scene_tts_durs.append(tts_dur)
        clip_path = _render_scene_clip(
            scene,
            idx,
            dur,
            profile,
            target_fps,
            accent_color,
            tmp_dir,
            language=language,
        )
        scene_clips.append(clip_path)

    # Bước 2: Tính toán timeline xfade chính xác
    scene_starts: list[float] = [0.0]
    curr_dur = scene_durs[0]
    xfade_specs: list[tuple[str, float, float]] = []
    for i in range(1, len(scenes)):
        raw_trans = str(_get_field(scenes[i], "transition_in", "fade") or "fade").strip().lower()
        trans_name = raw_trans if raw_trans in _SUPPORTED_XFADE else "fade"
        trans_dur = (
            0.05
            if raw_trans == "none"
            else round(min(0.35, scene_durs[i - 1] * 0.4, scene_durs[i] * 0.4), 3)
        )
        offset = max(0.0, round(curr_dur - trans_dur, 3))
        scene_starts.append(offset)
        xfade_specs.append((trans_name, trans_dur, offset))
        curr_dur = offset + scene_durs[i]

    total_duration = round(curr_dur, 3)

    scene_timings: list[dict[str, Any]] = []
    for i in range(len(scenes)):
        tts_start_s = scene_starts[i] + (0.20 if i > 0 else 0.05)
        scene_timings.append(
            {
                "scene_index": int(_get_field(scenes[i], "scene_index", i) or i),
                "start_s": scene_starts[i],
                "duration_s": scene_durs[i],
                "tts_path": scene_tts_files[i],
                "tts_duration_s": scene_tts_durs[i],
                "tts_start_s": round(tts_start_s, 3),
            }
        )

    # Bước 3: Tạo phụ đề ASS
    ass_path = _build_ass_subtitles(
        scenes,
        scene_timings,
        profile,
        accent_color,
        tmp_dir / "subtitles.ass",
        language=language,
    )

    # Bước 4: Ghép xfade (theo cụm nếu >8 cảnh) + burn subtitles + mix 3 lớp âm thanh
    final_clips, final_xfade_specs = _concat_scenes_xfade(
        scene_clips,
        scene_starts,
        xfade_specs,
        target_fps,
        tmp_dir,
    )
    inputs: list[str] = []
    filter_parts: list[str] = []

    for i, clip_path in enumerate(final_clips):
        inputs.extend(["-i", str(clip_path)])
        filter_parts.append(f"[{i}:v]fps={target_fps},settb=AVTB,format=yuv420p[v{i}];")

    if len(final_clips) == 1:
        v_chain_out = "v0"
    else:
        prev_label = "v0"
        for idx, (trans_name, trans_dur, offset) in enumerate(final_xfade_specs, start=1):
            next_label = "vconcat" if idx == len(final_clips) - 1 else f"vx{idx}"
            filter_parts.append(
                f"[{prev_label}][v{idx}]xfade=transition={trans_name}:"
                f"duration={trans_dur:.3f}:offset={offset:.3f}[{next_label}];"
            )
            prev_label = next_label
        v_chain_out = prev_label

    if ass_path is not None:
        esc_ass = _escape_filter_path(ass_path.resolve().as_posix())
        font_path = resolve_font_for_language("BeVietnamPro-Bold", language=language)
        esc_fonts = _escape_filter_path(font_path.parent.resolve().as_posix())
        filter_parts.append(
            f"[{v_chain_out}]subtitles=filename='{esc_ass}':fontsdir='{esc_fonts}',"
            f"format=yuv420p[vfinal];"
        )
    else:
        filter_parts.append(f"[{v_chain_out}]format=yuv420p[vfinal];")

    next_input_idx = len(final_clips)

    # Audio Layer 1: Per-scene TTS
    tts_labels: list[str] = []
    for k, timing in enumerate(scene_timings):
        t_path = timing["tts_path"]
        if t_path is None:
            continue
        inputs.extend(["-i", str(t_path)])
        delay_ms = max(0, int(round(timing["tts_start_s"] * 1000)))
        lbl = f"atts_{k}"
        filter_parts.append(
            f"[{next_input_idx}:a]adelay={delay_ms}:all=1,"
            f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[{lbl}];"
        )
        tts_labels.append(f"[{lbl}]")
        next_input_idx += 1

    has_tts = len(tts_labels) > 0
    if has_tts:
        if len(tts_labels) == 1:
            tts_src = tts_labels[0]
        else:
            filter_parts.append(
                f"{''.join(tts_labels)}amix=inputs={len(tts_labels)}:duration=longest:normalize=0[atts_mix];"
            )
            tts_src = "[atts_mix]"
        filter_parts.append(
            f"{tts_src}apad=whole_dur={total_duration:.3f},atrim=duration={total_duration:.3f},"
            f"asetpts=PTS-STARTPTS[atts];"
        )

    # Audio Layer 2: Per-scene SFX cues (~ -14 dB)
    resolved_sfx_dir = sfx_dir or getattr(settings, "sfx_dir", settings.music_dir.parent / "sfx")
    sfx_labels: list[str] = []
    for i, scene in enumerate(scenes):
        cue = str(_get_field(scene, "sfx_cue", "none") or "none")
        sfx_path = _resolve_sfx_path(resolved_sfx_dir, cue)
        if sfx_path is None:
            continue
        inputs.extend(["-i", str(sfx_path)])
        trigger_s = scene_starts[i] if i > 0 else 0.05
        delay_ms = max(0, int(round(trigger_s * 1000)))
        lbl = f"asfx_{i}"
        filter_parts.append(
            f"[{next_input_idx}:a]adelay={delay_ms}:all=1,volume=-14dB,"
            f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[{lbl}];"
        )
        sfx_labels.append(f"[{lbl}]")
        next_input_idx += 1

    has_sfx = len(sfx_labels) > 0
    if has_sfx:
        if len(sfx_labels) == 1:
            sfx_src = sfx_labels[0]
        else:
            filter_parts.append(
                f"{''.join(sfx_labels)}amix=inputs={len(sfx_labels)}:duration=longest:normalize=0[asfx_mix];"
            )
            sfx_src = "[asfx_mix]"
        filter_parts.append(
            f"{sfx_src}apad=whole_dur={total_duration:.3f},atrim=duration={total_duration:.3f},"
            f"asetpts=PTS-STARTPTS[asfx];"
        )

    # Audio Layer 3: Background music
    music_raw_path = _get_field(music, "path") if music is not None else None
    music_path = Path(music_raw_path) if music_raw_path else None
    has_music = music_path is not None and music_path.exists()
    if has_music:
        inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        fade_out_start = max(0.0, round(total_duration - 2.0, 3))
        music_vol = 0.28 if has_tts else 0.65
        filter_parts.append(
            f"[{next_input_idx}:a]atrim=duration={total_duration:.3f},asetpts=PTS-STARTPTS,"
            f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out_start:.3f}:d=2.0,"
            f"volume={music_vol}[amusic];"
        )
        next_input_idx += 1

    # Combine layers + loudnorm
    mix_inputs: list[str] = []
    if has_music and has_tts:
        filter_parts.append(
            "[atts]asplit=2[atts_sc][atts_mix];"
            "[amusic][atts_sc]sidechaincompress="
            "threshold=0.008:ratio=8:attack=15:release=250:makeup=1[amusic_ducked];"
        )
        mix_inputs.extend(["[amusic_ducked]", "[atts_mix]"])
    elif has_music:
        mix_inputs.append("[amusic]")
    elif has_tts:
        mix_inputs.append("[atts]")

    if has_sfx:
        mix_inputs.append("[asfx]")

    if not mix_inputs:
        filter_parts.append(f"anullsrc=r=44100:cl=stereo:d={total_duration:.3f}[afinal]")
    elif len(mix_inputs) == 1:
        filter_parts.append(f"{mix_inputs[0]}loudnorm=I=-16:TP=-1.5:LRA=11[afinal]")
    else:
        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0,"
            f"loudnorm=I=-16:TP=-1.5:LRA=11[afinal]"
        )

    date_str = datetime.now().strftime("%Y-%m-%d")
    channel_slug = str(_get_field(channel, "slug", "studio") or "studio")
    target_dir = (out_dir or settings.out_dir) / date_str / channel_slug
    target_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{channel_slug}-p{project_id}-{uuid.uuid4().hex[:8]}"
    output_path = target_dir / f"{base_name}.mp4"
    thumbnail_path = target_dir / f"{base_name}.jpg"

    args = [
        *inputs,
        "-filter_complex",
        "".join(filter_parts),
        "-map",
        "[vfinal]",
        "-map",
        "[afinal]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-r",
        str(target_fps),
        "-t",
        f"{total_duration:.3f}",
        "-movflags",
        "+faststart",
        "-y",
        str(output_path),
    ]
    logger.info(
        "Render Studio project=%s (%s, %dx%d, %.2fs, %d cảnh)",
        project_id,
        aspect_ratio,
        profile.width,
        profile.height,
        total_duration,
        len(scenes),
    )
    ff.run_ffmpeg(args)

    thumb_ts = min(1.0, max(0.1, total_duration * 0.3))
    try:
        ff.run_ffmpeg(
            [
                "-ss",
                f"{thumb_ts:.2f}",
                "-i",
                str(output_path),
                "-vframes",
                "1",
                "-q:v",
                "2",
                "-y",
                str(thumbnail_path),
            ]
        )
    except ff.FFmpegError as exc:
        logger.warning("Không thể tạo thumbnail cho %s: %s", output_path, exc)

    try:
        social_pkg = _get_field(project, "social_package", {}) or {}
        yt_meta = social_pkg.get("youtube") if isinstance(social_pkg, dict) else {}
        raw_headline = (
            (yt_meta.get("thumbnail_text") if isinstance(yt_meta, dict) else None)
            or _get_field(project, "title", "")
            or "OrbitReel"
        )
        headline = str(raw_headline).strip()[:48]
        badge_text = str(_get_field(channel, "market_region", "") or "").strip()
        thumb_source = thumbnail_path if thumbnail_path.exists() else output_path
        generate_ctr_thumbnail(
            thumb_source,
            thumbnail_path,
            headline,
            aspect_ratio=str(aspect_ratio),
            language=language,
            accent_color=accent_color,
            badge_text=badge_text,
        )
    except Exception as exc:
        logger.warning("Không thể tạo thumbnail CTR cho %s: %s", output_path, exc)

    info = ff.probe(output_path)
    return ProjectRenderResult(
        output_path=output_path,
        thumbnail_path=thumbnail_path,
        duration_s=info.duration,
        width=info.width,
        height=info.height,
        scene_timings=scene_timings,
    )
