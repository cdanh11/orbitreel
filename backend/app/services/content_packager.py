"""Multi-platform content packaging service (YouTube, Facebook Reels/Blog, Instagram Reels, X)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from app.ai.gemini import GeminiError, collect_api_keys, generate_structured

logger = logging.getLogger(__name__)


class _YouTubePackage(BaseModel):
    title: str = Field(max_length=100)
    description: str
    tags: list[str] = Field(default_factory=list)


class _FacebookReelsPackage(BaseModel):
    hook: str
    caption: str
    hashtags: list[str] = Field(default_factory=list)


class _FacebookBlogPackage(BaseModel):
    title: str
    body: str


class _InstagramReelsPackage(BaseModel):
    caption: str
    hashtags: list[str] = Field(default_factory=list)


class _XPackage(BaseModel):
    hook_tweet: str = Field(max_length=240)
    first_reply: str


class _MultiplatformPackageSchema(BaseModel):
    youtube: _YouTubePackage
    facebook_reels: _FacebookReelsPackage
    facebook_blog: _FacebookBlogPackage
    instagram_reels: _InstagramReelsPackage
    x: _XPackage


def _resolve_recommended_platforms(content_kind: str) -> tuple[str, list[str]]:
    kind = (content_kind or "asmr").strip().lower()
    if kind == "3d_film":
        return "3d_film", ["youtube", "facebook_blog", "x"]
    if kind == "asmr":
        return "asmr", ["youtube", "facebook_reels", "instagram_reels"]
    if "3d" in kind or "film" in kind:
        return kind, ["youtube", "facebook_blog", "x"]
    return kind, ["youtube", "facebook_reels", "instagram_reels"]


def _clamp_text(text: str, max_len: int) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    trimmed = cleaned[: max_len - 1].rsplit(" ", 1)[0].strip()
    if not trimmed:
        trimmed = cleaned[: max_len - 1].strip()
    return f"{trimmed}…"


def _ensure_blog_word_range(body: str, title: str, summary: str, min_words: int = 150, max_words: int = 300) -> str:
    text = (body or "").strip()
    words = text.split()
    if len(words) < min_words:
        filler = (
            f" When we created '{title}', every detail was crafted to immerse viewers in a cohesive, "
            f"memorable atmosphere. {summary or 'From visual pacing to subtle sound design, each layer works together to tell a story without rushing.'} "
            "Many creators overlook how pacing and texture shape emotional resonance, yet those quiet moments "
            "are often what audiences replay and share with friends. Whether you are watching on a big screen "
            "after a long day or catching a quick break on mobile, we wanted this piece to feel intentional "
            "and deeply engaging from the first second to the final frame. "
            "What stood out most to you in this piece, and what should we explore next?"
        ).strip()
        while len(text.split()) < min_words:
            text = f"{text}\n\n{filler}".strip()
    words = text.split()
    if len(words) > max_words:
        text = " ".join(words[:max_words]).rstrip(",;:")
        if not text.endswith((".", "!", "?")):
            text += "."
    return text


def _build_deterministic_package(
    title: str,
    content_kind: str,
    script_or_summary: str,
    language: str,
) -> dict[str, Any]:
    clean_title = (title or "OrbitReel Release").strip()
    summary = (script_or_summary or clean_title).strip()
    is_vi = language.lower().startswith("vi")

    if content_kind == "3d_film":
        yt_title = _clamp_text(f"{clean_title} | 3D Animated Short Film", 100)
        yt_desc = (
            f"{clean_title}\n\n{summary}\n\n"
            "Crafted in 3D animation with atmospheric lighting, spatial audio, and cinematic pacing.\n"
            "Subscribe for more original 3D short films and behind-the-scenes breakdowns."
        )
        yt_tags = ["3d animation", "short film", "3d film", "cgi", "storytelling", "orbitreel"]
        fb_hook = f"Wait until you see the final scene of '{clean_title}'."
        fb_caption = f"{fb_hook}\n\n{summary[:220]}"
        fb_hashtags = ["#3DAnimation", "#ShortFilm", "#CGI", "#Storytelling"]
        blog_title = f"Behind the Story: {clean_title}"
        blog_body = (
            f"Have you ever wondered how a single frame can carry an entire world of emotion? "
            f"That question was the starting point for '{clean_title}'.\n\n"
            f"In this 3D short film, we set out to explore {summary[:240]}. "
            "Rather than relying on fast cuts or heavy exposition, we focused on lighting contrast, "
            "camera movement, and subtle environmental cues so every scene breathes naturally. "
            "Building a 3D world from scratch means every shadow, reflection, and sound effect has to earn its place. "
            "During production, we iterated on pacing and framing to make sure the tension builds organically "
            "and lands with a satisfying visual payoff at the end. Seeing viewers connect with small details "
            "hidden in the background is always the most rewarding part of sharing a film like this.\n\n"
            "If you could step inside one scene from this story, which moment would you choose and why? "
            "Share your thoughts in the comments below!"
        )
        ig_caption = f"{fb_hook}\n\n{summary[:180]}\n\nFull 3D film on YouTube."
        ig_hashtags = ["#3DFilm", "#Animation", "#DigitalArt", "#ShortFilm"]
        x_hook = _clamp_text(
            f"We built '{clean_title}' as an original 3D short film — every frame lit and paced for maximum atmosphere. Watch the opening:",
            240,
        )
        x_reply = f"Full 4K version + breakdown on YouTube. What detail did you catch first in '{clean_title}'?"
    else:
        yt_title = _clamp_text(f"{clean_title} | Deep ASMR & Ambient Soundscape", 100)
        yt_desc = (
            f"{clean_title}\n\n{summary}\n\n"
            "Put on your headphones for crisp, soothing ASMR textures and uninterrupted relaxation.\n"
            "Like & subscribe for daily calming soundscapes."
        )
        yt_tags = ["asmr", "relaxing", "ambient", "sleep", "soundscape", "orbitreel"]
        fb_hook = "Put your headphones on for the next 30 seconds." if not is_vi else "Đeo tai nghe vào và thư giãn trong 30 giây tới."
        fb_caption = f"{fb_hook}\n\n{summary[:220]}"
        fb_hashtags = ["#ASMR", "#Relaxing", "#Soundscape", "#Satisfying"]
        blog_title = f"Why {clean_title} Feels So Calming"
        blog_body = (
            f"Sometimes all it takes is ten seconds of crisp, intentional sound to quiet a noisy day. "
            f"That was our goal when designing '{clean_title}'.\n\n"
            f"This session focuses on {summary[:240]}. "
            "We layered close-mic textures with gentle ambient resonance so the audio feels warm, tactile, "
            "and never harsh on headphones. Great ASMR is all about restraint: leaving enough space between "
            "each trigger so your mind can slow down and settle into the rhythm. Whether you use this for deep focus, "
            "unwinding after work, or drifting off to sleep, every transition was balanced to stay smooth and steady "
            "from start to finish.\n\n"
            "Which texture or sound in this session gave you the strongest tingles? Let us know below!"
        )
        ig_caption = f"{fb_hook}\n\n{summary[:180]}"
        ig_hashtags = ["#ASMR", "#ASMRCommunity", "#OddlySatisfying", "#Relax"]
        x_hook = _clamp_text(
            f"Headphones recommended: '{clean_title}' — pure, unhurried ASMR textures designed to help you reset.",
            240,
        )
        x_reply = f"Full-length uninterrupted session is live on YouTube. Which sound was your favorite?"

    blog_body = _ensure_blog_word_range(blog_body, clean_title, summary)
    return {
        "youtube": {
            "title": yt_title,
            "description": yt_desc,
            "tags": yt_tags,
        },
        "facebook_reels": {
            "hook": fb_hook,
            "caption": fb_caption,
            "hashtags": fb_hashtags,
        },
        "facebook_blog": {
            "title": blog_title,
            "body": blog_body,
        },
        "instagram_reels": {
            "caption": ig_caption,
            "hashtags": ig_hashtags,
        },
        "x": {
            "hook_tweet": x_hook,
            "first_reply": x_reply,
        },
    }


def _apply_commerce_ctas(
    package: dict[str, Any],
    offer_block: dict[str, Any],
) -> dict[str, Any]:
    yt_pinned = str(offer_block.get("yt_pinned") or offer_block.get("pinned_comment") or "").strip()
    fb_pinned = str(offer_block.get("fb_pinned") or offer_block.get("pinned_comment") or "").strip()
    x_first_reply = str(offer_block.get("x_first_reply") or offer_block.get("pinned_comment") or "").strip()
    ig_bio_cta = str(offer_block.get("ig_bio_cta") or "").strip()

    if yt_pinned:
        desc = package["youtube"].get("description", "").rstrip()
        package["youtube"]["description"] = f"{desc}\n\n{yt_pinned}".strip()
        package["youtube"]["pinned_comment"] = yt_pinned

    if fb_pinned:
        fb_cap = package["facebook_reels"].get("caption", "").rstrip()
        package["facebook_reels"]["caption"] = f"{fb_cap}\n\n{fb_pinned}".strip()
        package["facebook_reels"]["pinned_comment"] = fb_pinned
        package["facebook_blog"]["pinned_comment"] = fb_pinned

    if x_first_reply:
        existing_reply = package["x"].get("first_reply", "").rstrip()
        package["x"]["first_reply"] = (
            f"{existing_reply}\n\n{x_first_reply}".strip() if existing_reply else x_first_reply
        )

    if ig_bio_cta:
        ig_cap = package["instagram_reels"].get("caption", "").rstrip()
        package["instagram_reels"]["caption"] = f"{ig_cap}\n\n{ig_bio_cta}".strip()

    package["commerce"] = {
        "yt_pinned": yt_pinned,
        "fb_pinned": fb_pinned,
        "x_first_reply": x_first_reply,
        "ig_bio_cta": ig_bio_cta,
    }
    return package


def generate_multiplatform_package(
    title: str,
    content_kind: str,
    script_or_summary: str = "",
    language: str = "en-US",
    include_commerce: bool = False,
    offer_block: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a multi-platform copy package via Gemini with deterministic fallback."""
    normalized_kind, recommended_platforms = _resolve_recommended_platforms(content_kind)
    package_data: dict[str, Any] | None = None

    if collect_api_keys():
        prompt = (
            "You are a senior social media growth strategist. Generate a multi-platform distribution package "
            f"in language '{language}' for a '{normalized_kind}' video.\n"
            f"Title: {title}\n"
            f"Summary/Script: {script_or_summary or title}\n\n"
            "Requirements:\n"
            "- youtube.title: <= 100 characters, high CTR\n"
            "- youtube.description: engaging description with clear CTA\n"
            "- youtube.tags: 5-10 relevant tags\n"
            "- facebook_reels.hook: punchy 1-line opening hook\n"
            "- facebook_reels.caption: short engaging caption\n"
            "- facebook_reels.hashtags: 3-6 hashtags\n"
            "- facebook_blog.title: compelling article/post title\n"
            "- facebook_blog.body: 150 to 300 words with an opening hook, narrative story, and closing discussion question\n"
            "- instagram_reels.caption: aesthetic, concise caption\n"
            "- instagram_reels.hashtags: 4-8 hashtags\n"
            "- x.hook_tweet: <= 240 characters, curiosity-driven hook\n"
            "- x.first_reply: engaging follow-up reply\n"
        )
        try:
            structured = generate_structured(
                prompt,
                _MultiplatformPackageSchema,
                timeout_s=30.0,
            )
            package_data = structured.model_dump()
            package_data["youtube"]["title"] = _clamp_text(package_data["youtube"]["title"], 100)
            package_data["x"]["hook_tweet"] = _clamp_text(package_data["x"]["hook_tweet"], 240)
            package_data["facebook_blog"]["body"] = _ensure_blog_word_range(
                package_data["facebook_blog"]["body"],
                title,
                script_or_summary,
            )
        except (GeminiError, Exception) as exc:
            logger.warning("Gemini packaging failed; using deterministic fallback: %s", exc)
            package_data = None

    if package_data is None:
        package_data = _build_deterministic_package(
            title=title,
            content_kind=normalized_kind,
            script_or_summary=script_or_summary,
            language=language,
        )

    package_data["recommended_platforms"] = recommended_platforms
    package_data["content_kind"] = normalized_kind
    package_data["language"] = language

    if include_commerce and offer_block:
        package_data = _apply_commerce_ctas(package_data, offer_block)

    return package_data
