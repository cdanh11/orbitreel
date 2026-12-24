"""Phase 7 tests: Turnkey Daily Mission API, Wikimedia Disambiguation & Gemini Image."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.content import Channel
from app.providers.ai_image import generate_gemini_image
from app.render.sketchbook_2d import (
    _extract_image_search_queries,
    _is_irrelevant_wikimedia_url,
)


def test_wikimedia_disambiguates_trex_and_filters_band_photos() -> None:
    queries = _extract_image_search_queries(
        "hand-drawn 2D colored pencil sketch of T-Rex dinosaur in prehistoric forest",
        "Vì sao khủng long T-Rex có hai cánh tay ngắn cũn?",
    )
    assert any("Tyrannosaurus rex dinosaur" in q for q in queries)
    assert _is_irrelevant_wikimedia_url(
        "https://upload.wikimedia.org/wikipedia/commons/Pyramid_Stage_Glastonbury.jpg",
        "T-Rex Pyramid Stage",
    )
    assert not _is_irrelevant_wikimedia_url(
        "https://upload.wikimedia.org/wikipedia/commons/Tyrannosaurus_rex_fossil.jpg",
        "Tyrannosaurus rex skeleton",
    )


def test_generate_gemini_image_handles_missing_keys(tmp_path: Path) -> None:
    with patch("app.ai.gemini.collect_api_keys", return_value=[]):
        assert generate_gemini_image("T-Rex dinosaur sketch", tmp_path) is None


def test_daily_mission_endpoint_launches_per_active_channel(
    client: TestClient, session: Session
) -> None:
    ch_us = Channel(
        name="B1 US Test",
        slug="b1-us-test",
        language="en",
        aspect_ratio="16:9",
        active=True,
    )
    ch_jp = Channel(
        name="B3 JP Test",
        slug="b3-jp-test",
        language="ja",
        aspect_ratio="9:16",
        active=True,
    )
    ch_off = Channel(
        name="Inactive Channel",
        slug="inactive-ch",
        language="vi",
        aspect_ratio="9:16",
        active=False,
    )
    session.add_all([ch_us, ch_jp, ch_off])
    session.commit()

    resp = client.post(
        "/api/storybook/daily-mission",
        json={"max_per_channel": 1, "dry_run": True},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["launched"] == 2
    langs = {item["story"]["language"] for item in data["items"]}
    assert langs == {"en", "ja"}
    for item in data["items"]:
        assert item["project"]["content_type"] == "animation_story"
        assert item["project"]["source_mode"] == "daily_mission"
        assert item["story"]["status"] == "in_progress"
