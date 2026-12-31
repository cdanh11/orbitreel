"""Unified satisfying physics video engine dispatching all 6 simulation variants."""

from __future__ import annotations

from pathlib import Path

from app.render.sim_galton import GALTON_VARIANTS, render_galton_variant
from app.render.sim_layered_sand import SAND_VARIANTS, render_sand_variant
from app.render.sim_marble_race import MARBLE_VARIANTS, render_marble_variant
from app.services.physics_qa import PhysicsQAReport, PhysicsSimStats, run_physics_qa

SATISFYING_VARIANTS: tuple[str, ...] = (
    *GALTON_VARIANTS,
    *MARBLE_VARIANTS,
    *SAND_VARIANTS,
)


def render_satisfying_video(
    variant: str,
    *,
    seed: int = 42,
    out_path: Path | str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration_s: float = 20.0,
) -> tuple[Path, PhysicsSimStats, PhysicsQAReport]:
    """Render any satisfying physics variant and run automated 6-gate physics QA."""
    target_path = Path(out_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if variant in GALTON_VARIANTS:
        renderer = render_galton_variant
    elif variant in MARBLE_VARIANTS:
        renderer = render_marble_variant
    elif variant in SAND_VARIANTS:
        renderer = render_sand_variant
    else:
        raise ValueError(
            f"Unknown satisfying variant: {variant!r}. "
            f"Expected one of {SATISFYING_VARIANTS}"
        )

    video_path, sim_stats = renderer(
        variant,
        seed=seed,
        out_path=target_path,
        width=width,
        height=height,
        fps=fps,
        duration_s=duration_s,
    )
    qa_report = run_physics_qa(
        video_path,
        sim_stats,
        expected_width=width,
        expected_height=height,
        expected_fps=fps,
    )
    return video_path, sim_stats, qa_report
