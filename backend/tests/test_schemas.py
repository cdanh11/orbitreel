import pytest

from app.api.schemas import (
    CaptionCreate,
    ChannelCreate,
    slugify,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Thiên nhiên chill", "thien-nhien-chill"),
        ("Nhạc & lời", "nhac-loi"),
        ("  Khoảng   trắng  ", "khoang-trang"),
        ("Review nhanh 2026", "review-nhanh-2026"),
        ("!!!", "kenh"),
        ("", "kenh"),
    ],
)
def test_slugify(value: str, expected: str) -> None:
    assert slugify(value) == expected


def test_channel_create_defaults() -> None:
    payload = ChannelCreate(name="Kênh mặc định")
    assert payload.template == "title_card"
    assert payload.duration_s == 30
    assert (payload.width, payload.height, payload.fps) == (1080, 1920, 30)
    assert payload.voice_enabled is False
    assert payload.active is True


def test_channel_create_rejects_out_of_range_duration() -> None:
    with pytest.raises(ValueError):
        ChannelCreate(name="Kênh lỗi", duration_s=1)


def test_caption_create_requires_text() -> None:
    with pytest.raises(ValueError):
        CaptionCreate(text="")
    assert CaptionCreate(text="Có nội dung").hashtags == []
