"""AI scriptwriter for product-affiliate videos and zero-input healing nature reels."""

from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from app.ai.base import (
    ProductAnalysis,
    SceneBadge,
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
)
from app.ai.gemini import GeminiError, generate_structured

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class HealingTheme:
    id: str
    vi_name: str
    en_name: str
    stock_queries: tuple[str, ...]
    vi_lines: tuple[str, ...]
    en_lines: tuple[str, ...]
    vi_title: str
    en_title: str


HEALING_THEMES: tuple[HealingTheme, ...] = (
    HealingTheme(
        id="suoi_chay_rung_xanh",
        vi_name="Suối chảy rừng xanh",
        en_name="Forest stream in green woods",
        stock_queries=(
            "forest stream water",
            "mountain river nature",
            "sunlight green forest",
            "clear creek rocks moss",
        ),
        vi_lines=(
            "Giữa rừng sâu, nước vẫn lặng lẽ tìm đường qua đá.",
            "Không vội vã, không ồn ào, chỉ có tiếng suối trôi.",
            "Hít một hơi thật sâu, để lòng mình nhẹ như tán lá.",
            "Mọi mỏi mệt rồi cũng tan theo dòng nước mát.",
        ),
        en_lines=(
            "Deep in the woods, water finds its quiet path over stone.",
            "No rush, no noise—only the steady pulse of the stream.",
            "Breathe in the cool green air and let your shoulders drop.",
            "Everything heavy can drift away with the current.",
        ),
        vi_title="Lắng nghe tiếng suối giữa rừng xanh",
        en_title="Quiet forest stream meditation",
    ),
    HealingTheme(
        id="mua_dem_ben_hien",
        vi_name="Mưa đêm bên hiên",
        en_name="Night rain by the porch",
        stock_queries=(
            "rain drops window night",
            "rainy forest leaves",
            "rain puddles calm",
            "cozy rain night ambience",
        ),
        vi_lines=(
            "Mưa rơi ngoài hiên, chậm rãi như đang gột rửa cả ngày dài.",
            "Ngoài kia phố đã ngủ, chỉ còn nhịp mưa dịu êm.",
            "Không cần phải trả lời ai lúc này, cứ ngồi yên thôi.",
            "Đêm nay cho phép mình được nghỉ ngơi trọn vẹn.",
        ),
        en_lines=(
            "Rain taps against the eaves, rinsing away a long day.",
            "The streets are asleep; only soft droplets keep time.",
            "Nothing demands your answer right now—just sit still.",
            "Let tonight be gentle enough to rest completely.",
        ),
        vi_title="Ngồi nghe mưa đêm bên hiên vắng",
        en_title="Gentle night rain by the porch",
    ),
    HealingTheme(
        id="binh_minh_suong_nui",
        vi_name="Bình minh sương núi",
        en_name="Misty mountain sunrise",
        stock_queries=(
            "misty mountain sunrise",
            "morning fog valley",
            "golden light mountain peak",
            "clouds drifting hills",
        ),
        vi_lines=(
            "Sương sớm còn vương trên sườn núi, trời vừa hửng sáng.",
            "Ánh nắng đầu tiên chạm nhẹ, không chói gắt mà thật ấm.",
            "Một ngày mới bắt đầu từ khoảnh khắc tĩnh lặng này.",
            "Chậm lại một nhịp, bạn sẽ thấy bình yên ở ngay đây.",
        ),
        en_lines=(
            "Morning mist lingers along the ridge as the sky softens.",
            "First light arrives quietly—warm, unhurried, and clear.",
            "A new day begins inside this single calm breath.",
            "Slow down one beat and notice how steady the dawn feels.",
        ),
        vi_title="Đón bình minh qua lớp sương núi",
        en_title="Misty mountain dawn",
    ),
    HealingTheme(
        id="hoang_hon_bien_lang",
        vi_name="Hoàng hôn biển lặng",
        en_name="Calm ocean sunset",
        stock_queries=(
            "calm ocean sunset",
            "golden waves beach",
            "sunset horizon sea",
            "peaceful twilight shore",
        ),
        vi_lines=(
            "Mặt biển chiều nay phẳng lặng như đang giữ hộ nỗi niềm.",
            "Ánh chiều buông xuống chân trời, nhuộm vàng từng con sóng nhỏ.",
            "Có những chuyện không cần cố hiểu, chỉ cần buông nhẹ.",
            "Ngày khép lại êm đềm như tiếng sóng vỗ bờ xa.",
        ),
        en_lines=(
            "This evening's sea rests calm, holding space for quiet thoughts.",
            "Amber light melts across the horizon and every small ripple.",
            "Some things do not need solving—only gentle release.",
            "The day closes softly with distant waves along the shore.",
        ),
        vi_title="Chiều hoàng hôn bên mặt biển lặng",
        en_title="Peaceful ocean sunset",
    ),
    HealingTheme(
        id="rung_thong_gio_nhe",
        vi_name="Rừng thông gió nhẹ",
        en_name="Pine forest gentle breeze",
        stock_queries=(
            "pine forest wind",
            "sunbeams tall pine trees",
            "peaceful woodland path",
            "misty pine canopy",
        ),
        vi_lines=(
            "Gió luồn qua rừng thông, mang theo mùi nhựa cây thanh mát.",
            "Những tán cây cao vẫn đứng yên qua bao mùa nắng gió.",
            "Lòng người cũng cần một khoảng rừng như thế để thở.",
            "Bước chậm thôi, con đường phía trước vẫn đang đợi bạn.",
        ),
        en_lines=(
            "A cool breeze threads through tall pines with crisp forest scent.",
            "Ancient trunks stand unshaken through shifting seasons.",
            "Every mind deserves a quiet woodland clearing to breathe.",
            "Walk unhurried; the path ahead is patient.",
        ),
        vi_title="Đi dạo dưới rừng thông gió nhẹ",
        en_title="Breeze through quiet pines",
    ),
    HealingTheme(
        id="ho_nuoc_tinh_lang",
        vi_name="Hồ nước tĩnh lặng",
        en_name="Still mirror lake",
        stock_queries=(
            "calm lake reflection",
            "still water mountains",
            "morning mist lake",
            "ripples peaceful water",
        ),
        vi_lines=(
            "Mặt hồ không gợn sóng, soi rõ cả bầu trời đang trôi.",
            "Khi tâm trí bớt xao động, mọi thứ tự khắc trở nên sáng tỏ.",
            "Một gợn nước nhỏ rồi cũng lặng xuống sau vài giây.",
            "Giữ cho lòng mình một mặt hồ yên ả giữa ngày bận rộn.",
        ),
        en_lines=(
            "The lake lies glassy, mirroring every drifting cloud above.",
            "When the mind settles, clarity returns on its own.",
            "Even a sudden ripple fades back to stillness in seconds.",
            "Keep a quiet lake inside yourself amidst busy hours.",
        ),
        vi_title="Khoảnh khắc soi mình bên hồ tĩnh lặng",
        en_title="Still water reflection",
    ),
    HealingTheme(
        id="chieu_thu_la_roi",
        vi_name="Chiều thu lá rơi",
        en_name="Autumn afternoon falling leaves",
        stock_queries=(
            "autumn leaves falling forest",
            "golden autumn trees",
            "quiet park autumn sunlight",
            "amber foliage breeze",
        ),
        vi_lines=(
            "Chiều thu nghiêng nắng, từng chiếc lá vàng khẽ lìa cành.",
            "Thiên nhiên dạy ta cách buông bỏ mà vẫn đẹp đến lạ.",
            "Không điều gì kết thúc vội vàng, tất cả đều có mùa riêng.",
            "Cảm ơn bản thân vì đã đi qua chặng đường vừa rồi.",
        ),
        en_lines=(
            "Low autumn sun warms golden leaves drifting to the earth.",
            "Nature shows how letting go can still be deeply graceful.",
            "Nothing ends prematurely; every season arrives in its time.",
            "Thank yourself quietly for how far you have walked.",
        ),
        vi_title="Chiều thu nghe lá khẽ rơi",
        en_title="Golden autumn afternoon",
    ),
    HealingTheme(
        id="tra_sang_an_yen",
        vi_name="Trà sáng an yên",
        en_name="Peaceful morning tea",
        stock_queries=(
            "hot tea steam morning",
            "pouring herbal tea sunlight",
            "calm morning window garden",
            "warm cup nature view",
        ),
        vi_lines=(
            "Làn khói trà mỏng bay lên trong nắng sớm bên khung cửa.",
            "Chưa cần mở tin nhắn vội, hãy thưởng thức trọn vẹn ngụm đầu.",
            "Hương ấm lan nhẹ, nhắc mình sống chậm lại trong hiện tại.",
            "Một buổi sáng bình dị đôi khi là món quà đủ đầy nhất.",
        ),
        en_lines=(
            "Thin steam rises from a warm cup beside the morning window.",
            "Before checking messages, savor the stillness of the first sip.",
            "Gentle warmth brings your attention back to this exact moment.",
            "A simple unhurried morning is often the richest gift.",
        ),
        vi_title="Tách trà sáng và khoảng lặng an yên",
        en_title="Morning tea stillness",
    ),
    HealingTheme(
        id="anh_nang_qua_tan_la",
        vi_name="Ánh nắng qua tán lá",
        en_name="Sunlight through forest leaves",
        stock_queries=(
            "sunlight through green leaves",
            "forest canopy sunrays",
            "nature bokeh light trees",
            "dappled sunlight woodland",
        ),
        vi_lines=(
            "Tia nắng xuyên qua kẽ lá, vẽ những vệt sáng dịu lên mặt đất.",
            "Ngay cả trong khu rừng rậm, ánh sáng vẫn tìm được lối vào.",
            "Hôm nay có thể chưa hoàn hảo, nhưng vẫn có những điều nhỏ bé đẹp đẽ.",
            "Ngước nhìn lên một chút, bạn sẽ thấy trời xanh vẫn ở đó.",
        ),
        en_lines=(
            "Soft rays slip through green canopy leaves onto the forest floor.",
            "Even inside dense woods, light always discovers a way through.",
            "Today does not have to be perfect to hold quiet beauty.",
            "Look up for a moment; open sky is still waiting above.",
        ),
        vi_title="Những vệt nắng khẽ qua tán lá xanh",
        en_title="Sunbeams through green leaves",
    ),
    HealingTheme(
        id="bau_troi_sao_dem",
        vi_name="Bầu trời sao đêm",
        en_name="Starry night sky",
        stock_queries=(
            "starry night sky mountains",
            "milky way calm night",
            "night sky timelapse nature",
            "quiet silhouette stars",
        ),
        vi_lines=(
            "Ngước nhìn bầu trời đầy sao, mọi lo âu bỗng hóa nhỏ bé.",
            "Ánh sáng từ hàng triệu năm trước vẫn lặng lẽ tỏa xuống đêm nay.",
            "Bạn không cần phải gồng mình gánh hết mọi thứ một mình.",
            "Ngủ ngon nhé, vũ trụ vẫn đang xoay vần thật dịu dàng.",
        ),
        en_lines=(
            "Under a sky full of stars, heavy worries quietly shrink.",
            "Distant starlight travels patiently just to reach tonight.",
            "You do not have to carry every weight all at once.",
            "Rest easy—the night sky watches calmly over you.",
        ),
        vi_title="Ngước nhìn bầu trời sao đêm tĩnh mịch",
        en_title="Under the starry night sky",
    ),
    HealingTheme(
        id="thac_nuoc_dai_ngan",
        vi_name="Thác nước đại ngàn",
        en_name="Deep jungle waterfall",
        stock_queries=(
            "waterfall green forest",
            "tropical cascade mist",
            "flowing waterfall rocks",
            "lush jungle stream",
        ),
        vi_lines=(
            "Dòng thác đổ xuống giữa đại ngàn, tung bọt trắng xóa mát lành.",
            "Hơi nước lan tỏa làm dịu đi mọi bức bối của phố thị.",
            "Mạnh mẽ mà vẫn mềm mại, đó là cách nước đi qua đời.",
            "Hít thở cùng thiên nhiên, tiếp thêm năng lượng thuần khiết.",
        ),
        en_lines=(
            "White water cascades down mossy cliffs inside deep green forest.",
            "Cool mist drifts upward, washing away city fatigue.",
            "Powerful yet yielding—that is how water moves through rock.",
            "Breathe in pure mountain energy and feel restored.",
        ),
        vi_title="Hơi thở mát lành từ thác nước đại ngàn",
        en_title="Jungle waterfall breath",
    ),
    HealingTheme(
        id="dong_co_xanh_ri",
        vi_name="Đồng cỏ xanh rì",
        en_name="Lush green meadow breeze",
        stock_queries=(
            "green meadow wind grass",
            "rolling green hills clouds",
            "wildflowers meadow sunlight",
            "open field calm nature",
        ),
        vi_lines=(
            "Gió lướt trên đồng cỏ xanh rì, tạo thành những con sóng mềm.",
            "Khoảng trời rộng mở trước mắt khiến lồng ngực bỗng thênh thang.",
            "Không có lịch trình nào đuổi theo bạn ở nơi này.",
            "Chỉ có cỏ, mây trắng và một trái tim đang được chữa lành.",
        ),
        en_lines=(
            "Wind brushes across lush meadow grass in soft green waves.",
            "Wide open horizon gives your chest room to expand.",
            "No deadlines chase you across this quiet hillside.",
            "Only grass, drifting clouds, and an unhurried heart.",
        ),
        vi_title="Gió lướt qua đồng cỏ xanh thênh thang",
        en_title="Open green meadow breeze",
    ),
    HealingTheme(
        id="con_duong_nui_mu_suong",
        vi_name="Con đường núi mù sương",
        en_name="Misty mountain trail",
        stock_queries=(
            "misty mountain road",
            "foggy forest trail",
            "mountain valley clouds",
            "quiet highland morning",
        ),
        vi_lines=(
            "Con đường nhỏ uốn quanh sườn núi chìm trong làn sương mỏng.",
            "Dù chưa thấy hết đoạn xa phía trước, từng bước vẫn vững vàng.",
            "Sương rồi sẽ tan khi nắng lên ngang đỉnh đồi.",
            "Cứ đi chậm rãi, bình yên nằm ngay trên từng bước chân.",
        ),
        en_lines=(
            "A quiet mountain path winds gently through morning fog.",
            "Even when the far bend is hidden, each step stays steady.",
            "Mist always clears once sunlight crests the ridge.",
            "Keep walking softly; peace lives inside the pace itself.",
        ),
        vi_title="Bước chậm trên con đường núi mù sương",
        en_title="Misty highland trail",
    ),
    HealingTheme(
        id="song_vo_bo_cat",
        vi_name="Sóng vỗ bờ cát",
        en_name="Gentle waves on sand",
        stock_queries=(
            "ocean waves sandy beach",
            "calm turquoise water shore",
            "beach foam gentle tide",
            "morning sea breeze",
        ),
        vi_lines=(
            "Con sóng tiến vào bờ cát trắng rồi nhẹ nhàng rút ra xa.",
            "Nhịp thở của biển đều đặn như một bản nhạc không lời.",
            "Hãy để tiếng sóng cuốn trôi những suy nghĩ rối bời.",
            "Chỉ cần hiện diện ở đây, lắng nghe và thả lỏng.",
        ),
        en_lines=(
            "Soft tide glides across pale sand and retreats without hurry.",
            "The ocean breathes in steady rhythm, like wordless music.",
            "Let each wave carry away tangled thoughts.",
            "Simply stay present here, listen, and soften.",
        ),
        vi_title="Nhịp sóng hiền hòa trên bờ cát mịn",
        en_title="Soft waves along the shore",
    ),
    HealingTheme(
        id="dem_lua_trai_am",
        vi_name="Đêm lửa trại ấm",
        en_name="Warm campfire night",
        stock_queries=(
            "campfire sparks night forest",
            "cozy bonfire wood glow",
            "night woods warm fire",
            "glowing embers calm",
        ),
        vi_lines=(
            "Ánh lửa bập bùng giữa đêm rừng se lạnh, sưởi ấm đôi bàn tay.",
            "Những tàn lửa nhỏ bay lên rồi tan vào màn đêm tĩnh mịch.",
            "Không cần nói quá nhiều, chỉ cần ngồi cạnh hơi ấm này.",
            "Mọi giông bão ngoài kia dừng lại sau vòng sáng bình yên.",
        ),
        en_lines=(
            "Warm flames flicker softly against the cool forest night.",
            "Tiny embers drift upward and dissolve into quiet dark.",
            "No need for many words—just sit close to the warmth.",
            "Outside storms pause at the edge of this gentle glow.",
        ),
        vi_title="Ngồi bên ánh lửa ấm giữa đêm rừng",
        en_title="Warm campfire stillness",
    ),
    HealingTheme(
        id="vuon_tre_sau_mua",
        vi_name="Vườn tre sau mưa",
        en_name="Bamboo grove after rain",
        stock_queries=(
            "bamboo forest rain",
            "green bamboo leaves water",
            "peaceful bamboo path",
            "morning dew bamboo",
        ),
        vi_lines=(
            "Sau cơn mưa, từng giọt nước long lanh còn đọng trên lá tre xanh.",
            "Thân tre mảnh mai nhưng dẻo dai trước mọi cơn gió.",
            "Không khí trong lành như vừa được thiên nhiên gột sạch.",
            "Tĩnh lặng một chút để cảm nhận sức sống dịu dàng quanh mình.",
        ),
        en_lines=(
            "After rain, clear droplets glisten along slender bamboo leaves.",
            "Bamboo bends gracefully with the wind without ever breaking.",
            "Fresh air feels newly washed by the passing shower.",
            "Pause to notice the quiet resilience around you.",
        ),
        vi_title="Hơi thở xanh mát của vườn tre sau mưa",
        en_title="Bamboo grove after rain",
    ),
    HealingTheme(
        id="may_troi_dinh_deo",
        vi_name="Mây trôi đỉnh đèo",
        en_name="Clouds drifting over mountain pass",
        stock_queries=(
            "clouds drifting mountain peak",
            "sea of clouds sunrise",
            "aerial misty mountains",
            "highland sky clouds",
        ),
        vi_lines=(
            "Biển mây bồng bềnh trôi ngang đỉnh đèo lúc trời còn sớm.",
            "Đứng từ trên cao nhìn xuống, lòng bỗng thấy nhẹ bẫng.",
            "Mây đến rồi mây đi, bầu trời vẫn luôn rộng lớn như thế.",
            "Cảm xúc nào cũng chỉ là khách ghé qua tâm trí bạn mà thôi.",
        ),
        en_lines=(
            "A sea of clouds drifts calmly across the high mountain pass.",
            "Looking out from above, the heart feels suddenly weightless.",
            "Clouds gather and pass, while the vast sky remains steady.",
            "Every fleeting emotion is only a passing visitor.",
        ),
        vi_title="Ngắm biển mây trôi ngang đỉnh đèo",
        en_title="Sea of clouds at dawn",
    ),
    HealingTheme(
        id="hoa_dai_suon_doi",
        vi_name="Hoa dại sườn đồi",
        en_name="Wildflowers on sunlit hill",
        stock_queries=(
            "wildflowers hillside breeze",
            "macro flowers morning light",
            "meadow blossoms nature",
            "soft sunlight wildflowers",
        ),
        vi_lines=(
            "Những khóm hoa dại nhỏ bé vẫn nở rộ lặng lẽ bên sườn đồi.",
            "Không cần ai nhắc nhớ, hoa vẫn đón nắng và tỏa hương nhẹ.",
            "Bạn cũng đang lớn lên theo nhịp riêng đẹp đẽ của mình.",
            "Hãy dịu dàng với bản thân thêm một chút vào hôm nay.",
        ),
        en_lines=(
            "Small wildflowers bloom quietly along the sunlit hillside.",
            "Without applause, they still open to warmth and gentle wind.",
            "You are growing at your own rightful, unhurried pace too.",
            "Offer yourself a little extra kindness today.",
        ),
        vi_title="Vẻ đẹp bình yên của hoa dại sườn đồi",
        en_title="Wildflowers in soft sunlight",
    ),
)


def _normalize_brief(brief: dict[str, Any] | str | None) -> dict[str, Any]:
    if brief is None:
        return {}
    if isinstance(brief, str):
        text = brief.strip()
        return {"notes": text} if text else {}
    return dict(brief)


def _default_social_package(
    title: str,
    summary: str,
    hashtags: list[str],
    cta: str,
    thumbnail_text: str,
) -> SocialPackage:
    tags = [h if h.startswith("#") else f"#{h}" for h in hashtags][:6]
    tag_line = " ".join(tags)
    return SocialPackage(
        tiktok=SocialPlatformMeta(
            title=title[:80],
            caption=f"{summary}\n\n{cta} {tag_line}".strip(),
            hashtags=tags,
            cta=cta,
            thumbnail_text=thumbnail_text,
        ),
        youtube=SocialPlatformMeta(
            title=title[:95],
            caption=f"{title}\n\n{summary}\n\n{cta}\n{tag_line}".strip(),
            hashtags=tags,
            cta=cta,
            thumbnail_text=thumbnail_text,
        ),
        facebook=SocialPlatformMeta(
            title=title[:90],
            caption=f"{summary}\n\n👉 {cta}\n{tag_line}".strip(),
            hashtags=tags,
            cta=cta,
            thumbnail_text=thumbnail_text,
        ),
        instagram=SocialPlatformMeta(
            title=title[:80],
            caption=f"{summary}\n.\n{cta}\n.\n{tag_line}".strip(),
            hashtags=tags,
            cta=cta,
            thumbnail_text=thumbnail_text,
        ),
        x=SocialPlatformMeta(
            title=title[:70],
            caption=f"{summary[:180]} {cta} {' '.join(tags[:3])}".strip()[:275],
            hashtags=tags[:3],
            cta=cta,
            thumbnail_text=thumbnail_text,
        ),
    )


def _scale_scene_durations(
    scenes: list[SceneDraft],
    target_duration_s: float,
    max_scene_s: float = 12.0,
) -> None:
    if not scenes or target_duration_s <= 0:
        return
    current_total = sum(s.duration_s for s in scenes)
    if current_total <= 0:
        per_scene = round(target_duration_s / len(scenes), 1)
        for s in scenes:
            s.duration_s = max(3.0, min(max_scene_s, per_scene))
        return
    if abs(current_total - target_duration_s) <= 4.0:
        return
    ratio = target_duration_s / current_total
    for s in scenes:
        s.duration_s = round(max(3.0, min(max_scene_s, s.duration_s * ratio)), 1)


def _offline_product_storyboard(
    analysis: ProductAnalysis,
    brief_dict: dict[str, Any],
    language: str,
    target_duration_s: float,
    num_input_images: int,
) -> StoryboardResult:
    product = analysis.product_name or "Sản phẩm nổi bật"
    price = str(brief_dict.get("price") or "").strip()
    sp1 = (
        analysis.selling_points[0]
        if analysis.selling_points
        else "Thiết kế gọn đẹp, dễ dùng mỗi ngày"
    )
    sp2 = (
        analysis.selling_points[1]
        if len(analysis.selling_points) > 1
        else "Hoàn thiện chắc chắn, bền bỉ"
    )
    pain = analysis.pain_points[0] if analysis.pain_points else "Đồ dùng cũ cồng kềnh, kém tiện lợi"
    hook = (
        analysis.hook_angles[0]
        if analysis.hook_angles
        else f"Khoan lướt qua nếu bạn đang tìm {product}"
    )

    def idx(i: int) -> int | None:
        return (i % num_input_images) if num_input_images > 0 else None

    if language.lower().startswith("en"):
        title = f"{product} - Honest Close-Up Review"
        scenes = [
            SceneDraft(
                role="hook",
                narration_text=hook,
                on_screen_text=f"Why {product} stands out",
                visual_type="product_image" if num_input_images > 0 else "stock_video",
                visual_query="modern lifestyle product desk",
                visual_prompt=f"Close-up cinematic shot of {product} in warm natural lighting",
                preferred_input_index=idx(0),
                motion_effect="zoom_in",
                transition_in="none",
                sfx_cue="riser",
                duration_s=5.0,
                overlay_badge=SceneBadge(label="Hot Pick", value="Must See", position="top_right"),
            ),
            SceneDraft(
                role="problem",
                narration_text=f"Tired of {pain.lower()}? Here is a cleaner everyday solution.",
                on_screen_text="Fix the daily hassle",
                visual_type="stock_video",
                visual_query="person frustrated cluttered desk",
                visual_prompt="Minimalist relatable daily routine scene, soft daylight",
                preferred_input_index=None,
                motion_effect="pan_left",
                transition_in="fade",
                sfx_cue="whoosh",
                duration_s=5.5,
                overlay_badge=None,
            ),
            SceneDraft(
                role="product_reveal",
                narration_text=f"Meet {product}. {analysis.product_summary}",
                on_screen_text=product[:36],
                visual_type="product_image" if num_input_images > 0 else "ai_image",
                visual_query="product studio showcase clean",
                visual_prompt=f"Studio hero shot of {product}, crisp details",
                preferred_input_index=idx(1),
                motion_effect="ken_burns",
                transition_in="wipeleft",
                sfx_cue="ding",
                duration_s=6.0,
                overlay_badge=SceneBadge(
                    label="Price" if price else "Design",
                    value=price or "Compact",
                    position="top_right",
                ),
            ),
            SceneDraft(
                role="benefit",
                narration_text=f"First highlight: {sp1}. Second: {sp2}.",
                on_screen_text=sp1[:40],
                visual_type="product_image" if num_input_images > 0 else "stock_image",
                visual_query="clean aesthetic lifestyle hands",
                visual_prompt=f"Detailed close-up showing {sp1} of {product}",
                preferred_input_index=idx(2),
                motion_effect="zoom_out",
                transition_in="slideleft",
                sfx_cue="pop",
                duration_s=6.5,
                overlay_badge=SceneBadge(
                    label="Benefit", value="Daily Ready", position="bottom_left"
                ),
            ),
            SceneDraft(
                role="proof",
                narration_text=(
                    "Seeing it up close makes the build quality and convenience obvious."
                ),
                on_screen_text="Real detail check",
                visual_type="stock_video",
                visual_query="happy customer unboxing product",
                visual_prompt="Authentic hands-on product inspection in natural light",
                preferred_input_index=None,
                motion_effect="pan_right",
                transition_in="dissolve",
                sfx_cue="pop",
                duration_s=5.5,
                overlay_badge=None,
            ),
            SceneDraft(
                role="cta",
                narration_text=f"Check the pinned link to grab {product} while stock lasts.",
                on_screen_text="Tap link below",
                visual_type="product_image" if num_input_images > 0 else "stock_image",
                visual_query="minimalist product flatlay",
                visual_prompt=f"Clean flatlay of {product} ready to order",
                preferred_input_index=idx(0),
                motion_effect="zoom_in",
                transition_in="fade",
                sfx_cue="ding",
                duration_s=5.5,
                overlay_badge=SceneBadge(
                    label="Order",
                    value=price or "Link Bio",
                    position="top_left",
                ),
            ),
        ]
        _scale_scene_durations(scenes, target_duration_s)
        social = _default_social_package(
            title=title,
            summary=f"Quick real-world look at {product}: {sp1}.",
            hashtags=["review", "musthave", "dailyessentials", "tiktokmademebuyit", "shorts"],
            cta="Check the link in bio/comments to see current offers.",
            thumbnail_text=f"{product[:18]} Worth It?",
        )
        return StoryboardResult(
            title=title,
            theme=f"Product showcase: {product}",
            music_mood="upbeat",
            scenes=scenes,
            social_package=social,
        )

    title = f"Review nhanh {product} - Nhỏ gọn mà đáng tiền"
    scenes = [
        SceneDraft(
            role="hook",
            narration_text=hook,
            on_screen_text=f"{product[:28]} có đáng mua?",
            visual_type="product_image" if num_input_images > 0 else "stock_video",
            visual_query="aesthetic lifestyle product desk",
            visual_prompt=f"Cận cảnh {product} trong ánh sáng tự nhiên ấm áp",
            preferred_input_index=idx(0),
            motion_effect="zoom_in",
            transition_in="none",
            sfx_cue="riser",
            duration_s=5.0,
            overlay_badge=SceneBadge(label="Đáng chú ý", value="Review thật", position="top_right"),
        ),
        SceneDraft(
            role="problem",
            narration_text=f"Nếu bạn từng khó chịu vì {pain.lower()}, thì đây là lựa chọn rất gọn.",
            on_screen_text="Gọn nhẹ cho mỗi ngày",
            visual_type="stock_video",
            visual_query="minimalist home desk routine",
            visual_prompt="Không gian sinh hoạt hằng ngày gọn gàng, ánh sáng tự nhiên",
            preferred_input_index=None,
            motion_effect="pan_left",
            transition_in="fade",
            sfx_cue="whoosh",
            duration_s=5.5,
            overlay_badge=None,
        ),
        SceneDraft(
            role="product_reveal",
            narration_text=f"Đây là {product}. {analysis.product_summary}",
            on_screen_text=product[:36],
            visual_type="product_image" if num_input_images > 0 else "ai_image",
            visual_query="clean studio product display",
            visual_prompt=f"Ảnh cận cảnh sắc nét sản phẩm {product}",
            preferred_input_index=idx(1),
            motion_effect="ken_burns",
            transition_in="wipeleft",
            sfx_cue="ding",
            duration_s=6.0,
            overlay_badge=SceneBadge(
                label="Giá tham khảo" if price else "Thiết kế",
                value=price or "Tinh gọn",
                position="top_right",
            ),
        ),
        SceneDraft(
            role="benefit",
            narration_text=f"Điểm mình ưng nhất là {sp1.lower()}, thêm nữa là {sp2.lower()}.",
            on_screen_text=sp1[:40],
            visual_type="product_image" if num_input_images > 0 else "stock_image",
            visual_query="hands holding minimal product",
            visual_prompt=f"Cận cảnh chi tiết thể hiện {sp1}",
            preferred_input_index=idx(2),
            motion_effect="zoom_out",
            transition_in="slideleft",
            sfx_cue="pop",
            duration_s=6.5,
            overlay_badge=SceneBadge(label="Ưu điểm", value="Dễ dùng", position="bottom_left"),
        ),
        SceneDraft(
            role="proof",
            narration_text=(
                "Cầm thực tế trên tay mới thấy độ hoàn thiện gọn gàng và rất tiện mang theo."
            ),
            on_screen_text="Trải nghiệm thực tế",
            visual_type="stock_video",
            visual_query="person unboxing lifestyle package",
            visual_prompt="Người dùng kiểm tra chi tiết sản phẩm dưới ánh sáng ban ngày",
            preferred_input_index=None,
            motion_effect="pan_right",
            transition_in="dissolve",
            sfx_cue="pop",
            duration_s=5.5,
            overlay_badge=None,
        ),
        SceneDraft(
            role="cta",
            narration_text=(
                f"Bấm vào link mình gắn bên dưới để xem chi tiết {product} và ưu đãi hôm nay nha."
            ),
            on_screen_text="Xem ngay ở giỏ hàng",
            visual_type="product_image" if num_input_images > 0 else "stock_image",
            visual_query="clean product flatlay warm",
            visual_prompt=f"Bố cục gọn đẹp của {product}",
            preferred_input_index=idx(0),
            motion_effect="zoom_in",
            transition_in="fade",
            sfx_cue="ding",
            duration_s=5.5,
            overlay_badge=SceneBadge(
                label="Mua ngay",
                value=price or "Link bên dưới",
                position="top_left",
            ),
        ),
    ]
    _scale_scene_durations(scenes, target_duration_s)
    social = _default_social_package(
        title=title,
        summary=f"Review nhanh {product}: {sp1}. Nhỏ gọn, dễ dùng mỗi ngày.",
        hashtags=["reviewchanthat", "dogiadung", "goiyhay", "tiktokshop", "reelsvn"],
        cta="Xem chi tiết sản phẩm tại link gắn ở mô tả/bình luận nhé!",
        thumbnail_text=f"{product[:18]} Có Đáng Mua?",
    )
    return StoryboardResult(
        title=title,
        theme=f"Review sản phẩm: {product}",
        music_mood="upbeat",
        scenes=scenes,
        social_package=social,
    )


def generate_product_storyboard(
    analysis: ProductAnalysis,
    brief: dict[str, Any] | str | None = None,
    aspect_ratio: str = "9:16",
    language: str = "vi",
    target_duration_s: int | float = 35,
    num_input_images: int = 1,
) -> StoryboardResult:
    """Create a 5-8 scene product affiliate storyboard + 5-platform SocialPackage."""
    brief_dict = _normalize_brief(brief)
    lang_label = (
        "English" if language.lower().startswith("en") else "Vietnamese (tiếng Việt tự nhiên)"
    )
    safe_num_images = max(0, int(num_input_images))

    prompt = (
        "You are an expert short-form affiliate video director & copywriter.\n"
        f"Create a high-converting {target_duration_s}s storyboard "
        f"for aspect ratio {aspect_ratio} in {lang_label}.\n\n"
        "Strict rules:\n"
        "- Produce 5 to 8 scenes following a conversion arc: "
        "hook -> problem -> product_reveal -> benefit(s) -> proof -> cta.\n"
        f"- There are {safe_num_images} user-uploaded product image(s) "
        f"indexed 0..{max(0, safe_num_images - 1)}.\n"
        "- Use visual_type='product_image' with valid preferred_input_index "
        "for hero/product/benefit/cta scenes when images exist, "
        "and mix 'stock_video' or 'stock_image' for lifestyle/problem/proof B-roll.\n"
        "- EVERY scene MUST have a concise 2-5 word English `visual_query` "
        "suitable for stock search.\n"
        "- `narration_text` should sound natural when spoken "
        "(~2.8 words/sec matching duration_s).\n"
        "- `on_screen_text` must be punchy (3-7 words). "
        "Add `overlay_badge` on 2-3 key scenes (price/spec/CTA).\n"
        "- Scene 0 `transition_in` should be 'none'; "
        "later scenes use 'fade', 'wipeleft', 'slideleft', or 'dissolve'.\n"
        "- Pick `music_mood` from 'upbeat' or 'chill'.\n"
        "- Fill `social_package` completely for tiktok, youtube, facebook, instagram, x.\n\n"
        f"Product analysis:\n{analysis.model_dump_json(indent=2)}\n\n"
        f"Original brief:\n{json.dumps(brief_dict, ensure_ascii=False, indent=2)}\n"
    )

    try:
        result = generate_structured(prompt=prompt, response_model=StoryboardResult)
        if not result.scenes:
            raise GeminiError("Gemini returned empty scenes list")
        for idx, scene in enumerate(result.scenes):
            if idx == 0 and scene.transition_in != "none":
                scene.transition_in = "none"
            if scene.visual_type == "product_image" and safe_num_images > 0:
                valid_idx = (
                    scene.preferred_input_index is not None
                    and 0 <= scene.preferred_input_index < safe_num_images
                )
                if not valid_idx:
                    scene.preferred_input_index = idx % safe_num_images
            elif scene.visual_type != "product_image":
                scene.preferred_input_index = None
            if not scene.visual_query.strip():
                scene.visual_query = "modern lifestyle product"
        _scale_scene_durations(result.scenes, float(target_duration_s))
        return result
    except (GeminiError, Exception) as exc:
        logger.warning(
            "generate_product_storyboard falling back to deterministic offline storyboard",
            extra={"error": str(exc)},
        )
        return _offline_product_storyboard(
            analysis=analysis,
            brief_dict=brief_dict,
            language=language,
            target_duration_s=float(target_duration_s),
            num_input_images=safe_num_images,
        )


def _pick_healing_theme(avoid_themes: list[str] | None = None) -> HealingTheme:
    avoid_set = {item.strip().lower() for item in (avoid_themes or []) if item and item.strip()}
    candidates = [
        t
        for t in HEALING_THEMES
        if t.id.lower() not in avoid_set
        and t.vi_name.lower() not in avoid_set
        and t.en_name.lower() not in avoid_set
    ]
    pool = candidates or list(HEALING_THEMES)
    return random.choice(pool)


def _offline_healing_storyboard(
    theme: HealingTheme,
    language: str,
    duration_s: float,
) -> StoryboardResult:
    is_en = language.lower().startswith("en")
    lines = theme.en_lines if is_en else theme.vi_lines
    title = theme.en_title if is_en else theme.vi_title
    theme_label = theme.en_name if is_en else theme.vi_name

    motions: tuple[str, ...] = ("ken_burns", "zoom_in", "pan_right", "zoom_out")
    per_scene = round(max(4.0, duration_s / len(lines)), 1)
    scenes: list[SceneDraft] = []
    for i, line in enumerate(lines):
        query = theme.stock_queries[i % len(theme.stock_queries)]
        scenes.append(
            SceneDraft(
                role="healing_moment" if i < len(lines) - 1 else "closing_breath",
                narration_text=line,
                on_screen_text=line,
                visual_type="stock_video",
                visual_query=query,
                visual_prompt=f"Peaceful cinematic nature scene: {query}, soft natural light",
                preferred_input_index=None,
                motion_effect=motions[i % len(motions)],  # type: ignore[arg-type]
                transition_in="dissolve",
                sfx_cue="none",
                duration_s=per_scene,
                overlay_badge=None,
            )
        )
    _scale_scene_durations(scenes, duration_s)

    if is_en:
        social = _default_social_package(
            title=title,
            summary=f"{theme_label} — take 30 quiet seconds to breathe and unwind.",
            hashtags=["healing", "naturecalm", "mindfulness", "peacefulvibes", "slowliving"],
            cta="Save this quiet moment for whenever the day feels heavy.",
            thumbnail_text=theme_label[:24],
        )
    else:
        social = _default_social_package(
            title=title,
            summary=f"{theme_label} — dành 30 giây chậm lại, hít thở sâu và thả lỏng tâm trí.",
            hashtags=["chualanh", "thiennhien", "binhyen", "healingvibes", "songcham"],
            cta="Lưu lại khoảnh khắc này để nghe mỗi khi thấy mệt mỏi nhé.",
            thumbnail_text=theme_label[:24],
        )

    return StoryboardResult(
        title=title,
        theme=theme.id,
        music_mood="healing",
        scenes=scenes,
        social_package=social,
    )


def generate_random_healing_storyboard(
    aspect_ratio: str = "9:16",
    language: str = "vi",
    duration_s: int | float = 28,
    avoid_themes: list[str] | None = None,
) -> StoryboardResult:
    """Zero-input Flow #2: pick a random nature/healing theme and craft a poetic storyboard."""
    theme = _pick_healing_theme(avoid_themes)
    is_en = language.lower().startswith("en")
    lang_label = "English" if is_en else "Vietnamese (tiếng Việt sâu lắng, tinh tế, không sáo rỗng)"
    theme_name = theme.en_name if is_en else theme.vi_name

    prompt = (
        "You are a poetic mindfulness & nature film director.\n"
        f"Create a serene {duration_s}s healing nature storyboard "
        f"({aspect_ratio}) in {lang_label}.\n"
        f"Selected theme: {theme_name} (theme id: {theme.id}).\n\n"
        "Strict rules:\n"
        "- Craft 3 to 5 peaceful scenes with poetic, non-cliché, "
        "deeply calming lines split naturally across scenes.\n"
        "- Put the poetic caption in BOTH `on_screen_text` and `narration_text` for each scene.\n"
        "- EVERY scene MUST use visual_type='stock_video', "
        "transition_in='dissolve', sfx_cue='none', overlay_badge=null.\n"
        "- EVERY scene MUST provide a vivid 2-4 word English nature `visual_query` "
        "for stock video search "
        f"(e.g. {', '.join(repr(q) for q in theme.stock_queries)}).\n"
        "- Set `music_mood='healing'` and `theme` to a concise theme name.\n"
        "- Generate complete 5-platform `social_package` "
        "(tiktok, youtube, facebook, instagram, x).\n"
    )

    try:
        result = generate_structured(prompt=prompt, response_model=StoryboardResult)
        if not result.scenes:
            raise GeminiError("Gemini returned empty healing scenes")
        scenes = result.scenes[:5]
        for idx, scene in enumerate(scenes):
            scene.visual_type = "stock_video"
            scene.transition_in = "dissolve"
            scene.sfx_cue = "none"
            scene.overlay_badge = None
            scene.preferred_input_index = None
            if not scene.visual_query.strip():
                scene.visual_query = theme.stock_queries[idx % len(theme.stock_queries)]
            if not scene.on_screen_text.strip() and scene.narration_text.strip():
                scene.on_screen_text = scene.narration_text.strip()
            if not scene.narration_text.strip() and scene.on_screen_text.strip():
                scene.narration_text = scene.on_screen_text.strip()

        result.scenes = scenes
        result.music_mood = "healing"
        if not result.theme.strip():
            result.theme = theme.id
        _scale_scene_durations(result.scenes, float(duration_s))
        return result
    except (GeminiError, Exception) as exc:
        logger.warning(
            "generate_random_healing_storyboard falling back to curated theme",
            extra={"theme": theme.id, "error": str(exc)},
        )
        return _offline_healing_storyboard(
            theme=theme,
            language=language,
            duration_s=float(duration_s),
        )


def _offline_trend_storyboard(
    topic_title: str,
    topic_summary: str,
    language: str,
    duration_s: float,
) -> StoryboardResult:
    topic = " ".join((topic_title or "").split())[:120] or "Chủ đề đang được quan tâm"
    summary = " ".join((topic_summary or "").split())[:240]
    is_en = language.lower().startswith("en")
    short = topic[:36]

    if is_en:
        detail = summary or f"{topic} is getting a lot of attention right now."
        specs = [
            (
                "hook",
                f"Everyone is suddenly talking about {topic}. Here is why.",
                f"Why {short}?",
                "trending news headlines",
                "none",
                "whoosh",
                "zoom_in",
            ),
            (
                "context",
                detail,
                "What is happening",
                "city people phone news",
                "fade",
                "pop",
                "pan_left",
            ),
            (
                "insight",
                "First, it touches everyday life more than most people expect.",
                "It affects daily life",
                "modern technology lifestyle",
                "slideleft",
                "pop",
                "ken_burns",
            ),
            (
                "insight",
                "Second, the conversation is moving fast, so context matters.",
                "Moving fast",
                "crowd social media scrolling",
                "fade",
                "none",
                "pan_right",
            ),
            (
                "cta",
                "Follow for quick, clear explainers on what is trending.",
                "Follow for more",
                "sunrise city skyline",
                "slideleft",
                "whoosh",
                "zoom_out",
            ),
        ]
        music = "cinematic"
        title = f"{short}: what you need to know"
        tags = ["trending", "news", "explained", "shorts", "fyp"]
        cta = "Follow for daily quick explainers."
        caption = f"{topic} — the short version in under a minute."
    else:
        detail = summary or f"{topic} đang được rất nhiều người tìm kiếm trong hôm nay."
        specs = [
            (
                "hook",
                f"Cả mạng xã hội đang bàn về {topic}. Chuyện gì đang xảy ra?",
                f"{short} có gì hot?",
                "trending news headlines",
                "none",
                "whoosh",
                "zoom_in",
            ),
            (
                "context",
                detail,
                "Bối cảnh nhanh",
                "city people phone news",
                "fade",
                "pop",
                "pan_left",
            ),
            (
                "insight",
                "Điều đầu tiên: chuyện này chạm vào đời sống hằng ngày nhiều hơn bạn nghĩ.",
                "Ảnh hưởng đời sống",
                "modern technology lifestyle",
                "slideleft",
                "pop",
                "ken_burns",
            ),
            (
                "insight",
                "Điều thứ hai: câu chuyện thay đổi rất nhanh nên cần nhìn đúng bối cảnh.",
                "Diễn biến rất nhanh",
                "crowd social media scrolling",
                "fade",
                "none",
                "pan_right",
            ),
            (
                "cta",
                "Theo dõi để xem những điểm nóng được giải thích gọn trong một phút.",
                "Theo dõi để cập nhật",
                "sunrise city skyline",
                "slideleft",
                "whoosh",
                "zoom_out",
            ),
        ]
        music = "cinematic"
        title = f"{short}: điều cần biết trong 1 phút"
        tags = ["xuhuong", "tintuc", "giaithich", "shorts", "fyp"]
        cta = "Theo dõi để không bỏ lỡ các xu hướng mới mỗi ngày."
        caption = f"{topic} — tóm gọn trong chưa đầy một phút."

    scenes = [
        SceneDraft(
            role=role,
            narration_text=narr,
            on_screen_text=onscreen[:60],
            visual_type="stock_video" if i % 2 == 0 else "stock_image",
            visual_query=query,
            visual_prompt=f"{query}, cinematic, natural light",
            preferred_input_index=None,
            motion_effect=motion,  # type: ignore[arg-type]
            transition_in=trans,  # type: ignore[arg-type]
            sfx_cue=sfx,  # type: ignore[arg-type]
            duration_s=6.0,
            overlay_badge=None,
        )
        for i, (role, narr, onscreen, query, trans, sfx, motion) in enumerate(specs)
    ]
    _scale_scene_durations(scenes, duration_s)
    social = _default_social_package(
        title=title,
        summary=caption,
        hashtags=tags,
        cta=cta,
        thumbnail_text=short,
    )
    return StoryboardResult(
        title=title,
        theme=f"trend: {topic}",
        music_mood=music,
        scenes=scenes,
        social_package=social,
    )


def generate_trend_storyboard(
    topic_title: str,
    topic_summary: str = "",
    aspect_ratio: str = "9:16",
    language: str = "vi",
    duration_s: int | float = 35,
) -> StoryboardResult:
    """Faceless explainer storyboard (hook -> context -> insights -> cta) for a trending topic."""
    is_en = language.lower().startswith("en")
    lang_label = "English" if is_en else "Vietnamese (tiếng Việt tự nhiên, dễ hiểu)"
    prompt = (
        "You are a short-form news explainer director creating a faceless video.\n"
        f"Create a {duration_s}s storyboard ({aspect_ratio}) in {lang_label} "
        "about this trending topic.\n\n"
        f"Topic: {topic_title}\n"
        f"Summary: {topic_summary or '(none provided)'}\n\n"
        "Strict rules:\n"
        "- 5 to 6 scenes in order: hook -> context -> insight (2-3 scenes) -> cta.\n"
        "- Only state facts present in the topic/summary or widely known; "
        "do not invent statistics, quotes, or names.\n"
        "- visual_type is 'stock_video' or 'stock_image'; every scene has a concise "
        "2-5 word English `visual_query` for stock search (no real people's names).\n"
        "- transition_in: 'fade' or 'slideleft' (first scene 'none'). "
        "sfx_cue: 'whoosh' or 'pop' or 'none'.\n"
        "- on_screen_text is punchy (3-7 words). overlay_badge may be null.\n"
        "- Set music_mood to 'cinematic' or 'chill'.\n"
        "- Fill the complete 5-platform `social_package` "
        "(tiktok, youtube, facebook, instagram, x).\n"
    )

    try:
        result = generate_structured(prompt=prompt, response_model=StoryboardResult)
        if not result.scenes:
            raise GeminiError("Gemini returned empty trend scenes")
        result.scenes = result.scenes[:7]
        for idx, scene in enumerate(result.scenes):
            if scene.visual_type not in ("stock_video", "stock_image"):
                scene.visual_type = "stock_video"
            scene.preferred_input_index = None
            if scene.transition_in not in ("fade", "slideleft", "none"):
                scene.transition_in = "fade"
            if idx == 0:
                scene.transition_in = "none"
            if scene.sfx_cue not in ("whoosh", "pop", "none"):
                scene.sfx_cue = "none"
            if not scene.visual_query.strip():
                scene.visual_query = "trending news headlines"
        if result.music_mood not in ("cinematic", "chill"):
            result.music_mood = "cinematic"
        if not result.theme.strip():
            result.theme = f"trend: {topic_title}"
        _scale_scene_durations(result.scenes, float(duration_s))
        return result
    except Exception as exc:
        logger.warning(
            "generate_trend_storyboard falling back to deterministic offline storyboard",
            extra={"error": str(exc)},
        )
        return _offline_trend_storyboard(
            topic_title=topic_title,
            topic_summary=topic_summary,
            language=language,
            duration_s=float(duration_s),
        )


def _lang_bucket(language: str) -> str:
    code = (language or "vi").strip().lower()
    if code.startswith("ja"):
        return "ja"
    if code.startswith("en"):
        return "en"
    return "vi"


def _market_queries(market_region: str, niche: str) -> tuple[str, ...]:
    region = (market_region or "US").strip().upper()
    niche_l = (niche or "").lower()
    if "calm" in niche_l or "heal" in niche_l or "mind" in niche_l:
        if region == "JP":
            return (
                "japanese zen garden morning",
                "tokyo quiet tea room",
                "bamboo forest sunlight japan",
                "peaceful rain window reflection",
                "minimalist wooden room calm",
            )
        return (
            "morning sunlight forest mist",
            "calm lake quiet sunrise",
            "minimalist desk warm tea",
            "gentle ocean waves twilight",
            "peaceful nature breathing light",
        )
    if region == "JP":
        return (
            "tokyo minimalist workspace",
            "japanese smart desk setup",
            "modern kyoto coffee morning",
            "clean productivity notebook pen",
            "soft twilight city tokyo",
        )
    if region == "US":
        return (
            "modern tech desk workspace",
            "smart home gadget minimal",
            "focused creator laptop coffee",
            "futuristic ai interface screen",
            "clean studio lighting setup",
        )
    return (
        "saigon morning cafe laptop",
        "modern minimalist room sunlight",
        "young adult lifestyle workspace",
        "smartphone daily productivity clean",
        "warm evening desk lamp",
    )


def _offline_localized_storyboard(
    master_topic: str,
    topic_summary: str,
    market_region: str,
    language: str,
    niche: str,
    target_format: str,
    duration_s: float,
    monetization_cta: str,
) -> StoryboardResult:
    lang = _lang_bucket(language)
    region = (market_region or "US").strip().upper()
    topic = " ".join((master_topic or "").split())[:120] or "Modern Life Shift"
    summary = " ".join((topic_summary or "").split())[:220]
    queries = _market_queries(region, niche)
    cta_suffix = f" {monetization_cta.strip()}" if monetization_cta.strip() else ""

    if lang == "ja":
        title = f"{topic[:28]}｜毎日がラクになる視点"
        detail = summary or f"{topic}は、日々の迷いを減らす新しいヒントとして注目されています。"
        specs = [
            (
                "hook",
                f"最近話題の{topic}、実は見落としがちなポイントがあります。",
                "いま注目の理由",
            ),
            ("context", detail, "背景をシンプルに"),
            (
                "insight",
                "大切なのは流行を追うことより、自分の生活に合う形へ整えることです。",
                "無理なく続くコツ",
            ),
            (
                "insight",
                "小さな習慣をひとつ変えるだけで、時間と心の余白がぐっと広がります。",
                "毎日の余白づくり",
            ),
            (
                "cta",
                f"気になった方は保存して後で見返してください。{cta_suffix}".strip(),
                "保存してチェック",
            ),
        ]
        tags = ["時短術", "ライフハック", "ミニマル", "学び", "ショート"]
        cta = monetization_cta.strip() or "チャンネル登録と保存で、次の解説もお届けします。"
        summary_txt = f"{topic}のポイントを1分でわかりやすく整理しました。"
        thumb = topic[:16]
        music = "chill" if "mind" in niche.lower() or "calm" in niche.lower() else "cinematic"
    elif lang == "en":
        title = f"{topic[:46]} — What Actually Matters"
        detail = summary or f"Here is why {topic} is reshaping everyday workflows right now."
        specs = [
            (
                "hook",
                f"Everyone mentions {topic}, yet most people miss the real shift.",
                "The real shift",
            ),
            ("context", detail, "Quick breakdown"),
            (
                "insight",
                "Instead of chasing every new trend, focus on the habit that saves time.",
                "Cut the noise",
            ),
            (
                "insight",
                "One small adjustment compounds across your entire week with zero friction.",
                "Compounding focus",
            ),
            (
                "cta",
                (
                    f"Save this breakdown and subscribe for sharper daily insights.{cta_suffix}"
                ).strip(),
                "Save & Follow",
            ),
        ]
        tags = ["productivity", "aigadgets", "smartliving", "shorts", "creators"]
        cta = monetization_cta.strip() or "Subscribe and check the pinned link for more."
        summary_txt = f"A crisp 35-second breakdown of {topic} for busy creators."
        thumb = topic[:22]
        music = "chill" if "calm" in niche.lower() or "mind" in niche.lower() else "upbeat"
    else:
        title = f"{topic[:46]} — Góc nhìn gọn dễ áp dụng"
        detail = summary or f"{topic} đang được quan tâm vì chạm đúng thói quen hằng ngày."
        specs = [
            (
                "hook",
                f"Nhiều người nhắc tới {topic}, nhưng ít ai để ý điểm mấu chốt này.",
                "Điểm mấu chốt",
            ),
            ("context", detail, "Tóm gọn bối cảnh"),
            (
                "insight",
                "Không cần thay đổi quá nhiều, chỉ cần giữ lại thứ thực sự giúp bạn nhẹ việc.",
                "Tối giản mà hiệu quả",
            ),
            (
                "insight",
                "Khi nhịp sống gọn lại, bạn sẽ có thêm khoảng thở cho điều quan trọng.",
                "Thêm khoảng thở",
            ),
            (
                "cta",
                f"Lưu lại để áp dụng dần và theo dõi kênh nhé.{cta_suffix}".strip(),
                "Lưu lại ngay",
            ),
        ]
        tags = ["songcham", "kynangsong", "toigian", "shorts", "gocnhin"]
        cta = monetization_cta.strip() or "Lưu lại và xem thêm ở phần mô tả nhé."
        summary_txt = f"Tóm tắt nhanh về {topic} theo góc nhìn thực tế tại Việt Nam."
        thumb = topic[:22]
        music = "chill"

    motions: tuple[str, ...] = ("zoom_in", "pan_left", "ken_burns", "pan_right", "zoom_out")
    transitions: tuple[str, ...] = ("none", "fade", "dissolve", "slideleft", "fade")
    sfx_cues: tuple[str, ...] = ("whoosh", "none", "pop", "none", "ding")

    scenes = [
        SceneDraft(
            role=role,
            narration_text=narr,
            on_screen_text=onscreen,
            visual_type="stock_video" if i % 2 == 0 or target_format == "shorts" else "stock_image",
            visual_query=queries[i % len(queries)],
            visual_prompt=f"{queries[i % len(queries)]}, cinematic natural light",
            preferred_input_index=None,
            motion_effect=motions[i % len(motions)],  # type: ignore[arg-type]
            transition_in=transitions[i % len(transitions)],  # type: ignore[arg-type]
            sfx_cue=sfx_cues[i % len(sfx_cues)],  # type: ignore[arg-type]
            duration_s=7.0,
            overlay_badge=None,
        )
        for i, (role, narr, onscreen) in enumerate(specs)
    ]
    _scale_scene_durations(scenes, duration_s)
    social = _default_social_package(
        title=title,
        summary=summary_txt,
        hashtags=tags,
        cta=cta,
        thumbnail_text=thumb,
    )
    return StoryboardResult(
        title=title,
        theme=f"{region}:{niche or 'general'}:{topic[:60]}",
        music_mood=music,
        scenes=scenes,
        social_package=social,
    )


def generate_localized_storyboard(
    master_topic: str,
    topic_summary: str = "",
    market_region: str = "US",
    language: str = "en",
    niche: str = "",
    aspect_ratio: str = "9:16",
    target_format: str = "shorts",
    duration_s: int = 35,
    monetization_cta: str = "",
) -> StoryboardResult:
    """Create a culturally native (non-literal) storyboard for US/JP/VN markets."""
    lang = _lang_bucket(language)
    region = (market_region or "US").strip().upper()
    lang_guidance = {
        "en": "natural American English (punchy, curiosity-led, concrete value)",
        "ja": "natural polite Japanese (丁寧で落ち着いた表現, concise Japanese captions)",
        "vi": "natural conversational Vietnamese (tiếng Việt gần gũi, dễ hiểu, không dịch thô)",
    }[lang]
    fallback_queries = _market_queries(region, niche)

    prompt = (
        "You are a multi-market YouTube & Shorts creative director.\n"
        f"Adapt the master topic into a culturally native {duration_s}s {target_format} "
        f"storyboard ({aspect_ratio}) for market {region} in {lang_guidance}.\n"
        "Do NOT translate literally — rewrite hooks, framing, and pacing for local viewers.\n\n"
        f"Master topic: {master_topic}\n"
        f"Topic summary: {topic_summary or '(none)'}\n"
        f"Channel niche: {niche or 'general creator'}\n"
        f"Monetization CTA to weave into closing/description: {monetization_cta or '(none)'}\n\n"
        "Rules:\n"
        "- 5 to 6 scenes (hook -> context -> insight(s) -> cta).\n"
        "- Use visual_type='stock_video' or 'stock_image'. Every scene MUST have a unique "
        "2-5 word English `visual_query` tailored to the local aesthetic "
        f"(e.g. {', '.join(repr(q) for q in fallback_queries[:3])}).\n"
        "- Scene 0 transition_in='none'; others 'fade', 'dissolve', or 'slideleft'.\n"
        "- Pick music_mood from 'chill', 'cinematic', or 'upbeat'.\n"
        "- Fill complete 5-platform `social_package` in the target language.\n"
    )

    try:
        result = generate_structured(prompt=prompt, response_model=StoryboardResult)
        if not result.scenes:
            raise GeminiError("Gemini returned empty localized scenes")
        result.scenes = result.scenes[:7]
        for idx, scene in enumerate(result.scenes):
            if scene.visual_type not in ("stock_video", "stock_image", "ai_image"):
                scene.visual_type = "stock_video"
            scene.preferred_input_index = None
            if idx == 0:
                scene.transition_in = "none"
            if not scene.visual_query.strip():
                scene.visual_query = fallback_queries[idx % len(fallback_queries)]
        if monetization_cta.strip() and result.scenes:
            cta_text = monetization_cta.strip()
            if cta_text not in result.social_package.youtube.cta:
                result.social_package.youtube.cta = cta_text
        _scale_scene_durations(result.scenes, float(duration_s))
        return result
    except (GeminiError, Exception) as exc:
        logger.warning(
            "generate_localized_storyboard falling back to offline native script",
            extra={"market": region, "language": lang, "error": str(exc)[:200]},
        )
        return _offline_localized_storyboard(
            master_topic=master_topic,
            topic_summary=topic_summary,
            market_region=region,
            language=lang,
            niche=niche,
            target_format=target_format,
            duration_s=float(duration_s),
            monetization_cta=monetization_cta,
        )


class _ChapterMarker(BaseModel):
    title: str
    scene_index: int = Field(ge=0)


class _LongformStoryboardPayload(BaseModel):
    title: str
    theme: str
    music_mood: str = "cinematic"
    chapters: list[_ChapterMarker] = Field(default_factory=list)
    scenes: list[SceneDraft] = Field(default_factory=list)
    social_package: SocialPackage


def _offline_longform_storyboard(
    topic_title: str,
    topic_summary: str,
    market_region: str,
    language: str,
    niche: str,
    duration_s: float,
    monetization_cta: str,
) -> tuple[StoryboardResult, list[dict[str, Any]]]:
    lang = _lang_bucket(language)
    region = (market_region or "US").strip().upper()
    topic = " ".join((topic_title or "").split())[:120] or "Deep Dive Topic"
    summary = " ".join((topic_summary or "").split())[:240]
    queries = _market_queries(region, niche) + (
        "person typing notebook sunlight",
        "city skyline aerial golden hour",
        "clean minimalist architecture light",
        "calm workspace coffee morning",
    )
    cta_line = f" {monetization_cta.strip()}" if monetization_cta.strip() else ""

    if lang == "ja":
        title = f"{topic[:34]}｜全体像と実践ポイントを徹底解説"
        chapter_titles = [
            "導入：なぜ今これが注目されるのか",
            "第1章：背景と仕組みを整理する",
            "第2章：日常や仕事への具体的な影響",
            "第3章：今日から試せるステップとまとめ",
        ]
        scripts = [
            (
                "hook",
                f"いま話題の{topic}。表面だけでなく本質まで3分で整理します。",
                "全体像を3分で整理",
            ),
            (
                "hook",
                summary or "断片的な情報が多いからこそ、順番に見ていくことが大切です。",
                "情報を順番に整理",
            ),
            (
                "hook",
                "まずは全体マップを頭に入れてから、具体的なポイントへ進みましょう。",
                "本日の流れ",
            ),
            (
                "chapter_1",
                f"第1章では、{topic}が生まれた背景を見ていきます。",
                "第1章：背景と仕組み",
            ),
            (
                "chapter_1",
                "技術や環境の小さな変化が重なり、今の動きにつながっています。",
                "小さな変化の積み重ね",
            ),
            (
                "chapter_1",
                "難しそうに見える仕組みも、核となる考え方はとてもシンプルです。",
                "核はとてもシンプル",
            ),
            (
                "chapter_1",
                "ここを押さえるだけで、ニュースの見え方が一段クリアになります。",
                "視点がクリアになる",
            ),
            ("chapter_2", "第2章は、実際の暮らしや働き方への影響です。", "第2章：日常への影響"),
            (
                "chapter_2",
                "特に大きいのは、毎日の判断にかかる手間や迷いが減る点です。",
                "迷いと手間を減らす",
            ),
            (
                "chapter_2",
                "一方で、すべてを一度に変えようとしないバランス感覚も欠かせません。",
                "無理のないバランス",
            ),
            (
                "chapter_3",
                "第3章では、今日から試せる小さなアクションをまとめます。",
                "第3章：実践ステップ",
            ),
            (
                "chapter_3",
                "まずは1週間だけ、自分の生活に合う部分をひとつ試してみてください。",
                "1週間だけ試す",
            ),
            (
                "recap",
                "仕組みを知り、小さく試すことで、無理なく確かな変化が生まれます。",
                "今日のまとめ",
            ),
            (
                "cta",
                f"参考になったら高評価とチャンネル登録をお願いします。{cta_line}".strip(),
                "チャンネル登録",
            ),
        ]
        tags = ["解説", "ライフハック", "仕事術", "まとめ", "YouTube"]
        cta = monetization_cta.strip() or "概要欄のリンクと関連動画もあわせてご覧ください。"
        caption = f"{topic}の背景・影響・実践ステップをわかりやすくまとめました。"
    elif lang == "en":
        title = f"{topic[:52]}: Complete Breakdown & Practical Guide"
        chapter_titles = [
            "Hook & Why This Matters Now",
            "Chapter 1: How It Actually Works",
            "Chapter 2: Real-World Impact & Trade-offs",
            "Chapter 3: Practical Playbook & Recap",
        ]
        scripts = [
            (
                "hook",
                f"Everyone is hearing about {topic}, yet few explain the full picture.",
                "The full picture",
            ),
            (
                "hook",
                summary
                or "Over the next few minutes, we break down what changed and why it matters.",
                "What really changed",
            ),
            (
                "hook",
                "Let us start with the core pattern before diving into practical takeaways.",
                "Core pattern first",
            ),
            (
                "chapter_1",
                f"Chapter one: what is actually driving {topic} right now.",
                "Chapter 1: The driver",
            ),
            (
                "chapter_1",
                "Three subtle shifts aligned beneath the surface long before headlines noticed.",
                "Three subtle shifts",
            ),
            (
                "chapter_1",
                "Strip away the buzzwords and the underlying mechanism is surprisingly clear.",
                "Clear mechanism",
            ),
            (
                "chapter_1",
                "Understanding that foundation makes every new update easy to evaluate.",
                "Evaluate with clarity",
            ),
            (
                "chapter_2",
                "Chapter two: how this affects real routines, budgets, and attention.",
                "Chapter 2: Real impact",
            ),
            (
                "chapter_2",
                "The biggest upside is reclaiming focused hours from repetitive friction.",
                "Reclaim focused hours",
            ),
            (
                "chapter_2",
                "At the same time, knowing the limits prevents expensive over-optimizing.",
                "Know the limits",
            ),
            (
                "chapter_3",
                "Chapter three: a realistic checklist you can test this week.",
                "Chapter 3: Playbook",
            ),
            (
                "chapter_3",
                "Start with one small workflow change and measure how it feels over seven days.",
                "Seven-day test",
            ),
            (
                "recap",
                "Simple systems beat hype every single time when applied consistently.",
                "Key takeaway",
            ),
            (
                "cta",
                (
                    "Subscribe for deep dives every week and check the description below."
                    f"{cta_line}"
                ).strip(),
                "Subscribe for more",
            ),
        ]
        tags = ["deepdive", "explained", "productivity", "techguide", "youtube"]
        cta = monetization_cta.strip() or "Check the timestamps and resources in the description."
        caption = f"Full breakdown of {topic}: context, real-world impact, and practical steps."
    else:
        title = f"{topic[:48]}: Phân tích toàn cảnh & cách áp dụng"
        chapter_titles = [
            "Mở đầu: Vì sao chủ đề này đáng chú ý",
            "Chương 1: Bản chất và nguyên lý cốt lõi",
            "Chương 2: Tác động thực tế & lưu ý",
            "Chương 3: Cách áp dụng gọn & tổng kết",
        ]
        scripts = [
            (
                "hook",
                f"Rất nhiều người nhắc đến {topic}, nhưng bức tranh đầy đủ thì ít nơi nói rõ.",
                "Bức tranh toàn cảnh",
            ),
            (
                "hook",
                summary
                or "Trong ít phút tới, chúng ta sẽ đi từ bản chất đến cách áp dụng thực tế.",
                "Đi từ bản chất",
            ),
            (
                "hook",
                "Hãy bắt đầu từ câu hỏi quan trọng nhất trước khi đi vào chi tiết.",
                "Câu hỏi cốt lõi",
            ),
            (
                "chapter_1",
                f"Chương một: điều gì thực sự đứng sau {topic} lúc này.",
                "Chương 1: Nguyên lý",
            ),
            (
                "chapter_1",
                "Nhiều thay đổi nhỏ âm thầm tích lũy trước khi trở thành xu hướng lớn.",
                "Tích lũy âm thầm",
            ),
            (
                "chapter_1",
                "Khi bỏ qua thuật ngữ phức tạp, nguyên lý cốt lõi lại khá dễ hình dung.",
                "Dễ hình dung",
            ),
            (
                "chapter_1",
                "Hiểu đúng nền tảng giúp bạn không bị cuốn theo tin tức nhiễu loạn.",
                "Tránh nhiễu thông tin",
            ),
            (
                "chapter_2",
                "Chương hai: tác động thực tế tới thời gian, công việc và thói quen.",
                "Chương 2: Tác động",
            ),
            (
                "chapter_2",
                "Điểm cộng lớn nhất là giảm bớt thao tác lặp lại tốn sức mỗi ngày.",
                "Giảm việc lặp lại",
            ),
            (
                "chapter_2",
                "Tuy vậy, nhận ra giới hạn của nó cũng quan trọng không kém.",
                "Nhìn rõ giới hạn",
            ),
            (
                "chapter_3",
                "Chương ba: ba bước nhỏ để thử nghiệm ngay trong tuần này.",
                "Chương 3: Thực hành",
            ),
            (
                "chapter_3",
                "Chỉ cần chọn một thói quen nhỏ và theo dõi cảm nhận sau bảy ngày.",
                "Thử trong 7 ngày",
            ),
            (
                "recap",
                "Sự ổn định luôn đến từ hệ thống đơn giản mà bạn duy trì được lâu dài.",
                "Điểm chốt lại",
            ),
            (
                "cta",
                f"Đăng ký kênh để xem thêm các bài phân tích sâu mỗi tuần nhé.{cta_line}".strip(),
                "Đăng ký kênh",
            ),
        ]
        tags = ["phantich", "kienthuc", "nangsuat", "congnghe", "youtube"]
        cta = monetization_cta.strip() or "Xem thêm mốc thời gian và tài liệu ở phần mô tả nhé."
        caption = f"Phân tích chi tiết {topic} với 4 phần rõ ràng, dễ theo dõi."

    motions: tuple[str, ...] = ("ken_burns", "zoom_in", "pan_left", "pan_right", "zoom_out")
    per_scene = round(max(10.0, duration_s / len(scripts)), 1)
    scenes = [
        SceneDraft(
            role=role,
            narration_text=narr,
            on_screen_text=onscreen,
            visual_type="stock_video" if i % 2 == 0 else "stock_image",
            visual_query=queries[i % len(queries)],
            visual_prompt=f"{queries[i % len(queries)]}, widescreen 16:9 cinematic lighting",
            preferred_input_index=None,
            motion_effect=motions[i % len(motions)],  # type: ignore[arg-type]
            transition_in="none" if i == 0 else ("dissolve" if i % 2 == 0 else "fade"),
            sfx_cue="whoosh" if i in (0, 3, 7, 10) else "none",
            duration_s=per_scene,
            overlay_badge=None,
        )
        for i, (role, narr, onscreen) in enumerate(scripts)
    ]
    _scale_scene_durations(scenes, duration_s, max_scene_s=28.0)
    chapters = [
        {"title": chapter_titles[0], "scene_index": 0},
        {"title": chapter_titles[1], "scene_index": 3},
        {"title": chapter_titles[2], "scene_index": 7},
        {"title": chapter_titles[3], "scene_index": 10},
    ]
    social = _default_social_package(
        title=title,
        summary=caption,
        hashtags=tags,
        cta=cta,
        thumbnail_text=topic[:22],
    )
    return (
        StoryboardResult(
            title=title,
            theme=f"longform:{region}:{topic[:60]}",
            music_mood="cinematic",
            scenes=scenes,
            social_package=social,
        ),
        chapters,
    )


def generate_longform_storyboard(
    topic_title: str,
    topic_summary: str = "",
    market_region: str = "US",
    language: str = "en",
    niche: str = "",
    duration_s: int = 210,
    monetization_cta: str = "",
) -> tuple[StoryboardResult, list[dict[str, Any]]]:
    """Create a 12-16 scene 16:9 long-form storyboard across 4 chapters + chapter markers."""
    lang = _lang_bucket(language)
    region = (market_region or "US").strip().upper()
    queries = _market_queries(region, niche)
    lang_label = {
        "en": "natural American English",
        "ja": "natural polite Japanese",
        "vi": "natural Vietnamese",
    }[lang]

    prompt = (
        "You are a senior YouTube documentary & explainer producer.\n"
        f"Create a {duration_s}s 16:9 long-form storyboard in {lang_label} for market {region}.\n\n"
        f"Topic: {topic_title}\n"
        f"Summary: {topic_summary or '(none)'}\n"
        f"Niche: {niche or 'general educational'}\n"
        f"Monetization CTA: {monetization_cta or '(none)'}\n\n"
        "Strict structure:\n"
        "- Produce 12 to 16 scenes organized across 4 chapters "
        "(Hook Intro, Chapter 1, Chapter 2, Chapter 3 + Recap/CTA).\n"
        '- Provide `chapters`: 4 items `[{"title": ..., "scene_index": ...}]` '
        "starting at scene_index=0.\n"
        "- Every scene uses visual_type='stock_video' or 'stock_image' and a distinct "
        "2-5 word English `visual_query` (e.g. "
        f"{', '.join(repr(q) for q in queries[:3])}).\n"
        "- Scene 0 transition_in='none'; later scenes 'fade', 'dissolve', or 'slideleft'.\n"
        "- Set `music_mood='cinematic'` or `'chill'`. Fill 5-platform `social_package`.\n"
    )

    try:
        payload = generate_structured(prompt=prompt, response_model=_LongformStoryboardPayload)
        if len(payload.scenes) < 10:
            raise GeminiError(f"Expected 12-16 longform scenes, got {len(payload.scenes)}")
        scenes = payload.scenes[:16]
        for idx, scene in enumerate(scenes):
            if scene.visual_type not in ("stock_video", "stock_image", "ai_image"):
                scene.visual_type = "stock_video"
            scene.preferred_input_index = None
            if idx == 0:
                scene.transition_in = "none"
            if not scene.visual_query.strip():
                scene.visual_query = queries[idx % len(queries)]
        _scale_scene_durations(scenes, float(duration_s), max_scene_s=28.0)

        chapters = [
            {
                "title": ch.title.strip() or f"Chapter {i + 1}",
                "scene_index": max(0, min(len(scenes) - 1, ch.scene_index)),
            }
            for i, ch in enumerate(payload.chapters)
        ]
        chapters.sort(key=lambda c: c["scene_index"])
        if not chapters or chapters[0]["scene_index"] != 0:
            chapters.insert(0, {"title": "Intro", "scene_index": 0})

        storyboard = StoryboardResult(
            title=payload.title,
            theme=payload.theme or f"longform:{region}:{topic_title[:50]}",
            music_mood=payload.music_mood
            if payload.music_mood in ("cinematic", "chill")
            else "cinematic",
            scenes=scenes,
            social_package=payload.social_package,
        )
        return storyboard, chapters
    except (GeminiError, Exception) as exc:
        logger.warning(
            "generate_longform_storyboard falling back to deterministic 14-scene blueprint",
            extra={"market": region, "language": lang, "error": str(exc)[:200]},
        )
        return _offline_longform_storyboard(
            topic_title=topic_title,
            topic_summary=topic_summary,
            market_region=region,
            language=lang,
            niche=niche,
            duration_s=float(duration_s),
            monetization_cta=monetization_cta,
        )


class _CommentReplyPayload(BaseModel):
    reply: str


def _offline_comment_reply(comment_text: str, video_title: str, language: str) -> str:
    lang = _lang_bucket(language)
    lower = (comment_text or "").lower()
    is_question = "?" in comment_text or any(
        tok in lower
        for tok in ("how", "where", "what", "link", "sao", "ở đâu", "cách", "どこ", "どう")
    )
    if lang == "ja":
        if is_question:
            return (
                "コメントありがとうございます！ご質問の点については動画の概要欄にも"
                "ポイントをまとめていますので、ぜひ参考にしてみてください。"
            )
        return (
            "温かいコメントをありがとうございます！これからも日常に役立つ視点を"
            "わかりやすくお届けしていきますので、ぜひまた覗きに来てください。"
        )
    if lang == "en":
        if is_question:
            return (
                "Thanks for asking! We added the key details and helpful links in the "
                "video description—let us know if you want a deeper follow-up."
            )
        return (
            "Thank you so much for watching and sharing your thoughts! "
            "More practical breakdowns are coming soon."
        )
    if is_question:
        return (
            "Cảm ơn bạn đã bình luận! Mình có ghi thêm chi tiết ở phần mô tả video, "
            "nếu cần giải thích kỹ hơn phần nào bạn cứ nhắn nhé."
        )
    topic_ref = f" về {video_title[:40]}" if video_title.strip() else ""
    return (
        f"Cảm ơn bạn đã xem và ủng hộ video{topic_ref}! "
        "Mình sẽ tiếp tục làm thêm nhiều nội dung gọn và thực tế hơn nữa."
    )


def generate_comment_reply(
    comment_text: str,
    video_title: str = "",
    language: str = "en",
    channel_tone: str = "friendly, helpful",
) -> str:
    """Draft a concise, policy-safe YouTube comment reply in the target language."""
    lang = _lang_bucket(language)
    lang_label = {"en": "English", "ja": "polite Japanese", "vi": "Vietnamese"}[lang]
    prompt = (
        "You are a YouTube channel community manager.\n"
        f"Write a concise (1-2 sentences), warm, policy-safe reply in {lang_label}.\n"
        f"Channel tone: {channel_tone}\n"
        f"Video title: {video_title or '(not provided)'}\n"
        f"Viewer comment: {comment_text}\n\n"
        "Rules: Never include spam links, medical/financial promises, or arguments."
    )
    try:
        res = generate_structured(prompt=prompt, response_model=_CommentReplyPayload)
        cleaned = (res.reply or "").strip()
        if cleaned:
            return cleaned
    except (GeminiError, Exception) as exc:
        logger.warning(
            "generate_comment_reply falling back to offline reply",
            extra={"language": lang, "error": str(exc)[:200]},
        )
    return _offline_comment_reply(comment_text=comment_text, video_title=video_title, language=lang)
