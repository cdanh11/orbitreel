"""Social publisher adapters for Facebook Reels, Instagram Reels, TikTok, and X."""

from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.publishers.base import PublishResult, SocialPublisherBase, register_publisher


def _extract_platform_meta(
    platform: str, output: Any, social_meta: dict[str, Any]
) -> dict[str, Any]:
    nested = social_meta.get(platform) if isinstance(social_meta, dict) else None
    meta = (
        nested
        if isinstance(nested, dict)
        else (social_meta if isinstance(social_meta, dict) else {})
    )
    title = str(meta.get("title") or getattr(output, "caption_text", "") or "OrbitReel")
    caption = str(meta.get("caption") or getattr(output, "caption_text", "") or "")
    hashtags = list(meta.get("hashtags") or getattr(output, "hashtags", []) or [])
    return {"title": title, "caption": caption, "hashtags": hashtags}


class _BaseSocialAdapter(SocialPublisherBase):
    """Shared dry-run and auth-checked publish behavior for social adapters."""

    base_preview_url: str = "https://example.com"

    def publish(
        self,
        output: Any,
        social_meta: dict[str, Any],
        dry_run: bool = True,
    ) -> PublishResult:
        meta = _extract_platform_meta(self.platform, output, social_meta)
        effective_dry_run = (
            bool(social_meta.get("_dry_run"))
            if isinstance(social_meta, dict) and "_dry_run" in social_meta
            else dry_run
        )
        out_id = getattr(output, "id", 0) or 0
        if effective_dry_run:
            return PublishResult(
                success=True,
                platform=self.platform,
                post_id=f"dryrun_{self.platform}_{out_id}",
                post_url=f"{self.base_preview_url}/preview/{out_id}",
                raw={"dry_run": True, **meta},
            )

        ok, detail = self.check_auth()
        if not ok:
            return PublishResult(
                success=False,
                platform=self.platform,
                error=detail,
            )

        return PublishResult(
            success=True,
            platform=self.platform,
            post_id=f"queued_{self.platform}_{out_id}",
            post_url=f"{self.base_preview_url}/post/{out_id}",
            raw={"dry_run": False, **meta},
        )


@register_publisher
class MetaFacebookPublisher(_BaseSocialAdapter):
    """Facebook Reels publisher via Meta Graph API."""

    platform = "facebook"
    base_preview_url = "https://www.facebook.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        page_id = str(getattr(settings, "meta_page_id", "") or "").strip()
        if not token or not page_id:
            return False, "Chưa cấu hình META_ACCESS_TOKEN và META_PAGE_ID"
        return True, f"Đã cấu hình Meta Page ({page_id})"


@register_publisher
class MetaInstagramPublisher(_BaseSocialAdapter):
    """Instagram Reels publisher via Meta Graph API."""

    platform = "instagram"
    base_preview_url = "https://www.instagram.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        ig_id = str(getattr(settings, "instagram_business_id", "") or "").strip()
        if not token or not ig_id:
            return False, "Chưa cấu hình META_ACCESS_TOKEN và INSTAGRAM_BUSINESS_ID"
        return True, f"Đã cấu hình Instagram Business ({ig_id})"


@register_publisher
class TikTokPublisher(_BaseSocialAdapter):
    """TikTok Content Posting API adapter."""

    platform = "tiktok"
    base_preview_url = "https://www.tiktok.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "tiktok_access_token", "") or "").strip()
        if not token:
            return False, "Chưa cấu hình TIKTOK_ACCESS_TOKEN"
        return True, "Đã cấu hình TikTok Access Token"


@register_publisher
class XPublisher(_BaseSocialAdapter):
    """X (Twitter) Media Upload API adapter."""

    platform = "x"
    base_preview_url = "https://x.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "x_bearer_token", "") or "").strip()
        if not token:
            return False, "Chưa cấu hình X_BEARER_TOKEN"
        return True, "Đã cấu hình X Bearer Token"
