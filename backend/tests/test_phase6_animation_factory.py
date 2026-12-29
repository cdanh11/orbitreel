"""Tests for Phase 6 Automated Animation Factory: Storybook, Crew, Chibi HTML, Automation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import get_settings
from app.models import AutomationKind, ProductionProject, StorybookEntry, StoryStatus
from app.render import neo_brutalist_chibi
from app.services import animation_crew, storybook, studio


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


def test_animation_crew_gatekeeper_revision_loop_and_hard_block(
    tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "out_dir", tmp_path / "out")
    monkeypatch.setattr(settings, "cache_dir", tmp_path / "cache")

    script_calls: list[str] = []
    verdict_round = {"n": 0}
    rendered_calls: list[dict] = []

    def _fake_generate_structured(prompt: str, response_model, **kwargs):
        if response_model is animation_crew.ResearchDossier:
            return animation_crew.ResearchDossier(
                facts=["Trường Lũy dài 127 km qua Quảng Ngãi và Quảng Nam."],
                key_numbers=["127 km"],
                twist="Xây dựng nối dài qua nhiều triều đại.",
                takeaway="Công trình phòng thủ độc đáo.",
            )
        if response_model is animation_crew.AnimatedScriptDraft:
            script_calls.append(prompt)
            return animation_crew.AnimatedScriptDraft(
                title="Bí ẩn Trường Lũy 127 km",
                narration="Trường Lũy dài 127 km là hệ thống thành lũy đá đất cổ.",
                beats=[
                    animation_crew.DraftBeat(
                        layout="hook_stat_card",
                        narration="Trường Lũy dài 127 km.",
                        headline="127 km Bí Ẩn",
                    ),
                    animation_crew.DraftBeat(
                        layout="gatekeeper_stamp",
                        narration="Là hệ thống thành lũy đá đất cổ.",
                        headline="Kiểm chứng",
                        stamp_text="ĐÃ KIỂM CHỨNG",
                    ),
                    animation_crew.DraftBeat(
                        layout="cta_outro",
                        narration="Theo dõi ngay!",
                        headline="Theo dõi",
                    ),
                ],
                topic_tag="Trường Lũy 127 km",
            )
        if response_model is animation_crew.GatekeeperVerdict:
            verdict_round["n"] += 1
            if verdict_round["n"] == 1:
                return animation_crew.GatekeeperVerdict(
                    hook_score=7.0,
                    fact_accuracy_score=6.5,
                    pacing_score=7.5,
                    clarity_score=7.5,
                    retention_score=7.5,
                    overall_score=7.2,
                    factual_errors=["Sai số km"],
                    revision_instructions="Sửa lại số km chính xác thành 127 km.",
                )
            return animation_crew.GatekeeperVerdict(
                hook_score=8.8,
                fact_accuracy_score=9.0,
                pacing_score=8.6,
                clarity_score=8.7,
                retention_score=8.5,
                overall_score=8.7,
                factual_errors=[],
            )
        raise AssertionError(f"Unexpected model: {response_model}")

    monkeypatch.setattr(animation_crew.gemini, "generate_structured", _fake_generate_structured)

    def _fake_render(**kwargs):
        rendered_calls.append(kwargs)
        mp4 = Path(kwargs["out_dir"]) / "chibi.mp4"
        jpg = Path(kwargs["out_dir"]) / "chibi.jpg"
        html = Path(kwargs["work_dir"]) / "index.html"
        mp4.parent.mkdir(parents=True, exist_ok=True)
        html.parent.mkdir(parents=True, exist_ok=True)
        mp4.write_bytes(b"mp4")
        jpg.write_bytes(b"jpg")
        html.write_text("<html/>", encoding="utf-8")
        return neo_brutalist_chibi.NeoBrutalistRenderResult(
            output_path=mp4,
            thumbnail_path=jpg,
            srt_path=None,
            html_path=html,
            width=1080,
            height=1920,
            duration_s=30.0,
            readcheck_passed=True,
        )

    monkeypatch.setattr(neo_brutalist_chibi, "render_neo_brutalist_chibi", _fake_render)

    result = animation_crew.run_animation_crew(
        title="Bí ẩn Trường Lũy 127 km",
        premise="Trường Lũy dài 127 km",
        language="vi",
        aspect_ratio="9:16",
        duration_s=30,
        engine_style="neo_brutalist_chibi",
        project_id=77,
    )

    assert len(script_calls) == 2
    assert "Sai số km" in script_calls[1]
    assert len(result.gatekeeper_history) == 2
    assert result.gatekeeper_history[0]["stamp"] == "TRẢ VỀ"
    assert result.gatekeeper_history[0]["score"] == 7.2
    assert result.gatekeeper_history[1]["stamp"] == "ĐẠT"
    assert result.gatekeeper_history[1]["score"] == 8.7
    assert result.final_score == 8.7
    assert len(rendered_calls) == 1

    # Hard-block: if Gatekeeper rejects all 4 rounds (1 + MAX_REVISIONS), raise CrewError
    rendered_calls.clear()

    def _always_reject(prompt: str, response_model, **kwargs):
        if response_model is animation_crew.GatekeeperVerdict:
            return animation_crew.GatekeeperVerdict(
                overall_score=6.4,
                factual_errors=["Thiếu nguồn kiểm chứng"],
                revision_instructions="Viết lại từ đầu.",
            )
        return _fake_generate_structured(prompt, response_model, **kwargs)

    monkeypatch.setattr(animation_crew.gemini, "generate_structured", _always_reject)
    with pytest.raises(animation_crew.CrewError) as exc_info:
        animation_crew.run_animation_crew(
            title="Chủ đề lỗi",
            premise="Test hard block",
            language="vi",
            duration_s=30,
            engine_style="neo_brutalist_chibi",
            project_id=78,
        )
    assert len(exc_info.value.gatekeeper_history) == animation_crew.MAX_REVISIONS + 1
    assert all(item["stamp"] == "TRẢ VỀ" for item in exc_info.value.gatekeeper_history)
    assert rendered_calls == []


def test_build_neo_brutalist_chibi_html_contains_all_layouts_and_no_random() -> None:
    layouts = [
        ("hook_stat_card", "excited"),
        ("story_fact_cards", "thinking"),
        ("comparison_split", "pointing"),
        ("map_journey", "surprised"),
        ("gatekeeper_stamp", "stamp"),
        ("cta_outro", "proud"),
    ]
    beats = [
        neo_brutalist_chibi.ChibiBeat(
            beat_index=idx,
            start_s=idx * 5.0,
            end_s=(idx + 1) * 5.0,
            layout=layout,  # type: ignore[arg-type]
            headline=f"Nhịp {idx + 1}: Sự thật Quảng Ngãi",
            highlight_pill="ĐẶC SẢN",
            pill_color="yellow",
            bullet_cards=["Ý 1", "Ý 2"],
            stat_primary="100%",
            stat_secondary="Duy nhất",
            stamp_text="ĐẠT KIỂM CHỨNG",
            mascot_mood=mood,  # type: ignore[arg-type]
            sfx_cue="pop",
        )
        for idx, (layout, mood) in enumerate(layouts)
    ]

    html = neo_brutalist_chibi.build_neo_brutalist_chibi_html(
        beats=beats,
        captions=[{"start": 0.0, "end": 5.0, "text": "Vì sao con don chỉ có ở Quảng Ngãi?"}],
        duration_s=30.0,
        aspect_ratio="9:16",
        brand_label="ORBITREEL",
        topic_tag="Quảng Ngãi",
        narration="Vì sao con don chỉ có ở Quảng Ngãi?",
        language="vi",
    )

    assert "ExplainerStage" in html
    assert "Math.random" not in html
    assert "Date.now" not in html
    assert "drawMascot" in html or "chibi" in html.lower()
    for layout_name, _ in layouts:
        assert layout_name in html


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
