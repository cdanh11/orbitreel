"""High-CTR YouTube / Shorts / Reels thumbnail generator using Pillow and FFmpeg."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

from app.core import ffmpeg as ff
from app.render.templates import FONT_DIR, resolve_font_for_language

logger = logging.getLogger(__name__)

_VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v"}

_ASPECT_CONFIGS: dict[str, dict[str, int]] = {
    "16:9": {
        "width": 1280,
        "height": 720,
        "margin_x": 76,
        "top_y": 48,
        "bottom_y": 656,
        "headline_size": 76,
        "min_headline_size": 46,
        "badge_size": 30,
    },
    "9:16": {
        "width": 1080,
        "height": 1920,
        "margin_x": 84,
        "top_y": 190,
        "bottom_y": 1590,
        "headline_size": 84,
        "min_headline_size": 52,
        "badge_size": 34,
    },
    "1:1": {
        "width": 1080,
        "height": 1080,
        "margin_x": 72,
        "top_y": 64,
        "bottom_y": 988,
        "headline_size": 74,
        "min_headline_size": 46,
        "badge_size": 30,
    },
}


def _parse_hex_color(hex_color: str) -> tuple[int, int, int]:
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (
                int(cleaned[0:2], 16),
                int(cleaned[2:4], 16),
                int(cleaned[4:6], 16),
            )
        except ValueError:
            pass
    return (245, 158, 11)


def _load_font(language: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        resolve_font_for_language("BeVietnamPro-ExtraBold", language=language),
        FONT_DIR / "BeVietnamPro-Bold.ttf",
        FONT_DIR / "BeVietnamPro-SemiBold.ttf",
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            return ImageFont.truetype(str(path), size=size, index=0)
        except Exception as exc:
            logger.debug("Font load skipped", extra={"path": str(path), "error": str(exc)})
    return ImageFont.load_default()


def _extract_source_image(source_path: Path) -> Image.Image:
    if source_path.suffix.lower() in _VIDEO_EXTS:
        duration = 4.0
        try:
            duration = max(0.4, ff.probe(source_path).duration)
        except Exception:
            duration = 4.0
        seek_s = max(0.0, min(1.5, duration * 0.15)) if duration > 0.5 else 0.0
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            ff.run_ffmpeg(
                [
                    "-ss",
                    f"{seek_s:.2f}",
                    "-i",
                    str(source_path),
                    "-vframes",
                    "1",
                    "-q:v",
                    "2",
                    "-y",
                    str(tmp_path),
                ]
            )
            with Image.open(tmp_path) as frame:
                return frame.convert("RGB")
        finally:
            tmp_path.unlink(missing_ok=True)

    with Image.open(source_path) as opened:
        transposed = ImageOps.exif_transpose(opened)
        if transposed.mode in ("RGBA", "LA") or (
            transposed.mode == "P" and "transparency" in transposed.info
        ):
            rgba = transposed.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (18, 18, 22))
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        if transposed.mode != "RGB":
            return transposed.convert("RGB")
        return transposed.copy()


def _apply_vignette(canvas: Image.Image) -> Image.Image:
    width, height = canvas.size
    strip = Image.new("L", (1, height), 0)
    top_end = int(height * 0.28)
    bot_start = int(height * 0.48)
    pixels = strip.load()
    if pixels is not None:
        for y in range(height):
            if y < top_end and top_end > 0:
                ratio = 1.0 - (y / top_end)
                pixels[0, y] = int(155 * (ratio**1.4))
            elif y > bot_start and height > bot_start:
                ratio = (y - bot_start) / (height - bot_start)
                pixels[0, y] = int(220 * (ratio**1.2))
    alpha_mask = strip.resize((width, height), Image.Resampling.BILINEAR)
    dark_layer = Image.new("RGBA", (width, height), (9, 9, 13, 0))
    dark_layer.putalpha(alpha_mask)
    composed = Image.alpha_composite(canvas.convert("RGBA"), dark_layer)
    return composed.convert("RGB")


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> float:
    if not text:
        return 0.0
    bbox = draw.textbbox((0, 0), text, font=font)
    return float(bbox[2] - bbox[0])


def _wrap_text_to_width(
    text: str,
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 3,
) -> tuple[list[str], bool]:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return [], True

    lines: list[str] = []
    if " " in cleaned:
        words = cleaned.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if _text_width(draw, candidate, font) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
                current = word
            else:
                # Single word wider than max_width -> split by character
                buf = ""
                for ch in word:
                    if _text_width(draw, buf + ch, font) <= max_width or not buf:
                        buf += ch
                    else:
                        lines.append(buf)
                        buf = ch
                current = buf
        if current:
            lines.append(current)
    else:
        # CJK / spaceless text (e.g. Japanese) wraps cleanly character-by-character
        current = ""
        for ch in cleaned:
            if _text_width(draw, current + ch, font) <= max_width or not current:
                current += ch
            else:
                lines.append(current)
                current = ch
        if current:
            lines.append(current)

    fits = len(lines) <= max_lines and all(
        _text_width(draw, line, font) <= max_width for line in lines
    )
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while len(last) > 1 and _text_width(draw, f"{last}…", font) > max_width:
            last = last[:-1]
        lines[-1] = f"{last}…"
    return lines, fits


def generate_ctr_thumbnail(
    source_image_or_video: Path,
    out_path: Path,
    headline: str,
    *,
    aspect_ratio: str = "9:16",
    language: str = "vi",
    accent_color: str = "#f59e0b",
    badge_text: str = "",
) -> Path:
    """Generate a high-CTR cover thumbnail with dark vignette, badge, and bold headline."""
    src = Path(source_image_or_video)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    cfg = _ASPECT_CONFIGS.get(aspect_ratio, _ASPECT_CONFIGS["9:16"])
    target_w, target_h = cfg["width"], cfg["height"]

    base = _extract_source_image(src)
    fitted = ImageOps.fit(
        base,
        (target_w, target_h),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )
    fitted = ImageEnhance.Contrast(fitted).enhance(1.06)
    fitted = ImageEnhance.Color(fitted).enhance(1.06)
    canvas = _apply_vignette(fitted)

    draw = ImageDraw.Draw(canvas)
    accent_rgb = _parse_hex_color(accent_color)
    margin_x = cfg["margin_x"]

    badge_clean = (badge_text or "").strip().upper()[:24]
    if badge_clean:
        badge_font = _load_font(language, cfg["badge_size"])
        bbox = draw.textbbox((0, 0), badge_clean, font=badge_font)
        bw = (bbox[2] - bbox[0]) + 36
        bh = (bbox[3] - bbox[1]) + 22
        bx, by = margin_x, cfg["top_y"]
        draw.rounded_rectangle(
            [bx, by, bx + bw, by + bh],
            radius=bh // 2,
            fill=accent_rgb,
        )
        luminance = 0.299 * accent_rgb[0] + 0.587 * accent_rgb[1] + 0.114 * accent_rgb[2]
        badge_ink = (12, 12, 16) if luminance > 135 else (250, 250, 252)
        draw.text(
            (bx + 18, by + 10 - bbox[1]),
            badge_clean,
            font=badge_font,
            fill=badge_ink,
        )

    headline_clean = " ".join((headline or "").split()).strip()
    if headline_clean:
        bar_gap = 28
        bar_width = 12
        max_text_w = target_w - (margin_x * 2) - bar_width - bar_gap

        chosen_font = _load_font(language, cfg["headline_size"])
        chosen_size = cfg["headline_size"]
        lines: list[str] = [headline_clean]
        for size in range(cfg["headline_size"], cfg["min_headline_size"] - 1, -4):
            candidate_font = _load_font(language, size)
            wrapped, fits = _wrap_text_to_width(
                headline_clean, draw, candidate_font, max_text_w, max_lines=3
            )
            chosen_font = candidate_font
            chosen_size = size
            lines = wrapped
            if fits:
                break

        line_heights: list[int] = []
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=chosen_font)
            line_heights.append(max(chosen_size, bbox[3] - bbox[1]))
        line_gap = max(12, int(chosen_size * 0.2))
        block_h = sum(line_heights) + line_gap * max(0, len(lines) - 1)

        top_y = max(cfg["top_y"] + 80, cfg["bottom_y"] - block_h)
        draw.rounded_rectangle(
            [margin_x, top_y, margin_x + bar_width, top_y + block_h],
            radius=bar_width // 2,
            fill=accent_rgb,
        )

        stroke_w = max(4, chosen_size // 14)
        text_x = margin_x + bar_width + bar_gap
        cursor_y = top_y
        for line, lh in zip(lines, line_heights, strict=True):
            draw.text(
                (text_x + 4, cursor_y + 5),
                line,
                font=chosen_font,
                fill=(10, 10, 14),
            )
            draw.text(
                (text_x, cursor_y),
                line,
                font=chosen_font,
                fill=(250, 250, 252),
                stroke_width=stroke_w,
                stroke_fill=(10, 10, 14),
            )
            cursor_y += lh + line_gap

    canvas.save(out, format="JPEG", quality=92, optimize=True)
    return out
