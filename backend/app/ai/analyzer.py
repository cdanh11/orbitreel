"""Product URL metadata extraction and Gemini Vision product analyzer."""

from __future__ import annotations

import json
import logging
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from app.ai.base import ProductAnalysis
from app.ai.gemini import GeminiError, generate_structured

logger = logging.getLogger(__name__)

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}


class _MetaHTMLParser(HTMLParser):
    """Minimal stdlib HTML parser extracting <title> and OpenGraph/meta tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self._title_parts: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l == "title":
            self._in_title = True
            return
        if tag_l != "meta":
            return

        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        content = attr_map.get("content", "")
        if not content:
            return

        prop = attr_map.get("property", "").lower()
        name = attr_map.get("name", "").lower()
        if prop in {"og:title", "og:description", "og:image"}:
            self.meta.setdefault(prop, content)
        elif name == "description":
            self.meta.setdefault("description", content)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)

    @property
    def title(self) -> str:
        return " ".join("".join(self._title_parts).split()).strip()


def fetch_url_metadata(url: str, timeout: float = 8.0) -> dict[str, str]:
    """Fetch `<title>`, `og:title`, `og:description`, and `og:image` from a product URL.

    Returns `{}` gracefully on invalid URLs, network errors, timeouts, or blocked pages.
    """
    cleaned = (url or "").strip()
    if not cleaned.startswith(("http://", "https://")):
        return {}

    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=_DEFAULT_HEADERS,
        ) as client:
            response = client.get(cleaned)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if content_type and "html" not in content_type and "xhtml" not in content_type:
                return {}
            html_text = response.text[:300_000]
    except Exception as exc:
        logger.info("fetch_url_metadata skipped", extra={"url": cleaned, "error": str(exc)})
        return {}

    parser = _MetaHTMLParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception as exc:
        logger.debug("HTML parse warning", extra={"url": cleaned, "error": str(exc)})

    result: dict[str, str] = {}
    if parser.title:
        result["title"] = parser.title[:300]
    if parser.meta.get("og:title"):
        result["og_title"] = parser.meta["og:title"][:300]
    og_desc = parser.meta.get("og:description") or parser.meta.get("description")
    if og_desc:
        result["og_description"] = og_desc[:600]
    if parser.meta.get("og:image"):
        result["og_image"] = parser.meta["og:image"][:500]
    return result


def _normalize_brief(brief: dict[str, Any] | str | None) -> dict[str, Any]:
    if brief is None:
        return {}
    if isinstance(brief, str):
        text = brief.strip()
        return {"notes": text} if text else {}
    return dict(brief)


def _offline_product_analysis(
    image_paths: list[Path],
    brief_dict: dict[str, Any],
    url_meta: dict[str, str],
    language: str,
) -> ProductAnalysis:
    """Deterministic fallback analysis when Gemini is unavailable or exhausted."""
    raw_name = (
        str(brief_dict.get("product_name") or brief_dict.get("name") or "").strip()
        or url_meta.get("og_title")
        or url_meta.get("title")
        or (image_paths[0].stem.replace("_", " ").replace("-", " ").title() if image_paths else "")
    )

    highlights_raw = brief_dict.get("highlights") or brief_dict.get("notes") or ""
    if isinstance(highlights_raw, list):
        highlights = [str(item).strip() for item in highlights_raw if str(item).strip()]
    else:
        highlights = [
            part.strip()
            for part in str(highlights_raw).replace(";", "\n").split("\n")
            if part.strip()
        ]

    price = str(brief_dict.get("price") or "").strip()
    audience_hint = str(brief_dict.get("target_audience") or "").strip()
    desc_hint = url_meta.get("og_description", "").strip()

    if language.lower().startswith("en"):
        product_name = raw_name or "Featured Everyday Product"
        summary_parts = [f"{product_name} designed for daily convenience and visual appeal."]
        if price:
            summary_parts.append(f"Reference price: {price}.")
        if desc_hint:
            summary_parts.append(desc_hint[:200])
        visual_features = [
            f"Clean product framing from {len(image_paths) or 1} reference visual(s)",
            "Compact, ready-to-use form factor suitable for close-up showcase",
            "Clear surface texture and practical everyday styling",
        ]
        selling_points = (
            highlights[:4]
            if highlights
            else [
                "Saves time and effort in daily routines",
                "Practical design with immediate visual quality",
                "Easy to gift or keep as an everyday essential",
            ]
        )
        if price and all(price not in sp for sp in selling_points):
            selling_points.append(f"Accessible value at {price}")
        return ProductAnalysis(
            product_name=product_name,
            product_summary=" ".join(summary_parts),
            visual_features=visual_features,
            target_audience=audience_hint or "Busy young adults looking for smart everyday picks",
            pain_points=[
                "Wasting money on products that look good online but underperform in real life",
                "Cluttered routines that need a simple, reliable upgrade",
            ],
            selling_points=selling_points,
            hook_angles=[
                f"Wait until you see how {product_name} upgrades your daily routine",
                "Three details you notice only when seeing it up close",
                "Why this compact pick is worth every penny",
            ],
            tone="authentic, practical, engaging",
        )

    product_name = raw_name or "Sản phẩm nổi bật"
    summary_parts = [f"{product_name} thiết kế gọn gàng, dễ dùng hằng ngày."]
    if price:
        summary_parts.append(f"Mức giá tham khảo: {price}.")
    if desc_hint:
        summary_parts.append(desc_hint[:200])

    visual_features = [
        f"Tổng hợp từ {len(image_paths) or 1} góc ảnh thực tế rõ nét",
        "Form dáng gọn gàng, dễ quay cận cảnh khi review",
        "Màu sắc và hoàn thiện bề mặt hài hòa, lên hình bắt mắt",
    ]
    selling_points = (
        highlights[:4]
        if highlights
        else [
            "Thiết kế thực dụng, giải quyết nhanh nhu cầu hằng ngày",
            "Hoàn thiện chỉn chu, dễ phối hợp và mang theo",
            "Phù hợp sử dụng cá nhân hoặc làm quà tặng tinh tế",
        ]
    )
    if price and all(price not in sp for sp in selling_points):
        selling_points.append(f"Giá hợp lý trong tầm {price}")

    return ProductAnalysis(
        product_name=product_name,
        product_summary=" ".join(summary_parts),
        visual_features=visual_features,
        target_audience=audience_hint or "Người trẻ bận rộn, thích đồ tiện ích và thẩm mỹ gọn gàng",
        pain_points=[
            "Mua nhầm sản phẩm nhìn ảnh đẹp nhưng thực tế dùng bất tiện",
            "Tốn thời gian tìm món đồ vừa bền vừa hợp túi tiền",
        ],
        selling_points=selling_points,
        hook_angles=[
            f"Khoan lướt qua nếu bạn đang tìm {product_name} dùng là ưng",
            "3 điểm nhìn cận cảnh mới thấy đáng tiền của món này",
            "Nhỏ gọn vậy thôi nhưng giúp gọn việc hẳn mỗi ngày",
        ],
        tone="chân thật, gần gũi, review có tâm",
    )


def analyze_product(
    image_paths: list[Path | str],
    brief: dict[str, Any] | str | None = None,
    language: str = "vi",
) -> ProductAnalysis:
    """Analyze product photos and brief with Gemini Vision, with offline fallback."""
    brief_dict = _normalize_brief(brief)
    resolved_images = [Path(p) for p in image_paths if p and Path(p).exists()]

    url_meta: dict[str, str] = {}
    url_candidate = str(
        brief_dict.get("product_url") or brief_dict.get("url") or brief_dict.get("link") or ""
    ).strip()
    if url_candidate:
        provided_meta = brief_dict.get("url_metadata")
        if isinstance(provided_meta, dict) and provided_meta:
            url_meta = {str(k): str(v) for k, v in provided_meta.items() if v}
        else:
            url_meta = fetch_url_metadata(url_candidate)

    lang_label = (
        "English" if language.lower().startswith("en") else "Vietnamese (tiếng Việt tự nhiên)"
    )
    prompt = (
        "You are a senior short-form commerce strategist and creative director.\n"
        f"Analyze the attached product image(s) and brief, then output JSON in {lang_label}.\n\n"
        "Requirements:\n"
        "- Inspect the product images carefully: list concrete observable visual_features "
        "(colors, materials, shape, packaging, details).\n"
        "- Identify a specific target_audience, realistic pain_points, "
        "high-converting selling_points, and 3 scroll-stopping hook_angles.\n"
        "- Keep copy crisp, authentic, non-spammy, and tailored for "
        "TikTok/Reels/Shorts affiliate conversion.\n\n"
        f"Product brief:\n{json.dumps(brief_dict, ensure_ascii=False, indent=2)}\n\n"
        f"URL metadata:\n{json.dumps(url_meta, ensure_ascii=False, indent=2)}\n"
    )

    try:
        return generate_structured(
            prompt=prompt,
            response_model=ProductAnalysis,
            image_paths=resolved_images or None,
        )
    except (GeminiError, Exception) as exc:
        logger.warning(
            "analyze_product falling back to deterministic offline analysis",
            extra={"error": str(exc), "image_count": len(resolved_images)},
        )
        return _offline_product_analysis(
            image_paths=resolved_images,
            brief_dict=brief_dict,
            url_meta=url_meta,
            language=language,
        )
