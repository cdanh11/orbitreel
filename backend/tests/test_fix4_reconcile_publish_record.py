"""FIX-4: Human reconciliation endpoint for needs_reconcile/uploading PublishRecord."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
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
    PublishRecord,
)


def _seed_reconcile_case(
    session: Session, tmp_path: Path, *, status: str = "needs_reconcile"
) -> tuple[Channel, ProductionProject, Output, PublishRecord]:
    video_file = tmp_path / "fix4.mp4"
    payload = b"fix4-reconcile-bytes"
    video_file.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    ch = Channel(
        name="FIX-4 Ch",
        slug="fix4-ch",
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
        duration_s=18.0,
        status=OutputStatus.PICKED.value,
        content_sha256=sha,
    )
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch.id,
        title="FIX-4 Reconcile Video",
        status=ProjectStatus.APPROVED.value,
        output_id=out.id,
        social_package={"youtube": {"title": "FIX-4 Video", "caption": "Desc", "hashtags": []}},
        qa_report={"editorial_decision": "human_approved", "human_approved_sha256": sha},
    )
    session.add(proj)
    session.flush()
    session.add(
        EditorialAudit(
            project_id=proj.id,
            stage="human_review",
            decision="human_approved",
            reasoning="FIX-4 test",
            content_sha256=sha,
        )
    )
    rec = PublishRecord(
        project_id=proj.id,
        output_id=out.id,
        channel_id=ch.id,
        platform="youtube",
        title="FIX-4 Video",
        visibility="scheduled",
        status=status,
        error="Connection reset during upload",
        content_sha256=sha,
    )
    session.add(rec)
    session.commit()
    session.refresh(ch)
    session.refresh(out)
    session.refresh(proj)
    session.refresh(rec)
    return ch, proj, out, rec


def test_reconcile_attach_video_id_transitions_to_scheduled(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, rec = _seed_reconcile_case(session, tmp_path, status="needs_reconcile")
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix4-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix4-token"}) as client:
        resp = client.post(
            f"/api/youtube/publish-records/{rec.id}/reconcile",
            json={
                "action": "attach_video_id",
                "remote_video_id": "yt_real_999",
                "target_status": "scheduled",
                "reason": "Tìm thấy video trên YouTube Studio",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "scheduled"
        assert data["remote_video_id"] == "yt_real_999"
        assert data["remote_url"] == "https://www.youtube.com/watch?v=yt_real_999"

        # Subsequent publish attempt must still be blocked as duplicate (409)
        dup_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert dup_resp.status_code == 409, dup_resp.text
    app.dependency_overrides.clear()


def test_reconcile_confirm_not_uploaded_allows_republish(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, rec = _seed_reconcile_case(session, tmp_path, status="needs_reconcile")
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix4-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix4-token"}) as client:
        resp = client.post(
            f"/api/youtube/publish-records/{rec.id}/reconcile",
            json={
                "action": "confirm_not_uploaded",
                "reason": "Đã kiểm tra YouTube Studio, không có video",
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "failed"

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 200, pub_resp.text
        assert pub_resp.json()["status"] == "simulated"
    app.dependency_overrides.clear()


def test_reconcile_rejects_invalid_state_or_missing_video_id_or_unauth(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, _proj, _out, rec = _seed_reconcile_case(session, tmp_path, status="scheduled")
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix4-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as unauth_client:
        r_unauth = unauth_client.post(
            f"/api/youtube/publish-records/{rec.id}/reconcile",
            json={"action": "confirm_not_uploaded", "reason": "No auth"},
        )
        assert r_unauth.status_code == 401

    with TestClient(app, headers={"X-API-Key": "fix4-token"}) as client:
        r_bad_state = client.post(
            f"/api/youtube/publish-records/{rec.id}/reconcile",
            json={"action": "confirm_not_uploaded", "reason": "Already scheduled"},
        )
        assert r_bad_state.status_code == 422

        rec.status = "needs_reconcile"
        session.commit()
        r_missing_id = client.post(
            f"/api/youtube/publish-records/{rec.id}/reconcile",
            json={"action": "attach_video_id", "reason": "Missing ID"},
        )
        assert r_missing_id.status_code == 422
    app.dependency_overrides.clear()
