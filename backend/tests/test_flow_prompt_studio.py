"""Tests for Weekly Google Flow Series Prompt Studio service & API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import flow_studio as flow_studio_routes
from app.core.config import get_settings
from app.services import flow_prompt_studio


def _build_test_client() -> TestClient:
    test_app = FastAPI()
    test_app.include_router(flow_studio_routes.router, prefix="/api")
    return TestClient(test_app)


@pytest.fixture
def isolated_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    store_file = tmp_path / "flow_series_packs.json"
    monkeypatch.setattr(flow_prompt_studio, "_default_store_path", lambda: store_file)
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
