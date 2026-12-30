"""FIX-5: Verify approve_project and publish_project_output_idempotent check real file SHA-256."""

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
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)


def _seed_project_with_file(
    session: Session, tmp_path: Path, *, filename: str = "fix5.mp4"
) -> tuple[Channel, ProductionProject, Output, Path, str]:
    video_file = tmp_path / filename
    payload = b"fix5-original-video-bytes"
    video_file.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    ch = Channel(
        name="FIX-5 Ch",
        slug=f"fix5-{abs(hash(filename)) % 10000}",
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
        title="FIX-5 File Integrity",
        status=ProjectStatus.AWAITING_REVIEW.value,
        output_id=out.id,
        social_package={
            "youtube": {"title": "FIX-5 File Integrity", "caption": "Caption", "hashtags": []}
        },
    )
    session.add(proj)
    session.commit()
    session.refresh(ch)
    session.refresh(out)
    session.refresh(proj)
    return ch, proj, out, video_file, sha


def test_overwrite_file_after_approve_blocks_publish_422(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, out, video_file, orig_sha = _seed_project_with_file(
        session, tmp_path, filename="fix5_overwrite.mp4"
    )
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix5-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix5-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Duyệt file gốc"},
        )
        assert app_resp.status_code == 200, app_resp.text

        # Overwrite file on disk after human approval
        video_file.write_bytes(b"tampered-video-bytes-after-approve")

        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text

        session.refresh(out)
        assert out.content_sha256 == orig_sha
    app.dependency_overrides.clear()


def test_missing_file_blocks_approve_and_publish_422(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, _out, video_file, _orig_sha = _seed_project_with_file(
        session, tmp_path, filename="fix5_missing.mp4"
    )
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix5-token")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix5-token"}) as client:
        # Delete file before approve -> 422
        video_file.unlink()
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "File đã bị xóa"},
        )
        assert app_resp.status_code == 422, app_resp.text

        # Recreate file, approve, then delete file before publish -> 422
        video_file.write_bytes(b"fix5-original-video-bytes")
        app_ok = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "File tồn tại lúc duyệt"},
        )
        assert app_ok.status_code == 200, app_ok.text

        video_file.unlink()
        pub_resp = client.post(f"/api/youtube/publish/{proj.id}", json={"dry_run": True})
        assert pub_resp.status_code == 422, pub_resp.text
    app.dependency_overrides.clear()


def test_tampered_file_before_approve_blocks_422(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ch, proj, out, video_file, orig_sha = _seed_project_with_file(
        session, tmp_path, filename="fix5_tamper_before.mp4"
    )
    monkeypatch.setattr(get_settings(), "api_auth_token", "fix5-token")

    video_file.write_bytes(b"tampered-before-approve")
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, headers={"X-API-Key": "fix5-token"}) as client:
        app_resp = client.post(
            f"/api/projects/{proj.id}/approve",
            json={"reason": "Cố duyệt file bị sửa"},
        )
        assert app_resp.status_code == 422, app_resp.text
        session.refresh(out)
        assert out.content_sha256 == orig_sha
    app.dependency_overrides.clear()
