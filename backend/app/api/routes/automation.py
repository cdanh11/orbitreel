"""API routes for Phase 2 Automation, Trends Discovery, Product Queue, and Daily Digest."""

from __future__ import annotations

import logging
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.projects import (
    ProjectOut,
    _path_to_media_url,
    _resolve_channel,
    _to_project_out,
)
from app.core.config import get_settings
from app.core.db import get_session
from app.core.security import require_api_key
from app.models import (
    ApprovalMode,
    AutomationKind,
    AutomationRule,
    Channel,
    DailyDigest,
    ProductionProject,
    ProductQueueItem,
    ProjectStatus,
    QueueItemStatus,
    TrendStatus,
    TrendTopic,
)
from app.services.digest import (
    _pending_archival_count,
    _vn_day_start_utc,
    _vn_today,
    build_daily_digest,
    send_webhook_notification,
)
from app.services.scheduler import (
    compute_next_fire_time,
    remove_automation_rule,
    sync_automation_rule,
)
from app.services.studio import enqueue_project, run_automation_rule
from app.services.trends import discover_and_store_trends

router = APIRouter(prefix="/automation", tags=["automation"])

logger = logging.getLogger(__name__)

_ACTIVE_PROJECT_STATUSES = (
    ProjectStatus.ANALYZING.value,
    ProjectStatus.SCRIPTING.value,
    ProjectStatus.SOURCING.value,
    ProjectStatus.RENDERING.value,
    ProjectStatus.QA_CHECKING.value,
)
_VALID_KINDS = {k.value for k in AutomationKind}
_VALID_ASPECTS = {"9:16", "16:9", "1:1"}
_VALID_APPROVAL_MODES = {m.value for m in ApprovalMode}
_ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


class AdminSummaryOut(BaseModel):
    pending_review_count: int
    running_count: int
    today_created: int
    today_approved: int
    new_trends_count: int
    queued_products_count: int
    active_rules_count: int
    pending_archival_count: int


class AutomationRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    channel_id: int = Field(ge=1)
    kind: str
    cron: str = "0 6 * * *"
    enabled: bool = True
    videos_per_run: int = Field(default=1, ge=1, le=20)
    aspect_ratio: str = "9:16"
    language: str = "vi"
    voice_enabled: bool = False
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    config_json: dict[str, Any] = Field(default_factory=dict)


class AutomationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=140)
    channel_id: int | None = Field(default=None, ge=1)
    kind: str | None = None
    cron: str | None = None
    enabled: bool | None = None
    videos_per_run: int | None = Field(default=None, ge=1, le=20)
    aspect_ratio: str | None = None
    language: str | None = None
    voice_enabled: bool | None = None
    approval_mode: str | None = None
    config_json: dict[str, Any] | None = None


class AutomationRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    channel_id: int
    channel_name: str = "—"
    kind: str
    cron: str
    enabled: bool
    videos_per_run: int
    aspect_ratio: str
    language: str
    voice_enabled: bool
    approval_mode: str
    config_json: dict[str, Any]
    last_run_at: datetime | None
    next_run_at: datetime | None
    last_status: str | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class TrendTopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    region: str
    title: str
    summary: str
    url: str
    category: str
    score: float
    status: str
    project_id: int | None
    discovered_at: datetime


class DiscoverTrendsRequest(BaseModel):
    regions: list[str] = Field(default_factory=lambda: ["VN"])
    include_rss: bool = True
    custom_feeds: list[str] = Field(default_factory=list)
    limit_per_source: int = Field(default=10, ge=1, le=30)


class DiscoverTrendsResponse(BaseModel):
    added: int
    total_fetched: int
    topics: list[TrendTopicOut]


class ProduceTrendRequest(BaseModel):
    channel_id: int | None = None
    aspect_ratio: str = "9:16"
    language: str = "vi"
    voice_enabled: bool | None = None
    duration_s: int = Field(default=35, ge=10, le=120)
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    auto_run: bool = True


class ProductQueueItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    channel_name: str = "—"
    product_name: str
    price: str
    highlights: str
    product_url: str
    image_paths: list[str]
    image_urls: list[str] = Field(default_factory=list)
    priority: int
    status: str
    project_id: int | None
    error: str | None
    created_at: datetime
    updated_at: datetime


def _validate_cron(cron: str) -> None:
    try:
        CronTrigger.from_crontab(cron, timezone="Asia/Ho_Chi_Minh")
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Cron không hợp lệ: {cron}") from exc


def _to_rule_out(rule: AutomationRule, session: Session) -> AutomationRuleOut:
    channel = session.get(Channel, rule.channel_id)
    out = AutomationRuleOut.model_validate(rule)
    out.channel_name = channel.name if channel else "—"
    return out


def _to_queue_out(item: ProductQueueItem, session: Session) -> ProductQueueItemOut:
    channel = session.get(Channel, item.channel_id)
    out = ProductQueueItemOut.model_validate(item)
    out.channel_name = channel.name if channel else "—"
    out.image_urls = [
        url
        for path in (item.image_paths or [])
        if (url := _path_to_media_url(str(path))) is not None
    ]
    return out


@router.get("/admin-summary", response_model=AdminSummaryOut)
def get_admin_summary(session: Session = Depends(get_session)) -> AdminSummaryOut:
    day_start = _vn_day_start_utc(_vn_today())
    return AdminSummaryOut(
        pending_review_count=int(
            session.scalar(
                select(func.count())
                .select_from(ProductionProject)
                .where(ProductionProject.status == ProjectStatus.AWAITING_REVIEW.value)
            )
            or 0
        ),
        running_count=int(
            session.scalar(
                select(func.count())
                .select_from(ProductionProject)
                .where(ProductionProject.status.in_(_ACTIVE_PROJECT_STATUSES))
            )
            or 0
        ),
        today_created=int(
            session.scalar(
                select(func.count())
                .select_from(ProductionProject)
                .where(ProductionProject.created_at >= day_start)
            )
            or 0
        ),
        today_approved=int(
            session.scalar(
                select(func.count())
                .select_from(ProductionProject)
                .where(
                    ProductionProject.status == ProjectStatus.APPROVED.value,
                    ProductionProject.updated_at >= day_start,
                )
            )
            or 0
        ),
        new_trends_count=int(
            session.scalar(
                select(func.count())
                .select_from(TrendTopic)
                .where(TrendTopic.status == TrendStatus.NEW.value)
            )
            or 0
        ),
        queued_products_count=int(
            session.scalar(
                select(func.count())
                .select_from(ProductQueueItem)
                .where(ProductQueueItem.status == QueueItemStatus.QUEUED.value)
            )
            or 0
        ),
        active_rules_count=int(
            session.scalar(
                select(func.count())
                .select_from(AutomationRule)
                .where(AutomationRule.enabled.is_(True))
            )
            or 0
        ),
        pending_archival_count=_pending_archival_count(session),
    )


@router.get("/digest")
def get_daily_digest(session: Session = Depends(get_session)) -> dict[str, Any]:
    settings = get_settings()
    data = build_daily_digest(session)
    digest_row = session.scalar(
        select(DailyDigest).where(DailyDigest.digest_date == data["digest_date"])
    )
    data["notified_at"] = (
        digest_row.notified_at.isoformat() if digest_row and digest_row.notified_at else None
    )
    data["telegram_configured"] = bool(
        (settings.telegram_bot_token or "").strip() and (settings.telegram_chat_id or "").strip()
    )
    data["discord_configured"] = bool((settings.discord_webhook_url or "").strip())
    return data


@router.post("/digest/notify", dependencies=[Depends(require_api_key)])
def notify_daily_digest(session: Session = Depends(get_session)) -> dict[str, Any]:
    data = build_daily_digest(session)
    return send_webhook_notification(data, session=session)


@router.get("/rules", response_model=list[AutomationRuleOut])
def list_rules(session: Session = Depends(get_session)) -> list[AutomationRuleOut]:
    rows = session.scalars(select(AutomationRule).order_by(AutomationRule.id.desc())).all()
    return [_to_rule_out(r, session) for r in rows]


@router.post(
    "/rules",
    response_model=AutomationRuleOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_rule(
    payload: AutomationRuleCreate,
    session: Session = Depends(get_session),
) -> AutomationRuleOut:
    if payload.kind not in _VALID_KINDS:
        raise HTTPException(status_code=422, detail=f"Loại automation không hợp lệ: {payload.kind}")
    if payload.aspect_ratio not in _VALID_ASPECTS:
        raise HTTPException(
            status_code=422, detail=f"Khung hình không hợp lệ: {payload.aspect_ratio}"
        )
    if payload.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {payload.approval_mode}"
        )
    _validate_cron(payload.cron)
    if session.get(Channel, payload.channel_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    rule = AutomationRule(
        name=payload.name.strip(),
        channel_id=payload.channel_id,
        kind=payload.kind,
        cron=payload.cron.strip(),
        enabled=payload.enabled,
        videos_per_run=payload.videos_per_run,
        aspect_ratio=payload.aspect_ratio,
        language=payload.language,
        voice_enabled=payload.voice_enabled,
        approval_mode=payload.approval_mode,
        config_json=payload.config_json,
        next_run_at=compute_next_fire_time(payload.cron) if payload.enabled else None,
    )
    session.add(rule)
    session.commit()
    session.refresh(rule)
    sync_automation_rule(rule)
    return _to_rule_out(rule, session)


@router.patch(
    "/rules/{rule_id}", response_model=AutomationRuleOut, dependencies=[Depends(require_api_key)]
)
def update_rule(
    rule_id: int,
    payload: AutomationRuleUpdate,
    session: Session = Depends(get_session),
) -> AutomationRuleOut:
    rule = session.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc")

    data = payload.model_dump(exclude_unset=True)
    if "kind" in data and data["kind"] not in _VALID_KINDS:
        raise HTTPException(status_code=422, detail=f"Loại automation không hợp lệ: {data['kind']}")
    if "aspect_ratio" in data and data["aspect_ratio"] not in _VALID_ASPECTS:
        raise HTTPException(
            status_code=422, detail=f"Khung hình không hợp lệ: {data['aspect_ratio']}"
        )
    if "approval_mode" in data and data["approval_mode"] not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {data['approval_mode']}"
        )
    if "cron" in data:
        _validate_cron(data["cron"])
    if "channel_id" in data and session.get(Channel, data["channel_id"]) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    for key, val in data.items():
        setattr(rule, key, val)

    rule.next_run_at = compute_next_fire_time(rule.cron) if rule.enabled else None
    session.commit()
    session.refresh(rule)
    sync_automation_rule(rule)
    return _to_rule_out(rule, session)


@router.delete("/rules/{rule_id}", status_code=204, dependencies=[Depends(require_api_key)])
def delete_rule(rule_id: int, session: Session = Depends(get_session)) -> None:
    rule = session.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc")
    remove_automation_rule(rule_id)
    session.delete(rule)
    session.commit()


@router.post("/rules/{rule_id}/run-now", dependencies=[Depends(require_api_key)])
def run_rule_now(rule_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    rule = session.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc")
    session_factory = sessionmaker(
        bind=session.get_bind(), autoflush=False, expire_on_commit=False, future=True
    )
    return run_automation_rule(rule_id, session_factory=session_factory)


@router.get("/trends", response_model=list[TrendTopicOut])
def list_trends(
    status: str | None = Query(None),
    region: str | None = Query(None),
    source: str | None = Query(None),
    category: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[TrendTopicOut]:
    stmt = select(TrendTopic).order_by(TrendTopic.score.desc(), TrendTopic.id.desc())
    if status:
        stmt = stmt.where(TrendTopic.status == status)
    if region:
        stmt = stmt.where(TrendTopic.region == region)
    if source:
        stmt = stmt.where(TrendTopic.source == source)
    if category:
        stmt = stmt.where(TrendTopic.category == category)
    rows = session.scalars(stmt).all()
    return [TrendTopicOut.model_validate(t) for t in rows]


@router.post(
    "/trends/discover",
    response_model=DiscoverTrendsResponse,
    dependencies=[Depends(require_api_key)],
)
def discover_trends(
    payload: DiscoverTrendsRequest | None = None,
    session: Session = Depends(get_session),
) -> DiscoverTrendsResponse:
    req = payload or DiscoverTrendsRequest()
    res = discover_and_store_trends(
        session,
        regions=tuple(req.regions or ["VN"]),
        include_rss=req.include_rss,
        custom_feeds=req.custom_feeds or None,
        limit_per_source=req.limit_per_source,
    )
    added_ids = [t["id"] for t in res.get("topics", []) if "id" in t]
    rows: list[TrendTopic] = []
    if added_ids:
        rows = session.scalars(
            select(TrendTopic).where(TrendTopic.id.in_(added_ids)).order_by(TrendTopic.id.desc())
        ).all()
    return DiscoverTrendsResponse(
        added=res["added"],
        total_fetched=res["total_fetched"],
        topics=[TrendTopicOut.model_validate(t) for t in rows],
    )


@router.post(
    "/trends/{trend_id}/produce",
    response_model=ProjectOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def produce_trend_video(
    trend_id: int,
    payload: ProduceTrendRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    topic = session.get(TrendTopic, trend_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề xu hướng")

    req = payload or ProduceTrendRequest()
    if req.aspect_ratio not in _VALID_ASPECTS:
        raise HTTPException(status_code=422, detail=f"Khung hình không hợp lệ: {req.aspect_ratio}")
    if req.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {req.approval_mode}"
        )

    channel = _resolve_channel(session, req.channel_id)
    project = ProductionProject(
        channel_id=channel.id,
        title=topic.title[:200],
        content_type="trend_video",
        source_mode="trend",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=req.language,
        aspect_ratio=req.aspect_ratio,
        approval_mode=req.approval_mode,
        voice_enabled=True if req.voice_enabled is None else req.voice_enabled,
        brief_json={
            "topic_id": topic.id,
            "topic_title": topic.title,
            "topic_summary": topic.summary,
            "topic_url": topic.url,
            "duration_s": req.duration_s,
        },
        input_assets=[],
    )
    session.add(project)
    session.flush()
    topic.project_id = project.id
    topic.status = TrendStatus.PRODUCED.value
    session.commit()
    session.refresh(project)

    if req.auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.post(
    "/trends/{trend_id}/dismiss",
    response_model=TrendTopicOut,
    dependencies=[Depends(require_api_key)],
)
def dismiss_trend(trend_id: int, session: Session = Depends(get_session)) -> TrendTopicOut:
    topic = session.get(TrendTopic, trend_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề xu hướng")
    topic.status = TrendStatus.DISMISSED.value
    session.commit()
    session.refresh(topic)
    return TrendTopicOut.model_validate(topic)


@router.get("/product-queue", response_model=list[ProductQueueItemOut])
def list_product_queue(
    status: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[ProductQueueItemOut]:
    stmt = select(ProductQueueItem).order_by(
        ProductQueueItem.priority.desc(), ProductQueueItem.id.asc()
    )
    if status:
        stmt = stmt.where(ProductQueueItem.status == status)
    rows = session.scalars(stmt).all()
    return [_to_queue_out(item, session) for item in rows]


@router.post(
    "/product-queue",
    response_model=ProductQueueItemOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
async def add_product_queue_item(
    channel_id: Annotated[int | None, Form()] = None,
    product_name: Annotated[str, Form()] = "",
    price: Annotated[str, Form()] = "",
    highlights: Annotated[str, Form()] = "",
    product_url: Annotated[str, Form()] = "",
    priority: Annotated[int, Form()] = 0,
    files: Annotated[list[UploadFile] | None, File()] = None,
    session: Session = Depends(get_session),
) -> ProductQueueItemOut:
    cleaned_name = product_name.strip()
    if not cleaned_name:
        raise HTTPException(status_code=422, detail="Cần nhập tên sản phẩm")

    upload_list = [f for f in (files or []) if f.filename]
    if len(upload_list) > 10:
        raise HTTPException(status_code=422, detail="Tối đa 10 ảnh cho mỗi sản phẩm")
    for up in upload_list:
        ext = Path(up.filename or "").suffix.lower()
        if ext not in _ALLOWED_IMAGE_EXTS:
            raise HTTPException(
                status_code=422, detail=f"Định dạng ảnh không hỗ trợ: {up.filename}"
            )

    channel = _resolve_channel(session, channel_id)
    item = ProductQueueItem(
        channel_id=channel.id,
        product_name=cleaned_name[:200],
        price=price.strip()[:80],
        highlights=highlights.strip(),
        product_url=product_url.strip()[:500],
        image_paths=[],
        priority=priority,
        status=QueueItemStatus.QUEUED.value,
    )
    session.add(item)
    session.flush()

    if upload_list:
        settings = get_settings()
        max_bytes = settings.max_upload_mb * 1024 * 1024
        base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
        queue_dir = base_assets / "queue" / str(item.id)
        queue_dir.mkdir(parents=True, exist_ok=True)
        saved_paths: list[str] = []
        try:
            for idx, up in enumerate(upload_list):
                ext = Path(up.filename or "image.jpg").suffix.lower() or ".jpg"
                dest = queue_dir / f"item_{idx}_{uuid.uuid4().hex[:6]}{ext}"
                total_bytes = 0
                with dest.open("wb") as fp:
                    while chunk := await up.read(1024 * 1024):
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise HTTPException(
                                status_code=413,
                                detail=f"File vượt quá giới hạn {settings.max_upload_mb} MB",
                            )
                        fp.write(chunk)
                saved_paths.append(str(dest))
        except HTTPException:
            shutil.rmtree(queue_dir, ignore_errors=True)
            session.rollback()
            raise
        item.image_paths = saved_paths

    session.commit()
    session.refresh(item)
    return _to_queue_out(item, session)


@router.delete("/product-queue/{item_id}", status_code=204, dependencies=[Depends(require_api_key)])
def delete_product_queue_item(item_id: int, session: Session = Depends(get_session)) -> None:
    item = session.get(ProductQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm trong hàng đợi")

    settings = get_settings()
    base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    queue_dir = base_assets / "queue" / str(item.id)
    if queue_dir.exists():
        shutil.rmtree(queue_dir, ignore_errors=True)

    session.delete(item)
    session.commit()


class Autopilot12hToggleRequest(BaseModel):
    enabled: bool


@router.get("/autopilot-12h")
def get_autopilot_12h_status() -> dict[str, Any]:
    from app.services.autopilot_12h import get_status
    from app.services.scheduler import get_scheduler

    status = get_status()
    sched = get_scheduler()
    next_run_at: str | None = None
    if sched is not None:
        job = sched.get_job("system_autopilot_12h_asmr")
        if job and job.next_run_time:
            next_run_at = job.next_run_time.isoformat()
    status["next_run_at"] = next_run_at
    return status


@router.patch("/autopilot-12h", dependencies=[Depends(require_api_key)])
def toggle_autopilot_12h(payload: Autopilot12hToggleRequest) -> dict[str, Any]:
    from app.services.autopilot_12h import set_enabled

    return set_enabled(payload.enabled)


@router.post("/autopilot-12h/run-now", dependencies=[Depends(require_api_key)])
def trigger_autopilot_12h_now() -> dict[str, Any]:
    from app.services.autopilot_12h import run_asmr_batch

    t = threading.Thread(target=run_asmr_batch, kwargs={"force": True}, daemon=True)
    t.start()
    return {"started": True, "message": "Đã kích hoạt chạy 1 đợt ASMR (US + JP) ở nền"}
