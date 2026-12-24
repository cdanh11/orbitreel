from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import CaptionCreate, CaptionOut, CaptionUpdate
from app.core.db import get_session
from app.models import Caption, Channel

router = APIRouter(tags=["captions"])


def _caption_or_404(session: Session, caption_id: int) -> Caption:
    caption = session.get(Caption, caption_id)
    if caption is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy caption")
    return caption


@router.get("/channels/{channel_id}/captions", response_model=list[CaptionOut])
def list_captions(channel_id: int, session: Session = Depends(get_session)) -> list[CaptionOut]:
    if session.get(Channel, channel_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    rows = session.scalars(
        select(Caption).where(Caption.channel_id == channel_id).order_by(Caption.id)
    ).all()
    return [CaptionOut.model_validate(c) for c in rows]


@router.post("/channels/{channel_id}/captions", response_model=CaptionOut, status_code=201)
def create_caption(
    channel_id: int, payload: CaptionCreate, session: Session = Depends(get_session)
) -> CaptionOut:
    if session.get(Channel, channel_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    caption = Caption(channel_id=channel_id, **payload.model_dump())
    session.add(caption)
    session.commit()
    session.refresh(caption)
    return CaptionOut.model_validate(caption)


@router.patch("/captions/{caption_id}", response_model=CaptionOut)
def update_caption(
    caption_id: int, payload: CaptionUpdate, session: Session = Depends(get_session)
) -> CaptionOut:
    caption = _caption_or_404(session, caption_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(caption, field, value)
    session.commit()
    session.refresh(caption)
    return CaptionOut.model_validate(caption)


@router.delete("/captions/{caption_id}", status_code=204)
def delete_caption(caption_id: int, session: Session = Depends(get_session)) -> Response:
    session.delete(_caption_or_404(session, caption_id))
    session.commit()
    return Response(status_code=204)
