"""Grounded web research provider using Wikipedia and DuckDuckGo APIs."""

from __future__ import annotations

import html
import logging
import re
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[?!.,:;\"'()\[\]{}«»“”‘’…/\\|]+")
_USER_AGENT = "OrbitReel-Research/1.0 (https://localhost; grounded-fact-check)"

_STOPWORDS: frozenset[str] = frozenset(
    {
        # Vietnamese question & filler words
        "vì", "sao", "tại", "như", "thế", "nào", "làm", "có", "thật", "không",
        "bằng", "cách", "lại", "bị", "được", "là", "của", "ở", "trong", "về",
        "khi", "gì", "đâu", "ai", "mà", "thì", "những", "các", "một", "hai",
        "ba", "rất", "quá", "lắm", "nhất", "chỉ", "với", "cho", "từ", "đến",
        "cũng", "đã", "đang", "sẽ", "vậy", "nhỉ", "hả", "à", "bí", "ẩn",
        # English question & filler words
        "why", "how", "what", "when", "where", "who", "which", "did", "does",
        "do", "is", "are", "was", "were", "have", "has", "had", "the", "a",
        "an", "of", "in", "on", "to", "for", "such", "really", "actually",
        "can", "could", "would", "should",
    }
)


class ResearchSource(BaseModel):
    title: str
    url: str
    snippet: str
    provider: str


class GroundedResearchBundle(BaseModel):
    topic: str
    language: str
    sources: list[ResearchSource] = Field(default_factory=list)
    summary_context: str = ""


def _clean_text(raw: str) -> str:
    text = html.unescape(raw or "")
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def _normalize_lang(language: str) -> str:
    code = (language or "vi").strip().lower().split("-")[0]
    if len(code) == 2 and code.isalpha():
        return code
    return "en"


def _search_wikipedia(
    client: httpx.Client,
    lang: str,
    topic: str,
    limit: int,
) -> list[ResearchSource]:
    if limit <= 0:
        return []
    sources: list[ResearchSource] = []
    search_url = f"https://{lang}.wikipedia.org/w/api.php"
    try:
        resp = client.get(
            search_url,
            params={
                "action": "query",
                "list": "search",
                "srsearch": topic,
                "srlimit": max(1, min(limit, 8)),
                "format": "json",
            },
        )
        resp.raise_for_status()
        payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Wikipedia search (%s) failed for %r: %s", lang, topic, exc)
        return sources

    hits = payload.get("query", {}).get("search", [])
    if not isinstance(hits, list):
        return sources

    for hit in hits[:limit]:
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        fallback_snippet = _clean_text(str(hit.get("snippet") or ""))
        encoded_title = quote(title.replace(" ", "_"), safe="")
        page_url = f"https://{lang}.wikipedia.org/wiki/{encoded_title}"
        snippet = fallback_snippet

        summary_url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{encoded_title}"
        try:
            s_resp = client.get(summary_url)
            if s_resp.status_code == 200:
                s_data = s_resp.json()
                extract = _clean_text(str(s_data.get("extract") or ""))
                if extract:
                    snippet = extract
                desktop_url = (
                    s_data.get("content_urls", {}).get("desktop", {}).get("page")
                )
                if isinstance(desktop_url, str) and desktop_url.strip():
                    page_url = desktop_url.strip()
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("Wikipedia summary (%s) fallback for %r: %s", lang, title, exc)

        if not snippet:
            continue
        sources.append(
            ResearchSource(
                title=title,
                url=page_url,
                snippet=snippet[:600],
                provider=f"wikipedia:{lang}",
            )
        )
    return sources


def _search_duckduckgo(
    client: httpx.Client,
    topic: str,
    limit: int,
) -> list[ResearchSource]:
    if limit <= 0:
        return []
    sources: list[ResearchSource] = []
    try:
        resp = client.get(
            "https://api.duckduckgo.com/",
            params={
                "q": topic,
                "format": "json",
                "no_html": "1",
                "skip_disambig": "1",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("DuckDuckGo Instant Answer failed for %r: %s", topic, exc)
        return sources

    abstract = _clean_text(str(data.get("AbstractText") or ""))
    abstract_url = str(data.get("AbstractURL") or "").strip()
    heading = _clean_text(str(data.get("Heading") or "")) or topic
    if abstract:
        sources.append(
            ResearchSource(
                title=heading,
                url=abstract_url or f"https://duckduckgo.com/?q={quote(topic)}",
                snippet=abstract[:600],
                provider="duckduckgo",
            )
        )

    related = data.get("RelatedTopics", [])
    if isinstance(related, list):
        for item in related:
            if len(sources) >= limit:
                break
            if not isinstance(item, dict):
                continue
            text = _clean_text(str(item.get("Text") or ""))
            first_url = str(item.get("FirstURL") or "").strip()
            if text and first_url:
                item_title = text.split(" - ", 1)[0][:80].strip() or heading
                sources.append(
                    ResearchSource(
                        title=item_title,
                        url=first_url,
                        snippet=text[:600],
                        provider="duckduckgo",
                    )
                )
    return sources[:limit]


def _extract_keyword_queries(topic: str) -> list[str]:
    """Build shorter entity/keyword fallback queries from conversational titles."""
    stripped = _WS_RE.sub(" ", _PUNCT_RE.sub(" ", topic)).strip()
    if not stripped:
        return []

    raw_tokens = stripped.split(" ")
    keywords = [t for t in raw_tokens if t.lower() not in _STOPWORDS]
    if not keywords:
        keywords = raw_tokens

    candidates: list[str] = []

    # 1. All meaningful keywords joined
    if len(keywords) >= 2:
        candidates.append(" ".join(keywords))

    # 2. Leading 2-3 keyword phrases (often captures subject like "khủng long T-Rex")
    if len(keywords) >= 3:
        candidates.append(" ".join(keywords[:3]))
    if len(keywords) >= 2:
        candidates.append(" ".join(keywords[:2]))

    # 3. Proper-noun / hyphenated / alphanumeric entity tokens (e.g. "T-Rex", "Quảng Ngãi")
    entity_tokens = [
        t for t in keywords if ("-" in t or any(c.isdigit() for c in t) or t[0].isupper())
    ]
    if len(entity_tokens) >= 2:
        candidates.append(" ".join(entity_tokens[:3]))
    for tok in entity_tokens:
        if len(tok) >= 3:
            candidates.append(tok)

    # Deduplicate preserving order, excluding exact match to original topic
    norm_orig = topic.lower()
    seen: set[str] = {norm_orig}
    unique: list[str] = []
    for q in candidates:
        qn = q.strip()
        if not qn or qn.lower() in seen:
            continue
        seen.add(qn.lower())
        unique.append(qn)
    return unique[:5]


def _build_summary_context(sources: list[ResearchSource], max_chars: int = 2200) -> str:
    if not sources:
        return ""
    lines: list[str] = []
    used = 0
    for idx, src in enumerate(sources, start=1):
        entry = f"[{idx}] {src.title}: {src.snippet}"
        sep = 1 if lines else 0
        if used + sep + len(entry) <= max_chars:
            lines.append(entry)
            used += sep + len(entry)
        else:
            remaining = max_chars - used - sep
            if remaining > 40:
                lines.append(entry[: remaining - 3].rstrip() + "...")
            break
    return "\n".join(lines)[:max_chars]


def fetch_grounded_facts(
    topic: str,
    language: str = "vi",
    max_sources: int = 4,
    timeout_s: float = 10.0,
) -> GroundedResearchBundle:
    """Fetch grounded factual snippets for a topic from Wikipedia and DuckDuckGo."""
    clean_topic = _WS_RE.sub(" ", (topic or "").strip())
    lang = _normalize_lang(language)
    cap = max(1, min(int(max_sources), 10))
    timeout = max(1.0, float(timeout_s))

    if not clean_topic:
        return GroundedResearchBundle(topic="", language=lang, sources=[], summary_context="")

    collected: list[ResearchSource] = []
    seen_urls: set[str] = set()

    def _add_unique(items: list[ResearchSource]) -> None:
        for src in items:
            key = src.url.lower()
            if key in seen_urls:
                continue
            seen_urls.add(key)
            collected.append(src)
            if len(collected) >= cap:
                break

    with httpx.Client(
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        _add_unique(_search_wikipedia(client, lang, clean_topic, cap))

        if lang != "en" and len(collected) < 2 and len(collected) < cap:
            _add_unique(_search_wikipedia(client, "en", clean_topic, cap - len(collected)))

        # Keyword-extraction fallback for conversational question titles
        if len(collected) < 2 and len(collected) < cap:
            for kw_query in _extract_keyword_queries(clean_topic):
                if len(collected) >= cap or len(collected) >= 2:
                    break
                _add_unique(_search_wikipedia(client, lang, kw_query, cap - len(collected)))
                if lang != "en" and len(collected) < 2 and len(collected) < cap:
                    _add_unique(_search_wikipedia(client, "en", kw_query, cap - len(collected)))

        if len(collected) < cap:
            _add_unique(_search_duckduckgo(client, clean_topic, cap - len(collected)))
            if len(collected) < 2 and len(collected) < cap:
                for kw_query in _extract_keyword_queries(clean_topic)[:2]:
                    if len(collected) >= cap:
                        break
                    _add_unique(_search_duckduckgo(client, kw_query, cap - len(collected)))

    final_sources = collected[:cap]
    summary_context = _build_summary_context(final_sources, max_chars=2200)
    return GroundedResearchBundle(
        topic=clean_topic,
        language=lang,
        sources=final_sources,
        summary_context=summary_context,
    )
