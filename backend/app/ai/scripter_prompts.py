"""Healing themes, market query presets, and language helpers for AI scriptwriter."""

from __future__ import annotations

from app.ai.scripter_schemas import HealingTheme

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
