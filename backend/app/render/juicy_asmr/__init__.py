"""Native 1080x1920@60fps Juicy Physics ASMR rendering engine."""

from __future__ import annotations

from app.render.juicy_asmr.juice_fx import (
    PALETTES,
    CameraShake,
    CometTrail,
    CrackLine,
    GlassShard,
    JuiceFXSystem,
    JuicyPalette,
    ShockwaveRing,
    SparkParticle,
    apply_camera_shake,
    blit_additive_sprite,
    create_obsidian_backdrop,
    get_palette,
    make_neon_ball_sprite,
)
from app.render.juicy_asmr.melody_synth import (
    MELODY_PRESETS,
    mux_juicy_audio,
    synthesize_melody_audio,
)
from app.render.juicy_asmr.scenarios import JUICY_SCENARIOS, render_juicy_scenario

__all__ = [
    "CameraShake",
    "CometTrail",
    "CrackLine",
    "GlassShard",
    "JUICY_SCENARIOS",
    "JuiceFXSystem",
    "JuicyPalette",
    "MELODY_PRESETS",
    "PALETTES",
    "ShockwaveRing",
    "SparkParticle",
    "apply_camera_shake",
    "blit_additive_sprite",
    "create_obsidian_backdrop",
    "get_palette",
    "make_neon_ball_sprite",
    "mux_juicy_audio",
    "render_juicy_scenario",
    "synthesize_melody_audio",
]
