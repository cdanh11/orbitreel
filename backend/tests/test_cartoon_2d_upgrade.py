"""Tests for 2D Cartoon Animation Engine ($0, zero Wikimedia) & benchmark-free discovery."""

from __future__ import annotations

import struct
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

from app.render.sketchbook_2d import (
    SketchSceneBeat,
    _extract_voice_envelope,
    _generate_scene_illustrations,
    build_sketchbook_2d_html,
)
from app.services.storybook import discover_storybook_ideas


def test_discover_storybook_ideas_has_no_benchmark_scraping(session, monkeypatch):
    # Ensure youtube_radar is not needed or called by discover_storybook_ideas
    monkeypatch.setitem(sys.modules, "app.providers.youtube_radar", None)
    monkeypatch.setattr(
        "app.ai.gemini.generate_structured",
        lambda *_a, **_kw: SimpleNamespace(ideas=[]),
    )

    items = discover_storybook_ideas(session, language="vi", count=2)
    assert len(items) == 2
    assert all(item.title for item in items)


def test_sketchbook_uses_vector_cartoon_without_wikimedia(tmp_path: Path):
    scenes = [
        SketchSceneBeat(
            scene_index=0,
            start_s=0.0,
            end_s=5.0,
            narration="Why did T-Rex have tiny arms?",
            illustration_prompt="cute T-Rex dinosaur in prehistoric valley",
            caption_label="Tiny Arms Mystery",
            mascot_mood="surprised",
            act="hook",
        ),
        SketchSceneBeat(
            scene_index=1,
            start_s=5.0,
            end_s=10.0,
            narration="Because a giant skull needed balance.",
            illustration_prompt="scientist explaining dinosaur balance",
            caption_label="Skull Balance",
            mascot_mood="thinking",
            act="deep_dive",
        ),
    ]

    sources, credits = _generate_scene_illustrations(
        scenes=scenes,
        sketch_preset="colored_pencil",
        aspect_ratio="9:16",
        work_dir=tmp_path,
        fallback_topic="T-Rex",
    )
    assert credits == 0
    assert sources == ["cartoon_2d_canvas", "cartoon_2d_canvas"]
    assert "wikimedia_sketch" not in sources

    html = build_sketchbook_2d_html(
        scenes=[s.model_dump(mode="json") for s in scenes],
        captions=[{"start": 0.2, "end": 4.8, "text": "Why did T-Rex have tiny arms?"}],
        narration="Why did T-Rex have tiny arms?",
        topic_tag="T-Rex",
        brand_label="ORBITREEL",
        aspect_ratio="9:16",
        language="en",
        sketch_preset="colored_pencil",
        bgm="bento_warm",
        duration_s=10.0,
        fps=30,
    )
    assert "renderArchetypeScene" in html
    assert "STUDIO_PALETTES" in html
    assert "drawVectorIcon" in html
    assert '"voiceEnvelope"' in html
    assert '"mascot_mood": "surprised"' in html
    assert '"visual_archetype"' in html
    assert '"palette_mood"' in html

    # All 12 archetypes and 8 studio palettes are embedded in the engine
    for arch in (
        "dramatic_scale_compare",
        "anatomy_xray_callout",
        "physics_fulcrum_balance",
        "energy_tradeoff_bars",
        "pack_action_diagram",
        "timeline_evolution",
        "split_myth_vs_fact",
        "micro_zoom_lens",
        "world_map_radar",
        "step_process_pipeline",
        "kinetic_stat_spotlight",
        "epic_payoff_horizon",
    ):
        assert arch in html

    for pal in (
        "sunset_amber",
        "blueprint_cyan",
        "cosmos_indigo",
        "emerald_forest",
        "crimson_alert",
        "warm_parchment",
        "deep_ocean",
        "royal_violet",
    ):
        assert pal in html

    # Legacy repetitive single-background / empty yellow circle helpers are removed
    assert "drawCartoonEnvironment" not in html
    assert "drawCartoonCharacter" not in html
    assert "drawStoryProp" not in html

    # Zero corner watermark/brand/topic badges
    assert "drawChip(CFG.brandLabel" not in html
    assert "drawChip(CFG.topicTag" not in html

    assert "drawTopHeadlineChip" in html
    assert "drawSketchCaptions" in html
    assert "bezierCurveTo" in html


def test_extract_voice_envelope_returns_normalized_floats(tmp_path: Path):
    wav_path = tmp_path / "voice.wav"
    sr = 24000
    n_samples = sr  # 1 second
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            amp = 16000 if i < sr // 2 else 0
            frames.extend(struct.pack("<h", amp))
        wf.writeframes(bytes(frames))

    env = _extract_voice_envelope(wav_path, fps=30)
    assert len(env) == 30
    assert all(0.0 <= v <= 1.0 for v in env)
    assert env[0] == 1.0
    assert env[-1] == 0.0
