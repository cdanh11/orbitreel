"""Tests for Phase 3: System Alerts, 4-layer Research Brain, YPP 2027 Tracker, Reconcile & Disk Usage."""

from __future__ import annotations

from types import SimpleNamespace

from app.core.config import get_settings
from app.models import (
    Channel,
    ChannelMetricSnapshot,
    CreativeFingerprint,
    Output,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.services import alerts, research_brain


def _seed_channel(session, *, region: str = "JP", fleet_code: str = "B3") -> Channel:
    ch = Channel(
        name=f"OrbitReel {region}",
        slug=f"orbitreel-{region.lower()}",
        market_region=region,
        language="ja" if region == "JP" else "en",
        fleet_code=fleet_code,
        aspect_ratio="9:16",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def test_alerts_lifecycle_and_api(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret-key")
    # Ensure safe no-op when tokens are empty
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "")
    monkeypatch.setattr(get_settings(), "discord_webhook_url", "")

    a1 = alerts.raise_alert(
        session,
        severity="warning",
        category="disk",
        title="Disk usage high",
        detail="85% used",
        send_webhook=True,
    )
    assert a1.id is not None
    assert a1.resolved is False

    active = alerts.list_active_alerts(session)
    assert len(active) == 1
    assert active[0].id == a1.id

    resp = client.get("/api/alerts")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1

    # Resolve requires API key
    unauth = client.post(f"/api/alerts/{a1.id}/resolve")
    assert unauth.status_code == 401

    ok = client.post(
        f"/api/alerts/{a1.id}/resolve",
        headers={"X-API-Key": "secret-key"},
    )
    assert ok.status_code == 200
    assert ok.json()["resolved"] is True
    assert ok.json()["resolved_at"] is not None
    assert alerts.list_active_alerts(session) == []


def test_research_brain_4_layers_and_promote_api(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret-key")
    ch = _seed_channel(session, region="JP", fleet_code="B3")

    # Layer 1: reject < 2 sources
    bad_src = client.post(
        "/api/research/ideas",
        headers={"X-API-Key": "secret-key"},
        json={
            "channel_id": ch.id,
            "pillar": "probability_visual",
            "title": "Galton Board Normal Distribution",
            "hook_question": "Why do 1000 balls always form a bell curve?",
            "sources_json": [{"title": "Only 1 source", "url": "https://example.com/1"}],
            "simulation_spec_json": {"mode": "galton_board"},
        },
    )
    assert bad_src.status_code == 422

    # Layer 4: reject political / copyright / mismatch
    bad_safety = research_brain.evaluate_brand_safety(
        title="Nintendo Election Shock",
        script_text="Vote for Nintendo in parliament",
        contains_synthetic_media=True,
        simulation_spec={"mode": "galton_board"},
    )
    assert bad_safety["passed"] is False
    assert bad_safety["disclosure_required"] is True
    assert "political" in bad_safety["policy_flags"]
    assert "copyright_ip" in bad_safety["policy_flags"]

    # Layer 2: 5-beat contract check
    ok_beats, _ = research_brain.validate_five_beat_contract(
        {
            "question": "Can 1 ball reach 2048?",
            "guess_prompt": "Comment your guess before drop 3!",
            "simulation_spec": {"mode": "ball_multiply"},
            "result_summary": "Reached 2048 in 24s",
            "explanation": "Exponential 2x gates double per row",
        },
        market_region="JP",
    )
    assert ok_beats is True

    # Layer 3: Anti-repetition against CreativeFingerprint
    session.add(
        CreativeFingerprint(
            channel_id=ch.id,
            pillar="what_if_physics",
            mode="ring_escape",
            title="12 Rotating Rings Shatter Test",
            hook="Can the core ball break all 12 rings?",
        )
    )
    session.commit()
    dup = research_brain.check_similarity_against_recent(
        session,
        ch.id,
        title="12 Rotating Rings Shatter Test",
        hook="Can the core ball break all 12 rings?",
        mode="ring_escape",
    )
    assert dup["is_duplicate"] is True

    # Create valid grounded idea & promote to ProductionProject
    create_resp = client.post(
        "/api/research/ideas",
        headers={"X-API-Key": "secret-key"},
        json={
            "channel_id": ch.id,
            "pillar": "probability_visual",
            "title": "Galton Board 2048 Balls Bell Curve",
            "hook_question": "Where will 2048 falling balls land?",
            "hypothesis": "Binomial distribution converges to Gaussian.",
            "simulation_spec_json": {"mode": "galton_board", "balls": 2048},
            "sources_json": [
                {"title": "MIT OpenCourseWare Probability", "url": "https://ocw.mit.edu"},
                {"title": "3Blue1Brown Central Limit", "url": "https://3b1b.co"},
            ],
            "beats": {
                "question": "Where will 2048 falling balls land?",
                "guess_prompt": "Pick bin A, B, or C!",
                "simulation_spec": {"mode": "galton_board", "balls": 2048},
                "result_summary": "Central bins capture 68%.",
                "explanation": "Central Limit Theorem in action.",
            },
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    idea_id = create_resp.json()["id"]

    list_resp = client.get("/api/research/ideas")
    assert list_resp.status_code == 200
    assert list_resp.json()["channel_promise"] == research_brain.CHANNEL_PROMISE
    assert list_resp.json()["total"] == 1

    promote_resp = client.post(
        f"/api/research/ideas/{idea_id}/promote",
        headers={"X-API-Key": "secret-key"},
    )
    assert promote_resp.status_code == 201, promote_resp.text
    pdata = promote_resp.json()
    assert pdata["idea"]["status"] == "promoted"
    assert pdata["project"]["pillar"] == "probability_visual"
    assert session.get(ProductionProject, pdata["project"]["id"]) is not None


def test_live_tracker_ypp2027_reconcile_and_disk_routes(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_auth_token", "secret-key")
    ch = _seed_channel(session, region="JP", fleet_code="B3")
    session.add(
        ChannelMetricSnapshot(
            channel_id=ch.id,
            subscribers=250,
            total_views=12000,
            watch_hours_365d=120.5,
            shorts_views_90d=11500,
            source="youtube_api",
        )
    )
    proj = ProductionProject(
        channel_id=ch.id,
        title="Test Sim",
        status=ProjectStatus.APPROVED.value,
    )
    session.add(proj)
    session.flush()
    out = Output(
        channel_id=ch.id,
        path="out/test_sim.mp4",
        duration_s=30.0,
    )
    session.add(out)
    session.flush()
    session.add(
        PublishRecord(
            channel_id=ch.id,
            project_id=proj.id,
            output_id=out.id,
            platform="youtube",
            title="Test Sim",
            status="scheduled",
        )
    )
    alerts.raise_alert(session, "info", "sync", "Test alert", send_webhook=False)
    session.commit()

    # Mock YouTube credentials & Analytics API v2
    monkeypatch.setattr("app.api.routes.youtube._load_credentials", lambda _cid: object())

    class _FakeExec:
        def __init__(self, payload):
            self._payload = payload

        def execute(self):
            return self._payload

    class _FakeYT:
        def channels(self):
            return SimpleNamespace(
                list=lambda **_kw: _FakeExec(
                    {
                        "items": [
                            {
                                "snippet": {"customUrl": "@orbitreel_jp"},
                                "statistics": {
                                    "subscriberCount": "250",
                                    "viewCount": "12000",
                                    "videoCount": "5",
                                },
                                "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}},
                            }
                        ]
                    }
                )
            )

        def playlistItems(self):
            return SimpleNamespace(list=lambda **_kw: _FakeExec({"items": []}))

    class _FakeYTA:
        def reports(self):
            def _query(**kw):
                metrics = kw.get("metrics", "")
                if "averageViewDuration" in metrics:
                    return _FakeExec({"rows": [[24.5, 72.3]]})
                return _FakeExec({"rows": [["JP", 9000], ["US", 3000]]})

            return SimpleNamespace(query=_query)

    monkeypatch.setattr(
        "app.api.routes.youtube.build",
        lambda svc, _ver, credentials=None: _FakeYT() if svc == "youtube" else _FakeYTA(),
    )

    resp = client.get("/api/youtube/live-tracker?refresh=true")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data["channels"]) == 1
    ch_row = data["channels"][0]
    assert ch_row["average_view_duration_s"] == 24.5
    assert ch_row["average_view_percentage"] == 72.3
    assert ch_row["ypp_2027"]["watch_hours_target"] == 8000
    assert ch_row["ypp_2027"]["shorts_views_90d_target"] == 20000000
    assert ch_row["ypp_2027"]["decision_gate_6w"]["shorts_retention_target"] == 70
    assert data["pipeline_progress"]["done"] == 1
    assert data["pipeline_progress"]["total_outputs"] == 1
    assert data["pipeline_progress"]["total_publish_records"] == 1
    assert len(data["active_alerts"]) == 1
    assert "total_gb" in data["disk_usage"]

    # Reconcile endpoint (requires API key)
    monkeypatch.setattr(
        "app.api.routes.youtube.reconcile_channel_uploads",
        lambda c, _s, max_results=50: {
            "channel_id": c.id,
            "total_fetched": 2,
            "created": 1,
            "updated": 1,
        },
    )
    rec_resp = client.post(
        "/api/youtube/reconcile",
        headers={"X-API-Key": "secret-key"},
    )
    assert rec_resp.status_code == 200
    assert rec_resp.json()["total_created"] == 1
    assert rec_resp.json()["total_updated"] == 1

    # Outputs disk-usage & cleanup-disk
    du_resp = client.get("/api/outputs/disk-usage")
    assert du_resp.status_code == 200
    assert "disk_cap_gb" in du_resp.json()

    monkeypatch.setattr(
        "app.api.routes.outputs.cleanup_intermediate_media",
        lambda dry_run=False: {"dry_run": dry_run, "removed_files": 0, "freed_bytes": 0},
    )
    cl_unauth = client.post("/api/outputs/cleanup-disk")
    assert cl_unauth.status_code == 401
    cl_resp = client.post("/api/outputs/cleanup-disk", headers={"X-API-Key": "secret-key"})
    assert cl_resp.status_code == 200
    assert cl_resp.json()["dry_run"] is False
