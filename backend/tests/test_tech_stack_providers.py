"""Tests for Pymunk rigid-body engine, ExplainerVideoProvider, Manim/Remotion & collections."""

from __future__ import annotations

import pytest

from app.providers.base import ProviderError
from app.providers.video_gen import (
    ExplainerVideoProvider,
    ManimProvider,
    PymunkPhysicsProvider,
    RemotionProvider,
    get_provider_capabilities,
    list_explainer_styles,
    select_video_provider,
)
from app.render.physics.pymunk_engine import PymunkSimSpec, run_pymunk_simulation


def test_pymunk_simulation_determinism_and_containment() -> None:
    spec_a = PymunkSimSpec(mode="elastic_bounce", seed=12345, duration_s=1.5, fps=30, body_count=10)
    spec_b = PymunkSimSpec(mode="elastic_bounce", seed=12345, duration_s=1.5, fps=30, body_count=10)

    res_a = run_pymunk_simulation(spec_a)
    res_b = run_pymunk_simulation(spec_b)

    assert res_a["body_count"] == 10
    assert res_a["out_of_bounds_count"] == 0
    assert res_a["collision_count"] == res_b["collision_count"]
    assert res_a["final_positions"] == res_b["final_positions"]

    galton = run_pymunk_simulation(
        PymunkSimSpec(mode="galton_pegs", seed=99, duration_s=1.0, fps=30, body_count=8)
    )
    assert galton["out_of_bounds_count"] == 0
    assert galton["body_count"] == 8

    domino = run_pymunk_simulation(
        PymunkSimSpec(mode="domino_chain", seed=7, duration_s=1.0, fps=30, body_count=8)
    )
    assert domino["out_of_bounds_count"] == 0
    assert domino["body_count"] == 8


def test_explainer_styles_discovery_and_validation() -> None:
    styles = list_explainer_styles()
    if ExplainerVideoProvider.is_available():
        assert len(styles) >= 100

    provider = ExplainerVideoProvider()
    with pytest.raises(ProviderError):
        provider.submit({"style": ""}, "k1")

    if styles:
        with pytest.raises(ProviderError, match="Unknown explainer-video style"):
            provider.submit({"style": "definitely_not_a_real_style_xyz"}, "k2")

        ticket = provider.submit({"style": styles[0], "aspect_ratio": "9:16"}, "k3")
        assert ticket.provider == "explainer_video"
        assert ticket.status == "queued"
        polled = provider.poll(ticket)
        assert polled.status == "succeeded"


def test_provider_routing_and_capabilities() -> None:
    caps = get_provider_capabilities()
    assert caps["pymunk_physics"]["available"] is True
    assert caps["local_simulation"]["available"] is True
    assert "explainer_video" in caps
    assert "manim" in caps
    assert "remotion" in caps

    p_asmr = select_video_provider(collection="physics_asmr_lab")
    assert isinstance(p_asmr, PymunkPhysicsProvider)

    p_math = select_video_provider(collection="math_probability_visuals")
    if ExplainerVideoProvider.is_available():
        assert isinstance(p_math, ExplainerVideoProvider)

    p_long = select_video_provider(collection="deep_explainer_longform", format_kind="longform")
    if ExplainerVideoProvider.is_available():
        assert isinstance(p_long, ExplainerVideoProvider)

    if not ManimProvider.is_available():
        with pytest.raises(ProviderError, match="Manim is not installed"):
            ManimProvider().submit({}, "m1")

    if not RemotionProvider.is_available():
        with pytest.raises(ProviderError, match="Remotion workspace/CLI is not installed"):
            RemotionProvider().submit({}, "r1")


def test_research_collections_endpoint(client) -> None:
    resp = client.get("/api/research/collections")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["umbrella_promise"] == "Simulation Experiments with a Question"
    assert set(payload["collections"].keys()) == {
        "physics_asmr_lab",
        "math_probability_visuals",
        "algorithm_data_races",
        "deep_explainer_longform",
    }
    assert payload["cadence"]["JP"]["shorts_per_week"] == 7
    assert payload["cadence"]["US"]["shorts_per_week"] == 7
    assert "pymunk_physics" in payload["provider_capabilities"]
