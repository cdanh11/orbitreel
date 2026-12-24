from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from mutagen import File as MutagenFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import MusicOut, MusicScanResult
from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.core.db import get_session
from app.models import Music
from app.providers.audio_providers import fetch_dynamic_audio

router = APIRouter(prefix="/music", tags=["music"])

AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".flac", ".ogg"}


def _duration_of(path: Path) -> float:
    tagged = MutagenFile(str(path))
    length = getattr(getattr(tagged, "info", None), "length", None)
    if length:
        return float(length)
    try:
        return ff.audio_duration(path)
    except ff.FFmpegError:
        return 0.0


def _mood_of(path: Path, music_dir: Path) -> str:
    parent = path.parent
    return parent.name if parent != music_dir else "calm"


@router.get("", response_model=list[MusicOut])
def list_music(session: Session = Depends(get_session)) -> list[MusicOut]:
    rows = session.scalars(select(Music).order_by(Music.title)).all()
    return [MusicOut.model_validate(m) for m in rows]


@router.post("/scan", response_model=MusicScanResult)
def scan_music(session: Session = Depends(get_session)) -> MusicScanResult:
    music_dir = get_settings().music_dir
    on_disk = {p.resolve(): p for p in music_dir.rglob("*") if p.suffix.lower() in AUDIO_SUFFIXES}

    known = {Path(m.path).resolve(): m for m in session.scalars(select(Music)).all()}

    added = 0
    for resolved, path in on_disk.items():
        if resolved in known:
            continue
        session.add(
            Music(
                path=str(path),
                title=path.stem,
                mood=_mood_of(path, music_dir),
                duration_s=_duration_of(path),
            )
        )
        added += 1

    removed = 0
    for resolved, row in known.items():
        if resolved not in on_disk:
            session.delete(row)
            removed += 1

    session.commit()
    return MusicScanResult(added=added, removed=removed, total=len(on_disk))


class MusicFetchRequest(BaseModel):
    query: str = Field(default="flowing stream nature", min_length=1, max_length=120)
    mood: str = Field(default="healing", min_length=1, max_length=40)
    limit: int = Field(default=2, ge=1, le=5)


class MusicFetchResult(BaseModel):
    added: int
    tracks: list[MusicOut]


@router.post("/fetch", response_model=MusicFetchResult)
def fetch_music(
    payload: MusicFetchRequest,
    session: Session = Depends(get_session),
) -> MusicFetchResult:
    """Tìm và tải nhạc/âm thanh thiên nhiên sạch bản quyền từ Wikimedia/Openverse/Freesound."""
    music_dir = get_settings().music_dir
    downloaded = fetch_dynamic_audio(
        query=payload.query,
        mood=payload.mood,
        dest_dir=music_dir,
        min_duration_s=15.0,
        limit=payload.limit,
    )
    added_tracks: list[MusicOut] = []
    for item in downloaded:
        existing = session.scalar(select(Music).where(Music.path == str(item.path)))
        if existing is not None:
            continue
        row = Music(
            path=str(item.path),
            title=item.title[:200],
            mood=item.mood[:60],
            duration_s=item.duration_s,
            license=item.license[:120],
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        added_tracks.append(MusicOut.model_validate(row))
    return MusicFetchResult(added=len(added_tracks), tracks=added_tracks)


@router.delete("/{music_id}", status_code=204)
def delete_music(music_id: int, session: Session = Depends(get_session)) -> None:
    row = session.get(Music, music_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản nhạc")
    session.delete(row)
    session.commit()
