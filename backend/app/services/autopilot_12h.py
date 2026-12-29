"""12-hour automated ASMR production & surplus Google Flow multi-topic metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.locks import FileLock, LockAcquisitionError
from app.core.paths import DATA_DIR, OUT_DIR
from app.models import (
    ApprovalMode,
    Channel,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectStatus,
)
from app.render.physics_asmr import PhysicsASMRConfig, render_physics_asmr

logger = logging.getLogger(__name__)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
PROJECT_ROOT = Path(__file__).resolve().parents[3]
STATE_PATH = DATA_DIR / "autopilot_12h_state.json"
LOCK_PATH = DATA_DIR / "autopilot_12h.lock"

ASMR_ROTATION: list[dict[str, Any]] = [
    {
        "key": "ring_escape",
        "mode": "ring_escape",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 12,
        "palette_us": "cyber_cyan",
        "palette_jp": "cyber_cyan",
        "hook_en": "12 Rotating Neon Rings · Wait for Ring #12 Shatter",
        "hook_ja": "12層のネオンリング · 全破壊の瞬間まで待って",
        "title_en": "12 Rotating Neon Rings · Can One Ball Shatter All 12? #shorts",
        "title_ja": "【ASMR】12層の回転ネオンリングを全て破壊できるか？ #shorts",
        "desc_en": (
            "60 FPS neon physics ASMR: watch the accelerating orb shatter all 12 rotating rings. "
            "#asmr #satisfying #physics #shorts"
        ),
        "desc_ja": (
            "加速する光の玉が12層のネオンリングを次々と粉砕する60FPS物理ASMR。 "
            "#ASMR #癒し #物理シミュレーション #shorts"
        ),
        "tags_en": ["asmr", "satisfying", "oddly satisfying", "physics", "neon rings", "shorts"],
        "tags_ja": ["ASMR", "癒し", "物理シミュレーション", "ネオン", "満足動画", "shorts"],
    },
    {
        "key": "gravity_sand",
        "mode": "gravity_sand",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "solar_gold",
        "palette_jp": "cyber_cyan",
        "hook_en": "8-Layer Neon Crystal Sand · Wait for Full Crest",
        "hook_ja": "8層のネオン結晶砂 · 満杯の瞬間",
        "title_en": "8 Layers of Neon Crystal Sand · Oddly Satisfying ASMR #shorts",
        "title_ja": "【ASMR】8色のネオン結晶砂が層を作る究極の癒し映像 #shorts",
        "desc_en": (
            "8 glowing layers of falling crystal sand building up to the laser crest finale. "
            "60 FPS ASMR. #asmr #sand #satisfying #shorts"
        ),
        "desc_ja": (
            "8色のネオン結晶砂が美しく積み重なる60FPS癒しASMR。 "
            "#ASMR #砂アート #癒し #shorts"
        ),
        "tags_en": ["asmr", "sand art", "satisfying", "oddly satisfying", "neon", "shorts"],
        "tags_ja": ["ASMR", "砂アート", "癒し", "満足動画", "ネオン", "shorts"],
    },
    {
        "key": "domino_spiral",
        "mode": "domino_spiral",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "cyber_cyan",
        "palette_jp": "solar_gold",
        "hook_en": "180 Neon Dominos · Wait for Core Ignition",
        "hook_ja": "180枚のネオンドミノ · コア点火の瞬間",
        "title_en": "180 Neon Domino Spiral · Core Ignition ASMR #shorts",
        "title_ja": "【ASMR】180枚のネオンドミノ連鎖｜コア点火の瞬間 #shorts",
        "desc_en": (
            "180 glowing neon dominos spiraling inward to ignite the core reactor. "
            "60 FPS ASMR. #asmr #domino #satisfying #shorts"
        ),
        "desc_ja": (
            "180枚のネオンドミノが渦を巻いて中心コアを点火する60FPS物理ASMR。 "
            "#ASMR #ドミノ #癒し #shorts"
        ),
        "tags_en": ["asmr", "domino", "satisfying", "neon", "physics", "shorts"],
        "tags_ja": ["ASMR", "ドミノ", "癒し", "ネオン", "満足動画", "shorts"],
    },
    {
        "key": "xylophone_bounce",
        "mode": "xylophone_bounce",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "solar_gold",
        "palette_jp": "cyber_cyan",
        "hook_en": "Perfect Pitch Xylophone · Wait for Finale Gong",
        "hook_ja": "完璧な音階の鉄琴バウンス · フィナーレゴング",
        "title_en": "Perfect Pitch Neon Xylophone · Wait for the Finale Gong #shorts",
        "title_ja": "【ASMR】完璧な音階を奏でるネオン鉄琴｜フィナーレゴング #shorts",
        "desc_en": (
            "Glowing orbs cascade across tuned neon xylophone bars in perfect harmonic rhythm. "
            "#asmr #music #satisfying #shorts"
        ),
        "desc_ja": (
            "光の玉が完璧な音階でネオン鉄琴を跳ねる60FPS音楽ASMR。 "
            "#ASMR #音楽 #鉄琴 #癒し #shorts"
        ),
        "tags_en": ["asmr", "xylophone", "music", "satisfying", "pentatonic", "shorts"],
        "tags_ja": ["ASMR", "音楽", "鉄琴", "癒し", "満足動画", "shorts"],
    },
    {
        "key": "plinko_maze",
        "mode": "plinko_maze",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "cyber_cyan",
        "palette_jp": "cyber_cyan",
        "hook_en": "Neon Plinko Cascade · Which Slot Hits 10x?",
        "hook_ja": "光の玉ドロップ · 10xゴールなるか？",
        "title_en": "Neon Plinko Cascade · Will It Hit the 10x Jackpot Slot? #shorts",
        "title_ja": "【ASMR】光の玉ネオンプリンクロ｜10xゴールなるか？ #shorts",
        "desc_en": (
            "Cascading neon orbs bouncing through a luminous plinko maze toward the "
            "10x multiplier slot. #asmr #plinko #satisfying #shorts"
        ),
        "desc_ja": (
            "光の玉がネオン迷路を跳ねて10xゴールを目指す60FPS物理ASMR。 "
            "#ASMR #プリンクロ #癒し #shorts"
        ),
        "tags_en": ["asmr", "plinko", "satisfying", "physics", "neon", "shorts"],
        "tags_ja": ["ASMR", "プリンクロ", "物理シミュレーション", "癒し", "shorts"],
    },
    {
        "key": "galton_board",
        "mode": "galton_board",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "solar_gold",
        "palette_jp": "solar_gold",
        "hook_en": "1024 Beads Drop · Watch the Bell Curve Form",
        "hook_ja": "1024個の玉が織りなす正規分布ベルカーブ",
        "title_en": "1024 Glowing Beads Form a Perfect Bell Curve · ASMR #shorts",
        "title_ja": "【ASMR】1024個の光玉が完璧なベルカーブを描く瞬間 #shorts",
        "desc_en": (
            "1024 luminous beads cascade through a precision Galton board to form a "
            "perfect bell curve. #asmr #math #satisfying #shorts"
        ),
        "desc_ja": (
            "1024個の光の玉がゴルトンボードを通って美しい正規分布を描くASMR。 "
            "#ASMR #数学 #癒し #shorts"
        ),
        "tags_en": ["asmr", "galton board", "satisfying", "physics", "math", "shorts"],
        "tags_ja": ["ASMR", "ゴルトンボード", "数学", "癒し", "shorts"],
    },
    {
        "key": "ball_multiply_escape",
        "mode": "ball_multiply",
        "map_variant": "escape_gate",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "cyber_cyan",
        "palette_jp": "solar_gold",
        "hook_en": "1 Ball Doubles to 1024 · Escape the Spinning Ring",
        "hook_ja": "1玉が1024個に倍増 · 回転リング脱出ASMR",
        "title_en": "1 Ball Escapes & Doubles to 1024 · Supernova ASMR #shorts",
        "title_ja": "【ASMR】回転リングを脱出して1024個に倍増する光の玉 #shorts",
        "desc_en": (
            "Every bounce through the spinning escape gate doubles the glowing orbs "
            "until 1024 trigger Supernova. #asmr #satisfying #shorts"
        ),
        "desc_ja": (
            "回転する脱出ゲートを通るたびに倍増し、1024個でスーパーノヴァを起こす"
            "60FPS物理ASMR。 #ASMR #癒し #shorts"
        ),
        "tags_en": ["asmr", "satisfying", "1024 balls", "supernova", "physics", "shorts"],
        "tags_ja": ["ASMR", "癒し", "物理シミュレーション", "満足動画", "shorts"],
    },
    {
        "key": "marble_race",
        "mode": "marble_race",
        "map_variant": "auto",
        "arena_shape": "circle",
        "target_count": 1024,
        "num_rings": 10,
        "palette_us": "solar_gold",
        "palette_jp": "cyber_cyan",
        "hook_en": "Neon Marble Elimination Race · Who Survives?",
        "hook_ja": "ネオンマーブルサバイバルレース · 勝者は誰？",
        "title_en": "Neon Marble Elimination Race · Wait for the Final Winner #shorts",
        "title_ja": "【ASMR】ネオンマーブルサバイバルレース｜最後の勝者は？ #shorts",
        "desc_en": (
            "High-speed neon marble elimination race with crisp impact audio and Act 3 finale. "
            "#asmr #marblerace #satisfying #shorts"
        ),
        "desc_ja": (
            "白熱のネオンマーブルサバイバルレース！心地よい衝突音の60FPS ASMR。 "
            "#ASMR #マーブルレース #癒し #shorts"
        ),
        "tags_en": ["asmr", "marble race", "satisfying", "physics", "neon", "shorts"],
        "tags_ja": ["ASMR", "マーブルレース", "癒し", "満足動画", "shorts"],
    },
]

FLOW_SURPLUS_TOPICS: list[dict[str, str]] = [
    {
        "slug": "scifi_what_if",
        "theme": "Sci-Fi What-If Mini-Film",
        "example_en": "What if Earth's gravity reversed for 5 seconds?",
        "example_ja": "もし地球の重力が5秒間だけ逆転したら？",
    },
    {
        "slug": "hd2d_pixel_mystery",
        "theme": "HD-2D Isometric Pixel Art Urban Mystery",
        "example_en": "The 3 AM subway train that only appears in the rain",
        "example_ja": "雨の夜だけ現れる午前3時の地下鉄",
    },
    {
        "slug": "miniature_diorama",
        "theme": "Miniature Tilt-Shift Diorama Cozy Story",
        "example_en": "Inside a clockwork tea shop built inside a walnut shell",
        "example_ja": "クルミの殻の中の小さな時計仕掛けの紅茶店",
    },
    {
        "slug": "surreal_healing",
        "theme": "Surreal Nature & Dreamscape Healing",
        "example_en": "A bioluminescent bamboo forest where raindrops float upward",
        "example_ja": "雨粒が空へ昇る、光る竹林の夜",
    },
    {
        "slug": "cyberpunk_microstory",
        "theme": "Cyberpunk Future Tech Micro-Story",
        "example_en": "A retired delivery robot planting the last seed in Neo-Tokyo",
        "example_ja": "ネオ東京で最後の種を植える旧式配達ロボット",
    },
    {
        "slug": "psychology_paradox",
        "theme": "Psychology / Paradox Visual Metaphor",
        "example_en": "Why a mirror room feels infinite until one candle goes out",
        "example_ja": "ロウソクが一本消えるまで無限に続く鏡の部屋",
    },
]


def _default_state() -> dict[str, Any]:
    return {
        "enabled": False,
        "interval_hours": 12,
        "schedule_hours_vn": [8, 20],
        "last_asmr_run_at": None,
        "last_flow_run_date": None,
        "asmr_rotation_index": 0,
        "flow_topic_index": 0,
        "history": [],
    }


def load_state() -> dict[str, Any]:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not STATE_PATH.exists():
        state = _default_state()
        save_state(state)
        return state
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        logger.error("Corrupt autopilot state JSON at %s: %s", STATE_PATH, exc)
        raise RuntimeError(f"Corrupt autopilot state JSON at {STATE_PATH}: {exc}") from exc
    if not isinstance(raw, dict):
        logger.error("Invalid autopilot state structure at %s (expected dict)", STATE_PATH)
        raise RuntimeError(
            f"Invalid autopilot state structure at {STATE_PATH}: expected JSON object"
        )
    base = _default_state()
    base.update(raw)
    return base


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def set_enabled(enabled: bool) -> dict[str, Any]:
    with FileLock(LOCK_PATH, blocking=True):
        state = load_state()
        state["enabled"] = bool(enabled)
        save_state(state)
    return get_status()


def get_status() -> dict[str, Any]:
    state = load_state()
    idx = int(state.get("asmr_rotation_index") or 0) % len(ASMR_ROTATION)
    flow_idx = int(state.get("flow_topic_index") or 0) % len(FLOW_SURPLUS_TOPICS)
    return {
        **state,
        "next_asmr_item": ASMR_ROTATION[idx],
        "next_flow_topic": FLOW_SURPLUS_TOPICS[flow_idx],
        "flow_topics_pool": FLOW_SURPLUS_TOPICS,
    }


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        den = float(den_s)
        return float(num_s) / den if den > 0 else 0.0
    return float(rate_str)


def _verify_media(mp4_path: Path) -> dict[str, Any]:
    settings = get_settings()
    ffprobe_bin = str(settings.resolve_ffprobe())
    ffmpeg_bin = str(settings.resolve_ffmpeg())

    probe_raw = subprocess.check_output(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate",
            "-of",
            "json",
            str(mp4_path),
        ],
        text=True,
    )
    probe_json = json.loads(probe_raw or "{}")
    dur = float((probe_json.get("format") or {}).get("duration") or 0.0)
    streams = probe_json.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise RuntimeError(f"QA failed for {mp4_path.name}: missing video stream")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    fps = _parse_fps(video_stream.get("r_frame_rate")) or _parse_fps(
        video_stream.get("avg_frame_rate")
    )
    if width <= 0 or height <= 0 or fps <= 0.0:
        raise RuntimeError(
            f"QA failed for {mp4_path.name}: invalid video stream {width}x{height}@{fps:.2f}fps"
        )

    vol_stderr = subprocess.run(
        [ffmpeg_bin, "-i", str(mp4_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    ).stderr
    mean_db = -99.0
    for line in vol_stderr.splitlines():
        if "mean_volume:" in line:
            try:
                mean_db = float(line.split("mean_volume:")[1].strip().split()[0])
            except Exception:
                pass
    if dur < 10.0 or mean_db <= -35.0:
        raise RuntimeError(
            f"QA failed for {mp4_path.name}: dur={dur:.2f}s mean_volume={mean_db} dB"
        )
    return {
        "duration_s": round(dur, 2),
        "mean_volume_db": mean_db,
        "width": width,
        "height": height,
        "fps": round(fps, 2),
    }


def _compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _deterministic_seed(date_str: str, key: str, channel_slug: str) -> int:
    digest = hashlib.sha256(f"{date_str}:{key}:{channel_slug}".encode()).hexdigest()
    return int(digest[:8], 16) % 2_147_483_647 or 1


def _select_next_rotation_item(state: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    start_idx = int(state.get("asmr_rotation_index") or 0) % len(ASMR_ROTATION)
    recent_keys = {
        str(entry.get("mode_or_topic") or "")
        for entry in (state.get("history") or [])[:4]
        if isinstance(entry, dict) and entry.get("status") != "failed"
    }
    recent_titles: set[str] = set()
    try:
        with SessionLocal() as db:
            rows = db.scalars(
                select(ProductionProject.title).order_by(ProductionProject.id.desc()).limit(12)
            ).all()
            recent_titles = {str(t or "").strip() for t in rows if t}
    except Exception as exc:
        logger.debug("Skipping DB recent-title check: %s", exc)

    for offset in range(len(ASMR_ROTATION)):
        idx = (start_idx + offset) % len(ASMR_ROTATION)
        candidate = ASMR_ROTATION[idx]
        if (
            candidate["key"] not in recent_keys
            and candidate["title_en"] not in recent_titles
            and candidate["title_ja"] not in recent_titles
        ):
            return idx, candidate
    return start_idx, ASMR_ROTATION[start_idx]


def _resolve_channel(db, preferred_id: int, market_region: str) -> Channel | None:
    ch = db.get(Channel, preferred_id)
    if ch is not None:
        return ch
    return db.scalar(
        select(Channel)
        .where(Channel.market_region == market_region, Channel.active.is_(True))
        .order_by(Channel.id.asc())
        .limit(1)
    )


def _run_channel_asmr_unit(
    *,
    item: dict[str, Any],
    date_str: str,
    channel_slug: str,
    preferred_channel_id: int,
    market_region: str,
    language: str,
    palette: str,
    scale: str,
    hook_text: str,
    title: str,
    description: str,
    tags: list[str],
    out_root: Path,
) -> dict[str, Any]:
    """Render, QA-verify, and stage 1 channel ASMR video into DB as awaiting_review."""
    try:
        channel_dir = out_root / date_str / channel_slug
        channel_dir.mkdir(parents=True, exist_ok=True)
        seed = _deterministic_seed(date_str, item["key"], channel_slug)

        cfg = PhysicsASMRConfig(
            mode=item["mode"],
            map_variant=item["map_variant"],
            arena_shape=item["arena_shape"],
            target_count=int(item["target_count"]),
            num_rings=int(item["num_rings"]),
            fps=60,
            duration_s=32.0,
            language=language,
            palette=palette,
            scale=scale,
            hook_text=hook_text,
            seed=seed,
        )
        res = render_physics_asmr(cfg, output_dir=channel_dir, channel_slug=channel_slug)
        stamp = datetime.now(VN_TZ).strftime("%H%M%S")
        mp4_path = channel_dir / f"asmr_{item['key']}_{channel_slug}_{stamp}.mp4"
        Path(res.output_path).replace(mp4_path)

        qa = _verify_media(mp4_path)
        sha256 = _compute_sha256(mp4_path)

        project_id: int | None = None
        output_id: int | None = None
        with SessionLocal() as db:
            ch = _resolve_channel(db, preferred_channel_id, market_region)
            if ch is not None:
                output = Output(
                    channel_id=ch.id,
                    path=str(mp4_path),
                    caption_text=description[:1000],
                    hashtags=list(tags),
                    duration_s=float(qa["duration_s"]),
                    status=OutputStatus.PICKED.value,
                    seed=seed,
                    content_sha256=sha256,
                    contains_synthetic_media=False,
                    social_package={
                        "youtube": {
                            "title": title,
                            "caption": description,
                            "hashtags": list(tags),
                        }
                    },
                )
                db.add(output)
                db.flush()
                project = ProductionProject(
                    channel_id=ch.id,
                    title=title[:200],
                    content_type="physics_asmr",
                    source_mode="autopilot_12h",
                    status=ProjectStatus.AWAITING_REVIEW.value,
                    progress=100,
                    language=language,
                    aspect_ratio="9:16",
                    approval_mode=ApprovalMode.REVIEW_OUTPUT.value,
                    voice_enabled=False,
                    pillar="asmr",
                    series_slug=item["key"],
                    contains_synthetic_media=False,
                    social_package={
                        "youtube": {
                            "title": title,
                            "caption": description,
                            "hashtags": list(tags),
                        }
                    },
                    qa_report=qa,
                    output_id=output.id,
                )
                db.add(project)
                db.commit()
                db.refresh(output)
                db.refresh(project)
                output_id = output.id
                project_id = project.id
            else:
                logger.warning(
                    "No active %s channel found in DB; staged %s on disk only",
                    market_region,
                    mp4_path,
                )

        return {
            "ok": True,
            "channel_slug": channel_slug,
            "file": str(mp4_path),
            "seed": seed,
            "content_sha256": sha256,
            "qa": qa,
            "output_id": output_id,
            "project_id": project_id,
            "status": ProjectStatus.AWAITING_REVIEW.value,
            "error": None,
        }
    except Exception as exc:
        logger.exception("Autopilot 12h channel unit %s failed: %s", channel_slug, exc)
        return {
            "ok": False,
            "channel_slug": channel_slug,
            "file": None,
            "seed": None,
            "content_sha256": None,
            "qa": None,
            "output_id": None,
            "project_id": None,
            "status": "failed",
            "error": str(exc),
        }


def run_asmr_batch(force: bool = False) -> dict[str, Any]:
    """Render localized ASMR Shorts (US + JP) and stage as awaiting_review (no auto-upload)."""
    lock = FileLock(LOCK_PATH, blocking=False)
    try:
        lock.acquire()
    except LockAcquisitionError:
        return {"skipped": True, "reason": "already_running"}

    try:
        state = load_state()
        if not force and not state.get("enabled", False):
            return {"skipped": True, "reason": "disabled"}

        last_raw = state.get("last_asmr_run_at")
        now_utc = datetime.now(UTC)
        if not force and isinstance(last_raw, str) and last_raw:
            try:
                last_dt = datetime.fromisoformat(last_raw)
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=UTC)
                if (now_utc - last_dt) < timedelta(hours=11, minutes=30):
                    return {
                        "skipped": True,
                        "reason": "within_12h_window",
                        "last_asmr_run_at": last_raw,
                    }
            except ValueError:
                pass

        idx, item = _select_next_rotation_item(state)
        date_str = datetime.now(VN_TZ).strftime("%Y-%m-%d")
        out_root = get_settings().out_dir or OUT_DIR

        us_unit = _run_channel_asmr_unit(
            item=item,
            date_str=date_str,
            channel_slug="us-en",
            preferred_channel_id=4,
            market_region="US",
            language="en",
            palette=item["palette_us"],
            scale="pentatonic_warm",
            hook_text=item["hook_en"],
            title=item["title_en"],
            description=item["desc_en"],
            tags=item["tags_en"],
            out_root=out_root,
        )
        jp_unit = _run_channel_asmr_unit(
            item=item,
            date_str=date_str,
            channel_slug="jp-ja",
            preferred_channel_id=6,
            market_region="JP",
            language="ja",
            palette=item["palette_jp"],
            scale="hirajoshi_jp",
            hook_text=item["hook_ja"],
            title=item["title_ja"],
            description=item["desc_ja"],
            tags=item["tags_ja"],
            out_root=out_root,
        )

        any_ok = us_unit["ok"] or jp_unit["ok"]
        both_ok = us_unit["ok"] and jp_unit["ok"]
        batch_status = (
            ProjectStatus.AWAITING_REVIEW.value
            if both_ok
            else ("partial_awaiting_review" if any_ok else "failed")
        )
        errors = [u["error"] for u in (us_unit, jp_unit) if u.get("error")]

        record = {
            "ts": now_utc.isoformat(),
            "kind": "asmr",
            "mode_or_topic": item["key"],
            "us_file": us_unit["file"],
            "jp_file": jp_unit["file"],
            "us_qa": us_unit["qa"],
            "jp_qa": jp_unit["qa"],
            "us_project_id": us_unit["project_id"],
            "jp_project_id": jp_unit["project_id"],
            "us_seed": us_unit["seed"],
            "jp_seed": jp_unit["seed"],
            "status": batch_status,
            "error": "; ".join(errors) if errors else None,
        }
        if any_ok:
            state["last_asmr_run_at"] = now_utc.isoformat()
            state["asmr_rotation_index"] = (idx + 1) % len(ASMR_ROTATION)
        history = list(state.get("history") or [])
        history.insert(0, record)
        state["history"] = history[:20]
        save_state(state)
        logger.info(
            "Autopilot 12h staged %s (%s) -> US project=%s JP project=%s",
            item["key"],
            batch_status,
            us_unit["project_id"],
            jp_unit["project_id"],
        )
        return record
    except Exception as exc:
        logger.exception("Autopilot 12h run_asmr_batch failed: %s", exc)
        try:
            state = load_state()
            history = list(state.get("history") or [])
            history.insert(
                0,
                {
                    "ts": datetime.now(UTC).isoformat(),
                    "kind": "asmr",
                    "mode_or_topic": "error",
                    "status": "failed",
                    "error": str(exc),
                },
            )
            state["history"] = history[:20]
            save_state(state)
        except Exception:
            logger.exception("Failed to persist autopilot error state")
        return {"skipped": False, "status": "failed", "error": str(exc)}
    finally:
        lock.release()


def maybe_run_startup_catchup() -> dict[str, Any]:
    """Run ASMR batch on startup if enabled and >= 12h elapsed since last run."""
    state = load_state()
    if not state.get("enabled", False):
        return {"skipped": True, "reason": "disabled"}
    return run_asmr_batch(force=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="OrbitReel 12h Autopilot CLI")
    parser.add_argument(
        "--run-asmr",
        action="store_true",
        help="Run 1 ASMR batch (respects 12h window unless --force)",
    )
    parser.add_argument("--force", action="store_true", help="Force run even within 12h window")
    parser.add_argument("--status", action="store_true", help="Print current autopilot status JSON")
    args = parser.parse_args()

    if args.run_asmr:
        res = run_asmr_batch(force=args.force)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(get_status(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
