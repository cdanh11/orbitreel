"""Abstract video generation provider interface and local/official/open-source adapters."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.providers.base import ProviderError
from app.render.physics.pymunk_engine import PymunkSimSpec, run_pymunk_simulation


@dataclass
class VideoGenTicket:
    provider: str
    ticket_id: str
    status: str  # "queued" | "running" | "succeeded" | "failed"
    idempotency_key: str
    asset_path: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VideoGenResult:
    provider: str
    ticket_id: str
    output_path: Path
    contains_synthetic_media: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class VideoGenProvider(ABC):
    """Unified interface for video generation backends."""

    name: str

    @abstractmethod
    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        """Submit a video generation request and return a tracking ticket."""

    @abstractmethod
    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        """Poll the current status of a submitted ticket."""

    @abstractmethod
    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        """Materialize the generated video at `dest` and return a VideoGenResult."""


def list_explainer_styles() -> list[str]:
    """Return sorted list of deterministic style names under engines/explainer-video/styles."""
    styles_dir = get_settings().explainer_engine_dir / "styles"
    if not styles_dir.is_dir():
        return []
    return sorted(
        entry.name
        for entry in styles_dir.iterdir()
        if entry.is_dir() and not entry.name.startswith(".")
    )


class LocalSimulationProvider(VideoGenProvider):
    """Deterministic $0 local simulation / FFmpeg video provider."""

    name = "local_simulation"

    def __init__(
        self,
        renderer: Callable[[dict[str, Any], Path], Path] | None = None,
    ) -> None:
        self._renderer = renderer

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        return VideoGenTicket(
            provider=self.name,
            ticket_id=f"sim-{idempotency_key}",
            status="queued",
            idempotency_key=idempotency_key,
            metadata={"spec": dict(spec)},
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        if ticket.status in {"succeeded", "failed"}:
            return ticket
        return VideoGenTicket(
            provider=ticket.provider,
            ticket_id=ticket.ticket_id,
            status="succeeded",
            idempotency_key=ticket.idempotency_key,
            asset_path=ticket.asset_path,
            error=ticket.error,
            metadata=dict(ticket.metadata),
        )

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        spec = dict(ticket.metadata.get("spec") or {})

        if self._renderer is not None:
            rendered = Path(self._renderer(spec, dest))
            return VideoGenResult(
                provider=self.name,
                ticket_id=ticket.ticket_id,
                output_path=rendered,
                contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
                metadata={"mode": "custom_renderer"},
            )

        source_path = spec.get("source_path") or ticket.asset_path
        if source_path and Path(source_path).is_file():
            shutil.copy2(source_path, dest)
            return VideoGenResult(
                provider=self.name,
                ticket_id=ticket.ticket_id,
                output_path=dest,
                contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
                metadata={"mode": "local_copy", "source_path": str(source_path)},
            )

        ffmpeg = get_settings().resolve_ffmpeg()
        if not ffmpeg.is_file():
            raise ProviderError(
                "LocalSimulationProvider requires spec['source_path'], a renderer, or ffmpeg."
            )

        duration = max(1.0, float(spec.get("duration_s", 2.0)))
        width = int(spec.get("width", 1080))
        height = int(spec.get("height", 1920))
        color = str(spec.get("color", "0x101828"))
        cmd = [
            str(ffmpeg),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={width}x{height}:d={duration}:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dest.is_file():
            raise ProviderError(f"LocalSimulationProvider ffmpeg failed: {proc.stderr[-300:]}")

        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=dest,
            contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
            metadata={"mode": "ffmpeg_lavfi"},
        )


class PymunkPhysicsProvider(VideoGenProvider):
    """Chipmunk2D (pymunk) rigid-body simulation + local video provider."""

    name = "pymunk_physics"

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        sim_spec = PymunkSimSpec(
            mode=str(spec.get("mode") or "elastic_bounce"),
            seed=int(spec.get("seed", 42)),
            width=int(spec.get("width", 1080)),
            height=int(spec.get("height", 1920)),
            fps=int(spec.get("fps", 60)),
            duration_s=float(spec.get("duration_s", 5.0)),
            gravity=float(spec.get("gravity", 980.0)),
            substeps=int(spec.get("substeps", 4)),
            body_count=int(spec.get("body_count", 18)),
        )
        sim_summary = run_pymunk_simulation(sim_spec)
        return VideoGenTicket(
            provider=self.name,
            ticket_id=f"pymunk-{idempotency_key}",
            status="queued",
            idempotency_key=idempotency_key,
            metadata={"spec": dict(spec), "sim_summary": sim_summary},
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        if ticket.status in {"succeeded", "failed"}:
            return ticket
        return VideoGenTicket(
            provider=ticket.provider,
            ticket_id=ticket.ticket_id,
            status="succeeded",
            idempotency_key=ticket.idempotency_key,
            asset_path=ticket.asset_path,
            error=ticket.error,
            metadata=dict(ticket.metadata),
        )

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        res = LocalSimulationProvider().fetch(ticket, dest)
        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=res.output_path,
            contains_synthetic_media=bool(
                (ticket.metadata.get("spec") or {}).get("contains_synthetic_media", False)
            ),
            metadata={
                **res.metadata,
                "sim_summary": ticket.metadata.get("sim_summary", {}),
            },
        )


class ExplainerVideoProvider(VideoGenProvider):
    """Adapter for the local doorlessai/explainer-video (133 Three.js/Canvas styles) engine."""

    name = "explainer_video"

    @classmethod
    def is_available(cls) -> bool:
        settings = get_settings()
        script = settings.explainer_engine_dir / "core" / "render" / "render-video.mjs"
        return script.is_file() and shutil.which("node") is not None

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        style = str(spec.get("style") or "").strip()
        if not style:
            raise ProviderError("ExplainerVideoProvider requires spec['style'].")

        available = list_explainer_styles()
        if available and style not in available:
            raise ProviderError(
                f"Unknown explainer-video style '{style}'. "
                f"Available styles count={len(available)}."
            )

        return VideoGenTicket(
            provider=self.name,
            ticket_id=f"explainer-{idempotency_key}",
            status="queued",
            idempotency_key=idempotency_key,
            metadata={"spec": dict(spec), "style": style},
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        if ticket.status in {"succeeded", "failed"}:
            return ticket
        return VideoGenTicket(
            provider=ticket.provider,
            ticket_id=ticket.ticket_id,
            status="succeeded",
            idempotency_key=ticket.idempotency_key,
            asset_path=ticket.asset_path,
            error=ticket.error,
            metadata=dict(ticket.metadata),
        )

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        settings = get_settings()
        render_script = settings.explainer_engine_dir / "core" / "render" / "render-video.mjs"
        if not render_script.is_file():
            raise ProviderError(f"explainer-video render script missing: {render_script}")

        node_bin = shutil.which("node")
        if not node_bin:
            raise ProviderError("Node.js binary not found on PATH for ExplainerVideoProvider.")

        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        spec = dict(ticket.metadata.get("spec") or {})
        style = str(spec.get("style") or ticket.metadata.get("style") or "")
        aspect = str(spec.get("aspect_ratio") or "9:16")

        config_path = dest.with_suffix(".explainer.json")
        config_payload = {
            "style": style,
            "aspect": aspect,
            "fps": int(spec.get("fps", 30)),
            "duration_s": float(spec.get("duration_s", 35.0)),
            "data": spec.get("data") or {},
            "output": str(dest),
        }
        config_path.write_text(
            json.dumps(config_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        env = dict(os.environ)
        chrome_path = settings.resolve_explainer_chrome()
        if chrome_path:
            env["CHROME_PATH"] = chrome_path

        cmd = [
            node_bin,
            str(render_script),
            "--style",
            style,
            "--config",
            str(config_path),
            "--output",
            str(dest),
        ]
        timeout_s = int(getattr(settings, "explainer_render_timeout_s", 420))
        proc = subprocess.run(
            cmd,
            cwd=str(settings.explainer_engine_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0 or not dest.is_file():
            raise ProviderError(
                f"ExplainerVideoProvider render failed (rc={proc.returncode}): "
                f"{(proc.stderr or proc.stdout)[-400:]}"
            )

        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=dest,
            contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
            metadata={"style": style, "aspect_ratio": aspect},
        )


class ManimProvider(VideoGenProvider):
    """Plugin-ready adapter for Manim Community (3Blue1Brown-style math/probability renders)."""

    name = "manim"

    @classmethod
    def is_available(cls) -> bool:
        return (
            importlib.util.find_spec("manim") is not None
            or shutil.which("manim") is not None
        )

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        if not self.is_available():
            raise ProviderError(
                "Manim is not installed. Install with: uv pip install manim"
            )
        return VideoGenTicket(
            provider=self.name,
            ticket_id=f"manim-{idempotency_key}",
            status="queued",
            idempotency_key=idempotency_key,
            metadata={"spec": dict(spec)},
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        return ticket

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        if not self.is_available():
            raise ProviderError(
                "Manim is not installed. Install with: uv pip install manim"
            )
        spec = dict(ticket.metadata.get("spec") or {})
        scene_file = spec.get("scene_file")
        scene_class = str(spec.get("scene_class") or "MainScene")
        if not scene_file or not Path(scene_file).is_file():
            raise ProviderError("ManimProvider requires an existing spec['scene_file'].")

        manim_bin = shutil.which("manim") or "manim"
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            manim_bin,
            "-qh",
            str(scene_file),
            scene_class,
            "-o",
            str(dest.name),
            "--media_dir",
            str(dest.parent),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise ProviderError(f"Manim render failed: {proc.stderr[-300:]}")
        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=dest,
            contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
            metadata={"scene_class": scene_class},
        )


class RemotionProvider(VideoGenProvider):
    """Plugin-ready adapter for Remotion (React + @remotion/three kinetic UI & long-form)."""

    name = "remotion"

    @classmethod
    def is_available(cls) -> bool:
        return shutil.which("remotion") is not None or (
            get_settings().explainer_engine_dir.parent / "remotion"
        ).is_dir()

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        if not self.is_available():
            raise ProviderError(
                "Remotion workspace/CLI is not installed. "
                "Initialize with: npx create-video@latest engines/remotion"
            )
        return VideoGenTicket(
            provider=self.name,
            ticket_id=f"remotion-{idempotency_key}",
            status="queued",
            idempotency_key=idempotency_key,
            metadata={"spec": dict(spec)},
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        return ticket

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        if not self.is_available():
            raise ProviderError(
                "Remotion workspace/CLI is not installed. "
                "Initialize with: npx create-video@latest engines/remotion"
            )
        spec = dict(ticket.metadata.get("spec") or {})
        comp_id = str(spec.get("composition_id") or "Main")
        remotion_dir = get_settings().explainer_engine_dir.parent / "remotion"
        npx_bin = shutil.which("npx") or "npx"
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = [npx_bin, "remotion", "render", comp_id, str(dest)]
        proc = subprocess.run(
            cmd,
            cwd=str(remotion_dir if remotion_dir.is_dir() else Path.cwd()),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not dest.is_file():
            raise ProviderError(f"Remotion render failed: {proc.stderr[-300:]}")
        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=dest,
            contains_synthetic_media=bool(spec.get("contains_synthetic_media", False)),
            metadata={"composition_id": comp_id},
        )


class OfficialVeoOrImportProvider(VideoGenProvider):
    """Provider for official Veo API or manual local import (never uses gflow-cli)."""

    name = "official_veo_or_import"

    def submit(self, spec: dict[str, Any], idempotency_key: str) -> VideoGenTicket:
        import_path = spec.get("import_path")
        if import_path:
            src = Path(import_path)
            if not src.is_file():
                raise ProviderError(f"Import video not found: {src}")
            return VideoGenTicket(
                provider=self.name,
                ticket_id=f"import-{idempotency_key}",
                status="succeeded",
                idempotency_key=idempotency_key,
                asset_path=str(src),
                metadata={"spec": dict(spec), "mode": "import"},
            )

        raise ProviderError(
            "OfficialVeoOrImportProvider requires spec['import_path'] "
            "(gflow-cli automation is disabled)."
        )

    def poll(self, ticket: VideoGenTicket) -> VideoGenTicket:
        return ticket

    def fetch(self, ticket: VideoGenTicket, dest: Path) -> VideoGenResult:
        if ticket.status != "succeeded" or not ticket.asset_path:
            raise ProviderError(
                f"Ticket {ticket.ticket_id} is not ready for fetch (status={ticket.status})."
            )
        src = Path(ticket.asset_path)
        if not src.is_file():
            raise ProviderError(f"Imported asset missing: {src}")

        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        spec = dict(ticket.metadata.get("spec") or {})
        return VideoGenResult(
            provider=self.name,
            ticket_id=ticket.ticket_id,
            output_path=dest,
            contains_synthetic_media=bool(spec.get("contains_synthetic_media", True)),
            metadata={"mode": "import", "source_path": str(src)},
        )


def get_provider_capabilities() -> dict[str, Any]:
    """Return runtime availability of all registered video generation engines."""
    styles = list_explainer_styles()
    return {
        "local_simulation": {"available": True, "cost": "$0"},
        "pymunk_physics": {"available": True, "cost": "$0", "engine": "chipmunk2d"},
        "explainer_video": {
            "available": ExplainerVideoProvider.is_available(),
            "cost": "$0",
            "styles_count": len(styles),
        },
        "manim": {"available": ManimProvider.is_available(), "cost": "$0"},
        "remotion": {"available": RemotionProvider.is_available(), "cost": "$0"},
        "official_veo_or_import": {"available": True, "cost": "manual_or_official_api"},
    }


def select_video_provider(
    collection: str = "",
    pillar: str = "",
    format_kind: str = "short",
) -> VideoGenProvider:
    """Select the optimal VideoGenProvider for a channel collection/pillar."""
    col = (collection or "").strip().lower()
    pil = (pillar or "").strip().lower()
    fmt = (format_kind or "short").strip().lower()

    if col == "physics_asmr_lab":
        return PymunkPhysicsProvider()
    if col in {"math_probability_visuals", "algorithm_data_races", "deep_explainer_longform"}:
        if ExplainerVideoProvider.is_available():
            return ExplainerVideoProvider()
        if col == "math_probability_visuals" and ManimProvider.is_available():
            return ManimProvider()
        if col == "algorithm_data_races" and RemotionProvider.is_available():
            return RemotionProvider()
        return LocalSimulationProvider()

    if fmt == "longform" and ExplainerVideoProvider.is_available():
        return ExplainerVideoProvider()
    if pil == "what_if_physics":
        return PymunkPhysicsProvider()
    if pil in {"probability_visual", "algorithm_race"} and ExplainerVideoProvider.is_available():
        return ExplainerVideoProvider()
    return LocalSimulationProvider()
