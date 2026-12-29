from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.api.routes import clips as clip_routes
from app.api.routes import jobs as job_routes
from app.core.config import get_settings
from app.models import Clip, Job
from app.providers.base import ClipCandidate
from app.render.thread import _pick_clips_for_auto, _pick_clips_for_manual


@pytest.mark.parametrize("orientation", ["portrait", "vertical"])
def test_auto_selects_both_stored_portrait_labels(session, orientation):
    clip = Clip(provider="test", source_id="1", orientation=orientation, duration_s=30)
    session.add_all(
        [
            clip,
            Clip(provider="test", source_id="2", orientation="landscape", duration_s=30),
            Clip(provider="test", source_id="3", orientation="portrait", duration_s=0),
        ]
    )
    session.commit()
    assert _pick_clips_for_auto(Job(requested_count=1), session) == [clip]


def test_auto_excludes_known_color_patterns_but_keeps_real_local_clips(session):
    patterns = [
        Clip(provider="local", source_id=name, orientation="portrait", duration_s=30)
        for name in ("test_nature", "test_lifestyle", "test_tech")
    ]
    real = Clip(provider="local", source_id="my_footage", orientation="portrait", duration_s=30)
    session.add_all([*patterns, real])
    session.commit()
    assert _pick_clips_for_auto(Job(requested_count=1), session) == [real]
    assert session.query(Clip).count() == 4


def test_auto_reports_pattern_only_library(session):
    session.add(
        Clip(provider="local", source_id="test_nature", orientation="portrait", duration_s=30)
    )
    session.commit()
    with pytest.raises(ValueError, match="Mở Kho clip"):
        _pick_clips_for_auto(Job(requested_count=1), session)


def test_auto_reports_empty_library(session):
    with pytest.raises(ValueError, match="Không có clip dọc"):
        _pick_clips_for_auto(Job(requested_count=1), session)


def test_list_normalizes_existing_vertical_clips(client, session):
    session.add(Clip(provider="test", source_id="1", orientation="vertical"))
    session.commit()
    response = client.get("/api/clips")
    assert response.status_code == 200
    assert response.json()[0]["orientation"] == "portrait"


def test_fetch_stores_portrait_and_auto_can_select_it(
    client, session, create_channel, monkeypatch, tmp_path
):
    channel = create_channel()
    provider = Mock()
    provider.search.return_value = [ClipCandidate("1", "", "", 30, 1080, 1920)]
    provider.download.return_value = tmp_path / "clip.mp4"
    monkeypatch.setattr(clip_routes, "PROVIDERS", [("test", provider)])
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path)

    response = client.post("/api/clips/fetch", json={"channel_id": channel["id"]})

    assert response.status_code == 200
    assert response.json()["downloaded"] == 1
    clip = session.scalar(select(Clip))
    assert clip.orientation == "portrait"
    assert _pick_clips_for_auto(Job(requested_count=1), session) == [clip]
    provider.search.assert_called_once_with(channel["source_query"], "vertical", 10, 1)


def test_manual_job_keeps_selected_ids_and_order(client, session, create_channel, monkeypatch):
    channel = create_channel()
    clips = [Clip(provider="test", source_id=str(i), duration_s=30) for i in range(2)]
    session.add_all(clips)
    session.commit()
    selected = [clips[1].id, clips[0].id]
    enqueue = Mock()
    monkeypatch.setattr(job_routes, "enqueue_job", enqueue)

    response = client.post(
        "/api/jobs",
        json={
            "channel_id": channel["id"],
            "mode": "manual",
            "selected_clip_ids": selected,
        },
    )

    assert response.status_code == 201
    assert response.json()["selected_clip_ids"] == selected
    job = session.get(Job, response.json()["id"])
    assert [clip.id for clip in _pick_clips_for_manual(job, session)] == selected
    enqueue.assert_called_once_with(job.id)


@pytest.mark.parametrize("selected", [[], [999]])
def test_manual_rejects_empty_or_missing_selection(session, selected):
    with pytest.raises(ValueError):
        _pick_clips_for_manual(Job(selected_clip_ids=selected), session)
