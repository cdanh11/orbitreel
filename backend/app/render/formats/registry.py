"""Pluggable format registry for 240 Hz satisfying physics simulations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from app.render.sim_galton import render_galton_variant
from app.render.sim_layered_sand import render_sand_variant
from app.render.sim_marble_race import render_marble_variant
from app.render.sim_pendulum_domino import render_pendulum_domino_variant
from app.services.physics_qa import PhysicsSimStats

type RGBColor = tuple[int, int, int]
type RenderFn = Callable[..., tuple[Path, PhysicsSimStats]]


@runtime_checkable
class SatisfyingFormat(Protocol):
    """Protocol for any pluggable satisfying physics simulation format."""

    name: str
    family: str
    description: str
    default_palette: tuple[RGBColor, ...]

    def render(
        self,
        variant: str,
        *,
        seed: int = 42,
        out_path: Path,
        width: int = 1080,
        height: int = 1920,
        fps: int = 60,
        duration_s: float = 20.0,
    ) -> tuple[Path, PhysicsSimStats]: ...


@dataclass(frozen=True, slots=True)
class RegisteredFormat:
    """Concrete SatisfyingFormat descriptor backed by a variant render callable."""

    name: str
    family: str
    description: str
    default_palette: tuple[RGBColor, ...]
    renderer: RenderFn

    def render(
        self,
        variant: str,
        *,
        seed: int = 42,
        out_path: Path,
        width: int = 1080,
        height: int = 1920,
        fps: int = 60,
        duration_s: float = 20.0,
    ) -> tuple[Path, PhysicsSimStats]:
        return self.renderer(
            variant,
            seed=seed,
            out_path=out_path,
            width=width,
            height=height,
            fps=fps,
            duration_s=duration_s,
        )


class FormatRegistry:
    """Central registry mapping format names to SatisfyingFormat implementations."""

    _formats: dict[str, SatisfyingFormat] = {}
    _custom_names: set[str] = set()

    @classmethod
    def register_format(
        cls,
        fmt: SatisfyingFormat,
        *,
        custom: bool = True,
        overwrite: bool = False,
    ) -> SatisfyingFormat:
        """Register a SatisfyingFormat instance under its unique name."""
        if not fmt.name:
            raise ValueError("Format name must be non-empty")
        if fmt.name in cls._formats and not overwrite:
            raise ValueError(f"Format {fmt.name!r} is already registered")
        cls._formats[fmt.name] = fmt
        if custom:
            cls._custom_names.add(fmt.name)
        else:
            cls._custom_names.discard(fmt.name)
        return fmt

    @classmethod
    def get_format(cls, name: str) -> SatisfyingFormat:
        """Look up a registered format by name or raise ValueError."""
        fmt = cls._formats.get(name)
        if fmt is None:
            available = tuple(cls._formats.keys())
            raise ValueError(f"Unknown satisfying variant: {name!r}. Expected one of {available}")
        return fmt

    @classmethod
    def list_formats(cls) -> tuple[SatisfyingFormat, ...]:
        """Return all registered formats in registration order."""
        return tuple(cls._formats.values())

    @classmethod
    def clear_custom_formats(cls) -> None:
        """Remove all custom-registered formats while preserving built-in formats."""
        for name in list(cls._custom_names):
            cls._formats.pop(name, None)
        cls._custom_names.clear()


def register_format(
    fmt: SatisfyingFormat,
    *,
    custom: bool = True,
    overwrite: bool = False,
) -> SatisfyingFormat:
    """Register a SatisfyingFormat in the global FormatRegistry."""
    return FormatRegistry.register_format(fmt, custom=custom, overwrite=overwrite)


def get_format(name: str) -> SatisfyingFormat:
    """Fetch a SatisfyingFormat from the global FormatRegistry."""
    return FormatRegistry.get_format(name)


def list_formats() -> tuple[SatisfyingFormat, ...]:
    """List all registered formats in the global FormatRegistry."""
    return FormatRegistry.list_formats()


def clear_custom_formats() -> None:
    """Remove all custom formats from the global FormatRegistry."""
    FormatRegistry.clear_custom_formats()


_BUILTIN_SPECS: tuple[RegisteredFormat, ...] = (
    RegisteredFormat(
        name="galton_classic_pins",
        family="galton",
        description=(
            "Classic staggered-pin Galton board with beveled dividers and causal trapdoor release."
        ),
        default_palette=((64, 214, 255), (255, 118, 168), (255, 212, 82)),
        renderer=render_galton_variant,
    ),
    RegisteredFormat(
        name="galton_rotating_windmills",
        family="galton",
        description=(
            "Galton board with counter-rotating kinematic windmill deflectors and trapdoor loop."
        ),
        default_palette=((118, 255, 178), (186, 134, 255), (64, 214, 255)),
        renderer=render_galton_variant,
    ),
    RegisteredFormat(
        name="marble_plinko_funnels",
        family="marble",
        description=(
            "8-marble Plinko funnel obstacle race with oscillating gates and bottom exit drain."
        ),
        default_palette=((255, 95, 109), (56, 224, 255), (255, 208, 64)),
        renderer=render_marble_variant,
    ),
    RegisteredFormat(
        name="marble_rotating_gears",
        family="marble",
        description=(
            "8-marble race through meshed rotating gears, seesaw flippers, and swinging paddles."
        ),
        default_palette=((195, 115, 255), (255, 145, 55), (110, 245, 130)),
        renderer=render_marble_variant,
    ),
    RegisteredFormat(
        name="sand_hourglass_strata",
        family="sand",
        description=(
            "420-grain colored sand pouring through a twin-funnel hourglass baffle into strata."
        ),
        default_palette=((255, 120, 90), (255, 205, 85), (90, 215, 255)),
        renderer=render_sand_variant,
    ),
    RegisteredFormat(
        name="sand_twin_vortex_chambers",
        family="sand",
        description=(
            "Dual alternating sand spouts cascading over kinematic seesaw ledges into a V-basin."
        ),
        default_palette=((120, 240, 195), (165, 135, 255), (255, 140, 185)),
        renderer=render_sand_variant,
    ),
    RegisteredFormat(
        name="pendulum_wave_chimes",
        family="pendulum",
        description=(
            "14 phase-staggered swinging pendulums striking tuned brass chime bars in a wave."
        ),
        default_palette=((90, 210, 255), (255, 225, 110), (255, 115, 165)),
        renderer=render_pendulum_domino_variant,
    ),
    RegisteredFormat(
        name="domino_chain_cascade",
        family="domino",
        description=(
            "3-tier switchback domino cascade with gravity relay chutes, finale, and floor drop."
        ),
        default_palette=((210, 225, 245), (232, 188, 92), (90, 210, 255)),
        renderer=render_pendulum_domino_variant,
    ),
)

for _spec in _BUILTIN_SPECS:
    FormatRegistry.register_format(_spec, custom=False, overwrite=True)
