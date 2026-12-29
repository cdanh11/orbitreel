"""Tests for benchmark-free storybook discovery."""

from __future__ import annotations

import sys
from types import SimpleNamespace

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
