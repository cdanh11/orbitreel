"""Tests for Phase 6 Automated Animation Factory: Storybook, Crew, Chibi HTML, Automation."""

from __future__ import annotations

from app.models import AutomationKind, ProductionProject, StorybookEntry, StoryStatus
from app.services import storybook, studio


def test_storybook_crud_seed_and_start(client, session, create_channel, monkeypatch) -> None:
    ch = create_channel(name="Storybook VN", language="vi", market_region="VN")

    # Initial GET triggers ensure_starter_stories (idempotent)
    r_list = client.get("/api/storybook")
    assert r_list.status_code == 200
    items = r_list.json()
    assert len(items) == len(storybook.STARTER_STORIES)
    assert storybook.ensure_starter_stories(session) == 0

    # Create
    r_create = client.post(
        "/api/storybook",
        json={
            "title": "Vì sao lá cây mùa thu chuyển màu vàng?",
            "premise": "Diệp lục phân hủy vào mùa thu để lộ sắc tố carotenoid.",
            "category": "science",
            "language": "vi",
            "aspect_ratio": "9:16",
            "duration_s": 40,
            "engine_style": "neo_brutalist_chibi",
            "brand_label": "ORBITREEL",
            "channel_id": ch["id"],
            "priority": 99,
        },
    )
    assert r_create.status_code == 201, r_create.text
    created = r_create.json()
    sid = created["id"]
    assert created["status"] == "queued"

    # Patch
    r_patch = client.patch(f"/api/storybook/{sid}", json={"priority": 120})
    assert r_patch.status_code == 200
    assert r_patch.json()["priority"] == 120

    # Start -> creates animation_story ProductionProject and links it
    enq: list[int] = []
    monkeypatch.setattr("app.api.routes.storybook.enqueue_project", lambda pid: enq.append(pid))
    r_start = client.post(f"/api/storybook/{sid}/start", json={"channel_id": ch["id"]})
    assert r_start.status_code == 201, r_start.text
    payload = r_start.json()
    assert payload["story"]["status"] == "in_progress"
    assert payload["project"]["content_type"] == "animation_story"
    assert payload["story"]["project_id"] == payload["project"]["id"]
    assert enq == [payload["project"]["id"]]

    # Delete
    r_del = client.delete(f"/api/storybook/{sid}")
    assert r_del.status_code == 204
    assert session.get(StorybookEntry, sid) is None


def test_storybook_factory_automation_rule_queues_animation_story(
    client, session, create_channel, monkeypatch
) -> None:
    ch = create_channel(name="Factory Auto", language="vi", market_region="VN")
    entry = StorybookEntry(
        title="Vì sao nước biển mặn?",
        premise="Sông suối hòa tan muối khoáng đổ ra biển.",
        category="science",
        language="vi",
        aspect_ratio="9:16",
        duration_s=45,
        engine_style="neo_brutalist_chibi",
        channel_id=ch["id"],
        priority=500,
        status=StoryStatus.QUEUED.value,
    )
    session.add(entry)
    session.commit()
    entry_id = entry.id

    enq: list[int] = []
    monkeypatch.setattr("app.services.studio.enqueue_project", lambda pid: enq.append(pid))
    monkeypatch.setattr("app.api.routes.automation.sync_automation_rule", lambda _r: None)

    r_rule = client.post(
        "/api/automation/rules",
        json={
            "name": "Daily Storybook Factory",
            "channel_id": ch["id"],
            "kind": AutomationKind.STORYBOOK_FACTORY.value,
            "cron": "0 8 * * *",
            "aspect_ratio": "9:16",
            "language": "vi",
            "voice_enabled": True,
        },
    )
    assert r_rule.status_code == 201, r_rule.text
    rule_id = r_rule.json()["id"]

    res = studio.run_automation_rule(rule_id, session_factory=lambda: session)
    assert res["status"] == "success"
    assert res["created_count"] == 1
    proj_id = res["project_ids"][0]
    proj = session.get(ProductionProject, proj_id)
    assert proj is not None
    assert proj.content_type == "animation_story"
    assert proj.brief_json["story_id"] == entry_id
    updated_entry = session.get(StorybookEntry, entry_id)
    assert updated_entry is not None
    assert updated_entry.status == StoryStatus.IN_PROGRESS.value
    assert updated_entry.project_id == proj_id
    assert enq == [proj_id]
