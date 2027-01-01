"""Legacy re-export shim for sim_layered_sand (archived under app.render._legacy)."""

from typing import Any

from app.render._legacy import sim_layered_sand as _impl
from app.render._legacy.sim_layered_sand import *  # noqa: F403

__all__ = [name for name in vars(_impl) if not name.startswith("__")]


def __getattr__(name: str) -> Any:
    return getattr(_impl, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(vars(_impl)))
