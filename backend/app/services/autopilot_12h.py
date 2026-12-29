"""12-hour automated ASMR production & surplus Google Flow multi-topic metadata."""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from app.publishers.youtube import _load_credentials
from app.render.physics_asmr import PhysicsASMRConfig, render_physics_asmr

logger = logging.getLogger(__name__)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
PROJECT_ROOT = Path(__file__).resolve().parents[3]
STATE_PATH = PROJECT_ROOT / "data" / "autopilot_12h_state.json"
RUNS_DIR = PROJECT_ROOT / "cutroom_demos" / "autopilot_runs"

_RUN_LOCK = threading.Lock()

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
        "desc_en": "60 FPS neon physics ASMR: watch the accelerating orb shatter all 12 rotating rings. #asmr #satisfying #physics #shorts",
        "desc_ja": "加速する光の玉が12層のネオンリングを次々と粉砕する60FPS物理ASMR。 #ASMR #癒し #物理シミュレーション #shorts",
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
        "desc_en": "8 glowing layers of falling crystal sand building up to the laser crest finale. 60 FPS ASMR. #asmr #sand #satisfying #shorts",
        "desc_ja": "8色のネオン結晶砂が美しく積み重なる60FPS癒しASMR。 #ASMR #砂アート #癒し #shorts",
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
        "desc_en": "180 glowing neon dominos spiraling inward to ignite the core reactor. 60 FPS ASMR. #asmr #domino #satisfying #shorts",
        "desc_ja": "180枚のネオンドミノが渦を巻いて中心コアを点火する60FPS物理ASMR。 #ASMR #ドミノ #癒し #shorts",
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
        "desc_en": "Glowing orbs cascade across tuned neon xylophone bars in perfect harmonic rhythm. #asmr #music #satisfying #shorts",
        "desc_ja": "光の玉が完璧な音階でネオン鉄琴を跳ねる60FPS音楽ASMR。 #ASMR #音楽 #鉄琴 #癒し #shorts",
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
        "desc_en": "Cascading neon orbs bouncing through a luminous plinko maze toward the 10x multiplier slot. #asmr #plinko #satisfying #shorts",
        "desc_ja": "光の玉がネオン迷路を跳ねて10xゴールを目指す60FPS物理ASMR。 #ASMR #プリンクロ #癒し #shorts",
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
        "desc_en": "1024 luminous beads cascade through a precision Galton board to form a perfect bell curve. #asmr #math #satisfying #shorts",
        "desc_ja": "1024個の光の玉がゴルトンボードを通って美しい正規分布を描くASMR。 #ASMR #数学 #癒し #shorts",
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
        "desc_en": "Every bounce through the spinning escape gate doubles the glowing orbs until 1024 trigger Supernova. #asmr #satisfying #shorts",
        "desc_ja": "回転する脱出ゲートを通るたびに倍増し、1024個でスーパーノヴァを起こす60FPS物理ASMR。 #ASMR #癒し #shorts",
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
        "desc_en": "High-speed neon marble elimination race with crisp impact audio and Act 3 finale. #asmr #marblerace #satisfying #shorts",
        "desc_ja": "白熱のネオンマーブルサバイバルレース！心地よい衝突音の60FPS ASMR。 #ASMR #マーブルレース #癒し #shorts",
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
        "enabled": True,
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
        base = _default_state()
        if isinstance(raw, dict):
            base.update(raw)
        return base
    except Exception as exc:
        logger.warning("Failed to read autopilot state, resetting: %s", exc)
        state = _default_state()
        save_state(state)
        return state


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def set_enabled(enabled: bool) -> dict[str, Any]:
    with _RUN_LOCK:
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


def _verify_media(mp4_path: Path) -> dict[str, Any]:
    dur = float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(mp4_path),
            ],
            text=True,
        ).strip()
    )
    vol_stderr = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-af", "volumedetect", "-f", "null", "-"],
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
        raise RuntimeError(f"QA failed for {mp4_path.name}: dur={dur:.2f}s mean_volume={mean_db} dB")
    return {"duration_s": round(dur, 2), "mean_volume_db": mean_db}


def _next_us_golden_publish_at_iso() -> str:
    """Return next US Prime Time slot (22:00 VN = 15:00Z / 10:00 EST)."""
    now_vn = datetime.now(VN_TZ)
    candidate_vn = now_vn.replace(hour=22, minute=0, second=0, microsecond=0)
    if now_vn >= candidate_vn - timedelta(minutes=15):
        candidate_vn = candidate_vn + timedelta(days=1)
    return candidate_vn.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _upload_public_youtube(
    channel_id: int,
    file_path: Path,
    title: str,
    description: str,
    tags: list[str],
    category_id: str = "24",
    default_language: str = "en-US",
    default_audio_language: str = "en-US",
    publish_at: str | None = None,
) -> str:
    creds = _load_credentials(channel_id)
    if creds is None:
        raise RuntimeError(f"Missing or expired OAuth credentials for channel_id={channel_id}")
    youtube = build("youtube", "v3", credentials=creds)
    status_obj: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else "public",
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_obj["publishAt"] = publish_at
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": category_id,
            "defaultLanguage": default_language,
            "defaultAudioLanguage": default_audio_language,
        },
        "status": status_obj,
    }
    media = MediaFileUpload(str(file_path), chunksize=4 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _status, resp = req.next_chunk()
    vid = str(resp.get("id") or "")
    return f"https://www.youtube.com/shorts/{vid}"


def run_asmr_batch(force: bool = False) -> dict[str, Any]:
    """Render 1 localized ASMR Short (US + JP) and publish Public to YouTube."""
    if not _RUN_LOCK.acquire(blocking=False):
        return {"skipped": True, "reason": "already_running"}

    try:
        state = load_state()
        if not force and not state.get("enabled", True):
            return {"skipped": True, "reason": "disabled"}

        last_raw = state.get("last_asmr_run_at")
        now_utc = datetime.now(UTC)
        if not force and isinstance(last_raw, str) and last_raw:
            try:
                last_dt = datetime.fromisoformat(last_raw)
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=UTC)
                if (now_utc - last_dt) < timedelta(hours=11, minutes=30):
                    return {"skipped": True, "reason": "within_12h_window", "last_asmr_run_at": last_raw}
            except ValueError:
                pass

        idx = int(state.get("asmr_rotation_index") or 0) % len(ASMR_ROTATION)
        item = ASMR_ROTATION[idx]
        stamp = datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
        run_dir = RUNS_DIR / f"{stamp}_{item['key']}"
        run_dir.mkdir(parents=True, exist_ok=True)

        us_cfg = PhysicsASMRConfig(
            mode=item["mode"],
            map_variant=item["map_variant"],
            arena_shape=item["arena_shape"],
            target_count=int(item["target_count"]),
            num_rings=int(item["num_rings"]),
            fps=60,
            duration_s=32.0,
            language="en",
            palette=item["palette_us"],
            scale="pentatonic_warm",
            hook_text=item["hook_en"],
        )
        jp_cfg = PhysicsASMRConfig(
            mode=item["mode"],
            map_variant=item["map_variant"],
            arena_shape=item["arena_shape"],
            target_count=int(item["target_count"]),
            num_rings=int(item["num_rings"]),
            fps=60,
            duration_s=32.0,
            language="ja",
            palette=item["palette_jp"],
            scale="hirajoshi_jp",
            hook_text=item["hook_ja"],
        )

        us_res = render_physics_asmr(us_cfg, output_dir=run_dir, channel_slug="us-en")
        us_mp4 = run_dir / f"asmr_{item['key']}_us_en.mp4"
        Path(us_res.output_path).replace(us_mp4)
        us_qa = _verify_media(us_mp4)

        jp_res = render_physics_asmr(jp_cfg, output_dir=run_dir, channel_slug="jp-ja")
        jp_mp4 = run_dir / f"asmr_{item['key']}_jp_ja.mp4"
        Path(jp_res.output_path).replace(jp_mp4)
        jp_qa = _verify_media(jp_mp4)

        us_publish_at = _next_us_golden_publish_at_iso()
        us_url = _upload_public_youtube(
            channel_id=4,
            file_path=us_mp4,
            title=item["title_en"],
            description=item["desc_en"],
            tags=item["tags_en"],
            default_language="en-US",
            default_audio_language="en-US",
            publish_at=us_publish_at,
        )
        jp_url = _upload_public_youtube(
            channel_id=6,
            file_path=jp_mp4,
            title=item["title_ja"],
            description=item["desc_ja"],
            tags=item["tags_ja"],
            default_language="ja",
            default_audio_language="ja",
            publish_at=None,
        )

        record = {
            "ts": now_utc.isoformat(),
            "kind": "asmr",
            "mode_or_topic": item["key"],
            "us_url": us_url,
            "jp_url": jp_url,
            "us_file": str(us_mp4),
            "jp_file": str(jp_mp4),
            "us_qa": us_qa,
            "jp_qa": jp_qa,
            "status": "published",
            "error": None,
        }
        state["last_asmr_run_at"] = now_utc.isoformat()
        state["asmr_rotation_index"] = (idx + 1) % len(ASMR_ROTATION)
        history = list(state.get("history") or [])
        history.insert(0, record)
        state["history"] = history[:20]
        save_state(state)
        logger.info("Autopilot 12h published %s -> US=%s JP=%s", item["key"], us_url, jp_url)
        return record
    except Exception as exc:
        logger.exception("Autopilot 12h run_asmr_batch failed: %s", exc)
        state = load_state()
        history = list(state.get("history") or [])
        history.insert(
            0,
            {
                "ts": datetime.now(UTC).isoformat(),
                "kind": "asmr",
                "mode_or_topic": "error",
                "us_url": None,
                "jp_url": None,
                "status": "failed",
                "error": str(exc),
            },
        )
        state["history"] = history[:20]
        save_state(state)
        return {"skipped": False, "status": "failed", "error": str(exc)}
    finally:
        _RUN_LOCK.release()


def maybe_run_startup_catchup() -> dict[str, Any]:
    """Run ASMR batch on startup if enabled and >= 12h elapsed since last run."""
    state = load_state()
    if not state.get("enabled", True):
        return {"skipped": True, "reason": "disabled"}
    return run_asmr_batch(force=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="OrbitReel 12h Autopilot CLI")
    parser.add_argument("--run-asmr", action="store_true", help="Run 1 ASMR batch (respects 12h window unless --force)")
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
