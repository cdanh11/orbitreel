"""Phase 6.6 tests: Adaptive Story Arc, Pacing Brain, Chapter Rail Collapse & 600s API."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.render.sketchbook_2d import build_sketchbook_2d_html
from app.services.animation_crew import (
    AnimatedScriptDraft,
    DraftBeat,
    GatekeeperVerdict,
    ResearchDossier,
    plan_story_pacing,
    run_animation_crew,
)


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


def test_gatekeeper_rejects_shallow_arc_and_triggers_rewrite(tmp_path: Path) -> None:
    dossier = ResearchDossier(
        facts=[f"Fact {i}" for i in range(1, 9)],
        key_numbers=["12m", "66M years"],
        analogies=["Giống như đòn bẩy"],
        narrative_beats_outline=["Hook", "Setup", "Deep dive", "Twist", "Payoff"],
        twist="Surprise twist",
        takeaway="Key takeaway",
    )
    beats = [
        DraftBeat(
            act="hook" if i == 0 else ("payoff" if i == 11 else "deep_dive"),
            narration=f"Câu chuyện phần {i + 1} dẫn dắt mượt mà.",
            illustration_prompt=f"Hand-drawn pencil sketch scene {i + 1}, no text",
            caption_label=f"Phần {i + 1}",
        )
        for i in range(12)
    ]
    draft = AnimatedScriptDraft(
        title="Vì sao khủng long T-Rex có tay ngắn?",
        story_arc_summary="5 hồi từ bí ẩn hóa thạch đến kết luận tiến hóa.",
        narration=" ".join(b.narration for b in beats),
        beats=beats,
        topic_tag="T-Rex",
    )
    verdicts = iter(
        [
            GatekeeperVerdict(
                hook_score=7.5,
                fact_accuracy_score=9.0,
                story_arc_score=6.2,
                pacing_score=6.8,
                clarity_score=7.5,
                retention_score=7.0,
                overall_score=7.1,
                revision_instructions="Thiếu liên kết 5 hồi, cần dẫn dắt sâu hơn.",
            ),
            GatekeeperVerdict(
                hook_score=8.8,
                fact_accuracy_score=9.2,
                story_arc_score=8.9,
                pacing_score=8.7,
                clarity_score=8.8,
                retention_score=8.6,
                overall_score=8.8,
            ),
        ]
    )

    fake_mp4 = tmp_path / "out.mp4"
    fake_jpg = tmp_path / "out.jpg"
    fake_mp4.write_bytes(b"mp4")
    fake_jpg.write_bytes(b"jpg")

    with (
        patch("app.services.animation_crew._research", return_value=dossier),
        patch("app.services.animation_crew._write_script", return_value=draft) as mock_write,
        patch(
            "app.services.animation_crew._gatekeeper_review",
            side_effect=lambda **_: next(verdicts),
        ),
        patch("app.render.sketchbook_2d.render_sketchbook_2d") as mock_render,
    ):
        from app.render.sketchbook_2d import SketchbookRenderResult

        mock_render.return_value = SketchbookRenderResult(
            output_path=fake_mp4,
            thumbnail_path=fake_jpg,
            srt_path=None,
            html_path=tmp_path / "index.html",
            width=1080,
            height=1920,
            duration_s=115.0,
            voice_mean_db=-20.5,
            readcheck_passed=True,
            illustration_sources=["nano2"],
            flow_credits_used=0,
        )
        res = run_animation_crew(
            title="Vì sao khủng long T-Rex có tay ngắn?",
            category="science",
            language="vi",
            aspect_ratio="9:16",
            duration_s=120,
            duration_mode="auto",
            engine_style="sketchbook_2d",
        )

    assert mock_write.call_count == 2
    assert res.gatekeeper_history[0]["stamp"] == "TRẢ VỀ"
    assert res.gatekeeper_history[1]["stamp"] == "ĐẠT"
    assert res.final_score == 8.8
    assert res.pacing_plan["target_duration_s"] == 120
    assert res.story_arc_summary


def test_sketchbook_html_collapses_long_chapter_rail() -> None:
    scenes = [
        {
            "scene_index": i,
            "start_s": float(i * 10),
            "end_s": float((i + 1) * 10),
            "narration": f"Đoạn dẫn {i + 1}.",
            "caption_label": f"Cảnh {i + 1}",
            "callout_note": "",
            "camera_motion": "zoom_in",
            "sfx_cue": "marker",
        }
        for i in range(14)
    ]
    html = build_sketchbook_2d_html(
        scenes=scenes,
        captions=[{"start": 0.2, "end": 4.0, "text": "Câu chuyện dài 14 cảnh."}],
        duration_s=140.0,
        aspect_ratio="16:9",
        brand_label="ORBITREEL",
        topic_tag="Khoa học",
        narration="Câu chuyện dài 14 cảnh.",
        language="vi",
    )
    import json
    import re

    m = re.search(r'"chapters"\s*:\s*(\[.*?\])\s*,\s*"captions"', html, flags=re.DOTALL)
    assert m is not None
    chapters = json.loads(m.group(1))
    assert 3 <= len(chapters) <= 5
    assert chapters[0]["title"] == "Cảnh 1"
    assert chapters[-1]["end"] == 140.0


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
