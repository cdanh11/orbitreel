"""Tests for Phase 5F Pure-Code 3D/Vector Explainer Engine, YouTube Radar, API & Automation."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from app.core.config import get_settings
from app.models import AutomationKind, ProductionProject
from app.providers import explainer_catalog, youtube_radar
from app.render import explainer_pipeline
from app.services import studio

_SAMPLE_ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <title>Kurzgesagt – In a Nutshell</title>
  <entry>
    <id>yt:video:abc12345</id>
    <yt:videoId>abc12345</yt:videoId>
    <title>What Happens Inside a Neutron Star?</title>
    <link rel="alternate" href="https://www.youtube.com/watch?v=abc12345"/>
    <author><name>Kurzgesagt – In a Nutshell</name></author>
    <published>2026-12-10T14:00:00+00:00</published>
    <media:group>
      <media:description>A journey into cosmic density and nuclear pasta.</media:description>
    </media:group>
  </entry>
</feed>
"""


def test_load_explainer_catalog_flags_priority_science() -> None:
    styles = explainer_catalog.load_explainer_catalog()
    assert len(styles) >= 100
    slugs = {s.slug for s in styles}
    for priority_slug in explainer_catalog.SCIENCE_PRIORITY_SLUGS:
        assert priority_slug in slugs
    priority_items = [s for s in styles if s.is_priority_science]
    assert len(priority_items) == len(explainer_catalog.SCIENCE_PRIORITY_SLUGS)
    # Priority science styles must be sorted ahead of non-priority styles
    assert styles[0].is_priority_science is True
    assert styles[0].slug == explainer_catalog.SCIENCE_PRIORITY_SLUGS[0]


def test_youtube_radar_atom_parsing_and_oembed_matching(monkeypatch) -> None:
    def _fake_get(url: str, **kwargs):
        if "feeds/videos.xml" in url:
            return SimpleNamespace(
                status_code=200,
                text=_SAMPLE_ATOM_XML,
                raise_for_status=lambda: None,
            )
        if "youtube.com/oembed" in url:
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "title": "How a CPU Works in 3D",
                    "author_name": "Branch Education",
                    "author_url": "https://www.youtube.com/@BranchEducation",
                    "thumbnail_url": "https://i.ytimg.com/vi/xyz/hqdefault.jpg",
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(youtube_radar.httpx, "get", _fake_get)

    ideas = youtube_radar.fetch_benchmark_rss_ideas(
        style_slugs=["kurzgesagt-cosmos"],
        limit_per_channel=2,
    )
    assert len(ideas) == 1
    assert ideas[0].video_id == "abc12345"
    assert ideas[0].style_slug == "kurzgesagt-cosmos"
    assert "Neutron Star" in ideas[0].title

    match = youtube_radar.inspect_reference_youtube_url("https://www.youtube.com/watch?v=xyz")
    assert match["style_slug"] == "branch-hardware-3d"
    assert match["author_name"] == "Branch Education"


def test_explainer_pipeline_readcheck_repair_loop_and_render(tmp_path: Path, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "cache_dir", tmp_path / "cache")
    monkeypatch.setattr(settings, "out_dir", tmp_path / "out")
    monkeypatch.setattr(settings, "explainer_max_repair_attempts", 3)

    monkeypatch.setattr(
        explainer_pipeline,
        "get_explainer_engine_status",
        lambda: {"ready": True, "total_styles": 132},
    )
    monkeypatch.setattr(
        explainer_pipeline,
        "generate_structured",
        lambda *a, **kw: explainer_pipeline.ExplainerBlueprint(
            title="Prism Light Splitting",
            hook_line="Why does white light split?",
            theme="optics",
            bgm="editorial_pulse",
            visual_concept="3D glass prism dispersing rainbow rays",
            chapters=[
                explainer_pipeline.ExplainerChapter(
                    title="Hook",
                    start_s=0.0,
                    end_s=10.0,
                    narration="White light holds every rainbow color inside.",
                    on_screen_label="WHITE LIGHT",
                    visual_action="Prism enters beam",
                    sfx="whoosh",
                ),
                explainer_pipeline.ExplainerChapter(
                    title="Payoff",
                    start_s=10.0,
                    end_s=22.0,
                    narration="Blue bends sharper than red inside crystal.",
                    on_screen_label="REFRACTION",
                    visual_action="Spectrum spreads out",
                    sfx="chime",
                ),
            ],
            social_package=explainer_pipeline.SocialPackage(
                tiktok=explainer_pipeline.SocialPlatformMeta(title="t", caption="c"),
                youtube=explainer_pipeline.SocialPlatformMeta(title="Prism Light", caption="c"),
                facebook=explainer_pipeline.SocialPlatformMeta(title="f", caption="c"),
                instagram=explainer_pipeline.SocialPlatformMeta(title="i", caption="c"),
                x=explainer_pipeline.SocialPlatformMeta(title="x", caption="c"),
            ),
        ),
    )

    gen_calls: list[str] = []

    def _fake_generate_text(prompt: str, **kwargs) -> str:
        gen_calls.append(prompt)
        if len(gen_calls) == 1:
            return "<html><body><!-- broken round 1 --></body></html>"
        return "<html><body><!-- repaired round 2 --></body></html>"

    monkeypatch.setattr(explainer_pipeline, "generate_text", _fake_generate_text)

    readcheck_rounds = {"count": 0}
    commands_seen: list[str] = []

    def _fake_run_cmd(
        cmd: list[str], *, cwd: Path, env: dict[str, str], timeout_s: int, label: str
    ):
        commands_seen.append(label)
        if label == "readcheck.mjs":
            readcheck_rounds["count"] += 1
            if readcheck_rounds["count"] == 1:
                raise RuntimeError("Text collision detected between headline and chip")
            return SimpleNamespace(stdout="readcheck ok", stderr="", returncode=0)

        if label == "mix_master.py":
            out_idx = cmd.index("--out") + 1
            Path(cmd[out_idx]).write_bytes(b"RIFFdemo")
            return SimpleNamespace(stdout=json.dumps({"duration": 22.0}), stderr="", returncode=0)

        if label == "render-video.mjs":
            mp4_path = Path(cmd[cmd.index("--out") + 1])
            poster_path = Path(cmd[cmd.index("--poster") + 1])
            mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 2048)
            Image.new("RGB", (640, 360), (14, 24, 48)).save(poster_path, format="WEBP")
            return SimpleNamespace(stdout="rendered", stderr="", returncode=0)

        raise AssertionError(f"Unexpected command label: {label}")

    monkeypatch.setattr(explainer_pipeline, "_run_cmd", _fake_run_cmd)
    monkeypatch.setattr(
        explainer_pipeline.ff,
        "probe",
        lambda _p: SimpleNamespace(
            duration=22.0, width=1920, height=1080, fps=30.0, has_audio=True
        ),
    )

    result = explainer_pipeline.render_explainer_3d(
        topic="Why White Light Splits Into a Rainbow",
        style_slug="kurzgesagt-cosmos",
        aspect_ratio="16:9",
        duration_s=22,
        language="en",
        voice_enabled=False,
        output_dir=tmp_path / "out_render",
    )

    assert len(gen_calls) == 2
    assert "Text collision" in gen_calls[1]
    assert readcheck_rounds["count"] == 2
    assert result.repair_attempts == 1
    assert "mix_master.py" in commands_seen
    assert "render-video.mjs" in commands_seen
    assert result.output_path.exists()
    assert result.thumbnail_path.exists()
    assert result.html_path is not None and "repaired round 2" in result.html_path.read_text()


def test_explainer_rest_endpoints_and_automation_rule(
    client, session, create_channel, monkeypatch
) -> None:
    ch = create_channel(name="Explainer US", language="en", market_region="US")

    monkeypatch.setattr(
        "app.api.routes.projects.fetch_benchmark_rss_ideas",
        lambda limit_per_channel=3: [
            youtube_radar.BenchmarkVideoIdea(
                video_id="vid99",
                title="Inside a Black Hole",
                channel_handle="@ScienceClicEN",
                channel_name="ScienceClic English",
                url="https://www.youtube.com/watch?v=vid99",
                published_at="2026-12-12T00:00:00Z",
                style_slug="blackhole-glsl",
                summary="Relativity visualization",
                suggested_angle="3D spacetime curvature",
            )
        ],
    )

    r_status = client.get("/api/projects/explainer-status")
    assert r_status.status_code == 200
    assert "ready" in r_status.json()
    assert r_status.json()["total_styles"] >= 100

    r_styles = client.get("/api/projects/explainer-styles?priority_only=true")
    assert r_styles.status_code == 200
    styles = r_styles.json()
    assert len(styles) == len(explainer_catalog.SCIENCE_PRIORITY_SLUGS)
    assert all(item["is_priority_science"] for item in styles)

    r_radar = client.get("/api/projects/explainer-radar?limit=5")
    assert r_radar.status_code == 200
    radar = r_radar.json()
    assert len(radar) == 1
    assert radar[0]["style_slug"] == "blackhole-glsl"

    r_create = client.post(
        "/api/projects/explainer-3d",
        json={
            "channel_id": ch["id"],
            "topic": "Why Neutron Stars Spin So Fast",
            "style_slug": "kurzgesagt-cosmos",
            "aspect_ratio": "16:9",
            "duration_s": 60,
            "language": "en",
            "voice_enabled": True,
            "auto_run": False,
        },
    )
    assert r_create.status_code == 201, r_create.text
    created = r_create.json()
    assert created["content_type"] == "explainer_3d"
    assert created["aspect_ratio"] == "16:9"
    assert created["brief_json"]["style_slug"] == "kurzgesagt-cosmos"

    # AutomationRule kind=explainer_3d creates an explainer_3d project cleanly
    enq: list[int] = []
    monkeypatch.setattr("app.services.studio.enqueue_project", lambda pid: enq.append(pid))
    monkeypatch.setattr("app.api.routes.automation.sync_automation_rule", lambda _r: None)

    r_rule = client.post(
        "/api/automation/rules",
        json={
            "name": "Daily 3D Explainer",
            "channel_id": ch["id"],
            "kind": AutomationKind.EXPLAINER_3D.value,
            "cron": "0 19 * * *",
            "aspect_ratio": "16:9",
            "language": "en",
            "voice_enabled": True,
            "config_json": {"style_slug": "exploded-3d", "duration_s": 75},
        },
    )
    assert r_rule.status_code == 201, r_rule.text
    rule_id = r_rule.json()["id"]

    res = studio.run_automation_rule(rule_id, session_factory=lambda: session)
    assert res["status"] == "success"
    assert res["created_count"] == 1
    proj_id = res["project_ids"][0]
    proj = session.get(ProductionProject, proj_id)
    assert proj is not None
    assert proj.content_type == "explainer_3d"
    assert proj.brief_json["style_slug"] == "exploded-3d"
    assert enq[-1] == proj_id
