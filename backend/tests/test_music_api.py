import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings


def write_wav(path: Path, seconds: float = 2.0, rate: int = 8000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(rate * seconds))


@pytest.fixture()
def music_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "music"
    directory.mkdir()
    monkeypatch.setattr(get_settings(), "music_dir", directory)
    return directory


def test_scan_reads_mood_and_duration(client: TestClient, music_dir: Path) -> None:
    write_wav(music_dir / "lofi" / "dem-dai.wav")
    write_wav(music_dir / "calm" / "bien-lang.wav", seconds=3.0)

    result = client.post("/api/music/scan").json()
    assert result == {"added": 2, "removed": 0, "total": 2}

    tracks = {item["title"]: item for item in client.get("/api/music").json()}
    assert tracks["dem-dai"]["mood"] == "lofi"
    assert tracks["dem-dai"]["duration_s"] == pytest.approx(2.0, abs=0.05)
    assert tracks["bien-lang"]["mood"] == "calm"
    assert tracks["bien-lang"]["duration_s"] == pytest.approx(3.0, abs=0.05)
    assert tracks["dem-dai"]["license"] == "royalty-free"


def test_scan_is_idempotent(client: TestClient, music_dir: Path) -> None:
    write_wav(music_dir / "calm" / "lap-lai.wav")
    assert client.post("/api/music/scan").json()["added"] == 1
    assert client.post("/api/music/scan").json() == {"added": 0, "removed": 0, "total": 1}


def test_scan_drops_tracks_removed_from_disk(client: TestClient, music_dir: Path) -> None:
    track = music_dir / "calm" / "mat-di.wav"
    write_wav(track)
    client.post("/api/music/scan")

    track.unlink()
    assert client.post("/api/music/scan").json() == {"added": 0, "removed": 1, "total": 0}
    assert client.get("/api/music").json() == []


def test_scan_ignores_other_files(client: TestClient, music_dir: Path) -> None:
    (music_dir / "calm").mkdir(parents=True)
    (music_dir / "calm" / "ghi-chu.txt").write_text("không phải nhạc", encoding="utf-8")
    assert client.post("/api/music/scan").json() == {"added": 0, "removed": 0, "total": 0}


def test_track_at_music_root_defaults_to_calm(client: TestClient, music_dir: Path) -> None:
    write_wav(music_dir / "khong-co-mood.wav")
    client.post("/api/music/scan")
    assert client.get("/api/music").json()[0]["mood"] == "calm"


def test_delete_music(client: TestClient, music_dir: Path) -> None:
    write_wav(music_dir / "calm" / "se-xoa.wav")
    client.post("/api/music/scan")
    track_id = client.get("/api/music").json()[0]["id"]

    assert client.delete(f"/api/music/{track_id}").status_code == 204
    assert client.get("/api/music").json() == []
    assert client.delete(f"/api/music/{track_id}").status_code == 404


def test_scan_leaves_the_file_on_disk(client: TestClient, music_dir: Path) -> None:
    track = music_dir / "calm" / "giu-lai.wav"
    write_wav(track)
    client.post("/api/music/scan")
    client.delete(f"/api/music/{client.get('/api/music').json()[0]['id']}")
    assert track.exists()
