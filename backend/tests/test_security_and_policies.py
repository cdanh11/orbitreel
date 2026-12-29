"""Security and policy enforcement tests (API key, OAuth CSRF, path traversal, publish gate)."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.core.security import issue_oauth_state, verify_oauth_state
from app.models import Output, ProductionProject, ProjectStatus
from app.publishers.social_adapters import (
    MetaFacebookPublisher,
    MetaInstagramPublisher,
    TikTokPublisher,
    XPublisher,
)
from app.services.content_packager import generate_multiplatform_package


def test_x_api_key_auth_enforced_on_write_routes(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "test-secret-key")
    payload = {"title": "Auth Check", "content_kind": "asmr"}

    # Missing header -> 401
    r1 = client.post("/api/distribution/package", json=payload)
    assert r1.status_code == 401

    # Wrong header -> 401
    r2 = client.post(
        "/api/distribution/package",
        json=payload,
        headers={"X-API-Key": "wrong-key"},
    )
    assert r2.status_code == 401

    # Valid header -> passes auth (200)
    r3 = client.post(
        "/api/distribution/package",
        json=payload,
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r3.status_code == 200


def test_oauth_csrf_state_validation_and_callback_rejection(client) -> None:
    issued = issue_oauth_state(42)
    assert verify_oauth_state(issued) == 42
    # One-time use: second verification fails
    assert verify_oauth_state(issued) is None
    assert verify_oauth_state("forged-state") is None

    resp = client.get("/api/youtube/oauth-callback", params={"code": "abc", "state": "forged"})
    assert resp.status_code == 422


@pytest.mark.parametrize(
    "bad_id",
    [
        "../etc/passwd",
        "..\\secret.json",
        "facebook_20261229T000000Z_abc/../../x",
        "arbitrary_id",
    ],
)
def test_distribution_mark_published_rejects_path_traversal(
    client, bad_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "social_publish_enabled", True)
    resp = client.post("/api/distribution/mark-published", json={"id": bad_id})
    assert resp.status_code == 422


def test_rejected_project_publish_returns_422(
    client, session, create_channel, tmp_path: Path
) -> None:
    ch = create_channel(name="Policy Ch", slug="policy-ch")
    mp4 = tmp_path / "rejected.mp4"
    mp4.write_bytes(b"mp4")
    out = Output(channel_id=ch["id"], path=str(mp4), status="draft")
    session.add(out)
    session.flush()

    proj = ProductionProject(
        channel_id=ch["id"],
        title="Blocked Topic",
        status=ProjectStatus.REJECTED.value,
        output_id=out.id,
    )
    session.add(proj)
    session.commit()
    session.refresh(proj)

    resp = client.post(f"/api/youtube/publish/{proj.id}", json={})
    assert resp.status_code == 422


def test_social_adapters_return_success_false_when_disabled_or_unauthed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    mp4 = tmp_path / "vid.mp4"
    mp4.write_bytes(b"video")
    out = SimpleNamespace(id=1, path=str(mp4), caption_text="Hello", hashtags=["#test"])

    adapters = [
        MetaFacebookPublisher(),
        MetaInstagramPublisher(),
        TikTokPublisher(),
        XPublisher(),
    ]

    # Disabled feature flag -> never fake True
    monkeypatch.setattr(settings, "social_publish_enabled", False)
    for adapter in adapters:
        res = adapter.publish(out, {"video_url": "https://cdn.example.com/v.mp4"}, dry_run=False)
        assert res.success is False

    # Enabled feature flag, but unconfigured auth -> still False
    monkeypatch.setattr(settings, "social_publish_enabled", True)
    monkeypatch.setattr(settings, "meta_access_token", "")
    monkeypatch.setattr(settings, "meta_page_id", "")
    monkeypatch.setattr(settings, "instagram_business_id", "")
    monkeypatch.setattr(settings, "tiktok_access_token", "")
    monkeypatch.setattr(settings, "x_bearer_token", "")
    for adapter in adapters:
        res = adapter.publish(out, {"video_url": "https://cdn.example.com/v.mp4"}, dry_run=False)
        assert res.success is False


def test_content_packager_has_no_filler_repetition(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.content_packager.collect_api_keys", lambda: [])

    for kind in ("asmr", "3d_film"):
        pkg = generate_multiplatform_package(
            title="Bioluminescent Tide Pools",
            content_kind=kind,
            script_or_summary="Waves glow softly under moonlight along basalt rocks.",
            language="en-US",
        )
        blog_body = pkg["facebook_blog"]["body"]
        paragraphs = [p.strip() for p in blog_body.split("\n\n") if p.strip()]
        assert len(paragraphs) == len(set(paragraphs))

        sentences = [
            s.strip().lower()
            for s in re.split(r"[.!?]+", blog_body)
            if len(s.strip()) > 10
        ]
        assert len(sentences) == len(set(sentences))
