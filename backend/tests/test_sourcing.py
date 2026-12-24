"""Unit tests cho hệ thống tìm kiếm/tải tài nguyên, SFX và thư viện nhạc."""

import io
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models import Channel, Clip, ProductionProject, ProjectScene, SceneVisualType
from app.providers import ai_image, openverse, pixabay_image, sourcing
from app.providers.base import ClipCandidate, ProviderError
from app.services import audio_library
from app.services.sfx import SFX_NAMES, ensure_default_sfx


def _make_jpeg_bytes(width: int = 800, height: int = 1200, color=(40, 120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def _make_wav_bytes(duration_s: float = 1.0, sample_rate: int = 22050) -> bytes:
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_s)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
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


def _create_project(session, aspect_ratio: str = "9:16", input_assets=None) -> ProductionProject:
    channel = Channel(name="Test Channel", slug=f"test-ch-{aspect_ratio}")
    session.add(channel)
    session.flush()
    project = ProductionProject(
        channel_id=channel.id,
        title="Dự án test",
        content_type="product_affiliate",
        aspect_ratio=aspect_ratio,
        input_assets=input_assets or [],
    )
    session.add(project)
    session.flush()
    return project


def test_pixabay_image_search_and_download(monkeypatch, tmp_path):
    monkeypatch.setattr(
        pixabay_image,
        "get_settings",
        lambda: SimpleNamespace(pixabay_api_key="test-key"),
    )
    img_bytes = _make_jpeg_bytes(900, 1600)
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if "pixabay.com/api/" in str(request.url):
            assert request.url.params["orientation"] == "vertical"
            assert request.url.params["min_width"] == "720"
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 100,
                            "pageURL": "https://pixabay.com/photos/100",
                            "largeImageURL": "https://cdn.pixabay.com/photo/small.jpg",
                            "imageWidth": 500,
                            "imageHeight": 900,
                            "user": "tiny_user",
                        },
                        {
                            "id": 200,
                            "pageURL": "https://pixabay.com/photos/200",
                            "largeImageURL": "https://cdn.pixabay.com/photo/forest.jpg",
                            "imageWidth": 1080,
                            "imageHeight": 1920,
                            "user": "nature_pro",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=img_bytes)

    _patch_httpx_client(monkeypatch, pixabay_image, handler)
    provider = pixabay_image.PixabayImageProvider()
    candidates = provider.search("forest", orientation="portrait", per_page=5)
    assert len(candidates) == 1
    assert candidates[0].source_id == "200"

    path, lic, attr = provider.download(candidates[0], tmp_path)
    assert path.exists()
    assert lic == "Pixabay Content License"
    assert attr == "nature_pro"


def test_openverse_image_search_and_download(monkeypatch, tmp_path):
    img_bytes = _make_jpeg_bytes(1080, 1350)

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org" in str(request.url):
            assert request.url.params["license_type"] == "commercial,modification"
            assert request.url.params["aspect_ratio"] == "tall"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "low-res",
                            "url": "https://img.example.com/low.jpg",
                            "width": 300,
                            "height": 400,
                            "license": "cc0",
                        },
                        {
                            "id": "good-1",
                            "url": "https://img.example.com/good.jpg",
                            "foreign_landing_url": "https://openverse.org/image/good-1",
                            "width": 1080,
                            "height": 1350,
                            "license": "by",
                            "license_version": "4.0",
                            "creator": "Alice",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=img_bytes)

    _patch_httpx_client(monkeypatch, openverse, handler)
    provider = openverse.OpenverseImageProvider()
    cands = provider.search("calm river", orientation="vertical")
    assert len(cands) == 1
    assert cands[0].license == "CC BY 4.0"

    path, lic, attr = provider.download(cands[0], tmp_path)
    assert path.exists()
    assert lic == "CC BY 4.0"
    assert "Alice" in attr


def test_ai_image_validates_and_handles_failures(monkeypatch, tmp_path):
    valid_bytes = _make_jpeg_bytes(720, 1280)

    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert "image.pollinations.ai/prompt/" in str(request.url)
        return httpx.Response(200, content=valid_bytes)

    _patch_httpx_client(monkeypatch, ai_image, ok_handler)
    ok_path = ai_image.generate_ai_image("serene forest mist", tmp_path, filename="ok.jpg")
    assert ok_path is not None and ok_path.exists()

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-an-image")

    _patch_httpx_client(monkeypatch, ai_image, bad_handler)
    assert ai_image.generate_ai_image("bad image", tmp_path, filename="bad.jpg") is None

    def err_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    _patch_httpx_client(monkeypatch, ai_image, err_handler)
    assert ai_image.generate_ai_image("timeout image", tmp_path, filename="to.jpg") is None


def test_sourcing_preserves_existing_and_picks_product_images(session, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path)
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")

    img0 = tmp_path / "p0.jpg"
    img1 = tmp_path / "p1.jpg"
    img0.write_bytes(_make_jpeg_bytes(800, 800, (10, 20, 30)))
    img1.write_bytes(_make_jpeg_bytes(800, 800, (40, 50, 60)))

    custom_clip = tmp_path / "flow_clip.mp4"
    custom_clip.write_bytes(b"fake-mp4-data")

    project = _create_project(session, input_assets=[str(img0), str(img1)])
    s0 = ProjectScene(
        project_id=project.id,
        scene_index=0,
        visual_type=SceneVisualType.AI_VIDEO_SLOT.value,
        asset_path=str(custom_clip),
        asset_source="google_flow",
        asset_license="User Owned",
    )
    s1 = ProjectScene(
        project_id=project.id,
        scene_index=1,
        visual_type=SceneVisualType.PRODUCT_IMAGE.value,
        preferred_input_index=1,
    )
    s2 = ProjectScene(
        project_id=project.id,
        scene_index=2,
        visual_type=SceneVisualType.PRODUCT_IMAGE.value,
    )
    s3 = ProjectScene(
        project_id=project.id,
        scene_index=3,
        visual_type=SceneVisualType.PRODUCT_IMAGE.value,
    )
    session.add_all([s0, s1, s2, s3])
    session.commit()
    session.refresh(project)

    sourcing.source_assets_for_project(session, project)

    assert s0.asset_path == str(custom_clip)
    assert s0.asset_source == "google_flow"
    assert s1.asset_path == str(img1)
    assert s1.asset_source == "user_input"
    assert s1.asset_license == "User Owned"
    assert s2.asset_path == str(img0)
    assert s3.asset_path == str(img1)  # không lặp lại ảnh ngay trước đó


def test_sourcing_stock_video_prefers_local_and_skips_test_patterns(session, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path)
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")

    test_vid = tmp_path / "test_nature.mp4"
    land_vid = tmp_path / "land.mp4"
    real_vid = tmp_path / "real_portrait.mp4"
    for p in (test_vid, land_vid, real_vid):
        p.write_bytes(b"video-bytes")

    session.add_all(
        [
            Clip(
                provider="local",
                source_id="test_nature",
                path=str(test_vid),
                orientation="portrait",
                duration_s=10.0,
                used_count=0,
            ),
            Clip(
                provider="pixabay",
                source_id="land_1",
                path=str(land_vid),
                orientation="landscape",
                duration_s=10.0,
                used_count=0,
            ),
            Clip(
                provider="pixabay",
                source_id="port_1",
                path=str(real_vid),
                orientation="portrait",
                duration_s=12.0,
                query="forest waterfall",
                used_count=0,
            ),
        ]
    )
    session.commit()

    project = _create_project(session, aspect_ratio="9:16")
    scene = ProjectScene(
        project_id=project.id,
        scene_index=0,
        visual_type=SceneVisualType.STOCK_VIDEO.value,
        visual_query="forest stream",
    )
    session.add(scene)
    session.commit()
    session.refresh(project)

    sourcing.source_assets_for_project(session, project)

    assert scene.asset_path == str(real_vid)
    assert scene.asset_source == "pixabay"
    picked = session.scalar(select(Clip).filter_by(source_id="port_1"))
    assert picked.used_count == 1


def test_sourcing_video_download_and_fallback_to_image(session, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path)
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")
    monkeypatch.setattr(get_settings(), "ai_image_fallback_enabled", False)

    downloaded_mp4 = tmp_path / "clips" / "coverr_c99.mp4"
    downloaded_mp4.parent.mkdir(parents=True, exist_ok=True)
    downloaded_mp4.write_bytes(b"coverr-mp4")

    mock_pixabay_v = Mock()
    mock_pixabay_v.search.side_effect = ProviderError("no pixabay key")
    mock_coverr = Mock()
    mock_coverr.search.return_value = [
        ClipCandidate(
            "c99", "https://coverr.co/c99", "https://cdn.coverr.co/c99.mp4", 12, 1080, 1920
        )
    ]
    mock_coverr.download.return_value = downloaded_mp4

    monkeypatch.setattr(sourcing, "PixabayProvider", lambda: mock_pixabay_v)
    monkeypatch.setattr(sourcing, "CoverrProvider", lambda: mock_coverr)

    project = _create_project(session, aspect_ratio="9:16")
    s0 = ProjectScene(
        project_id=project.id,
        scene_index=0,
        visual_type=SceneVisualType.STOCK_VIDEO.value,
        visual_query="ocean sunset",
    )
    session.add(s0)
    session.commit()
    session.refresh(project)

    sourcing.source_assets_for_project(session, project)
    assert s0.asset_path == str(downloaded_mp4)
    assert s0.asset_source == "coverr"
    assert session.scalar(select(Clip).filter_by(provider="coverr", source_id="c99")) is not None

    # Trường hợp tất cả video & ảnh provider đều lỗi -> fallback gradient card
    mock_coverr.search.return_value = []
    mock_img_p = Mock()
    mock_img_p.search.side_effect = ProviderError("down")
    monkeypatch.setattr(sourcing, "PixabayImageProvider", lambda: mock_img_p)
    monkeypatch.setattr(sourcing, "OpenverseImageProvider", lambda: mock_img_p)

    s1 = ProjectScene(
        project_id=project.id,
        scene_index=1,
        visual_type=SceneVisualType.STOCK_VIDEO.value,
        visual_query="rare scene",
    )
    session.add(s1)
    session.commit()
    session.refresh(project)

    sourcing.source_assets_for_project(session, project)
    assert s1.asset_source == "generated_card"
    assert Path(s1.asset_path).exists()


def test_ensure_default_sfx_creates_valid_wavs(tmp_path):
    sfx_dir = tmp_path / "sfx"
    paths = ensure_default_sfx(sfx_dir=sfx_dir)
    assert set(paths.keys()) == set(SFX_NAMES)
    for name in SFX_NAMES:
        p = paths[name]
        assert p.exists() and p.stat().st_size > 1000
        with wave.open(str(p), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getframerate() == 44100
            assert wf.getnframes() > 0


def test_audio_library_synthesis_and_openverse_fetch(monkeypatch, tmp_path):
    music_dir = tmp_path / "music"
    # Rút gọn danh sách synth để test chạy nhanh, vẫn kiểm chứng ffprobe >= 25s
    monkeypatch.setattr(
        audio_library,
        "CURATED_SYNTH_TRACKS",
        {
            "healing": [("healing_test.mp3", "healing_forest_stream_pad", 26.0)],
            "chill": [("chill_test.mp3", "chill_midnight_rhodes", 26.0)],
            "upbeat": [],
            "cinematic": [],
        },
    )

    wav_26s = _make_wav_bytes(duration_s=26.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org/v1/audio/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "skip-non-cc0",
                            "url": "https://audio.example.com/by.mp3",
                            "license": "by",
                            "duration": 30000,
                        },
                        {
                            "id": "cc0-track-1",
                            "url": "https://audio.example.com/calm.wav",
                            "license": "cc0",
                            "duration": 26000,
                        },
                    ]
                },
            )
        return httpx.Response(200, content=wav_26s)

    _patch_httpx_client(monkeypatch, audio_library, handler)

    lib = audio_library.ensure_audio_library(
        music_dir=music_dir,
        fetch_remote=True,
        synthesize_if_missing=True,
    )
    assert len(lib["healing"]) >= 2  # 1 synth + 1 openverse cc0
    assert len(lib["chill"]) >= 1
    for track in lib["healing"]:
        assert ff.audio_duration(track) >= 25.0
