"""Tests for 2D Physics ASMR engine, Studio integration, API endpoint, and automation rules."""

import wave
from types import SimpleNamespace

import numpy as np

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.models import Channel, ProductionProject, ProjectStatus, PublishRecord
from app.render import asmr_audio
from app.render.physics_asmr import (
    PHYSICS_MODES,
    PhysicsASMRConfig,
    render_physics_asmr,
)
from app.render.qa import run_video_qa
from app.services import studio


def test_render_physics_asmr_plinko_and_ring_escape(tmp_path):
    for mode, lang, pal, scale in (
        ("plinko_maze", "en", "cyber_cyan", "pentatonic_warm"),
        ("ring_escape", "ja", "zen_sakura", "hirajoshi_jp"),
    ):
        res = render_physics_asmr(
            PhysicsASMRConfig(
                mode=mode,
                seed=42,
                width=360,
                height=640,
                fps=24,
                duration_s=3.0,
                language=lang,
                palette=pal,
                scale=scale,
                num_rings=5,
            ),
            output_dir=tmp_path / mode,
            channel_slug=f"test-{mode}",
        )
        assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
        assert res.thumbnail_path.exists() and res.thumbnail_path.stat().st_size > 1_000
        info = ff.probe(res.output_path)
        assert info.width == 360 and info.height == 640
        assert info.has_audio is True
        qa = run_video_qa(
            video_path=res.output_path,
            scenes=[
                {
                    "asset_source": "procedural_physics_2d",
                    "asset_license": "Original Procedural (OrbitReel Engine)",
                }
            ],
            expected_w=360,
            expected_h=640,
            expected_duration_s=res.duration_s,
        )
        assert qa["passed"] is True
        assert qa["score"] == 100


def test_physics_asmr_api_rule_and_studio_worker(
    client, engine, session, create_channel, tmp_path, monkeypatch
):
    ch_data = create_channel(name="JP ASMR Test", language="ja", market_region="JP")
    monkeypatch.setattr(get_settings(), "out_dir", tmp_path / "out")

    # 1. API endpoint creates project without running
    enq = []
    monkeypatch.setattr("app.api.routes.projects.enqueue_project", lambda pid: enq.append(pid))
    resp = client.post(
        "/api/projects/physics-asmr",
        json={
            "channel_id": ch_data["id"],
            "mode": "plinko_maze",
            "language": "ja",
            "duration_s": 30,
            "target_count": 2048,
            "arena_shape": "circle",
            "auto_run": True,
        },
    )
    assert resp.status_code == 201
    proj_json = resp.json()
    assert proj_json["content_type"] == "physics_asmr"
    assert proj_json["brief_json"]["target_count"] == 2048
    assert proj_json["brief_json"]["arena_shape"] == "circle"
    assert enq == [proj_json["id"]]

    # 2. AutomationRule kind=physics_asmr
    monkeypatch.setattr("app.services.studio.enqueue_project", lambda pid: enq.append(pid))
    monkeypatch.setattr("app.api.routes.automation.sync_automation_rule", lambda _r: None)
    rule_resp = client.post(
        "/api/automation/rules",
        json={
            "name": "Daily 2D ASMR",
            "channel_id": ch_data["id"],
            "kind": "physics_asmr",
            "cron": "0 7 * * *",
            "language": "ja",
            "aspect_ratio": "9:16",
            "config_json": {"mode": "ball_duel", "duration_s": 30},
        },
    )
    assert rule_resp.status_code == 201
    rule_id = rule_resp.json()["id"]
    run_resp = client.post(f"/api/automation/rules/{rule_id}/run-now")
    assert run_resp.status_code == 200
    assert run_resp.json()["created_count"] == 1

    # 3. End-to-end studio processing (fast small resolution render -> QA -> dry-run schedule)
    proj = session.get(ProductionProject, proj_json["id"])
    assert proj is not None
    proj.brief_json = {**(proj.brief_json or {}), "duration_s": 2.5, "fps": 24}
    session.commit()

    def _fast_render_exact(cfg, channel_slug="physics-asmr"):
        small = PhysicsASMRConfig(
            mode=cfg.mode,
            seed=cfg.seed,
            width=360,
            height=640,
            fps=24,
            duration_s=2.5,
            language=cfg.language,
            palette=cfg.palette,
            scale=cfg.scale,
            hook_text=cfg.hook_text,
            num_rings=4,
            map_variant=cfg.map_variant,
            melody=cfg.melody,
        )
        return render_physics_asmr(small, output_dir=tmp_path / "fast2", channel_slug=channel_slug)

    # Validate small 360x640 profile cleanly in QA
    monkeypatch.setattr(
        studio, "get_aspect_profile", lambda _r: SimpleNamespace(width=360, height=640)
    )
    monkeypatch.setattr(studio, "render_physics_asmr", _fast_render_exact)
    monkeypatch.setattr(studio, "is_channel_connected", lambda _cid: False)

    ch = session.get(Channel, ch_data["id"])
    assert ch is not None
    from sqlalchemy.orm import sessionmaker

    processed = studio.process_project(
        proj.id,
        session_factory=sessionmaker(bind=engine, autoflush=False, expire_on_commit=False),
    )
    assert processed is not None
    assert processed.status == ProjectStatus.APPROVED.value
    assert processed.qa_report["score"] == 100
    assert processed.qa_report["editorial_safety_score"] == 100
    assert processed.audience_analysis["map_variant"] == "auto"
    assert processed.audience_analysis["melody"] == "auto"
    assert processed.script_json["map_variant"] == "auto"
    assert processed.script_json["melody"] == "auto"
    pub = session.query(PublishRecord).filter(PublishRecord.project_id == proj.id).first()
    assert pub is not None
    assert pub.status == "scheduled"


def test_render_physics_asmr_v2_modes(tmp_path):
    assert len(PHYSICS_MODES) == 18
    for mode, lang, pal, scale in (
        ("ball_multiply", "en", "cyber_cyan", "interstellar_dorian"),
        ("pendulum_wave", "ja", "zen_sakura", "hirajoshi_jp"),
        ("block_breaker", "en", "solar_amber", "pentatonic_warm"),
    ):
        res = render_physics_asmr(
            PhysicsASMRConfig(
                mode=mode,
                seed=77,
                width=360,
                height=640,
                fps=24,
                duration_s=3.0,
                language=lang,
                palette=pal,
                scale=scale,
                target_count=256,
            ),
            output_dir=tmp_path / mode,
            channel_slug=f"test-{mode}",
        )
        assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
        assert res.thumbnail_path.exists() and res.thumbnail_path.stat().st_size > 1_000
        assert res.bounces > 0
        assert bool(res.winner)
        info = ff.probe(res.output_path)
        assert info.width == 360 and info.height == 640
        assert info.has_audio is True
        qa = run_video_qa(
            video_path=res.output_path,
            scenes=[
                {
                    "asset_source": "procedural_physics_2d",
                    "asset_license": "Original Procedural (OrbitReel Engine)",
                }
            ],
            expected_w=360,
            expected_h=640,
            expected_duration_s=res.duration_s,
        )
        assert qa["passed"] is True
        assert qa["score"] == 100


def test_hybrid_asmr_audio_melody_and_foley(tmp_path):
    events = [
        asmr_audio.AudioEvent(time_s=0.1, note_idx=0, x_norm=0.2, foley="glass_clink"),
        asmr_audio.AudioEvent(time_s=0.35, note_idx=1, x_norm=0.5, foley="wood_tock"),
        asmr_audio.AudioEvent(time_s=0.6, note_idx=2, x_norm=0.8, foley="bubble_bloop"),
        asmr_audio.AudioEvent(time_s=0.85, note_idx=3, x_norm=0.3, foley="slime_squish"),
        asmr_audio.AudioEvent(
            time_s=1.1, note_idx=4, x_norm=0.7, foley="gate_chime", is_chord=True
        ),
        asmr_audio.AudioEvent(time_s=1.4, note_idx=5, x_norm=0.4, foley="tile_flip"),
        asmr_audio.AudioEvent(
            time_s=1.7, note_idx=6, x_norm=0.5, foley="glass_shatter", event_type="boom"
        ),
    ]
    wav_path = tmp_path / "hybrid_test.wav"
    out_wav = asmr_audio.synthesize_hybrid_asmr_audio(
        events=events,
        duration_s=2.2,
        melody_name="canon_in_d",
        sample_rate=48000,
        wav_path=wav_path,
    )
    assert out_wav == wav_path
    assert wav_path.exists() and wav_path.stat().st_size > 100_000
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 48000
        frames = wf.getnframes()
        assert frames == int(2.2 * 48000)
        pcm = np.frombuffer(wf.readframes(frames), dtype=np.int16)
        assert int(np.max(np.abs(pcm))) > 1_000


def test_render_ball_multiply_both_map_variants(tmp_path):
    for variant, melody in (
        ("escape_gate", "canon_in_d"),
        ("multiplier_gates", "interstellar_pulse"),
    ):
        res = render_physics_asmr(
            PhysicsASMRConfig(
                mode="ball_multiply",
                seed=101,
                width=360,
                height=640,
                fps=24,
                duration_s=3.5,
                language="en",
                palette="cyber_cyan",
                melody=melody,
                map_variant=variant,
                target_count=256,
            ),
            output_dir=tmp_path / variant,
            channel_slug=f"test-{variant}",
        )
        assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
        assert res.bounces > 0
        assert bool(res.winner)
        info = ff.probe(res.output_path)
        assert info.width == 360 and info.height == 640
        assert info.has_audio is True
        qa = run_video_qa(
            video_path=res.output_path,
            scenes=[
                {
                    "asset_source": "procedural_physics_2d",
                    "asset_license": "Original Procedural (OrbitReel Engine)",
                }
            ],
            expected_w=360,
            expected_h=640,
            expected_duration_s=res.duration_s,
        )
        assert qa["passed"] is True
        assert qa["score"] == 100


def test_render_phase5c1_four_flagship_modes(tmp_path):
    for mode, lang, pal, melody in (
        ("softness_ladder_0_100", "en", "cyber_cyan", "fur_elise"),
        ("elements_honey_drop", "en", "solar_gold", "interstellar_pulse"),
        ("territory_war", "ja", "zen_sakura", "sakura_jp"),
        ("marble_race", "vi", "emerald_pulse", "moonlight_sonata"),
    ):
        res = render_physics_asmr(
            PhysicsASMRConfig(
                mode=mode,
                seed=55,
                width=360,
                height=640,
                fps=24,
                duration_s=3.5,
                language=lang,
                palette=pal,
                melody=melody,
            ),
            output_dir=tmp_path / mode,
            channel_slug=f"test-{mode}",
        )
        assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
        assert res.thumbnail_path.exists() and res.thumbnail_path.stat().st_size > 1_000
        assert res.bounces > 0
        assert bool(res.winner)
        info = ff.probe(res.output_path)
        assert info.width == 360 and info.height == 640
        assert info.has_audio is True
        qa = run_video_qa(
            video_path=res.output_path,
            scenes=[
                {
                    "asset_source": "procedural_physics_2d",
                    "asset_license": "Original Procedural (OrbitReel Engine)",
                }
            ],
            expected_w=360,
            expected_h=640,
            expected_duration_s=res.duration_s,
        )
        assert qa["passed"] is True
        assert qa["score"] == 100


def test_physics_asmr_api_persists_map_variant_and_melody(client, create_channel, monkeypatch):
    ch_data = create_channel(name="US ASMR Flagship", language="en", market_region="US")
    enq = []
    monkeypatch.setattr("app.api.routes.projects.enqueue_project", lambda pid: enq.append(pid))
    resp = client.post(
        "/api/projects/physics-asmr",
        json={
            "channel_id": ch_data["id"],
            "mode": "ball_multiply",
            "language": "en",
            "duration_s": 30,
            "target_count": 1024,
            "map_variant": "multiplier_gates",
            "melody": "canon_in_d",
            "auto_run": False,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["brief_json"]["map_variant"] == "multiplier_gates"
    assert data["brief_json"]["melody"] == "canon_in_d"
    assert enq == []


def test_hybrid_asmr_audio_phase5c2_foley_cues(tmp_path):
    events = [
        asmr_audio.AudioEvent(time_s=0.1, note_idx=0, x_norm=0.25, foley="hydraulic_hum"),
        asmr_audio.AudioEvent(time_s=0.4, note_idx=1, x_norm=0.5, foley="electric_zap"),
        asmr_audio.AudioEvent(time_s=0.7, note_idx=2, x_norm=0.75, foley="sand_crackle"),
        asmr_audio.AudioEvent(
            time_s=1.0, note_idx=3, x_norm=0.5, foley="hydraulic_hum", event_type="boom"
        ),
    ]
    wav_path = tmp_path / "hybrid_5c2.wav"
    out_wav = asmr_audio.synthesize_hybrid_asmr_audio(
        events=events,
        duration_s=1.6,
        melody_name="interstellar_pulse",
        sample_rate=48000,
        wav_path=wav_path,
    )
    assert out_wav == wav_path
    assert wav_path.exists() and wav_path.stat().st_size > 80_000
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 48000
        frames = wf.getnframes()
        assert frames == int(1.6 * 48000)
        pcm = np.frombuffer(wf.readframes(frames), dtype=np.int16)
        assert int(np.max(np.abs(pcm))) > 1_000


def test_render_phase5c2_seven_flagship_modes(tmp_path):
    for mode, lang, pal, melody in (
        ("viscosity_race", "en", "cyber_cyan", "canon_in_d"),
        ("five_elements_reactor", "en", "solar_gold", "interstellar_pulse"),
        ("hydraulic_press_2d", "vi", "cyber_cyan", "interstellar_pulse"),
        ("galton_board", "en", "emerald_pulse", "fur_elise"),
        ("gravity_sand", "ja", "zen_sakura", "sakura_jp"),
        ("domino_spiral", "en", "solar_gold", "moonlight_sonata"),
        ("xylophone_bounce", "en", "zen_sakura", "canon_in_d"),
    ):
        res = render_physics_asmr(
            PhysicsASMRConfig(
                mode=mode,
                seed=88,
                width=360,
                height=640,
                fps=24,
                duration_s=3.5,
                language=lang,
                palette=pal,
                melody=melody,
            ),
            output_dir=tmp_path / mode,
            channel_slug=f"test-{mode}",
        )
        assert res.output_path.exists() and res.output_path.stat().st_size > 10_000
        assert res.thumbnail_path.exists() and res.thumbnail_path.stat().st_size > 1_000
        assert res.bounces > 0
        assert bool(res.winner)
        info = ff.probe(res.output_path)
        assert info.width == 360 and info.height == 640
        assert info.has_audio is True
        qa = run_video_qa(
            video_path=res.output_path,
            scenes=[
                {
                    "asset_source": "procedural_physics_2d",
                    "asset_license": "Original Procedural (OrbitReel Engine)",
                }
            ],
            expected_w=360,
            expected_h=640,
            expected_duration_s=res.duration_s,
        )
        assert qa["passed"] is True
        assert qa["score"] == 100
