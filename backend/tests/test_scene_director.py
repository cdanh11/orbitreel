"""Tests for app.render.cartoon_scene_director."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from app.render.cartoon_scene_director import (
    VALID_ARCHETYPES,
    VALID_ICONS,
    VALID_PALETTES,
    SceneVisualSpec,
    direct_scene_visuals,
)


def _sample_eight_scenes() -> list[SimpleNamespace]:
    return [
        SimpleNamespace(
            scene_index=0,
            act="hook",
            caption_label="Tiny Arms Big Bite",
            callout_note="12,800 lbs force",
            narration="T-Rex had tiny arms, yet delivered a 12,800 pound bite force.",
        ),
        SimpleNamespace(
            scene_index=1,
            act="setup",
            caption_label="Skull Bone Density",
            callout_note="60 teeth",
            narration="Its massive skull bone and 60 serrated teeth crushed solid femur bones.",
        ),
        SimpleNamespace(
            scene_index=2,
            act="deep_dive",
            caption_label="Center of Mass",
            callout_note="9 ton balance",
            narration="A heavy tail acted as a physics fulcrum to balance the 9 ton body.",
        ),
        SimpleNamespace(
            scene_index=3,
            act="deep_dive",
            caption_label="Calorie Burn Rate",
            callout_note="40,000 kcal/day",
            narration="Running at top speed burned 40,000 calories per day in energy tradeoffs.",
        ),
        SimpleNamespace(
            scene_index=4,
            act="deep_dive",
            caption_label="Myth vs Reality",
            callout_note="Actually 12 mph",
            narration="Movies show it chasing jeeps, but actually it topped out near 12 mph.",
        ),
        SimpleNamespace(
            scene_index=5,
            act="deep_dive",
            caption_label="68 Million Years",
            callout_note="Cretaceous era",
            narration=(
                "Over 68 million years ago, tyrannosaurs evolved across western North America."
            ),
        ),
        SimpleNamespace(
            scene_index=6,
            act="climax",
            caption_label="Pack Hunting Clues",
            callout_note="Trackway fossils",
            narration="Fossil trackways suggest coordinated pack hunting across ancient riverbeds.",
        ),
        SimpleNamespace(
            scene_index=7,
            act="payoff",
            caption_label="Apex Predator Legacy",
            callout_note="66M extinction",
            narration="Until the asteroid impact 66 million years ago, T-Rex ruled the horizon.",
        ),
    ]


def _assert_valid_diverse_specs(specs: list[dict], expected_len: int) -> None:
    assert len(specs) == expected_len

    archetypes = [s["visual_archetype"] for s in specs]
    palettes = [s["palette_mood"] for s in specs]

    for idx, spec in enumerate(specs):
        parsed = SceneVisualSpec(**spec)
        assert parsed.scene_index == idx
        assert parsed.visual_archetype in VALID_ARCHETYPES
        assert parsed.palette_mood in VALID_PALETTES
        assert parsed.subject_icon in VALID_ICONS
        assert parsed.hero_title.strip() and parsed.hero_title.strip().lower() != "paradox"
        assert parsed.left_label.strip()
        assert parsed.left_value.strip()
        assert parsed.right_label.strip()
        assert parsed.right_value.strip()
        assert len(parsed.callout_items) >= 1 and all(c.strip() for c in parsed.callout_items)
        assert parsed.stat_number.strip()
        assert parsed.stat_unit.strip()
        assert len(parsed.timeline_steps) >= 1 and all(t.strip() for t in parsed.timeline_steps)
        assert parsed.myth_text.strip()
        assert parsed.fact_text.strip()

    for idx in range(1, len(specs)):
        assert archetypes[idx] != archetypes[idx - 1], f"Consecutive archetype duplicate at {idx}"
        assert palettes[idx] != palettes[idx - 1], f"Consecutive palette duplicate at {idx}"

    if expected_len >= 4:
        assert len(set(archetypes)) >= min(expected_len, 5)


def test_constants_counts() -> None:
    assert len(VALID_ARCHETYPES) == 12
    assert len(VALID_PALETTES) == 8
    assert len(VALID_ICONS) == 12


def test_empty_scenes_returns_empty_list() -> None:
    assert direct_scene_visuals([], title="Empty") == []


def test_eight_scene_diversity_deterministic_fallback(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    with patch("app.render.cartoon_scene_director.collect_api_keys", return_value=[]):
        specs = direct_scene_visuals(
            _sample_eight_scenes(),
            title="Why T-Rex Had Tiny Arms",
            language="en",
        )

    _assert_valid_diverse_specs(specs, 8)
    assert specs[0]["stat_number"] == "12,800"
    assert specs[0]["subject_icon"] == "trex"


def test_batched_gemini_output_enforces_diversity(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    scenes = _sample_eight_scenes()
    monotone_batch = SimpleNamespace(
        scenes=[
            SceneVisualSpec(
                scene_index=i,
                visual_archetype="kinetic_stat_spotlight",
                palette_mood="crimson_alert",
                subject_icon="trex",
                hero_title=f"Beat {i + 1}",
                left_label="Left",
                left_value="10",
                right_label="Right",
                right_value="20",
                callout_items=["Point A", "Point B"],
                stat_number="99",
                stat_unit="kg",
                timeline_steps=["Step 1", "Step 2", "Step 3"],
                myth_text="Old myth",
                fact_text="Real fact",
            )
            for i in range(8)
        ]
    )

    with patch(
        "app.render.cartoon_scene_director.generate_structured",
        return_value=monotone_batch,
    ) as mock_gen:
        specs = direct_scene_visuals(scenes, title="T-Rex Mechanics", language="en")

    assert mock_gen.call_count == 1
    _assert_valid_diverse_specs(specs, 8)
