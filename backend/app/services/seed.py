"""Seed dữ liệu mẫu lần đầu: 3 kênh, caption và media cục bộ."""

from datetime import datetime
from pathlib import Path

from mutagen import File as MutagenFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import ffmpeg as ff
from app.core.paths import ASSETS_DIR, CACHE_DIR
from app.models import Caption, Channel, Clip, Music, TemplateKind

AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".flac", ".ogg"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv"}
TEST_CLIP_IDS = ("test_lifestyle", "test_nature", "test_tech")

SEED: list[dict] = [
    {
        "name": "Thiên nhiên chill",
        "slug": "thien-nhien-chill",
        "description": "Reel phong cảnh dịu nhẹ, hook ngắn, không giọng đọc",
        "template": TemplateKind.MINIMAL_HOOK.value,
        "voice_enabled": False,
        "voice": None,
        "music_mood": "calm",
        "source_query": "nature forest sunrise",
        "accent_color": "#3fb950",
        "captions": [
            (
                "Hít vào thật sâu",
                "Có những buổi sáng không cần lý do để đẹp, chỉ cần bạn chịu dừng lại ba giây.",
                ["#thiennhien", "#chill", "#binhyen"],
            ),
            (
                "Rừng chưa bao giờ vội",
                "Cây không đua nhau lớn, suối không đua nhau chảy. "
                "Bạn cũng không cần đua với ai hôm nay.",
                ["#rung", "#slowliving"],
            ),
            (
                "Mặt trời lên chậm thôi",
                "Bình minh không đến sớm hơn vì bạn lo lắng. Nó đến đúng giờ, như mọi khi.",
                ["#binhminh", "#nui"],
            ),
            (
                "Tiếng mưa là đủ",
                "Có những bản nhạc không cần nhạc cụ, chỉ cần mái tôn và một chiều mưa.",
                ["#mua", "#asmr"],
            ),
            (
                "Biển giữ hết phiền lo",
                "Đứng đủ lâu trước biển, bạn sẽ quên mất mình định giận ai.",
                ["#bien", "#chill"],
            ),
            (
                "Đi chậm lại một nhịp",
                "Con đường đẹp nhất thường là con đường bạn suýt bỏ qua vì đi quá nhanh.",
                ["#duongmon", "#dadi"],
            ),
        ],
    },
    {
        "name": "Nhạc & lời",
        "slug": "nhac-va-loi",
        "description": "Reel nhạc nền, phụ đề karaoke chạy từng từ",
        "template": TemplateKind.KARAOKE.value,
        "voice_enabled": False,
        "voice": None,
        "music_mood": "lofi",
        "source_query": "abstract waves night city",
        "accent_color": "#e0a458",
        "captions": [
            (
                "",
                "Đèn vàng, trang sách dở, và một bản lofi quen đến mức không cần chọn.",
                ["#lofi", "#hocbai"],
            ),
            (
                "",
                "Có bài hát nghe lần đầu thấy thường, nghe lần thứ mười thì thành của riêng mình.",
                ["#nhac", "#lofi"],
            ),
            ("", "Đêm dài vừa đủ để xong một việc và kịp nhớ một người.", ["#dem", "#lofi"]),
            (
                "",
                "Tai nghe đeo lên là thế giới bớt ồn, dù ngoài kia vẫn vậy.",
                ["#tainhe", "#focus"],
            ),
            ("", "Một vòng playlist nữa rồi ngủ, hứa đấy.", ["#playlist", "#chill"]),
            ("", "Nhạc không lời nói hộ những câu bạn chưa kịp nói.", ["#nhackhongloi"]),
        ],
    },
    {
        "name": "Review nhanh",
        "slug": "review-nhanh",
        "description": "Reel mẹo và review, có giọng đọc tiếng Việt",
        "template": TemplateKind.TITLE_CARD.value,
        "voice_enabled": True,
        "voice": "vi-VN-HoaiMyNeural",
        "music_mood": "upbeat",
        "source_query": "workspace desk city",
        "accent_color": "#4cc2ff",
        "captions": [
            (
                "Ba điều trước khi mua",
                "Đừng mua vì đẹp trên ảnh. Hãy hỏi: nó nặng bao nhiêu, sạc mấy lần, "
                "và hỏng thì sửa ở đâu.",
                ["#review", "#meovat"],
            ),
            (
                "Ứng dụng đáng cài",
                "Một ứng dụng tốt là ứng dụng bạn mở mỗi ngày mà không nhớ là mình đã cài nó.",
                ["#app", "#nangsuat"],
            ),
            (
                "Sai lầm hay gặp",
                "Sắp xếp không phải là cất đi cho khuất mắt, "
                "mà là lần sau tìm thấy trong mười giây.",
                ["#sapxep", "#tochuc"],
            ),
            (
                "Đáng tiền không",
                "Thứ đắt nhất không phải món đồ, mà là chỗ nó chiếm trong nhà bạn.",
                ["#tieudung", "#review"],
            ),
            (
                "Mẹo nhỏ mỗi ngày",
                "Ghi lại một việc mỗi tối, tuần sau bạn sẽ biết thời gian của mình đi đâu.",
                ["#nhatky", "#nangsuat"],
            ),
            (
                "Trước khi quyết",
                "Chờ 48 giờ trước món đồ thứ ba trong tháng. Đa số ham muốn tự biến mất.",
                ["#toigian", "#chidodung"],
            ),
        ],
    },
]


def seed_if_empty(session: Session) -> int:
    if session.scalar(select(Channel.id).limit(1)) is not None:
        return 0

    created = 0
    for item in SEED:
        fields = {key: value for key, value in item.items() if key != "captions"}
        channel = Channel(**fields)
        session.add(channel)
        session.flush()
        for hook, text, hashtags in item["captions"]:
            session.add(Caption(channel_id=channel.id, hook=hook, text=text, hashtags=hashtags))
        created += 1

    session.commit()
    return created


def _orientation(width: int, height: int) -> str:
    if height > width:
        return "portrait"
    if width > height:
        return "landscape"
    return "square"


def _audio_duration(path: Path) -> float:
    tagged = MutagenFile(str(path))
    length = getattr(getattr(tagged, "info", None), "length", None)
    if length:
        return float(length)
    try:
        return ff.audio_duration(path)
    except ff.FFmpegError:
        return 0.0


def seed_local_media(session: Session) -> dict[str, int]:
    """Đăng ký clip trong cache/clips và nhạc trong assets/music để chạy được ngay."""
    added_clips = 0
    known_clips = {Path(c.path).resolve() for c in session.scalars(select(Clip)).all() if c.path}
    clip_dir = CACHE_DIR / "clips"
    if clip_dir.exists():
        for path in sorted(clip_dir.iterdir()):
            if path.suffix.lower() not in VIDEO_SUFFIXES or path.stem in TEST_CLIP_IDS:
                continue
            resolved = path.resolve()
            if resolved in known_clips:
                continue
            try:
                info = ff.probe(path)
            except ff.FFmpegError:
                continue
            if info.duration <= 0:
                continue
            session.add(
                Clip(
                    provider="local",
                    source_id=path.stem,
                    page_url=str(path),
                    file_url=str(path),
                    path=str(path),
                    query="local",
                    orientation=_orientation(info.width, info.height),
                    duration_s=info.duration,
                    width=info.width,
                    height=info.height,
                    downloaded_at=datetime.utcnow(),
                )
            )
            added_clips += 1

    added_music = 0
    known_music = {Path(m.path).resolve() for m in session.scalars(select(Music)).all()}
    music_dir = ASSETS_DIR / "music"
    if music_dir.exists():
        for path in sorted(music_dir.rglob("*")):
            if path.suffix.lower() not in AUDIO_SUFFIXES:
                continue
            resolved = path.resolve()
            if resolved in known_music:
                continue
            session.add(
                Music(
                    path=str(path),
                    title=path.stem,
                    mood=path.parent.name if path.parent != music_dir else "calm",
                    duration_s=_audio_duration(path),
                )
            )
            added_music += 1

    session.commit()
    return {"clips": added_clips, "music": added_music}


FLEET_CHANNELS_SEED: list[dict] = [
    {
        "fleet_code": "B1",
        "name": "US AI & Gadgets",
        "slug": "us-ai-gadgets",
        "description": "High-RPM US faceless tech, AI workflows & smart gadget reviews.",
        "template": TemplateKind.TITLE_CARD.value,
        "content_type": "trend_video",
        "language": "en",
        "aspect_ratio": "9:16",
        "approval_mode": "review_output",
        "market_region": "US",
        "timezone": "America/New_York",
        "niche": "AI tools, productivity & smart gadgets",
        "target_format": "hybrid",
        "monetization_mode": "adsense_ypp",
        "voice_enabled": True,
        "voice": "en-US-AndrewNeural",
        "music_mood": "upbeat",
        "source_query": "modern tech desk workspace",
        "accent_color": "#f59e0b",
        "posting_schedule_label": "19:00 & 11:00 EST",
    },
    {
        "fleet_code": "B2",
        "name": "US Calm Mind",
        "slug": "us-calm-mind",
        "description": "US ambient mindfulness, nature healing & calm focus sessions.",
        "template": TemplateKind.MINIMAL_HOOK.value,
        "content_type": "healing_random",
        "language": "en",
        "aspect_ratio": "9:16",
        "approval_mode": "review_output",
        "market_region": "US",
        "timezone": "America/New_York",
        "niche": "Mindfulness, nature healing & deep focus",
        "target_format": "hybrid",
        "monetization_mode": "adsense_ypp",
        "voice_enabled": False,
        "voice": None,
        "music_mood": "healing",
        "source_query": "peaceful forest morning mist",
        "accent_color": "#10b981",
        "posting_schedule_label": "20:00 EST",
    },
    {
        "fleet_code": "B3",
        "name": "JP Mindful Hacks",
        "slug": "jp-mindful-hacks",
        "description": "Japanese minimalism, mindful habits & clean living tips.",
        "template": TemplateKind.TITLE_CARD.value,
        "content_type": "trend_video",
        "language": "ja",
        "aspect_ratio": "9:16",
        "approval_mode": "review_output",
        "market_region": "JP",
        "timezone": "Asia/Tokyo",
        "niche": "Minimalism, mindful productivity & wellness",
        "target_format": "hybrid",
        "monetization_mode": "adsense_ypp",
        "voice_enabled": True,
        "voice": "ja-JP-NanamiNeural",
        "music_mood": "chill",
        "source_query": "japanese zen minimalist room",
        "accent_color": "#8b5cf6",
        "posting_schedule_label": "20:00 JST",
    },
    {
        "fleet_code": "B4",
        "name": "VN Đời Sống Healing",
        "slug": "vn-doi-song-healing",
        "description": "Kênh thiên nhiên chữa lành, nhịp sống chậm và góc nhìn tích cực.",
        "template": TemplateKind.MINIMAL_HOOK.value,
        "content_type": "healing_random",
        "language": "vi",
        "aspect_ratio": "9:16",
        "approval_mode": "review_output",
        "market_region": "VN",
        "timezone": "Asia/Ho_Chi_Minh",
        "niche": "Đời sống bình yên, thiên nhiên & chữa lành",
        "target_format": "hybrid",
        "monetization_mode": "adsense_ypp",
        "voice_enabled": False,
        "voice": None,
        "music_mood": "healing",
        "source_query": "mountain stream nature calm",
        "accent_color": "#3fb950",
        "posting_schedule_label": "19:30 ICT",
    },
]


def seed_fleet_channels(session: Session) -> list[Channel]:
    """Tạo 4 kênh đội hình OrbitReel đa thị trường (B1..B4) nếu chưa có (idempotent)."""
    channels: list[Channel] = []
    created = False
    for item in FLEET_CHANNELS_SEED:
        existing = session.scalar(
            select(Channel).where(
                or_(
                    Channel.fleet_code == item["fleet_code"],
                    Channel.slug == item["slug"],
                )
            )
        )
        if existing is not None:
            if not existing.fleet_code:
                existing.fleet_code = item["fleet_code"]
                created = True
            channels.append(existing)
            continue
        channel = Channel(**item)
        session.add(channel)
        session.flush()
        channels.append(channel)
        created = True

    if created:
        session.commit()
    return channels
