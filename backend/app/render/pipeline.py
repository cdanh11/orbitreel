"""Pipeline render video: ffmpeg filter graph để dựng video 9:16."""

import logging
import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models import Channel, Clip, Music
from app.render.templates import _escape_filter_path, get_template
from app.render.tts import TTSResult

logger = logging.getLogger(__name__)


@dataclass
class RenderPlan:
    clips: list[Clip]
    music: Music | None
    channel: Channel
    output_path: Path
    thumbnail_path: Path
    duration_s: int
    caption_text: str = ""
    tts_result: TTSResult | None = None


def build_render_plan(
    channel: Channel,
    selected_clips: list[Clip],
    music: Music | None,
    candidate_index: int,
    caption_text: str = "",
    tts_result: TTSResult | None = None,
) -> RenderPlan:
    date_str = datetime.now().strftime("%Y-%m-%d")
    out_dir = get_settings().out_dir / date_str / channel.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{channel.slug}-{candidate_index:02d}-{uuid.uuid4().hex[:8]}"
    output_path = out_dir / f"{base_name}.mp4"
    thumbnail_path = out_dir / f"{base_name}.jpg"

    return RenderPlan(
        clips=selected_clips,
        music=music,
        channel=channel,
        output_path=output_path,
        thumbnail_path=thumbnail_path,
        duration_s=channel.duration_s,
        caption_text=caption_text,
        tts_result=tts_result,
    )


def _build_scale_filter(channel: Channel) -> str:
    return (
        f"scale={channel.width}:{channel.height}:force_original_aspect_ratio=decrease,"
        f"pad={channel.width}:{channel.height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1"
    )


def _build_clip_segment_filter(
    clip: Clip, channel: Channel, segment_duration: float, clip_index: int
) -> str:
    scale_filter = _build_scale_filter(channel)
    # Clip ngắn hơn đoạn cần dùng: giữ khung cuối (tpad) rồi trim về đúng độ dài.
    pad = ""
    if clip.duration_s and clip.duration_s < segment_duration:
        pad = f"tpad=stop_mode=clone:stop_duration={segment_duration},"
    return (
        f"[{clip_index}:v]"
        f"{pad}"
        f"trim=duration={segment_duration},setpts=PTS-STARTPTS,"
        f"{scale_filter}[v{clip_index}];"
    )


def _build_concat_filter(num_clips: int) -> str:
    inputs = "".join(f"[v{i}]" for i in range(num_clips))
    return f"{inputs}concat=n={num_clips}:v=1:a=0[vconcat];"


def _build_music_filter(music: Music, total_duration: float, channel: Channel) -> str:
    music_path = _escape_filter_path(music.path)
    # Chỉ lặp vừa đủ; loop quá lớn khiến ffmpeg treo khi render dài.
    loops = 1
    if music.duration_s and music.duration_s > 0:
        plays = math.ceil(total_duration / music.duration_s)
        loops = min(max(plays, 1), 20)
    return (
        f"amovie='{music_path}':loop={loops},atrim=duration={total_duration},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d=2,afade=t=out:st={max(0, total_duration - 2)}:d=2,"
        f"volume=0.3[amusic_raw];"
    )


def _build_tts_filter(tts_result: TTSResult, total_duration: float) -> str:
    tts_path = _escape_filter_path(tts_result.path.as_posix())
    return (
        f"amovie='{tts_path}':loop=1,atrim=duration={total_duration},asetpts=PTS-STARTPTS,"
        f"volume=1.0[atts_raw];"
    )


def _build_audio_mix_filter(total_duration: float, has_tts: bool) -> str:
    if has_tts:
        return (
            "[amusic_raw][atts_raw]sidechaincompress="
            "threshold=0.003:ratio=20:attack=5:release=100:makeup=2[amusic_ducked];"
            "[amusic_ducked][atts_raw]amix=inputs=2:duration=first:dropout_transition=0,"
            "loudnorm=I=-16:TP=-1.5:LRA=11[afinal];"
        )
    else:
        return "[amusic_raw]loudnorm=I=-16:TP=-1.5:LRA=11[afinal];"


def _build_final_filter(channel: Channel, caption_text: str = "") -> str:
    if not caption_text:
        return "[vconcat]format=yuv420p[vfinal]"

    # Apply template filter
    template = get_template(channel.template)
    template_filter = template.build_filter("vconcat", caption_text, channel)

    return f"{template_filter};[vout]format=yuv420p[vfinal]"


def build_filter_graph(plan: RenderPlan) -> str:
    num_clips = len(plan.clips)
    if num_clips == 0:
        raise ValueError("Không có clip để render")

    segment_duration = plan.duration_s / num_clips
    filters = []

    for i, clip in enumerate(plan.clips):
        clip_path = _escape_filter_path(clip.path)
        filters.append(f"movie='{clip_path}'[{i}:v];")
        filters.append(_build_clip_segment_filter(clip, plan.channel, segment_duration, i))

    filters.append(_build_concat_filter(num_clips))

    has_tts = plan.tts_result is not None

    if plan.music:
        filters.append(_build_music_filter(plan.music, plan.duration_s, plan.channel))
        if has_tts:
            filters.append(_build_tts_filter(plan.tts_result, plan.duration_s))
        filters.append(_build_audio_mix_filter(plan.duration_s, has_tts))
        filters.append(_build_final_filter(plan.channel, plan.caption_text))
        filter_complex = "".join(filters)
        output_map = ["-map", "[vfinal]", "-map", "[afinal]"]
    elif has_tts:
        # Chỉ có TTS, không có nhạc
        filters.append(_build_tts_filter(plan.tts_result, plan.duration_s))
        filters.append("[atts_raw]loudnorm=I=-16:TP=-1.5:LRA=11[afinal];")
        filters.append(_build_final_filter(plan.channel, plan.caption_text))
        filter_complex = "".join(filters)
        output_map = ["-map", "[vfinal]", "-map", "[afinal]"]
    else:
        # Không có nhạc, không có TTS
        filters.append("[vconcat]format=yuv420p[vfinal]")
        filter_complex = "".join(filters)
        output_map = ["-map", "[vfinal]", "-an"]

    return filter_complex, output_map


def run_render(plan: RenderPlan) -> tuple[Path, float]:
    filter_complex, output_map = build_filter_graph(plan)

    args = [
        "-filter_complex",
        filter_complex,
        *output_map,
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-r",
        str(plan.channel.fps),
        "-t",
        str(plan.duration_s),
        "-y",
        str(plan.output_path),
    ]

    logger.info("Bắt đầu render: %s", plan.output_path)
    ff.run_ffmpeg(args)

    # Generate thumbnail at 1 second
    thumb_args = [
        "-ss",
        "1",
        "-i",
        str(plan.output_path),
        "-vframes",
        "1",
        "-q:v",
        "2",
        "-y",
        str(plan.thumbnail_path),
    ]
    try:
        ff.run_ffmpeg(thumb_args)
        logger.info("Thumbnail tạo xong: %s", plan.thumbnail_path)
    except ff.FFmpegError as exc:
        logger.warning("Không thể tạo thumbnail: %s", exc)

    info = ff.probe(plan.output_path)
    logger.info("Render xong: %s (%.1fs)", plan.output_path, info.duration)
    return plan.output_path, info.duration
