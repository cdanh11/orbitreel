"""Tests for Studio projects API, worker state machine, inbox scanner, and archival scheduler."""

import io
import json
from types import SimpleNamespace

from PIL import Image
from sqlalchemy.orm import sessionmaker

from app.ai.base import (
    ProductAnalysis,
    SceneBadge,
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
)
from app.ai.editorial import ScriptComplianceVerdict
from app.core.config import get_settings
from app.models import Output, ProductionProject, ProjectScene, ProjectStatus
from app.services import scheduler, studio


def _png_bytes(color=(120, 180, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (128, 128), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _sample_social_package() -> SocialPackage:
    meta = SocialPlatformMeta(
        title="Tiêu đề test",
        caption="Caption test chi tiết",
        hashtags=["#test", "#videotool"],
        cta="Mua ngay nhé",
        thumbnail_text="TEST",
    )
    return SocialPackage(tiktok=meta, youtube=meta, facebook=meta, instagram=meta, x=meta)


def test_create_product_project_validation_and_success(
    client, create_channel, tmp_path, monkeypatch
):
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")
    ch = create_channel(name="Product Ch")
    enqueued = []
    monkeypatch.setattr(
        "app.api.routes.projects.enqueue_project", lambda pid, **kw: enqueued.append(pid)
    )

    # 0 images and no URL -> 422
    bad_empty = client.post(
        "/api/projects",
        data={"channel_id": ch["id"], "product_name": "Sản phẩm"},
    )
    assert bad_empty.status_code == 422

    # >10 images -> 422
    too_many = [("files", (f"img_{i}.png", _png_bytes(), "image/png")) for i in range(11)]
    bad_many = client.post(
        "/api/projects",
        data={"channel_id": ch["id"], "product_name": "Sản phẩm"},
        files=too_many,
    )
    assert bad_many.status_code == 422

    # Valid upload (2 images)
    files = [
        ("files", ("p1.png", _png_bytes((200, 50, 50)), "image/png")),
        ("files", ("p2.png", _png_bytes((50, 200, 50)), "image/png")),
    ]
    resp = client.post(
        "/api/projects",
        data={
            "channel_id": ch["id"],
            "product_name": "Máy pha cà phê mini",
            "price": "399k",
            "highlights": "Pha nhanh 30s",
            "aspect_ratio": "9:16",
            "language": "vi",
            "approval_mode": "review_output",
            "auto_run": "true",
        },
        files=files,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["title"] == "Máy pha cà phê mini"
    assert body["content_type"] == "product_affiliate"
    assert len(body["input_assets"]) == 2
    assert enqueued == [body["id"]]


def test_random_healing_project_zero_input(client, create_channel, monkeypatch):
    ch = create_channel(name="Healing Ch")
    enqueued = []
    monkeypatch.setattr(
        "app.api.routes.projects.enqueue_project", lambda pid, **kw: enqueued.append(pid)
    )

    resp = client.post("/api/projects/random-healing", json={})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["channel_id"] == ch["id"]
    assert data["content_type"] == "healing_random"
    assert data["aspect_ratio"] == "9:16"
    assert data["voice_enabled"] is False
    assert enqueued == [data["id"]]


def test_scan_inbox_creates_projects_once(client, create_channel, tmp_path, monkeypatch):
    ch = create_channel(name="Inbox Ch")
    inbox_dir = tmp_path / "inbox"
    proj_dir = tmp_path / "projects"
    monkeypatch.setattr(get_settings(), "inbox_dir", inbox_dir)
    monkeypatch.setattr(get_settings(), "project_assets_dir", proj_dir)
    monkeypatch.setattr(studio, "enqueue_project", lambda *a, **kw: None)

    folder_a = inbox_dir / "item-a"
    folder_a.mkdir(parents=True)
    (folder_a / "photo1.png").write_bytes(_png_bytes())
    (folder_a / "brief.json").write_text(
        json.dumps({"product_name": "Đèn ngủ mặt trăng", "price": "199k"}),
        encoding="utf-8",
    )

    folder_b = inbox_dir / "item-b"
    folder_b.mkdir(parents=True)
    (folder_b / "photo.jpg").write_bytes(_png_bytes())
    (folder_b / "brief.txt").write_text("Bình giữ nhiệt\nGiữ nóng 12 giờ", encoding="utf-8")

    # Empty folder should be skipped
    (inbox_dir / "empty-dir").mkdir(parents=True)

    resp1 = client.post(
        "/api/projects/scan-inbox", json={"channel_id": ch["id"], "auto_run": False}
    )
    assert resp1.status_code == 200, resp1.text
    d1 = resp1.json()
    assert d1["imported"] == 2
    assert d1["skipped"] == 1
    assert (folder_a / ".imported").exists()
    assert (folder_b / ".imported").exists()

    # Second scan must skip already imported folders
    resp2 = client.post(
        "/api/projects/scan-inbox", json={"channel_id": ch["id"], "auto_run": False}
    )
    assert resp2.status_code == 200
    d2 = resp2.json()
    assert d2["imported"] == 0
    assert d2["skipped"] == 3


def test_script_patch_upload_asset_approve_reject_delete(
    client, session, create_channel, tmp_path, monkeypatch
):
    ch = create_channel(name="Edit Ch")
    monkeypatch.setattr(get_settings(), "project_assets_dir", tmp_path / "projects")
    monkeypatch.setattr("app.api.routes.projects.enqueue_project", lambda *a, **kw: None)

    out_file = get_settings().out_dir / "test_proj_out.mp4"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(b"mp4")
    output = Output(
        channel_id=ch["id"],
        path=str(out_file),
        caption_text="Old",
        hashtags=[],
        duration_s=10.0,
    )
    session.add(output)
    session.flush()

    proj = ProductionProject(
        channel_id=ch["id"],
        title="Ban đầu",
        status=ProjectStatus.AWAITING_SCRIPT_APPROVAL.value,
        output_id=output.id,
        social_package={"tiktok": {"title": "TikTok", "caption": "Cap", "hashtags": ["#a"]}},
    )
    session.add(proj)
    session.flush()
    scene = ProjectScene(
        project_id=proj.id,
        scene_index=0,
        role="hook",
        narration_text="Câu cũ",
        on_screen_text="Chữ cũ",
        visual_type="stock_image",
        duration_s=5.0,
    )
    session.add(scene)
    session.commit()

    # Patch script
    patch_resp = client.patch(
        f"/api/projects/{proj.id}/script",
        json={
            "title": "Tiêu đề đã sửa",
            "scenes": [
                {
                    "id": scene.id,
                    "scene_index": 0,
                    "role": "hook",
                    "narration_text": "Câu mới",
                    "on_screen_text": "Chữ mới",
                    "visual_type": "product_image",
                    "duration_s": 6.5,
                }
            ],
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "Tiêu đề đã sửa"
    assert patch_resp.json()["scenes"][0]["narration_text"] == "Câu mới"
    assert patch_resp.json()["media_url"] is not None

    # Upload AI video clip to scene
    upload_resp = client.post(
        f"/api/projects/{proj.id}/scenes/{scene.id}/upload-asset",
        files={"file": ("flow_clip.mp4", b"fake-mp4-bytes", "video/mp4")},
    )
    assert upload_resp.status_code == 200
    s_data = upload_resp.json()["scenes"][0]
    assert s_data["asset_source"] == "user_upload"
    assert s_data["asset_license"] == "User Owned"
    assert s_data["visual_type"] == "ai_video_slot"

    # Run (resume after script)
    run_resp = client.post(f"/api/projects/{proj.id}/run", json={"resume_after_script": True})
    assert run_resp.status_code == 200
    assert run_resp.json()["status"] == ProjectStatus.SOURCING.value

    # Approve
    app_resp = client.post(f"/api/projects/{proj.id}/approve", json={"reason": "Test approve"})
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == ProjectStatus.APPROVED.value
    session.refresh(output)
    assert output.status == "picked"

    # Reject
    rej_resp = client.post(f"/api/projects/{proj.id}/reject", json={"reason": "Chưa đạt"})
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == ProjectStatus.REJECTED.value
    assert rej_resp.json()["error"] == "Chưa đạt"

    # List & Get & Delete
    list_resp = client.get("/api/projects")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    del_resp = client.delete(f"/api/projects/{proj.id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/projects/{proj.id}").status_code == 404


def test_process_project_product_pause_and_resume(engine, session, tmp_path, monkeypatch):
    from app.models import Channel

    ch = Channel(name="Worker Ch", slug="worker-ch", active=True)
    session.add(ch)
    session.commit()
    session.refresh(ch)

    img = tmp_path / "prod.png"
    img.write_bytes(_png_bytes())

    proj = ProductionProject(
        channel_id=ch.id,
        title="Video sản phẩm",
        content_type="product_affiliate",
        approval_mode="review_script",
        input_assets=[str(img)],
        brief_json={"product_name": "Tai nghe"},
    )
    session.add(proj)
    session.commit()
    session.refresh(proj)

    monkeypatch.setattr(
        studio,
        "analyze_product",
        lambda **_kw: ProductAnalysis(
            product_name="Tai nghe X",
            product_summary="Nghe hay",
            visual_features=["Đen nhám"],
            target_audience="Dân văn phòng",
            pain_points=["Ồn ào"],
            selling_points=["Chống ồn"],
            hook_angles=["Thử ngay"],
            tone="chân thật",
        ),
    )
    monkeypatch.setattr(
        studio,
        "generate_product_storyboard",
        lambda **_kw: StoryboardResult(
            title="Review Tai Nghe X",
            theme="tech",
            music_mood="upbeat",
            scenes=[
                SceneDraft(
                    role="hook",
                    narration_text="Nghe thử tai nghe này đi",
                    on_screen_text="TAI NGHE CHỐNG ỒN",
                    visual_type="product_image",
                    visual_query="headphones",
                    visual_prompt="headphones",
                    preferred_input_index=0,
                    motion_effect="zoom_in",
                    transition_in="fade",
                    sfx_cue="whoosh",
                    duration_s=5.0,
                    overlay_badge=SceneBadge(label="GIÁ", value="299k", position="top_right"),
                )
            ],
            social_package=_sample_social_package(),
        ),
    )

    monkeypatch.setattr(
        studio,
        "audit_script_compliance",
        lambda *_a, **_kw: ScriptComplianceVerdict(
            safety_score=95,
            quality_score=90,
            policy_flags=[],
            decision="passed",
            reasoning="Clean",
        ),
    )

    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    paused = studio.process_project(
        proj.id, resume_after_script=False, session_factory=SessionMaker
    )
    assert paused is not None
    assert paused.status == ProjectStatus.AWAITING_SCRIPT_APPROVAL.value
    assert len(paused.scenes) == 1

    # Mock sourcing, TTS, render, QA for resume
    def fake_sourcing(db, p):
        for s in p.scenes:
            s.asset_path = str(img)
            s.asset_source = "user_input"
            s.asset_license = "User Owned"
        db.commit()

    tts_wav = tmp_path / "tts.mp3"
    tts_wav.write_bytes(b"fake-tts")
    out_mp4 = tmp_path / "final.mp4"
    out_jpg = tmp_path / "final.jpg"
    out_mp4.write_bytes(b"mp4-content")
    out_jpg.write_bytes(b"jpg-content")

    monkeypatch.setattr(studio, "source_assets_for_project", fake_sourcing)
    monkeypatch.setattr(studio, "ensure_default_sfx", lambda: {})
    monkeypatch.setattr(studio, "_pick_studio_music", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        studio,
        "synthesize_tts_with_timings",
        lambda *_a, **_kw: SimpleNamespace(
            path=tts_wav,
            duration_s=3.2,
            word_timings=[{"word": "Nghe", "start_ms": 0, "end_ms": 300}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "render_project_video",
        lambda *_a, **_kw: SimpleNamespace(
            output_path=out_mp4,
            thumbnail_path=out_jpg,
            duration_s=5.0,
            width=1080,
            height=1920,
            scene_timings=[{"start_s": 0.0, "duration_s": 5.0}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "run_video_qa",
        lambda *_a, **_kw: {"passed": True, "score": 100, "checks": []},
    )

    finished = studio.process_project(
        proj.id, resume_after_script=True, session_factory=SessionMaker
    )
    assert finished is not None
    assert finished.status == ProjectStatus.AWAITING_REVIEW.value
    assert finished.progress == 100
    assert finished.output_id is not None
    assert finished.qa_report["passed"] is True


def test_process_project_healing_full_auto_skips_tts(engine, session, tmp_path, monkeypatch):
    from app.models import Channel

    ch = Channel(name="Healing Worker", slug="healing-worker", active=True)
    session.add(ch)
    session.commit()
    session.refresh(ch)

    proj = ProductionProject(
        channel_id=ch.id,
        title="Healing ngẫu nhiên",
        content_type="healing_random",
        approval_mode="full_auto",
        voice_enabled=False,
        brief_json={"duration_s": 24},
    )
    session.add(proj)
    session.commit()
    session.refresh(proj)

    monkeypatch.setattr(
        studio,
        "generate_random_healing_storyboard",
        lambda **_kw: StoryboardResult(
            title="Suối Chảy Rừng Xanh",
            theme="suoi_chay_rung_xanh",
            music_mood="healing",
            scenes=[
                SceneDraft(
                    role="healing_moment",
                    narration_text="Nước lặng lẽ trôi qua đá.",
                    on_screen_text="Nước lặng lẽ trôi qua đá.",
                    visual_type="stock_video",
                    visual_query="forest stream water",
                    visual_prompt="forest stream",
                    motion_effect="ken_burns",
                    transition_in="dissolve",
                    sfx_cue="none",
                    duration_s=8.0,
                )
            ],
            social_package=_sample_social_package(),
        ),
    )

    clip_path = tmp_path / "stream.mp4"
    clip_path.write_bytes(b"video")
    out_mp4 = tmp_path / "healing.mp4"
    out_jpg = tmp_path / "healing.jpg"
    out_mp4.write_bytes(b"mp4-content")
    out_jpg.write_bytes(b"jpg-content")

    def fake_sourcing(db, p):
        for s in p.scenes:
            s.asset_path = str(clip_path)
            s.asset_source = "pixabay"
            s.asset_license = "Pixabay Content License"
        db.commit()

    def tts_must_not_run(*_a, **_kw):
        raise AssertionError("TTS should not run when voice_enabled=False")

    monkeypatch.setattr(studio, "source_assets_for_project", fake_sourcing)
    monkeypatch.setattr(studio, "synthesize_tts_with_timings", tts_must_not_run)
    monkeypatch.setattr(studio, "ensure_default_sfx", lambda: {})
    monkeypatch.setattr(studio, "_pick_studio_music", lambda *_a, **_kw: None)
    monkeypatch.setattr(studio, "is_channel_connected", lambda _cid: False)
    monkeypatch.setattr(
        studio,
        "audit_script_compliance",
        lambda *_a, **_kw: ScriptComplianceVerdict(
            safety_score=96,
            quality_score=90,
            policy_flags=[],
            decision="passed",
            reasoning="Clean",
        ),
    )
    monkeypatch.setattr(
        studio,
        "render_project_video",
        lambda *_a, **_kw: SimpleNamespace(
            output_path=out_mp4,
            thumbnail_path=out_jpg,
            duration_s=8.0,
            width=1080,
            height=1920,
            scene_timings=[{"start_s": 0.0, "duration_s": 8.0}],
        ),
    )
    monkeypatch.setattr(
        studio,
        "run_video_qa",
        lambda *_a, **_kw: {"passed": True, "score": 100, "checks": []},
    )

    SessionMaker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    res = studio.process_project(proj.id, session_factory=SessionMaker)
    assert res is not None
    assert res.status == ProjectStatus.AWAITING_REVIEW.value
    assert res.output_id is not None

    session.expire_all()
    out_row = session.get(Output, res.output_id)
    assert out_row is not None
    assert out_row.status == "draft"


def test_scheduler_daily_archival_job_runs_cleanly(engine, monkeypatch):
    called = []
    monkeypatch.setattr(scheduler, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(
        "app.services.archival.archive_expired_outputs",
        lambda _s: called.append(True) or {"found": 0, "archived": 0, "skipped": 0},
    )
    scheduler._run_archival_job()
    assert called == [True]
