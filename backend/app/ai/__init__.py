"""AI Brain module: Gemini Interactions client, Vision analyzer, scriptwriter, editorial gate."""

from app.ai.analyzer import analyze_product, fetch_url_metadata
from app.ai.base import (
    ProductAnalysis,
    SceneBadge,
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
)
from app.ai.editorial import (
    HARD_BLOCK_PATTERNS,
    AutoGateVerdict,
    ScriptComplianceVerdict,
    TopicEditorialVerdict,
    audit_script_compliance,
    evaluate_smart_auto_gate,
    evaluate_topic_editorial,
    find_hard_block_matches,
    is_hard_blocked,
)
from app.ai.gemini import (
    GeminiError,
    build_interaction_input,
    collect_api_keys,
    collect_models,
    encode_image_for_gemini,
    generate_structured,
)
from app.ai.research import (
    OPEN_ARCHETYPES,
    CreativeBlueprint,
    StoryScenePlan,
    StyleBible,
    generate_creative_blueprint,
)
from app.ai.scripter import (
    HEALING_THEMES,
    generate_comment_reply,
    generate_localized_storyboard,
    generate_longform_storyboard,
    generate_product_storyboard,
    generate_random_healing_storyboard,
    generate_trend_storyboard,
)
from app.ai.vision_critic import VisionVerdict, evaluate_visual_asset

__all__ = [
    "HARD_BLOCK_PATTERNS",
    "HEALING_THEMES",
    "OPEN_ARCHETYPES",
    "AutoGateVerdict",
    "CreativeBlueprint",
    "GeminiError",
    "ProductAnalysis",
    "SceneBadge",
    "SceneDraft",
    "ScriptComplianceVerdict",
    "SocialPackage",
    "SocialPlatformMeta",
    "StoryScenePlan",
    "StoryboardResult",
    "StyleBible",
    "TopicEditorialVerdict",
    "VisionVerdict",
    "analyze_product",
    "audit_script_compliance",
    "build_interaction_input",
    "collect_api_keys",
    "collect_models",
    "encode_image_for_gemini",
    "evaluate_smart_auto_gate",
    "evaluate_topic_editorial",
    "evaluate_visual_asset",
    "fetch_url_metadata",
    "find_hard_block_matches",
    "generate_comment_reply",
    "generate_creative_blueprint",
    "generate_localized_storyboard",
    "generate_longform_storyboard",
    "generate_product_storyboard",
    "generate_random_healing_storyboard",
    "generate_structured",
    "generate_trend_storyboard",
    "is_hard_blocked",
]
