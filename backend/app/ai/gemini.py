"""Gemini Interactions API client with key rotation, model fallback, and Vision encoding."""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types as genai_types
from PIL import Image, ImageOps
from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_DEPRECATED_PREFIXES = ("gemini-2.5-", "gemini-2.0-", "gemini-1.5-")
_DEFAULT_PRIMARY_MODEL = "gemini-4-hydrogen"
_DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite"
_EXTRA_FALLBACK_MODEL = "gemini-3.1-flash-lite"
_MAX_IMAGE_EDGE = 1024
_MODEL_COOLDOWN_SECONDS = 120.0
_PRIMARY_FALLBACK_TIMEOUT_CAP_S = 25.0
_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}


class GeminiError(RuntimeError):
    """Raised when Gemini cannot complete a structured generation request."""


def collect_api_keys() -> list[str]:
    """Collect deduplicated Gemini API keys from `GEMINI_API_KEY` and `GEMINI_API_KEYS`."""
    settings = get_settings()
    raw_candidates: list[str] = []
    primary = (getattr(settings, "gemini_api_key", "") or "").strip()
    if primary:
        raw_candidates.append(primary)
    extra = (getattr(settings, "gemini_api_keys", "") or "").strip()
    if extra:
        raw_candidates.extend(part.strip() for part in extra.split(",") if part.strip())

    seen: set[str] = set()
    keys: list[str] = []
    for key in raw_candidates:
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def collect_models() -> list[str]:
    """Return ordered list of allowed Gemini models (primary -> fallback -> lite)."""
    settings = get_settings()
    candidates = [
        (getattr(settings, "gemini_model", "") or _DEFAULT_PRIMARY_MODEL).strip(),
        (getattr(settings, "gemini_fallback_model", "") or _DEFAULT_FALLBACK_MODEL).strip(),
        _EXTRA_FALLBACK_MODEL,
    ]
    seen: set[str] = set()
    models: list[str] = []
    for model in candidates:
        if not model or model in seen:
            continue
        if model.startswith(_DEPRECATED_PREFIXES):
            logger.warning("Skipping deprecated Gemini model", extra={"model": model})
            continue
        seen.add(model)
        models.append(model)
    return models or [_DEFAULT_PRIMARY_MODEL, _DEFAULT_FALLBACK_MODEL]


def encode_image_for_gemini(
    image_path: Path | str, max_edge: int = _MAX_IMAGE_EDGE
) -> dict[str, str]:
    """Resize an image to at most `max_edge` px JPEG and return an Interactions API image part."""
    path = Path(image_path)
    with Image.open(path) as opened:
        transposed = ImageOps.exif_transpose(opened)
        if transposed.mode in ("RGBA", "LA") or (
            transposed.mode == "P" and "transparency" in transposed.info
        ):
            rgba = transposed.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, (255, 255, 255))
            canvas.paste(rgba, mask=rgba.split()[3])
            rgb = canvas
        elif transposed.mode != "RGB":
            rgb = transposed.convert("RGB")
        else:
            rgb = transposed.copy()

    rgb.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=85, optimize=True)
    b64_str = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"type": "image", "mime_type": "image/jpeg", "data": b64_str}


def build_interaction_input(
    prompt: str,
    image_paths: list[Path | str] | None = None,
) -> str | list[dict[str, str]]:
    """Build text-only or multimodal Interactions API `input` payload."""
    if not image_paths:
        return prompt

    parts: list[dict[str, str]] = []
    for raw_path in image_paths:
        path = Path(raw_path)
        if not path.exists():
            logger.warning("Skipping missing image for Gemini input", extra={"path": str(path)})
            continue
        try:
            parts.append(encode_image_for_gemini(path))
        except Exception as exc:
            logger.warning(
                "Failed to encode image for Gemini",
                extra={"path": str(path), "error": str(exc)},
            )

    if not parts:
        return prompt
    parts.append({"type": "text", "text": prompt})
    return parts


def _extract_response_text(interaction: Any) -> str:
    """Extract text content from an Interactions API response object."""
    output_text = getattr(interaction, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    steps = getattr(interaction, "steps", None)
    if isinstance(steps, list):
        chunks: list[str] = []
        for step in steps:
            if getattr(step, "type", None) != "model_output":
                continue
            for item in getattr(step, "content", None) or []:
                if getattr(item, "type", None) == "text":
                    text = getattr(item, "text", None)
                    if isinstance(text, str) and text:
                        chunks.append(text)
        if chunks:
            return "".join(chunks).strip()

    outputs = getattr(interaction, "outputs", None)
    if isinstance(outputs, list):
        chunks = [
            getattr(item, "text", "")
            for item in outputs
            if getattr(item, "type", None) == "text" and getattr(item, "text", None)
        ]
        if chunks:
            return "".join(chunks).strip()

    return ""


def _parse_structured_text[T: BaseModel](raw_text: str, response_model: type[T]) -> T:
    """Parse JSON response into `response_model`, stripping markdown fences if present."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise GeminiError("Empty response text from Gemini")

    try:
        return response_model.model_validate_json(cleaned)
    except Exception:
        pass

    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1).strip()
        try:
            return response_model.model_validate_json(candidate)
        except Exception:
            cleaned = candidate

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        snippet = cleaned[start : end + 1]
        data = json.loads(snippet)
        return response_model.model_validate(data)

    raise GeminiError(f"Could not parse valid JSON for {response_model.__name__}")


def _is_retryable_error(exc: Exception) -> bool:
    """Return True when an error warrants rotating API key or falling back to another model."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in {401, 403, 404, 429, 500, 502, 503, 504}:
        return True
    msg = str(exc).lower()
    retry_markers = (
        "429",
        "quota",
        "resource_exhausted",
        "rate limit",
        "too many requests",
        "timeout",
        "timed out",
        "unavailable",
        "overloaded",
        "internal",
        "503",
        "502",
        "500",
        "api key",
        "permission",
        "not found",
        "connection",
    )
    return any(marker in msg for marker in retry_markers)


def _is_timeout_error(exc: Exception) -> bool:
    """Return True when an exception indicates an HTTP/API timeout."""
    if isinstance(exc, TimeoutError):
        return True
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return True
    msg = str(exc).lower()
    return "timeout" in msg or "timed out" in msg


def _build_genai_client(api_key: str, timeout_s: float | None = None) -> Any:
    """Create a `genai.Client` with SDK retries disabled when supported."""
    try:
        http_opts_kwargs: dict[str, Any] = {
            "retry_options": genai_types.HttpRetryOptions(attempts=1),
        }
        if timeout_s is not None and timeout_s > 0:
            http_opts_kwargs["timeout"] = int(max(1000, timeout_s * 1000))
        return genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(**http_opts_kwargs),
        )
    except TypeError:
        return genai.Client(api_key=api_key)


def _run_gemini_with_retry[T](
    prompt: str,
    *,
    parser: Callable[[str], T],
    image_paths: list[Path | str] | None = None,
    response_format: dict[str, Any] | None = None,
    timeout_s: float = 60.0,
) -> T:
    """Execute Gemini Interactions API with key rotation and model fallback."""
    keys = collect_api_keys()
    if not keys:
        raise GeminiError("No Gemini API key configured (GEMINI_API_KEY / GEMINI_API_KEYS)")

    models = collect_models()
    now = time.monotonic()
    active_models = [m for m in models if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
    if not active_models:
        active_models = models

    input_payload = build_interaction_input(prompt, image_paths=image_paths)

    last_error: Exception | None = None
    for model_idx, model in enumerate(active_models):
        has_fallback = model_idx + 1 < len(active_models)
        attempt_timeout_s = (
            min(timeout_s, _PRIMARY_FALLBACK_TIMEOUT_CAP_S)
            if (model_idx == 0 and has_fallback)
            else timeout_s
        )
        for key_idx, api_key in enumerate(keys):
            try:
                client = _build_genai_client(api_key, timeout_s=attempt_timeout_s)
                create_kwargs: dict[str, Any] = {
                    "model": model,
                    "input": input_payload,
                    "store": False,
                    "timeout": attempt_timeout_s,
                }
                if response_format is not None:
                    create_kwargs["response_format"] = response_format

                interaction = client.interactions.create(**create_kwargs)
                errors = getattr(interaction, "errors", None)
                if errors and not getattr(interaction, "output_text", None):
                    raise GeminiError(f"Interaction returned errors: {errors}")

                raw_text = _extract_response_text(interaction)
                return parser(raw_text)
            except Exception as exc:
                last_error = exc
                timed_out = _is_timeout_error(exc)
                logger.warning(
                    "Gemini attempt failed",
                    extra={
                        "model": model,
                        "key_index": key_idx,
                        "retryable": _is_retryable_error(exc),
                        "timed_out": timed_out,
                        "error": str(exc)[:300],
                    },
                )
                if timed_out:
                    _MODEL_COOLDOWN_UNTIL[model] = time.monotonic() + _MODEL_COOLDOWN_SECONDS
                    if has_fallback:
                        break
                continue

    raise GeminiError(
        f"All Gemini keys and fallback models exhausted: {last_error}"
    ) from last_error


def generate_structured[T: BaseModel](
    prompt: str,
    response_model: type[T],
    image_paths: list[Path | str] | None = None,
    timeout_s: float = 60.0,
) -> T:
    """Generate a structured Pydantic response via Gemini Interactions API."""
    response_format = {
        "type": "text",
        "mime_type": "application/json",
        "schema": response_model.model_json_schema(),
    }
    return _run_gemini_with_retry(
        prompt,
        parser=lambda raw_text: _parse_structured_text(raw_text, response_model),
        image_paths=image_paths,
        response_format=response_format,
        timeout_s=timeout_s,
    )


def generate_text(
    prompt: str,
    image_paths: list[Path | str] | None = None,
    timeout_s: float = 120.0,
) -> str:
    """Generate plain text or code via Gemini Interactions API without structured schema."""

    def _parse_plain_text(raw_text: str) -> str:
        cleaned = raw_text.strip()
        if not cleaned:
            raise GeminiError("Empty response text from Gemini")
        return cleaned

    return _run_gemini_with_retry(
        prompt,
        parser=_parse_plain_text,
        image_paths=image_paths,
        response_format=None,
        timeout_s=timeout_s,
    )
