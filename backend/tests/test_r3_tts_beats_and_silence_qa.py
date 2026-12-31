"""R3: Beat-synced EN/JA TTS (no pre-reveal spoiler) + silence rejection (< -35 dB)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import edge_tts
import pytest

from app.core import db as core_db
from app.core.config import get_settings
from app.models import Channel, CreativeIdea, Job, JobStatus, ProductionProject
from app.render import experiment_templates
from app.render.experiment_engine import render_experiment_video
from app.render.voice_verified import _measure_mean_volume_db
from app.services.experiment_worker import build_experiment_worker, enqueue_experiment_job
from app.services.production_engine import ProductionState


def _make_audible_mp3_bytes() -> bytes:
    ffmpeg_bin = str(get_settings().resolve_ffmpeg())
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.2",
            "-f",
            "mp3",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def _patch_edge_tts_audible(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    mp3_bytes = _make_audible_mp3_bytes()
    seen_texts: list[str] = []

    class _FakeComm:
        def __init__(self, text: str, **kwargs: Any) -> None:
            seen_texts.append(text)

        async def stream(self):
            yield {"type": "audio", "data": mp3_bytes}

    monkeypatch.setattr(edge_tts, "Communicate", _FakeComm)
    return seen_texts


def test_r3_beat_narrations_no_pre_reveal_spoiler_en_and_ja() -> None:
    assert hasattr(experiment_templates, "build_beat_narrations"), (
        "build_beat_narrations helper is missing"
    )
    forbidden = {
        "p3_galton": ["22.6", "22.4", "Answer: B", "正解: B", "far more paths", "ずっと多い"],
        "a1_binary_search": ["Answer: A", "正解: A", "halves the range", "半分になる", "FOUND"],
        "v1_brachistochrone": [
            "0.81",
            "1.01",
            "Answer: B",
            "正解: B",
            "gains speed early",
            "早く加速",
        ],
    }
    for tpl in ("p3_galton", "a1_binary_search", "v1_brachistochrone"):
        for lang in ("en", "ja"):
            pre_txt, rev_txt = experiment_templates.build_beat_narrations(
                tpl, lang, {"template": tpl, "language": lang}, {}
            )
            assert pre_txt.strip()
            assert rev_txt.strip()
            for tok in forbidden[tpl]:
                assert tok not in pre_txt, f"Pre-reveal narration for {tpl}/{lang} leaked {tok!r}"


def test_r3_render_with_beat_synced_tts_is_audible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_texts = _patch_edge_tts_audible(monkeypatch)
    res = render_experiment_video(
        {
            "template": "p3_galton",
            "language": "en",
            "width": 360,
            "height": 640,
            "fps": 6,
            "duration_s": 28.0,
            "balls": 400,
            "voice_enabled": True,
        },
        seed=101,
        output_dir=tmp_path,
    )
    assert len(seen_texts) == 2, f"Expected 2 TTS segments (pre + reveal), got {len(seen_texts)}"
    assert "pre_reveal_narration" in res.proof
    assert "reveal_narration" in res.proof
    assert int(res.proof.get("reveal_audio_delay_ms", 0)) >= int(
        float(res.proof.get("t_sim_end_s", 0)) * 1000
    )
    mean_db = _measure_mean_volume_db(get_settings().resolve_ffmpeg(), res.video_path)
    assert mean_db >= -35.0, f"Muxed video is unexpectedly silent: {mean_db:.1f} dB"


def test_r3_worker_qa_fails_on_silent_video(tmp_path: Path) -> None:
    with core_db.SessionLocal() as s:
        ch = Channel(
            name="OrbitReel US",
            slug="orbitreel-us",
            niche="math",
            market_region="US",
            language="en",
            timezone="America/New_York",
            active=True,
        )
        s.add(ch)
        s.flush()
        idea = CreativeIdea(
            channel_id=ch.id,
            pillar="math",
            title="Silent Test",
            hook_question="?",
            hypothesis="!",
            simulation_spec_json={
                "code": "P3",
                "template": "p3_galton",
                "width": 360,
                "height": 640,
                "fps": 6,
                "duration_s": 6.0,
                "balls": 200,
                "voice_enabled": False,
            },
            status="idea",
        )
        s.add(idea)
        s.commit()
        s.refresh(idea)
        job = enqueue_experiment_job(s, channel_id=ch.id, idea_id=idea.id, seed=101)
        job_id = job.id

    worker = build_experiment_worker(
        session_factory=core_db.SessionLocal,
        output_root=tmp_path / "out",
    )
    for _ in range(5):
        if worker.run_once() is None:
            break

    with core_db.SessionLocal() as s:
        j = s.get(Job, job_id)
        assert j is not None
        assert j.step_state != ProductionState.AWAITING_REVIEW.value
        assert j.step_state != ProductionState.QA_PASSED.value
        assert j.status in (JobStatus.FAILED.value, JobStatus.QUEUED.value)
        assert j.error and ("silent" in j.error.lower() or "-35" in j.error)
        proj = s.query(ProductionProject).first()
        assert proj is not None
        assert proj.status != "awaiting_review"
