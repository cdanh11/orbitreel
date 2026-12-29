"""Unit tests for Code + Live Pointer Trace + Big-O deep-dive renderer."""

from __future__ import annotations

import random

from app.render.algorithm_deep_dive import (
    HOARE_CODE_LINES,
    render_deep_dive_frame,
    trace_hoare_quicksort_deep_dive,
)


def test_hoare_deep_dive_trace_sorts_and_bounds_lines() -> None:
    rng = random.Random(20261231)
    arr = list(range(1, 17))
    rng.shuffle(arr)

    steps, summary = trace_hoare_quicksort_deep_dive(arr)
    assert len(steps) > 10
    assert steps[-1].done is True
    assert steps[-1].array == list(range(1, 17))
    assert summary["accesses"] == steps[-1].accesses
    assert summary["comparisons"] == steps[-1].comparisons
    assert summary["swaps"] == steps[-1].swaps

    prev = (-1, -1, -1)
    for st in steps:
        assert 1 <= st.active_line <= len(HOARE_CODE_LINES)
        cur = (st.accesses, st.comparisons, st.swaps)
        assert cur >= prev
        prev = cur


def test_render_deep_dive_frame_dimensions() -> None:
    rng = random.Random(20261231)
    arr = list(range(1, 17))
    rng.shuffle(arr)
    steps, _ = trace_hoare_quicksort_deep_dive(arr)

    mid_step = steps[len(steps) // 3]
    img = render_deep_dive_frame(mid_step, caption="Pointers i and j scan from both ends")
    assert img.size == (1080, 1920)
    assert img.mode == "RGB"
