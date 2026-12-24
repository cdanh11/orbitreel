"""Open Creative Research Brain v2: StyleBible + 3-Act Blueprint generator."""

from __future__ import annotations

import logging
import random
from typing import Any

from pydantic import BaseModel, Field

from app.ai import gemini

logger = logging.getLogger(__name__)

OPEN_ARCHETYPES: tuple[str, ...] = (
    "fantasy_story",
    "science_what_if",
    "quick_quiz",
    "how_it_works",
    "roblox_lego_story",
    "glass_fruit_asmr",
    "cozy_cooking_asmr",
    "open_topic",
)

_VALID_FOLEY_CUES: tuple[str, ...] = (
    "crystal_slice",
    "ice_crunch",
    "pan_sizzle",
    "knife_chop",
    "brick_snap",
    "coin_burst",
    "countdown_tick",
    "reveal_chime",
    "level_up",
    "lab_bubble",
    "ding",
    "pop",
    "riser",
    "whoosh",
)

_VALID_ASSET_PREFS: tuple[str, ...] = ("flow_video", "flow_image", "ai_image")
_VALID_MOTIONS: tuple[str, ...] = ("zoom_in", "zoom_out", "pan_left", "pan_right", "static")

_OPEN_CATALOG: tuple[tuple[str, str], ...] = (
    (
        "A tiny crystal fox awakens inside a frozen clockwork city to ignite the Golden Clocktower",
        "fantasy_story",
    ),
    (
        "What happens if you drop a bowling ball and feather in a giant vacuum chamber?",
        "science_what_if",
    ),
    (
        "Which liquid freezes faster in liquid nitrogen: honey, water, or lava?",
        "quick_quiz",
    ),
    (
        "How does a hydraulic press turn graphite into sparkling crystal?",
        "how_it_works",
    ),
    (
        "Noob builds a wooden Roblox shelter before the neon tsunami hits",
        "roblox_lego_story",
    ),
    (
        "Slicing translucent crystal glass strawberry on dark oak wood",
        "glass_fruit_asmr",
    ),
    (
        "Midnight cozy anime kitchen: sizzling crispy ramen & soft-boiled egg",
        "cozy_cooking_asmr",
    ),
    (
        "Why do lightning bolts glow purple and split into fractal branches?",
        "open_topic",
    ),
)


class StyleBible(BaseModel):
    """Consistent visual art-direction lock injected across all scene prompts."""

    visual_style: str
    palette_keywords: list[str]
    lighting: str
    camera_lens: str
    character_or_subject_lock: str
    forbidden_elements: list[str] = Field(default_factory=list)


class StoryScenePlan(BaseModel):
    """Single scene specification inside a 3-Act vertical Short blueprint."""

    scene_index: int
    act: int
    role: str
    duration_s: float
    narration_text: str
    on_screen_text: str
    visual_prompt: str
    asset_preference: str = "ai_image"
    foley_cue: str = "pop"
    motion_effect: str = "zoom_in"
    countdown_s: int = 0
    badge_label: str = ""
    badge_value: str = ""


class CreativeBlueprint(BaseModel):
    """Complete 3-Act creative plan ready for visual asset sourcing & rendering."""

    title: str
    topic: str
    archetype: str
    language: str
    voice_enabled: bool
    hook_question: str
    quiz_answer: str = ""
    style_bible: StyleBible
    scenes: list[StoryScenePlan]
    social_package: dict[str, Any] = Field(default_factory=dict)


def _norm_lang(language: str) -> str:
    code = (language or "en").strip().lower()[:2]
    return code if code in ("en", "ja", "vi") else "en"


def _infer_archetype(topic: str, requested: str, rng: random.Random) -> str:
    if requested in OPEN_ARCHETYPES:
        return requested
    low = (topic or "").strip().lower()
    if not low:
        return rng.choice(OPEN_ARCHETYPES)
    if any(
        k in low
        for k in (
            "fantasy",
            "clockwork",
            "magic",
            "dragon",
            "portal",
            "kingdom",
            "steampunk",
            "giả tưởng",
        )
    ):
        return "fantasy_story"
    if any(k in low for k in ("roblox", "lego", "voxel", "obby", "brick", "noob", "minecraft")):
        return "roblox_lego_story"
    if any(k in low for k in ("quiz", "guess", "which", "riddle", "trắc nghiệm", "クイズ")):
        return "quick_quiz"
    if any(k in low for k in ("glass fruit", "crystal", "pha lê", "ガラス", "slicing")):
        return "glass_fruit_asmr"
    if any(k in low for k in ("cook", "ramen", "mochi", "kitchen", "nấu", "料理")):
        return "cozy_cooking_asmr"
    if any(k in low for k in ("how ", "how does", "inside", "mechanism", "cơ chế", "仕組み")):
        return "how_it_works"
    if any(
        k in low
        for k in (
            "what if",
            "vacuum",
            "gravity",
            "chemistry",
            "nitrogen",
            "lava",
            "experiment",
            "science",
            "thí nghiệm",
        )
    ):
        return "science_what_if"
    return "open_topic"


def _build_style_bible(archetype: str, topic: str) -> StyleBible:
    short_subj = (topic or archetype).strip()[:72]
    if archetype == "fantasy_story":
        return StyleBible(
            visual_style="Cinematic 3D dark fantasy animation film, rich atmospheric depth",
            palette_keywords=["amber gold", "midnight cobalt", "brass bronze", "frost white"],
            lighting="Volumetric moonlight and glowing warm ember core highlights",
            camera_lens="35mm sweeping cinematic camera, 9:16 vertical, zero on-screen text",
            character_or_subject_lock=(
                f"Cohesive continuous protagonist & world across every scene: {short_subj}"
            ),
            forbidden_elements=["text overlays", "subtitles", "watermarks", "jump cuts"],
        )
    if archetype == "roblox_lego_story":
        return StyleBible(
            visual_style="Stylized 3D isometric voxel & Lego brick diorama, glossy ABS plastic",
            palette_keywords=["electric cyan", "lego gold", "neon emerald", "storm slate"],
            lighting="Dramatic volumetric rim lighting with glowing neon brick beacons",
            camera_lens="35mm crisp isometric miniature lens, 9:16 vertical",
            character_or_subject_lock=f"Chunky blocky Lego-style builder hero in {short_subj}",
            forbidden_elements=[
                "blurry text",
                "watermarks",
                "photorealistic gore",
                "cropped heads",
            ],
        )
    if archetype == "glass_fruit_asmr":
        return StyleBible(
            visual_style="Hyper-detailed macro photography of translucent crystal glass sculpture",
            palette_keywords=["ruby prism", "obsidian oak", "caustic cyan", "diamond white"],
            lighting="Studio caustic backlight shining through faceted crystal slices",
            camera_lens="85mm macro f/2.8 shallow depth of field, 9:16 vertical",
            character_or_subject_lock=(
                f"Translucent faceted crystal fruit on dark wood: {short_subj}"
            ),
            forbidden_elements=["cluttered background", "watermarks", "cartoon stickers"],
        )
    if archetype == "cozy_cooking_asmr":
        return StyleBible(
            visual_style="Warm Studio Ghibli inspired 2D anime midnight kitchen illustration",
            palette_keywords=["warm amber", "toasted gold", "matcha jade", "midnight indigo"],
            lighting="Cozy overhead pendant lamp glow with rising steam highlights",
            camera_lens="50mm cinematic close-up angle, 9:16 vertical",
            character_or_subject_lock=f"Artisanal steaming dish in dark ceramic pan: {short_subj}",
            forbidden_elements=["messy kitchen clutter", "watermarks", "burnt artifacts"],
        )
    if archetype in ("science_what_if", "quick_quiz", "how_it_works"):
        return StyleBible(
            visual_style="High-contrast dark-glass futuristic science lab render, crisp diagrams",
            palette_keywords=["neon cyan", "solar amber", "deep navy", "plasma white"],
            lighting="Clean laboratory rim lighting with glowing glass chamber reflections",
            camera_lens="35mm sharp studio frame, 9:16 vertical",
            character_or_subject_lock=(
                f"Glowing dark-glass physics/science chamber for: {short_subj}"
            ),
            forbidden_elements=["tiny unreadable text", "watermarks", "distorted hands"],
        )
    return StyleBible(
        visual_style="Bold modern vertical 3D/2D editorial illustration with vivid depth",
        palette_keywords=["cyber cyan", "warm gold", "deep obsidian", "coral accent"],
        lighting="High-contrast cinematic key light with crisp rim highlights",
        camera_lens="35mm clean vertical framing, 9:16 vertical",
        character_or_subject_lock=f"Central glowing focal subject illustrating: {short_subj}",
        forbidden_elements=["watermarks", "text overlays", "low-res blur"],
    )


def _build_social_package(
    title: str,
    hook_question: str,
    archetype: str,
    language: str,
) -> dict[str, Any]:
    lang = _norm_lang(language)
    if lang == "ja":
        tags = ["#ショート", "#雑学", "#科学", "#ASMR", "#検証"]
        desc = f"{hook_question}\n最後まで見て結末をチェック！チャンネル登録お願いします。"
    elif lang == "vi":
        tags = ["#shorts", "#kienthuc", "#asmr", "#khoahoc", "#thuthach"]
        desc = f"{hook_question}\nXem đến giây cuối để thấy kết quả bất ngờ!"
    else:
        tags = ["#shorts", "#science", "#oddlysatisfying", "#asmr", "#whatif"]
        desc = f"{hook_question}\nWatch until the Act 3 payoff! Subscribe for daily drops."

    meta = {
        "title": title[:95],
        "description": desc,
        "tags": tags,
        "archetype": archetype,
    }
    return {
        "youtube": meta,
        "tiktok": meta,
        "facebook": meta,
    }


def _fallback_blueprint(
    topic: str,
    archetype: str,
    language: str,
    duration_s: int,
    voice_enabled: bool,
    use_flow_video: bool,
) -> CreativeBlueprint:
    lang = _norm_lang(language)
    bible = _build_style_bible(archetype, topic)
    short_topic = topic.strip()

    # Allocate 4 tight 3-Act scenes summing cleanly to duration_s
    d1 = round(duration_s * 0.17, 1)
    d2 = round(duration_s * 0.28, 1)
    d3 = round(duration_s * 0.28, 1)
    d4 = round(max(3.0, duration_s - (d1 + d2 + d3)), 1)

    pref_hook = "flow_video" if use_flow_video else "ai_image"
    pref_mid = "flow_image" if use_flow_video else "ai_image"
    pref_payoff = "flow_video" if use_flow_video else "ai_image"

    if archetype == "quick_quiz":
        hook_q = short_topic if "?" in short_topic else f"Quick Quiz: {short_topic}?"
        ans = (
            "Both hit at the exact same time in a vacuum!"
            if "feather" in short_topic.lower()
            else ("Option A wins the science check!")
        )
        if lang == "vi":
            ans = "Đáp án chính xác sẽ lộ diện ngay!"
        elif lang == "ja":
            ans = "正解は今すぐ発表！"
        scenes = [
            StoryScenePlan(
                scene_index=0,
                act=1,
                role="hook",
                duration_s=d1,
                narration_text=hook_q if voice_enabled else "",
                on_screen_text=hook_q[:64],
                visual_prompt=f"Dramatic vertical setup showing the challenge: {short_topic}",
                asset_preference=pref_hook,
                foley_cue="whoosh",
                motion_effect="zoom_in",
                badge_label="ACT 1 · QUIZ",
                badge_value="GUESS NOW",
            ),
            StoryScenePlan(
                scene_index=1,
                act=2,
                role="setup",
                duration_s=d2,
                narration_text="Look closely at both clues before the timer runs out."
                if voice_enabled
                else "",
                on_screen_text="Compare both sides carefully!",
                visual_prompt=f"Split comparison inside glowing lab chamber: {short_topic}",
                asset_preference=pref_mid,
                foley_cue="lab_bubble",
                motion_effect="pan_right",
                badge_label="ACT 2 · CLUE",
                badge_value="50 / 50",
            ),
            StoryScenePlan(
                scene_index=2,
                act=2,
                role="countdown",
                duration_s=d3,
                narration_text="Three, two, one — lock in your answer!" if voice_enabled else "",
                on_screen_text="LOCK YOUR ANSWER · 3 · 2 · 1",
                visual_prompt=f"Tension building right before experiment release: {short_topic}",
                asset_preference="ai_image",
                foley_cue="countdown_tick",
                motion_effect="zoom_in",
                countdown_s=3,
                badge_label="COUNTDOWN",
                badge_value="3·2·1",
            ),
            StoryScenePlan(
                scene_index=3,
                act=3,
                role="payoff",
                duration_s=d4,
                narration_text=ans if voice_enabled else "",
                on_screen_text=ans[:68],
                visual_prompt=f"Explosive victorious reveal showing the true answer: {short_topic}",
                asset_preference=pref_payoff,
                foley_cue="reveal_chime",
                motion_effect="zoom_out",
                badge_label="ACT 3 · ANSWER",
                badge_value="SOLVED",
            ),
        ]
    elif archetype == "roblox_lego_story":
        hook_q = f"{short_topic} — Can the blocky hero survive?"
        ans = "FORTRESS COMPLETE · LEVEL 100!"
        scenes = [
            StoryScenePlan(
                scene_index=0,
                act=1,
                role="hook",
                duration_s=d1,
                narration_text=hook_q if voice_enabled else "",
                on_screen_text="NOOB SHELTER VS MEGA STORM!",
                visual_prompt=f"Tiny wooden Lego brick shelter facing dark horizon: {short_topic}",
                asset_preference=pref_hook,
                foley_cue="brick_snap",
                motion_effect="zoom_in",
                badge_label="LVL 1 · NOOB",
                badge_value="WOOD",
            ),
            StoryScenePlan(
                scene_index=1,
                act=2,
                role="build",
                duration_s=d2,
                narration_text="Snapping neon blocks fast to reinforce the walls!"
                if voice_enabled
                else "",
                on_screen_text="UPGRADING WALLS + TRAPS!",
                visual_prompt=f"Blocky character stacking glowing cyan Lego bricks: {short_topic}",
                asset_preference=pref_mid,
                foley_cue="brick_snap",
                motion_effect="pan_left",
                badge_label="LVL 25 · BUILD",
                badge_value="+50 BRICKS",
            ),
            StoryScenePlan(
                scene_index=2,
                act=2,
                role="climax",
                duration_s=d3,
                narration_text="The giant blue wave crashes into the shield!"
                if voice_enabled
                else "",
                on_screen_text="WAVE IMPACT IN 3 · 2 · 1!",
                visual_prompt=(
                    f"Massive glowing blue brick flood crashing into neon fortress: {short_topic}"
                ),
                asset_preference="ai_image",
                foley_cue="riser",
                motion_effect="zoom_in",
                countdown_s=3,
                badge_label="LVL 75 · WAVE",
                badge_value="HOLDING",
            ),
            StoryScenePlan(
                scene_index=3,
                act=3,
                role="payoff",
                duration_s=d4,
                narration_text="Fortress held! Golden treasure chest unlocked!"
                if voice_enabled
                else "",
                on_screen_text="LEVEL 100 · TREASURE UNLOCKED!",
                visual_prompt=(
                    "Golden Lego treasure chest bursting coins atop intact neon fort: "
                    f"{short_topic}"
                ),
                asset_preference=pref_payoff,
                foley_cue="coin_burst",
                motion_effect="zoom_out",
                badge_label="ACT 3 · WIN",
                badge_value="LVL 100",
            ),
        ]
    elif archetype == "glass_fruit_asmr":
        hook_q = f"Wait for the final slice: {short_topic}"
        ans = "7-COLOR CRYSTAL REFRACTION!"
        scenes = [
            StoryScenePlan(
                scene_index=0,
                act=1,
                role="hook",
                duration_s=d1,
                narration_text="",
                on_screen_text="PURE CRYSTAL FRUIT · SOUND ON",
                visual_prompt=(
                    f"Intact glowing crystal glass fruit on dark oak board: {short_topic}"
                ),
                asset_preference=pref_hook,
                foley_cue="ding",
                motion_effect="zoom_in",
                badge_label="ACT 1 · PURE",
                badge_value="100% GLASS",
            ),
            StoryScenePlan(
                scene_index=1,
                act=2,
                role="slice_1",
                duration_s=d2,
                narration_text="",
                on_screen_text="FIRST RAZOR CRYSTAL SLICE",
                visual_prompt=(
                    f"Steel chef blade slicing shimmering translucent glass fruit: {short_topic}"
                ),
                asset_preference=pref_mid,
                foley_cue="crystal_slice",
                motion_effect="pan_right",
                badge_label="ACT 2 · SLICE",
                badge_value="1 / 3",
            ),
            StoryScenePlan(
                scene_index=2,
                act=2,
                role="slice_2",
                duration_s=d3,
                narration_text="",
                on_screen_text="CRISP ICE CRUNCH TEXTURE",
                visual_prompt=(
                    f"Macro glowing crystalline interior facets sparkling cleanly: {short_topic}"
                ),
                asset_preference="ai_image",
                foley_cue="ice_crunch",
                motion_effect="zoom_in",
                badge_label="ACT 2 · CRUNCH",
                badge_value="2 / 3",
            ),
            StoryScenePlan(
                scene_index=3,
                act=3,
                role="payoff",
                duration_s=d4,
                narration_text="",
                on_screen_text="PRISM LIGHT BURST!",
                visual_prompt=(
                    "Final split crystal halves refracting rainbow caustics across dark oak: "
                    f"{short_topic}"
                ),
                asset_preference=pref_payoff,
                foley_cue="reveal_chime",
                motion_effect="zoom_out",
                badge_label="ACT 3 · PRISM",
                badge_value="COMPLETE",
            ),
        ]
    elif archetype == "cozy_cooking_asmr":
        hook_q = f"Midnight Kitchen ASMR: {short_topic}"
        ans = "SERVED HOT & GOLDEN!"
        scenes = [
            StoryScenePlan(
                scene_index=0,
                act=1,
                role="hook",
                duration_s=d1,
                narration_text="",
                on_screen_text="MIDNIGHT COZY KITCHEN · ASMR",
                visual_prompt=(
                    f"Fresh ingredients laid out under warm anime pendant lamp: {short_topic}"
                ),
                asset_preference=pref_hook,
                foley_cue="pop",
                motion_effect="zoom_in",
                badge_label="ACT 1 · PREP",
                badge_value="FRESH",
            ),
            StoryScenePlan(
                scene_index=1,
                act=2,
                role="chop",
                duration_s=d2,
                narration_text="",
                on_screen_text="RHYTHMIC KNIFE CHOPPING",
                visual_prompt=(
                    f"Crisp anime close-up of rhythmic knife slicing on warm wood: {short_topic}"
                ),
                asset_preference=pref_mid,
                foley_cue="knife_chop",
                motion_effect="pan_left",
                badge_label="ACT 2 · CHOP",
                badge_value="RHYTHM",
            ),
            StoryScenePlan(
                scene_index=2,
                act=2,
                role="sizzle",
                duration_s=d3,
                narration_text="",
                on_screen_text="GOLDEN SIZZLE & STEAM",
                visual_prompt=(
                    f"Warm glowing skillet sizzling with golden steam swirls: {short_topic}"
                ),
                asset_preference="ai_image",
                foley_cue="pan_sizzle",
                motion_effect="zoom_in",
                badge_label="ACT 2 · SEAR",
                badge_value="190°C",
            ),
            StoryScenePlan(
                scene_index=3,
                act=3,
                role="payoff",
                duration_s=d4,
                narration_text="",
                on_screen_text="PLATED & STEAMING HOT!",
                visual_prompt=(
                    f"Finished glossy dish plated with rising steam and warm bokeh: {short_topic}"
                ),
                asset_preference=pref_payoff,
                foley_cue="ding",
                motion_effect="zoom_out",
                badge_label="ACT 3 · SERVED",
                badge_value="READY",
            ),
        ]
    elif archetype == "fantasy_story":
        n_clips = max(3, min(12, round(float(duration_s) / 8.0)))
        clip_dur = round(float(duration_s) / float(n_clips), 1)
        hook_q = short_topic[:72]
        ans = "A NEW WORLD REBORN!"
        fantasy_beats = (
            (
                "hook",
                "In a forgotten realm locked under midnight ice, a solitary spark stirred.",
                (
                    f"Opening establishing cinematic shot: {short_topic}. "
                    "Slow push-in, vivid detail, no text."
                ),
                "whoosh",
            ),
            (
                "journey",
                "Stepping boldly across crumbling bridges, ancient mechanisms trembled awake.",
                (
                    "Continuing seamlessly with smooth tracking camera forward: protagonist "
                    f"crosses the perilous bridge as gears ignite, {short_topic}, no text."
                ),
                "riser",
            ),
            (
                "escalation",
                "The storm surged closer, daring the tiny guardian to push beyond every limit.",
                (
                    "Continuing seamlessly as the camera ascends toward the colossal tower core "
                    f"amidst swirling snow and sparks, {short_topic}, no text."
                ),
                "level_up",
            ),
            (
                "climax",
                "At the brink of the abyss, one final leap shattered the endless winter.",
                (
                    "Continuing seamlessly as a radiant golden shockwave erupts from the tower "
                    f"core at sunrise, {short_topic}, no text."
                ),
                "reveal_chime",
            ),
        )
        scenes = []
        for idx in range(n_clips):
            beat_idx = min(
                len(fantasy_beats) - 1, idx if idx < 2 else (3 if idx == n_clips - 1 else 2)
            )
            role, nar_txt, v_txt, f_cue = fantasy_beats[beat_idx]
            if idx == n_clips - 1:
                role, nar_txt, v_txt, f_cue = fantasy_beats[-1]
            act = 1 if idx == 0 else (3 if idx == n_clips - 1 else 2)
            scenes.append(
                StoryScenePlan(
                    scene_index=idx,
                    act=act,
                    role=role,
                    duration_s=clip_dur,
                    narration_text=nar_txt if voice_enabled else "",
                    on_screen_text="",
                    visual_prompt=v_txt,
                    asset_preference="flow_video" if use_flow_video else "ai_image",
                    foley_cue=f_cue,
                    motion_effect="zoom_in",
                )
            )
    else:
        # science_what_if, how_it_works, open_topic
        hook_q = short_topic if "?" in short_topic else f"Wait until you see: {short_topic}"
        ans = "SCIENCE CONFIRMED · FULL REACTION!"
        scenes = [
            StoryScenePlan(
                scene_index=0,
                act=1,
                role="hook",
                duration_s=d1,
                narration_text=hook_q if voice_enabled else "",
                on_screen_text=hook_q[:64],
                visual_prompt=f"Dramatic opening setup inside dark neon chamber: {short_topic}",
                asset_preference=pref_hook,
                foley_cue="whoosh",
                motion_effect="zoom_in",
                badge_label="ACT 1 · HOOK",
                badge_value="WHAT IF?",
            ),
            StoryScenePlan(
                scene_index=1,
                act=2,
                role="mechanism",
                duration_s=d2,
                narration_text="Inside the chamber, pressure and energy start climbing fast."
                if voice_enabled
                else "",
                on_screen_text="ENERGY & PRESSURE RISING",
                visual_prompt=(
                    f"Cross-section glowing apparatus showing inner physics: {short_topic}"
                ),
                asset_preference=pref_mid,
                foley_cue="lab_bubble",
                motion_effect="pan_right",
                badge_label="ACT 2 · LAB",
                badge_value="STEP 1",
            ),
            StoryScenePlan(
                scene_index=2,
                act=2,
                role="escalation",
                duration_s=d3,
                narration_text="Watch the critical threshold hit in three, two, one!"
                if voice_enabled
                else "",
                on_screen_text="CRITICAL THRESHOLD · 3 · 2 · 1",
                visual_prompt=f"Bright peak energy buildup with glowing shock arcs: {short_topic}",
                asset_preference="ai_image",
                foley_cue="riser",
                motion_effect="zoom_in",
                countdown_s=3,
                badge_label="ACT 2 · PEAK",
                badge_value="99%",
            ),
            StoryScenePlan(
                scene_index=3,
                act=3,
                role="payoff",
                duration_s=d4,
                narration_text="Boom — that explains the entire phenomenon in one shot!"
                if voice_enabled
                else "",
                on_screen_text="COMPLETE BREAKTHROUGH!",
                visual_prompt=f"Spectacular luminous Act 3 reaction payoff: {short_topic}",
                asset_preference=pref_payoff,
                foley_cue="reveal_chime",
                motion_effect="zoom_out",
                badge_label="ACT 3 · RESULT",
                badge_value="100%",
            ),
        ]

    title = short_topic[:88]
    social = _build_social_package(title, hook_q, archetype, lang)
    return CreativeBlueprint(
        title=title,
        topic=short_topic,
        archetype=archetype,
        language=lang,
        voice_enabled=voice_enabled,
        hook_question=hook_q,
        quiz_answer=ans,
        style_bible=bible,
        scenes=scenes,
        social_package=social,
    )


def _normalize_blueprint(
    bp: CreativeBlueprint,
    topic: str,
    archetype: str,
    language: str,
    duration_s: int,
    voice_enabled: bool,
    use_flow_video: bool,
) -> CreativeBlueprint:
    lang = _norm_lang(language)
    bp.language = lang
    bp.archetype = archetype
    bp.topic = topic
    bp.voice_enabled = voice_enabled

    if not bp.scenes or len(bp.scenes) < 3:
        return _fallback_blueprint(
            topic, archetype, lang, duration_s, voice_enabled, use_flow_video
        )

    # Trim/keep up to 12 scenes and normalize durations to sum cleanly to duration_s
    scenes = bp.scenes[:12]
    raw_sum = sum(max(1.5, float(sc.duration_s)) for sc in scenes)
    scale = float(duration_s) / max(1.0, raw_sum)

    style_suffix = (
        f"Style: {bp.style_bible.visual_style}. "
        f"Lighting: {bp.style_bible.lighting}. "
        f"Subject lock: {bp.style_bible.character_or_subject_lock}."
    )

    fixed_scenes: list[StoryScenePlan] = []
    running = 0.0
    for idx, sc in enumerate(scenes):
        if idx < len(scenes) - 1:
            dur = round(max(1.5, float(sc.duration_s) * scale), 1)
            running += dur
        else:
            dur = round(max(2.0, float(duration_s) - running), 1)

        act = 1 if idx == 0 else (3 if idx == len(scenes) - 1 else 2)
        pref = sc.asset_preference if sc.asset_preference in _VALID_ASSET_PREFS else "ai_image"
        if archetype == "fantasy_story" and use_flow_video:
            pref = "flow_video"
        elif not use_flow_video and pref == "flow_video":
            pref = "ai_image"
        foley = sc.foley_cue if sc.foley_cue in _VALID_FOLEY_CUES else "pop"
        motion = sc.motion_effect if sc.motion_effect in _VALID_MOTIONS else "zoom_in"
        v_prompt = sc.visual_prompt.strip()
        if bp.style_bible.visual_style[:16].lower() not in v_prompt.lower():
            v_prompt = f"{v_prompt}. {style_suffix}"

        fixed_scenes.append(
            StoryScenePlan(
                scene_index=idx,
                act=act,
                role=sc.role or ("hook" if act == 1 else ("payoff" if act == 3 else "rising")),
                duration_s=dur,
                narration_text=sc.narration_text if voice_enabled else "",
                on_screen_text=sc.on_screen_text,
                visual_prompt=v_prompt,
                asset_preference=pref,
                foley_cue=foley,
                motion_effect=motion,
                countdown_s=max(0, min(5, int(sc.countdown_s))),
                badge_label=sc.badge_label or f"ACT {act}",
                badge_value=sc.badge_value,
            )
        )

    bp.scenes = fixed_scenes
    if not bp.social_package:
        bp.social_package = _build_social_package(bp.title, bp.hook_question, archetype, lang)
    return bp


def generate_creative_blueprint(
    topic: str = "",
    archetype: str = "auto",
    language: str = "en",
    duration_s: int = 35,
    voice_enabled: bool | None = None,
    use_flow_video: bool = True,
    seed: int | None = None,
) -> CreativeBlueprint:
    """Generate a 3-Act StyleBible creative blueprint for any open topic or archetype."""
    rng = random.Random(seed)
    lang = _norm_lang(language)
    clean_topic = (topic or "").strip()
    resolved_arch = _infer_archetype(clean_topic, archetype, rng)

    if not clean_topic:
        matching = [t for t, a in _OPEN_CATALOG if a == resolved_arch]
        clean_topic = rng.choice(matching) if matching else rng.choice(_OPEN_CATALOG)[0]

    resolved_voice = (
        bool(voice_enabled)
        if voice_enabled is not None
        else resolved_arch not in ("glass_fruit_asmr", "cozy_cooking_asmr")
    )

    if gemini.collect_api_keys():
        prompt = (
            f"You are OrbitReel Creative Research Brain v2.\n"
            f"Create a 4-scene 3-Act vertical 9:16 YouTube Short blueprint ({duration_s}s total).\n"
            f"Topic: {clean_topic}\n"
            f"Archetype: {resolved_arch}\n"
            f"Language: {lang} (write title, hook_question, narration, on_screen in {lang})\n"
            f"Voiceover enabled: {resolved_voice}\n"
            f"Allowed foley_cue values: {', '.join(_VALID_FOLEY_CUES)}\n"
            f"Allowed asset_preference values: flow_video, flow_image, ai_image "
            f"(use flow_video only if {use_flow_video}).\n"
            f"Include a consistent StyleBible and inject its style into every visual_prompt.\n"
            f"If archetype is quick_quiz, set countdown_s=3 on scene 2 and reveal quiz_answer."
        )
        try:
            raw_bp = gemini.generate_structured(prompt, CreativeBlueprint, timeout_s=18.0)
            return _normalize_blueprint(
                raw_bp,
                clean_topic,
                resolved_arch,
                lang,
                duration_s,
                resolved_voice,
                use_flow_video,
            )
        except Exception as exc:
            logger.info("Gemini creative blueprint fallback (%s): %s", resolved_arch, exc)

    fb = _fallback_blueprint(
        clean_topic, resolved_arch, lang, duration_s, resolved_voice, use_flow_video
    )
    return _normalize_blueprint(
        fb, clean_topic, resolved_arch, lang, duration_s, resolved_voice, use_flow_video
    )
