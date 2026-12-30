"""R4: Visuals (V1 title/legend/3rd-ramp time, A1 wrapped title + zoom inset, >=44px, 25-30s)."""

from __future__ import annotations

from pathlib import Path

from app.render import experiment_templates
from app.render.experiment_engine import render_experiment_video


def test_r4_duration_25_to_30s_default(tmp_path: Path) -> None:
    for tpl in ("p3_galton", "a1_binary_search", "v1_brachistochrone"):
        res = render_experiment_video(
            {
                "template": tpl,
                "language": "en",
                "width": 360,
                "height": 640,
                "fps": 6,
                "balls": 300,
                "voice_enabled": False,
            },
            seed=101,
            output_dir=tmp_path / tpl,
        )
        assert 25.0 <= res.duration_s <= 30.0, f"{tpl} duration_s={res.duration_s} outside 25..30s"


def test_r4_v1_title_legend_and_third_ramp_time(tmp_path: Path) -> None:
    res_en = render_experiment_video(
        {
            "template": "v1_brachistochrone",
            "language": "en",
            "width": 360,
            "height": 640,
            "fps": 6,
            "voice_enabled": False,
        },
        seed=101,
        output_dir=tmp_path / "en",
    )
    assert res_en.proof["rendered_labels"]["title"] == "Which ramp wins?"
    assert "steep_time_s" in res_en.proof
    cyc = float(res_en.proof["cycloid_time_s"])
    steep = float(res_en.proof["steep_time_s"])
    straight = float(res_en.proof["straight_time_s"])
    assert cyc < steep < straight, (
        f"Expected cycloid({cyc}) < steep({steep}) < straight({straight})"
    )
    pre_en = " ".join(res_en.proof.get("pre_reveal_texts") or [])
    for lbl in ("Straight", "Cycloid", "Steep Drop"):
        assert lbl in pre_en, f"Missing V1 EN legend label {lbl!r}"

    res_ja = render_experiment_video(
        {
            "template": "v1_brachistochrone",
            "language": "ja",
            "width": 360,
            "height": 640,
            "fps": 6,
            "voice_enabled": False,
        },
        seed=101,
        output_dir=tmp_path / "ja",
    )
    assert res_ja.proof["rendered_labels"]["title"] == "一番速い坂はどれ？"
    pre_ja = " ".join(res_ja.proof.get("pre_reveal_texts") or [])
    for lbl in ("直線", "急降下"):
        assert lbl in pre_ja, f"Missing V1 JA legend label {lbl!r}"
    assert "曲線" in pre_ja or "サイクロイド曲線" in pre_ja


def test_r4_a1_wrapped_title_and_zoom_inset(tmp_path: Path) -> None:
    res = render_experiment_video(
        {
            "template": "a1_binary_search",
            "language": "ja",
            "width": 360,
            "height": 640,
            "fps": 6,
            "voice_enabled": False,
        },
        seed=101,
        output_dir=tmp_path / "a1_ja",
    )
    assert res.proof.get("zoom_activated") is True
    assert int(res.proof.get("title_wrapped_lines", 0)) >= 1


def test_r4_secondary_font_min_44px_at_1080() -> None:
    assert hasattr(experiment_templates, "_secondary_font_px"), "_secondary_font_px missing"
    assert experiment_templates._secondary_font_px(1080) >= 44
