from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Caption, Channel, TemplateKind
from app.services.seed import SEED, seed_if_empty


def test_seed_creates_three_channels_with_captions(session: Session) -> None:
    assert seed_if_empty(session) == 3

    channels = session.scalars(select(Channel).order_by(Channel.id)).all()
    assert [channel.slug for channel in channels] == [
        "thien-nhien-chill",
        "nhac-va-loi",
        "review-nhanh",
    ]
    assert session.scalar(select(func.count()).select_from(Caption)) == 18


def test_seed_covers_every_template(session: Session) -> None:
    seed_if_empty(session)
    used = {channel.template for channel in session.scalars(select(Channel)).all()}
    assert used == {kind.value for kind in TemplateKind}


def test_seed_sets_voice_only_for_the_review_channel(session: Session) -> None:
    seed_if_empty(session)
    voiced = session.scalars(select(Channel).where(Channel.voice_enabled.is_(True))).all()
    assert [channel.slug for channel in voiced] == ["review-nhanh"]
    assert voiced[0].voice == "vi-VN-HoaiMyNeural"


def test_seed_keeps_every_caption_active(session: Session) -> None:
    seed_if_empty(session)
    query = select(func.count()).select_from(Caption).where(Caption.active.is_(False))
    assert session.scalar(query) == 0


def test_seed_skips_when_channels_exist(session: Session) -> None:
    seed_if_empty(session)
    assert seed_if_empty(session) == 0
    assert session.scalar(select(func.count()).select_from(Channel)) == 3


def test_local_seed_skips_color_patterns_and_keeps_real_footage(session, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from app.models import Clip
    from app.services import seed

    clip_dir = tmp_path / "clips"
    clip_dir.mkdir()
    for name in (*seed.TEST_CLIP_IDS, "real_footage"):
        (clip_dir / f"{name}.mp4").touch()
    monkeypatch.setattr(seed, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(seed, "ASSETS_DIR", tmp_path)
    monkeypatch.setattr(
        seed.ff, "probe", lambda _: SimpleNamespace(duration=30, width=1080, height=1920)
    )
    assert seed.seed_local_media(session) == {"clips": 1, "music": 0}
    assert session.scalar(select(Clip)).source_id == "real_footage"
    assert len(list(clip_dir.iterdir())) == 4


def test_seed_runs_again_on_a_fresh_database(session: Session) -> None:
    seed_if_empty(session)
    assert all("captions" in item for item in SEED)
