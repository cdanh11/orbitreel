"""Abstract video generation provider interface and local/official implementations."""

from __future__ import annotations

import shutil
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.providers.base import ProviderError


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
