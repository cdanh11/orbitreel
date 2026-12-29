"""Template chữ cho video: title_card, karaoke, minimal_hook."""

import logging
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import get_settings
from app.models import Channel

logger = logging.getLogger(__name__)


FONT_DIR = get_settings().music_dir.parent / "fonts"


def _get_font_path(font_name: str) -> Path:
    """Lấy đường dẫn font, fallback về SemiBold."""
    candidates = [
        FONT_DIR / f"{font_name}.ttf",
        FONT_DIR / f"{font_name}.TTF",
        FONT_DIR / "BeVietnamPro-SemiBold.ttf",
    ]
    for p in candidates:
        if p.exists():
            return p
    return FONT_DIR / "BeVietnamPro-SemiBold.ttf"


def resolve_font_for_language(font_name: str, language: str = "vi") -> Path:
    """Chọn font phù hợp với ngôn ngữ (hỗ trợ tiếng Nhật trên Windows và thư mục fonts)."""
    if (language or "vi").strip().lower().startswith("ja"):
        jp_candidates = [
            FONT_DIR / "NotoSansJP-Bold.ttf",
            Path("C:/Windows/Fonts/YuGothB.ttc"),
            Path("C:/Windows/Fonts/meiryob.ttc"),
            Path("C:/Windows/Fonts/msgothic.ttc"),
        ]
        for candidate in jp_candidates:
            if candidate.exists():
                return candidate
    return _get_font_path(font_name)


def _escape_ass(text: str) -> str:
    """Escape ký tự đặc biệt cho ASS."""
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def _escape_filter_path(path: str) -> str:
    """Escape đường dẫn Windows cho filter graph (dấu ':' sau ổ đĩa)."""
    return path.replace("\\", "/").replace(":", "\\:")


def _escape_drawtext(text: str) -> str:
    """Escape ký tự đặc biệt trong giá trị drawtext."""
    return (
        text.replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace(":", "\\:")
        .replace("%", "\\%")
        .replace("\n", "\\n")
    )


def _hex_to_drawtext_color(hex_color: str) -> str:
    """Màu cho drawtext: #RRGGBB (khác định dạng ASS)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 6:
        return f"#{hex_color}"
    return "white"


def _hex_to_ass_color(hex_color: str) -> str:
    """Chuyển #RRGGBB sang AABBGGRR (ASS format)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 6:
        r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
        return f"&H{b}{g}{r}&"
    return "&HFFFFFF&"


class TemplateBase(ABC):
    """Base class cho các template chữ."""

    @abstractmethod
    def build_filter(
        self,
        video_label: str,
        caption_text: str,
        channel: Channel,
    ) -> str:
        """Trả về filter graph chuỗi cho ffmpeg."""
        pass


class TitleCardTemplate(TemplateBase):
    """
    Template: Title card + caption tĩnh.
    - Hook hiển thị lớn ở trên (title card) trong 2-3 giây
    - Caption text hiển thị ở giữa màn hình, tĩnh suốt video
    """

    def build_filter(self, video_label: str, caption_text: str, channel: Channel) -> str:
        font_path = _escape_filter_path(_get_font_path(channel.font_name).as_posix())
        accent = _hex_to_drawtext_color(channel.accent_color)

        # Parse hook và text từ caption_text (format: "hook\n\ntext" hoặc chỉ "text")
        parts = caption_text.split("\n\n", 1)
        hook = _escape_drawtext(parts[0]) if len(parts) > 1 else ""
        body = _escape_drawtext(parts[1]) if len(parts) > 1 else _escape_drawtext(caption_text)

        # Safe zone: top 13%, bottom 19.3%, right 13%
        # 1080x1920: top margin ~250, bottom margin ~370, right margin ~140
        margin_v = 250

        if hook:
            # Hook hiển thị 0-3s, font lớn, màu accent, viền đen
            hook_filter = (
                f"drawtext="
                f"fontfile='{font_path}':"
                f"text='{hook}':"
                f"fontsize=72:"
                f"fontcolor={accent}:"
                f"borderw=4:"
                f"bordercolor=black@0.8:"
                f"x=(w-text_w)/2:"
                f"y={margin_v}:"
                f"enable='between(t,0,3)'"
            )
        else:
            hook_filter = ""

        # Body text hiển thị suốt video, font nhỏ hơn, giữa màn hình
        body_filter = (
            f"drawtext="
            f"fontfile='{font_path}':"
            f"text='{body}':"
            f"fontsize=48:"
            f"fontcolor=white:"
            f"borderw=3:"
            f"bordercolor=black@0.8:"
            f"x=(w-text_w)/2:"
            f"y=(h-text_h)/2:"
            f"line_spacing=10"
        )

        filters = [f"[{video_label}]"]
        if hook_filter:
            filters.append(f"{hook_filter}[v1];[v1]")
        else:
            filters.append("")
        filters.append(f"{body_filter}[vout]")

        return "".join(filters)


class KaraokeTemplate(TemplateBase):
    """
    Template: Phụ đề karaoke từng từ.
    - Mỗi từ highlight theo thời gian (cần timing chính xác)
    - Hiện tại chia đều duration cho từng từ bằng hiệu ứng \\k của ASS
    """

    def build_filter(self, video_label: str, caption_text: str, channel: Channel) -> str:
        font_path = _get_font_path(channel.font_name).as_posix()
        accent = _hex_to_ass_color(channel.accent_color)

        # Parse hook và body
        parts = caption_text.split("\n\n", 1)
        body = _escape_ass(parts[1]) if len(parts) > 1 else _escape_ass(caption_text)

        # Chia từ tiếng Việt (giữ dấu)
        words = body.split()
        if not words:
            words = [body]

        # Ước lượng duration per word (tổng duration / số từ, min 0.3s)
        total_duration = 30.0
        dur_per_word = max(0.3, total_duration / len(words))

        # Tạo ASS karaoke: {\k<duration>}word
        ass_parts = []
        for word in words:
            k_dur = int(dur_per_word * 100)  # ASS dùng centiseconds
            ass_parts.append(f"{{\\k{k_dur}}}{word}")

        karaoke_text = " ".join(ass_parts)

        margin_v = 300  # thấp hơn cho karaoke
        margin_l = 140

        ass_content = self._generate_ass(
            karaoke_text, font_path, accent, margin_v, margin_l, channel
        )
        ass_path = get_settings().cache_dir / "tmp" / f"karaoke-{uuid.uuid4().hex[:8]}.ass"
        ass_path.parent.mkdir(parents=True, exist_ok=True)
        ass_path.write_text(ass_content, encoding="utf-8")

        escaped_path = _escape_filter_path(ass_path.as_posix())
        return (
            f"[{video_label}]"
            f"subtitles=filename='{escaped_path}':"
            f"force_style='FontName={Path(font_path).stem},FontSize=56,PrimaryColour={accent},"
            f"Outline=3,Shadow=2,MarginV={margin_v},MarginL={margin_l},MarginR={margin_l},Alignment=2'[vout]"
        )

    def _generate_ass(
        self,
        karaoke_text: str,
        font_path: str,
        accent: str,
        margin_v: int,
        margin_l: int,
        channel: Channel,
    ) -> str:
        """Tạo nội dung file ASS."""
        font_name = Path(font_path).stem
        return (
            f"[Script Info]\n"
            f"Title: Karaoke\n"
            f"ScriptType: v4.00+\n"
            f"PlayResX: {channel.width}\n"
            f"PlayResY: {channel.height}\n"
            f"WrapStyle: 0\n"
            f"ScaledBorderAndShadow: yes\n\n"
            f"[V4+ Styles]\n"
            f"Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            f"BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
            f"BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,{font_name},56,{accent},&H000000FF,&H00000000,&H80000000,0,0,0,0,"
            f"100,100,0,0,1,3,2,2,{margin_l},{margin_l},{margin_v},1\n\n"
            f"[Events]\n"
            f"Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            f"Dialogue: 0,0:00:00.00,0:00:30.00,Default,,0,0,0,,{karaoke_text}\n"
        )


class MinimalHookTemplate(TemplateBase):
    """
    Template: Hook ngắn tối giản.
    - Chỉ hiển thị hook (nếu có) ở giữa màn hình, fade in/out
    - Hoặc caption text ngắn gọn, font lớn, hiệu ứng minimal
    """

    def build_filter(self, video_label: str, caption_text: str, channel: Channel) -> str:
        font_path = _escape_filter_path(_get_font_path(channel.font_name).as_posix())
        accent = _hex_to_drawtext_color(channel.accent_color)

        parts = caption_text.split("\n\n", 1)
        hook = _escape_drawtext(parts[0]) if len(parts) > 1 else ""
        body = _escape_drawtext(parts[1]) if len(parts) > 1 else _escape_drawtext(caption_text)

        # Ưu tiên hook, fallback body
        display_text = hook if hook else body

        filter_str = (
            f"drawtext="
            f"fontfile='{font_path}':"
            f"text='{display_text}':"
            f"fontsize=64:"
            f"fontcolor={accent}:"
            f"borderw=2:"
            f"bordercolor=black@0.6:"
            f"x=(w-text_w)/2:"
            f"y=(h-text_h)/2:"
            f"alpha='if(lt(t,1),t,if(gt(t,29),30-t,1))':"
            f"enable='between(t,0,30)'"
        )

        return f"[{video_label}]{filter_str}[vout]"


def get_template(template_kind: str) -> TemplateBase:
    """Factory lấy template theo loại."""
    templates = {
        "title_card": TitleCardTemplate(),
        "karaoke": KaraokeTemplate(),
        "minimal_hook": MinimalHookTemplate(),
    }
    return templates.get(template_kind, TitleCardTemplate())
