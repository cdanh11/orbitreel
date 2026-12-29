from collections.abc import Callable

from fastapi.testclient import TestClient

from app.models import TemplateKind

CreateChannel = Callable[..., dict[str, object]]


def test_list_templates(client: TestClient) -> None:
    response = client.get("/api/channels/templates")
    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [t.value for t in TemplateKind]
    assert all(item["label"] for item in body)


def test_create_channel_generates_slug(client: TestClient) -> None:
    response = client.post("/api/channels", json={"name": "Thiên nhiên chill"})
    assert response.status_code == 201
    body = response.json()
    assert body["slug"] == "thien-nhien-chill"
    assert body["caption_count"] == 0
    assert body["duration_s"] == 30


def test_create_channel_deduplicates_slug(
    client: TestClient, create_channel: CreateChannel
) -> None:
    create_channel(name="Kênh trùng tên")
    second = create_channel(name="Kênh trùng tên")
    assert second["slug"] == "kenh-trung-ten-2"


def test_create_channel_rejects_unknown_template(client: TestClient) -> None:
    response = client.post("/api/channels", json={"name": "Kênh lỗi", "template": "không_có"})
    assert response.status_code == 422
    assert "Template không hợp lệ" in response.json()["detail"]


def test_create_channel_rejects_short_duration(client: TestClient) -> None:
    response = client.post("/api/channels", json={"name": "Kênh lỗi", "duration_s": 2})
    assert response.status_code == 422


def test_list_and_get_channel(client: TestClient, create_channel: CreateChannel) -> None:
    created = create_channel()
    listing = client.get("/api/channels").json()
    assert [item["id"] for item in listing] == [created["id"]]

    single = client.get(f"/api/channels/{created['id']}")
    assert single.status_code == 200
    assert single.json()["name"] == created["name"]


def test_get_missing_channel_returns_404(client: TestClient) -> None:
    assert client.get("/api/channels/999").status_code == 404


def test_update_channel_keeps_slug(client: TestClient, create_channel: CreateChannel) -> None:
    created = create_channel()
    response = client.patch(
        f"/api/channels/{created['id']}",
        json={"name": "Tên mới", "accent_color": "#e0a458", "duration_s": 45},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == created["slug"]
    assert body["name"] == "Tên mới"
    assert body["accent_color"] == "#e0a458"
    assert body["duration_s"] == 45


def test_update_channel_rejects_unknown_template(
    client: TestClient, create_channel: CreateChannel
) -> None:
    created = create_channel()
    response = client.patch(f"/api/channels/{created['id']}", json={"template": "karaoke_lạ"})
    assert response.status_code == 422


def test_delete_channel(client: TestClient, create_channel: CreateChannel) -> None:
    created = create_channel()
    assert client.delete(f"/api/channels/{created['id']}").status_code == 204
    assert client.get(f"/api/channels/{created['id']}").status_code == 404
    assert client.delete(f"/api/channels/{created['id']}").status_code == 404


def test_caption_count_follows_captions(client: TestClient, create_channel: CreateChannel) -> None:
    created = create_channel()
    client.post(f"/api/channels/{created['id']}/captions", json={"text": "Caption một"})
    client.post(f"/api/channels/{created['id']}/captions", json={"text": "Caption hai"})
    assert client.get(f"/api/channels/{created['id']}").json()["caption_count"] == 2
