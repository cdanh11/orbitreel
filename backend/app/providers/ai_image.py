"""Provider AI Image fallback miễn phí qua Pollinations.ai."""

import hashlib
import logging
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image

logger = logging.getLogger(__name__)

POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"


def generate_gemini_image(
    prompt: str,
    dest_dir: Path,
    aspect_ratio: str = "9:16",
    filename: str | None = None,
) -> Path | None:
    """Generate a 2D illustration via Gemini/Imagen API (`GEMINI_API_KEY` rotation)."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return None
    try:
        from google import genai

        from app.ai.gemini import collect_api_keys
    except Exception:
        return None

    keys = collect_api_keys()
    if not keys:
        return None

    dest_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(f"gem:{clean_prompt}:{aspect_ratio}".encode()).hexdigest()[:12]
    dest_path = dest_dir / (filename or f"gemini_{digest}.jpg")
    if dest_path.exists() and dest_path.stat().st_size > 0:
        try:
            with Image.open(dest_path) as existing:
                existing.verify()
            return dest_path
        except Exception:
            dest_path.unlink(missing_ok=True)

    ratio = "16:9" if aspect_ratio == "16:9" else "3:4"
    for api_key in keys:
        try:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_images(
                model="imagen-3.0-generate-002",
                prompt=clean_prompt,
                config={"number_of_images": 1, "aspect_ratio": ratio},
            )
            gen_imgs = getattr(resp, "generated_images", None) or []
            if gen_imgs:
                img_obj = getattr(gen_imgs[0], "image", None)
                raw = getattr(img_obj, "image_bytes", None)
                if raw:
                    with Image.open(BytesIO(raw)) as verified:
                        verified.verify()
                    with Image.open(BytesIO(raw)) as opened:
                        opened.convert("RGB").save(dest_path, format="JPEG", quality=92)
                    logger.info("Đã tạo ảnh AI qua Imagen: %s", dest_path)
                    return dest_path
        except Exception as exc:
            logger.debug("Gemini Imagen attempt skipped (%s): %s", clean_prompt[:30], exc)
            continue
    return None


def generate_ai_image(
    prompt: str,
    dest_dir: Path,
    width: int = 1080,
    height: int = 1920,
    filename: str | None = None,
    seed: int | None = None,
    timeout: float = 20.0,
) -> Path | None:
    """Tạo ảnh AI qua Pollinations; kiểm tra hợp lệ bằng PIL.Image.verify(), trả None nếu lỗi."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return None

    dest_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(f"{clean_prompt}:{width}x{height}:{seed}".encode()).hexdigest()[:12]
    target_name = filename or f"ai_{digest}.jpg"
    dest_path = dest_dir / target_name

    if dest_path.exists() and dest_path.stat().st_size > 0:
        try:
            with Image.open(dest_path) as existing:
                existing.verify()
            return dest_path
        except Exception:
            dest_path.unlink(missing_ok=True)

    encoded_prompt = quote(clean_prompt, safe="")
    url = f"{POLLINATIONS_BASE_URL}/{encoded_prompt}"
    params: dict[str, str | int] = {
        "width": width,
        "height": height,
        "nologo": "true",
    }
    if seed is not None:
        params["seed"] = seed

    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, params=params)
            if resp.status_code != 200 or not resp.content:
                logger.warning(
                    "Pollinations trả HTTP %s cho prompt '%s'", resp.status_code, clean_prompt[:40]
                )
                return None

        raw = resp.content
        with Image.open(BytesIO(raw)) as img:
            img.verify()

        with Image.open(BytesIO(raw)) as img:
            rgb = img.convert("RGB")
            rgb.save(dest_path, format="JPEG", quality=92)
        logger.info("Đã tạo ảnh AI fallback: %s", dest_path)
        return dest_path
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        logger.warning("AI image fallback thất bại (%s): %s", clean_prompt[:40], exc)
        return None
