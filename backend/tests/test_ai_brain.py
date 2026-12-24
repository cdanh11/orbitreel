"""Unit tests for the AI Brain module (Vision, key rotation, model fallback, storyboards)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from app.ai import (
    HEALING_THEMES,
    GeminiError,
    ProductAnalysis,
    SceneBadge,
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
    analyze_product,
    build_interaction_input,
    collect_api_keys,
    collect_models,
    encode_image_for_gemini,
    fetch_url_metadata,
    generate_product_storyboard,
    generate_random_healing_storyboard,
    generate_structured,
)
from app.ai import analyzer as analyzer_mod
from app.ai import gemini as gemini_mod


def _fake_settings(**overrides: object) -> SimpleNamespace:
    defaults = {
        "gemini_api_key": "",
        "gemini_api_keys": "",
        "gemini_model": "gemini-4-hydrogen",
        "gemini_fallback_model": "gemini-3.5-flash-lite",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _sample_social_package(prefix: str = "Test") -> SocialPackage:
    meta = SocialPlatformMeta(
        title=f"{prefix} Title",
        caption=f"{prefix} Caption",
        hashtags=["#test", "#video"],
        cta="Check link",
        thumbnail_text="WATCH NOW",
    )
    return SocialPackage(
        tiktok=meta,
        youtube=meta,
        facebook=meta,
        instagram=meta,
        x=meta,
    )


def _sample_analysis() -> ProductAnalysis:
    return ProductAnalysis(
        product_name="Bình giữ nhiệt Mini 500ml",
        product_summary="Bình giữ nhiệt thép không gỉ màu pastel, nắp bật tiện lợi.",
        visual_features=["Màu xanh pastel mờ", "Nắp bật khóa an toàn", "Thân thon gọn"],
        target_audience="Nhân viên văn phòng và sinh viên hay mang nước theo người",
        pain_points=["Bình cũ nặng và hay rỉ nước trong balo"],
        selling_points=["Giữ lạnh 12h", "Chống tràn tuyệt đối", "Nhẹ dễ mang"],
        hook_angles=["Chiếc bình nhỏ nhưng cứu cánh cả ngày đi làm"],
        tone="chân thật, trẻ trung",
    )


def test_encode_image_resizes_and_flattens_alpha(tmp_path: Path) -> None:
    img_path = tmp_path / "large_product.png"
    img = Image.new("RGBA", (2400, 1600), (20, 140, 220, 180))
    img.save(img_path, format="PNG")

    part = encode_image_for_gemini(img_path)
    assert part["type"] == "image"
    assert part["mime_type"] == "image/jpeg"

    raw_bytes = base64.b64decode(part["data"])
    with Image.open(io.BytesIO(raw_bytes)) as decoded:
        assert decoded.format == "JPEG"
        assert decoded.mode == "RGB"
        assert max(decoded.size) <= 1024
        assert decoded.size == (1024, 683)

    payload = build_interaction_input("Analyze this", [img_path, tmp_path / "missing.jpg"])
    assert isinstance(payload, list)
    assert len(payload) == 2
    assert payload[0]["type"] == "image"
    assert payload[1] == {"type": "text", "text": "Analyze this"}
    assert build_interaction_input("Text only", None) == "Text only"


def test_collect_keys_and_skip_deprecated_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gemini_mod,
        "get_settings",
        lambda: _fake_settings(
            gemini_api_key="key-1",
            gemini_api_keys="key-2, key-1, key-3 ",
            gemini_model="gemini-2.5-flash",
            gemini_fallback_model="gemini-3.5-flash-lite",
        ),
    )
    assert collect_api_keys() == ["key-1", "key-2", "key-3"]
    models = collect_models()
    assert all(not m.startswith(("gemini-2.5-", "gemini-2.0-", "gemini-1.5-")) for m in models)
    assert models == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def test_key_rotation_and_markdown_fence_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gemini_mod,
        "get_settings",
        lambda: _fake_settings(gemini_api_key="k1", gemini_api_keys="k2"),
    )

    calls: list[tuple[str, str, bool]] = []
    analysis = _sample_analysis()

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.interactions = self

        def create(self, **kwargs):
            calls.append((self.api_key, kwargs["model"], kwargs["store"]))
            if self.api_key == "k1":
                raise RuntimeError("429 RESOURCE_EXHAUSTED quota")
            fenced = f"Here is the JSON:\n```json\n{analysis.model_dump_json()}\n```"
            return SimpleNamespace(output_text=fenced, errors=None)

    monkeypatch.setattr(gemini_mod.genai, "Client", FakeClient)

    result = generate_structured("Analyze", ProductAnalysis)
    assert result.product_name == analysis.product_name
    assert calls == [
        ("k1", "gemini-4-hydrogen", False),
        ("k2", "gemini-4-hydrogen", False),
    ]


def test_model_fallback_on_primary_exhaustion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gemini_mod,
        "get_settings",
        lambda: _fake_settings(gemini_api_key="only-key"),
    )

    tried_models: list[str] = []
    analysis = _sample_analysis()

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.interactions = self

        def create(self, **kwargs):
            model = kwargs["model"]
            tried_models.append(model)
            if model == "gemini-4-hydrogen":
                raise RuntimeError("429 rate limit exceeded")
            text_item = SimpleNamespace(type="text", text=analysis.model_dump_json())
            step = SimpleNamespace(type="model_output", content=[text_item])
            return SimpleNamespace(output_text="", steps=[step], errors=None)

    monkeypatch.setattr(gemini_mod.genai, "Client", FakeClient)

    result = generate_structured("Analyze", ProductAnalysis)
    assert result.product_name == analysis.product_name
    assert tried_models == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]


def test_generate_structured_raises_when_no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gemini_mod, "get_settings", lambda: _fake_settings())
    with pytest.raises(GeminiError, match="No Gemini API key"):
        generate_structured("Hello", ProductAnalysis)


def test_fetch_url_metadata_success_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    html = """
    <html>
      <head>
        <title>Fallback Title</title>
        <meta property="og:title" content="Cốc giữ nhiệt Minimal" />
        <meta content="Giữ nhiệt 8 tiếng, thép 304 an toàn" property="og:description" />
        <meta property="og:image" content="https://example.com/cup.jpg" />
      </head>
    </html>
    """

    class FakeHttpxClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def get(self, url: str) -> httpx.Response:
            return httpx.Response(
                200,
                text=html,
                headers={"content-type": "text/html; charset=utf-8"},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr(analyzer_mod.httpx, "Client", FakeHttpxClient)
    meta = fetch_url_metadata("https://example.com/product")
    assert meta == {
        "title": "Fallback Title",
        "og_title": "Cốc giữ nhiệt Minimal",
        "og_description": "Giữ nhiệt 8 tiếng, thép 304 an toàn",
        "og_image": "https://example.com/cup.jpg",
    }

    assert fetch_url_metadata("not-a-url") == {}

    class FailingHttpxClient(FakeHttpxClient):
        def get(self, url: str) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=httpx.Request("GET", url))

    monkeypatch.setattr(analyzer_mod.httpx, "Client", FailingHttpxClient)
    assert fetch_url_metadata("https://example.com/blocked") == {}


def test_analyze_product_vision_and_offline_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    img_path = tmp_path / "serum.jpg"
    Image.new("RGB", (600, 800), (240, 200, 180)).save(img_path, format="JPEG")

    expected = _sample_analysis()
    captured: dict[str, object] = {}

    def fake_generate(prompt: str, response_model, image_paths=None, **_kwargs):
        captured["prompt"] = prompt
        captured["model"] = response_model
        captured["images"] = image_paths
        return expected

    monkeypatch.setattr(analyzer_mod, "generate_structured", fake_generate)
    res = analyze_product(
        [img_path],
        brief={"name": "Serum Vitamin C", "price": "249k", "highlights": "Sáng da"},
        language="vi",
    )
    assert res == expected
    assert captured["images"] == [img_path]

    def fail_generate(**_kwargs):
        raise GeminiError("exhausted")

    monkeypatch.setattr(analyzer_mod, "generate_structured", fail_generate)
    fallback_vi = analyze_product(
        [img_path],
        brief={
            "name": "Đèn ngủ mặt trăng",
            "price": "199.000đ",
            "highlights": "Ánh sáng dịu\nPin sạc",
        },
        language="vi",
    )
    assert fallback_vi.product_name == "Đèn ngủ mặt trăng"
    assert len(fallback_vi.selling_points) >= 2
    assert len(fallback_vi.hook_angles) >= 2

    fallback_en = analyze_product([img_path], brief="Compact desk lamp", language="en")
    assert fallback_en.product_name
    assert len(fallback_en.visual_features) >= 2


def test_generate_product_storyboard_online_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    analysis = _sample_analysis()
    mock_storyboard = StoryboardResult(
        title="Review Bình giữ nhiệt",
        theme="Product affiliate",
        music_mood="upbeat",
        scenes=[
            SceneDraft(
                role="hook",
                narration_text="Nước đá để cả buổi vẫn mát lạnh",
                on_screen_text="Giữ lạnh 12 tiếng",
                visual_type="product_image",
                visual_query="thermos bottle desk",
                visual_prompt="Close up pastel thermos",
                preferred_input_index=9,  # out of range -> should be clamped
                motion_effect="zoom_in",
                transition_in="fade",  # scene 0 -> should normalize to none
                sfx_cue="riser",
                duration_s=5.0,
                overlay_badge=SceneBadge(label="Giá", value="189k", position="top_right"),
            ),
            SceneDraft(
                role="problem",
                narration_text="Bình cũ hay đổ mồ hôi làm ướt bàn làm việc",
                on_screen_text="Hết lo đọng nước",
                visual_type="stock_video",
                visual_query="office desk laptop coffee",
                visual_prompt="Office workspace morning",
                preferred_input_index=0,  # non-product -> cleared
                motion_effect="pan_left",
                transition_in="wipeleft",
                sfx_cue="whoosh",
                duration_s=6.0,
            ),
            SceneDraft(
                role="product_reveal",
                narration_text="Bình giữ nhiệt mini vỏ nhám cầm cực thích",
                on_screen_text="Nhỏ gọn 500ml",
                visual_type="product_image",
                visual_query="minimal water bottle",
                visual_prompt="Pastel bottle hero shot",
                preferred_input_index=1,
                motion_effect="ken_burns",
                transition_in="slideleft",
                sfx_cue="ding",
                duration_s=7.0,
            ),
            SceneDraft(
                role="benefit",
                narration_text="Nắp khóa chống tràn bỏ balo yên tâm tuyệt đối",
                on_screen_text="Chống tràn 100%",
                visual_type="product_image",
                visual_query="hands holding bottle",
                visual_prompt="Lid lock closeup",
                preferred_input_index=0,
                motion_effect="zoom_out",
                transition_in="fade",
                sfx_cue="pop",
                duration_s=7.0,
            ),
            SceneDraft(
                role="cta",
                narration_text="Nhấn giỏ hàng bên dưới để chọn màu bạn thích nhé",
                on_screen_text="Đặt ngay hôm nay",
                visual_type="product_image",
                visual_query="aesthetic desk setup",
                visual_prompt="Final hero shot",
                preferred_input_index=1,
                motion_effect="zoom_in",
                transition_in="dissolve",
                sfx_cue="ding",
                duration_s=6.0,
            ),
        ],
        social_package=_sample_social_package("Product"),
    )

    from app.ai import scripter as scripter_mod

    monkeypatch.setattr(scripter_mod, "generate_structured", lambda **_kw: mock_storyboard)
    res = generate_product_storyboard(
        analysis=analysis,
        brief={"price": "189k"},
        aspect_ratio="9:16",
        language="vi",
        target_duration_s=31,
        num_input_images=2,
    )
    assert 5 <= len(res.scenes) <= 8
    assert res.scenes[0].transition_in == "none"
    assert res.scenes[0].preferred_input_index == 0
    assert res.scenes[1].preferred_input_index is None
    assert res.social_package.tiktok.title

    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )
    offline_vi = generate_product_storyboard(
        analysis=analysis,
        brief={"price": "189k"},
        language="vi",
        target_duration_s=35,
        num_input_images=3,
    )
    assert [s.role for s in offline_vi.scenes] == [
        "hook",
        "problem",
        "product_reveal",
        "benefit",
        "proof",
        "cta",
    ]
    assert offline_vi.social_package.youtube.caption
    assert offline_vi.social_package.x.caption

    offline_en = generate_product_storyboard(
        analysis=analysis,
        brief={"price": "$19"},
        language="en",
        target_duration_s=30,
        num_input_images=1,
    )
    assert len(offline_en.scenes) == 6
    assert offline_en.music_mood == "upbeat"


def test_generate_random_healing_storyboard(monkeypatch: pytest.MonkeyPatch) -> None:
    assert len(HEALING_THEMES) >= 16

    from app.ai import scripter as scripter_mod

    # Offline fallback path: verify normalization, theme avoidance, and structure
    monkeypatch.setattr(
        scripter_mod,
        "generate_structured",
        lambda **_kw: (_ for _ in ()).throw(GeminiError("offline")),
    )

    avoid = [t.id for t in HEALING_THEMES[:-1]]
    only_remaining = HEALING_THEMES[-1]
    healing_vi = generate_random_healing_storyboard(
        aspect_ratio="9:16",
        language="vi",
        duration_s=28,
        avoid_themes=avoid,
    )
    assert healing_vi.theme == only_remaining.id
    assert healing_vi.music_mood == "healing"
    assert 3 <= len(healing_vi.scenes) <= 5
    for scene in healing_vi.scenes:
        assert scene.visual_type == "stock_video"
        assert scene.transition_in == "dissolve"
        assert scene.sfx_cue == "none"
        assert scene.overlay_badge is None
        assert scene.visual_query
        assert scene.on_screen_text

    assert healing_vi.social_package.tiktok.hashtags
    assert healing_vi.social_package.instagram.caption

    # Online mocked path: verify forced healing constraints
    raw_gemini = StoryboardResult(
        title="Rừng thông tĩnh lặng",
        theme="rung_thong_gio_nhe",
        music_mood="upbeat",  # should be normalized to healing
        scenes=[
            SceneDraft(
                role="moment",
                narration_text="Gió lướt qua tán thông xanh.",
                on_screen_text="Gió lướt qua tán thông xanh.",
                visual_type="stock_image",  # should be normalized to stock_video
                visual_query="pine forest wind",
                visual_prompt="Pine forest sunlight",
                transition_in="wipeleft",  # should be normalized to dissolve
                sfx_cue="whoosh",  # should be normalized to none
                duration_s=9.0,
                overlay_badge=SceneBadge(label="X", value="Y", position="top_right"),
            ),
            SceneDraft(
                role="moment",
                narration_text="Thở chậm một nhịp.",
                on_screen_text="Thở chậm một nhịp.",
                visual_type="stock_video",
                visual_query="",  # should get fallback query
                visual_prompt="Calm forest",
                duration_s=9.0,
            ),
            SceneDraft(
                role="closing",
                narration_text="Mọi điều đều dịu lại.",
                on_screen_text="Mọi điều đều dịu lại.",
                visual_type="stock_video",
                visual_query="sunlight forest leaves",
                visual_prompt="Warm forest exit",
                duration_s=10.0,
            ),
        ],
        social_package=_sample_social_package("Healing"),
    )
    monkeypatch.setattr(scripter_mod, "generate_structured", lambda **_kw: raw_gemini)

    healing_online = generate_random_healing_storyboard(
        aspect_ratio="9:16",
        language="en",
        duration_s=28,
    )
    assert healing_online.music_mood == "healing"
    assert all(s.visual_type == "stock_video" for s in healing_online.scenes)
    assert all(s.transition_in == "dissolve" for s in healing_online.scenes)
    assert all(s.sfx_cue == "none" for s in healing_online.scenes)
    assert all(s.overlay_badge is None for s in healing_online.scenes)
    assert all(bool(s.visual_query) for s in healing_online.scenes)
