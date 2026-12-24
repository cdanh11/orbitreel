"""Tests for full-bleed 9:16 framing, Wikimedia providers, query relaxation, and dynamic audio."""

import io
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from PIL import Image

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models import Music
from app.providers import audio_providers, sourcing, wikimedia
from app.render.scene_pipeline import _render_scene_clip, get_aspect_profile
from app.services import studio


def _make_jpeg_bytes(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG", quality=95)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _block_real_network(monkeypatch):
    monkeypatch.setattr(
        httpx.HTTPTransport,
        "handle_request",
        Mock(side_effect=AssertionError("Network forbidden in unit tests")),
    )


def _patch_httpx_client(monkeypatch, module, handler):
    client_cls = httpx.Client
    monkeypatch.setattr(
        module.httpx,
        "Client",
        lambda **kwargs: client_cls(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_relax_queries_progressive_and_dynamic():
    q_healing = sourcing._relax_queries(
        "pouring herbal tea sunlight", content_type="healing_random"
    )
    assert q_healing[0] == "pouring herbal tea sunlight"
    assert q_healing[1] == "pouring herbal"
    assert q_healing[2] == "pouring"
    assert len(q_healing) >= 4
    assert "nature calm minimal" not in q_healing

    q_product = sourcing._relax_queries(
        "the ceramic mug with wooden lid", content_type="product_affiliate"
    )
    assert q_product[1] == "ceramic mug"
    assert q_product[2] == "ceramic"


def test_wikimedia_image_and_video_providers(monkeypatch, tmp_path):
    img_bytes = _make_jpeg_bytes(900, 1400, (30, 140, 80))

    def handler(request: httpx.Request) -> httpx.Response:
        if "commons.wikimedia.org" in str(request.url):
            gsr = request.url.params.get("gsrsearch", "")
            if "filetype:bitmap" in gsr:
                return httpx.Response(
                    200,
                    json={
                        "query": {
                            "pages": {
                                "101": {
                                    "pageid": 101,
                                    "imageinfo": [
                                        {
                                            "url": "https://upload.wikimedia.org/img_101.jpg",
                                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Img101.jpg",
                                            "width": 1000,
                                            "height": 1500,
                                            "mime": "image/jpeg",
                                            "extmetadata": {
                                                "LicenseShortName": {"value": "CC0"},
                                                "Artist": {"value": "<span>NatureUser</span>"},
                                            },
                                        }
                                    ],
                                },
                                "102": {
                                    "pageid": 102,
                                    "imageinfo": [
                                        {
                                            "url": "https://upload.wikimedia.org/img_nc.jpg",
                                            "width": 1000,
                                            "height": 1500,
                                            "mime": "image/jpeg",
                                            "extmetadata": {
                                                "LicenseShortName": {"value": "CC-BY-NC-SA 4.0"},
                                            },
                                        }
                                    ],
                                },
                            }
                        }
                    },
                )
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "201": {
                                "pageid": 201,
                                "imageinfo": [
                                    {
                                        "url": "https://upload.wikimedia.org/vid_201.webm",
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Vid201.webm",
                                        "width": 720,
                                        "height": 1280,
                                        "size": 2_000_000,
                                        "duration": 14.5,
                                        "mime": "video/webm",
                                        "extmetadata": {
                                            "LicenseShortName": {"value": "CC-BY-4.0"},
                                        },
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if str(request.url).endswith("img_101.jpg"):
            return httpx.Response(200, content=img_bytes)
        if str(request.url).endswith("vid_201.webm"):
            return httpx.Response(200, content=b"fake-webm-bytes")
        return httpx.Response(404)

    _patch_httpx_client(monkeypatch, wikimedia, handler)

    img_p = wikimedia.WikimediaImageProvider()
    imgs = img_p.search("mountain stream", orientation="vertical")
    assert len(imgs) == 1  # NC license skipped
    assert imgs[0].source_id == "101"
    saved_img, lic, attr = img_p.download(imgs[0], tmp_path)
    assert saved_img.exists()
    assert lic == "CC0"
    assert "NatureUser" in attr

    vid_p = wikimedia.WikimediaVideoProvider()
    vids = vid_p.search("mountain stream", orientation="vertical")
    assert len(vids) == 1
    assert vids[0].source_id == "201"
    saved_vid = vid_p.download(vids[0], tmp_path)
    assert saved_vid.exists()


def test_fetch_dynamic_audio_and_music_endpoint(client, session, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "music_dir", tmp_path / "music")

    def fake_search_wikimedia(query: str, limit: int = 8):
        return [
            {
                "url": "https://upload.wikimedia.org/stream.ogg",
                "title": "Mountain Creek Stream",
                "license": "CC0",
                "source": "wikimedia",
            }
        ]

    monkeypatch.setattr(audio_providers, "_search_freesound_audio", lambda *_a, **_kw: [])
    monkeypatch.setattr(audio_providers, "_search_wikimedia_audio", fake_search_wikimedia)
    monkeypatch.setattr(audio_providers, "_search_openverse_audio", lambda *_a, **_kw: [])

    def fake_download_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"fake-ogg-bytes")

    _patch_httpx_client(monkeypatch, audio_providers, fake_download_handler)

    def fake_transcode(_src: Path, mp3_path: Path, max_duration_s: float = 90.0) -> float:
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        mp3_path.write_bytes(b"ID3-mock-mp3")
        return 32.5

    monkeypatch.setattr(audio_providers, "_transcode_to_mp3", fake_transcode)

    resp = client.post(
        "/api/music/fetch",
        json={"query": "mountain stream water", "mood": "healing", "limit": 1},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["added"] == 1
    assert data["tracks"][0]["mood"] == "healing"
    assert data["tracks"][0]["license"] == "CC0"
    assert session.query(Music).count() == 1


def test_infer_audio_query_and_dynamic_studio_pick(session, monkeypatch, tmp_path):
    assert "stream" in studio._infer_audio_query("healing", theme="Suối chảy rừng xanh")
    assert "rain" in studio._infer_audio_query("healing", theme="Mưa đêm bên hiên")
    assert "ocean" in studio._infer_audio_query("healing", theme="Hoàng hôn biển lặng")

    fake_mp3 = tmp_path / "healing" / "wikimedia_stream.mp3"
    fake_mp3.parent.mkdir(parents=True, exist_ok=True)
    fake_mp3.write_bytes(b"mp3")

    monkeypatch.setattr(
        studio,
        "fetch_dynamic_audio",
        lambda **_kw: [
            audio_providers.DownloadedAudio(
                path=fake_mp3,
                title="Forest Brook",
                mood="healing",
                duration_s=38.0,
                license="CC0",
                source="wikimedia",
            )
        ],
    )
    picked = studio._pick_studio_music(session, "healing", theme="Suối chảy rừng xanh")
    assert picked is not None
    assert picked.title == "Forest Brook"
    assert picked.mood == "healing"


def test_full_bleed_9_16_image_framing_has_no_blurred_border(tmp_path):
    ffmpeg_bin = get_settings().resolve_ffmpeg()
    if not ffmpeg_bin.exists():
        pytest.skip("ffmpeg not installed")

    # Bright 1600x1200 image; all 9:16 corners must stay bright, not dark blurred borders
    src_img = tmp_path / "bright_photo.jpg"
    Image.new("RGB", (1600, 1200), color=(235, 130, 60)).save(src_img, format="JPEG", quality=95)

    scene = SimpleNamespace(
        asset_path=str(src_img),
        visual_type="stock_image",
        motion_effect="zoom_in",
        overlay_badge=None,
    )
    profile = get_aspect_profile("9:16")
    clip_path = _render_scene_clip(
        scene=scene,
        index=0,
        duration_s=2.0,
        profile=profile,
        fps=24,
        accent_color="#3fb950",
        tmp_dir=tmp_path,
    )

    info = ff.probe(clip_path)
    assert info.width == 1080
    assert info.height == 1920

    frame_jpg = tmp_path / "frame_check.jpg"
    subprocess.run(
        [
            str(ffmpeg_bin),
            "-hide_banner",
            "-y",
            "-ss",
            "0.5",
            "-i",
            str(clip_path),
            "-vframes",
            "1",
            str(frame_jpg),
        ],
        check=True,
        capture_output=True,
    )
    with Image.open(frame_jpg) as frame:
        assert frame.size == (1080, 1920)
        # Top-left corner (20, 20) and bottom-right corner (1060, 1900) must have the bright image,
        # NOT dark blurred borders!
        tl = frame.getpixel((20, 20))
        br = frame.getpixel((1060, 1900))
        center = frame.getpixel((540, 960))
        assert tl[0] > 180 and br[0] > 180 and center[0] > 180
