from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import ChannelCreate, ChannelOut, ChannelUpdate, TemplateOut, slugify
from app.core.db import get_session
from app.models import TEMPLATE_LABELS, Caption, Channel, TemplateKind

router = APIRouter(prefix="/channels", tags=["channels"])

VALID_TEMPLATES = {t.value for t in TemplateKind}


def _unique_slug(session: Session, name: str) -> str:
    base = slugify(name)
    slug, suffix = base, 2
    while session.scalar(select(Channel.id).where(Channel.slug == slug)) is not None:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


def _to_out(session: Session, channel: Channel) -> ChannelOut:
    out = ChannelOut.model_validate(channel)
    out.caption_count = (
        session.scalar(
            select(func.count()).select_from(Caption).where(Caption.channel_id == channel.id)
        )
        or 0
    )
    return out


def _get_or_404(session: Session, channel_id: int) -> Channel:
    channel = session.get(Channel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    return channel


@router.get("/templates", response_model=list[TemplateOut])
def list_templates() -> list[TemplateOut]:
    return [TemplateOut(id=t.value, label=TEMPLATE_LABELS[t]) for t in TemplateKind]


@router.get("", response_model=list[ChannelOut])
def list_channels(session: Session = Depends(get_session)) -> list[ChannelOut]:
    channels = session.scalars(select(Channel).order_by(Channel.id)).all()
    return [_to_out(session, c) for c in channels]


@router.post("", response_model=ChannelOut, status_code=201)
def create_channel(payload: ChannelCreate, session: Session = Depends(get_session)) -> ChannelOut:
    if payload.template not in VALID_TEMPLATES:
        raise HTTPException(status_code=422, detail=f"Template không hợp lệ: {payload.template}")
    data = payload.model_dump()
    data["slug"] = _unique_slug(session, payload.name)
    channel = Channel(**data)
    session.add(channel)
    session.commit()
    session.refresh(channel)
    return _to_out(session, channel)


@router.get("/{channel_id}", response_model=ChannelOut)
def get_channel(channel_id: int, session: Session = Depends(get_session)) -> ChannelOut:
    return _to_out(session, _get_or_404(session, channel_id))


@router.patch("/{channel_id}", response_model=ChannelOut)
def update_channel(
    channel_id: int, payload: ChannelUpdate, session: Session = Depends(get_session)
) -> ChannelOut:
    channel = _get_or_404(session, channel_id)
    if payload.template is not None and payload.template not in VALID_TEMPLATES:
        raise HTTPException(status_code=422, detail=f"Template không hợp lệ: {payload.template}")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    session.commit()
    session.refresh(channel)
    return _to_out(session, channel)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: int, session: Session = Depends(get_session)) -> Response:
    channel = _get_or_404(session, channel_id)
    session.delete(channel)
    session.commit()
    return Response(status_code=204)
