"""Weekly Google Flow Series Prompt Studio service (manual copy-paste workflow)."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.ai.gemini import GeminiError, collect_api_keys, generate_structured
from app.core.config import get_settings
from app.services.flow_topic_brain import (
    build_blueprint_from_topic,
    research_and_evaluate_flow_topics,
)
from app.services.flow_topic_evaluator import EvaluatedTopicCandidate

MarketRegion = Literal["US", "JP"]
FormatMode = Literal["short_3d", "hybrid_longform"]
FlowActionType = Literal["veo_i2v", "veo_extend_chain", "local_sim_cutaway"]
ScheduleSlot = Literal["daily_50cr", "weekend_longform", "adhoc"]
ChannelRotation = Literal["alternate", "US", "JP"]

_STORE_LOCK = threading.Lock()
_CONFIG_LOCK = threading.Lock()
_DEFAULT_VEO_CREDIT_COST = 10
_MONTHLY_RESERVE_LIMIT = 1000

_CHANNEL_BY_REGION: dict[MarketRegion, dict[str, Any]] = {
    "US": {
        "channel_id": 4,
        "language": "en-US",
        "pillar_style": "What-If Fast 3D Storytelling",
    },
    "JP": {
        "channel_id": 6,
        "language": "ja",
        "pillar_style": "Precision Calm 3D Atelier",
    },
}


class FlowCharacterAnchor(BaseModel):
    name: str
    role: str
    ref_tag: str
    immutable_descriptor: str
    image_prompt: str
    negative_prompt: str


class FlowLocationAnchor(BaseModel):
    id: str
    name: str
    ref_tag: str
    lighting_palette: str
    image_prompt: str


class FlowUsageStep(BaseModel):
    step_number: int
    title: str
    detail: str
    tip: str


class FlowScenePrompt(BaseModel):
    scene_number: int
    chapter: str
    title: str
    duration_s: int
    credit_cost: int
    flow_action_type: FlowActionType
    required_refs: list[str] = Field(default_factory=list)
    location_ref_id: str
    keyframe_prompt: str
    flow_video_prompt: str
    camera_motion: str
    continuity_note: str
    narration_script: str
    completed: bool = False


class FlowSeriesPack(BaseModel):
    id: str
    week_label: str
    episode_number: int
    channel_id: int
    market_region: MarketRegion
    language: Literal["en-US", "ja"]
    aspect_ratio: Literal["9:16", "16:9"]
    format_mode: FormatMode
    series_slug: str
    title: str
    logline: str
    credit_estimate: int
    flow_clip_count: int
    contains_synthetic_media: bool = True
    generation_source: Literal["curated_template", "gemini"] = "curated_template"
    schedule_slot: ScheduleSlot = "adhoc"
    target_date: str = ""
    archetype: str = "what_if_physics"
    topic_score: int = 88
    verdict: str = ""
    evaluator_unit: str = ""
    sequel_hook: str = ""
    created_at: str
    character_anchor: FlowCharacterAnchor
    location_anchors: list[FlowLocationAnchor]
    usage_guide: list[FlowUsageStep]
    scenes: list[FlowScenePrompt]


class FlowDailyAutoprepConfig(BaseModel):
    daily_autoprep_enabled: bool = True
    daily_prep_hour: int = Field(default=8, ge=0, le=23)
    daily_prep_minute: int = Field(default=30, ge=0, le=59)
    channel_rotation: ChannelRotation = "alternate"
    preferred_archetype: str = ""
    use_ai_discovery: bool = False
    last_daily_prep_date: str | None = None
    last_daily_region: MarketRegion | None = None


class _GeminiSceneDraft(BaseModel):
    chapter: str
    title: str
    location_ref_id: str
    action_description: str
    camera_motion: str
    keyframe_action: str
    narration_script: str


class _GeminiSeriesDraft(BaseModel):
    title: str
    logline: str
    character_name: str
    character_role: str
    character_immutable_descriptor: str
    character_image_prompt: str
    location_1_name: str
    location_1_lighting: str
    location_1_image_prompt: str
    location_2_name: str
    location_2_lighting: str
    location_2_image_prompt: str
    scenes: list[_GeminiSceneDraft]


DEFAULT_USAGE_GUIDE: list[FlowUsageStep] = [
    FlowUsageStep(
        step_number=1,
        title="Mở Google Flow & tạo Project mới cho tập tuần này",
        detail=(
            "Truy cập labs.google/fx/tools/flow, tạo 1 project đặt tên theo mã Series "
            "(VD: US-EP01). Chọn đúng tỷ lệ khung hình 9:16 (Short) hoặc 16:9 (Long-Form)."
        ),
        tip="Mỗi tuần chỉ cần thao tác 1 lần, giữ mọi asset của tập trong đúng 1 project.",
    ),
    FlowUsageStep(
        step_number=2,
        title="Tạo & Ghim ảnh gốc Character + Location Anchors (0 credit)",
        detail=(
            "Copy Prompt Nhân vật và 2 Prompt Bối cảnh ở mục Series Bible dán vào chế độ "
            "tạo ảnh (Image) trên Flow. Lưu lại các ảnh rõ mặt, không dị tật làm ảnh tham chiếu."
        ),
        tip="Không bao giờ tạo video ngay từ text thuần nếu chưa khóa được ảnh nhân vật.",
    ),
    FlowUsageStep(
        step_number=3,
        title="Tạo ảnh tĩnh Keyframe cho Cảnh 01 & kiểm tra khớp mặt (0 credit)",
        detail=(
            "Đính kèm ảnh Character Anchor + Location #1, dán 'Prompt tạo Frame ảnh tĩnh' "
            "của Cảnh 01. Chỉ khi ảnh ra đúng trang phục, góc mặt và ánh sáng mới chuyển sang Veo."
        ),
        tip="Bước này tốn 0 credit video nhưng giúp tránh mất oan 10 credit/clip bị lỗi mặt.",
    ),
    FlowUsageStep(
        step_number=4,
        title="Dán Prompt Video Cảnh 01 vào Veo (Image-to-Video · 10 credit)",
        detail=(
            "Chọn ảnh Keyframe Cảnh 01 vừa duyệt làm Start Frame, copy 'Prompt Video dán Flow' "
            "của Cảnh 01 và bấm Generate. Đợi render xong rồi tích 'Đã xong cảnh này'."
        ),
        tip="Kiểm tra nhanh chuyển động tay/vật thể sau khi xong trước khi nối cảnh tiếp.",
    ),
    FlowUsageStep(
        step_number=5,
        title="Nối tiếp Cảnh 02 → N bằng Extend hoặc Last Frame → First Frame",
        detail=(
            "Với cảnh cùng bối cảnh, bấm Extend trên clip vừa tạo hoặc chụp Last Frame làm "
            "Start Frame mới + đính kèm Character Anchor, rồi dán Prompt Cảnh tiếp theo. "
            "Nếu chuyển sang Location #2, dùng lại Character Anchor + Location #2."
        ),
        tip="Không để quá 2–3 bối cảnh trong cùng 1 tập để người xem không bị rối mạch truyện.",
    ),
    FlowUsageStep(
        step_number=6,
        title="Tải clip về inbox/ để OrbitReel dựng Cutroom & gán nhãn AI",
        detail=(
            "Tải toàn bộ clip .mp4 đã xong về thư mục inbox/ của OrbitReel, mở trang Xưởng "
            "để quét inbox, ghép TTS/SFX/caption (-14 LUFS) và đánh dấu "
            "containsSyntheticMedia = True trước khi duyệt đăng."
        ),
        tip="Giữ nguyên badge công khai nội dung AI theo chuẩn YouTube/Meta 2026–2027.",
    ),
]


def _default_store_path() -> Path:
    return get_settings().data_dir / "flow_series_packs.json"


def _current_week_label() -> str:
    now = datetime.now(UTC)
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _series_catalog() -> dict[MarketRegion, list[dict[str, Any]]]:
    return {
        "US": [
            {
                "series_slug": "us-gravity-anomaly-lab",
                "title": "What Happens If Gravity Flips Inside a Glass Lab?",
                "logline": (
                    "Dr. Maya Vance tests a containment sphere that briefly reverses gravity "
                    "every 8 seconds inside a sealed glass chamber."
                ),
                "character": FlowCharacterAnchor(
                    name="Dr. Maya Vance",
                    role="Lead Containment Physicist",
                    ref_tag="@CHAR_MAYA",
                    immutable_descriptor=(
                        "Dr. Maya Vance, 28yo athletic woman, sharp jawline, chestnut hair in a "
                        "neat low bun, silver-rimmed safety glasses, charcoal turtleneck under a "
                        "crisp white tailored lab coat with amber stripe on left sleeve, "
                        "3D stylized Pixar-grade semi-realistic CGI, consistent facial features"
                    ),
                    image_prompt=(
                        "Character turnaround reference sheet, three views (front, 3/4 side, "
                        "profile) on neutral warm gray studio backdrop, Dr. Maya Vance, 28yo "
                        "woman, chestnut low bun, silver-rimmed safety glasses, charcoal "
                        "turtleneck, crisp white lab coat with amber sleeve stripe, clean 3D CGI "
                        "cinematic lighting, 85mm lens, ultra-clean anatomy, no text, no watermark"
                    ),
                    negative_prompt=(
                        "changing hair color, extra fingers, distorted glasses, anime flat 2D, "
                        "watermark, text overlay, blurry face, clothing swap"
                    ),
                ),
                "locations": [
                    FlowLocationAnchor(
                        id="loc_1",
                        name="Glass Zero-G Containment Chamber",
                        ref_tag="@LOC_CHAMBER",
                        lighting_palette="Cool cyan overhead LEDs + warm amber warning strip",
                        image_prompt=(
                            "Empty futuristic circular glass physics containment chamber, brushed "
                            "titanium floor grid, central levitating brass pedestal, cool cyan "
                            "rim lights and warm amber accent strip, 3D CGI architectural render, "
                            "clean depth of field, no people, no text"
                        ),
                    ),
                    FlowLocationAnchor(
                        id="loc_2",
                        name="Sub-Level Control Deck",
                        ref_tag="@LOC_DECK",
                        lighting_palette="Deep slate shadows + soft amber console glow",
                        image_prompt=(
                            "Empty glass-walled laboratory control deck overlooking the "
                            "containment chamber, curved matte-black telemetry desk with subtle "
                            "amber indicator dials, soft volumetric light, 3D CGI film still, "
                            "no people, no readable text"
                        ),
                    ),
                ],
                "beats": [
                    {
                        "chapter": "01 · Hook",
                        "title": "The Floating Droplet Warning",
                        "loc_id": "loc_1",
                        "action": (
                            "holds a glowing cobalt ferrofluid sphere over the brass pedestal as "
                            "tiny water droplets suddenly lift upward past her safety glasses"
                        ),
                        "camera": "Tight medium close-up pushing slowly in (dolly-in)",
                        "keyframe": (
                            "standing beside the brass pedestal, holding a glowing cobalt sphere, "
                            "surprised expression as tiny droplets float upward near her face"
                        ),
                        "script": (
                            "Wait—watch the water droplets. Gravity inside this chamber is about "
                            "to invert in three seconds."
                        ),
                    },
                    {
                        "chapter": "02 · Setup",
                        "title": "Locking the Containment Switch",
                        "loc_id": "loc_2",
                        "action": (
                            "strides to the glass-walled control console and presses the heavy "
                            "amber mechanical lever while watching the chamber through the glass"
                        ),
                        "camera": "Over-the-shoulder tracking shot toward the glass wall",
                        "keyframe": (
                            "at the Sub-Level Control Deck pressing an amber lever, looking "
                            "through the glass into the lit containment chamber"
                        ),
                        "script": (
                            "We sealed the outer glass at two atmospheres so nothing inside can "
                            "escape when the core pulses."
                        ),
                    },
                    {
                        "chapter": "03 · Escalation",
                        "title": "First Inversion Pulse",
                        "loc_id": "loc_1",
                        "action": (
                            "releases the cobalt sphere; it snaps upward toward the ceiling glass "
                            "and splits into twelve orbiting liquid mirrors around her"
                        ),
                        "camera": "Smooth vertical tilt following the rising spheres",
                        "keyframe": (
                            "inside the glass chamber looking up as twelve metallic liquid "
                            "spheres orbit mid-air above the pedestal"
                        ),
                        "script": (
                            "At point-eight G inverted, surface tension turns one sphere into "
                            "twelve perfect floating mirrors."
                        ),
                    },
                    {
                        "chapter": "04 · Twist",
                        "title": "Resonance Lock & Hair Float",
                        "loc_id": "loc_1",
                        "action": (
                            "reaches carefully toward the central hovering sphere as loose strands "
                            "of her hair and lab coat hem gently float upward in zero-G"
                        ),
                        "camera": "Slow 30-degree orbital arc around subject and spheres",
                        "keyframe": (
                            "reaching toward the glowing central sphere, coat hem floating "
                            "slightly, dramatic cyan and amber rim light"
                        ),
                        "script": (
                            "Here is the catch nobody predicted: the spheres are not floating—they "
                            "are locking into a geometric lattice."
                        ),
                    },
                    {
                        "chapter": "05 · Payoff",
                        "title": "Snap-Down Harmonic Landing",
                        "loc_id": "loc_1",
                        "action": (
                            "taps her wrist timer; gravity snaps back to normal and all twelve "
                            "spheres land silently in a symmetric ring on the brass pedestal"
                        ),
                        "camera": "Wide-to-medium pull-back revealing the symmetric ring",
                        "keyframe": (
                            "standing calmly as twelve glowing spheres rest in a perfect circle "
                            "on the brass pedestal"
                        ),
                        "script": (
                            "Zero spill, perfect symmetry. Would you step inside for eight "
                            "seconds? Next episode, we double the mass."
                        ),
                    },
                ],
                "longform_extra_beats": [
                    {
                        "chapter": "06 · Deep Calibration",
                        "title": "Checking Harmonic Drift on Deck",
                        "loc_id": "loc_2",
                        "action": (
                            "leans over the amber telemetry desk adjusting two brass vernier "
                            "dials while the chamber glows behind the glass"
                        ),
                        "camera": "Slow lateral slider pan across console",
                        "keyframe": (
                            "leaning over the matte-black console adjusting brass dials, chamber "
                            "visible in background"
                        ),
                        "script": (
                            "Before doubling the mass, we calibrate the damping coils by half a "
                            "millihertz so the glass never resonates."
                        ),
                    },
                    {
                        "chapter": "07 · Second Pulse",
                        "title": "24-Sphere Cascade",
                        "loc_id": "loc_1",
                        "action": (
                            "watches twenty-four glowing spheres rise in a spiral helix and "
                            "bounce softly off the upper magnetic ring"
                        ),
                        "camera": "Low-angle upward tracking shot",
                        "keyframe": (
                            "standing in center frame looking up at a helix of twenty-four "
                            "luminous spheres"
                        ),
                        "script": (
                            "Now twenty-four spheres climb in a double helix—every collision "
                            "transfers momentum without losing a drop."
                        ),
                    },
                    {
                        "chapter": "08 · Final Resolution",
                        "title": "System Restored & Next Question",
                        "loc_id": "loc_2",
                        "action": (
                            "pulls the master amber lever back to neutral and smiles subtly as "
                            "the chamber lights shift back to calm white"
                        ),
                        "camera": "Gentle push-in to medium portrait",
                        "keyframe": (
                            "beside the control console looking calmly toward camera as warm "
                            "lights settle"
                        ),
                        "script": (
                            "That proves the lattice holds under double load. Subscribe for Part 2 "
                            "when we test liquid mercury."
                        ),
                    },
                ],
            },
            {
                "series_slug": "us-clockwork-paradox",
                "title": "Why 100 Mechanical Pendulums Sync in 32 Seconds",
                "logline": (
                    "Horologist Leo Mercer sets 100 mismatched brass pendulums on a floating oak "
                    "board to prove spontaneous phase synchronization."
                ),
                "character": FlowCharacterAnchor(
                    name="Leo Mercer",
                    role="Experimental Horologist",
                    ref_tag="@CHAR_LEO",
                    immutable_descriptor=(
                        "Leo Mercer, 32yo man, short tousled dark-brown hair, light stubble, "
                        "rolled-up olive canvas sleeves over a cream henley shirt, leather "
                        "watchmaker apron with brass calipers in pocket, warm 3D CGI realism"
                    ),
                    image_prompt=(
                        "Character turnaround sheet, front 3/4 and profile views on neutral warm "
                        "parchment studio backdrop, Leo Mercer, 32yo horologist, tousled dark "
                        "hair, olive rolled sleeves, cream henley, leather apron with brass "
                        "calipers, detailed 3D CGI film character, soft studio lighting, no text"
                    ),
                    negative_prompt=(
                        "beard growth, suit jacket, cartoon 2D, extra limbs, text overlay, "
                        "watermark"
                    ),
                ),
                "locations": [
                    FlowLocationAnchor(
                        id="loc_1",
                        name="Brass Chronometer Workshop",
                        ref_tag="@LOC_WORKSHOP",
                        lighting_palette="Golden afternoon sunbeams + warm tungsten desk lamps",
                        image_prompt=(
                            "Empty sunlit horology workshop with tall arched industrial windows, "
                            "long solid oak workbench holding rows of brass gears and glass "
                            "domes, warm golden dust motes, 3D CGI cinematic still, no people"
                        ),
                    ),
                    FlowLocationAnchor(
                        id="loc_2",
                        name="Suspended Pendulum Atrium",
                        ref_tag="@LOC_ATRIUM",
                        lighting_palette="Crisp skylight + deep mahogany shadows",
                        image_prompt=(
                            "Empty quiet wooden atrium with a wide suspended oak platform resting "
                            "on two smooth metal rollers, dark acoustic wall panels, soft overhead "
                            "skylight beam, 3D CGI render, no people, no text"
                        ),
                    ),
                ],
                "beats": [
                    {
                        "chapter": "01 · Hook",
                        "title": "Chaos Before the Beat",
                        "loc_id": "loc_2",
                        "action": (
                            "flicks a row of gleaming brass metronomes out of sync on a wooden "
                            "plank resting atop two aluminum cans"
                        ),
                        "camera": "Low macro push-in across the swinging brass arms",
                        "keyframe": (
                            "kneeling beside a suspended oak plank covered in brass metronomes "
                            "swinging chaotically"
                        ),
                        "script": (
                            "Start 100 pendulums completely out of sync—and watch what happens "
                            "when the board is free to move."
                        ),
                    },
                    {
                        "chapter": "02 · Setup",
                        "title": "Locking the Rolling Base",
                        "loc_id": "loc_1",
                        "action": (
                            "checks a machined steel cylinder roller with brass calipers at his "
                            "sunlit oak workbench before carrying it toward the atrium"
                        ),
                        "camera": "Medium shot with shallow depth of field",
                        "keyframe": (
                            "at the Brass Chronometer Workshop measuring a steel roller with "
                            "brass calipers in golden sunlight"
                        ),
                        "script": (
                            "On a rigid table they stay chaotic forever. Put them on rolling "
                            "cylinders, and every tick nudges the entire board."
                        ),
                    },
                    {
                        "chapter": "03 · Escalation",
                        "title": "Half-Sync Wave Ripple",
                        "loc_id": "loc_2",
                        "action": (
                            "leans back quietly watching the wooden plank shiver side-to-side as "
                            "the left half of the brass pendulums lock into unison"
                        ),
                        "camera": "Smooth lateral tracking shot along the pendulum row",
                        "keyframe": (
                            "observing from the side as half the brass pendulums swing together "
                            "in a clean diagonal wave"
                        ),
                        "script": (
                            "Twelve seconds in: the plank's micro-oscillation starts pulling "
                            "faster pendulums back and pushing slower ones forward."
                        ),
                    },
                    {
                        "chapter": "04 · Twist",
                        "title": "The Rebel Metronome",
                        "loc_id": "loc_2",
                        "action": (
                            "points gently toward one stubborn brass pendulum near the center "
                            "that swings opposite the crowd before abruptly snapping into phase"
                        ),
                        "camera": "Tight rack-focus close-up on the single rebel pendulum",
                        "keyframe": (
                            "close-up of Leo's hand pointing near one out-of-phase brass "
                            "pendulum surrounded by synchronized ones"
                        ),
                        "script": (
                            "Look at number forty-seven right here—fighting the entire board "
                            "until the coupled force overwhelms it."
                        ),
                    },
                    {
                        "chapter": "05 · Payoff",
                        "title": "Perfect 100-Beat Unison",
                        "loc_id": "loc_2",
                        "action": (
                            "steps back with folded arms as all brass pendulums sweep left and "
                            "right in hypnotic, razor-sharp unison"
                        ),
                        "camera": "Symmetrical centered pull-back shot",
                        "keyframe": (
                            "standing behind the oak platform as every single brass pendulum "
                            "aligns at the exact same angle"
                        ),
                        "script": (
                            "Thirty-two seconds. Zero computers, pure physics—the exact same "
                            "math that syncs fireflies and heart cells."
                        ),
                    },
                ],
                "longform_extra_beats": [
                    {
                        "chapter": "06 · Weighted Board Test",
                        "title": "Adding Brass Counterweights",
                        "loc_id": "loc_1",
                        "action": (
                            "places two heavy brass weights onto a wooden tray at his workbench "
                            "to test how mass slows synchronization"
                        ),
                        "camera": "Top-down 45-degree workbench shot",
                        "keyframe": (
                            "at the workshop table placing brass weights beside a precision scale"
                        ),
                        "script": (
                            "What if we double the board's mass? Let's test whether inertia "
                            "breaks the Kuramoto coupling."
                        ),
                    },
                    {
                        "chapter": "07 · Heavy Board Sync",
                        "title": "Slow-Motion Phase Lock",
                        "loc_id": "loc_2",
                        "action": (
                            "watches the weighted oak board barely tremble while the pendulums "
                            "gradually align over a longer arc"
                        ),
                        "camera": "Low dolly glide parallel to the oak board",
                        "keyframe": (
                            "crouched at eye level with the heavy board as pendulums align"
                        ),
                        "script": (
                            "It takes nearly twice as long, but even a tiny shared vibration "
                            "eventually wins."
                        ),
                    },
                    {
                        "chapter": "08 · Final Conclusion",
                        "title": "Halting the Master Row",
                        "loc_id": "loc_2",
                        "action": (
                            "places one flat palm softly under the oak board to stop the rollers, "
                            "freezing the system's drift"
                        ),
                        "camera": "Calm medium close-up",
                        "keyframe": (
                            "resting one hand on the oak board edge in soft skylight"
                        ),
                        "script": (
                            "Lock the base and sync disappears. Next week, we test two boards "
                            "linked by a single spring."
                        ),
                    },
                ],
            },
        ],
        "JP": [
            {
                "series_slug": "jp-quiet-physics-atelier",
                "title": "なぜガラス球は黄金比の軌道で止まるのか",
                "logline": (
                    "物理職人・佐藤カイトが京都の木造アトリエで、無音のまま美しい軌道を描く"
                    "サイクロイド曲線の実験を行う。"
                ),
                "character": FlowCharacterAnchor(
                    name="Kaito Sato (佐藤カイト)",
                    role="Precision Physics Craftsman",
                    ref_tag="@CHAR_KAITO",
                    immutable_descriptor=(
                        "Kaito Sato, 30yo Japanese craftsman, calm focused eyes, neat short black "
                        "hair, indigo linen samue-inspired work jacket over a white crew-neck "
                        "tee, minimalist silver wristwatch, refined Makoto-Shinkai-inspired 3D "
                        "stylized realism, soft natural daylight"
                    ),
                    image_prompt=(
                        "Character turnaround reference sheet, front, 3/4 and profile views on "
                        "soft warm off-white backdrop, Kaito Sato 30yo Japanese craftsman, neat "
                        "short black hair, indigo linen work jacket over white tee, calm gaze, "
                        "refined 3D CGI realism, gentle natural daylight, no text, no watermark"
                    ),
                    negative_prompt=(
                        "western suit, bright neon hair, distorted hands, noisy background, "
                        "watermark, text"
                    ),
                ),
                "locations": [
                    FlowLocationAnchor(
                        id="loc_1",
                        name="Kyoto Cedar & Glass Workshop",
                        ref_tag="@LOC_ATELIER",
                        lighting_palette="Soft morning shoji daylight + warm cedar wood",
                        image_prompt=(
                            "Empty minimalist Kyoto wood-and-glass workshop, smooth hinoki cedar "
                            "workbench with a curved brass cycloid track and clear glass spheres, "
                            "soft diffused morning sunlight through shoji screens, 3D CGI still, "
                            "no people, no text"
                        ),
                    ),
                    FlowLocationAnchor(
                        id="loc_2",
                        name="Minimalist Sand-Pendulum Courtyard",
                        ref_tag="@LOC_COURTYARD",
                        lighting_palette="Overcast tranquil garden light + pale stone",
                        image_prompt=(
                            "Empty tranquil Japanese inner courtyard with raked white sand basin "
                            "under a cedar eaves overhang, subtle brass frame holding a suspended "
                            "pendulum above the sand, soft natural light, 3D CGI, no people"
                        ),
                    ),
                ],
                "beats": [
                    {
                        "chapter": "01 · Hook",
                        "title": "Two Paths, One Surprise",
                        "loc_id": "loc_1",
                        "action": (
                            "holds two identical clear glass spheres at the top of a straight "
                            "ramp and a curved cycloid brass track"
                        ),
                        "camera": "Calm medium close-up with gentle push-in",
                        "keyframe": (
                            "at the hinoki workbench holding two glass spheres above a straight "
                            "track and a curved brass track"
                        ),
                        "script": (
                            "直線と曲線、どちらのガラス球が先にゴールへ届くでしょうか。直感とは"
                            "逆の結果が待っています。"
                        ),
                    },
                    {
                        "chapter": "02 · Setup",
                        "title": "Aligning the Release Gate",
                        "loc_id": "loc_1",
                        "action": (
                            "carefully lowers a thin cedar release bar across both tracks so both "
                            "glass spheres start at the exact same millisecond"
                        ),
                        "camera": "Clean side-profile macro shot along the track start",
                        "keyframe": (
                            "hands placing a thin wooden release bar cleanly in front of both "
                            "glass spheres on the brass tracks"
                        ),
                        "script": (
                            "スタート位置と高さは完全に同じ。条件を揃えて、同時に放します。"
                        ),
                    },
                    {
                        "chapter": "03 · Escalation",
                        "title": "The Dip Acceleration",
                        "loc_id": "loc_1",
                        "action": (
                            "lifts the cedar bar; the sphere on the curved track drops steeply, "
                            "accelerates sharply, and overtakes the straight-line sphere"
                        ),
                        "camera": "Smooth horizontal pan tracking both rolling spheres",
                        "keyframe": (
                            "watching calmly as the lower curved-track glass sphere surges ahead "
                            "of the upper straight-track sphere"
                        ),
                        "script": (
                            "最初に急降下して速度を稼ぐことで、距離が長い曲線の方が圧倒的に"
                            "速く進みます。"
                        ),
                    },
                    {
                        "chapter": "04 · Twist",
                        "title": "Testing Any Starting Point",
                        "loc_id": "loc_2",
                        "action": (
                            "steps into the tranquil courtyard and releases a suspended sand "
                            "pendulum that traces a quiet geometric Lissajous curve in white sand"
                        ),
                        "camera": "Slow overhead-to-45-degree descending shot",
                        "keyframe": (
                            "kneeling quietly beside the white sand basin as the brass pendulum "
                            "draws fine symmetric arcs"
                        ),
                        "script": (
                            "実はこの曲線、どこから転がしてもゴールまでの時間が全く同じになる"
                            "特殊な性質を持っています。"
                        ),
                    },
                    {
                        "chapter": "05 · Payoff",
                        "title": "Silent Precision Arrival",
                        "loc_id": "loc_1",
                        "action": (
                            "places both spheres gently into the cedar resting tray as morning "
                            "light catches the curved brass rail"
                        ),
                        "camera": "Serene wide pull-back framing the workshop",
                        "keyframe": (
                            "standing peacefully behind the workbench with both glass spheres "
                            "resting side by side"
                        ),
                        "script": (
                            "最短距離が、必ずしも最短時間ではない。次回は、摩擦ゼロの螺旋を"
                            "試します。"
                        ),
                    },
                ],
                "longform_extra_beats": [
                    {
                        "chapter": "06 · Precision Check",
                        "title": "Measuring Track Curvature",
                        "loc_id": "loc_1",
                        "action": (
                            "slides a brass gauge along the cycloid curve to verify zero surface "
                            "imperfections"
                        ),
                        "camera": "Macro tracking shot along brass rail",
                        "keyframe": (
                            "inspecting the curved brass track with a small precision gauge"
                        ),
                        "script": (
                            "0.1ミリの歪みも許さないため、真鍮レールの曲率をすべて手作業で"
                            "確認します。"
                        ),
                    },
                    {
                        "chapter": "07 · Multi-Ball Tautochrone",
                        "title": "Three Spheres, One Instant",
                        "loc_id": "loc_1",
                        "action": (
                            "places three spheres at three different heights on the same curved "
                            "track and releases them together; all three meet at the bottom"
                        ),
                        "camera": "Centered medium shot capturing all three spheres converging",
                        "keyframe": (
                            "three glass spheres resting at different heights along the same "
                            "brass curve"
                        ),
                        "script": (
                            "高さが違う３つの球を同時に放すと、驚くことにまったく同じ瞬間に"
                            "最下点へ到着します。"
                        ),
                    },
                    {
                        "chapter": "08 · Closing Reflection",
                        "title": "Courtyard Silence",
                        "loc_id": "loc_2",
                        "action": (
                            "smooths the white sand with a wooden rake, resetting the basin for "
                            "the next experiment"
                        ),
                        "camera": "Gentle static wide frame",
                        "keyframe": (
                            "smoothing the white sand basin calmly in soft overcast light"
                        ),
                        "script": (
                            "自然界の法則はいつも静かで正確です。次の実験もぜひお楽しみに。"
                        ),
                    },
                ],
            },
            {
                "series_slug": "jp-glass-sphere-observatory",
                "title": "光の屈折だけで巨大なレンズを消す実験",
                "logline": (
                    "光学研究者・蒼井レンが静かな観測室で、屈折率の一致によってガラス棒が"
                    "完全に消える瞬間を検証する。"
                ),
                "character": FlowCharacterAnchor(
                    name="Aoi Ren (蒼井レン)",
                    role="Optical Physics Researcher",
                    ref_tag="@CHAR_AOI",
                    immutable_descriptor=(
                        "Aoi Ren, 26yo Japanese woman, calm expression, shoulder-length straight "
                        "dark hair tucked behind one ear, thin tortoiseshell glasses, sage-green "
                        "knit cardigan over white collared shirt, clean 3D stylized cinematic "
                        "realism, gentle indoor ambient lighting"
                    ),
                    image_prompt=(
                        "Character turnaround sheet, front, 3/4 and profile views on soft cream "
                        "backdrop, Aoi Ren 26yo Japanese woman, straight dark hair tucked behind "
                        "ear, thin tortoiseshell glasses, sage-green cardigan over white shirt, "
                        "refined 3D CGI realism, soft window light, no text, no watermark"
                    ),
                    negative_prompt=(
                        "heavy makeup, neon cyberpunk, distorted glasses, extra fingers, text, "
                        "watermark"
                    ),
                ),
                "locations": [
                    FlowLocationAnchor(
                        id="loc_1",
                        name="Rainy Showa Observatory Bench",
                        ref_tag="@LOC_OBSERVATORY",
                        lighting_palette="Soft cool rain-window light + warm brass desk lamp",
                        image_prompt=(
                            "Empty quiet wooden optical observatory room, rain droplets on tall "
                            "windowpane, dark walnut optical bench holding clear borosilicate "
                            "beakers and glass rods, warm brass lamp glow, 3D CGI film still, "
                            "no people"
                        ),
                    ),
                    FlowLocationAnchor(
                        id="loc_2",
                        name="Lantern-Lit Optical Darkroom",
                        ref_tag="@LOC_DARKROOM",
                        lighting_palette="Deep indigo shadows + single focused amber laser beam",
                        image_prompt=(
                            "Empty quiet optical calibration room with matte dark table, precision "
                            "glass prism stand, single soft amber light beam casting clean "
                            "caustics on dark wall, 3D CGI render, no people, no text"
                        ),
                    ),
                ],
                "beats": [
                    {
                        "chapter": "01 · Hook",
                        "title": "The Vanishing Glass Beaker",
                        "loc_id": "loc_1",
                        "action": (
                            "slowly lowers a small clear glass beaker inside a larger beaker "
                            "filled with golden refractive oil until it completely disappears"
                        ),
                        "camera": "Macro push-in on the nested glass beakers",
                        "keyframe": (
                            "holding a small clear beaker above a larger beaker of clear oil on "
                            "the walnut bench"
                        ),
                        "script": (
                            "この小さなガラスのビーカー、油に沈めた瞬間に目の前から完全に"
                            "消えてしまいます。"
                        ),
                    },
                    {
                        "chapter": "02 · Setup",
                        "title": "Matching Refractive Index 1.47",
                        "loc_id": "loc_1",
                        "action": (
                            "pours crystal-clear glycerol oil gently down a glass stirring rod "
                            "into the outer beaker without creating air bubbles"
                        ),
                        "camera": "Steady medium close-up framing hands and glassware",
                        "keyframe": (
                            "pouring clear refractive oil slowly along a glass rod at the "
                            "observatory bench"
                        ),
                        "script": (
                            "秘密は屈折率。ホウケイ酸ガラスとこの液体は、光の曲がり方が"
                            "まったく同じ1.47です。"
                        ),
                    },
                    {
                        "chapter": "03 · Escalation",
                        "title": "Zero Boundary Reflection",
                        "loc_id": "loc_2",
                        "action": (
                            "shines a calm narrow amber light beam through the liquid-filled "
                            "beaker; the beam passes straight without bending at the hidden glass"
                        ),
                        "camera": "Side-angle tracking shot in the darkroom",
                        "keyframe": (
                            "standing in the optical darkroom observing a straight amber light "
                            "beam passing cleanly through the beaker"
                        ),
                        "script": (
                            "境界で光が反射も屈折もしないため、人間の目にはガラスの存在を"
                            "認識できなくなります。"
                        ),
                    },
                    {
                        "chapter": "04 · Twist",
                        "title": "Revealing Hidden Shapes",
                        "loc_id": "loc_1",
                        "action": (
                            "reaches into the clear beaker with metal tweezers and pulls out "
                            "three invisible glass spheres one by one into the air"
                        ),
                        "camera": "Tight eye-level close-up on the liquid surface",
                        "keyframe": (
                            "lifting a wet clear glass sphere out of seemingly empty liquid with "
                            "precision tweezers"
                        ),
                        "script": (
                            "実は同じ液体の中に、透明なガラス球が３つも隠れていました。空気中に"
                            "出た瞬間だけ姿が現れます。"
                        ),
                    },
                    {
                        "chapter": "05 · Payoff",
                        "title": "Quiet Optical Harmony",
                        "loc_id": "loc_1",
                        "action": (
                            "sets the glass spheres neatly on a linen cloth beside the beaker as "
                            "raindrops slide down the window"
                        ),
                        "camera": "Calm medium pull-back",
                        "keyframe": (
                            "sitting calmly at the walnut optical bench with three glass spheres "
                            "on a linen cloth"
                        ),
                        "script": (
                            "見えているのに見えない世界。次回は、光を逆に曲げるメタマテリアルを"
                            "再現します。"
                        ),
                    },
                ],
                "longform_extra_beats": [
                    {
                        "chapter": "06 · Angle Calibration",
                        "title": "Prism Deviation Check",
                        "loc_id": "loc_2",
                        "action": (
                            "rotates a precision brass prism dial by two degrees, aligning the "
                            "caustic pattern on the dark wall"
                        ),
                        "camera": "Slow 3/4 orbit around the prism stand",
                        "keyframe": (
                            "adjusting a brass prism dial in the darkroom with clean amber beam"
                        ),
                        "script": (
                            "角度をわずか２度変えるだけで、空気中と液体中の光の進み方の違いが"
                            "はっきりと現れます。"
                        ),
                    },
                    {
                        "chapter": "07 · Layered Beakers",
                        "title": "Three Nested Cylinders",
                        "loc_id": "loc_1",
                        "action": (
                            "nests three graduated glass cylinders together and fills them slowly "
                            "until all inner walls vanish"
                        ),
                        "camera": "Smooth vertical rise along the glass column",
                        "keyframe": (
                            "pouring clear liquid into three nested glass cylinders on the bench"
                        ),
                        "script": (
                            "三重に重ねたシリンダーも、液体が満たされた部分から順番に境界線が"
                            "消えていきます。"
                        ),
                    },
                    {
                        "chapter": "08 · Closing",
                        "title": "Closing the Observatory Lamp",
                        "loc_id": "loc_1",
                        "action": (
                            "cleans the tweezers with a soft cloth and gazes calmly out at the "
                            "rain-streaked window"
                        ),
                        "camera": "Gentle static portrait",
                        "keyframe": (
                            "seated beside the rainy window with the warm brass lamp glowing"
                        ),
                        "script": (
                            "光と物質が調和する瞬間でした。チャンネル登録して次の検証もご覧ください。"
                        ),
                    },
                ],
            },
        ],
    }


def _build_scene_list(
    blueprint: dict[str, Any],
    format_mode: FormatMode,
    aspect_ratio: Literal["9:16", "16:9"],
) -> list[FlowScenePrompt]:
    char = FlowCharacterAnchor.model_validate(blueprint["character"])
    loc_list = [FlowLocationAnchor.model_validate(loc) for loc in blueprint["locations"]]
    locs: dict[str, FlowLocationAnchor] = {loc.id: loc for loc in loc_list}
    raw_beats: list[dict[str, Any]] = list(blueprint["beats"])
    if format_mode == "hybrid_longform":
        raw_beats.extend(blueprint.get("longform_extra_beats", []))

    scenes: list[FlowScenePrompt] = []
    prev_loc_id: str | None = None
    prev_veo_scene_num: int | None = None

    for idx, beat in enumerate(raw_beats):
        scene_num = len(scenes) + 1
        loc = locs.get(beat["loc_id"], blueprint["locations"][0])

        is_same_loc_chain = prev_loc_id == loc.id and prev_veo_scene_num is not None
        action_type: FlowActionType = "veo_extend_chain" if is_same_loc_chain else "veo_i2v"

        if is_same_loc_chain:
            required_refs = [
                f"Last Frame của Cảnh {prev_veo_scene_num:02d} (hoặc bấm Extend)",
                f"Character Anchor ({char.ref_tag})",
                f"Location ({loc.ref_tag})",
            ]
            continuity_note = (
                f"Cùng bối cảnh {loc.name}: dùng Extend từ Cảnh {prev_veo_scene_num:02d} hoặc "
                f"lấy Last Frame Cảnh {prev_veo_scene_num:02d} làm Start Frame + ghim "
                f"{char.ref_tag} để giữ nguyên góc mặt và ánh sáng."
            )
        else:
            required_refs = [
                f"Character Anchor ({char.ref_tag})",
                f"Location Anchor ({loc.ref_tag})",
            ]
            if prev_veo_scene_num is None:
                continuity_note = (
                    "Cảnh mở đầu: tạo Keyframe tĩnh (0 cr) bằng 2 ảnh Anchor trước, duyệt khớp "
                    "khuôn mặt & trang phục rồi mới chạy Veo Image-to-Video."
                )
            else:
                continuity_note = (
                    f"Chuyển sang {loc.name}: KHÔNG dùng Extend từ cảnh cũ; hãy tạo Keyframe "
                    f"mới bằng {char.ref_tag} + {loc.ref_tag} để giữ đúng nhân vật sang bối "
                    "cảnh mới."
                )

        keyframe_prompt = (
            f"3D cinematic film still, {aspect_ratio} framing. {char.immutable_descriptor}, "
            f"{beat['keyframe']}. Environment: {loc.name}, {loc.lighting_palette}. "
            f"Sharp focus, natural skin & fabric texture, no text, no watermark."
        )
        flow_video_prompt = (
            f"[{aspect_ratio} 3D Cinematic] {char.immutable_descriptor}. "
            f"In {loc.name} ({loc.lighting_palette}), {char.name} {beat['action']}. "
            f"Camera: {beat['camera']}. Smooth physically accurate motion, continuous lighting, "
            f"no sudden outfit or face morphing, no text overlays."
        )

        scenes.append(
            FlowScenePrompt(
                scene_number=scene_num,
                chapter=beat["chapter"],
                title=beat["title"],
                duration_s=8,
                credit_cost=_DEFAULT_VEO_CREDIT_COST,
                flow_action_type=action_type,
                required_refs=required_refs,
                location_ref_id=loc.id,
                keyframe_prompt=keyframe_prompt,
                flow_video_prompt=flow_video_prompt,
                camera_motion=beat["camera"],
                continuity_note=continuity_note,
                narration_script=beat["script"],
                completed=False,
            )
        )
        prev_loc_id = loc.id
        prev_veo_scene_num = scene_num

        if format_mode == "hybrid_longform" and idx in (1, 4):
            cutaway_num = len(scenes) + 1
            cutaway_title = (
                "Pymunk Slow-Motion Physics Breakdown (0 cr)"
                if idx == 1
                else "3D Parameter Sweep Data Visualization (0 cr)"
            )
            cutaway_script = (
                "Let's slow the physics down in our local simulator to see the exact force "
                "vectors at work."
                if blueprint["series_slug"].startswith("us-")
                else "ここでローカル物理シミュレーターを使い、力のベクトルをスローモーションで"
                "分解して確認します。"
            )
            scenes.append(
                FlowScenePrompt(
                    scene_number=cutaway_num,
                    chapter=f"Sim · Cutaway {1 if idx == 1 else 2}",
                    title=cutaway_title,
                    duration_s=35,
                    credit_cost=0,
                    flow_action_type="local_sim_cutaway",
                    required_refs=[
                        "OrbitReel Local Engine (Pymunk / ExplainerVideo · 0 cr)",
                    ],
                    location_ref_id="local_sim",
                    keyframe_prompt="",
                    flow_video_prompt=(
                        "KHÔNG CẦN DÁN LÊN GOOGLE FLOW — Cảnh này render 0 credit bằng "
                        "OrbitReel Studio (Pymunk / ExplainerVideo) rồi ghép xen kẽ giữa các "
                        "clip Flow để kéo thời lượng Video Dài lên 5–8 phút."
                    ),
                    camera_motion="Deterministic 60fps simulation overlay",
                    continuity_note=(
                        "Chèn đoạn mô phỏng local 0 credit vào giữa 2 cảnh Flow để tiết kiệm "
                        "credit tháng mà vẫn đạt chuẩn Watch Hours."
                    ),
                    narration_script=cutaway_script,
                    completed=False,
                )
            )

    return scenes


def _try_gemini_override(
    blueprint: dict[str, Any],
    market_region: MarketRegion,
    format_mode: FormatMode,
    aspect_ratio: Literal["9:16", "16:9"],
    theme_hint: str,
) -> tuple[dict[str, Any], Literal["curated_template", "gemini"]]:
    if not collect_api_keys():
        return blueprint, "curated_template"

    target_lang = _CHANNEL_BY_REGION[market_region]["language"]
    scene_target = 5 if format_mode == "short_3d" else 8
    prompt = (
        f"Create a cohesive 3D animated short-film weekly series pack for YouTube "
        f"({market_region}, language={target_lang}, aspect_ratio={aspect_ratio}).\n"
        f"Topic hint: {theme_hint or blueprint['title']}.\n"
        "STRICT CONTINUITY RULES:\n"
        "1) Define ONE recurring character with an immutable visual descriptor (hair, glasses, "
        "jacket/outfit, 3D CGI style) that stays identical across every scene.\n"
        "2) Define EXACTLY TWO locked locations (location_1 and location_2) so the video never "
        "jumps to random unrelated worlds.\n"
        f"3) Return {scene_target} ordered scenes; each scene's location_ref_id MUST be "
        "'loc_1' or 'loc_2'.\n"
        f"4) Write narration_script in natural {target_lang} with a strong 2-second hook in "
        "scene 1.\n"
        "5) Family-friendly science/curiosity theme, 100% advertiser-safe."
    )
    try:
        draft = generate_structured(prompt, _GeminiSeriesDraft, timeout_s=45.0)
        if len(draft.scenes) < 4:
            return blueprint, "curated_template"
        char = FlowCharacterAnchor(
            name=draft.character_name.strip(),
            role=draft.character_role.strip(),
            ref_tag="@CHAR_MAIN",
            immutable_descriptor=draft.character_immutable_descriptor.strip(),
            image_prompt=draft.character_image_prompt.strip(),
            negative_prompt=(
                "changing outfit, changing hair, extra limbs, distorted face, text, watermark"
            ),
        )
        locs = [
            FlowLocationAnchor(
                id="loc_1",
                name=draft.location_1_name.strip(),
                ref_tag="@LOC_1",
                lighting_palette=draft.location_1_lighting.strip(),
                image_prompt=draft.location_1_image_prompt.strip(),
            ),
            FlowLocationAnchor(
                id="loc_2",
                name=draft.location_2_name.strip(),
                ref_tag="@LOC_2",
                lighting_palette=draft.location_2_lighting.strip(),
                image_prompt=draft.location_2_image_prompt.strip(),
            ),
        ]
        beats = [
            {
                "chapter": sc.chapter.strip(),
                "title": sc.title.strip(),
                "loc_id": "loc_2" if sc.location_ref_id.strip() == "loc_2" else "loc_1",
                "action": sc.action_description.strip(),
                "camera": sc.camera_motion.strip(),
                "keyframe": sc.keyframe_action.strip(),
                "script": sc.narration_script.strip(),
            }
            for sc in draft.scenes
        ]
        custom_bp = {
            "series_slug": blueprint["series_slug"],
            "title": draft.title.strip(),
            "logline": draft.logline.strip(),
            "character": char,
            "locations": locs,
            "beats": beats,
            "longform_extra_beats": [],
        }
        return custom_bp, "gemini"
    except (GeminiError, Exception):
        return blueprint, "curated_template"


def _load_packs_unlocked(store_path: Path) -> list[FlowSeriesPack]:
    if not store_path.exists():
        return []
    try:
        raw = json.loads(store_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    packs: list[FlowSeriesPack] = []
    for item in raw:
        try:
            packs.append(FlowSeriesPack.model_validate(item))
        except Exception:
            continue
    return packs


def _save_packs_unlocked(store_path: Path, packs: list[FlowSeriesPack]) -> None:
    store_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = store_path.with_suffix(".json.tmp")
    payload = [p.model_dump() for p in packs]
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, store_path)


def _pick_blueprint(
    market_region: MarketRegion,
    existing_packs: list[FlowSeriesPack],
) -> tuple[dict[str, Any], int]:
    candidates = _series_catalog()[market_region]
    region_packs = [p for p in existing_packs if p.market_region == market_region]
    if not region_packs:
        return candidates[0], 1

    last_used_idx: dict[str, int] = {}
    counts: dict[str, int] = {}
    for idx, pack in enumerate(region_packs):
        counts[pack.series_slug] = counts.get(pack.series_slug, 0) + 1
        if pack.series_slug not in last_used_idx:
            last_used_idx[pack.series_slug] = idx

    chosen = max(
        candidates,
        key=lambda bp: (
            1 if bp["series_slug"] not in last_used_idx else 0,
            last_used_idx.get(bp["series_slug"], 999999),
        ),
    )
    ep_num = counts.get(chosen["series_slug"], 0) + 1
    return chosen, ep_num


def _default_config_path() -> Path:
    return get_settings().data_dir / "flow_studio_config.json"


def _vn_now() -> datetime:
    try:
        return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    except Exception:
        return datetime.now(timezone(timedelta(hours=7)))


def _vn_today_str() -> str:
    return _vn_now().strftime("%Y-%m-%d")


def _vn_month_str() -> str:
    return _vn_now().strftime("%Y-%m")


def get_daily_autoprep_config(config_path: Path | None = None) -> FlowDailyAutoprepConfig:
    path = config_path or _default_config_path()
    with _CONFIG_LOCK:
        if not path.exists():
            return FlowDailyAutoprepConfig()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return FlowDailyAutoprepConfig.model_validate(raw)
        except Exception:
            return FlowDailyAutoprepConfig()


def _save_config_unlocked(path: Path, cfg: FlowDailyAutoprepConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    payload = json.dumps(cfg.model_dump(), ensure_ascii=False, indent=2)
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)


def update_daily_autoprep_config(
    updates: dict[str, Any],
    config_path: Path | None = None,
) -> FlowDailyAutoprepConfig:
    path = config_path or _default_config_path()
    with _CONFIG_LOCK:
        if path.exists():
            try:
                current = FlowDailyAutoprepConfig.model_validate(
                    json.loads(path.read_text(encoding="utf-8"))
                )
            except Exception:
                current = FlowDailyAutoprepConfig()
        else:
            current = FlowDailyAutoprepConfig()
        merged = {**current.model_dump(), **{k: v for k, v in updates.items() if v is not None}}
        updated = FlowDailyAutoprepConfig.model_validate(merged)
        _save_config_unlocked(path, updated)
        return updated


def _create_pack_from_blueprint(
    blueprint: dict[str, Any],
    *,
    market_region: MarketRegion,
    format_mode: FormatMode,
    episode_number: int,
    generation_source: Literal["curated_template", "gemini"],
    schedule_slot: ScheduleSlot = "adhoc",
    target_date: str = "",
) -> FlowSeriesPack:
    channel_meta = _CHANNEL_BY_REGION[market_region]
    aspect_ratio: Literal["9:16", "16:9"] = "16:9" if format_mode == "hybrid_longform" else "9:16"
    scenes = _build_scene_list(blueprint, format_mode, aspect_ratio)
    credit_estimate = sum(s.credit_cost for s in scenes)
    flow_clip_count = sum(1 for s in scenes if s.credit_cost > 0)
    week_label = _current_week_label()
    pack_id = f"flow_{market_region.lower()}_{week_label.lower()}_{uuid.uuid4().hex[:6]}"
    char = FlowCharacterAnchor.model_validate(blueprint["character"])
    locs = [FlowLocationAnchor.model_validate(loc) for loc in blueprint["locations"]]

    return FlowSeriesPack(
        id=pack_id,
        week_label=week_label,
        episode_number=episode_number,
        channel_id=channel_meta["channel_id"],
        market_region=market_region,
        language=channel_meta["language"],
        aspect_ratio=aspect_ratio,
        format_mode=format_mode,
        series_slug=blueprint["series_slug"],
        title=blueprint["title"],
        logline=blueprint["logline"],
        credit_estimate=credit_estimate,
        flow_clip_count=flow_clip_count,
        contains_synthetic_media=True,
        generation_source=generation_source,
        schedule_slot=schedule_slot,
        target_date=target_date or _vn_today_str(),
        archetype=str(blueprint.get("archetype") or "what_if_physics"),
        topic_score=int(blueprint.get("topic_score") or 88),
        verdict=str(blueprint.get("verdict") or ""),
        evaluator_unit=str(blueprint.get("evaluator_unit") or ""),
        sequel_hook=str(blueprint.get("sequel_hook") or ""),
        created_at=datetime.now(UTC).isoformat(),
        character_anchor=char,
        location_anchors=locs,
        usage_guide=DEFAULT_USAGE_GUIDE,
        scenes=scenes,
    )


def ensure_default_packs(store_path: Path | None = None) -> list[FlowSeriesPack]:
    """Seed one starter US pack and one starter JP pack if the store is empty."""
    path = store_path or _default_store_path()
    with _STORE_LOCK:
        packs = _load_packs_unlocked(path)
        if packs:
            return packs
        catalog = _series_catalog()
        us_pack = _create_pack_from_blueprint(
            catalog["US"][0],
            market_region="US",
            format_mode="short_3d",
            episode_number=1,
            generation_source="curated_template",
        )
        jp_pack = _create_pack_from_blueprint(
            catalog["JP"][0],
            market_region="JP",
            format_mode="short_3d",
            episode_number=1,
            generation_source="curated_template",
        )
        packs = [us_pack, jp_pack]
        _save_packs_unlocked(path, packs)
        return packs


def list_series_packs(
    market_region: MarketRegion | None = None,
    store_path: Path | None = None,
) -> list[FlowSeriesPack]:
    packs = ensure_default_packs(store_path=store_path)
    if market_region is not None:
        return [p for p in packs if p.market_region == market_region]
    return packs


def get_series_pack(
    pack_id: str,
    store_path: Path | None = None,
) -> FlowSeriesPack | None:
    packs = ensure_default_packs(store_path=store_path)
    for pack in packs:
        if pack.id == pack_id:
            return pack
    return None


def generate_weekly_series_pack(
    market_region: MarketRegion = "US",
    format_mode: FormatMode = "short_3d",
    theme_hint: str = "",
    use_ai: bool = False,
    archetype: str | None = None,
    schedule_slot: ScheduleSlot = "adhoc",
    target_date: str | None = None,
    topic_candidate: EvaluatedTopicCandidate | None = None,
    store_path: Path | None = None,
) -> FlowSeriesPack:
    """Generate a new weekly Flow series pack with anti-repetition rotation and continuity."""
    path = store_path or _default_store_path()
    with _STORE_LOCK:
        packs = _load_packs_unlocked(path)
        source: Literal["curated_template", "gemini"] = "curated_template"
        aspect_ratio: Literal["9:16", "16:9"] = (
            "16:9" if format_mode == "hybrid_longform" else "9:16"
        )

        if topic_candidate is not None:
            blueprint = build_blueprint_from_topic(topic_candidate)
            blueprint["verdict"] = topic_candidate.verdict
            blueprint["evaluator_unit"] = topic_candidate.evaluator_unit
            same_slug = sum(1 for p in packs if p.series_slug == blueprint["series_slug"])
            episode_number = same_slug + 1
            source = "gemini"
        elif archetype:
            report = research_and_evaluate_flow_topics(
                market_region=market_region,
                archetype=archetype,
                format_mode=format_mode,
                keyword=theme_hint.strip(),
                limit=3,
                used_titles=[p.title for p in packs],
            )
            if report.status == "ok" and report.approved_candidates:
                chosen_topic = report.approved_candidates[0]
                blueprint = build_blueprint_from_topic(chosen_topic)
                blueprint["verdict"] = chosen_topic.verdict
                blueprint["evaluator_unit"] = chosen_topic.evaluator_unit
                same_slug = sum(1 for p in packs if p.series_slug == blueprint["series_slug"])
                episode_number = same_slug + 1
                source = "gemini"
            else:
                blueprint, episode_number = _pick_blueprint(market_region, packs)
        else:
            blueprint, episode_number = _pick_blueprint(market_region, packs)
            if use_ai:
                blueprint, source = _try_gemini_override(
                    blueprint,
                    market_region=market_region,
                    format_mode=format_mode,
                    aspect_ratio=aspect_ratio,
                    theme_hint=theme_hint.strip(),
                )
            elif theme_hint.strip():
                blueprint = dict(blueprint)
                blueprint["title"] = f"{blueprint['title']} · {theme_hint.strip()}"

        new_pack = _create_pack_from_blueprint(
            blueprint,
            market_region=market_region,
            format_mode=format_mode,
            episode_number=episode_number,
            generation_source=source,
            schedule_slot=schedule_slot,
            target_date=target_date or _vn_today_str(),
        )
        updated = [new_pack, *packs]
        _save_packs_unlocked(path, updated)
        return new_pack


def run_daily_50cr_prep(
    *,
    force: bool = False,
    store_path: Path | None = None,
    config_path: Path | None = None,
    notify: bool = True,
) -> dict[str, Any]:
    """Prepare today's 50-credit Flow Short pack (max 1/day unless forced)."""
    today_str = _vn_today_str()
    cfg = get_daily_autoprep_config(config_path=config_path)
    path = store_path or _default_store_path()

    with _STORE_LOCK:
        packs = _load_packs_unlocked(path)

    existing_today = next(
        (
            p
            for p in packs
            if p.schedule_slot == "daily_50cr" and p.target_date == today_str
        ),
        None,
    )
    if existing_today is not None and not force:
        return {
            "created": False,
            "reason": "already_prepared_today",
            "today_date": today_str,
            "pack": existing_today,
        }

    if cfg.channel_rotation in ("US", "JP"):
        region: MarketRegion = cfg.channel_rotation
    else:
        region = "JP" if cfg.last_daily_region == "US" else "US"

    used_titles = [p.title for p in packs]
    report = research_and_evaluate_flow_topics(
        market_region=region,
        archetype=cfg.preferred_archetype or None,
        format_mode="short_3d",
        limit=5,
        used_titles=used_titles,
    )
    if report.status != "ok" or not report.approved_candidates:
        return {
            "created": False,
            "reason": "research_unavailable",
            "detail": report.status_message,
            "today_date": today_str,
            "pack": None,
        }

    chosen = report.approved_candidates[0]
    new_pack = generate_weekly_series_pack(
        market_region=region,
        format_mode="short_3d",
        schedule_slot="daily_50cr",
        target_date=today_str,
        topic_candidate=chosen,
        store_path=store_path,
    )

    update_daily_autoprep_config(
        {"last_daily_prep_date": today_str, "last_daily_region": region},
        config_path=config_path,
    )

    if notify:
        try:
            from app.core.db import SessionLocal
            from app.services.alerts import raise_alert

            with SessionLocal() as session:
                raise_alert(
                    session,
                    severity="info",
                    category="flow_daily_50cr",
                    title=f"Đã chuẩn bị gói 50 credit Flow hôm nay ({region})",
                    detail=(
                        f"Chủ đề: {new_pack.title} · Mở /flow-studio để copy-paste 5 cảnh "
                        f"({new_pack.credit_estimate} cr) trước khi credit ngày reset."
                    ),
                    send_webhook=True,
                )
        except Exception:
            pass

    return {
        "created": True,
        "reason": "generated",
        "today_date": today_str,
        "pack": new_pack,
    }


def toggle_scene_completed(
    pack_id: str,
    scene_number: int,
    completed: bool,
    store_path: Path | None = None,
) -> FlowSeriesPack | None:
    """Mark a scene prompt as copied/completed in the weekly Flow checklist."""
    path = store_path or _default_store_path()
    with _STORE_LOCK:
        packs = _load_packs_unlocked(path)
        target_pack: FlowSeriesPack | None = None
        for pack in packs:
            if pack.id != pack_id:
                continue
            updated_scenes = [
                sc.model_copy(update={"completed": completed})
                if sc.scene_number == scene_number
                else sc
                for sc in pack.scenes
            ]
            target_pack = pack.model_copy(update={"scenes": updated_scenes})
            break
        if target_pack is None:
            return None
        new_packs = [target_pack if p.id == pack_id else p for p in packs]
        _save_packs_unlocked(path, new_packs)
        return target_pack


def delete_series_pack(pack_id: str, store_path: Path | None = None) -> bool:
    """Delete a weekly Flow series pack from the store."""
    path = store_path or _default_store_path()
    with _STORE_LOCK:
        packs = _load_packs_unlocked(path)
        remaining = [p for p in packs if p.id != pack_id]
        if len(remaining) == len(packs):
            return False
        _save_packs_unlocked(path, remaining)
        return True


def get_credit_budget_summary(packs: list[FlowSeriesPack]) -> dict[str, Any]:
    """Summarize planned and completed Flow credits across Daily 50-cr and Monthly 1,000-cr."""
    settings = get_settings()
    today_str = _vn_today_str()
    month_str = _vn_month_str()
    planned = sum(p.credit_estimate for p in packs)
    completed = sum(
        sum(sc.credit_cost for sc in p.scenes if sc.completed)
        for p in packs
    )

    today_pack = next(
        (p for p in packs if p.schedule_slot == "daily_50cr" and p.target_date == today_str),
        None,
    )
    today_planned = today_pack.credit_estimate if today_pack else 0
    today_completed = (
        sum(sc.credit_cost for sc in today_pack.scenes if sc.completed)
        if today_pack
        else 0
    )

    longform_packs = [
        p
        for p in packs
        if (p.schedule_slot == "weekend_longform" or p.format_mode == "hybrid_longform")
        and (not p.target_date or p.target_date.startswith(month_str))
    ]
    month_lf_planned = sum(p.credit_estimate for p in longform_packs)
    month_lf_completed = sum(
        sum(sc.credit_cost for sc in p.scenes if sc.completed)
        for p in longform_packs
    )

    return {
        "daily_limit": int(getattr(settings, "flow_daily_credit_limit", 50)),
        "monthly_reserve_limit": _MONTHLY_RESERVE_LIMIT,
        "veo_clip_cost": int(getattr(settings, "flow_veo_credit_cost", _DEFAULT_VEO_CREDIT_COST)),
        "planned_credits_this_week": planned,
        "completed_credits_this_week": completed,
        "active_packs_count": len(packs),
        "today_date": today_str,
        "today_daily_pack_id": today_pack.id if today_pack else None,
        "today_daily_region": today_pack.market_region if today_pack else None,
        "today_daily_planned_credits": today_planned,
        "today_daily_completed_credits": today_completed,
        "today_daily_done": bool(
            today_pack is not None
            and today_pack.scenes
            and all(sc.completed for sc in today_pack.scenes)
        ),
        "month_label": month_str,
        "month_longform_planned_credits": month_lf_planned,
        "month_longform_completed_credits": month_lf_completed,
        "month_longform_packs_count": len(longform_packs),
    }
