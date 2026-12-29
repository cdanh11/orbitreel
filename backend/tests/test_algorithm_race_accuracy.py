"""Automated CS accuracy & equal-speed invariants for algorithm_race.py."""

from __future__ import annotations

import math
import random

from app.render.algorithm_race import (
    _build_word_boundary_captions,
    _step_index_for_budget,
    _trace_mergesort,
    _trace_quicksort,
    _trace_radixsort,
    build_proof_manifest,
)


def test_all_three_algorithms_sort_exactly_and_track_monotonically() -> None:
    n = 180
    rng = random.Random(20261231)
    arr = list(range(1, n + 1))
    rng.shuffle(arr)
    expected = list(range(1, n + 1))

    qs = _trace_quicksort(arr)
    ms = _trace_mergesort(arr)
    rs = _trace_radixsort(arr)

    for tr in (qs, ms, rs):
        assert tr.states[-1] == expected, f"{tr.name} final array is not sorted"
        assert tr.access_counts[0] == 0
        assert tr.access_counts[-1] == tr.total_accesses
        assert tr.cmp_counts[-1] == tr.total_comparisons
        assert all(
            tr.access_counts[i] <= tr.access_counts[i + 1]
            for i in range(len(tr.access_counts) - 1)
        )

    # RadixSort uses zero comparisons; comparison sorts obey Omega(n log n) sanity check
    assert rs.total_comparisons == 0
    lower_bound = n * math.log2(n) * 0.6
    assert qs.total_comparisons >= lower_bound
    assert ms.total_comparisons >= lower_bound
    # Hoare QuickSort achieves parity (< 3000 accesses on 180 ints)
    assert qs.total_accesses < 3000


def test_build_proof_manifest_schema() -> None:
    n = 180
    rng = random.Random(20261231)
    arr = list(range(1, n + 1))
    rng.shuffle(arr)
    ranked = sorted(
        [_trace_quicksort(arr), _trace_mergesort(arr), _trace_radixsort(arr)],
        key=lambda t: t.total_accesses,
    )
    for idx, tr in enumerate(ranked, start=1):
        tr.rank = idx

    proof = build_proof_manifest(
        seed=20261231,
        n_elements=n,
        ranked=ranked,
        video_sha256="deadbeef",
    )
    assert proof["verified_sorted"] is True
    assert proof["measurement_unit"] == "total_array_accesses_reads_plus_writes"
    assert len(proof["algorithms"]) == 3
    for item in proof["algorithms"]:
        assert item["verified_sorted"] is True
        assert item["time_complexity"]
        assert item["space_complexity"]
        assert item["reference_code"]


def test_equal_access_speed_bisect_keeps_all_running_lanes_synchronized() -> None:
    n = 180
    rng = random.Random(20261231)
    arr = list(range(1, n + 1))
    rng.shuffle(arr)

    traces = [_trace_quicksort(arr), _trace_mergesort(arr), _trace_radixsort(arr)]
    budget = 800
    observed_accesses = []
    for tr in traces:
        step_idx = _step_index_for_budget(tr, budget)
        acc = tr.access_counts[step_idx]
        assert acc <= budget
        observed_accesses.append(acc)

    # Every running lane must stay within <= 12 accesses of the shared budget
    assert max(budget - a for a in observed_accesses) <= 12


def test_caption_chunker_avoids_single_word_orphan() -> None:
    text = (
        "Three classic sorting algorithms. 180 integers. "
        "Follow for the next algorithm showdown."
    )
    chunks = _build_word_boundary_captions(text, [], total_duration_s=10.0)
    assert len(chunks) >= 2
    assert len(chunks[-1][2].split()) >= 2

    fake_timings = [
        {"word": w, "start": i * 0.3, "end": (i + 1) * 0.3}
        for i, w in enumerate(text.split())
    ]
    wb_chunks = _build_word_boundary_captions(text, fake_timings, total_duration_s=10.0)
    assert len(wb_chunks[-1][2].split()) >= 2
