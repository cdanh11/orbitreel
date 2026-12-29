"""Social publisher adapters for Facebook Reels, Instagram Reels, TikTok, and X."""

from __future__ import annotations

import json
import logging
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.publishers.base import PublishResult, SocialPublisherBase, register_publisher

logger = logging.getLogger(__name__)

_META_GRAPH_BASE = "https://graph.facebook.com/v21.0"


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
    caption = str(meta.get("caption") or meta.get("body") or getattr(output, "caption_text", "") or "")
    hashtags = list(meta.get("hashtags") or getattr(output, "hashtags", []) or [])
    return {
        "title": title,
        "caption": caption,
        "hashtags": hashtags,
        "hook_tweet": str(meta.get("hook_tweet") or ""),
        "first_reply": str(meta.get("first_reply") or ""),
        "clip_path": str(meta.get("clip_path") or ""),
        "video_url": str(meta.get("video_url") or social_meta.get("video_url") or ""),
        "content_kind": str(meta.get("content_kind") or social_meta.get("content_kind") or ""),
        "scheduled_at": meta.get("scheduled_at") or social_meta.get("scheduled_at"),
        "hook": str(meta.get("hook") or ""),
        "body": str(meta.get("body") or ""),
    }


def _social_queue_dir() -> Path:
    queue_dir = Path(get_settings().data_dir) / "social_queue"
    queue_dir.mkdir(parents=True, exist_ok=True)
    return queue_dir


def stage_browser_queue_manifest(
    *,
    platform: str,
    output: Any,
    meta: dict[str, Any],
    extra: dict[str, Any] | None = None,
) -> tuple[str, Path, dict[str, Any]]:
    """Write a browser-agent queue manifest JSON into data/social_queue/."""
    now = datetime.now(UTC)
    ts = now.strftime("%Y%m%dT%H%M%SZ")
    out_id = getattr(output, "id", None)
    suffix = str(out_id) if out_id else uuid.uuid4().hex[:8]
    manifest_id = f"{platform}_{ts}_{suffix}"
    manifest_path = _social_queue_dir() / f"{manifest_id}.json"

    video_path = str(getattr(output, "path", "") or meta.get("clip_path") or "")
    copy_preview = (
        meta.get("hook_tweet")
        or meta.get("caption")
        or meta.get("body")
        or meta.get("title")
        or ""
    )[:180]

    manifest: dict[str, Any] = {
        "id": manifest_id,
        "platform": platform,
        "content_kind": meta.get("content_kind", ""),
        "title": meta.get("title", "OrbitReel"),
        "caption": meta.get("caption", ""),
        "hashtags": meta.get("hashtags", []),
        "video_path": video_path,
        "copy_preview": copy_preview,
        "status": "queued",
        "scheduled_at": meta.get("scheduled_at"),
        "remote_url": None,
        "screenshot_path": None,
        "created_at": now.isoformat(),
    }
    if extra:
        manifest.update(extra)

    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_id, manifest_path, manifest


class _BaseSocialAdapter(SocialPublisherBase):
    """Shared dry-run, browser_queue, and auth-checked publish behavior for social adapters."""

    base_preview_url: str = "https://example.com"

    def _effective_mode(self, social_meta: dict[str, Any], mode: str) -> str:
        if isinstance(social_meta, dict) and "_mode" in social_meta:
            return str(social_meta["_mode"] or mode).strip().lower()
        return (mode or "graph_api").strip().lower()

    def _build_browser_queue_extra(self, output: Any, meta: dict[str, Any]) -> dict[str, Any]:
        return {}

    def _publish_graph_api(
        self, output: Any, meta: dict[str, Any]
    ) -> PublishResult:
        out_id = getattr(output, "id", 0) or 0
        return PublishResult(
            success=True,
            platform=self.platform,
            post_id=f"queued_{self.platform}_{out_id}",
            post_url=f"{self.base_preview_url}/post/{out_id}",
            raw={"dry_run": False, "mode": "graph_api", **meta},
        )

    def publish(
        self,
        output: Any,
        social_meta: dict[str, Any],
        dry_run: bool = True,
        mode: str = "graph_api",
    ) -> PublishResult:
        meta = _extract_platform_meta(self.platform, output, social_meta)
        effective_mode = self._effective_mode(social_meta, mode)
        effective_dry_run = (
            bool(social_meta.get("_dry_run"))
            if isinstance(social_meta, dict) and "_dry_run" in social_meta
            else dry_run
        )
        out_id = getattr(output, "id", 0) or 0

        if effective_mode == "browser_queue":
            extra = self._build_browser_queue_extra(output, meta)
            manifest_id, manifest_path, manifest = stage_browser_queue_manifest(
                platform=self.platform,
                output=output,
                meta=meta,
                extra=extra,
            )
            return PublishResult(
                success=True,
                platform=self.platform,
                post_id=manifest_id,
                post_url=str(manifest_path),
                raw={"mode": "browser_queue", "manifest_path": str(manifest_path), **manifest},
            )

        if effective_dry_run:
            return PublishResult(
                success=True,
                platform=self.platform,
                post_id=f"dryrun_{self.platform}_{out_id}",
                post_url=f"{self.base_preview_url}/preview/{out_id}",
                raw={"dry_run": True, "mode": effective_mode, **meta},
            )

        ok, detail = self.check_auth()
        if not ok:
            return PublishResult(
                success=False,
                platform=self.platform,
                error=detail,
            )

        return self._publish_graph_api(output, meta)


@register_publisher
class MetaFacebookPublisher(_BaseSocialAdapter):
    """Facebook Reels publisher via Meta Graph API v21.0 or browser_queue."""

    platform = "facebook"
    base_preview_url = "https://www.facebook.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        page_id = str(getattr(settings, "meta_page_id", "") or "").strip()
        if not token or not page_id:
            return False, "Chưa cấu hình META_ACCESS_TOKEN và META_PAGE_ID"
        return True, f"Đã cấu hình Meta Page ({page_id})"

    def _publish_graph_api(self, output: Any, meta: dict[str, Any]) -> PublishResult:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        page_id = str(getattr(settings, "meta_page_id", "") or "").strip()
        tags_str = " ".join(
            t if str(t).startswith("#") else f"#{t}" for t in meta.get("hashtags", []) if str(t).strip()
        )
        description = f"{meta.get('caption', '')}\n\n{tags_str}".strip()
        video_path_str = str(getattr(output, "path", "") or "")
        video_url = str(meta.get("video_url") or "")

        try:
            with httpx.Client(timeout=60.0) as client:
                endpoint = f"{_META_GRAPH_BASE}/{page_id}/videos"
                data = {"access_token": token, "description": description, "title": meta.get("title", "")}
                if video_path_str and Path(video_path_str).is_file():
                    with Path(video_path_str).open("rb") as fh:
                        resp = client.post(endpoint, data=data, files={"source": (Path(video_path_str).name, fh, "video/mp4")})
                elif video_url:
                    data["file_url"] = video_url
                    resp = client.post(endpoint, data=data)
                else:
                    return PublishResult(
                        success=False,
                        platform=self.platform,
                        error="Missing local video file or video_url for Facebook Graph API upload",
                    )
                resp.raise_for_status()
                payload = resp.json()
                post_id = str(payload.get("id") or "")
                return PublishResult(
                    success=True,
                    platform=self.platform,
                    post_id=post_id,
                    post_url=f"https://www.facebook.com/{post_id}" if post_id else self.base_preview_url,
                    raw={"mode": "graph_api", **payload},
                )
        except Exception as exc:
            logger.warning("Facebook Graph API publish failed: %s", exc)
            return PublishResult(success=False, platform=self.platform, error=str(exc))


@register_publisher
class MetaInstagramPublisher(_BaseSocialAdapter):
    """Instagram Reels publisher via Meta Graph API v21.0 or browser_queue."""

    platform = "instagram"
    base_preview_url = "https://www.instagram.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        ig_id = str(getattr(settings, "instagram_business_id", "") or "").strip()
        if not token or not ig_id:
            return False, "Chưa cấu hình META_ACCESS_TOKEN và INSTAGRAM_BUSINESS_ID"
        return True, f"Đã cấu hình Instagram Business ({ig_id})"

    def _publish_graph_api(self, output: Any, meta: dict[str, Any]) -> PublishResult:
        settings = get_settings()
        token = str(getattr(settings, "meta_access_token", "") or "").strip()
        ig_id = str(getattr(settings, "instagram_business_id", "") or "").strip()
        tags_str = " ".join(
            t if str(t).startswith("#") else f"#{t}" for t in meta.get("hashtags", []) if str(t).strip()
        )
        caption = f"{meta.get('caption', '')}\n\n{tags_str}".strip()
        video_url = str(meta.get("video_url") or "")
        if not video_url:
            return PublishResult(
                success=False,
                platform=self.platform,
                error="Instagram Graph API Reels requires a public video_url",
            )

        try:
            with httpx.Client(timeout=60.0) as client:
                create_resp = client.post(
                    f"{_META_GRAPH_BASE}/{ig_id}/media",
                    data={
                        "media_type": "REELS",
                        "video_url": video_url,
                        "caption": caption,
                        "access_token": token,
                    },
                )
                create_resp.raise_for_status()
                creation_id = str(create_resp.json().get("id") or "")

                pub_resp = client.post(
                    f"{_META_GRAPH_BASE}/{ig_id}/media_publish",
                    data={
                        "creation_id": creation_id,
                        "access_token": token,
                    },
                )
                pub_resp.raise_for_status()
                pub_payload = pub_resp.json()
                media_id = str(pub_payload.get("id") or creation_id)
                return PublishResult(
                    success=True,
                    platform=self.platform,
                    post_id=media_id,
                    post_url=f"https://www.instagram.com/reel/{media_id}/",
                    raw={"mode": "graph_api", "creation_id": creation_id, **pub_payload},
                )
        except Exception as exc:
            logger.warning("Instagram Graph API publish failed: %s", exc)
            return PublishResult(success=False, platform=self.platform, error=str(exc))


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
    """X (Twitter) Media Upload API & browser_queue adapter."""

    platform = "x"
    base_preview_url = "https://x.com"

    def check_auth(self) -> tuple[bool, str]:
        settings = get_settings()
        token = str(getattr(settings, "x_bearer_token", "") or "").strip()
        if not token:
            return False, "Chưa cấu hình X_BEARER_TOKEN"
        return True, "Đã cấu hình X Bearer Token"

    @staticmethod
    def prepare_x_clip(src_path: Path, out_path: Path, max_seconds: float = 59.5) -> Path:
        """Probe video duration via ffprobe and trim to max_seconds only if duration > max_seconds."""
        src = Path(src_path)
        dst = Path(out_path)
        if not src.is_file():
            raise FileNotFoundError(f"Source video not found: {src}")

        settings = get_settings()
        ffprobe_bin = str(settings.resolve_ffprobe())
        probe = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(src),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        duration = float((probe.stdout or "0").strip() or 0.0)
        if duration <= max_seconds:
            return src

        dst.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg_bin = str(settings.resolve_ffmpeg())
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(src),
                "-t",
                f"{max_seconds:.2f}",
                "-c",
                "copy",
                str(dst),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return dst

    def _build_browser_queue_extra(self, output: Any, meta: dict[str, Any]) -> dict[str, Any]:
        clip_path = meta.get("clip_path") or str(getattr(output, "path", "") or "")
        return {
            "clip_path": clip_path,
            "hook_tweet": meta.get("hook_tweet") or meta.get("caption") or meta.get("title") or "",
            "first_reply": meta.get("first_reply") or "",
        }
