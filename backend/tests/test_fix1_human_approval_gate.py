"""FIX-1: Human approval gate with required reason and content_sha256 binding."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import (
    Channel,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)


def _seed_awaiting_project(
    session: Session,
    tmp_path: Path,
    *,
    filename: str = "fix1.mp4",
    content: bytes = b"fix1-video-bytes",
    is_fallback: bool = False,
    status: str = ProjectStatus.AWAITING_REVIEW.value,
) -> tuple[Channel, ProductionProject, Output, str]:
    video_file = tmp_path / filename
    video_file.write_bytes(content)
    sha = hashlib.sha256(content).hexdigest()

    ch = Channel(
        name="FIX-1 Ch",
        slug=f"fix1-{abs(hash(filename)) % 10000}",
        niche="tech",
        market_region="US",
        language="en",
        timezone="America/New_York",
    )
    session.add(ch)
    session.flush()

    out = Output(
        channel_id=ch.id,
        path=str(video_file),
        duration_s=15.0,
        status=OutputStatus.DRAFT.value,
        content_sha256=sha,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="FIX-1 Test Video",
        status=status,
        output_id=out.id,
        brief_json={"is_fallback": True} if is_fallback else {},
        social_package={
            "youtube": {"title": "FIX-1 Test Video", "caption": "Caption", "hashtags": ["tech"]}
        },
    )
    session.add(proj)
    session.commit()
    session.refresh(ch)
    session.refresh(out)
    session.refresh(proj)
    return ch, proj, out, sha


def test_approve_requires_non_empty_reason(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, _sha = _seed_awaiting_project(session, tmp_path)
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        r_empty = client.post(f"/api/projects/{proj.id}/approve")
        assert r_empty.status_code == 422, r_empty.text

        r_blank = client.post(f"/api/projects/{proj.id}/approve", json={"reason": "   "})
        assert r_blank.status_code == 422, r_blank.text
    app.dependency_overrides.clear()


def test_no_audit_blocks_publish(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, _sha = _seed_awaiting_project(
        session, tmp_path, status=ProjectStatus.APPROVED.value
    )
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert resp.status_code == 422, resp.text
    app.dependency_overrides.clear()


def test_human_approved_binds_sha256_and_allows_publish(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, sha = _seed_awaiting_project(session, tmp_path)
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Đã xem đủ 15s, số liệu khớp"},
        )
        assert app_resp.status_code == 200, app_resp.text

        audit = session.scalar(
            select(EditorialAudit)
            .where(EditorialAudit.project_id == proj.id)
            .order_by(EditorialAudit.id.desc())
            .limit(1)
        )
        assert audit is not None
        assert audit.decision == "human_approved"
        assert audit.reasoning == "Đã xem đủ 15s, số liệu khớp"
        assert audit.content_sha256 == sha

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 200, pub_resp.text
    app.dependency_overrides.clear()


def test_rerender_or_hash_change_invalidates_human_approval(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ch, proj, _out, _sha = _seed_awaiting_project(session, tmp_path)
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Duyệt bản gốc"},
        )
        assert app_resp.status_code == 200, app_resp.text

        # Simulate re-render producing a new Output with a different SHA-256
        new_file = tmp_path / "fix1_rerender.mp4"
        new_bytes = b"fix1-rerendered-different-bytes"
        new_file.write_bytes(new_bytes)
        new_out = Output(
            channel_id=ch.id,
            path=str(new_file),
            duration_s=15.0,
            status=OutputStatus.PICKED.value,
            content_sha256=hashlib.sha256(new_bytes).hexdigest(),
        )
        session.add(new_out)
        session.flush()
        proj.output_id = new_out.id
        session.commit()

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text
    app.dependency_overrides.clear()


def test_script_edit_invalidates_human_approval(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, _sha = _seed_awaiting_project(session, tmp_path)
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Duyệt trước khi sửa"},
        )
        assert app_resp.status_code == 200, app_resp.text

        patch_resp = client.patch(
            f"/api/projects/{proj.id}/script",
            json={"title": "Edited After Human Approve"},
        )
        assert patch_resp.status_code == 200, patch_resp.text

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text
    app.dependency_overrides.clear()


def test_is_fallback_cannot_be_opened_even_by_human_approve(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, sha = _seed_awaiting_project(session, tmp_path, is_fallback=True)
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix1-token")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix1-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Cố duyệt fallback"},
        )
        assert app_resp.status_code == 422, app_resp.text

        # Even if DB is mutated directly to approved + human_approved audit, publish MUST still fail
        proj.status = ProjectStatus.APPROVED.value
        session.add(
            EditorialAudit(
                project_id=proj.id,
                stage="human_review",
                topic_score=0,
                rpm_score=0,
                safety_score=0,
                policy_flags=[],
                decision="human_approved",
                reasoning="Direct DB bypass attempt",
                content_sha256=sha,
            )
        )
        session.commit()

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text
    app.dependency_overrides.clear()
