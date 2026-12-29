"""Tests for Weekly Google Flow Series Prompt Studio service & API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import flow_studio as flow_studio_routes
from app.core.config import get_settings
from app.services import flow_prompt_studio, flow_topic_brain


def _build_test_client() -> TestClient:
    test_app = FastAPI()
    test_app.include_router(flow_studio_routes.router, prefix="/api")
    return TestClient(test_app)


@pytest.fixture
def isolated_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    store_file = tmp_path / "flow_series_packs.json"
    config_file = tmp_path / "flow_studio_config.json"
    monkeypatch.setattr(flow_prompt_studio, "_default_store_path", lambda: store_file)
    monkeypatch.setattr(flow_prompt_studio, "_default_config_path", lambda: config_file)
    monkeypatch.setattr(
        flow_topic_brain,
        "_collect_used_titles",
        lambda extra=None: list(extra or []),
    )
    return store_file


def test_default_seeding_creates_us_and_jp_packs(isolated_store: Path) -> None:
    client = _build_test_client()
    res = client.get("/api/flow-studio/series")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    regions = {item["market_region"] for item in body["items"]}
    assert regions == {"US", "JP"}
    for item in body["items"]:
        assert item["contains_synthetic_media"] is True
        assert item["character_anchor"]["immutable_descriptor"]
        assert 2 <= len(item["location_anchors"]) <= 3
        assert len(item["usage_guide"]) == 6
        assert len(item["scenes"]) >= 5
    assert isolated_store.exists()


def test_continuity_rules_short_and_hybrid(isolated_store: Path) -> None:
    short_pack = flow_prompt_studio.generate_weekly_series_pack(
        market_region="US",
        format_mode="short_3d",
        use_ai=False,
    )
    assert short_pack.aspect_ratio == "9:16"
    assert short_pack.scenes[0].flow_action_type == "veo_i2v"
    assert any("Character Anchor" in r for r in short_pack.scenes[0].required_refs)
    assert any(sc.flow_action_type == "veo_extend_chain" for sc in short_pack.scenes[1:])
    assert any(
        "Last Frame" in r
        for sc in short_pack.scenes[1:]
        if sc.flow_action_type == "veo_extend_chain"
        for r in sc.required_refs
    )
    char_desc = short_pack.character_anchor.immutable_descriptor
    for sc in short_pack.scenes:
        assert char_desc in sc.flow_video_prompt

    hybrid_pack = flow_prompt_studio.generate_weekly_series_pack(
        market_region="JP",
        format_mode="hybrid_longform",
        use_ai=False,
    )
    assert hybrid_pack.aspect_ratio == "16:9"
    assert hybrid_pack.language == "ja"
    cutaways = [sc for sc in hybrid_pack.scenes if sc.flow_action_type == "local_sim_cutaway"]
    assert len(cutaways) >= 2
    assert all(sc.credit_cost == 0 for sc in cutaways)


def test_anti_repetition_rotates_series_slugs(isolated_store: Path) -> None:
    p1 = flow_prompt_studio.generate_weekly_series_pack(market_region="US", use_ai=False)
    p2 = flow_prompt_studio.generate_weekly_series_pack(market_region="US", use_ai=False)
    assert p1.series_slug != p2.series_slug
    p3 = flow_prompt_studio.generate_weekly_series_pack(market_region="US", use_ai=False)
    assert p3.episode_number == 2


def test_scene_progress_persistence_and_delete(isolated_store: Path) -> None:
    client = _build_test_client()
    list_res = client.get("/api/flow-studio/series")
    first_pack = list_res.json()["items"][0]
    pack_id = first_pack["id"]
    first_scene_cost = first_pack["scenes"][0]["credit_cost"]

    patch_res = client.patch(
        f"/api/flow-studio/series/{pack_id}/scenes/1",
        json={"completed": True},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["scenes"][0]["completed"] is True

    after_list = client.get("/api/flow-studio/series").json()
    assert after_list["budget"]["completed_credits_this_week"] == first_scene_cost

    del_res = client.delete(f"/api/flow-studio/series/{pack_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    not_found = client.get(f"/api/flow-studio/series/{pack_id}")
    assert not_found.status_code == 404


def test_mutating_endpoints_require_api_key(
    isolated_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "secret-flow-key")
    client = _build_test_client()

    unauth_post = client.post(
        "/api/flow-studio/series/generate",
        json={"market_region": "US", "format_mode": "short_3d", "use_ai": False},
    )
    assert unauth_post.status_code == 401

    auth_post = client.post(
        "/api/flow-studio/series/generate",
        headers={"X-API-Key": "secret-flow-key"},
        json={"market_region": "US", "format_mode": "short_3d", "use_ai": False},
    )
    assert auth_post.status_code == 201
    created_id = auth_post.json()["id"]

    unauth_patch = client.patch(
        f"/api/flow-studio/series/{created_id}/scenes/1",
        json={"completed": True},
    )
    assert unauth_patch.status_code == 401

    unauth_del = client.delete(f"/api/flow-studio/series/{created_id}")
    assert unauth_del.status_code == 401


def test_topic_discovery_returns_diverse_scored_candidates(isolated_store: Path) -> None:
    us_topics = flow_topic_brain.discover_flow_topics(
        market_region="US",
        limit=8,
        use_ai=False,
    )
    assert len(us_topics) >= 6
    archetypes = {t.archetype for t in us_topics}
    assert len(archetypes) >= 4
    for topic in us_topics:
        assert 80 <= topic.brand_safety_score <= 100
        assert 0 <= topic.overall_score <= 100
        assert topic.why_it_works
        assert topic.sequel_hook

    first_title = us_topics[0].title
    filtered = flow_topic_brain.discover_flow_topics(
        market_region="US",
        limit=8,
        use_ai=False,
        used_titles=[first_title],
    )
    assert all(t.title != first_title for t in filtered)


def test_generate_series_from_discovered_topic(isolated_store: Path) -> None:
    client = _build_test_client()
    disc_res = client.post(
        "/api/flow-studio/topics/discover",
        json={"market_region": "JP", "format_mode": "short_3d", "limit": 4, "use_ai": False},
    )
    assert disc_res.status_code == 200
    body = disc_res.json()
    assert len(body["archetypes"]) == 6
    candidate = body["candidates"][0]

    gen_res = client.post(
        "/api/flow-studio/series/generate",
        json={
            "market_region": "JP",
            "format_mode": "short_3d",
            "schedule_slot": "adhoc",
            "topic_candidate": candidate,
        },
    )
    assert gen_res.status_code == 201
    pack = gen_res.json()
    assert pack["title"] == candidate["title"]
    assert pack["archetype"] == candidate["archetype"]
    assert pack["credit_estimate"] == 50
    assert len(pack["location_anchors"]) == 2
    assert pack["character_anchor"]["immutable_descriptor"]


def test_daily_50cr_autoprep_idempotency_and_rotation(isolated_store: Path) -> None:
    client = _build_test_client()
    first = client.post("/api/flow-studio/autoprep/run-today", json={"force": False})
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["created"] is True
    assert first_body["pack"]["schedule_slot"] == "daily_50cr"
    assert first_body["pack"]["credit_estimate"] == 50
    first_region = first_body["pack"]["market_region"]

    second = client.post("/api/flow-studio/autoprep/run-today", json={"force": False})
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["reason"] == "already_prepared_today"

    forced = client.post("/api/flow-studio/autoprep/run-today", json={"force": True})
    assert forced.status_code == 200
    assert forced.json()["created"] is True
    assert forced.json()["pack"]["market_region"] != first_region


def test_autoprep_config_patch_and_auth(
    isolated_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_auth_token", "secret-flow-key")
    client = _build_test_client()

    unauth = client.patch("/api/flow-studio/autoprep", json={"daily_prep_hour": 7})
    assert unauth.status_code == 401

    ok = client.patch(
        "/api/flow-studio/autoprep",
        headers={"X-API-Key": "secret-flow-key"},
        json={
            "daily_prep_hour": 7,
            "daily_prep_minute": 45,
            "channel_rotation": "JP",
            "daily_autoprep_enabled": False,
        },
    )
    assert ok.status_code == 200
    cfg = ok.json()
    assert cfg["daily_prep_hour"] == 7
    assert cfg["daily_prep_minute"] == 45
    assert cfg["channel_rotation"] == "JP"
    assert cfg["daily_autoprep_enabled"] is False


def test_budget_tracks_daily_50cr_and_monthly_longform_separately(isolated_store: Path) -> None:
    client = _build_test_client()
    client.post("/api/flow-studio/autoprep/run-today", json={"force": False})
    client.post(
        "/api/flow-studio/series/generate",
        json={
            "market_region": "US",
            "format_mode": "hybrid_longform",
            "schedule_slot": "weekend_longform",
        },
    )
    res = client.get("/api/flow-studio/autoprep")
    assert res.status_code == 200
    budget = res.json()["budget"]
    assert budget["today_daily_planned_credits"] == 50
    assert budget["month_longform_planned_credits"] >= 80
    assert budget["month_longform_packs_count"] >= 1
