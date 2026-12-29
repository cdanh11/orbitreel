"""Phase 6.6 tests: Adaptive Story Arc, Pacing Brain, Chapter Rail Collapse & 600s API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.animation_crew import plan_story_pacing


def test_plan_story_pacing_adapts_to_category_and_aspect() -> None:
    sci_16_9 = plan_story_pacing(
        title="Tại sao cơ học lượng tử lại kỳ lạ?",
        category="science",
        aspect_ratio="16:9",
        duration_mode="auto",
    )
    assert sci_16_9.target_duration_s == 180
    assert sci_16_9.depth_tier == "deep_dive"
    assert sci_16_9.min_beats >= 12
    assert sci_16_9.target_facts >= 10

    culture_9_16 = plan_story_pacing(
        title="Món ăn đường phố Hội An",
        category="culture",
        aspect_ratio="9:16",
        duration_mode="auto",
    )
    assert culture_9_16.target_duration_s == 75
    assert culture_9_16.depth_tier == "standard"

    doc_300 = plan_story_pacing(
        title="Lịch sử Trái Đất",
        category="history",
        aspect_ratio="16:9",
        requested_duration_s=300,
        duration_mode="custom",
    )
    assert doc_300.target_duration_s == 300
    assert doc_300.depth_tier == "documentary"
    assert doc_300.min_beats >= 24


def test_storybook_api_accepts_long_duration_and_auto_mode(client: TestClient) -> None:
    resp = client.post(
        "/api/storybook",
        json={
            "title": "Cơ chế lỗ đen vũ trụ hoạt động ra sao?",
            "premise": "Giải thích chân trời sự kiện và bức xạ Hawking.",
            "category": "science",
            "language": "vi",
            "aspect_ratio": "16:9",
            "duration_s": 300,
            "duration_mode": "auto",
            "engine_style": "sketchbook_2d",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["duration_s"] == 300
    assert data["notes_json"]["duration_mode"] == "auto"
