"""Integrity tests for physics_asmr counters, GLASS PRESSURE %, labels, and seed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PIL import ImageDraw

from app.render import physics_asmr
from app.render.physics_asmr import PhysicsASMRConfig, render_physics_asmr


def test_multiplier_gates_counter_pressure_label_and_seed_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hopper_calls: list[tuple[str, float]] = []
    orig_hopper = physics_asmr._draw_multiplier_hopper

    def spy_hopper(*args, **kwargs):
        # Signature: (md, gd, ..., g2_lbl[20], floor_shattered[21], pressure_frac[22], ...)
        g2_lbl = args[20]
        pressure_frac = args[22]
        hopper_calls.append((str(g2_lbl), float(pressure_frac)))
        return orig_hopper(*args, **kwargs)

    monkeypatch.setattr(physics_asmr, "_draw_multiplier_hopper", spy_hopper)

    hud_balls: list[tuple[int, int]] = []
    orig_text = ImageDraw.ImageDraw.text

    def spy_text(self, xy, text, *args, **kwargs):
        if isinstance(text, str) and text.startswith("BALLS "):
            m = re.match(r"^BALLS\s+(\d+)\s*/\s*(\d+)", text)
            if m:
                hud_balls.append((int(m.group(1)), int(m.group(2))))
        return orig_text(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy_text)

    cfg = PhysicsASMRConfig(
        mode="ball_multiply",
        map_variant="multiplier_gates",
        duration_s=2.0,
        fps=10,
        width=360,
        height=640,
        seed=424242,
    )
    out_mp4 = tmp_path / "mg_1.mp4"
    out_jpg = tmp_path / "mg_1.jpg"
    res1 = render_physics_asmr(cfg, out_mp4, out_jpg)

    assert res1.seed == 424242
    assert cfg.seed == 424242
    assert len(hopper_calls) == len(hud_balls)
    assert len(hopper_calls) > 0

    for (g2_lbl, pressure_frac), (active_n, max_n) in zip(hopper_calls, hud_balls, strict=True):
        # No silent label mutation
        assert g2_lbl == "+5"
        # GLASS PRESSURE % strictly matches real active balls / max_balls
        expected_frac = active_n / float(max_n)
        assert abs(pressure_frac - expected_frac) < 1e-6

    # Monotonic active ball count (no jumps down or scheduled_target/old_n//5 artifacts)
    counts = [n for n, _ in hud_balls]
    assert counts == sorted(counts)

    # Deterministic seed produces identical outcome
    cfg2 = PhysicsASMRConfig(
        mode="ball_multiply",
        map_variant="multiplier_gates",
        duration_s=2.0,
        fps=10,
        width=360,
        height=640,
        seed=424242,
    )
    res2 = render_physics_asmr(cfg2, tmp_path / "mg_2.mp4", tmp_path / "mg_2.jpg")
    assert res2.seed == res1.seed
    assert res2.bounces == res1.bounces
    assert res2.winner == res1.winner


def test_escape_gate_counter_integrity_and_deterministic_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hud_balls: list[tuple[int, int]] = []
    orig_text = ImageDraw.ImageDraw.text

    def spy_text(self, xy, text, *args, **kwargs):
        if isinstance(text, str) and text.startswith("BALLS "):
            m = re.match(r"^BALLS\s+(\d+)\s*/\s*(\d+)", text)
            if m:
                hud_balls.append((int(m.group(1)), int(m.group(2))))
        return orig_text(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy_text)

    cfg = PhysicsASMRConfig(
        mode="ball_multiply",
        map_variant="escape_gate",
        duration_s=2.0,
        fps=10,
        width=360,
        height=640,
        seed=777123,
    )
    res = render_physics_asmr(cfg, tmp_path / "eg.mp4", tmp_path / "eg.jpg")

    assert res.seed == 777123
    assert cfg.seed == 777123
    assert len(hud_balls) > 0
    counts = [n for n, _ in hud_balls]
    assert counts == sorted(counts)
    assert res.winner == f"{counts[-1]} balls"
