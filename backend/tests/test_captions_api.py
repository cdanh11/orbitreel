from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Caption

CreateChannel = Callable[..., dict[str, object]]


def test_list_captions_of_unknown_channel(client: TestClient) -> None:
    assert client.get("/api/channels/999/captions").status_code == 404


def test_create_caption(client: TestClient, create_channel: CreateChannel) -> None:
    channel = create_channel()
    response = client.post(
        f"/api/channels/{channel['id']}/captions",
        json={"hook": "Hít vào thật sâu", "text": "Dừng lại ba giây", "hashtags": ["#chill"]},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["channel_id"] == channel["id"]
    assert body["hashtags"] == ["#chill"]
    assert body["used_count"] == 0
    assert body["last_used_at"] is None


def test_create_caption_requires_text(client: TestClient, create_channel: CreateChannel) -> None:
    channel = create_channel()
    response = client.post(f"/api/channels/{channel['id']}/captions", json={"text": ""})
    assert response.status_code == 422


def test_list_captions_orders_by_id(client: TestClient, create_channel: CreateChannel) -> None:
    channel = create_channel()
    for index in range(3):
        client.post(f"/api/channels/{channel['id']}/captions", json={"text": f"Caption {index}"})
    body = client.get(f"/api/channels/{channel['id']}/captions").json()
    assert [item["text"] for item in body] == [f"Caption {index}" for index in range(3)]


def test_update_caption(client: TestClient, create_channel: CreateChannel) -> None:
    channel = create_channel()
    created = client.post(
        f"/api/channels/{channel['id']}/captions", json={"text": "Bản nháp"}
    ).json()

    response = client.patch(
        f"/api/captions/{created['id']}",
        json={"text": "Bản chính", "hashtags": ["#reel"], "active": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Bản chính"
    assert body["hashtags"] == ["#reel"]
    assert body["active"] is False


def test_update_missing_caption_returns_404(client: TestClient) -> None:
    assert client.patch("/api/captions/999", json={"text": "Không tồn tại"}).status_code == 404


def test_delete_caption(client: TestClient, create_channel: CreateChannel) -> None:
    channel = create_channel()
    created = client.post(f"/api/channels/{channel['id']}/captions", json={"text": "Sẽ xoá"}).json()
    assert client.delete(f"/api/captions/{created['id']}").status_code == 204
    assert client.delete(f"/api/captions/{created['id']}").status_code == 404


def test_deleting_channel_removes_its_captions(
    client: TestClient, session: Session, create_channel: CreateChannel
) -> None:
    channel = create_channel()
    for index in range(2):
        client.post(f"/api/channels/{channel['id']}/captions", json={"text": f"Caption {index}"})

    assert client.delete(f"/api/channels/{channel['id']}").status_code == 204
    remaining = session.scalar(select(func.count()).select_from(Caption))
    assert remaining == 0
