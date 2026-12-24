from types import SimpleNamespace
from unittest.mock import Mock, call

import httpx
import pytest
from sqlalchemy import select

from app.api.routes import clips as clip_routes
from app.core.config import get_settings
from app.models import Clip
from app.providers import coverr, pexels, pixabay
from app.providers.base import ClipCandidate, ProviderError


def candidate(source_id, duration=30, width=1080, height=1920):
    return ClipCandidate(str(source_id), "", "", duration, width, height)


@pytest.fixture(autouse=True)
def isolate_downloads(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path)
    monkeypatch.setattr(clip_routes, "PROVIDERS", [])
    # Fail closed if a test accidentally reaches the real HTTP transport.
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", Mock(side_effect=AssertionError("Network forbidden"))
    )


@pytest.fixture()
def install_provider(monkeypatch, tmp_path):
    def install(pages, name="test"):
        provider = Mock()
        provider.search.side_effect = pages
        provider.download.return_value = tmp_path / "mock.mp4"
        monkeypatch.setattr(clip_routes, "PROVIDERS", [(name, provider)])
        return provider

    return install


def fetch(client, channel, **kwargs):
    response = client.post("/api/clips/fetch", json={"channel_id": channel["id"], **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def test_exact_target_independent_of_page_size(client, session, create_channel, install_provider):
    channel = create_channel()
    provider = install_provider([[candidate(i) for i in range(10)]])
    result = fetch(client, channel, download_count=2, per_page=10)
    assert result == {
        "provider": "test",
        "searched": 10,
        "downloaded": 2,
        "skipped": 0,
        "errors": [],
        "requested": 2,
        "complete": True,
        "skipped_reasons": {"duplicate": 0, "orientation": 0, "duration": 0},
        "stop_reason": "target_reached",
    }
    assert provider.download.call_count == 2
    assert len(session.scalars(select(Clip)).all()) == 2
    provider.search.assert_called_once_with(channel["source_query"], "vertical", 10, 1)


def test_default_target_is_one(client, create_channel, install_provider):
    provider = install_provider([[candidate(1), candidate(2)]])
    result = fetch(client, create_channel())
    assert result["requested"] == result["downloaded"] == 1
    assert provider.download.call_count == 1


def test_existing_and_pending_duplicates(client, session, create_channel, install_provider):
    channel = create_channel()
    session.add(Clip(provider="test", source_id="old"))
    session.commit()
    assert session.autoflush is False
    provider = install_provider(
        [
            [candidate("old"), candidate("new"), candidate("new")],
            [candidate("new"), candidate("last")],
        ]
    )
    result = fetch(client, channel, download_count=2, per_page=3)
    assert result["downloaded"] == 2
    assert result["skipped_reasons"]["duplicate"] == 3
    assert result["skipped"] == 3
    assert provider.download.call_count == 2
    assert len(session.scalars(select(Clip)).all()) == 3


def test_pages_then_fallback(client, create_channel, install_provider, monkeypatch, tmp_path):
    channel = create_channel()
    first = install_provider([[candidate(1)], [candidate(2)], []])
    second = Mock()
    second.search.return_value = [candidate(1), candidate(2)]
    second.download.return_value = tmp_path / "second.mp4"
    monkeypatch.setattr(clip_routes, "PROVIDERS", [("first", first), ("second", second)])
    result = fetch(client, channel, download_count=3, per_page=1)
    assert result["downloaded"] == 3
    assert result["complete"] is True
    assert result["provider"] == "second"
    assert result["skipped"] == 0  # Same source ID in a different provider is distinct.
    assert first.search.call_args_list == [
        call(channel["source_query"], "vertical", 1, page) for page in (1, 2, 3)
    ]
    second.search.assert_called_once_with(channel["source_query"], "vertical", 1, 1)
    assert second.download.call_count == 1


@pytest.mark.parametrize("valid", [True, False])
def test_repeated_only_page_is_bounded(client, create_channel, install_provider, valid):
    item = candidate(1, duration=30 if valid else 1)
    provider = install_provider([[item]] * 10)
    result = fetch(client, create_channel(), download_count=5)
    assert provider.search.call_count == 2
    assert result["downloaded"] == int(valid)
    assert result["complete"] is False
    assert result["stop_reason"] == "search_exhausted"
    assert result["skipped_reasons"]["duplicate"] == (1 if valid else 0)
    assert result["skipped_reasons"]["duration"] == (0 if valid else 2)


def test_ten_page_limit(client, create_channel, install_provider):
    provider = install_provider([[candidate(i)] for i in range(11)])
    result = fetch(client, create_channel(), download_count=50, per_page=1)
    assert provider.search.call_count == 10
    assert result["downloaded"] == 10
    assert result["requested"] == 50
    assert result["complete"] is False


def test_partial_result_and_validation(client, create_channel, install_provider):
    install_provider(
        [[candidate(1), candidate(2, width=1920, height=1080), candidate(3, duration=14)], []]
    )
    result = fetch(client, create_channel(), download_count=4, requested_count=2)
    assert result["downloaded"] == 1
    assert result["complete"] is False
    assert result["skipped_reasons"] == {"duplicate": 0, "orientation": 1, "duration": 1}
    assert result["errors"] == []


@pytest.mark.parametrize("orientation", ["horizontal", "landscape"])
def test_horizontal_dimensions_and_segmentation(
    client, session, create_channel, install_provider, orientation
):
    install_provider(
        [
            [
                candidate(1),
                candidate(2, width=1080, height=1080),
                candidate(3, duration=15, width=1920, height=1080),
            ]
        ]
    )
    result = fetch(client, create_channel(), orientation=orientation, requested_count=2)
    assert result["downloaded"] == 1
    assert result["skipped_reasons"]["orientation"] == 2
    assert session.scalar(select(Clip)).orientation == "landscape"


@pytest.mark.parametrize("failure", ["search", "download"])
def test_provider_failure_falls_back_without_duplicate_label(
    client, create_channel, install_provider, monkeypatch, tmp_path, failure
):
    first = install_provider([[candidate(1)], ProviderError("unavailable")])
    if failure == "download":
        first.download.side_effect = ProviderError("unavailable")
    second = Mock()
    second.search.side_effect = [[candidate(2)], []]
    second.download.return_value = tmp_path / "second.mp4"
    monkeypatch.setattr(clip_routes, "PROVIDERS", [("first", first), ("second", second)])
    result = fetch(client, create_channel(), download_count=3)
    assert result["downloaded"] == (2 if failure == "search" else 1)
    assert result["errors"] == ["first: unavailable"]
    assert result["skipped"] == result["skipped_reasons"]["duplicate"] == 0
    assert result["complete"] is False
    assert first.search.call_count == (2 if failure == "search" else 1)


def test_all_searches_fail_preserves_502(client, create_channel, install_provider):
    install_provider([ProviderError("unavailable")])
    channel = create_channel()
    response = client.post("/api/clips/fetch", json={"channel_id": channel["id"]})
    assert response.status_code == 502


@pytest.mark.parametrize("count", [0, -1, 51, 1.5, None])
def test_invalid_download_count(client, create_channel, install_provider, count):
    provider = install_provider([])
    channel = create_channel()
    response = client.post(
        "/api/clips/fetch", json={"channel_id": channel["id"], "download_count": count}
    )
    assert response.status_code == 422
    provider.search.assert_not_called()


@pytest.mark.parametrize("page_size, expected", [(1, 3), (2, 3), (10, 10), (201, 200)])
def test_pixabay_clamps_page_size_with_mock_http(monkeypatch, page_size, expected):
    monkeypatch.setattr(
        pixabay, "get_settings", lambda: SimpleNamespace(pixabay_api_key="mock-key")
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"hits": []})

    client_class = httpx.Client
    monkeypatch.setattr(
        pixabay.httpx,
        "Client",
        lambda **kwargs: client_class(transport=httpx.MockTransport(respond), **kwargs),
    )
    assert pixabay.PixabayProvider().search("nature", "vertical", page_size, 4) == []
    assert len(requests) == 1
    assert requests[0].url.params["per_page"] == str(expected)
    assert requests[0].url.params["page"] == "4"


@pytest.mark.parametrize(
    "module, provider_class",
    [
        (coverr, coverr.CoverrProvider),
        (pexels, pexels.PexelsProvider),
    ],
)
def test_other_providers_forward_page(monkeypatch, module, provider_class):
    monkeypatch.setattr(
        module,
        "get_settings",
        lambda: SimpleNamespace(coverr_api_key="mock-key", pexels_api_key="mock-key"),
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={})

    client_class = httpx.Client
    monkeypatch.setattr(
        module.httpx,
        "Client",
        lambda **kwargs: client_class(transport=httpx.MockTransport(respond), **kwargs),
    )
    assert provider_class().search("nature", "horizontal", 5, 3) == []
    assert requests[0].url.params["page"] == "3"
    assert requests[0].url.params["per_page"] == "5"
