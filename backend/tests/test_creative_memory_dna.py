"""Unit tests for Structural Video DNA memory & anti-repetition gates."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.models import Base, Channel, CreativeFingerprint, PublishRecord
from app.services.research_brain import (
    backfill_fingerprints_from_publish_records,
    check_similarity_against_recent,
    list_channel_creative_memory,
    record_creative_fingerprint,
)


def _make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return SessionLocal(), engine


def _seed_us_channel(session) -> Channel:
    ch = Channel(
        name="OrbitReel US",
        slug="us-ai-gadgets",
        language="en",
        market_region="US",
        active=True,
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return ch


def test_backfill_populates_structural_dna_from_publish_records() -> None:
    session, engine = _make_session()
    try:
        ch = _seed_us_channel(session)
        pr = PublishRecord(
            channel_id=ch.id,
            platform="youtube",
            title="1 Ball Multiplies to 2048 Balls in a Neon Hexagon",
            status="published",
            content_sha256="abc123",
        )
        session.add(pr)
        session.commit()

        changed = backfill_fingerprints_from_publish_records(session)
        assert changed == 1

        fp = session.scalar(
            select(CreativeFingerprint).where(CreativeFingerprint.channel_id == ch.id)
        )
        assert fp is not None
        assert fp.concept_key == "ball_multiply_gates"
        assert fp.layout_structure == "vertical_hopper_with_gates"
        assert "ball_multiplication" in fp.mechanics_json
        assert fp.provider == "physics_asmr"
    finally:
        session.close()
        engine.dispose()


def test_rewritten_title_same_concept_layout_or_mechanics_is_blocked() -> None:
    session, engine = _make_session()
    try:
        ch = _seed_us_channel(session)
        record_creative_fingerprint(
            session,
            channel_id=ch.id,
            title="1 Ball Multiplies to 2048 Balls in a Neon Hexagon",
            pillar="what_if_physics",
            mode="ball_multiply",
            concept_key="ball_multiply_gates",
            map_variant="multiplier_gates",
            layout_structure="vertical_hopper_with_gates",
            mechanics=[
                "gravity_drop",
                "ball_multiplication",
                "multiplier_gates",
                "polygon_container",
            ],
        )

        # Completely rewritten title, low textual similarity, but same concept_key
        res_concept = check_similarity_against_recent(
            session,
            ch.id,
            title="Hexagon 512 Real Physics Gates Challenge",
            hook="Can a single sphere trigger enough gates?",
            mode="ball_multiply",
            concept_key="ball_multiply_gates",
            layout_structure="other_layout",
            mechanics=["gravity_drop"],
        )
        assert res_concept["is_duplicate"] is True
        assert res_concept["matched_concept_key"] == "ball_multiply_gates"

        # Different concept_key, but same layout_structure + map_variant
        res_layout = check_similarity_against_recent(
            session,
            ch.id,
            title="Neon Octagon Hopper Experiment",
            hook="Watch spheres fall through glowing bars.",
            mode="",
            concept_key="octagon_hopper",
            map_variant="multiplier_gates",
            layout_structure="vertical_hopper_with_gates",
            mechanics=["unique_mech_a", "unique_mech_b"],
        )
        assert res_layout["is_duplicate"] is True
        assert res_layout["matched_layout_structure"] == "vertical_hopper_with_gates"

        # Different concept_key & layout, but >= 0.70 mechanics Jaccard overlap
        res_mech = check_similarity_against_recent(
            session,
            ch.id,
            title="Totally Different Sounding Experiment",
            hook="Brand new hook.",
            mode="custom_mode",
            concept_key="custom_concept",
            layout_structure="custom_layout",
            mechanics=[
                "gravity_drop",
                "ball_multiplication",
                "multiplier_gates",
                "polygon_container",
            ],
        )
        assert res_mech["is_duplicate"] is True
        assert res_mech["max_mechanics_similarity"] >= 0.70
    finally:
        session.close()
        engine.dispose()


def test_brand_new_concept_and_layout_passes_dna_guard() -> None:
    session, engine = _make_session()
    try:
        ch = _seed_us_channel(session)
        record_creative_fingerprint(
            session,
            channel_id=ch.id,
            title="1 Ball Multiplies to 2048 Balls in a Neon Hexagon",
            pillar="what_if_physics",
        )

        res = check_similarity_against_recent(
            session,
            ch.id,
            title="QuickSort vs MergeSort vs RadixSort · 3-Way Algorithm Race",
            hook="Three legendary sorting algorithms. Which one finishes 180 bars first?",
            mode="sorting_race",
            concept_key="sorting_algorithm_race",
            map_variant="3way_bar_race",
            layout_structure="3_lane_stacked_bar_race",
            mechanics=[
                "quicksort_partition",
                "mergesort_divide_conquer",
                "radixsort_lsd_buckets",
                "live_ops_counter",
                "pitch_mapped_synth",
            ],
        )
        assert res["is_duplicate"] is False
        assert res["blocked"] is False
    finally:
        session.close()
        engine.dispose()


def test_record_memory_and_api_endpoint() -> None:
    session, engine = _make_session()
    try:
        ch = _seed_us_channel(session)
        fp = record_creative_fingerprint(
            session,
            channel_id=ch.id,
            title="QuickSort vs MergeSort vs RadixSort · 3-Way Algorithm Race",
            pillar="algorithm_race",
            seed=20261231,
            provider="algorithm_race",
        )
        assert fp.concept_key == "sorting_algorithm_race"
        assert fp.layout_structure == "3_lane_stacked_bar_race"

        items = list_channel_creative_memory(session, channel_id=ch.id, limit=10)
        assert len(items) == 1
        assert items[0]["concept_key"] == "sorting_algorithm_race"
        assert "radixsort_lsd_buckets" in items[0]["mechanics"]

        from app.core.db import get_session

        app.dependency_overrides[get_session] = lambda: session
        try:
            client = TestClient(app)
            resp = client.get(f"/api/research/memory?channel_id={ch.id}")
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 1
            assert data["items"][0]["concept_key"] == "sorting_algorithm_race"
        finally:
            app.dependency_overrides.clear()
    finally:
        session.close()
        engine.dispose()
