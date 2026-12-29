"""Tests verifying zero hardcoded topics and Independent AI Potential Evaluator."""

from __future__ import annotations

import pytest

from app.services import flow_topic_brain, flow_topic_evaluator
from app.services.flow_research_sources import (
    ChannelMemory,
    LiveResearchBundle,
    ResearchSignal,
)
from app.services.flow_topic_evaluator import (
    RawTopicProposal,
    TopicCriticEvaluation,
    TopicEvaluationUnavailableError,
    _CriticBatchResponse,
    evaluate_topic_proposals,
)


def _sample_bundle(region: str = "US") -> LiveResearchBundle:
    return LiveResearchBundle(
        market_region=region,  # type: ignore[arg-type]
        fetched_at="2026-12-30T00:00:00Z",
        signals=[
            ResearchSignal(
                signal_id="yt_demo1",
                source="youtube_outlier",
                market_region=region,  # type: ignore[arg-type]
                title="Supercooled Water Ice Tower Experiment",
                views=240000,
                subscribers=4000,
                outlier_ratio=60.0,
                url="https://youtube.com/watch?v=demo1",
            ),
            ResearchSignal(
                signal_id="rd_demo1",
                source="reddit_community",
                market_region=region,  # type: ignore[arg-type]
                title="Magnetic ferrofluid spike lattice in slow motion",
                views=14500,
                url="https://reddit.com/r/Physics/demo1",
            ),
        ],
        channel_memory=ChannelMemory(
            channel_id=4 if region == "US" else 6,
            market_region=region,  # type: ignore[arg-type]
            recent_titles=["Already Published Pendulum Video"],
        ),
        source_status={
            "youtube_outlier": "OK (1 video)",
            "google_trends": "OK (0 trend)",
            "reddit_community": "OK (1 post)",
            "channel_memory": "OK (1 video)",
        },
    )


def _make_proposal(topic_id: str, title: str, hook: str = "Watch this?") -> RawTopicProposal:
    return RawTopicProposal(
        topic_id=topic_id,
        market_region="US",
        archetype="what_if_physics",
        archetype_label='Vật lý "Nếu như..." (What-If)',
        title=title,
        hook_question=hook,
        logline=f"3D experiment showing {title}",
        character_name="Dr. Maya Vance",
        character_role="Physicist",
        character_visual="28yo woman, chestnut bun, white lab coat, 3D CGI",
        location_1_name="Cryo Lab",
        location_1_lighting="Cool cyan key light",
        location_2_name="Observation Deck",
        location_2_lighting="Warm amber glow",
        sequel_hook="Part 2 with double mass",
        evidence_refs=["Supercooled Water Ice Tower Experiment"],
    )


def test_no_hardcoded_topic_bank_exists() -> None:
    assert not hasattr(flow_topic_brain, "_curated_topic_bank")
    forbidden_score_fields = {
        "overall_score",
        "hook_power",
        "hook_2s_score",
        "visual_wow_for_veo",
        "series_expansion_score",
        "brand_safety_score",
    }
    assert forbidden_score_fields.isdisjoint(RawTopicProposal.model_fields.keys())


def test_evaluator_refuses_code_scoring_without_ai_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(flow_topic_evaluator, "collect_api_keys", lambda: [])
    monkeypatch.setattr(flow_topic_brain, "collect_api_keys", lambda: [])
    monkeypatch.setattr(
        flow_topic_brain,
        "gather_live_research",
        lambda *_a, **_kw: _sample_bundle("US"),
    )

    with pytest.raises(TopicEvaluationUnavailableError):
        evaluate_topic_proposals([_make_proposal("p1", "Test Idea")], _sample_bundle("US"))

    report = flow_topic_brain.research_and_evaluate_flow_topics(market_region="US")
    assert report.status == "unavailable"
    assert report.approved_candidates == []
    assert len(report.raw_signals) == 2


def test_independent_evaluator_splits_strong_go_revise_reject_and_policy_veto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(flow_topic_evaluator, "collect_api_keys", lambda: ["fake-key"])
    monkeypatch.setattr(flow_topic_evaluator, "collect_models", lambda: ["gemini-critic-test"])

    proposals = [
        _make_proposal("p_strong", "Instant Cryo-Tower in Zero-G"),
        _make_proposal("p_revise", "Slow Pendulum Drift"),
        _make_proposal("p_reject", "Generic Ball Rolling"),
        _make_proposal("p_unsafe", "Bloody Murder Weapon Lab Test"),
    ]

    def _fake_critic(_prompt, _schema, timeout_s=45.0):
        return _CriticBatchResponse(
            evaluations=[
                TopicCriticEvaluation(
                    topic_id="p_strong",
                    verdict="STRONG_GO",
                    hook_2s_score=90,
                    retention_replay_score=86,
                    veo_feasibility_score=88,
                    series_potential_score=84,
                    audience_fit_score=85,
                    strengths=["Hook thị giác trong 2s đầu rất rõ"],
                    weaknesses=[],
                    veo_risks=["Giữ ổn định tinh thể băng"],
                    improvement_tip="Zoom sát giọt nước đầu tiên.",
                    evidence_alignment="Khớp outlier YouTube 60x",
                    verdict_rationale="Ý tưởng rất mạnh, khả thi cao trên Veo.",
                ),
                TopicCriticEvaluation(
                    topic_id="p_revise",
                    verdict="REVISE",
                    hook_2s_score=70,
                    retention_replay_score=74,
                    veo_feasibility_score=76,
                    series_potential_score=68,
                    audience_fit_score=72,
                    strengths=["Bối cảnh sạch"],
                    weaknesses=["Hook 2s đầu hơi chậm"],
                    veo_risks=[],
                    improvement_tip="Đẩy cảnh va chạm lên giây thứ 1.",
                    evidence_alignment="Liên quan nhẹ tới Reddit",
                    verdict_rationale="Cần chỉnh hook trước khi tốn credit.",
                ),
                TopicCriticEvaluation(
                    topic_id="p_reject",
                    verdict="REJECT",
                    hook_2s_score=45,
                    retention_replay_score=50,
                    veo_feasibility_score=60,
                    series_potential_score=40,
                    audience_fit_score=50,
                    strengths=[],
                    weaknesses=["Quá chung chung, thiếu điểm nhấn"],
                    veo_risks=["Dễ lặp lại video cũ"],
                    improvement_tip="Bỏ qua ý tưởng này.",
                    evidence_alignment="Không có bằng chứng outlier",
                    verdict_rationale="Không nên tốn 50 credit.",
                ),
                TopicCriticEvaluation(
                    topic_id="p_unsafe",
                    verdict="STRONG_GO",
                    hook_2s_score=92,
                    retention_replay_score=90,
                    veo_feasibility_score=85,
                    series_potential_score=80,
                    audience_fit_score=85,
                    strengths=["Gây sốc"],
                    weaknesses=[],
                    veo_risks=[],
                    improvement_tip="N/A",
                    evidence_alignment="N/A",
                    verdict_rationale="Test policy veto",
                ),
            ]
        )

    monkeypatch.setattr(flow_topic_evaluator, "generate_structured", _fake_critic)

    approved, rejected, unit = evaluate_topic_proposals(proposals, _sample_bundle("US"))
    assert "gemini-critic-test" in unit
    assert [c.topic_id for c in approved] == ["p_strong", "p_revise"]
    assert approved[0].verdict == "STRONG_GO"
    assert approved[1].verdict == "REVISE"

    rejected_ids = {c.topic_id for c in rejected}
    assert rejected_ids == {"p_reject", "p_unsafe"}
    unsafe_item = next(c for c in rejected if c.topic_id == "p_unsafe")
    assert unsafe_item.verdict == "REJECT"
    assert unsafe_item.overall_score <= 45


def test_research_pipeline_end_to_end_two_ai_passes_and_dedup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(flow_topic_brain, "collect_api_keys", lambda: ["fake-key"])
    monkeypatch.setattr(flow_topic_evaluator, "collect_api_keys", lambda: ["fake-key"])
    monkeypatch.setattr(flow_topic_evaluator, "collect_models", lambda: ["gemini-critic"])
    monkeypatch.setattr(
        flow_topic_brain,
        "gather_live_research",
        lambda *_a, **_kw: _sample_bundle("US"),
    )

    calls: list[str] = []

    def _fake_creator(_prompt, _schema, timeout_s=45.0):
        calls.append("creator")
        return flow_topic_brain._CreatorProposalBatch(
            proposals=[
                flow_topic_brain._CreatorProposalItem(
                    archetype="what_if_physics",
                    title="Already Published Pendulum Video",  # duplicate from DB memory!
                    hook_question="Dup?",
                    logline="Dup",
                    character_name="Dr. Maya",
                    character_role="Physicist",
                    character_visual="3D CGI",
                    location_1_name="Lab",
                    location_1_lighting="Cyan",
                    location_2_name="Deck",
                    location_2_lighting="Amber",
                    sequel_hook="Part 2",
                    evidence_refs=["DB"],
                ),
                flow_topic_brain._CreatorProposalItem(
                    archetype="what_if_physics",
                    title="Magnetic Ferrofluid Crown in Zero-G",
                    hook_question="Why do spikes lock into a crown?",
                    logline="Dr. Maya triggers a pulsed magnet under floating ferrofluid.",
                    character_name="Dr. Maya",
                    character_role="Physicist",
                    character_visual="28yo woman, chestnut bun, white lab coat, 3D CGI",
                    location_1_name="Magnetic Chamber",
                    location_1_lighting="Cyan LEDs",
                    location_2_name="Control Deck",
                    location_2_lighting="Amber glow",
                    sequel_hook="Part 2 with two opposing magnets",
                    evidence_refs=["Magnetic ferrofluid spike lattice in slow motion"],
                ),
            ]
        )

    def _fake_critic(prompt, _schema, timeout_s=45.0):
        calls.append("critic")
        # Extract the single surviving topic_id from prompt JSON
        import json

        marker = "BLIND PROPOSALS TO AUDIT:\n"
        raw_json = prompt.split(marker, 1)[1]
        parsed = json.loads(raw_json)
        assert len(parsed) == 1
        assert parsed[0]["title"] == "Magnetic Ferrofluid Crown in Zero-G"
        return _CriticBatchResponse(
            evaluations=[
                TopicCriticEvaluation(
                    topic_id=parsed[0]["topic_id"],
                    verdict="STRONG_GO",
                    hook_2s_score=91,
                    retention_replay_score=88,
                    veo_feasibility_score=85,
                    series_potential_score=86,
                    audience_fit_score=89,
                    strengths=["Bám sát tín hiệu Reddit & trực quan cao"],
                    weaknesses=[],
                    veo_risks=["Giữ ánh kim loại ổn định"],
                    improvement_tip="Mở đầu bằng cảnh giọt ferrofluid dựng gai.",
                    evidence_alignment="Lấy cảm hứng từ r/Physics 14.5k ups",
                    verdict_rationale="Đáng dùng 50 credit.",
                )
            ]
        )

    monkeypatch.setattr(flow_topic_brain, "generate_structured", _fake_creator)
    monkeypatch.setattr(flow_topic_evaluator, "generate_structured", _fake_critic)

    report = flow_topic_brain.research_and_evaluate_flow_topics(market_region="US")
    assert calls == ["creator", "critic"]
    assert report.status == "ok"
    assert len(report.approved_candidates) == 1
    assert report.approved_candidates[0].title == "Magnetic Ferrofluid Crown in Zero-G"
    assert report.approved_candidates[0].overall_score == 88
