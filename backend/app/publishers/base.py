"""Abstract publisher interface and platform registry for Milestone 4 social publishing."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

SUPPORTED_PLATFORMS = ("tiktok", "facebook", "youtube", "instagram", "x")


@dataclass
class PublishResult:
    """Result returned by a social publisher."""

    success: bool
    platform: str
    post_id: str | None = None
    post_url: str | None = None
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class SocialPublisherBase(ABC):
    """Abstract base class for social media auto-publishers (Milestone 4)."""

    platform: str = ""

    @abstractmethod
    def check_auth(self) -> tuple[bool, str]:
        """Check whether publisher credentials/session are valid.

        Returns:
            (is_authenticated, detail_message)
        """

    @abstractmethod
    def publish(self, output: Any, social_meta: dict[str, Any]) -> PublishResult:
        """Publish an Output video using platform-specific metadata."""


PUBLISHER_REGISTRY: dict[str, type[SocialPublisherBase]] = {}


def register_publisher(cls: type[SocialPublisherBase]) -> type[SocialPublisherBase]:
    """Decorator to register a concrete publisher implementation."""
    if not cls.platform:
        raise ValueError(f"{cls.__name__} must define a non-empty 'platform' attribute")
    PUBLISHER_REGISTRY[cls.platform.lower()] = cls
    return cls


def get_publisher(platform: str) -> SocialPublisherBase | None:
    """Instantiate a registered publisher for the given platform, if available."""
    cls = PUBLISHER_REGISTRY.get(platform.lower())
    return cls() if cls else None


def list_publisher_status() -> dict[str, dict[str, Any]]:
    """Return availability & auth status for all supported Milestone 4 platforms."""
    status: dict[str, dict[str, Any]] = {}
    for platform in SUPPORTED_PLATFORMS:
        pub = get_publisher(platform)
        if pub is None:
            status[platform] = {
                "registered": False,
                "authenticated": False,
                "detail": "Chưa kích hoạt (Milestone 4)",
            }
        else:
            ok, detail = pub.check_auth()
            status[platform] = {
                "registered": True,
                "authenticated": ok,
                "detail": detail,
            }
    return status
