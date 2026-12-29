"""Multi-archetype Topic Discovery Brain for Google Flow 3D Series."""

from __future__ import annotations

import re
import uuid
from difflib import SequenceMatcher
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai.gemini import GeminiError, collect_api_keys, generate_structured
from app.core.db import SessionLocal
from app.models import ProductionProject
from app.services.research_brain import evaluate_brand_safety

MarketRegion = Literal["US", "JP"]
FormatMode = Literal["short_3d", "hybrid_longform"]


class FlowArchetypeInfo(BaseModel):
    id: str
    label: str
    description: str
    ideal_for: str


class FlowTopicCandidate(BaseModel):
    topic_id: str
    market_region: MarketRegion
    archetype: str
    archetype_label: str
    title: str
    hook_question: str
    logline: str
    character_name: str
    character_role: str
    character_visual: str
    location_1_name: str
    location_1_lighting: str
    location_2_name: str
    location_2_lighting: str
    why_it_works: str
    sequel_hook: str
    hook_power: int = Field(ge=0, le=100)
    visual_wow_for_veo: int = Field(ge=0, le=100)
    series_expansion_score: int = Field(ge=0, le=100)
    brand_safety_score: int = Field(ge=0, le=100)
    overall_score: int = Field(ge=0, le=100)
    source: Literal["curated_brain", "gemini_scout"] = "curated_brain"
    recommended_format: FormatMode = "short_3d"


FLOW_ARCHETYPES: list[FlowArchetypeInfo] = [
    FlowArchetypeInfo(
        id="what_if_physics",
        label='Vật lý "Nếu như..." (What-If)',
        description="Đảo ngược 1 quy luật vật lý quen thuộc trong không gian phòng lab sạch sẽ.",
        ideal_for="Tệp US thích tò mò nhanh, giữ chân 3 giây đầu cực cao",
    ),
    FlowArchetypeInfo(
        id="impossible_craft_asmr",
        label="Chế tác & Macro ASMR 3D",
        description="Cắt gọt, đánh bóng, lắp ráp vật liệu siêu thực (thủy tinh, đồng, băng, ngọc).",
        ideal_for="Tệp JP & khán giả thích sự tỉ mỉ, thư giãn nhưng có điểm nhấn",
    ),
    FlowArchetypeInfo(
        id="sci_fi_micro_story",
        label="Phim ngắn Sci-Fi 3D có nút thắt",
        description="Nhân vật đối mặt 1 hiện tượng giả tưởng nhỏ gọn, có twist ở cảnh 4.",
        ideal_for="Kéo Subscribe mạnh nhờ cốt truyện liền mạch nhiều tập",
    ),
    FlowArchetypeInfo(
        id="nature_scale_wonder",
        label="Kỳ quan Tự nhiên & Phóng đại",
        description=(
            "Thu nhỏ nhân vật hoặc phóng đại cấu trúc tự nhiên (tổ ong, tinh thể, hạt cát)."
        ),
        ideal_for="Hình ảnh Veo 3D choáng ngợp, dễ làm Video Dài 16:9 cuối tuần",
    ),
    FlowArchetypeInfo(
        id="everyday_hidden_world",
        label="Thế giới Ẩn giấu Quanh ta",
        description=(
            "Khám phá cơ chế bí mật bên trong đồ vật quen thuộc (đồng hồ, ổ khóa, đàn piano)."
        ),
        ideal_for="Tỷ lệ xem hết (APV) cao vì ai cũng từng nhìn thấy đồ vật đó",
    ),
    FlowArchetypeInfo(
        id="paradox_mind_bender",
        label="Nghịch lý & Tư duy Trực quan",
        description="Thử thách trực giác người xem bằng nghịch lý toán/hình học nhìn thấy tận mắt.",
        ideal_for="Bình luận tranh luận sôi nổi, kéo đề xuất tự nhiên cả US & JP",
    ),
]

_ARCHETYPE_LABELS: dict[str, str] = {a.id: a.label for a in FLOW_ARCHETYPES}


def list_flow_archetypes() -> list[FlowArchetypeInfo]:
    return list(FLOW_ARCHETYPES)


def _norm_title(text: str) -> str:
    return re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", text.lower()).strip()


def is_too_similar(
    candidate_title: str,
    used_titles: list[str],
    threshold: float = 0.58,
) -> bool:
    """Return True if candidate_title overlaps too closely with any previously used title."""
    norm_cand = _norm_title(candidate_title)
    if not norm_cand:
        return True
    for prev in used_titles:
        norm_prev = _norm_title(prev)
        if not norm_prev:
            continue
        if norm_cand == norm_prev:
            return True
        if SequenceMatcher(None, norm_cand, norm_prev).ratio() >= threshold:
            return True
    return False


def _collect_used_titles(extra_titles: list[str] | None = None) -> list[str]:
    titles: list[str] = [t.strip() for t in (extra_titles or []) if t and t.strip()]
    try:
        with SessionLocal() as session:
            rows = session.scalars(
                select(ProductionProject.title)
                .order_by(ProductionProject.id.desc())
                .limit(40)
            ).all()
            titles.extend(t.strip() for t in rows if t and t.strip())
    except Exception:
        pass
    return titles


def _curated_topic_bank() -> list[dict[str, Any]]:
    return [
        # --- US (12 topics: 2 per archetype) ---
        {
            "topic_id": "us_wf_1",
            "market_region": "US",
            "archetype": "what_if_physics",
            "title": "What If Water Refused to Splash at -40°C?",
            "hook_question": "Why does this supercooled bottle freeze solid in half a second?",
            "logline": (
                "Dr. Maya Vance pours supercooled purified water onto a single ice crystal, "
                "watching an instant upward ice tower form in mid-air."
            ),
            "character_name": "Dr. Maya Vance",
            "character_role": "Cryo-Physics Researcher",
            "character_visual": (
                "28yo woman, chestnut low bun, silver-rimmed safety glasses, charcoal turtleneck "
                "under crisp white lab coat with amber sleeve stripe, Pixar-grade 3D CGI"
            ),
            "location_1_name": "Frost-Glass Cryo Bench",
            "location_1_lighting": "Crisp glacial cyan key light + warm amber instrument glow",
            "location_2_name": "Thermal Imaging Alcove",
            "location_2_lighting": "Deep slate room + soft sapphire monitor backlight",
            "why_it_works": "Hiệu ứng đóng băng tức thì trong 3s đầu giữ mắt cực tốt cho Shorts.",
            "sequel_hook": "Part 2: Thử nghiệm tương tự với mật ong và dầu oliu siêu lạnh.",
            "hook_power": 94,
            "visual_wow_for_veo": 93,
            "series_expansion_score": 90,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_wf_2",
            "market_region": "US",
            "archetype": "what_if_physics",
            "title": "What Happens When Two Vortex Rings Collide Head-On?",
            "hook_question": "Can two invisible air rings shatter into a glowing halo?",
            "logline": (
                "Engineer Samira Patel fires dyed mist vortex rings from opposing glass cannons "
                "inside a dark acoustic tunnel."
            ),
            "character_name": "Samira Patel",
            "character_role": "Fluid Dynamics Engineer",
            "character_visual": (
                "30yo South Asian woman, braided ponytail, matte-navy utility jumpsuit with "
                "copper zipper, clear safety goggles on forehead, stylized 3D CGI realism"
            ),
            "location_1_name": "Dual-Cannon Mist Tunnel",
            "location_1_lighting": "Volumetric stage beams + neon-violet and gold rim light",
            "location_2_name": "High-Speed Optics Desk",
            "location_2_lighting": "Warm tungsten desk lamp + dark matte acoustic walls",
            "why_it_works": "Chuyển động va chạm đối xứng tạo hiệu ứng thỏa mãn thị giác mạnh.",
            "sequel_hook": "Part 2: Thử bắn 3 vòng xoáy cùng lúc tạo nút thắt tam giác.",
            "hook_power": 91,
            "visual_wow_for_veo": 95,
            "series_expansion_score": 87,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_asmr_1",
            "market_region": "US",
            "archetype": "impossible_craft_asmr",
            "title": "Carving a Working Compass Out of Pure Meteorite Iron",
            "hook_question": "Can space iron still point north after 4 billion years?",
            "logline": (
                "Master smith Leo Mercer slices, etches, and magnetizes a crystalline meteorite "
                "core into a pocket brass compass."
            ),
            "character_name": "Leo Mercer",
            "character_role": "Experimental Horologist",
            "character_visual": (
                "32yo man, short tousled dark hair, olive rolled sleeves over cream henley, "
                "leather apron with brass calipers, warm 3D CGI realism"
            ),
            "location_1_name": "Sunlit Brass Chronometer Bench",
            "location_1_lighting": "Golden afternoon sunbeams + warm tungsten workbench lamp",
            "location_2_name": "Acid-Etch & Magnetizing Tray",
            "location_2_lighting": "Focused overhead spotlight + deep mahogany shadows",
            "why_it_works": (
                "Vân Widmanstätten của thiên thạch kết hợp ASMR kim loại rất hút view US."
            ),
            "sequel_hook": (
                "Part 2: Thử độ chính xác của la bàn thiên thạch cạnh nam châm neodymium."
            ),
            "hook_power": 90,
            "visual_wow_for_veo": 92,
            "series_expansion_score": 89,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_asmr_2",
            "market_region": "US",
            "archetype": "impossible_craft_asmr",
            "title": "Slicing 100-Layer Molten Glass Marbles in Slow Motion",
            "hook_question": "What pattern hides inside a 1,100°C layered glass orb?",
            "logline": (
                "Glass artist Clara Wu twists glowing amber and cobalt rods into a dense marble "
                "before cleanly parting it to reveal a spiral galaxy."
            ),
            "character_name": "Clara Wu",
            "character_role": "3D Glassblower",
            "character_visual": (
                "27yo woman, short bob haircut, heat-resistant Kevlar sleeves over denim apron, "
                "amber-tinted furnace glasses, rich 3D stylized film realism"
            ),
            "location_1_name": "Amber Kiln & Annealing Bench",
            "location_1_lighting": "Warm molten orange furnace glow + cool studio fill",
            "location_2_name": "Crystal Polishing Pedestal",
            "location_2_lighting": "Soft museum spotlight on dark slate table",
            "why_it_works": "Màu thủy tinh nóng chảy trên Veo lên ánh sáng cực đẹp, ít lỗi vật lý.",
            "sequel_hook": "Part 2: Cho bọt khí vàng 24k vào lõi cầu thủy tinh.",
            "hook_power": 89,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 86,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_sf_1",
            "market_region": "US",
            "archetype": "sci_fi_micro_story",
            "title": "The Tiny Watchmaker Who Found a Stopped Second in Time",
            "hook_question": "Why did only one brass pocket watch keep ticking at 11:59?",
            "logline": (
                "Inside a frozen rainstorm, clockmaker Julian Park steps between suspended "
                "raindrops to replace a single missing ruby gear."
            ),
            "character_name": "Julian Park",
            "character_role": "Temporal Clockmaker",
            "character_visual": (
                "31yo man, round brass jeweler loupe over right eye, tweed vest over white "
                "rolled shirt, leather satchel, cinematic 3D animated short style"
            ),
            "location_1_name": "Frozen Rain Cobblestone Street",
            "location_1_lighting": "Moody blue twilight + warm streetlamp bokeh on frozen drops",
            "location_2_name": "Clocktower Interior Gear Room",
            "location_2_lighting": "Golden volumetric sunbeams slicing through dusty brass gears",
            "why_it_works": (
                "Hình ảnh giọt mưa đứng yên giữa không trung cực kỳ dễ viral dạng story."
            ),
            "sequel_hook": "Episode 2: Khi bánh răng ruby quay ngược chiều kim đồng hồ.",
            "hook_power": 95,
            "visual_wow_for_veo": 95,
            "series_expansion_score": 96,
            "recommended_format": "hybrid_longform",
        },
        {
            "topic_id": "us_sf_2",
            "market_region": "US",
            "archetype": "sci_fi_micro_story",
            "title": "A Pocket Bot Discovers Gravity Is Upside Down Outside",
            "hook_question": "What happens when a repair droid opens the dome hatch?",
            "logline": (
                "A palm-sized brass rover climbs out of an orbital greenhouse and watches fallen "
                "leaves drift upward into a sunlit cloud sea."
            ),
            "character_name": "Unit B-07 (Pip)",
            "character_role": "Miniature Greenhouse Rover",
            "character_visual": (
                "Palm-sized matte-cream and brushed-copper spherical rover with two expressive "
                "amber lens eyes and articulated gripping arms, Pixar-grade 3D CGI"
            ),
            "location_1_name": "Glass Orbital Greenhouse",
            "location_1_lighting": "Lush emerald foliage + warm dappled greenhouse sunlight",
            "location_2_name": "Inverted Cloud Hatch Balcony",
            "location_2_lighting": "Crisp high-altitude daylight + glowing golden horizon",
            "why_it_works": (
                "Nhân vật robot nhỏ biểu cảm bằng mắt cực dễ giữ đồng nhất giữa các cảnh."
            ),
            "sequel_hook": "Episode 2: Pip tìm thấy hạt giống phát sáng trôi từ tầng mây dưới lên.",
            "hook_power": 92,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 95,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_nat_1",
            "market_region": "US",
            "archetype": "nature_scale_wonder",
            "title": "Shrinking Inside a Single Snowflake Crystal as It Grows",
            "hook_question": "Why does every snowflake arm mirror the others in real time?",
            "logline": (
                "Micro-explorer Dr. Elena Cross rides an electrostatic probe inside a freezing "
                "cloud chamber to watch hexagonal branches sprout."
            ),
            "character_name": "Dr. Elena Cross",
            "character_role": "Micro-Scale Atmospheric Explorer",
            "character_visual": (
                "29yo woman in sleek ivory thermal flight suit with amber visor, short auburn "
                "hair, compact glowing backpack sensor, 3D cinematic realism"
            ),
            "location_1_name": "Microscopic Ice Lattice Canyon",
            "location_1_lighting": "Translucent sapphire ice refraction + crisp silver rim light",
            "location_2_name": "Cloud Chamber Entry Airlock",
            "location_2_lighting": "Cool misted steel + warm amber hatch beacon",
            "why_it_works": (
                "Phóng đại tinh thể băng tạo khung hình 16:9 cuối tuần đẹp như phim tài liệu."
            ),
            "sequel_hook": "Part 2: Thu nhỏ vào bên trong cấu trúc lục giác của tổ ong.",
            "hook_power": 88,
            "visual_wow_for_veo": 95,
            "series_expansion_score": 91,
            "recommended_format": "hybrid_longform",
        },
        {
            "topic_id": "us_nat_2",
            "market_region": "US",
            "archetype": "nature_scale_wonder",
            "title": "Why Desert Beetles Harvest Drinking Water From Thin Air",
            "hook_question": "How can one microscopic bump turn dry fog into a water drop?",
            "logline": (
                "Biomimicry designer Noah Brooks zooms into a Namib beetle shell replica to "
                "show how hydrophobic valleys channel morning mist."
            ),
            "character_name": "Noah Brooks",
            "character_role": "Biomimicry Designer",
            "character_visual": (
                "33yo man, curly dark hair, sand-colored field vest over slate tee, holding a "
                "brass macro lens, warm 3D stylized documentary realism"
            ),
            "location_1_name": "Sun-Drenched Mist Chamber",
            "location_1_lighting": "Warm desert dawn golden light + fine silver fog particles",
            "location_2_name": "Macro Polymer Workbench",
            "location_2_lighting": "Clean bright laboratory daylight on matte dark surface",
            "why_it_works": (
                "Kết nối tự nhiên + ứng dụng kỹ thuật thực tế, rất hợp tệp khán giả Mỹ."
            ),
            "sequel_hook": "Part 2: Thiết kế lưới thu sương mô phỏng da ếch sa mạc.",
            "hook_power": 87,
            "visual_wow_for_veo": 90,
            "series_expansion_score": 88,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_hid_1",
            "market_region": "US",
            "archetype": "everyday_hidden_world",
            "title": "Inside a Pin-Tumbler Lock: What Actually Happens When You Turn",
            "hook_question": "Why does one millimeter off keep a solid steel cylinder jammed?",
            "logline": (
                "With a transparent sapphire lock housing, Marcus Reid inserts a custom brass "
                "key to reveal all five spring pins snapping to the shear line."
            ),
            "character_name": "Marcus Reid",
            "character_role": "Mechanical Cutaway Specialist",
            "character_visual": (
                "34yo man, clean fade haircut, matte-black fitted work shirt with rolled cuffs, "
                "silver precision tweezers in breast pocket, 3D CGI realism"
            ),
            "location_1_name": "Transparent Cutaway Studio Bench",
            "location_1_lighting": "Crisp studio key light on brushed brass and clear acrylic",
            "location_2_name": "Macro Shear-Line Inspection Stand",
            "location_2_lighting": "High-contrast dark backdrop + warm gold edge lighting",
            "why_it_works": "Chủ đề cơ khí trong suốt luôn có lượt xem lại (replay) cực cao.",
            "sequel_hook": "Part 2: Mở khóa kết hợp bên trong một két sắt cơ học cổ điển.",
            "hook_power": 93,
            "visual_wow_for_veo": 91,
            "series_expansion_score": 92,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_hid_2",
            "market_region": "US",
            "archetype": "everyday_hidden_world",
            "title": "What Happens Inside a Mechanical Camera Shutter at 1/8000s",
            "hook_question": "Why doesn't the whole sensor ever see light at the same time?",
            "logline": (
                "Optical engineer Hannah Cho strips down a vintage titanium shutter curtain to "
                "reveal the razor-thin traveling slit."
            ),
            "character_name": "Hannah Cho",
            "character_role": "Optical Camera Technician",
            "character_visual": (
                "29yo woman, sleek high ponytail, charcoal technician jacket, thin titanium "
                "glasses, holding micro-screwdriver, clean 3D CGI realism"
            ),
            "location_1_name": "Optical Camera Repair Bench",
            "location_1_lighting": "Neutral daylight desk lamp + dark anti-static mat",
            "location_2_name": "Slow-Motion Light Projection Box",
            "location_2_lighting": "Deep darkroom + crisp collimated amber light beam",
            "why_it_works": (
                "Giải thích thứ ai cũng dùng hằng ngày bằng góc nhìn macro 3D cực cuốn."
            ),
            "sequel_hook": "Part 2: Bên trong cơ chế ổn định hình ảnh 5 trục (IBIS).",
            "hook_power": 89,
            "visual_wow_for_veo": 90,
            "series_expansion_score": 89,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "us_par_1",
            "market_region": "US",
            "archetype": "paradox_mind_bender",
            "title": "The Braess Paradox: Why Adding a Highway Makes Traffic Worse",
            "hook_question": "How can opening a brand-new shortcut slow everyone down?",
            "logline": (
                "Urban systems modeler Owen Grant places glowing miniature marbles on a "
                "dual-bridge brass track, then opens a center link that clogs both routes."
            ),
            "character_name": "Owen Grant",
            "character_role": "Systems & Game Theory Modeler",
            "character_visual": (
                "31yo man, neat wavy brown hair, navy crewneck sweater over collared shirt, "
                "slim silver glasses, clean 3D stylized CGI"
            ),
            "location_1_name": "Architectural Model Table",
            "location_1_lighting": "Warm overhead gallery track light on walnut and brass model",
            "location_2_name": "Digital Telemetry Wall Alcove",
            "location_2_lighting": "Cool blue ambient light + subtle amber grid lines",
            "why_it_works": "Nghịch lý giao thông kích thích tranh luận mạnh ở phần bình luận.",
            "sequel_hook": (
                "Part 2: Thử nghiệm nghịch lý dây lò xo cắt đứt lại làm vật nặng nhích lên."
            ),
            "hook_power": 92,
            "visual_wow_for_veo": 89,
            "series_expansion_score": 93,
            "recommended_format": "hybrid_longform",
        },
        {
            "topic_id": "us_par_2",
            "market_region": "US",
            "archetype": "paradox_mind_bender",
            "title": "Why a Chain Fountain Leaps Out of a Beaker on Its Own",
            "hook_question": "What invisible upward kick launches heavy steel beads into the air?",
            "logline": (
                "Dr. Maya Vance drops the end of a 10-meter brass bead chain off a glass shelf "
                "and watches an impossible arch rise two feet above the rim."
            ),
            "character_name": "Dr. Maya Vance",
            "character_role": "Lead Containment Physicist",
            "character_visual": (
                "28yo woman, chestnut low bun, silver-rimmed safety glasses, charcoal turtleneck "
                "under crisp white lab coat with amber sleeve stripe, 3D CGI realism"
            ),
            "location_1_name": "Elevated Glass Drop Gallery",
            "location_1_lighting": "Crisp cyan overhead LEDs + warm amber edge highlights",
            "location_2_name": "High-Speed Rim Inspection Stand",
            "location_2_lighting": "Clean dark backdrop + focused rim spotlight on brass beads",
            "why_it_works": (
                "Mould effect tự bay lên khỏi cốc nhìn như phép thuật nhưng 100% vật lý."
            ),
            "sequel_hook": "Part 2: Thay đổi chiều dài từng mắt xích để đo độ cao vòng cung.",
            "hook_power": 94,
            "visual_wow_for_veo": 93,
            "series_expansion_score": 90,
            "recommended_format": "short_3d",
        },
        # --- JP (12 topics: 2 per archetype) ---
        {
            "topic_id": "jp_wf_1",
            "market_region": "JP",
            "archetype": "what_if_physics",
            "title": "なぜガラス球はサイクロイド曲線で最速になるのか",
            "hook_question": "直線と曲線、どちらが先にゴールへ届くでしょうか？",
            "logline": (
                "物理職人・佐藤カイトがヒノキの作業台で、直線レールと最速降下曲線の"
                "真鍮レールを同時に転がす検証を行う。"
            ),
            "character_name": "Kaito Sato (佐藤カイト)",
            "character_role": "Precision Physics Craftsman",
            "character_visual": (
                "30yo Japanese craftsman, neat short black hair, indigo linen work jacket over "
                "white tee, minimalist silver wristwatch, refined Makoto-Shinkai 3D realism"
            ),
            "location_1_name": "Kyoto Cedar & Glass Workshop",
            "location_1_lighting": "Soft morning shoji daylight + warm hinoki wood tones",
            "location_2_name": "Sand-Pendulum Courtyard",
            "location_2_lighting": "Overcast tranquil garden light + pale raked white sand",
            "why_it_works": "Đề tài kinh điển nhưng dàn dựng tỉ mỉ đúng gu khán giả Nhật.",
            "sequel_hook": "次回：どの高さから放しても同時に着く等時曲線の実験。",
            "hook_power": 91,
            "visual_wow_for_veo": 92,
            "series_expansion_score": 90,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_wf_2",
            "market_region": "JP",
            "archetype": "what_if_physics",
            "title": "重さ1kgの鉄球を水銀に浮かべるとどうなるか",
            "hook_question": "鉄よりも重い液体の上では、鉄球はどう振る舞うのか。",
            "logline": (
                "研究者・蒼井レンが密閉ガラス槽の中で、密度差によって鉄球と真鍮塊が"
                "静かに浮き沈みする境界を観察する。"
            ),
            "character_name": "Aoi Ren (蒼井レン)",
            "character_role": "Optical & Material Researcher",
            "character_visual": (
                "26yo Japanese woman, straight dark hair tucked behind ear, thin tortoiseshell "
                "glasses, sage-green cardigan over white collared shirt, clean 3D CGI"
            ),
            "location_1_name": "Rainy Showa Observatory Bench",
            "location_1_lighting": "Soft rain-window daylight + warm brass desk lamp",
            "location_2_name": "Sealed Density Calibration Alcove",
            "location_2_lighting": "Calm cool slate lighting + crisp glass reflections",
            "why_it_works": (
                "Tính tương phản vật liệu (sắt nổi trên chất lỏng) rất thu hút người Nhật."
            ),
            "sequel_hook": "次回：密度の異なる5層の液体タワーで球を止める実験。",
            "hook_power": 90,
            "visual_wow_for_veo": 91,
            "series_expansion_score": 88,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_asmr_1",
            "market_region": "JP",
            "archetype": "impossible_craft_asmr",
            "title": "釘を一本も使わない組木パズルが完璧に噛み合う瞬間",
            "hook_question": "0.02ミリの隙間だけで、なぜこれほど強固に組み上がるのか。",
            "logline": (
                "木工職人・高橋レンがヒノキと黒檀の精密継手（つぎて）を滑らかに差し込み、"
                "空気が抜ける音とともに完全に一体化させる。"
            ),
            "character_name": "Ren Takahashi (高橋レン)",
            "character_role": "Kigumi Master Joiner",
            "character_visual": (
                "34yo Japanese artisan, calm expression, dark navy apron over charcoal shirt, "
                "rolled sleeves, precision brass marking gauge, refined 3D CGI realism"
            ),
            "location_1_name": "Hinoki Joinery Workbench",
            "location_1_lighting": "Warm oblique morning sunlight + fine wood shavings",
            "location_2_name": "Tatami Inspection Alcove",
            "location_2_lighting": "Soft diffused shoji glow + serene neutral shadows",
            "why_it_works": "Nghệ thuật mộc Kigumi Nhật Bản cực hợp chất ASMR tĩnh lặng trên Veo.",
            "sequel_hook": "次回：外からは絶対に開けられない四方蟻（しほうあり）の断面。",
            "hook_power": 93,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 92,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_asmr_2",
            "market_region": "JP",
            "archetype": "impossible_craft_asmr",
            "title": "透明な氷の球体を真鍮の熱だけで完璧に削り出す",
            "hook_question": "刃物を使わず、金属の重みだけで美しい球体が生まれます。",
            "logline": (
                "職人・佐藤カイトが常温の真鍮製アイスメーカーに純氷の塊を置き、重力と"
                "熱伝導だけで完璧な透明球へと溶かし出す。"
            ),
            "character_name": "Kaito Sato (佐藤カイト)",
            "character_role": "Precision Physics Craftsman",
            "character_visual": (
                "30yo Japanese craftsman, neat short black hair, indigo linen work jacket over "
                "white tee, minimalist silver wristwatch, refined 3D CGI realism"
            ),
            "location_1_name": "Kyoto Cedar & Glass Workshop",
            "location_1_lighting": "Soft morning shoji daylight + sparkling ice refraction",
            "location_2_name": "Dark Slate Cooling Tray",
            "location_2_lighting": "Minimalist spotlight on dark stone + subtle water mist",
            "why_it_works": (
                "Băng tan chậm qua khuôn đồng là chủ đề ASMR kinh điển có retention cao."
            ),
            "sequel_hook": "次回：真鍮と銅とアルミで氷の溶ける速さを同時に比較します。",
            "hook_power": 92,
            "visual_wow_for_veo": 95,
            "series_expansion_score": 89,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_sf_1",
            "market_region": "JP",
            "archetype": "sci_fi_micro_story",
            "title": "雨粒が空中で止まった夜、小さな天文台の時計が動き出す",
            "hook_question": "世界が静止した30秒間、観測室のレンズは何を映したのか。",
            "logline": (
                "雨の夜、天文台の真鍮製歯車が逆回転した瞬間、窓の外の雨粒が空中に"
                "宝石のように静止し、蒼井レンが光の粒子を手で受け止める。"
            ),
            "character_name": "Aoi Ren (蒼井レン)",
            "character_role": "Optical Observatory Keeper",
            "character_visual": (
                "26yo Japanese woman, straight dark hair tucked behind ear, thin tortoiseshell "
                "glasses, sage-green cardigan over white shirt, Makoto-Shinkai 3D style"
            ),
            "location_1_name": "Rainy Showa Observatory",
            "location_1_lighting": "Cool indigo rain-night glow + warm amber desk lantern",
            "location_2_name": "Brass Telescope Dome",
            "location_2_lighting": "Starlight slit + golden dust motes around brass gears",
            "why_it_works": (
                "Chất thơ kiểu Shinkai + cơ khí tinh xảo rất hợp thị hiếu anime 3D Nhật."
            ),
            "sequel_hook": "第2話：静止した雨粒の中に映り込んだもう一つの星の軌跡。",
            "hook_power": 94,
            "visual_wow_for_veo": 96,
            "series_expansion_score": 95,
            "recommended_format": "hybrid_longform",
        },
        {
            "topic_id": "jp_sf_2",
            "market_region": "JP",
            "archetype": "sci_fi_micro_story",
            "title": "古い駅舎の自動販売機が「未来の切符」を出した夜",
            "hook_question": "日付欄に刻まれていたのは、50年後の今日でした。",
            "logline": (
                "無人駅で雨宿りをする青年・春樹が、古びた真鍮の券売機から光るガラス製"
                "の切符を受け取り、ホームの霧の向こうに静かな列車を見る。"
            ),
            "character_name": "Haruki Mori (森 春樹)",
            "character_role": "Night-Train Archivist",
            "character_visual": (
                "24yo Japanese young man, neat dark hair, dark-olive long coat over cream knit "
                "sweater, canvas shoulder bag, atmospheric 3D animated film realism"
            ),
            "location_1_name": "Quiet Rural Wooden Station",
            "location_1_lighting": "Warm nostalgic amber platform bulbs + cool rainy night mist",
            "location_2_name": "Misty Railway Platform Edge",
            "location_2_lighting": "Soft silver moonlight + glowing warm train headlight",
            "why_it_works": (
                "Không khí hoài niệm Showa + yếu tố kỳ ảo nhẹ cực dễ kéo comment tiếng Nhật."
            ),
            "sequel_hook": "第2話：切符に書かれた架空の駅名で降りてみると。",
            "hook_power": 93,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 94,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_nat_1",
            "market_region": "JP",
            "archetype": "nature_scale_wonder",
            "title": "音の振動だけで砂が描く「クラドニ図形」の秘密",
            "hook_question": "特定の周波数になった瞬間、無秩序な砂が幾何学模様に変わります。",
            "logline": (
                "佐藤カイトが黒い真鍮板に白い珪砂を撒き、バイオリンの弓で縁を擦ることで"
                "次々と美しい幾何学模様を出現させる。"
            ),
            "character_name": "Kaito Sato (佐藤カイト)",
            "character_role": "Acoustic Physics Craftsman",
            "character_visual": (
                "30yo Japanese craftsman, neat short black hair, indigo linen work jacket over "
                "white tee, minimalist silver wristwatch, refined 3D CGI realism"
            ),
            "location_1_name": "Acoustic Resonance Studio",
            "location_1_lighting": "Soft side daylight highlighting fine white sand grains",
            "location_2_name": "Overhead Macro Camera Rig",
            "location_2_lighting": "High-contrast matte black plate + warm edge light",
            "why_it_works": (
                "Sóng âm Chladni vừa có âm thanh dễ chịu vừa có hình ảnh biến hình mãn nhãn."
            ),
            "sequel_hook": "次回：432Hzと528Hzで砂の模様がどう変化するかを16:9で完全比較。",
            "hook_power": 92,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 91,
            "recommended_format": "hybrid_longform",
        },
        {
            "topic_id": "jp_nat_2",
            "market_region": "JP",
            "archetype": "nature_scale_wonder",
            "title": "蓮の葉の上で水滴が「完全な球」になって転がる理由",
            "hook_question": "なぜ一滴の水も葉を濡らさずに弾き飛ばされるのか。",
            "logline": (
                "研究者・蒼井レンが顕微鏡スケールのモデル上で、ナノ突起が水滴を空中に"
                "支え続けるロータス効果を可視化する。"
            ),
            "character_name": "Aoi Ren (蒼井レン)",
            "character_role": "Biomaterial Researcher",
            "character_visual": (
                "26yo Japanese woman, straight dark hair tucked behind ear, thin tortoiseshell "
                "glasses, sage-green cardigan over white shirt, clean 3D CGI realism"
            ),
            "location_1_name": "Morning Lotus Glass Table",
            "location_1_lighting": "Fresh morning garden light + sparkling crystal water drops",
            "location_2_name": "Nano-Structure Scale Model Stand",
            "location_2_lighting": "Clean bright studio rim light on emerald micro-pillars",
            "why_it_works": (
                "Hình ảnh giọt nước tròn vo lăn trên lá sen rất hợp phong cách tinh tế JP."
            ),
            "sequel_hook": "次回：同じ構造をガラス表面に再現して水を弾く実験。",
            "hook_power": 88,
            "visual_wow_for_veo": 92,
            "series_expansion_score": 87,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_hid_1",
            "market_region": "JP",
            "archetype": "everyday_hidden_world",
            "title": "機械式腕時計の心臓部「トゥールビヨン」が重力を消す仕組み",
            "hook_question": "1秒間に何度も回転する極小の籠が、なぜ時間のズレをなくすのか。",
            "logline": (
                "時計技師・高橋レンが拡大ガラスケースの中で、わずか0.4グラムの"
                "真鍮製ケージが重力の誤差を打ち消す動きを分解して見せる。"
            ),
            "character_name": "Ren Takahashi (高橋レン)",
            "character_role": "Master Horologist",
            "character_visual": (
                "34yo Japanese artisan, calm expression, dark navy apron over charcoal shirt, "
                "brass watchmaker loupe, refined 3D CGI realism"
            ),
            "location_1_name": "Precision Watchmaker Desk",
            "location_1_lighting": "Focused warm magnifying lamp + dark leather desk mat",
            "location_2_name": "Macro Escapement Display Stand",
            "location_2_lighting": "Clean museum spotlight on spinning gold and steel gears",
            "why_it_works": "Khán giả Nhật cực mê cơ khí chính xác và đồng hồ cơ.",
            "sequel_hook": "次回：400年間狂わない永久カレンダー機構の歯車配置。",
            "hook_power": 91,
            "visual_wow_for_veo": 93,
            "series_expansion_score": 92,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_hid_2",
            "market_region": "JP",
            "archetype": "everyday_hidden_world",
            "title": "万年筆のペン先が「インクをこぼさず」書き続けられる秘密",
            "hook_question": "空気とインクが狭い溝ですれ違う、静かな毛細管現象。",
            "logline": (
                "透明なガラス軸の万年筆を使い、インクが紙に触れた瞬間だけ毛細管現象で"
                "流れ出すミクロの仕組みを観察する。"
            ),
            "character_name": "Aoi Ren (蒼井レン)",
            "character_role": "Fluid & Optics Researcher",
            "character_visual": (
                "26yo Japanese woman, straight dark hair tucked behind ear, thin tortoiseshell "
                "glasses, sage-green cardigan over white shirt, clean 3D CGI"
            ),
            "location_1_name": "Calligraphy & Optics Study",
            "location_1_lighting": "Warm shoji afternoon light on walnut desk and cream paper",
            "location_2_name": "Macro Nib & Feed Inspection Rig",
            "location_2_lighting": "Crisp backlight revealing deep cobalt ink channels",
            "why_it_works": "Văn phòng phẩm & bút máy Nhật có lượng fan trung thành cực lớn.",
            "sequel_hook": "次回：無重力空間で普通のペンと万年筆はどう違うのか。",
            "hook_power": 89,
            "visual_wow_for_veo": 90,
            "series_expansion_score": 88,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_par_1",
            "market_region": "JP",
            "archetype": "paradox_mind_bender",
            "title": "屈折率を揃えると「透明なガラス棒」が目の前から消える実験",
            "hook_question": "液体に沈めた瞬間、なぜ輪郭ごと見えなくなるのか。",
            "logline": (
                "蒼井レンがホウケイ酸ガラスのビーカーに屈折率1.47の液体を注ぎ、"
                "中に隠されていた3つのガラス球を浮かび上がらせる。"
            ),
            "character_name": "Aoi Ren (蒼井レン)",
            "character_role": "Optical Physics Researcher",
            "character_visual": (
                "26yo Japanese woman, straight dark hair tucked behind ear, thin tortoiseshell "
                "glasses, sage-green cardigan over white shirt, clean 3D CGI"
            ),
            "location_1_name": "Rainy Showa Observatory Bench",
            "location_1_lighting": "Soft rain-window daylight + warm brass desk lamp",
            "location_2_name": "Lantern-Lit Optical Darkroom",
            "location_2_lighting": "Deep indigo shadows + focused amber laser beam",
            "why_it_works": "Thí nghiệm quang học sạch sẽ, gây bất ngờ ngay trong 2 giây đầu.",
            "sequel_hook": "次回：光を逆に曲げるメタマテリアル構造の実験。",
            "hook_power": 93,
            "visual_wow_for_veo": 94,
            "series_expansion_score": 91,
            "recommended_format": "short_3d",
        },
        {
            "topic_id": "jp_par_2",
            "market_region": "JP",
            "archetype": "paradox_mind_bender",
            "title": "2つの円が噛み合うのに「真四角」に転がるルーローの三角形",
            "hook_question": "丸くないのに、なぜ同じ高さのまま滑らかに転がるのか。",
            "logline": (
                "佐藤カイトが真鍮製のルーローの三角形を2枚のガラス板の間に挟み、"
                "定規で高さを測りながら滑らかに転がして見せる。"
            ),
            "character_name": "Kaito Sato (佐藤カイト)",
            "character_role": "Precision Geometry Craftsman",
            "character_visual": (
                "30yo Japanese craftsman, neat short black hair, indigo linen work jacket over "
                "white tee, minimalist silver wristwatch, refined 3D CGI realism"
            ),
            "location_1_name": "Kyoto Cedar & Glass Workshop",
            "location_1_lighting": "Soft morning shoji daylight + warm hinoki workbench",
            "location_2_name": "Square-Hole Drilling Jig Table",
            "location_2_lighting": "Clean overhead studio light on brass and dark walnut",
            "why_it_works": (
                "Hình học định rộng (Reuleaux triangle) vừa đẹp mắt vừa có tính ứng dụng."
            ),
            "sequel_hook": "次回：この三角形を使って「真四角の穴」をドリルで開ける実験。",
            "hook_power": 90,
            "visual_wow_for_veo": 92,
            "series_expansion_score": 92,
            "recommended_format": "hybrid_longform",
        },
    ]


class _GeminiTopicItem(BaseModel):
    archetype: str
    title: str
    hook_question: str
    logline: str
    character_name: str
    character_role: str
    character_visual: str
    location_1_name: str
    location_1_lighting: str
    location_2_name: str
    location_2_lighting: str
    why_it_works: str
    sequel_hook: str
    hook_power: int = Field(ge=60, le=99)
    visual_wow_for_veo: int = Field(ge=60, le=99)
    series_expansion_score: int = Field(ge=60, le=99)


class _GeminiTopicBatch(BaseModel):
    topics: list[_GeminiTopicItem]


def _score_and_wrap(
    raw: dict[str, Any],
    *,
    market_region: MarketRegion,
    format_mode: FormatMode,
    source: Literal["curated_brain", "gemini_scout"],
) -> FlowTopicCandidate | None:
    safety = evaluate_brand_safety(
        title=raw["title"],
        script_text=f"{raw['hook_question']} {raw['logline']}",
        contains_synthetic_media=True,
    )
    if not safety.get("passed", False) or int(safety.get("score", 0)) < 80:
        return None
    safety_score = int(safety["score"])
    hook_p = int(raw.get("hook_power", 88))
    wow = int(raw.get("visual_wow_for_veo", 88))
    series_s = int(raw.get("series_expansion_score", 88))
    overall = round((hook_p * 0.35) + (wow * 0.30) + (series_s * 0.20) + (safety_score * 0.15))

    archetype_id = raw.get("archetype", "what_if_physics")
    if archetype_id not in _ARCHETYPE_LABELS:
        archetype_id = "what_if_physics"

    return FlowTopicCandidate(
        topic_id=raw.get("topic_id") or f"topic_{uuid.uuid4().hex[:8]}",
        market_region=market_region,
        archetype=archetype_id,
        archetype_label=_ARCHETYPE_LABELS[archetype_id],
        title=raw["title"],
        hook_question=raw["hook_question"],
        logline=raw["logline"],
        character_name=raw["character_name"],
        character_role=raw["character_role"],
        character_visual=raw["character_visual"],
        location_1_name=raw["location_1_name"],
        location_1_lighting=raw["location_1_lighting"],
        location_2_name=raw["location_2_name"],
        location_2_lighting=raw["location_2_lighting"],
        why_it_works=raw["why_it_works"],
        sequel_hook=raw["sequel_hook"],
        hook_power=hook_p,
        visual_wow_for_veo=wow,
        series_expansion_score=series_s,
        brand_safety_score=safety_score,
        overall_score=overall,
        source=source,
        recommended_format=raw.get("recommended_format", format_mode),
    )


def _try_gemini_topic_scout(
    *,
    market_region: MarketRegion,
    archetype: str | None,
    keyword: str,
    used_titles: list[str],
    format_mode: FormatMode,
) -> list[FlowTopicCandidate]:
    if not collect_api_keys():
        return []
    lang = "English (US)" if market_region == "US" else "Japanese (natural native)"
    arch_hint = archetype or "any of: " + ", ".join(_ARCHETYPE_LABELS.keys())
    avoid_block = "\n".join(f"- {t}" for t in used_titles[:20]) or "- (none)"
    prompt = (
        f"You are a viral YouTube 3D Short-Film & Curiosity Strategist for market={market_region} "
        f"(write title, hook_question, logline, sequel_hook in {lang}; write why_it_works in "
        f"concise Vietnamese).\n"
        f"Archetype preference: {arch_hint}.\n"
        f"Optional niche keyword: {keyword or 'fresh high-retention curiosity'}.\n"
        "STRICT RULES:\n"
        "1) Generate 3 fresh, non-repeating video series ideas optimized for Google Flow 3D.\n"
        "2) Each idea MUST have 1 recurring character (detailed immutable visual) and EXACTLY "
        "2 contrasting locations.\n"
        "3) 100% advertiser-safe (science, craft, cozy sci-fi, optical wonder; NO politics, "
        "violence, or copyrighted IP).\n"
        f"4) DO NOT repeat or closely resemble any of these past titles:\n{avoid_block}"
    )
    try:
        batch = generate_structured(prompt, _GeminiTopicBatch, timeout_s=35.0)
    except (GeminiError, Exception):
        return []

    results: list[FlowTopicCandidate] = []
    for item in batch.topics:
        raw = item.model_dump()
        if is_too_similar(raw["title"], used_titles):
            continue
        wrapped = _score_and_wrap(
            raw,
            market_region=market_region,
            format_mode=format_mode,
            source="gemini_scout",
        )
        if wrapped is not None:
            results.append(wrapped)
    return results


def discover_flow_topics(
    *,
    market_region: MarketRegion = "US",
    archetype: str | None = None,
    format_mode: FormatMode = "short_3d",
    keyword: str = "",
    limit: int = 6,
    use_ai: bool = False,
    used_titles: list[str] | None = None,
) -> list[FlowTopicCandidate]:
    """Return diverse, brand-safe, non-repeating Flow 3D topic candidates ranked by score."""
    avoid_titles = _collect_used_titles(used_titles)
    kw = keyword.strip().lower()

    candidates: list[FlowTopicCandidate] = []
    if use_ai:
        candidates.extend(
            _try_gemini_topic_scout(
                market_region=market_region,
                archetype=archetype,
                keyword=keyword,
                used_titles=avoid_titles,
                format_mode=format_mode,
            )
        )

    for raw in _curated_topic_bank():
        if raw["market_region"] != market_region:
            continue
        if archetype and raw["archetype"] != archetype:
            continue
        if is_too_similar(raw["title"], avoid_titles):
            continue
        wrapped = _score_and_wrap(
            raw,
            market_region=market_region,
            format_mode=format_mode,
            source="curated_brain",
        )
        if wrapped is not None:
            candidates.append(wrapped)

    # Fallback if user exhausted all curated titles in a niche: relax similarity once
    if not candidates:
        for raw in _curated_topic_bank():
            if raw["market_region"] != market_region:
                continue
            if archetype and raw["archetype"] != archetype:
                continue
            wrapped = _score_and_wrap(
                raw,
                market_region=market_region,
                format_mode=format_mode,
                source="curated_brain",
            )
            if wrapped is not None:
                candidates.append(wrapped)

    def _rank_key(item: FlowTopicCandidate) -> tuple[int, int, int]:
        kw_hit = (
            1
            if kw
            and (
                kw in item.title.lower()
                or kw in item.logline.lower()
                or kw in item.why_it_works.lower()
            )
            else 0
        )
        fmt_hit = 1 if item.recommended_format == format_mode else 0
        return (kw_hit, fmt_hit, item.overall_score)

    candidates.sort(key=_rank_key, reverse=True)
    return candidates[: max(1, min(limit, 12))]


def build_blueprint_from_topic(topic: FlowTopicCandidate) -> dict[str, Any]:
    """Convert any FlowTopicCandidate into a full Continuity Blueprint for Flow Studio."""
    slug_base = re.sub(r"[^a-z0-9]+", "-", topic.title.lower()).strip("-")[:32]
    series_slug = f"{topic.market_region.lower()}-{topic.archetype}-{slug_base or topic.topic_id}"
    ref_slug = re.sub(r"[^A-Z0-9]+", "_", topic.character_name.split("(")[0].upper()).strip("_")
    char_tag = f"@CHAR_{ref_slug[:10] or 'MAIN'}"

    is_jp = topic.market_region == "JP"
    character = {
        "name": topic.character_name,
        "role": topic.character_role,
        "ref_tag": char_tag,
        "immutable_descriptor": f"{topic.character_name}, {topic.character_visual}",
        "image_prompt": (
            f"Character turnaround reference sheet, front, 3/4 and profile views on neutral "
            f"studio backdrop, {topic.character_name}, {topic.character_visual}, crisp 85mm "
            f"cinematic 3D CGI lighting, consistent anatomy, no text, no watermark"
        ),
        "negative_prompt": (
            "changing outfit, changing hair, extra fingers, distorted face, anime flat 2D, "
            "watermark, text overlay"
        ),
    }
    locations = [
        {
            "id": "loc_1",
            "name": topic.location_1_name,
            "ref_tag": "@LOC_1",
            "lighting_palette": topic.location_1_lighting,
            "image_prompt": (
                f"Empty establishing 3D CGI scene of {topic.location_1_name}, "
                f"{topic.location_1_lighting}, clean architectural depth, cinematic film still, "
                f"no people, no text, no watermark"
            ),
        },
        {
            "id": "loc_2",
            "name": topic.location_2_name,
            "ref_tag": "@LOC_2",
            "lighting_palette": topic.location_2_lighting,
            "image_prompt": (
                f"Empty establishing 3D CGI scene of {topic.location_2_name}, "
                f"{topic.location_2_lighting}, clean architectural depth, cinematic film still, "
                f"no people, no text, no watermark"
            ),
        },
    ]

    if is_jp:
        scripts = [
            topic.hook_question,
            f"まずは{topic.location_1_name}で条件を正確に揃えて準備します。",
            f"{topic.location_2_name}へ移り、変化の瞬間を間近で観測します。",
            "ここで予想外の現象が起きます。細部の動きに注目してください。",
            f"実験完了です。{topic.sequel_hook}",
            "より精密な測定のため、角度と条件を微調整します。",
            "条件を2倍に引き上げても同じ法則が成り立つか確認します。",
            f"本日の検証はここまでです。{topic.sequel_hook}",
        ]
    else:
        scripts = [
            topic.hook_question,
            f"First, let's lock the baseline inside {topic.location_1_name}.",
            f"Now watch closely from {topic.location_2_name} as the core reaction begins.",
            "Here is the twist nobody expects—look right at the center boundary.",
            f"Clean result in seconds. {topic.sequel_hook}",
            "Before scaling up, let's calibrate every angle for a second run.",
            "Now we double the intensity to see if the exact same pattern holds.",
            f"That settles the experiment. Subscribe for {topic.sequel_hook}",
        ]

    beats = [
        {
            "chapter": "01 · Hook",
            "title": "The 2-Second Visual Hook",
            "loc_id": "loc_1",
            "action": (
                f"introduces the focal apparatus for '{topic.title}' with focused anticipation "
                f"as the initial anomaly begins"
            ),
            "camera": "Tight medium close-up with slow dramatic push-in",
            "keyframe": (
                f"inside {topic.location_1_name}, centered framing on the key experiment "
                f"subject with clear facial expression"
            ),
            "script": scripts[0],
        },
        {
            "chapter": "02 · Setup",
            "title": "Locking the Baseline",
            "loc_id": "loc_1",
            "action": (
                f"carefully aligns the primary mechanism in {topic.location_1_name} before "
                f"triggering the sequence"
            ),
            "camera": "Smooth lateral slider shot across the apparatus",
            "keyframe": (
                f"adjusting the precision setup in {topic.location_1_name}, clean depth of field"
            ),
            "script": scripts[1],
        },
        {
            "chapter": "03 · Escalation",
            "title": "Shifting Perspective & Reaction",
            "loc_id": "loc_2",
            "action": (
                f"observes the escalating physical transformation from {topic.location_2_name} "
                f"as light and motion intensify"
            ),
            "camera": "Over-the-shoulder tracking shot into the reaction",
            "keyframe": (
                f"standing inside {topic.location_2_name} observing the mid-experiment reaction"
            ),
            "script": scripts[2],
        },
        {
            "chapter": "04 · Twist",
            "title": "The Counter-Intuitive Peak",
            "loc_id": "loc_1",
            "action": (
                "leans in as the central phenomenon hits its unexpected peak twist with crisp "
                "physical detail"
            ),
            "camera": "Slow 30-degree orbital arc around subject",
            "keyframe": (
                f"close-up inside {topic.location_1_name} capturing the peak visual twist"
            ),
            "script": scripts[3],
        },
        {
            "chapter": "05 · Payoff",
            "title": "Clean Resolution & Sequel Hook",
            "loc_id": "loc_1",
            "action": (
                "steps back calmly as the system settles into clean symmetry, glancing toward "
                "camera for the closing beat"
            ),
            "camera": "Balanced wide pull-back framing character and result",
            "keyframe": (
                f"standing calmly in {topic.location_1_name} with the completed result in frame"
            ),
            "script": scripts[4],
        },
    ]

    longform_extra_beats = [
        {
            "chapter": "06 · Calibration",
            "title": "Precision Angle Check",
            "loc_id": "loc_2",
            "action": (
                f"checks measurements in {topic.location_2_name} before running the scaled test"
            ),
            "camera": "Steady medium close-up with subtle dolly",
            "keyframe": f"checking calibration instruments in {topic.location_2_name}",
            "script": scripts[5],
        },
        {
            "chapter": "07 · Scaled Run",
            "title": "Double-Scale Verification",
            "loc_id": "loc_1",
            "action": (
                f"triggers the doubled-scale test inside {topic.location_1_name} with heightened "
                f"visual contrast"
            ),
            "camera": "Low-angle tracking shot capturing full scale",
            "keyframe": f"observing the larger-scale reaction inside {topic.location_1_name}",
            "script": scripts[6],
        },
        {
            "chapter": "08 · Closing",
            "title": "Final Takeaway & Next Episode",
            "loc_id": "loc_2",
            "action": (
                f"powers down the console in {topic.location_2_name} with a calm closing gesture"
            ),
            "camera": "Gentle static medium portrait",
            "keyframe": f"calm closing portrait inside {topic.location_2_name}",
            "script": scripts[7],
        },
    ]

    return {
        "series_slug": series_slug,
        "title": topic.title,
        "logline": topic.logline,
        "archetype": topic.archetype,
        "topic_score": topic.overall_score,
        "sequel_hook": topic.sequel_hook,
        "character": character,
        "locations": locations,
        "beats": beats,
        "longform_extra_beats": longform_extra_beats,
    }
