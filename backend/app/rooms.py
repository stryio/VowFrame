"""Rooms (V7.34, docs/prompts.md section 13): the places a style is photographed in. The user picks the room when
making a sample; the sample's set stays in that room, and the director spreads its shots over the room's areas.

Area 1 is the room's main picture, chosen by the user and kept in the repository (room_images/<style>/<room>/).
V7.50 (2026-11-05, user: 区域 2、3 可以不需要吧?我们的信息已经足够了…依靠文字也能扩展): the 16:9 main pictures of V7.44
show the whole room, every area in it, so the other areas have no picture of their own any more. Shots from the
style art copy the room from its one art (the outfit standing in the main picture); the words say which area of it
the shot stands in, with that area's light. Shots without the style art describe the area in words.
V7.279 (2026-11-27, user: 场景新增可选的同一场景多角度照片…AI 导演也能选在哪个场景里；按参考照的情况来定，最多 3 个): an area
may again have a picture of its own, an angle of the same place made from the main picture and reference photos in the
library (library.py). Such an area gets its own style art; the other areas keep walking into the main picture.
"""

from pathlib import Path
from typing import NamedTuple

ROOM_IMAGE_DIR = Path(__file__).resolve().parent / 'room_images'
LIBRARY_ROOM_IMAGES: dict[tuple[str, str], Path] = {}
# V7.279: the pictures of areas added as angles in the library, by (style, room, area id).
LIBRARY_AREA_IMAGES: dict[tuple[str, str, str], Path] = {}
# A room has its main picture and at most two more angles.
MAX_ROOM_AREAS = 3
# V7.38: the main pictures were made again (realistic, cinematic). V7.44: three new rooms from the user's reference
# shooting sets, 16:9 4K. Area pictures and style arts made from an earlier main picture are not used any more.
ROOM_IMAGE_VERSION = 3


class RoomArea(NamedTuple):
    id: str
    name: str
    # What is in this area: the director plans its shots from it, shots name it as where they stand in the room's
    # picture (V7.50), and shots without the style art use it as their scene.
    text: str
    # This area's light: shots from the style art keep it in words (the place itself comes from the picture).
    light: str
    # V7.39: what the couple can do here with the room's furniture and things; only the director reads it.
    play: str | None = None
    staging: str = ''
    # True uses `staging` in the style art prompt; False keeps the director's points flow.
    placed: bool = False
    # V7.272 (2026-11-26, user: 其他户外场景 你就根本不要显示 … 背靠身后的墙 … 直接不用): an outdoor place. The shot of a placed
    # outdoor room never gets the studio wording (stand where the outfits stand, at their size, backs to the wall); it
    # takes the outfits and the place from the art and leaves position, size and pose to the director, like every
    # unplaced room. Only placed rooms read it.
    outdoor: bool = False


class Room(NamedTuple):
    id: str
    name: str
    areas: tuple[RoomArea, ...]
    # V7.57: this room's picture was made again after ROOM_IMAGE_VERSION; its arts from the older picture are made
    # again, and the other rooms' arts stay. None: the room's picture is of ROOM_IMAGE_VERSION.
    image_version: int | None = None
    # V7.58: no longer offered for new samples; pictures shot in it still find it (their sets, replays and arts).
    retired: bool = False


# V7.44 (2026-11-05, user: 参考参考照的场景重新生成…关键是真实…现实中能拍到的法式复古风；按这个做①和②): three
# shooting sets of a wedding studio, after the reference photos (参考照/法式复古), with light plaster mottling and
# true white balance (data/style-review/french-scenes/v7-reference-4k).
_FRENCH_COUTURE_ROOMS = (
    Room('tall_window', '高窗纱帘', (
        RoomArea('window', '高窗前',
                 '同一间法式实景拍摄间的主视角：浅暖灰米色的肌理涂料墙，带轻微的斑驳；左墙和中间的墙上各挂着一幅深色木框的小风景画，'
                 '左墙边一张深木半圆边桌，桌上一只玻璃花瓶插着几枝干花，左边缘和墙角是几盆深绿植物；顶上垂着一盏玻璃花瓣吊灯，没有开灯；'
                 '右侧是一扇高大的黑色细金属方格窗，窗外是绿树，窗两侧垂着落地的白色薄纱帘；窗下一张旧木长凳，铺着白色软垫和一个白色靠枕，'
                 '长凳旁一把深色曲木椅；深棕色旧木地板。',
                 '白天的窗光从右侧高窗照进来，带一点暖意，窗边和人物最亮，往左侧和墙角自然变暗。',
                 play='两人并坐在窗下铺软垫的长凳上；新娘坐在曲木椅上、新郎俯身靠近或扶着椅背；新娘撩起纱帘望向窗外，新郎从身后靠近。'),
        RoomArea('bench', '窗下长凳',
                 '同一间拍摄间的窗边：黑色细金属方格高窗占据画面中部，窗外是绿树，窗两侧垂着落地的白色薄纱帘；'
                 '窗下是那张铺白色软垫的旧木长凳和白色靠枕，右边是那把深色曲木椅；浅暖灰米色的肌理涂料墙，带轻微的斑驳；'
                 '深棕色旧木地板，长凳前留出能站两个人的地方。',
                 '白天的窗光从高窗照进来，带一点暖意，纱帘透光，窗边最亮，房间深处自然变暗。',
                 play='新娘侧坐在长凳上，新郎单膝跪地整理她的裙摆；两人隔着纱帘的窗光相望；新娘倚着窗框，新郎站在她面前。'),
        RoomArea('corner', '边桌墙角',
                 '同一间拍摄间的左侧：浅暖灰米色的肌理涂料墙，带轻微的斑驳，墙上挂着一幅深色木框的小风景画；'
                 '墙边那张深木半圆边桌，桌上一只玻璃花瓶插着几枝干花；墙角是几盆高低不同的深绿植物，上方垂着那盏玻璃花瓣吊灯；'
                 '右边缘露出白色纱帘的一角；深棕色旧木地板，边桌前留出能站两个人的地方。',
                 '白天的暖色窗光从画面右侧照来，墙面有柔和的明暗过渡，墙角落在暗部。',
                 play='新娘倚着半圆边桌回头，新郎站在一侧看她；新郎从花瓶里抽出一枝花递给新娘；两人在墙角绿植旁靠近低语。'),
    )),
    Room('piano_corner', '钢琴角', (
        RoomArea('piano', '钢琴前',
                 '同一间法式实景拍摄间的主视角：靠墙一架深棕红色的立式钢琴，琴盖上铺着米白色蕾丝长巾，垂下一角，'
                 '上面放着一对黄铜烛台和米白蜡烛、一只玻璃花瓶插着白色绣球、一个白色小天使摆件；钢琴前一张深色皮面琴凳；'
                 '钢琴上方挂着一面金色雕花框的椭圆镜子，右侧墙上挂着一幅金框的玫瑰静物油画；做旧的暖米色手工灰泥墙，有自然的深浅斑驳，深色木踢脚线；'
                 '左侧是一扇白色木框窗，垂着米白色窗帘，窗前几盆绿植；右边缘一只深色木边柜，柜上一只白瓷花瓶插着白色绣球和一个小铜盒；深棕色木地板。',
                 '下午的窗光从左侧窗户斜斜照进来，带一点暖意，钢琴前最亮，往右侧和墙角自然变暗。',
                 play='两人并坐在琴凳上，新郎弹琴、新娘侧身看他；新娘倚着钢琴，新郎站在琴边；新娘一手搭在琴盖上，新郎在她身后看镜子里的她。'),
        RoomArea('window', '白框窗前',
                 '同一间拍摄间的窗边：一扇白色木框的窗，窗外是绿树，窗两侧垂着米白色窗帘；窗前是几盆高低不同的绿植，'
                 '右边缘露出钢琴和蕾丝长巾的一角；做旧的暖米色手工灰泥墙，有自然的深浅斑驳，深色木踢脚线；深棕色木地板，窗前留出能站两个人的地方。',
                 '下午带一点暖意的窗光从窗户照进来，窗边最亮，房间深处自然变暗。',
                 play='新娘站在窗光里整理手套，新郎在一旁看她；两人倚着窗台说话；新娘撩起窗帘一角向外看，新郎从身后靠近。'),
        RoomArea('cabinet', '油画边柜旁',
                 '同一间拍摄间的右侧：做旧的暖米色手工灰泥墙，有自然的深浅斑驳，墙上挂着那幅金框的玫瑰静物油画；'
                 '画下是那只深色木边柜，柜上一只白瓷花瓶插着白色绣球和一个小铜盒；左边缘露出钢琴和琴凳的一角；'
                 '深棕色木地板，边柜前留出能站两个人的地方。',
                 '下午的暖色窗光从画面左侧照来，墙面和边柜有柔和的明暗，墙角落在暗部。',
                 play='新娘倚着边柜，新郎站在油画旁看她；新郎从花瓶里取一枝绣球为新娘别在发间；两人在边柜前并肩，新娘挽着新郎。'),
    ), image_version=3),  # V7.99: warm aged plaster, side light (french-scenes/v8)
    Room('painting_wall', '油画边柜', (
        RoomArea('cabinet', '油画边柜前',
                 '同一间法式实景拍摄间的主视角：浅米色的肌理涂料墙，带轻微的斑驳；左侧是一扇深色实木拱形双开门，门上是压花玻璃格子窗，'
                 '门框有雕花立柱；中间墙上挂着一幅金色雕花框的黄色花卉油画，画下一张深色木边柜，柜面铺着米白色蕾丝桌布，'
                 '上面放着一个白色石膏胸像、一只白瓷花瓶插着白玫瑰和几个红苹果；右侧一把米白色软垫的法式扶手椅，墙角一盆高高的绿植；'
                 '浅棕色木地板。',
                 '白天的自然光透过拱门的玻璃照进来，加上柔和的补光，房间光线均匀柔和，色温中性略暖。',
                 play='新娘倚着蕾丝边柜，新郎递给她一个红苹果；新娘坐在扶手椅上、新郎倚着椅背俯身；两人在油画前并肩，相视而笑。'),
        RoomArea('door', '拱门前',
                 '同一间拍摄间的拱门前：一扇深色实木拱形双开门占据画面中部，门上是压花玻璃格子窗，透进柔和的天光，门框有雕花立柱；'
                 '浅米色的肌理涂料墙，带轻微的斑驳；右边缘露出蕾丝边柜的一角；浅棕色木地板，门前留出能站两个人的地方。',
                 '白天的光透过门上的压花玻璃照进来，门前稍亮，房间里光线柔和，色温中性略暖。',
                 play='新郎推开一扇门，新娘提着裙摆从门里走进来；新娘倚着拱门门框回头；两人在门前牵手对视。'),
        RoomArea('armchair', '扶手椅墙角',
                 '同一间拍摄间的右侧墙角：那把米白色软垫的法式扶手椅靠墙放着，旁边是一盆高高的绿植，墙角有一道白色的墙柱线脚；'
                 '浅米色的肌理涂料墙，带轻微的斑驳；左边缘露出蕾丝边柜和花卉油画的一角；浅棕色木地板，扶手椅前留出能站两个人的地方。',
                 '白天的光从画面左侧照来，墙角有柔和的明暗，色温中性略暖。',
                 play='新娘坐在扶手椅上，新郎倚着椅臂俯身和她说话；新郎坐着、新娘站在椅后搂着他；新娘侧坐在椅臂上，新郎握着她的手。'),
    )),
)

# V7.53 (2026-11-05, user: 极简主纱这个名字，改成主纱系列，场景图改成6个不同的背景，极简3种，光影三种): six studio
# backdrops for 主纱系列, after the reference photos (参考照/主纱): three plain colours from the 极简系列 sheet and three
# light-and-shadow sets picked from the 光影系列 sheet. A backdrop is a room of one area: the whole set is shot in
# front of it, and the director varies the shots by pose, height and distance instead of by area. V7.54: the
# plays follow the poses of the reference photos.
# V7.184 (2026-11-18, user: 都重做 … 开始 … 可以): 浅灰, 中灰, 奶白, 银白光束 and 水波光纹 are the reference photos with
# the couple removed by Gemini Nano Banana 2.1 (88API, 2K 3:2), then lifted and toned locally to each reference's
# backdrop brightness and warmth (data/style-review/bridal-scenes/v7.182/removal); words follow the new pictures.
_MINIMAL_BRIDAL_ROOMS = (
    Room('light_gray', '浅灰纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块带一点冷调的浅灰色无缝背景纸，从墙面弧形过渡到同色地面，看不到墙角线和接缝；画面里没有任何陈设，人站在背景前，或坐在铺开的裙摆里。',
                 '大面积柔和的光从左侧前方照亮人物，背景是偏亮的浅冷灰，中间略亮、向四周和上方自然渐暗，地面比墙面略亮，人物比背景亮，地面有浅淡的接触阴影，色温中性偏冷，不偏蓝。',
                 play='两人并肩站着看镜头，新娘挽着新郎的手臂；新郎从身后环抱新娘，两人脸颊相贴；新郎为新娘戴上头冠，新娘看镜头笑；新娘坐在铺开的裙摆里，新郎站在她身后俯身贴近。'),
    ), image_version=5),
    Room('mid_gray', '中灰纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块中灰色的无缝背景纸，灰色中性、略带一点暖调，从墙面弧形过渡到同色地面，看不到墙角线和接缝；画面里没有任何陈设，人站在背景前，或坐在铺开的裙摆里。',
                 '大面积柔和的光从左侧前方照亮人物，背景中间偏亮、向四周和上方明显渐暗，四角是更深的暖灰，人物比背景亮，地面有浅淡的接触阴影，色温中性略暖。',
                 play='两人正式并肩看镜头，新娘双手把捧花拿在身前；新郎从身后环抱新娘，新娘回头看他；新郎低头亲吻新娘的额角，新娘闭眼微笑；新娘转过背去回头，露出婚纱的后背和铺开的拖尾，新郎在一旁看她。'),
    ), image_version=5),
    # V7.59 (user: 深灰纯色 我希望是黑色，而不是灰色): pure black, the earlier picture edited by gpt-image-2.5 (2K; the
    # gpt-image-2.6 requests kept passing PPTOKEN's 60-second limit).
    # V7.282: the plays follow the five 黑棚 references, all quiet and close (the playful ones were from the 极简系列 sheet).
    Room('charcoal', '黑色纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块纯黑色的无缝背景纸，从墙面弧形过渡到同色地面，看不到墙角线和接缝；人站的位置身后有一团柔和的暖色光晕，往四周和上方很快暗回纯黑；背景前一把深棕色的简洁木椅，'
                 '画面里没有其他陈设。',
                 '一盏暖色的大柔光像聚光一样从左侧前方照亮人物，光落在人身上和身后的背景上、往四周很快变暗，人身后的背景有一团柔和的暖色光晕，边缘暗回纯黑，白纱和人物的轮廓从黑色里清楚地分出来，像电影画面；肤色和白纱是温暖干净的颜色，不发黄。',
                 play='这块背景的镜头偏安静亲密，两人多不看镜头。新郎坐在木椅上，新娘倚在他身旁托腮看镜头；新郎从身后拥着新娘，低头靠在她发间，'
                      '新娘低头，双手搭在他环在身前的手臂上；新娘挽着新郎的手臂，新郎低头看她，新娘垂眼浅笑；新娘转过背去露出婚纱的后背，侧过头回望，'
                      '新郎从正面抱着她，闭眼把下巴靠在她肩上；两人面对面贴得很近，像要亲吻，新娘的手贴在新郎胸口。'),
    ), image_version=4),  # V7.106: a soft warm glow where the couple stands (bridal-scenes/v3)
    # V7.124 (2026-11-16, user: 主纱能新增奶白场景吗？): a plain milk-white backdrop, also for welcome-board sets
    # (V7.122). Made from words (gpt-image-2.5-sunburst, 2K 3:2), then toned down by hand: saturation ×0.72 and
    # brightness ×0.93, the centre V≈91 instead of 98, so the white gown stays brighter than the paper
    # (data/style-review/bridal-scenes-cream/v1).
    Room('cream', '奶白纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块奶白色的无缝背景纸，白里带一点暖，像牛奶的颜色，从墙面弧形过渡到同色地面，看不到墙角线和接缝；画面里没有任何陈设，人站在背景前，或坐在铺开的裙摆里。',
                 '明亮柔和的大面积光从左侧前方照亮人物和背景，背景是明亮的暖调奶白，中间最亮、向四周和上方轻轻渐暗；白纱和背景都很亮，白纱靠褶皱和裙身的柔和阴影与背景分开，不过曝；地面有浅淡的接触阴影，奶白是干净的暖白，不发黄。',
                 play='两人并肩站着看镜头，新娘挽着新郎的手臂；新郎从身后环抱新娘，两人脸颊相贴；新娘歪头靠在新郎肩上，举起捧花笑；新郎低头看新娘，新娘看镜头浅笑。'),
    ), image_version=6),
    # V7.185 (2026-11-18, user: 没有那种白色的场景吗？… 两个都做): 奶白纯色 made again from 4650c02d (the V7.184 picture
    # was warm greige, not milk white) and a new neutral 纯白 from 174adda0, both with the couple removed by Gemini and
    # toned locally to the references (211 / +13.6 and 220 / +0.4 at the top of the backdrop).
    Room('pure_white', '纯白', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块纯白色的无缝背景纸，白色中性、干净明亮，从墙面弧形过渡到同色地面，看不到墙角线和接缝；画面里没有任何陈设，人站在背景前，或坐在铺开的裙摆里。',
                 '明亮柔和的大面积光从左侧前方照亮人物和背景，背景是明亮的中性纯白，中间最亮、向四周和上方轻轻渐暗成很浅的灰白；白纱和背景都很亮，白纱靠褶皱和裙身的柔和阴影与背景分开，不过曝，黑色礼服保留驳领层次；地面有浅淡的接触阴影，色温中性，不偏黄、不偏蓝。',
                 play='两人并肩站着看镜头，新娘双手把捧花拿在身前；新郎从身后环抱新娘，两人脸颊相贴；新郎望着新娘，新娘看镜头笑；新娘提起裙摆转身，新郎牵着她的手。'),
    ), image_version=5),
    # V7.58 (user: 缎面光带 我们的参考图根本没有这个东西…丑): the reference's backdrop is a pale silver-white with only a
    # faint blurred sheen; the old words made a heavy shiny drape the main thing. Made again after it (2K).
    Room('satin_light', '银白光束', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块浅冷灰色的无缝背景，从墙面弧形过渡到同色地面，看不到墙角线和接缝；一道明亮的斜向光带从左上方照进来，落在背景和地面上；画面里没有任何陈设。',
                 '一道明亮的硬光从画面左上方斜照进来，在背景和地面上形成一条边缘清楚的亮光带，照亮人物，人物的影子清楚地投在身后的背景上；光带之外是中等明度的冷灰，向四周渐暗，色温中性偏冷，不偏蓝。',
                 play='新娘站在斜光带里，裙摆被光照亮，新郎在光带边上看她；新郎低头亲吻新娘的额角，新娘闭眼微笑；两人在光带里额头相抵；新娘坐在铺开的裙摆里，新郎站在身后。'),
    ), image_version=5),
    Room('window_beam', '斜窗光束', (
        RoomArea('backdrop', '背景前',
                 '影棚里一面干净的浅米白色墙面，在画面右侧转成一个墙角，墙面直接接到浅色木地板，没有踢脚线；墙上和地上落着从画外高窗照进来的几道宽宽的'
                 '斜向光束，空气里能看到淡淡的光柱；画面里没有其他陈设。',
                 '明亮的阳光从画面左上方的高窗斜照进来，光束边缘柔和，照亮人物，人物的影子清楚地投在身后的墙上；墙面亮部是干净的暖白、暗部是柔和的浅米灰，不偏粉，白平衡准确，不发黄。',
                 play='两人在光束里牵手共舞，新娘举着花束转身；两人倚着墙并肩，新娘歪头靠向新郎；新娘抬手迎着光，新郎在一旁看她笑；新郎捧起新娘的手。'),
    ), image_version=4),  # V7.57 (user: 墙壁不要有踢脚线): the picture without the baseboard
    Room('water_ripple', '水波光纹', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块暖灰白色的无缝背景，从墙面弧形过渡到同色地面，看不到墙角线和接缝；背景中间和地面上投着流动的水波纹光影，像阳光透过水面落下的光纹；画面里没有任何陈设。',
                 '柔和的主光从左侧前方照亮人物，背景中间的水波光纹明亮清晰，向四周渐渐变淡，背景向四周和上方自然渐暗；整体是干净的暖灰白，白平衡准确，不发黄。',
                 play='新娘的长拖尾在地面的光纹里铺开，两人并肩站在中央，新娘挽着新郎的手臂；新郎从身后轻抱新娘；两人牵着手慢慢走向镜头；新郎低头看新娘，新娘看镜头浅笑。'),
    ), image_version=5),
)

# V7.58 (2026-11-05, user: 参考这种的参考照\法式复古\15722157…，我希望法式复古的3张场景图要有明显的区别；红墙那个不要用…
# 钢琴角的图还能用): the three rooms were the same beige plaster room with different furniture. Kept: 钢琴角. New, after
# rows 2 and 3 of that reference sheet (style followed, not copied): a dark green room of hanging ferns and candles, and
# a bright hall of carved wooden doors and a tall window. 高窗纱帘 and 油画边柜 are retired.
_GREEN_WALL = Room('green_wall', '绿植老墙', (
    RoomArea('greenery', '绿植墙前',
             '同一间法式复古拍摄间的主视角：带橄榄调的灰绿色手工肌理老墙，有深浅不一的斑驳；画面左侧和上方是大片从高处垂落的深绿蕨类、'
             '常春藤和藤蔓，夹着白色小花，像一道绿植帘幕，墙脚有几丛高低错落的蕨类和白色绣球；左侧绿植前立着一座黄铜水晶落地烛台，点着白蜡烛；'
             '顶上垂着一盏点亮的水晶吊灯；画面右侧是一扇敞开的深色实木门框，门里是一间更暗的小房间和一只深色木柜；'
             '地上铺着深红与墨黑花纹的复古波斯地毯，地毯外是深色木地板；墙前和地毯中央留出能站两个人的地方。',
             '偏暗的复古室内氛围，一束柔和的光从画面左前方照来，照亮墙面中部和地毯中央，墙上落着斜斜的窗格光影；烛光和吊灯是暖色的小点光，'
             '房间四周和门里自然沉入暗部；白平衡准确，不发黄。',
             play='新娘站在垂落的蕨类前低头整理头纱，新郎在一旁看她；两人在地毯中央相拥，拖尾铺在地毯上；新郎牵着新娘从敞开的门里走出来。'),
    RoomArea('candles', '烛台花丛旁',
             '同一间拍摄间的左侧：茂密的蕨类、藤蔓和白色小花从上方垂落到地面，前面立着那座黄铜水晶落地烛台，点着白蜡烛；'
             '背后是灰绿色的斑驳老墙，地上是复古波斯地毯的一角；烛台旁留出能站两个人的地方。',
             '柔和的光从画面左前方照来，烛光在绿植间形成暖色的小亮点，绿植深处保留暗部；白平衡准确，不发黄。',
             play='新娘半身侧对烛台，低头看手里的捧花，新郎从身后靠近；新郎为新娘别上一朵白色小花；两人隔着烛光相视而笑。'),
    RoomArea('doorway', '木门前',
             '同一间拍摄间的右侧：一扇敞开的深色实木门框，门里是一间更暗的小房间，隐约能看到深色木柜和一瓶花；'
             '门边是灰绿色的斑驳老墙和一丛蕨类，地上是复古波斯地毯的边缘和深色木地板；门前留出能站两个人的地方。',
             '房间的柔光从画面左侧照到门前，门里自然沉入暗部，门框的深色木头保留细节；白平衡准确，不发黄。',
             play='新娘倚着门框回头，新郎站在门里看她；新郎推开门，新娘提着裙摆走进来；两人在门前并肩，新娘挽着新郎。'),
))
_WOOD_DOOR = Room('wood_door', '木门窗厅', (
    RoomArea('hall', '木门窗厅',
             '同一间法式复古拍摄间的主视角：米白色的手工肌理老墙，有轻微的斑驳；画面左侧是一对高大的深棕色实木双开门，门板有立体的几何雕花，'
             '一扇门半开着，门里能看到一段深色木楼梯；两扇门之间的墙角一只深色雕花木花架上，铜色陶罐里插着一大束向上散开的枯枝；'
             '画面右侧是一扇高大的深色木框落地窗，窗外是明亮的绿树；窗边一张深色小圆木桌，桌上一瓶干花和两本书，旁边一把深色曲木椅；'
             '深色旧木地板，房间中央留出能站两个人、铺开拖尾的空地。',
             '白天的窗光从右侧落地窗照进来，带一点暖意，地板上落着窗格的光斑，窗边和人物最亮，木门一侧和房间深处自然变暗，深色木头保留细节；'
             '白平衡准确，不发黄。',
             play='两人站在房间中央，拖尾在木地板上铺开；新郎从半开的木门里探身，新娘回头看他笑；新娘坐在窗边的曲木椅上，新郎倚着小圆桌和她说话。'),
    RoomArea('doors', '雕花木门前',
             '同一间拍摄间的左侧：那对高大的深棕色雕花实木双开门，一扇半开，门里是深色木楼梯；门边是米白色的斑驳老墙，'
             '墙角是插着枯枝的深色木花架；深色旧木地板，门前留出能站两个人的地方。',
             '窗光从画面右侧照来，门板的雕花有清楚的明暗，门里稍暗；白平衡准确，不发黄。',
             play='新郎推开一扇门，新娘提着裙摆从门里走出来；新娘倚着门板回眸，新郎站在一旁；两人站在门前，新郎为新娘整理头纱。'),
    RoomArea('window', '落地窗边',
             '同一间拍摄间的右侧：高大的深色木框落地窗，窗外是明亮的绿树；窗边那张深色小圆木桌，桌上一瓶干花和两本书，旁边那把深色曲木椅；'
             '深色旧木地板上落着窗格的光斑；窗前留出能站两个人的地方。',
             '明亮的窗光从窗户照进来，窗边最亮，人物侧面受光，地板上有窗格光斑；白平衡准确，不发黄。',
             play='新娘坐在曲木椅上望向窗外，新郎站在她身后；两人在窗前相对而立，窗光勾出轮廓；新娘翻开桌上的书，新郎俯身靠近一起看。'),
), image_version=4)  # 2026-11-14: the broken window frame repaired by two edits (fix-20261114), 3:2 2K
# V7.107 (2026-11-13, user: 开始吧 … 可以): an afternoon-tea corner after 参考照/法式复古 3 and 26 (a lace-covered
# round table and floral china before a wall of wood-framed windows, warm wainscot), 3:2 2K
# (data/style-review/french-scenes/v9-tea). The 午后茶叙 room retired in V7.44 was a different, older picture.
_TEA_TABLE = Room('tea_table', '午后茶桌', (
    RoomArea('table', '茶桌窗前',
             '同一间法式复古拍摄间的主视角：正面墙是一整排高大的深棕色木框格子窗，窗外是被阳光照亮的茂密绿树；'
             '窗两侧各垂着一幅半透明的白色纱帘，用纱带松松地拢在两边；窗台以下是暖棕色的实木护墙板，有简洁的方框线脚；'
             '画面偏左是一张铺着及地象牙白法式蕾丝桌布的小圆桌，桌上一套白底小碎花的骨瓷茶具和一只插着白色百合的奶白色瓷壶，'
             '桌两边各一把深色曲木靠背椅；顶上垂着一盏黑色铁艺烛台吊灯，烛形灯泡亮着暖光；深色旧木地板，茶桌右侧留出能站两个人、'
             '铺开拖尾的空地。',
             '下午的阳光从身后的大窗照进来，窗外的绿树带着暖色的光斑，白纱帘透光，地板上落着窗格的光斑；室内的光带一点暖意，'
             '茶桌和人物最亮，房间两侧和墙角自然变暗，深色木头保留细节；白平衡准确，不发黄。',
             play='两人对坐在茶桌两边，新郎端着茶杯看新娘，新娘托着茶碟低头浅笑；新娘坐在曲木椅上，拖尾铺在木地板上，新郎站在椅后俯身靠近；'
                  '新郎为新娘倒茶，新娘抬头看他。'),
    RoomArea('chairs', '蕾丝茶桌旁',
             '同一间拍摄间的茶桌近处：铺着及地象牙白法式蕾丝桌布的小圆桌，桌上的碎花骨瓷茶壶、茶杯和插着白色百合的奶白色瓷壶清楚可见；'
             '桌边是两把深色曲木靠背椅；背后是暖棕色的实木护墙板和窗下透进来的绿意，一侧垂着白纱帘；深色旧木地板，'
             '桌边留出能站两个人的地方。',
             '窗光从身后和侧上方照到桌面，蕾丝桌布和瓷器有柔和的高光，人物朝窗的一侧更亮，桌下和墙角自然变暗；白平衡准确，不发黄。',
             play='新娘侧坐在曲木椅上，一手搭着桌沿，新郎半蹲在她身旁；新娘端起茶杯看向镜头，新郎在对面托腮看她；'
                  '两人隔着桌上的百合相视而笑。'),
    RoomArea('curtain', '纱帘窗边',
             '同一间拍摄间的右侧：高大的深棕色木框格子窗，窗外是被阳光照亮的绿树，窗边垂着拢起的白色半透明纱帘；'
             '窗下是暖棕色的实木护墙板，深色旧木地板上落着窗格的光斑；窗前留出能站两个人的地方。',
             '阳光从窗外照进来，纱帘透光，窗边最亮，人物侧面受光、轮廓有一道柔和的亮边，房间深处自然变暗；白平衡准确，不发黄。',
             play='新娘撩起纱帘望向窗外，新郎从身后靠近；两人在窗前相对而立，窗光勾出轮廓；新郎牵着新娘从茶桌走向窗边，拖尾在地板上铺开。'),
))
_tall_window, _piano_corner, _painting_wall = _FRENCH_COUTURE_ROOMS
# V7.77 (2026-11-08): offer the user's 01_tall_window.png again using its existing main picture and areas.
_FRENCH_COUTURE_ROOMS = (_piano_corner, _GREEN_WALL, _WOOD_DOOR,
                         _tall_window, _TEA_TABLE, _painting_wall._replace(retired=True))
# V7.153 (2026-11-17, user: 开始法式复古，参考参考照\法式复古 … 开始吧 … 开始吧): every 法式复古 room made again or new by
# Gemini Nano Banana 2.1, one cleaned reference each from 参考照/法式复古 (data/style-review/french-scenes/v10). The old
# rooms were empty rooms with a few pieces and a large bare floor; the references are full sets (carved cabinets of
# china, a mantel, a stone alcove, dark wood windows under a crystal chandelier) with people right against them.
# 钢琴角, 绿植老墙 and 午后茶桌 keep their ids and areas with new pictures and words; 木门窗厅 and 高窗纱帘 retired.
_PIANO_CORNER_V10 = Room('piano_corner', '钢琴角', (
    RoomArea('piano', '钢琴旁',
             '简洁的法式旧琴房：浅灰米色手工灰泥墙有自然深浅和细微抹痕，但不脏、不剥落；深色旧木护墙板和木地板。画面左侧是一扇窄木框窗，挂着半透纱帘，窗边一盆自然生长的绿植；一架深红褐色立式钢琴靠墙立在画面中间，琴顶到人的胸口，琴盖合上，只留一本乐谱；琴前一张朴素的深木琴凳，钢琴右上方的墙上仅一幅小幅古典静物画。不挂蕾丝、不摆烛台、雕像、花瓶或成排装饰。人站在钢琴右边，一手搭在琴顶上，或坐在琴凳上，房间有真实纵深。',
             '室内整体偏暗，柔和的自然侧光从左边窗户进入，只照亮人物和钢琴的一侧；墙面、钢琴另一侧和房间深处自然落入暗部，细节仍可辨认。窗户不过曝，不用顶光或均匀补光；色温暖中性，不发黄。',
             play='新娘坐在琴凳边，新郎站在她身侧；新娘轻触合起的琴盖，新郎在旁看她；两人靠着有自然肌理的旧墙并肩而立；新郎站在琴边，新娘回头看他。'),
    RoomArea('window', '绿植窗边',
             '同一间旧琴房的左侧：一扇窄木框窗挂着简单的半透纱帘，窗边只有一盆自然生长的绿植；右侧远处露出立式钢琴一角。浅灰米色手工灰泥墙、深色木护墙板和旧木地板连续延伸，空间简洁、有真实进深。',
             '窗外亮度受控，柔和侧光只落在窗边和人物一侧；墙角与房间深处保持暗部层次，不把整间房照亮。',
             play='新娘站在窗边轻触纱帘，新郎在稍暗处看她；两人靠近窗边低声交谈；新娘从窗边回身望向新郎。'),
    RoomArea('cabinet', '肖像墙边',
             '同一间旧琴房的右侧：浅灰米色手工灰泥墙上只有一幅小幅古典静物画，下方是深色木护墙板；左边缘隐约露出钢琴侧面。深色木地板从前景延伸至墙边，墙面保留细微纹理，不增加多余摆件。',
             '侧窗光从左边掠过墙面，画框和人物一侧有柔和亮部，右侧墙角自然变暗；不过曝、不做平光。',
             play='两人并肩靠近旧墙，新娘挽着新郎；新娘单人侧身站在墙边，拖尾自然落在木地板上；新郎站在琴边看向新娘。'),
), image_version=4)
_WINDOW_HALL_V10 = Room('window_hall', '木窗吊灯厅', (
    RoomArea('window', '木窗边',
             '安静的法式旧宅窗边：一扇高大的深棕色木框格子窗在画面左侧三分之一处，窗台到人的腰部，窗框高过人头，旁边是浅灰米色手工灰泥墙和深色木护墙板，右侧一道门洞通向更暗的里间；窗下只有一张朴素的窄木凳，人站在窗前倚着窗框或搭着窗台。墙面不挂大型装饰，窗边不堆绿植或桌面摆件。画面上缘可见一盏小型旧黄铜吊灯，灯泡关闭，只作次要细节。深色旧木地板，窗和墙的前后关系清楚。',
             '整体曝光偏暗，柔和窗光从左侧进入，在木窗框和人物一侧形成有限的亮部；墙面、木凳和房间深处保持暗而有细节。吊灯不发光，窗外不泛白，不出现强烈光斑或均匀补光；暖中性色温。',
             play='两人在窗边安静交谈；新娘倚着窗框望向室内，新郎站在稍暗处看她；两人靠着木护墙板并肩站立；新郎轻扶新娘的手，两人停在窗边。'),
), image_version=4)
_CHINA_CABINET_V10 = Room('china_cabinet', '古董餐柜', (
    RoomArea('cabinet', '餐柜前',
             '法式庄园小厅：画面右侧是一座高大的深色雕花木餐柜，上半部的开放层板上整齐摆着青花瓷盘，下半部是雕花柜门，柜上放着一个金色小相框和一瓶干花；画面中间和左侧是一面浅米色的斑驳灰泥墙，墙前左侧有一只白色石膏花瓶，插着粉色和橙色的小花枝；深色旧木地板。人站或坐在餐柜前，紧挨着餐柜和墙，新娘的拖尾铺在地板上。',
             '柔和的窗光从左侧照来，灰泥墙和餐柜前人站的位置明亮，餐柜的层板深处和画面右侧是深暖褐色的暗部，青花瓷盘有柔和的反光；明暗有层次；色温中性偏暖，墙面不发黄。',
             play='新娘坐在餐柜前，蓬裙铺开，新郎站在她身旁看向窗光；两人并肩站在餐柜前看镜头，新娘挽着新郎；新娘倚着餐柜回头笑，新郎站在花瓶旁看她；新郎从花瓶里抽出一枝小花递给新娘。'),
))
_ARCH_ALCOVE_V10 = Room('arch_alcove', '拱形壁龛', (
    RoomArea('alcove', '拱门里',
             '法式复古拍摄间：暖米色斑驳灰泥墙上有一座做旧的米白色石砌拱形门洞，门洞右侧是方形石柱；门洞里是一扇深棕色的旧木门；门洞左侧从上到下垂着一大串白色兰花、白色绣球和蕨类，一直垂到地面，右侧石柱脚下也有一丛白花和绿叶；门洞上方挂着一盏点亮的白色复古小吊灯；浅灰色石材地面。人站在门洞里、木门前，左右两侧是花。',
             '温暖的光从左上方照进来，照亮门洞里人站的位置和左侧的白花，吊灯是暖色的光点，门洞两侧的墙面和画面四角渐渐变暗，有清楚的明暗层次；色温暖但不发黄。',
             play='新娘单人站在拱门里，捧花在胸前，拖尾铺在石地上，侧身看镜头；两人并肩站在木门前看镜头；新郎推开木门，新娘提着裙摆从门里走出来；新娘倚着石柱回头，新郎站在花旁看她；两人在拱门下额头相抵。'),
))
_FIREPLACE_V10 = Room('fireplace', '壁炉台', (
    RoomArea('mantel', '壁炉旁',
             '法式小客厅：一座深墨绿色的木质壁炉靠墙立在画面左侧三分之一处，壁炉台到人的胸口，台上放着一大盆垂下来的蕨类、绿叶和几枝橙红色小花；墙面是浅灰绿色的斑驳灰泥墙，墙上落着窗外树叶的影子；画面上方垂下一盏黑色铁艺烛台吊灯；画面右侧墙前是一只齐腰高的深色木边柜，柜上一只插着绿枝的陶罐和几本旧书，柜旁一把灰色布面的木扶手椅和两只藤编篮；深色木地板。人站在壁炉右边，一手搭在壁炉台上，或站在边柜旁、坐在扶手椅上。',
             '阳光从右侧窗外斜照进来，在墙上投下清楚的树叶影子，壁炉前和人站的位置在光里，人身后的墙上落着清楚的人影；壁炉膛内、壁炉侧面和画面左边缘是深暗部，墙面从亮到暗自然过渡；色温中性，墙面是灰绿色，不发黄。',
             play='两人分开半步站在壁炉两侧，新郎看着新娘，新娘看镜头；新娘倚着壁炉台，新郎站在她身前；新娘单人侧身站在壁炉旁，拖尾在地板上铺开；新郎靠着边柜，新娘走向他；新娘坐在扶手椅上，新郎倚着边柜看她。'),
))
_GREEN_WALL_V10 = Room('green_wall', '绿植老墙', (
    RoomArea('greenery', '绿植拱线前',
             '法式复古拍摄间的主视角：暖米色的斑驳灰泥墙上有一道细细的半圆形拱线，墙前左右两侧是两大丛高高低低的绿植和细长枝条，有蕨类、细枝藤蔓和白色、粉色、紫色、橙色的小野花，枝条向上伸到拱线；顶上露出一盏小水晶吊灯；深色木地板。人站在两丛绿植中间，紧贴着墙，枝叶在身边。',
             '柔和的暖光从左上方照来，墙面中间和人站的位置最亮，墙面向四角渐渐暗成暖褐色，绿植深处是深绿暗部，明暗有层次；色温暖但不发黄。',
             play='两人并肩站在两丛绿植中间看镜头，新娘挽着新郎的手臂；新娘单人站在拱线下，侧身回头，拖尾铺在地板上；新郎从身后环住新娘，两人看向有光的一侧；新娘低头闻手里的捧花，新郎在一旁看她。'),
    RoomArea('candles', '左侧花丛旁',
             '同一面墙的左侧：那一大丛蕨类、细枝和小野花，背后是暖米色的斑驳灰泥墙；人站在花丛旁，枝叶在身边。',
             '暖光从左上方照来，花丛边缘被照亮，深处保留暗部；色温暖但不发黄。',
             play='新娘半身侧对花丛，低头看捧花，新郎从身后靠近；新郎为新娘别上一朵小花；两人隔着枝叶相视而笑。'),
    RoomArea('doorway', '右侧花丛旁',
             '同一面墙的右侧：那一大丛高高低低的绿植和橙色、粉色小花，背后是暖米色的斑驳灰泥墙；人站在花丛旁，紧挨着墙。',
             '暖光从左侧照来，墙面右侧渐暗，花丛深处是深绿暗部；色温暖但不发黄。',
             play='新娘倚着墙回头，新郎站在花丛边看她；两人并肩站在花丛旁，新娘挽着新郎；新郎牵起新娘的手轻吻手背。'),
), image_version=4)
_TEA_TABLE_V10 = Room('tea_table', '旧墙木椅间', (
    RoomArea('table', '旧墙前',
             '简洁的法式旧宅一角：浅灰米色手工灰泥墙有轻微自然斑驳，墙下是深色旧木护墙板；画面左侧露出一扇窄窄的深色木框窗，挂着半透纱帘，画面中间偏右靠墙放一把线条简洁的旧木椅，椅背到人的腰部。墙上只有一幅小幅静物画，不摆餐桌、茶具、花束、吊灯或成组装饰。深色旧木地板从前景延伸到墙边，人坐在木椅上或站在木椅旁扶着椅背，环境有真实纵深。',
             '室内保持低亮度，柔和侧窗光落在墙面局部和人物一侧，木地板与护墙板保留暗部细节；无直射强光、无过曝窗户、无平均铺满全屋的亮光。色温暖中性，灰泥、木材和织物保留真实相机质感。',
             play='新娘坐在旧木椅边缘，新郎站在她身侧；两人靠着灰泥墙安静相视；新娘站在窗边，新郎在暗一些的墙边回望；两人并肩站在木椅旁。'),
    RoomArea('chairs', '木椅边',
             '同一处旧墙木椅间：一把旧木椅靠着浅灰米色手工灰泥墙，深色护墙板和木地板形成清楚的交界；画面边缘仅露出窄木窗，不出现桌面、茶具、花瓶或额外家具。',
             '侧窗光只照亮墙面和人物的一侧，墙角与椅子下方自然变暗，保留空间层次。',
             play='新娘坐在木椅上，新郎俯身靠近；新娘扶着椅背站起，新郎牵住她的手；两人并肩靠近旧墙。'),
    RoomArea('curtain', '窄窗边',
             '同一处旧墙木椅间的窄窗边：深色木框窄窗和简单的半透纱帘，浅灰米色灰泥墙与深木护墙板延伸到画面深处；窗旁没有桌子和成组摆件。',
             '窗外不过曝，柔和侧光在纱帘和人物轮廓上留下微弱亮边，房间其余部分保持低亮度。',
             play='新娘轻触纱帘望向窗外，新郎站在她身后；两人在窄窗旁轻声交谈；新娘从窗边转身看向新郎。'),
), image_version=4)
_FRENCH_COUTURE_ROOMS = (_PIANO_CORNER_V10, _WINDOW_HALL_V10, _CHINA_CABINET_V10, _ARCH_ALCOVE_V10, _FIREPLACE_V10, _GREEN_WALL_V10, _TEA_TABLE_V10,
                         _WOOD_DOOR._replace(retired=True), _tall_window._replace(retired=True),
                         _painting_wall._replace(retired=True))
# V7.191: the 法式复古 arts keep the scene's exposure now (prompts.STYLE_ART_COMBINE_EXPOSURE), so every active room's
# picture version goes up by one and its arts are made again the next time a shot needs them. The pictures are the same.
_FRENCH_COUTURE_ROOMS = tuple(room if room.retired else room._replace(image_version=(room.image_version or ROOM_IMAGE_VERSION) + 1)
                              for room in _FRENCH_COUTURE_ROOMS)
# V7.193: the 法式复古 arts stand the outfits against the walls and furniture and cast the scene's hard-light shadows
# (prompts.STYLE_ART_COMBINE_STAGING), so the active rooms' versions go up by one again; the pictures are the same.
_FRENCH_COUTURE_ROOMS = tuple(room if room.retired else room._replace(image_version=room.image_version + 1)
                              for room in _FRENCH_COUTURE_ROOMS)
# V7.211 (2026-11-23): new pictures (interaction-scenes-v7.211). 钢琴角, 木窗吊灯厅 and 旧墙木椅间 finally get the plain,
# darker sets the user asked for on 11-19 (场景我希望简洁一点，光线不要太亮…钢琴，吊灯，餐桌要重做), whose words changed then
# without new pictures; 壁炉台 moves the mantel off the frame edge. Each has a standing spot right beside a waist-high piece.
_REDONE_V7_211 = {'piano_corner', 'window_hall', 'tea_table', 'fireplace'}
_FRENCH_COUTURE_ROOMS = tuple(room._replace(image_version=room.image_version + 1) if room.id in _REDONE_V7_211 and not room.retired else room
                              for room in _FRENCH_COUTURE_ROOMS)

# V7.62 (2026-11-05, user: 现在做森系的，先弄场景图，弄3个吧，参考 参考照/森系 和 58eedb1c…; 三张都可以): three outdoor
# places for 森系胶片 after the forest reference photos (style followed, not copied), 3:2 2K
# (data/style-review/forest-scenes/v1): a lawn at a forest edge, a clearing among tall trunks, a lake shore with a
# row of leaning trees.
_FOREST_FILM_ROOMS = (
    Room('forest_lawn', '林缘草坪', (
        RoomArea('lawn', '草坪中央',
                 '森系外景地的主视角：一大片修剪平整、平缓开阔的鲜绿草坪，草坪尽头是一道茂密的林缘，阔叶树和几棵高高的松树高低错落，'
                 '树冠从翠绿到墨绿有层次，林缘下是一排整齐的低矮灌木；上方露出一小块明亮的蓝天和几朵白云；草坪中央留出能站两个人、铺开拖尾的空地。',
                 '夏天下午的阳光从画面右后方斜照过来，穿过树叶在草坪上落下明亮的光斑和柔和的树影，树冠边缘被逆光勾亮；'
                 '前景承接天空的散射光，明亮通透，树林深处保留深绿的暗部；白平衡准确，不发黄。',
                 play='两人牵手朝镜头跑来，新娘提着裙摆大笑；新郎把新娘拦腰抱起转圈；两人并肩站在草坪中央看镜头；新郎单膝跪地向新娘递上捧花。'),
        RoomArea('treeline', '林缘树下',
                 '同一片草坪靠近林缘的一侧：身后是那排整齐的低矮灌木和高大树干，树冠在画面上方连成深绿的一片；脚下是平整的草坪，'
                 '树下留出能站两个人的地方。',
                 '阳光从画面右后方穿过树叶，树下是斑驳的光影，人物侧后方有亮边，正面承接天空的柔和散射光；白平衡准确，不发黄。',
                 play='新娘倚着树干回头笑，新郎站在一旁看她；两人在树下额头相抵、闭眼微笑；新郎从身后环抱新娘，两人脸贴脸看镜头；新郎为新娘扶正头上的花环或头饰。'),
        RoomArea('dapple', '树影光斑',
                 '同一片草坪的前景：草地上交错着明亮的光斑和柔和的树影，远处是那道深绿林缘；草地平整干净，四周开阔。',
                 '午后阳光从画面右后方斜照，草地亮暗交错，人物被侧后方的阳光勾出轮廓；白平衡准确，不发黄。',
                 play='新娘挽着新郎的手臂，两人在光斑里慢慢走向镜头；新娘仰头大笑，新郎看着她笑；两人并肩坐在草地上，新娘靠在新郎肩上，从背后拍；鼻尖相碰的近景，前景是虚化的草叶。'),
    )),
    Room('forest_clearing', '林间空地', (
        RoomArea('clearing', '林间空地',
                 '森系外景地的主视角：一片高大笔直的树林，几十根红褐色的树干前后错落排开，近处粗、远处细，纵深清楚，树冠在上方连成一片深绿；'
                 '林下围着一丛丛蕨类和低矮的绿色灌木；中间是一块平整干净的短草空地，左右两边各有一根粗大的树干，空地上留出能站两个人、铺开拖尾的地方。',
                 '午后的阳光从画面左上方穿过树冠缝隙，在空地、几根树干和蕨叶上落下少量明亮的光斑，空地光线柔和明亮；'
                 '树林深处保留深绿和墨绿的暗部，安静幽深；白平衡准确，不发黄。',
                 play='两人并肩站在空地中央，新娘挽着新郎的手臂，端庄地看镜头；新郎牵着新娘从林子深处走出来；两人相拥，新娘把脸靠在新郎胸前。'),
        RoomArea('trunk', '大树干旁',
                 '同一片树林里那根最粗的红褐色树干旁：树皮纹理清楚，树脚有一丛蕨类，身后是层层排开的树干和深绿林子；'
                 '脚下是短草空地，树旁留出能站两个人的地方。',
                 '树冠缝隙的阳光落在树干和人物肩头，形成少量光斑，身后的树林渐渐变暗；白平衡准确，不发黄。',
                 play='新娘倚着粗大的树干，新郎一手撑在树上俯身看她；新娘从树后探出头笑，新郎在一旁回头；两人背靠同一棵树干侧脸相望；新郎亲吻新娘的额角，新娘闭眼微笑。'),
        RoomArea('ferns', '蕨丛林边',
                 '同一片树林的边缘：空地旁是一丛丛低矮的蕨类和绿色灌木，几根细高的树干立在蕨丛间，远处林子幽深；'
                 '脚下是平整的短草，蕨丛前留出能站两个人的地方。',
                 '少量阳光从左上方照到蕨叶和人物的头发，周围保持柔和的深绿暗部；白平衡准确，不发黄。',
                 play='新娘站在蕨丛前低头看捧花，新郎从身后靠近；隔着前景虚化的蕨叶拍两人的半身；新郎为新娘整理裙摆，新娘看着他笑；两人在林边牵手回望镜头。'),
    )),
    Room('lake_shore', '湖畔树岸', (
        RoomArea('shore', '湖岸草坡',
                 '森系外景地的主视角：左边是一片平静宽阔的湖，水面清澈，倒映着天空和对岸；对岸是连绵的低山和茂密的绿树林，远处带一点空气感；'
                 '右边是湖岸的一片缓坡草地，草短而整齐，草地边上一排细高的树，树干微微斜向湖面，树冠在画面右上方伸展开；'
                 '岸边干净整齐，草坡上留出能站两个人、铺开拖尾的空地。',
                 '薄云的白天，柔和明亮的天空散射光，没有强烈的阳光和硬阴影，树下有淡淡的树影，湖面反着天光，比岸边略亮；'
                 '整体是清冷通透的青绿色调，白平衡准确，不发黄。',
                 play='两人沿湖岸慢慢走，新娘的裙摆铺在草坡上；新郎从身后环抱新娘，两人一起望向湖面；新郎把新娘抱起来，新娘搂着他的脖子笑。'),
        RoomArea('trees', '斜树下',
                 '同一片湖岸那排斜向湖面的细高树下：几根树干从草坡斜伸出去，枝叶在头顶形成一片绿色的树冠，透过树干能看到湖面和对岸的山林；'
                 '脚下是整齐的草地，树下留出能站两个人的地方。',
                 '柔和的天光透过树叶，树下光线略暗、均匀，没有硬阴影，湖面在背景里明亮；白平衡准确，不发黄。',
                 play='新娘倚着斜伸的树干，新郎站在她面前；两人在树下牵手，一前一后走向湖边；鼻尖相碰的近景，背景是虚化的湖面；新郎扶着树干俯身和新娘说话。'),
        RoomArea('water', '水边',
                 '同一片湖的岸边：脚下是紧挨湖面的整齐草地，身前是平静的湖水和对岸连绵的山林，岸边只有很少的水草，干净无杂物；'
                 '水边留出能站两个人的地方。',
                 '柔和明亮的天空散射光，湖面反光，人物正面受光均匀；清冷通透的青绿色调，白平衡准确，不发黄。',
                 play='两人背对镜头站在水边看湖，新娘把头靠在新郎肩上；新娘回头望向镜头，新郎牵着她的手；两人在水边并肩看镜头浅笑；新娘提着裙摆沿水边走，裙摆被微风吹起。'),
    )),
)

# V7.63 (2026-11-06, user: 森系的三张场景图，重新生成，现在有点不太真实，不现实，草坪太干净，这可是森林。如果要改，必须完全
# 重新设计，而不是编辑图片; 可以): made again from words and the reference photos, not from the V7.62 pictures
# (data/style-review/forest-scenes/v2): a wild meadow at a forest edge and the inside of a fir forest replace the
# mown lawn and the clearing (retired); the lake shore keeps its id with a new, natural picture.
_lawn, _clearing, _lake = _FOREST_FILM_ROOMS
_FOREST_MEADOW = Room('forest_meadow', '林边草甸', (
    RoomArea('meadow', '草甸里',
             '森系外景地的主视角：一片宽阔、微微起伏、没有修剪过的野草甸，草大多到小腿高，颜色从翠绿、灰绿到少量浅黄绿深浅交错，夹着零星的淡紫色和白色小野花；画面右侧偏中是一大丛圆润茂密的深绿阔叶树丛，左后方是一道高低错落的树林边缘，更远处是一道青灰色的低山，上方是压得较低的深灰色阴天云层；人站在长草里，草围在裙摆边，或走到右侧的树丛前。',
             '阴天的柔光，天空像一个大柔光箱，没有直射阳光和硬阴影；天空是偏暗的灰色，不是发白的亮天；草的亮部是柔和的灰绿光泽，'
             '树丛里是深墨绿的暗部，整体清冷安静、有一点湿润的空气感；白平衡准确，不发黄。',
             play='两人在草甸中央面对面站着，隔着一小段距离相望；两人牵手朝镜头走来，新娘提着裙摆笑；新郎把新娘拦腰抱起转圈。'),
    RoomArea('shrub', '树丛旁',
             '同一片草甸那丛圆润茂密的深绿树丛前：身后是层层叠叠的深绿枝叶，脚下是长短不一的野草和零星小野花，'
             '树丛一侧露出远处的低山和阴天天空；树丛前留出能站两个人的地方。',
             '阴天的柔光从天空均匀照下，树丛深处是墨绿的暗部，衬出人物和白纱；白平衡准确，不发黄。',
             play='新娘倚在新郎肩上，两人背靠着树丛看镜头；两人在树丛前额头相抵、闭眼微笑；新郎从身后环抱新娘，两人脸贴脸；'
                  '新娘低头闻手里的花，新郎在一旁看她。'),
    RoomArea('treeline', '林缘',
             '同一片草甸靠近左侧树林的边缘：身后是一道高低错落、树种不同的阔叶林，林下是一排深浅不一的灌木，脚下是自然生长的长草，'
             '草间夹着几朵小野花；林边留出能站两个人的地方。',
             '阴天的柔光，林子里稍暗，人物站在林外受光均匀柔和；白平衡准确，不发黄。',
             play='两人牵手沿林边慢慢走，一前一后回头看镜头；新娘提着裙摆走进长草，新郎跟在后面笑；两人并肩坐在草里，'
                  '从背后拍；鼻尖相碰的近景，前景是虚化的草叶。'),
# V7.137 (2026-11-17, user: 采用吧 但不是所有风格都要改): the sky ×0.8 and the greens ×0.86 by hand, like 参考照/森系
# R6 and R15 (top band V 81→65, grass 43→36; data/style-review/forest-darksky/v1). Same-time test, 3 shots each:
# background V 59→39, saturation 19→32, groom 0.711→0.710, bride 0.645→0.571 (may be noise); the user took it.
# Only this room: the other styles' pictures stay.
# V7.150: made again by Gemini Nano Banana 2.1 from 参考照/森系 F52 (data/style-review/forest-scenes/v3).
), image_version=5)
_PINE_FOREST = Room('pine_forest', '松杉林', (
    RoomArea('clearing', '林间平地',
             '森系外景地的主视角：一片成年松杉林的内部，几十根笔直的树干前后错落、粗细不一，树皮是深浅不同的红褐和灰褐，'
             '树干下部长着青苔；树冠在上方连成一片深绿的针叶；左右两边各有一根粗大的树干，中间是一块相对开阔的平地，'
             '地上铺着松针和少量落叶，夹着青苔和短短的野草，几处露出盘在地上的树根；一丛丛蕨类和低矮灌木散布在树干之间，'
             '远处的树林层层变暗；平地上能站两个人。',
             '林间的柔光：阳光被树冠挡住，只有几小束从缝隙漏下，在地面和一两根树干上落下少量柔和的光斑，'
             '大部分地方是均匀的散射光，林子深处是墨绿的暗部，安静幽深；白平衡准确，不发黄。',
             play='两人并肩站在林间平地上，新娘挽着新郎的手臂，端庄地看镜头；新郎牵着新娘从林子深处走出来；两人相拥，新娘把脸靠在新郎胸前。'),
    RoomArea('trunk', '大树干旁',
             '同一片松杉林里那根最粗的树干旁：红褐色树皮纹理粗糙，树干下部长着青苔，树根盘在地上，身后是层层排开的树干和深绿的林子；'
             '脚下是松针和青苔，树旁留出能站两个人的地方。',
             '树冠缝隙漏下的一小束光落在树干和人物肩头，身后的树林渐渐变暗；白平衡准确，不发黄。',
             play='新娘倚着粗大的树干，新郎一手撑在树上俯身看她；新娘从树后探出头笑，新郎在一旁回头；两人背靠同一棵树干侧脸相望；'
                  '新郎亲吻新娘的额角，新娘闭眼微笑。'),
    RoomArea('ferns', '蕨丛边',
             '同一片松杉林里蕨类较多的一侧：一丛丛蕨类和低矮灌木高低不一，几根树干立在蕨丛间，地上是松针和青苔，远处林子幽深；'
             '蕨丛前留出能站两个人的地方。',
             '少量光从树冠缝隙照到蕨叶和人物的头发，周围是柔和的深绿暗部；白平衡准确，不发黄。',
             play='新娘站在蕨丛前低头看捧花，新郎从身后靠近；隔着前景虚化的蕨叶拍两人的半身；新郎为新娘整理裙摆，新娘看着他笑；'
                  '两人在林边牵手回望镜头。'),
))
_LAKE_SHORE = Room('lake_shore', '湖畔林岸', (
    RoomArea('shore', '湖岸草坡',
             '森系外景地的主视角：湖边的一排树林，画面右侧和上方是一排细长、树皮粗糙的树，树干一根根斜向湖面，树冠在画面上方连成一片绿色；画面左侧露出平静的湖水，水色是清冷的青绿色，远处是朦胧的对岸山林，带一点水汽；树下是一片茂密的绿草和三叶草，一直长到水边；人站在斜树下的草地上，可以倚着斜伸的树干，身旁就是湖水。',
             '薄云的白天，柔和的天空散射光，没有强烈的阳光，树下有淡淡的影子，湖面反着天光，比岸边略亮；'
             '整体是清冷、湿润、通透的青绿色调，白平衡准确，不发黄。',
             play='两人沿湖岸的树下慢慢走，新娘的裙摆拖在草地上；新郎从身后环抱新娘，两人一起望向湖面；新郎把新娘抱起来，新娘搂着他的脖子笑。'),
    RoomArea('trees', '斜树下',
             '同一片湖岸那几棵斜向湖面的树下：粗糙的树干从草坡斜伸出去，树根露在草里，枝叶在头顶形成一片绿色的树冠，'
             '透过树干能看到湖面和对岸的山林；脚下是自然的野草，树下留出能站两个人的地方。',
             '柔和的天光透过树叶，树下光线略暗、均匀，没有硬阴影，湖面在背景里明亮；白平衡准确，不发黄。',
             play='新娘倚着斜伸的树干，新郎站在她面前；两人在树下牵手，一前一后走向湖边；鼻尖相碰的近景，背景是虚化的湖面；'
                  '新郎扶着树干俯身和新娘说话。'),
    RoomArea('water', '水边',
             '同一片湖的岸边：脚下是一直长到水边的茂密绿草，身旁是斜向湖面的树干，身前是平静的青绿色湖水和朦胧的对岸山林；人站在水边的草地上。',
             '柔和明亮的天空散射光，湖面反光，人物正面受光均匀；清冷通透的青绿色调，白平衡准确，不发黄。',
             play='两人背对镜头站在水边看湖，新娘把头靠在新郎肩上；新娘回头望向镜头，新郎牵着她的手；两人在水边并肩看镜头浅笑；'
                  '新娘提着裙摆沿水边走，裙摆被微风吹起。'),
), image_version=6)  # V7.150: made again by Gemini Nano Banana 2.1 from 参考照/森系 F34
# V7.150 (2026-11-17, user: 重新扫描，我们新增了很多。所有场景都有用Gemini 2.1重做 … 可以，继续吧): five new 森系胶片 sets
# by the V7.143 method (Gemini Nano Banana 2.1, one cleaned reference each from 参考照/森系; data/style-review/forest-scenes/v3);
# 松杉林 retired (inside a forest, flat and dark: light spread 42 vs the references 137). 森系 is natural woodland only;
# decorated lawns (swings, flower arches) belong to 森系草坪.
_DEEP_FOREST_LAWN = Room('deep_forest_lawn', '深林草坪', (
    RoomArea('lawn', '树墙边',
             '森系外景地：一整排高大茂密的墨绿色柏树和针叶树像一面墙，占满画面上部和后方，树梢间露出一点淡蓝的天空；树墙脚下是一排低矮的灌木；画面右侧树墙前有几根粗壮的深色树干；前面是一片修剪平整的短草坪；人站在树墙前几步远的草坪上，或倚着右侧的树干。',
             '晴朗白天的阳光从左侧斜照过来，草坪上有明亮的光斑，人站在受光的草坪上最亮；树墙表面有受光的亮绿和背光的墨绿，树墙深处是很深的暗部，人比身后的树墙亮很多；色温中性，绿色浓郁不发黄。',
             play='两人并肩站在树墙前，新郎举起捧花朝镜头挥手，新娘笑着挥手；新娘倚着右侧的树干回头笑，新郎站在她面前；两人在草坪上牵手转圈，裙摆扬起；新郎从身后环住新娘，两人脸贴脸看镜头。'),
))
_FOREST_CHAIR = Room('forest_chair', '林边木椅', (
    RoomArea('chair', '木椅旁',
             '森系外景地：一片茂密的墨绿色针叶树和灌木丛占满画面上部和后方，层层叠叠，很深很暗；前面的草地上，画面右侧放着一把浅木色的木头折叠椅；椅子脚边的草地上放着一束红玫瑰和粉白小花扎成的捧花；人坐在木椅上，或站在椅子旁、倚着椅背。',
             '柔和的散射光从左前方照来，木椅、草地和人是画面里最亮的地方，身后的树丛是很深的墨绿暗部，人比背景亮很多；红玫瑰是饱满的正红色；色温中性，不发黄。',
             play='新郎坐在木椅上，新娘从椅背后俯身搂住他的脖子，两人脸贴脸笑；新娘侧坐在木椅上捧着红玫瑰，新郎站在椅子旁低头看她；新郎蹲在椅子前，把地上的红玫瑰递给坐着的新娘；一人坐着、一人倚着椅背，两人回头看镜头；近景里新娘把脸靠在新郎肩上，身后是虚化的墨绿树丛。'),
))
_BIG_TREE = Room('big_tree', '大树下', (
    RoomArea('trunk', '大树干旁',
             '森系外景地：林边一棵粗壮的大树，深褐色树干树皮纹理粗糙，立在画面中偏右，粗大的枝干在上方展开；树干脚下有一丛绿叶灌木和几枝小白花；身后是一片明亮通透的树林，几根细一些的树干和层层绿叶；地上是绿草；人背靠或侧身倚着大树干，站在树干旁的草地上。',
             '晴朗的白天，阳光从树叶间透下来，在树干、草地和人身上落下斑驳的光斑；背景的树林明亮但比人暗一点，树干背光一侧是深暗部；绿色清新通透，色温中性，不发黄。',
             play='新郎背靠大树干，新娘靠在他肩上，两人牵着手看镜头；新娘倚着树干侧身回头笑，新郎一手撑在树干上俯身看她；新娘从树干后探出头，新郎在树干另一侧回头找她；两人在树下额头相抵，光斑落在脸和肩上；隔着前景虚化的灌木和小白花拍两人相视而笑。'),
))
_FOREST_SUNBEAM = Room('forest_sunbeam', '林间光束', (
    RoomArea('beam', '光束里',
             '森系外景地：树林里的一片林间空地，画面上方和左侧是高大浓密的阔叶树，右侧是几根细高的白色桦树树干；薄雾里可见几道清楚的斜向光束；地上是短草和少量落叶，夹着几丛低矮的灌木；人站进光束里，或倚着右侧的白色树干。',
             '逆光的光束从右上方斜照下来，人站在光束里时头发、肩膀和头纱被勾出明亮的亮边，脸朝镜头的一侧受雾气反射的柔和光；光束以外的树林是深绿的暗部，明暗对比强；色温略暖但不发黄，雾气不遮住脸。',
             play='新娘站在光束里仰头微笑，头纱被逆光照亮，新郎在光束边上看着她；两人在光束里面对面牵手，侧脸相望；新郎倚着白色桦树干，新娘靠在他怀里；新娘提着裙摆走进光束，回头看镜头。'),
))
_SUNNY_SLOPE = Room('sunny_slope', '阳光草坡', (
    RoomArea('slope', '草坡上',
             '森系外景地：一片修剪整齐、平缓起伏的草坡，草是鲜亮的绿色，有割草留下的浅浅条纹；画面上方和左侧是一排茂密的深绿色树林，林边投下大块的树影；右上方草坡往上延伸，坡顶有一棵孤零零的树和一小段浅色的土路；人站在草坡上，靠近左侧树林的阴影边缘，或走向坡顶那棵树。',
             '晴朗午后的强阳光从左后方斜照过来，草坡上受光的部分明亮鲜绿，树林投下清楚的大块阴影，树林深处是墨绿的暗部；人站在阳光里，有清楚的明暗和侧逆光亮边；色温中性偏暖，不发黄，绿色不是荧光绿。',
             play='两人牵手在草坡上朝镜头跑来，新娘提着裙摆大笑；新郎牵起新娘的手轻吻手背，新娘低头笑；两人站在树影和阳光的交界处，新郎从身后环住新娘；新郎把新娘抱起转圈，裙摆被风扬起。'),
))
# V7.217 (2026-11-23, user: 参考参考照\森系，我需要重做森系胶片的服饰和场景 … 把现在 7 个森系场景都退役): five sets after the
# 38 new references of 参考照/森系 (Camera_XHS, four shoots), Gemini Nano Banana 2.1, one cleaned reference each
# (data/style-review/forest-scenes/v4). Overcast cypress lawns lead; the golden woods keep their warm backlight (user: 放开).
# The seven V7.150 sets are retired; pictures shot in them still find them.
_CYPRESS_LAWN = Room('cypress_lawn', '阴天柏树草坪', (
    RoomArea('lawn', '草坪上',
             '森系外景地的主视角：一片平整的短草坪，草地上零星散落着白色花瓣和几片落叶；草坪后面是一排高大浓密、近乎墨黑的深绿色柏树，夹着几棵枝叶稀疏的高大阔叶树，高低错落，像一面深色的树墙；树梢上方是灰白色的阴天天空，约占画面上方三分之一。人站在前景或中景的草坪上，身后是深色的树墙和灰白的天空。',
             '阴天柔和的天光，没有直射阳光和光斑；灰白的天空和深色的树墙反差明显，树墙深处是很深的墨绿暗部；草是鲜活饱满的绿，明显比树墙亮，像一块亮色的绿毯托在深色树墙下，不发灰、不是嫩黄绿；色温中性，像胶片拍的。',
             play='两人罩在同一片长头纱下接吻，头纱铺开在草地上；新娘高高扬起长头纱，纱在风里铺开成大弧面，新郎站在她身旁看镜头笑；两人一起高举双手欢呼，白色花瓣从空中飘落；新郎把戴着戒指的手伸向镜头，两人在后面接吻；两人用手臂拼成一颗爱心；新娘朝镜头飞吻，新郎倾身凑近。'),
))  # V7.217: after 参考照/森系 N8 (the couple removed by Gemini)  # V7.264: the grass fresh green and brighter than the wall, not olive and cool
_CAKE_LAWN = Room('cake_lawn', '草坪甜品桌', (
    RoomArea('table', '甜品桌旁',
             '森系外景地：同一类阴天柏树草坪，画面左侧中景是一张铺着垂地白色桌布的长桌，桌面到人的腰部，桌上摆着一个三层的白色奶油蛋糕、一座四五层的香槟杯塔和几束白色洋桔梗与马蹄莲，蛋糕和香槟塔到人胸口的高度；长桌右边是一块能站两个人的草地，草地上散落着一道白色花瓣；后面是一排高大浓密的深绿色柏树和几棵高大的阔叶树，树梢上方是灰白色的阴天天空。人站在长桌右边紧挨着甜品桌，或站在桌后。',
             '阴天柔和的天光，没有直射阳光和光斑；白色桌布、蛋糕和香槟杯干净柔和、不过曝；树墙是很深的墨绿，天空灰白；色温中性略冷，像胶片拍的。',
             play='新郎双手托起桌上的三层蛋糕朝镜头笑，新娘在他身旁扬起头纱；两人站在甜品桌旁并肩看镜头，新郎举起捧花、新娘挥手；两人各拿一只香槟杯相碰；两人戴着黑色墨镜站在甜品桌旁酷酷地看镜头；新娘倚着桌边回头笑，新郎从身后抱住她。'),
))  # V7.217: after 参考照/森系 N10 (the couple removed by Gemini)
_PETAL_MEADOW = Room('petal_meadow', '杨树花瓣草地', (
    RoomArea('petals', '花瓣草地',
             '森系外景地：前景是一片稍长的自然草地，草地上铺满大大小小的白色花瓣，越靠近镜头越密，空中也飘着白色花瓣；草地后面是一丛低矮的绿色灌木和一排浓密的深绿色柏树，再往后是几棵高高的杨树，树梢上方是灰白色的阴天天空。人站在中景铺满花瓣的草地上，身后是深色的柏树和杨树。',
             '阴天柔和的天光，没有直射阳光和光斑；草是浓郁的深绿，花瓣是干净柔和的白，不过曝；树林深处是墨绿的暗部，天空灰白；色温中性略冷，像胶片拍的。',
             play='两人一起高举双手欢呼，白色花瓣从空中落下；新娘眨一只眼比 V，新郎伸出手指指向镜头；新郎把新娘扛在肩上，新娘高举捧花大笑；新娘捂着嘴笑，新郎在她身旁看着她；两人牵手朝镜头走来，脚下铺满花瓣。'),
))  # V7.217: after the top of 参考照/森系 N32 (trees, sky and petals; the couple cropped off)
_GOLDEN_WOODS = Room('golden_woods', '林间夕照', (
    RoomArea('trunk', '树干旁',
             '森系外景地：林间的一片草坪，几棵粗壮的深色阔叶树立在画面两侧和后方，树冠在上方连成一片，枝叶浓密；画面中偏右有一棵树干离镜头较近，树干旁边是一块能站两个人的草地，人可以倚着这根树干；草坪后面是更深的树林和灌木，左侧远处透出一点明亮的林外空地。人站在树干旁或草坪上的光斑里。',
             '傍晚低角度的暖金色阳光从树林后方斜照过来，穿过树叶在草坪上落下大块明亮的光斑和长长的树影，树叶和草尖的边缘被逆光勾亮；树林深处是墨绿的暗部，明暗对比强；阳光暖金，肤色和白纱不发黄；像胶片拍的。',
             play='新郎倚着树干，新娘靠在他怀里，逆光照亮头纱和头发；两人在光斑里牵着手一前一后地走，新娘回头笑；新郎捂着眼睛仰头大笑，新娘挽着他的手臂低头笑；新郎从身后抱住新娘，两人闭眼靠在一起；新娘侧坐在草地上，裙摆铺开，回头看镜头。'),
))  # V7.217: after 参考照/森系 N14 (the bride blurred locally)
_LEAFY_TREE = Room('leafy_tree', '阴天大树', (
    RoomArea('tree', '大树下',
             '森系外景地：草坪后方是几棵枝叶非常茂密的大树，树冠又大又低，浓绿的树叶层层叠叠占满画面上部和后方，树冠在画面上方偏右打开，露出一大块灰白的阴天天空，约占画面上方四分之一，树冠的边缘和枝叶的剪影衬在亮灰色的天空前，左侧仍是浓密的树冠；树冠下露出几根深色的树干，树下有一道低矮的深色木栏；画面右侧一棵大树低垂的枝叶离镜头较近；前面是一片平整的短草坪，散落着几片落叶。人站在大树前的草坪上，或站在右侧低垂的枝叶下，枝叶就在头顶和肩旁。',
             '阴天柔和的天光，没有直射阳光和光斑；亮灰白的天空和深绿的树冠反差明显；树叶是浓郁的深绿，有自然的明暗层次，树冠深处是墨绿暗部；草坪是自然的绿；色温中性，像胶片拍的。',
             play='两人站在大树前并肩看镜头，新娘挽着新郎的手臂，手里拿着捧花；新郎抬手轻轻整理新娘的短头纱，新娘低头笑；两人面对面站着，新郎轻抚新娘的头发；新郎站在低垂的枝叶下，新娘靠在他身旁回头看镜头；新娘提着裙摆回头笑着跑开，新郎伸手去追。'),
), image_version=4)  # V7.217: after 参考照/森系 N25 (the couple blurred locally)  # V7.261: a big patch of pale sky opened at the upper right (forest-scenes/v5)
_FOREST_FILM_ROOMS = (_CYPRESS_LAWN, _CAKE_LAWN, _PETAL_MEADOW, _GOLDEN_WOODS, _LEAFY_TREE,
                      *(room._replace(retired=True) for room in (_FOREST_MEADOW, _DEEP_FOREST_LAWN, _FOREST_CHAIR, _BIG_TREE,
                                                                 _FOREST_SUNBEAM, _SUNNY_SLOPE, _LAKE_SHORE)),
                      _PINE_FOREST._replace(retired=True), _lawn._replace(retired=True), _clearing._replace(retired=True))

# V7.66 (2026-11-06, user: 参考照\街拍 参考这些街拍婚纱照，我们做3个街拍场景图; 可以): three streets after the
# reference photos' three kinds of place, made from words (data/style-review/city-scenes/v1): a red-brick old street
# with a crosswalk, a stone facade with arched windows, a quiet green lane.
_CITY_STORY_ROOMS = (
    Room('brick_street', '红砖老街', (
        RoomArea('crosswalk', '斑马线路口',
                 '城市街拍外景地的主视角：老城区一条安静街道的路口，两侧是三四层高的红砖老洋房，砖色深浅不一，有白色石材窗框、'
                 '拱形窗、铸铁小阳台和石材底层；街道尽头是一座带尖顶塔楼的红砖老建筑；人行道边一排高大的法国梧桐，'
                 '树皮灰白斑驳，枝头还没长叶，细枝在天空下交织；右侧人行道边立着一根黑色老式路灯；'
                 '画面前方是一条干净的白色斑马线横过灰色柏油路，斑马线上能站两个人。',
                 '晴朗的上午，阳光从画面左侧斜照进街道，右侧的红砖楼受光，梧桐枝在路面和墙上投下细碎的影子；'
                 '天空是淡淡的浅蓝，整体清透，红砖是沉稳的砖红，白平衡准确，不发黄。',
                 play='两人一前一后走过斑马线，新娘提着裙摆回头笑；两人在斑马线中间停下，新郎把新娘拦腰抱起；'
                      '新娘举起双手欢呼，新郎在一旁看着她笑。'),
        RoomArea('sidewalk', '梧桐人行道',
                 '同一条街右侧的人行道：灰色方砖铺得平整，一棵棵灰白斑驳的梧桐树干和那根黑色老式路灯立在路边，'
                 '身后是红砖老楼的石材底层和高窗，人行道向街道尽头延伸；树旁留出能站两个人的地方。',
                 '上午的阳光照在红砖楼的立面上，梧桐枝在人行道和墙上投下细碎的影子，人物面部受光清楚；白平衡准确，不发黄。',
                 play='新娘倚着梧桐树干，新郎一手插兜站在她面前；两人并肩沿人行道走向镜头，新娘挽着新郎的手臂；'
                      '新郎靠着路灯杆，新娘凑近他耳边说话；新郎从身后搂住新娘，两人脸贴脸看镜头。'),
        RoomArea('corner', '洋房转角',
                 '同一个路口左侧的红砖洋房转角：一扇白色石材窗套的半圆拱窗，上方是铸铁小阳台，墙脚是浅色石材底座，'
                 '底座前是一排修剪整齐的矮绿篱；身后能看到街道向远处延伸；转角前的人行道上能站两个人。',
                 '阳光从左侧照来，洋房的一面受光、一面在柔和的阴影里，人物站在受光的一侧；白平衡准确，不发黄。',
                 play='两人坐在洋房前的石材底座边上，新娘的裙摆铺在人行道上；新娘站在拱窗下侧身看镜头，新郎靠墙站在一旁；'
                      '两人在转角额头相抵，背景是远处的街道；新郎低头为新娘整理裙摆。'),
    ), image_version=4),  # 2026-11-14: crosswalk across the road (fix-20261114)
    Room('stone_facade', '石墙拱窗', (
        RoomArea('arches', '拱窗前',
                 '城市街拍外景地的主视角：一栋老式石材建筑的临街立面，米白色方整石块外墙，石缝清晰，有细微的风化痕迹；'
                 '墙上一排三扇高大的半圆拱窗，窗里是深棕色铸铁花格，拱窗有石材窗套，窗下一道石材线脚，墙脚是一圈深灰色的粗面石基座；'
                 '墙前是一条浅灰色方砖人行道，路缘漆着黄色，画面最下方露出一点灰色柏油路；人行道上能站两个人。',
                 '晴天的下午，阳光斜照在石墙上，墙面明亮温润；左边画外一棵大树的枝叶影子落在墙上和人行道上，'
                 '拱窗的窗洞和线脚下有清楚的阴影；石墙是米白偏中性的颜色，白平衡准确，不发黄。',
                 play='两人并肩站在两扇拱窗之间看镜头，新郎双手插兜；新娘倚着石墙侧身站，新郎一手撑在墙上俯身看她；'
                      '新娘站在拱窗下举起双臂，新郎在一旁看着她笑。'),
        RoomArea('curb', '路缘边',
                 '同一面石墙前人行道的外沿：脚下是漆着黄色的石材路缘和一段灰色柏油路，身后是浅灰色方砖人行道、'
                 '深灰色石基座和米白石墙上铁花格拱窗的下半部分；路缘上能坐下两个人。',
                 '下午的阳光照着路缘和人行道，石墙在身后明亮干净，人物面部受光清楚；白平衡准确，不发黄。',
                 play='两人并排坐在路缘上，新娘的裙摆铺到路面上；新郎坐在路缘上，新娘站在他身后搭着他的肩；'
                      '新娘坐在路缘上仰头大笑，新郎侧身看她；新郎蹲在路缘边，新娘低头看着他笑。'),
        RoomArea('shade', '树影墙下',
                 '同一面石墙左边落满树影的一段：墙上和人行道上是画外大树枝叶的斑驳影子，一扇铁花格拱窗在影子里，'
                 '墙脚是深灰色的石基座；墙前的人行道上能站两个人。',
                 '树叶的影子斑驳地落在墙面和人行道上，人物站在影子边缘的亮处，面部受光清楚；白平衡准确，不发黄。',
                 play='新娘背靠石墙，树影落在她的裙摆上，新郎站在她面前低头说话；两人在树影里额头相抵；'
                      '新郎从身后搂住新娘，两人一起看镜头；新娘侧身倚着墙低头看捧花，新郎在一旁看她。'),
    )),
    Room('green_lane', '绿荫小路', (
        RoomArea('lane', '小马路中央',
                 '城市街拍外景地的主视角：老城住宅区里一条安静的小马路，深灰色柏油路面平整干净，两边有白色路边线，路向远处缓缓弯去；'
                 '右边是一道红砖矮墙，砖柱之间是一段段刷白的铸铁尖头栏杆，墙后是浓密的大树树冠；'
                 '左边是几栋浅米色的老公寓楼，有小阳台和窗户，楼前有一棵高大的梧桐和一小片灌木；远处露出一栋高楼的轮廓；'
                 '路中间能站两个人。',
                 '薄云的白天，柔和的天空散射光，没有硬阴影；树冠里是深绿的暗部，路面带一点天光的反光；'
                 '整体安静清新，绿色自然，白平衡准确，不发黄。',
                 play='新娘提起裙摆站在路中间转身，新郎在路边看她；两人一前一后沿小路走向镜头，新娘回头笑；'
                      '两人并肩蹲在路中间，新郎拿着捧花。'),
        RoomArea('railing', '红砖栏杆边',
                 '同一条小路右边的红砖矮墙前：砖柱和刷白的铸铁尖头栏杆，墙后探出浓密的绿叶，脚下是窄窄的人行道和白色路边线；'
                 '墙前能站两个人。',
                 '柔和的天光，墙后的树冠是深绿的暗部，衬出人物和白纱，面部受光均匀；白平衡准确，不发黄。',
                 play='新娘倚着栏杆侧身看镜头，新郎靠在砖柱上；新郎从身后搂住新娘，两人脸贴脸笑；'
                      '两人背靠栏杆并肩站，新娘把头靠在新郎肩上；新郎举起相机给新娘拍照，新娘对着他笑。'),
        RoomArea('trees', '梧桐树下',
                 '同一条小路左边的公寓楼前：一棵高大的梧桐立在人行道边，树冠遮住上方，身后是浅米色的老公寓楼墙面和一小片灌木，'
                 '脚下是方砖人行道；树下能站两个人。',
                 '树荫下的光线柔和均匀，人物面部受光清楚，树冠在头顶形成深绿的暗部；白平衡准确，不发黄。',
                 play='新娘倚着梧桐树干，新郎站在她面前低头说话；两人在树下额头相抵、闭眼微笑；'
                      '新郎为新娘整理裙摆，新娘看着他笑；新娘拿着捧花朝镜头走来，新郎在后面看着她。'),
    )),
    # V7.107 (2026-11-13, user: 这几个弄吧 … 1 … 1): four more places after 参考照/街拍 14/19/22 (an overpass), 28/29
    # (an iron gate), 27 (a glass facade) and 30 (a night riverside), made from those photos (data/style-review/city-scenes/v2).
    Room('overpass_view', '天桥城景', (
        RoomArea('railing', '红栏杆天桥',
                 '城市街拍外景地的主视角：站在一座人行天桥上，前方是平整的浅灰色桥面，一侧是齐腰高的正红色竖条钢栏杆；栏杆外，'
                 '桥下一条笔直的城市大道向远处延伸，只有零星几辆行驶中的车；大道两侧是四五层高的米白色欧式老楼，有拱窗、'
                 '石栏杆阳台和檐口线脚，楼顶和露台上长着成片的绿树，远处是几栋浅色高楼和开阔的蓝天；栏杆边的桥面上留出能站两个人的地方。',
                 '晴朗的白天，阳光照在天桥和人站的地方，人物比身后的街景亮，桥下的大道和对面的楼一部分落在楼影里，反差明显；'
                 '红色栏杆是沉稳的正红，不发橙，白平衡准确，不发黄。',
                 play='两人倚着红栏杆，新娘举起一只手欢呼，新郎在一旁开怀大笑；新娘趴在栏杆上托着脸看向镜头笑，新郎从身后探出头来；'
                      '两人背靠栏杆并肩，新郎抱着捧花，新娘挽着他；头纱被风吹起，越过栏杆飘向街道上方。'),
        RoomArea('deck', '天桥桥面',
                 '同一座天桥的桥面中段：浅灰色的桥面笔直向前延伸，两侧是正红色的竖条钢栏杆，'
                 '栏杆外是两侧米白色欧式老楼的上半部分和楼顶的绿树，头顶是开阔的天空；桥面中间能站两个人。',
                 '阳光从一侧斜照在桥面上，栏杆在地上投下一道道细影，人物受光，两侧的楼稍暗；白平衡准确，不发黄。',
                 play='两人手牵手沿桥面朝镜头跑来，新娘提着裙摆；新郎背着新娘走在桥面中间，两人都在笑；两人在桥面中央面对面站着，'
                      '新郎低头看新娘。'),
        RoomArea('view', '栏杆远眺',
                 '同一座天桥栏杆边望向大道远处：近处是正红色的钢栏杆顶，栏杆外是笔直延伸到远处的大道、两侧成排的米白色老楼和行道树，'
                 '消失在远处的高楼之间；栏杆前能站两个人。',
                 '阳光照在栏杆边的人物身上，远处的街道有一点空气感、比人物暗；白平衡准确，不发黄。',
                 play='两人背对镜头扶着栏杆看向远处的街道，新娘把头靠在新郎肩上；新郎从身后环抱新娘，两人一起回头看镜头；新娘侧身倚着栏杆，'
                      '新郎在她耳边说话。'),
    ), image_version=4),  # 2026-11-14: even railing, paved deck (fix-20261114)
    Room('iron_gate', '铁艺栅栏', (
        RoomArea('gate', '铁艺大门前',
                 '城市街拍外景地的主视角：一栋三四层高的红砖老洋楼前，一道高大的黑色铁艺双开大门，门扇由细密的竖向铁条组成，'
                 '顶端是一排矛尖，门楣正中有一个对称的扇形铁艺花饰；大门两侧接着同样款式的黑色铁艺栅栏，立在浅色石材矮墙上，'
                 '砖砌的门柱有浅色石材柱帽；门后是一个小院和红砖楼的立面，有白色石材窗框、高窗和一个黑色铁艺小阳台；'
                 '画面前方是铺着灰褐色长条砖的干净人行道，铁门前留出能站两个人的地方。',
                 '晴朗的下午，阳光从画面左侧斜照过来，铁门前的人行道和人物受光，铁条在地上投下一道道清楚的细影；'
                 '门后的小院和红砖楼下半部分落在阴影里，比门前暗，反差明显；红砖是沉稳的砖红，不发橙，白平衡准确，不发黄。',
                 play='新郎一手插兜、一手撑着铁门，新娘侧身倚着门扇回头看镜头；两人背靠铁门并肩，酷酷地看镜头；新娘抓着铁条踮脚，'
                      '新郎从门的另一侧凑过来和她对视；新郎从身后搂住新娘，两人脸贴脸看镜头。'),
        RoomArea('fence', '石墙栅栏边',
                 '同一处铁门左侧的一段栅栏：浅色石材矮墙上立着一排黑色铁艺栅栏，顶端是矛尖，栅栏后是红砖楼的一角和一棵树；'
                 '墙前是灰褐色的砖铺人行道，向街道远处延伸；栅栏前能站两个人。',
                 '阳光从左侧斜照，栅栏的影子落在矮墙和地面上，人物受光，栅栏后的院子偏暗；白平衡准确，不发黄。',
                 play='新娘坐在石材矮墙上，裙摆垂到人行道，新郎站在她身旁；两人沿栅栏一前一后走，新娘回头笑；新郎靠着栅栏抱着胳膊，'
                      '新娘在他面前比 V。'),
        RoomArea('sidewalk', '砖铺人行道',
                 '同一条街的人行道：灰褐色的长条砖铺得平整，一侧是黑色铁艺栅栏和砖砌门柱，另一侧是路缘石和街道，'
                 '远处能看到其他红砖老楼和树；人行道中间能站两个人。',
                 '阳光和树影在人行道上落下斑驳的光，人物站在受光处，远处的街道稍暗；白平衡准确，不发黄。',
                 play='两人牵手沿人行道朝镜头走来，新娘提着裙摆；新娘蹲在人行道上抱着捧花，新郎弯腰凑过来；两人在人行道上转圈，裙摆飞起来。'),
    )),
    Room('glass_facade', '玻璃幕墙', (
        RoomArea('plaza', '波浪广场',
                 '城市街拍外景地的主视角：现代商业街区的一处开阔广场，画面右侧大半是一座三四层高的现代建筑，外立面是银白色玻璃幕墙，'
                 '外罩一层细密的银色金属网板，网板上开着一个个大小不一的大圆形镂空，透过圆孔能看到里面的玻璃和室内的暖色灯光，'
                 '底层是通透的落地玻璃和几级宽阔的浅灰石材台阶；画面左侧是一面紫粉色调的彩色玻璃墙和一栋浅米色石材楼；'
                 '地面用黑色和浅灰色石材铺成流畅的大波浪条纹，广场中间留出能站两个人的地方。',
                 '晴朗的傍晚前，阳光从画面左侧斜照过来，广场地面和人物受光，金属幕墙反射出明亮的天空和柔和的高光，'
                 '建筑入口和台阶深处比广场暗，反差明显；颜色干净饱满但不艳，白平衡准确，不发黄。',
                 play='两人手牵手大步走过波浪条纹的广场，新娘提起裙摆，拖尾在身后飘起；低机位仰拍，两人背对幕墙站着酷酷地看镜头；新娘在前面跑，'
                      '回头伸手拉新郎。'),
        RoomArea('steps', '幕墙台阶',
                 '同一座建筑底层前的宽阔浅灰石材台阶：身后是通透的落地玻璃和上方开着大圆孔的银色金属网板幕墙，玻璃里透出室内的暖色灯光；'
                 '台阶上能坐两个人，台阶前是波浪条纹的广场地面。',
                 '阳光从左侧照到台阶上，人物受光，身后的玻璃入口比台阶暗；白平衡准确，不发黄。',
                 play='两人并排坐在台阶上，新娘的裙摆铺在下面几级台阶上，新郎侧身看她；新娘站在高一级台阶上，双手搭在新郎肩上；新郎坐在台阶上，'
                      '新娘从身后搂住他的脖子。'),
        RoomArea('circles', '圆窗幕墙前',
                 '同一座建筑的幕墙近处：银色金属网板上一个个大圆形镂空排成整齐的格局，最大的圆孔比人还高，'
                 '透过圆孔能看到里面的玻璃和暖色灯光；幕墙前是波浪条纹的地面，能站两个人。',
                 '阳光斜照在幕墙上，金属网板有细密的高光，人物受光，圆孔里偏暗；白平衡准确，不发黄。',
                 play='两人站在最大的圆孔前，身体的轮廓被圆形框住；新娘倚着幕墙侧身看镜头，新郎站在她面前；两人在圆孔两侧隔着幕墙对望。'),
    ), image_version=4),  # 2026-11-14: logo removed, round holes (fix-20261114)
    Room('river_night', '滨河夜景', (
        RoomArea('promenade', '滨河步道',
                 '城市街拍外景地的主视角：入夜后的一条河边步道，前方是平整的浅灰色石板步道，靠河一侧是一道浅色石材栏墙，墙顶平整宽厚；'
                 '栏墙外是一条宽阔平静的河，对岸是一排四五层高的西洋式老建筑，石材立面被暖色泛光灯照亮，其中一座有细长的尖顶钟楼；'
                 '画面一侧远处是一座亮着灯的石拱桥，更远处是几栋亮着窗灯的高楼；河面映着对岸的灯光，泛着一条条金色的倒影；天空是深蓝色；'
                 '步道靠栏墙的地方留出能站两个人的地方。',
                 '蓝调夜晚，对岸建筑的暖金色灯光和河面倒影是最亮的背景；一盏柔和的灯从侧前方照亮人物，人物的脸和白纱清楚明亮，'
                 '周围的步道往两侧自然变暗；天空是深蓝色，暖色只在建筑和倒影上，画面整体不发黄、不发橙。',
                 play='两人背靠栏墙并肩，身后是对岸的钟楼和灯光，新娘抱着捧花笑；新郎牵着新娘沿栏墙走，新娘回头看镜头；两人在栏墙前相拥，'
                      '新娘把脸埋在新郎肩上，头纱垂落。'),
        RoomArea('parapet', '石栏墙边',
                 '同一条步道的栏墙边：浅色石材栏墙的墙顶平整宽厚，墙外是平静的河面和金色的灯光倒影，'
                 '远处对岸灯火通明的西洋老楼虚化成一片暖色光斑；栏墙前能站两个人。',
                 '人物被侧前方一盏柔和的灯照亮，身后的灯光虚化成大光斑，周围偏暗；白平衡准确，不发黄。',
                 play='新娘侧坐在栏墙上，新郎站在她身前仰头看她；两人倚着栏墙额头相抵；新娘双手搭在墙顶回头看镜头，新郎从身后靠近。'),
        RoomArea('bridge', '拱桥一侧',
                 '同一条步道靠近石拱桥的一段：亮着灯的石拱桥横跨河面，桥上的灯在水里拖出长长的倒影，桥后能看到对岸的西洋老楼和远处的高楼；'
                 '步道上能站两个人。',
                 '桥上的暖色灯光和倒影在身后，人物被侧前方柔和的灯照亮，脸部清楚；天空深蓝，画面不发黄。',
                 play='两人牵手朝拱桥方向走去，背影里头纱拖在身后；新郎在桥边单膝跪地，新娘捂嘴笑；两人面对面站着，身后是亮灯的拱桥。'),
    )),
)
# V7.154 (2026-11-17, user: 开始街拍，参考参考照\街拍 … 开始 … 要 … 重做): 街拍 rooms made again by Gemini Nano Banana 2.1, one
# cleaned reference each from 参考照/街拍 (data/style-review/city-scenes/v4), in strong sun with clear shadows like the
# references (the old 红砖老街, 绿荫小路 and 玻璃幕墙 were flat: light spread 80-89 vs 156); two new sets after the
# references: a shop doorway with steps (5 of them shoot at shop fronts) and a yellow wall. 玻璃幕墙 and 滨河夜景 keep
# their pictures (the 玻璃幕墙 reference is a real brand building and the new picture kept a logo).
_BRICK_STREET_V4 = Room('brick_street', '红砖老街', (
    RoomArea('crosswalk', '斑马线路口',
             '城市街拍外景地的主视角：老城区一个安静的路口，正对面是一栋高大的红砖老建筑，正中有一座大拱门，两侧是带铁艺小阳台的窗户，左右两侧也是红砖老楼；拱门前的路边立着一根交通信号灯杆，一排白色大石花钵里种着红色的花，花钵之间有几个圆石墩；画面前方是一条宽宽的白色斑马线横过灰色柏油路。人走在斑马线上，或站在花钵旁。',
             '晴朗下午的强阳光从右后方斜照过来，斑马线和路面上有明亮的受光处和清楚的建筑阴影，红砖楼的背光面落在深暖褐色的阴影里，明暗对比强；红砖是温暖的砖红色，白平衡准确，不发黄。',
             play='两人一前一后走过斑马线，新娘提着裙摆回头笑；新娘在斑马线中间举起一只手欢呼，新郎牵着她大步走；两人并肩蹲在斑马线边上，新娘把捧花递向镜头。'),
    RoomArea('planters', '花钵路边',
             '同一个路口拱门前的路边：一排白色大石花钵里种着红色的花，花钵之间有圆石墩，身后是红砖老楼的拱门和铁艺栅栏，旁边立着交通信号灯杆；人站在花钵旁，或坐在花钵边的石墩上。',
             '阳光从右后方照来，花钵和人受光，身后的拱门和楼的阴面是深暖褐色的暗部；白平衡准确，不发黄。',
             play='新娘坐在石墩上，裙摆铺在路面，新郎站在花钵旁看她；新郎倚着信号灯杆双手抱胸，新娘站在他身旁比 V；两人在花钵前脸贴脸看镜头。'),
    RoomArea('facade', '红砖楼下',
             '同一个路口右侧的红砖老楼：一层是深色的高窗和红砖墙面，上面是带铁艺小阳台的窗户，楼前是一段浅色的人行道；人倚着红砖墙站着。',
             '阳光斜照在红砖墙的一侧，墙角落在深暖褐色的阴影里，人站在受光的一侧；白平衡准确，不发黄。',
             play='新娘背靠红砖墙侧身看镜头，新郎一手撑在墙上俯身看她；两人倚着墙并肩，酷酷地看镜头；新郎从身后搂住新娘，两人一起笑。'),
), image_version=5)
_CORNER_CAFE_V4 = Room('corner_cafe', '街角小店', (
    RoomArea('steps', '店门台阶',
             '城市街拍外景地：老城街角一家小店的门口。画面左侧是一扇暖棕色的木门，门上有几个圆形小窗；中间是一面大落地玻璃橱窗，橱窗里是小店的陈列架、小摆件和暖色的吊灯；画面右侧是白色的外墙；门前是几级宽宽的灰色石台阶，台阶右侧是一排白色、浅绿色的绣球花和绿植，右下角有一只藤编篮子。人站在台阶上、倚着木门，或坐在台阶上。',
             '柔和的散射日光，台阶和人站的位置明亮，橱窗里是暖色的灯光，木门和店内的暗部有层次；颜色干净自然，色温中性，白平衡准确，不发黄。',
             play='两人并肩坐在店门口的台阶上，新娘的裙摆铺在台阶上，新娘把捧花举高大笑；新郎倚着木门双手插兜，新娘站在他身旁歪头靠着他；新郎从身后抱住新娘，两人在橱窗前脸贴脸看镜头；新娘推开木门回头看镜头，新郎站在台阶下牵着她的手。'),
), image_version=4)  # V7.165: made again without the blank wooden sign, clean steps (city-scenes/v6)
_STONE_FACADE_V4 = Room('stone_facade', '石墙拱窗', (
    RoomArea('arches', '拱窗前',
             '城市街拍外景地的主视角：一栋老式石材建筑的临街立面，米白色方整石块外墙，墙上有两扇高大的半圆拱窗，窗里是深棕色铸铁花格，拱窗下是一道石材线脚和宽宽的石墙基，墙脚长着几丛绿植和小花；墙前是一条浅灰色石板人行道，路缘漆着黄色，画面最下方露出一窄条柏油路。人站在拱窗下、倚着石墙，或坐在黄色路缘上。',
             '晴朗下午的阳光从左侧斜照过来，石墙一部分在阳光里、一部分落在建筑和大树投下的清楚阴影里，拱窗的窗洞是深暗部，人行道上有清楚的影子，明暗对比强；颜色温暖干净，白平衡准确，不发黄。',
             play='两人并肩站在两扇拱窗之间看镜头，新郎双手插兜；新娘倚着石墙侧身站，新郎一手撑在墙上俯身看她；新娘站在拱窗下举起双臂，新郎坐在路缘上看着她笑。'),
    RoomArea('curb', '路缘边',
             '同一面石墙前人行道的外沿：脚下是漆着黄色的路缘和一段柏油路，身后是浅灰色石板人行道、墙脚的绿植和米白石墙上铁花格拱窗的下半部分；人坐在路缘上。',
             '下午的阳光照着路缘和人行道，石墙在身后明暗分明，人物面部受光清楚；白平衡准确，不发黄。',
             play='两人并排坐在路缘上，新娘的裙摆铺到路面上；新郎坐在路缘上，新娘站在他身后举起双手；新娘坐在路缘上仰头大笑，新郎侧身看她；新郎蹲在路缘边，新娘低头看着他笑。'),
    RoomArea('shade', '树影墙下',
             '同一面石墙落着树影和建筑阴影的一段：墙上和人行道上是清楚的影子，一扇铁花格拱窗在影子里，墙脚是石墙基和几丛绿植；人背靠石墙站在影子边缘。',
             '影子和阳光在墙面和人行道上分得很清楚，人物站在影子边缘的亮处，面部受光清楚；白平衡准确，不发黄。',
             play='新娘背靠石墙，影子落在她的裙摆上，新郎站在她面前低头说话；两人在墙边额头相抵；新郎从身后搂住新娘，两人一起看镜头；新娘侧身倚着墙低头看捧花，新郎在一旁看她。'),
), image_version=4)
_GREEN_LANE_V4 = Room('green_lane', '绿荫小路', (
    RoomArea('lane', '小路边',
             '城市街拍外景地的主视角：老城里一条安静的弯弯的小马路，两侧是浓密的梧桐树和绿植，左侧是一栋浅黄色的老洋房，右侧是一道红砖墙和砖柱，墙脚开着一大丛橙黄色的花；马路是干净的灰色柏油路，有一道白色路边线，向画面深处弯过去。人站在马路边的树荫和阳光交界处，或倚着红砖墙。',
             '晴朗的白天，阳光穿过梧桐树叶，在马路上落下斑驳的光斑和树影，树荫下是深绿的暗部，明暗对比清楚；绿色清新，色温中性偏暖，白平衡准确，不发黄。',
             play='新娘提起裙摆在路边转身，新郎在一旁看她；两人一前一后沿小路走向镜头，新娘回头笑；两人并肩蹲在路边，新郎拿着捧花。'),
    RoomArea('railing', '红砖墙边',
             '同一条小路右边的红砖墙前：砖墙和砖柱，墙脚是一大丛橙黄色的花，墙上探出浓密的绿叶，脚下是白色路边线和窄窄的路边；人倚着红砖墙站着。',
             '阳光透过树叶落在砖墙和人身上，形成斑驳的光斑，墙上的树冠是深绿的暗部，衬出人物和白纱；白平衡准确，不发黄。',
             play='新娘倚着红砖墙侧身看镜头，新郎靠在砖柱上双手抱胸；新郎从身后搂住新娘，两人脸贴脸笑；新娘蹲在花丛前闻花，新郎弯腰凑过来；新郎举起相机给新娘拍照，新娘对着他笑。'),
    RoomArea('trees', '洋房树下',
             '同一条小路左边的浅黄色老洋房前：高大的梧桐和一丛丛绿植，身后是洋房的墙面和窗户，脚下是路边；人站在树下。',
             '树荫下的光线柔和，几块光斑落在人身上，面部受光清楚，树冠在头顶形成深绿的暗部；白平衡准确，不发黄。',
             play='新娘倚着树干，新郎站在她面前低头说话；两人在树下额头相抵、闭眼微笑；新郎为新娘整理裙摆，新娘看着他笑；新娘拿着捧花朝镜头走来，新郎在后面看着她。'),
), image_version=4)
_OVERPASS_VIEW_V4 = Room('overpass_view', '天桥城景', (
    RoomArea('railing', '红栏杆天桥',
             '城市街拍外景地的主视角：站在一座人行天桥上，脚下是浅灰色的石板桥面，一侧是一道正红色的竖条钢栏杆，斜斜地向前延伸；栏杆外，桥下一条笔直的城市大道向远处延伸，路上空无一车；大道两侧是米白色的欧式老楼，有拱窗、石栏杆阳台和露台上成片的绿植和花，行道树浓密，远处是几栋高楼和开阔的蓝天白云；画面左上角有一棵大树的枝叶。人倚着红栏杆，背后是城市街景。',
             '晴朗白天的强阳光从左上方照来，红栏杆和人站的位置明亮，栏杆在桥面上投下一道道清楚的条纹影子，远处的街景明亮通透、略带空气感；红栏杆是正红色，不发橙，白平衡准确，不发黄。',
             play='两人倚着红栏杆，新娘举起一只手欢呼，新郎在一旁开怀大笑；新娘趴在栏杆上托着脸看向镜头笑，新郎从身后探出头来；两人背靠栏杆并肩，新郎抱着捧花，新娘挽着他；头纱被风吹起，越过栏杆飘向街道上方。'),
    RoomArea('deck', '天桥桥面',
             '同一座天桥的桥面：浅灰色的石板桥面向前延伸，一侧是正红色的竖条钢栏杆，栏杆的影子一道道落在桥面上，栏杆外是米白色老楼的上半部分和绿树，头顶是开阔的天空；人站在桥面上。',
             '阳光从一侧斜照在桥面上，栏杆在地上投下一道道清楚的影子，人物受光；白平衡准确，不发黄。',
             play='两人手牵手沿桥面朝镜头跑来，新娘提着裙摆；新郎背着新娘走在桥面上，两人都在笑；两人在桥面上面对面站着，新郎低头看新娘。'),
    RoomArea('view', '栏杆远眺',
             '同一座天桥栏杆边望向大道远处：近处是正红色的钢栏杆顶，栏杆外是笔直延伸到远处的大道、两侧米白色的老楼和浓密的行道树，远处是高楼；人站在栏杆前。',
             '阳光照在栏杆边的人物身上，远处的街道有一点空气感、比人物暗；白平衡准确，不发黄。',
             play='两人背对镜头扶着栏杆看向远处的街道，新娘把头靠在新郎肩上；新郎从身后环抱新娘，两人一起回头看镜头；新娘侧身倚着栏杆，新郎在她耳边说话。'),
), image_version=5)
_IRON_GATE_V4 = Room('iron_gate', '铁艺栅栏', (
    RoomArea('gate', '铁艺大门前',
             '城市街拍外景地的主视角：一栋红砖老楼前，一道高大的黑色铁艺双开大门，门扇是细密的竖向铁条，顶端是一排矛尖，门楣正中有一个扇形铁艺花饰，门上方是弧形的铁艺花边；大门左侧是一根红砖门柱，有浅色石材柱帽和柱基；门后是一个小院和红砖楼的立面，有窗户、黑色铁艺小阳台和几盆绿植；门前是灰褐色的砖铺人行道。人倚着铁门或站在门柱旁。',
             '晴朗下午的阳光从左侧斜照过来，红砖楼上部和人行道受光，铁条在地上投下一道道清楚的细影，门后的小院和楼的下半部分落在暖褐色的阴影里，明暗对比强；红砖是温暖的砖红，白平衡准确，不发黄。',
             play='新郎一手插兜、一手撑着铁门，新娘侧身倚着门扇回头看镜头；两人背靠铁门并肩，酷酷地看镜头；新娘抓着铁条踮脚，新郎从门的另一侧凑过来和她对视；新郎从身后搂住新娘，两人脸贴脸看镜头。'),
    RoomArea('fence', '门柱旁',
             '同一道铁门左侧的红砖门柱旁：门柱有浅色石材柱帽和柱基，旁边是黑色铁艺门扇，身后是红砖楼的一角；脚下是灰褐色的砖铺人行道；人靠着门柱站着。',
             '阳光从左侧斜照，门柱和人受光，铁门后的院子偏暗；白平衡准确，不发黄。',
             play='新郎靠着门柱抱着胳膊，新娘在他面前比 V；新娘倚着门柱回头笑，新郎站在铁门边看她；两人在门柱旁额头相抵。'),
    RoomArea('sidewalk', '砖铺人行道',
             '同一处铁门前的人行道：灰褐色的砖铺得平整，一侧是黑色铁艺大门，铁条的影子一道道落在地上，远处是红砖老楼；人站在人行道上。',
             '阳光和铁条的影子在人行道上落下清楚的条纹，人物站在受光处；白平衡准确，不发黄。',
             play='两人牵手沿人行道朝镜头走来，新娘提着裙摆；新娘蹲在人行道上抱着捧花，新郎弯腰凑过来；两人在人行道上转圈，裙摆飞起来。'),
), image_version=4)
_YELLOW_WALL_V4 = Room('yellow_wall', '黄墙小屋', (
    RoomArea('wall', '黄墙边',
             '城市街拍外景地：一间老房子的一面墙，墙面是粗糙的明黄色拉毛灰泥，墙上有一扇深色木框的小方窗，墙脚有一个小通风口；屋檐上是一排深色老瓦，屋檐上方和画面右侧探出绿树枝，左侧墙边有一丛绿叶；墙脚是一道浅灰色的水泥墙基和窄窄的人行道。人站在黄墙前，或倚着墙。',
             '晴朗下午的阳光从右侧斜照过来，黄墙一部分在阳光里明亮温暖，屋檐和树枝在墙上投下清楚的影子，窗洞是深暗部，明暗对比清楚；黄色饱满，不发脏发绿，人物肤色不染黄，白平衡准确，不发黄。',
             play='两人牵着手一前一后走过黄墙，新娘回头笑；新郎倚着黄墙双手插兜，新娘站在他身旁酷酷地看镜头；新娘靠在小窗边歪头笑，新郎从窗边探过头来。'),
))
_city_by_id = {room.id: room for room in _CITY_STORY_ROOMS}
_CITY_STORY_ROOMS = (_BRICK_STREET_V4, _CORNER_CAFE_V4, _STONE_FACADE_V4, _GREEN_LANE_V4, _OVERPASS_VIEW_V4, _IRON_GATE_V4, _YELLOW_WALL_V4, _city_by_id['glass_facade'],
                     _city_by_id['river_night']._replace(retired=True))  # V7.155 (user: 滨河夜景这个场景去掉，不用弄了)

# V7.67 (2026-11-06, user: 现在做喜嫁风，参考参考照\喜嫁 … 复古红棚 换成喜嫁风，然后喜嫁下面要有几个不同的场景。我觉得3个不够
# … 第六个换成复古外景的): five studio sets and one retro outdoor street after the reference photos' kinds of place
# (data/style-review/xijia-scenes/v1). The 复古红底 backdrop takes over from the retired 复古红棚 style.
_CHINESE_CELEBRATION_ROOMS = (
    Room('red_backdrop', '正红纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一整面饱满的正中国红无缝背景，从墙面过渡到同色的地面，墙面有极细微的哑光肌理；画面里没有任何陈设。',
                 '明亮柔和的影棚光从左前方照来，背景中间稍亮、四周自然略暗，地面有浅浅的接触阴影；正红鲜明，色温中性。',
                 play='两人歪头凑在一起比心，笑得很开心；新娘举着红色囍字团扇半遮下巴，新郎从她身后探出头；'
                      '新郎单膝跪地递上捧花，新娘捂着嘴笑；两人并肩正面看镜头，端庄的标准照。'),
    )),
    Room('retro_red', '复古红底', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块手绘做旧的背景布，暖调的砖红、锈红和赭红深浅交错，带不规则的云雾状斑驳肌理，像古典油画的背景，'
                 '背景布从墙面垂到地面再往前铺开；画面左侧放着一张深棕色的旧木方凳。',
                 '一盏大柔光从左前方照来，光线柔和、整体偏暗，背景中间稍亮、四周渐渐压暗成深红褐，有油画般细腻的明暗过渡；'
                 '色调温暖，但不发黄、不发橙。',
                 play='新郎坐在旧木方凳上，新娘站在他身后，一手搭在他肩上，两人安静地看镜头；新郎低头亲吻新娘的额角，新娘闭眼微笑；'
                      '新娘侧身站着，裙摆在身后铺开，新郎在一旁看她；两人额头相抵的近景。'),
    )),
    Room('xi_sign', '囍字布景', (
        RoomArea('backdrop', '背景前',
                 '影棚里正红色的无缝背景，从墙面弧形过渡到同色地面；画面右侧的地上立着一个约一米二高的立体大红「囍」字，'
                 '表面是哑光的正红；墙边飘着两只红色气球，地上零星撒着红色和金色的彩纸屑；画面左侧和中间是空地。',
                 '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；「囍」字在地上投下柔和的影子，背景中间稍亮、四周略暗；色温中性。',  # V7.97: frontal
                 play='两人一左一右从「囍」字后面探出头笑；新娘倚着「囍」字，新郎在一旁比心；两人把手里的彩纸撒向空中，仰头大笑；'
                      '新郎把新娘拦腰抱起，新娘举着捧花欢呼。'),
    ), image_version=3),  # V7.106: the red darkened by hand, V 68→53 (xijia-scenes/v6)
    Room('lattice_wall', '花窗红墙', (
        RoomArea('wall', '红墙前',
                 '喜嫁布景的主视角：影棚里一面正红色的墙，墙下是深色木地板；画面右侧立着一扇高大的深红褐色木雕花窗屏风，'
                 '回纹和方格交错的中式花窗，下半部是兰草浮雕；画面左侧靠墙一张深色木质高脚花几，几上一只青花瓷大花瓶，'
                 '插着结满橙红小果子的枝条，花几旁地上一只小青花瓷罐；画面中间是一张深色木质圆鼓凳，凳前是空地。',
                 '柔和的影棚光从左前方照来，红墙均匀受光，花窗在墙上投下淡淡的格子影子，画面四周略暗；色温中性略暖，不发黄。',
                 play='新娘坐在圆鼓凳上，新郎站在她身后，一手搭在她肩上；新郎坐在凳上，新娘侧身倚着他的肩托腮笑；'
                      '两人并肩站在红墙前正面看镜头；新郎俯身靠近新娘耳边说话，新娘捂着嘴笑。'),
        RoomArea('screen', '花窗屏风前',
                 '同一间布景右侧的木雕花窗屏风前：深红褐色的回纹方格花窗占满身后，下半部是兰草浮雕，脚下是深色木地板；'
                 '屏风前能站两个人。',
                 '侧前方的柔光照亮人物，花窗的镂空在身后投下淡淡的格子影子，木头有温润的光泽；色温中性略暖，不发黄。',
                 play='新娘倚着花窗屏风侧身看镜头，新郎站在她面前；新郎一手扶着屏风边框，低头看着新娘笑；'
                      '两人背靠屏风并肩站，新娘把头靠在新郎肩上；隔着前景虚化的花窗边框拍两人的半身。'),
        RoomArea('vase', '花几旁',
                 '同一间布景左侧的花几旁：深色木质高脚花几上一只青花瓷大花瓶，插着结满橙红小果子的枝条，地上一只小青花瓷罐，'
                 '身后是正红色的墙；花几旁能站两个人。',
                 '柔和的侧前光照亮人物和青花瓷，果枝在红墙上投下淡淡的影子；色温中性略暖，不发黄。',
                 play='新娘站在花几旁低头闻果枝，新郎在一旁看她；两人一前一后站在花几旁，一起看镜头；'
                      '新郎从花瓶里抽出一枝果枝递给新娘；脸贴脸的近景，身后是青花瓶和果枝。'),
    )),
    Room('lantern_hall', '红幔喜堂', (
        RoomArea('curtain', '帷幔前',
                 '喜嫁布景的主视角：影棚里背后垂着几幅大红色丝绒帷幔，从高处一直垂到浅灰白色的地面，褶皱自然、有光泽；'
                 '帷幔前上方挂着四盏高低错落的竹编圆灯笼，正面是红色的「囍」字，下面垂着红色流苏；'
                 '画面右侧是一张铺红丝绒桌布、搭青花桌旗的小圆桌，桌上一只青花瓷瓶插着红色和白色的花，旁边摆着喜饼和红枣；'
                 '地上靠边放着两只红色圆纸灯笼；画面左侧和中间是空地。',
                 '明亮的影棚光从左前方照来，红丝绒帷幔有柔和的光泽和明暗褶皱，灯笼没有点亮；整体喜庆明亮，色温中性。',
                 play='两人站在灯笼下并肩正面看镜头；新娘举着捧花转身，裙摆扬起，新郎在一旁拍手笑；'
                      '新郎俯身贴在新娘脸颊边，新娘笑着看镜头；两人一起抬头看灯笼。'),
        RoomArea('table', '喜桌旁',
                 '同一间布景右侧的小圆桌旁：桌上铺着红丝绒桌布和青花桌旗，一只青花瓷瓶插着红白花，旁边摆着喜饼和红枣，'
                 '身后是大红丝绒帷幔和一盏囍字灯笼，地上两只红色圆纸灯笼；桌旁能站两个人。',
                 '明亮柔和的侧前光照亮人物和桌上的陈设，红丝绒有柔和的光泽；色温中性。',
                 play='新娘倚着桌边，拿起一块喜饼送到新郎嘴边；两人一左一右站在桌旁，一起看镜头笑；'
                      '新娘托着腮靠在桌边，新郎在一旁看着她笑；新郎从桌上拿起一颗红枣喂给新娘。'),
    )),
    Room('retro_street', '复古接亲', (
        RoomArea('road', '林荫路',
                 '复古接亲外景的主视角：老城区一条安静的梧桐林荫路，枝叶在头顶连成绿荫，两边是修剪整齐的矮绿篱和浅米色的老楼；'
                 '画面左侧路边停着一辆黑色八九十年代方正的老式轿车，车头扎着一朵大红绸花，两条红绸带拉到挡风玻璃两侧，'
                 '后视镜和车门把手上系着红绸花结；车前和画面右侧是干净平整的灰色柏油路面，零星落着几片红色纸屑；路中间能站两个人。',
                 '晴朗的下午，阳光从树叶间透下来，路面和车身上有斑驳的树影；色彩有一点复古胶片的质感，饱和度适中，'
                 '红绸是饱满的正红，白平衡准确，不发黄。',
                 play='两人从婚车旁并肩走向镜头，新娘提着裙摆笑；新郎在路中间把新娘拦腰抱起转圈；'
                      '两人朝镜头挥手欢呼。'),
        RoomArea('car', '婚车旁',
                 '同一条林荫路边那辆黑色老式婚车旁：车头的大红绸花和红绸带，车门把手上的红绸花结，身后是梧桐和绿篱；'
                 '车旁能站两个人。',
                 '阳光从树叶间透下来，车身反着一点天光，人物面部受光清楚；色彩有一点复古胶片的质感，白平衡准确，不发黄。',
                 play='新郎拉开车门，新娘提着裙摆准备上车，回头看镜头笑；两人倚着车身并肩站，新郎双手插兜；'
                      '新娘坐在打开车门的后座边上，新郎俯身看她；两人靠在车头两侧，隔着红绸花相视而笑。'),
        RoomArea('hedge', '绿篱边',
                 '同一条林荫路边的人行道：一排修剪整齐的矮绿篱，身后是一棵粗大的梧桐树干和浅米色的老楼围墙，脚下是平整的方砖人行道；'
                 '绿篱前能站两个人。',
                 '树荫下的柔和光线，叶缝里漏下少量光斑，人物面部受光清楚；白平衡准确，不发黄。',
                 play='新娘倚着梧桐树干，新郎站在她面前低头说话；两人坐在路沿上，裙摆铺在地上；'
                      '新郎从身后搂住新娘，两人脸贴脸看镜头；两人额头相抵的近景。'),
    ), image_version=4),  # 2026-11-14: car on the left kerb, with traffic (fix-20261114)
)

# V7.68 (2026-11-06, user: 正红纯色 太low了，红幔喜堂也low … 开始吧): two restrained sets made from words only replace
# them (data/style-review/xijia-scenes/v2); the modern sets come first.
_red_backdrop, _retro_red, _xi_sign, _lattice_wall, _lantern_hall, _retro_street = _CHINESE_CELEBRATION_ROOMS
_VERMILION_LIGHT = Room('vermilion_light', '朱砂红墙光影', (
    RoomArea('wall', '红墙光影',
             '喜嫁布景的主视角：影棚里一面朱砂红色的墙，墙面是手工抹的灰泥肌理，有细微的起伏和深浅变化；墙正中偏左挂着一个浅金色的'
             '立体「囍」字；墙下是深色的木地板和一道深色木踢脚线；画面左侧靠墙一把深色木质明式圈椅，旁边一张小高几，'
             '几上一只青花瓷瓶插着几枝红梅；画面其余大面积留白，是能站两个人的空地。',
             '一束明亮的阳光从画面右上方画外的高窗斜照进来，在红墙和地面上投下清晰的窗格影子，光带边缘柔和；'
             '光带之外是柔和的暗红，明暗对比明显但暗部不死黑；色温中性略暖，不发黄。',
             play='新娘站在窗格光影里，侧脸迎着光，新郎在暗处看着她；新娘坐在圈椅上，新郎站在她身后，一手搭在椅背上；'
                  '两人并肩站在囍字下正面看镜头；两人额头相抵，窗格的影子落在两人身上。'),
))
# V7.69 (2026-11-06, user: 场景也是一样，你的配色不要那么土红，要不就不要拍到地板，你没看参考图吗？…这个场景图，不要有瓷器):
# bright clean true red with a floor of the same red, as in 参考照/喜嫁 (data/style-review/xijia-scenes/v3). The first
# V7.68 sets were never used, so the hall is redone in place; the used ones are kept but no longer offered.
# V7.92 (2026-11-13, user: 风格选择的背景是暗红，为啥你的红墙光影要深红呢？…改吧): 土红 meant the hue (orange, brown),
# but V7.69 made the red bright: a flat neon wall (V≈80) with a floor brighter still, which the shots copied. The
# picture is made again in the style example's deep velvet red (centre V≈60, edges ≈40, floor darker than the wall;
# data/style-review/xijia-scenes/v5, highlights compressed after generation).
# V7.97 (2026-11-13, user: 喜嫁的打光太油了，应该是那种柔光…找到参考图的规律…都改吧): 参考照/喜嫁 are lit by one large soft
# source in front of the couple, slightly above the lens (one big catchlight over the pupil, almost no shadow on the
# faces), against a warm red (hue ≈ +8°); ours were lit from the front left against a cool crimson (−4°) with redder,
# more saturated skin. The light is frontal now, and the picture's hue was turned 12° warmer (≈ +6°), nothing else.
_RED_LIGHT = Room('red_light', '红墙光影', (
    RoomArea('wall', '红墙前',
             '喜嫁布景的主视角：影棚里一整卷饱满的暖调正红色无缝背景，从墙面顺着柔和的弧面铺到同色的地面，整个画面是同一种红；'
             '画面里没有任何陈设，是大片能站两个人的空地。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；红墙单独均匀受光，人站的那片墙面最亮，'
             '向画面四周和顶部自然变深，地面比墙略暗，人的影子不落在墙上；墙上没有窗格光影或其他投影；'
             '红色是饱满的暖调正红，像中国红，色温中性。',
             play='两人贴近站在红墙前，头歪向对方，一起朝镜头比心、开心地笑；新娘举着捧花欢呼，新郎在一旁拍手；'
                  '新郎俯身贴在新娘脸颊边，新娘笑着看镜头；新娘转身，裙摆扬起，新郎在一旁看着她笑。'),
), image_version=6)  # V7.123 (2026-11-16, user: 去掉吧): the faint window shadow edited out (xijia-scenes/v6); 5 was used by V7.97 arts
# V7.69 (user: 第二个场景图换成一样的背景 参考照\喜嫁\a405400c….jpg … 按参考图来): made from that photo.
_LATTICE_RED = Room('lattice_red', '红色花窗', (
    RoomArea('wall', '花窗前',
             '喜嫁布景的主视角：影棚里一整面纯净的正红色墙；画面右侧靠墙立着一扇木框中式花窗隔扇，八角形和方格交错的窗格透出后面的红色，'
             '下半部是素面木板；画面左侧一张深色木质小方几，几上一只青花瓷大罐，插着挂满红石榴的枝叶；地面是深色哑光地面；'
             '中间是大片能站两个人的空地。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；红墙均匀受光，向四周自然变深，人的影子不落在墙上；色温中性。',  # V7.97: frontal soft light
             play='两人并肩站在红墙前，各举一枚红色囍字剪纸凑在脸边，朝镜头笑；新娘倚着花窗侧身看镜头，新郎站在她面前；'
                  '新郎从花窗边探出身子，新娘歪头凑过来笑；两人脸贴脸的近景，身后是花窗和红墙。'),
))
_MODERN_HALL = Room('modern_hall', '圆窗条案', (
    RoomArea('table', '条案前',
             '喜嫁布景的主视角：影棚里一间正红色的新中式厅堂：画面右侧的正红色墙上嵌着一扇红漆圆形花窗，窗格是冰裂纹，'
             '窗后透着柔和的白光；圆窗下靠墙一张红漆明式长条案，案上只放一只红漆描金小礼盒；地面是同色的正红地台；'
             '条案左边是大片空地。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；墙面和地面均匀受光，向四周自然变深，人的影子不落在墙上，'
             '圆窗透出一点柔和的白光；红色是饱满的暖调正红，色温中性。',  # V7.97: frontal soft light
             play='两人一左一右倚着条案两头，头歪向对方，朝镜头笑；新娘倚着条案一角，新郎站在她面前低头说话；'
                  '新郎从礼盒里拿出一个红包递给新娘，两人相视而笑。'),
), image_version=4)  # 2026-11-14: velvet true red with fall-off, like red_light (fix-20261114)
_CHINESE_CELEBRATION_ROOMS = (_RED_LIGHT, _LATTICE_RED, _MODERN_HALL, _xi_sign, _retro_street,
                              _VERMILION_LIGHT._replace(retired=True), _lattice_wall._replace(retired=True),
                              _retro_red._replace(retired=True), _red_backdrop._replace(retired=True),
                              _lantern_hall._replace(retired=True))
# V7.160 (2026-11-17, user: 现在开始弄喜嫁风格 … 每个场景都要重做): every 喜嫁 room made again by Gemini Nano Banana 2.1, one cleaned
# reference each from 参考照/喜嫁 (single frames cut from the collages for 花窗, 圆窗 and 接亲; data/style-review/xijia-scenes/v4),
# velvet true red at a mid-deep value with fall-off (the old 囍字布景 was bright orange-red, warmth 155); a new camel wall with a
# red 囍 for 秀禾 and 龙凤褂 after X18 and X44. Words follow the new pictures; framing rules stay (V7.93).
# V7.169: 囍字布景 is its pre-V7.160 picture and words again (user: 还是用之前那张囍字布景图吧); _XI_SIGN_V4 is unused.
# V7.219 (2026-11-23, user: 这种禁止词删除做吧): the shadow bans dropped from the 喜嫁 light text; 参考照/喜嫁新中式2 has window
# shadows on the wall. Pictures unchanged.
_RED_LIGHT_V4 = Room('red_light', '红墙光影', (
    RoomArea('wall', '红墙前',
             '喜嫁布景的主视角：影棚里一整卷饱满的暖调正红色纸质无缝背景，表面平滑哑光，从墙面顺着柔和的弧面铺到同色的地面，整个画面是同一种红；画面里没有任何陈设，人站在红色背景前。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；红墙单独均匀受光，人站的那片墙面最亮，向画面四周和顶部自然变深，地面比墙略暗；红色是饱满的暖调正红，像中国红，色温中性。',
             play='两人贴近站在红墙前，头歪向对方，一起朝镜头比心、开心地笑；新娘举着捧花欢呼，新郎在一旁拍手；新郎俯身贴在新娘脸颊边，新娘笑着看镜头；新娘转身，裙摆扬起，新郎在一旁看着她笑；两人并肩坐在两把弯木椅上，一起双手捧着脸颊，看着镜头笑；新娘举着一枚红色囍字牌，新郎从旁边探出头；新娘坐在地上让裙摆向两侧铺开，一手举着捧花过头，新郎站在她身后抱臂或插兜笑；新郎从身后环抱新娘的腰，新娘双手举过头顶比心，新郎的头从她手臂下探出来；新郎凑到新娘脸旁，一手指向镜头，新娘歪头贴着他笑；新娘站在前面双手捧脸，新郎在她身后抱臂歪头，从画面一侧探进来；新郎从画面外伸手递来一束捧花，新娘双手捧脸惊喜地笑；新娘一手叉腰一手比 OK，新郎在旁边也比 OK，两人头歪向同一侧。'),
), image_version=9)  # V7.298 (user: 红色影棚太淡了): deeper red, corners lifted (xijia2-scenes/v12-red-light)
# V7.210 (2026-11-23, user: 场景和服饰合成…还是站在背景前，根本没利用环境…桌子上有花瓶，正常我们人拍照就是和他们在同一个水平线上):
# the old picture had a knee-high stool at the far left, so a 七分身 shot never showed the vase. The new picture
# (xijia-scenes/v8) has a waist-high stand whose pomegranate branches reach chest-to-head height and a screen set off
# the wall. V7.298 (2026-11-28, user: 太老气了 … 花几和木窗古朴的样式 … 就这张): redrawn after new refs 22/27/35 of
# 参考照-按场景/喜嫁 (carved aged-wood 隔扇, waist-high stand with a 回纹 apron); Gemini, 2 pictures in all. Test, n=1 each: the unchanged preview shot now shows the branches beside the bride (bride 0.600 vs 0.558).
_LATTICE_RED_V4 = Room('lattice_red', '红色花窗', (
    RoomArea('wall', '花窗前',
             '喜嫁布景的主视角：影棚里一整面平滑哑光的正红色墙；画面左侧离墙不远立着一张做旧的暖棕色木质高花几，几面到人的腰部，几面下有一圈回纹镂空牙子，细直的几腿，下面一层细格板，几上一只青花瓷瓶，插着挂满红石榴的枝条和橙红色的花，花枝伸到人胸口到头顶的高度；画面右侧一扇做旧的深棕色雕花木隔扇立在墙前，上半部是细密的传统雕花窗格，透出后面的红色，窗格下是一块浮雕花卉的木裙板，木头有细腻的旧木包浆；地面是比墙略暗的正红色。人站在花几旁，新娘紧挨着石榴花枝，或倚着花窗屏风。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；红墙均匀受光，向四周自然变深；色温中性。',
             play='新娘站在花几旁，一手轻扶身边的石榴花枝看镜头，新郎在她身后低头看着她笑；两人并肩站在花几旁，各举一枚红色囍字剪纸凑在脸边，朝镜头笑；新娘倚着花窗屏风侧身看镜头，新郎站在她面前；新郎手扶花窗边框，新娘歪头靠过来，两人头靠头的近景；两人躲在花窗屏风后面，只探出头和一只手朝镜头招手，新郎在上、新娘在下；新娘站在花几和屏风之间，双手把捧花拿在身前，新郎侧身从画面一侧探进来看着她；新郎一手叉腰、一手指向新娘，新娘一手叉腰歪头笑；新郎抬起一只手臂欢呼，新娘靠着屏风也举起手里的捧花；新郎侧身倚着花几，新娘朝他倾身，头靠在他肩上看镜头；新娘双手举到头顶，捏着一枚红色囍字剪纸，笑着看镜头；新娘靠着屏风、一手叉腰，新郎弯腰凑到她脸旁；隔着前景虚化的窗格拍两人头靠头，窗格只做一圈模糊的前景。',
             staging='两人紧挨着站，落脚在深色木花几旁，和左边的花几、右边的木格花窗屏风站成一排（离墙一样远）；新娘紧挨着花几上的石榴花枝，或倚着花窗屏风。',
             placed=True),
), image_version=7)  # V7.298: aged carved-wood stand and 隔扇 (xijia2-scenes/v12-lattice-red)
_MODERN_HALL_V4 = Room('modern_hall', '圆窗条案', (
    RoomArea('table', '条案前',
             '喜嫁布景的主视角：影棚里一间正红色的新中式厅堂：墙正中嵌着一扇圆形花窗，窗格是冰裂纹，窗后透着柔和的暖白光；圆窗下离墙不远是一张修长的红漆明式条案，案面到人的胯部，条案右端一只白底红囍字的瓷瓶插着几枝深红色的花，花到人肩膀到头顶的高度；画面左侧的高花架上是一大簇深红色的花，到人胸口到头部的高度；右边缘露出一扇深色木花窗，墙角有几只陶罐和橙红色的果枝；地面是比墙略暗的正红色。人站在条案右端旁，一手扶着条案，身旁是瓷瓶和红花，或站在左侧花架旁。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；墙面和地面均匀受光，向四周自然变深，圆窗透出一点柔和的白光；红色是饱满的暖调正红，色温中性。',
             play='新娘站在条案右端旁，一手扶着条案，侧身靠近瓷瓶里的红花看镜头，新郎站在她身后；两人一左一右倚着条案两头，头歪向对方，朝镜头笑；新娘倚着条案一角，新郎站在她面前低头说话；新郎从瓷瓶里抽出一枝红花递给新娘，两人相视而笑。'),
), image_version=7)  # V7.211: the table nearer, the vase at shoulder height (interaction-scenes-v7.211)
_XI_SIGN_V4 = Room('xi_sign', '囍字布景', (
    RoomArea('backdrop', '背景前',
             '影棚里正红色的无缝背景，从墙面弧形过渡到同色地面；画面右侧的地上立着一个将近一人高的立体红色「囍」字摆件，表面是哑光的正红；地上零星撒着红色的彩纸屑；画面左侧和中间是红墙。人站在「囍」字旁，或从「囍」字后面探出头。',
             '一盏很大的柔光箱在镜头正前方略高处，正面照亮两人，两侧脸亮度接近；「囍」字在地上投下柔和的影子，背景中间稍亮、四周和上方渐渐变深；红色是中等偏深的正红，不发橙，色温中性。',
             play='两人一左一右从「囍」字后面探出头笑；新娘倚着「囍」字，新郎在一旁比心；两人把手里的彩纸撒向空中，仰头大笑；新郎把新娘拦腰抱起，新娘举着捧花欢呼；两人一人举一只红气球站在「囍」字旁，朝镜头笑。'),
), image_version=4)
_TAN_WALL_V4 = Room('tan_wall', '驼色囍字墙', (
    RoomArea('wall', '囍字墙前',
             '喜嫁布景：一面暖驼色、带细微斑驳肌理的影棚背景墙，墙的左上方挂着一个很大的正红色剪纸「囍」字；墙脚左侧是一张深色旧木小矮柜，柜上一只红色小陶瓶插着几枝红色干花枝，柜里放着一个米色小灯笼；矮柜旁的地上放着一只白底红囍字的陶罐和一只深红色陶罐；画面中间和右侧是干净的空墙，地面是和墙同色、略暗的驼色。人坐在矮柜旁的木凳上，或站在囍字下。',
             '柔和的主光从左前方照来，正面照亮两人，墙面中间最亮，向四角渐渐变暗成深驼色，木柜和陶罐有柔和的明暗；颜色温暖复古，驼色不发黄不发灰，红色是饱满的正红，色温中性偏暖。',
             play='新娘穿秀禾或龙凤褂坐在矮柜旁，新郎站在她身后搭着她的肩，两人看镜头笑；两人站在囍字下，各举一枚红色囍字剪纸凑在脸边；新郎朝镜头挥手，新娘歪头靠着他笑；新娘双手捧着红陶罐，新郎在一旁看着她笑。'),
), image_version=4)  # V7.169: corners lighter, nothing at the right edge
_RETRO_STREET_V4 = Room('retro_street', '复古接亲', (
    RoomArea('road', '林荫路',
             '复古接亲外景的主视角：老城区一条安静的梧桐林荫路，枝叶在头顶连成绿荫，两边是修剪整齐的矮绿篱和浅米色的老楼；路中间偏右停着一辆黑色的老式轿车，车头扎着一朵大红绸花，两条红绸带拉到车身两侧；灰色柏油路面干净平整，零星落着几片红色纸屑。人站在婚车旁的路上。',
             '晴朗的白天，阳光从树叶间透下来，路面和车身上有斑驳的光斑，树荫下是深绿的暗部；饱和度适中，红绸是饱满的正红，白平衡准确，不发黄。',
             play='两人从婚车旁并肩走向镜头，新娘提着裙摆笑；新郎在路中间把新娘拦腰抱起转圈；两人朝镜头挥手欢呼；新郎戴着墨镜靠在车头，举起一个红包朝镜头晃，新娘在一旁笑。'),
    RoomArea('car', '婚车旁',
             '同一条林荫路上那辆黑色老式婚车旁：车头的大红绸花和红绸带，镀铬的车灯和格栅，身后是梧桐和绿篱；人站在车旁。',
             '阳光从树叶间透下来，车身反着一点天光，人物面部受光清楚；色彩有一点复古胶片的质感，白平衡准确，不发黄。',
             play='新郎拉开车门，新娘提着裙摆准备上车，回头看镜头笑；两人倚着车身并肩站，新郎双手插兜；新娘坐在打开车门的后座边上，新郎俯身看她；两人靠在车头两侧，隔着红绸花相视而笑；新郎戴着墨镜坐在驾驶座，探出车窗朝新娘挥手，新娘站在车边捂嘴笑。'),
    RoomArea('hedge', '绿篱边',
             '同一条林荫路边：一排修剪整齐的矮绿篱，身后是粗大的梧桐树干和浅米色的老楼，脚下是路边；人站在绿篱前。',
             '树荫下的柔和光线，叶缝里漏下少量光斑，人物面部受光清楚；白平衡准确，不发黄。',
             play='新娘倚着梧桐树干，新郎站在她面前低头说话；两人坐在路沿上，裙摆铺在地上；新郎从身后搂住新娘，两人脸贴脸看镜头；两人额头相抵的近景。'),
), image_version=5)
# V7.212 (2026-11-23, user: 参考参考照\喜嫁新中式2 新增新的场景 … 驼色囍字墙场景去掉，基本没用，用大笔囍字米墙 … 红幔厅堂 书法长幅黑底
# … 加上 … 别人怎么做，你就怎么做): six sets made by Gemini Nano Banana 2.1 from one reference each (refs 10, 50, 39, 61,
# 70, 35; data/style-review/xijia2-scenes/v1), each keeping its reference's red and light (two lifted back to the
# reference's brightness). Gemini wrote wrong characters on 婚书挂轴, 灯笼风筝, 书法长幅 and 红幔厅堂; GPT whole pictures
# (xijia2-scenes/v2) were less real (user: 还是Gemini 2.1的真实…修Gemini 2.1的图), so the Gemini pictures keep everything
# but their wrong characters: strokes erased locally, rewritten by gpt-image-2.6-sunburst in the same hand and pasted back
# (v3; v4 for 书法长幅 and 灯笼风筝, user: 你只需要改正错误的字…你把字弄得这么正，一看就很假). The play lines carry the props and poses of those references.
_HUNSHU_SCROLL = Room('hunshu_scroll', '婚书挂轴', (
    RoomArea('scroll', '婚书前',
             '喜嫁布景的主视角：影棚里一块带手绘斑驳肌理的暖调朱红色背景布，从墙面顺着弧面铺到同色的地面；画面中间偏右挂着一幅很长的婚书挂轴，米白色宣纸边框，中间是红纸，右边是两个大大的黑色毛笔字「婚書」，左边是三列竖排的黑色毛笔小楷繁体字「玉錦繁花人間煙火今已尋得良人」「欣燕爾之喜他日紅塵阡陌滄海桑田」「仍能共赴白首自不相負」，挂轴下端到人的腰部；挂轴左边不到一米处是一张深色车木腿的小圆高几，几面到人的腰部，几上一只灰白斑驳的旧陶罐，插着深红色的百合、垂落的深红和米白色苋花与细枝条，花枝到人胸口到头顶的高度；地上零星落着几片红色和金色的彩纸屑。人站在高几和挂轴之间，一侧紧挨着花，身后是婚书。',
             '正前方明亮柔和的大面积柔光，两人和挂轴最亮，背景布有细微的深浅斑驳，四周略微变深；红色是偏暖的朱红，饱满明亮，色温中性。',
             play='两人站在婚书下，把手里的彩纸撒向空中，仰头大笑；新娘向后勾起一只小腿、双手背在身后歪头笑，新郎在一旁弯腰大笑；新郎双手展开一卷婚书卷轴举在胸前，新娘凑过来指着上面的字；新郎提着一只红绸绣球，新娘拉着红绸的另一端，两人隔着红绸相视而笑；新娘倚在高几旁低头闻花，新郎从她身后探出头看镜头；两人一起朝镜头挥手。',
             staging='两人紧挨着站，落脚在小圆高几和婚书挂轴之间的地面上，和高几站成一排（离墙一样远）；新娘紧挨着高几上的花枝，身后是婚书，挂轴下端在两人腰部。',
             placed=True),
), image_version=2)  # V7.213: body text all traditional (xijia2-scenes/v5)
_PAPER_KITE = Room('paper_kite', '纸墙风筝', (
    RoomArea('board', '风筝纸板前',
             '喜嫁布景的主视角：影棚里一整面鲜亮饱满的正红色墙，黑色的地面上零星落着红色花瓣；墙前正中立着一大块米黄色竹帘纹纸板，上面贴着一只很大的红色金鱼风筝，鱼尾长长地垂下来，周围贴着几张菱形的红色囍字剪纸；画面左侧是两只高低不同的深色木花几，几上是红色果枝和红花的插花、一把红色折扇和几只红色小礼盒；画面右侧离纸板不到一米，是一串从地面叠到人头顶高度的红色囍字纸灯笼，旁边一张旧木凳上叠着几只扎红绳的礼盒，后面立着一扇深色木格花窗，地上散放着几只红灯笼。人站在纸板正前方，或站在纸板和灯笼串之间，一侧紧挨着灯笼。',
             '正前方明亮的柔光，正红墙鲜艳饱满，纸板干净明亮，墙面四周略微变深，黑色地面是深暗部；色温中性。',
             play='新娘双手端着一盘红枣、花生和桂圆的喜果，新郎从盘里抓起一把朝镜头递过来，两人看镜头笑；两人一起把一张很大的红色囍字剪纸举在胸前，从剪纸上方探出头；新郎坐在地上提着一只红绸绣球，新娘站在他身旁拉着红绸，低头看他笑；新娘捧着一只装满喜糖的囍字礼篮，新郎俯身凑到她脸边；新郎用一条红绸遮住半边脸，新娘一手托腮朝镜头眨眼；两人站在风筝下歪头靠在一起比心。',
             staging='两人紧挨着站，落脚在米黄色竹帘纸板的正前方，和两侧的深色木花几、旧木凳站成一排（离墙一样远）；一侧紧挨着囍字纸灯笼串。',
             placed=True),
))
_LANTERN_KITE = Room('lantern_kite', '灯笼风筝', (
    RoomArea('lanterns', '灯笼柱旁',
             '喜嫁布景的主视角：影棚里一面深红色的墙；画面左侧离墙不远，是三根由圆形纸灯笼从地面一直叠到画面上方的灯笼柱，灯笼是橙红和浅橙色的，上面是黑色毛笔字「囍」「新婚快乐」「吾家有喜」；灯笼柱前一张深色旧木矮凳，凳上一只木盒插着松散的花，有粉色、红色、白色和橙色的花和绿叶，花到人的腰部到胸口；画面右上方挂着一只很大的彩色金鱼风筝，鱼尾向下垂；地上铺着一块米白和红色花纹的旧地毯。人站在地毯上，一侧紧挨着插花和灯笼柱，头顶右上方是风筝。',
             '正前方柔和的大面积柔光，深红墙饱满，四周略微变深；灯笼是暖暖的橙色，像被点亮一样柔和发光；色温中性。',
             play='新娘双手捧着一大盘柿子举到脸边，侧头看镜头嘟嘴，新郎在她身后笑；两人各拿一个柿子挡住一只眼，一起朝镜头笑；新郎双手抱胸歪头看镜头，新娘竖起一根手指放在唇边；新娘坐在地毯上让裙摆铺开，手捧捧花，新郎在她身后俯身比心；两人站在灯笼柱旁，新郎从身后搂住新娘，两人脸贴脸笑。'),
))
_BRUSH_XI = Room('brush_xi', '大笔囍字', (
    RoomArea('board', '囍字纸墙前',
             '喜嫁布景的主视角：影棚里一面深红色的墙，从墙面弧形过渡到同色的深红地面；墙前正中立着一大块米色宣纸背景板，从画面上方一直垂到地面，上面是一个很大的红色毛笔大字「囍」，笔触飞白有力，字下方是一枚方形的红色印章，印文是「今日大婚」，纸面零星有几点碎金；纸板两侧是深色木花几和茂盛的红色、金色花艺，花到人胸口到头顶的高度，花丛里点缀着红色折扇、红灯笼、铜烛台和红色小茶具。人站在大「囍」字正下方，两侧紧挨着花艺。',
             '正前方明亮均匀的柔光，米色纸板干净明亮，两侧深红墙和花艺略暗，四周自然变深；色温中性。',
             play='新郎单膝跪地，双手把一束红玫瑰递给新娘，新娘一手捂嘴笑；两人并肩站在大囍字下，各举一个红色「喜」字牌挡在胸前；两人凑在一起，各把一枚小小的红色囍字剪纸贴在脸颊边，嘟嘴看镜头；新郎从身后把新娘拦腰抱起，新娘一只手臂高高举起欢呼；新娘靠在新郎背后探出头，新郎双手插兜看镜头笑。',
             staging='两人紧挨着站，落脚在大「囍」字纸板的正下方，和纸板两侧的深色木花几站成一排（离墙一样远），两侧紧挨着花艺，花枝在两人胸口到头顶的高度。',
             placed=True),
))
_VELVET_HALL = Room('velvet_hall', '红幔厅堂', (
    RoomArea('chairs', '太师椅前',
             '喜嫁布景的主视角：一间中式喜堂。身后是从高处垂到地面的深红色丝绒帷幔，左上方挽成一道垂花幔，帷幔前挂着几串红色的囍字小灯笼；正中挂着一幅长长的婚书挂轴，米白色边框，中间红纸上是竖排的黑色毛笔行书和「婚書」二字；挂轴下面是两把深色木雕太师椅，中间一张深色窄木桌，桌上一只白底红囍字小瓷瓶插着橙红色的果枝，两只红色小茶杯，桌前垂着一条红色桌旗，上面是竖排的黑色毛笔字「百年佳偶」；前景地面上是一片低矮茂密的红色、粉色玫瑰和牡丹花丛，高到人的膝盖。人站在花丛后面、太师椅旁，或坐在太师椅上。',
             '正前方柔和的光，人和太师椅最亮，丝绒帷幔的褶皱有柔和的明暗，四周和上方渐渐变深；红色是深沉的丝绒红，色温中性。',
             play='新郎站在太师椅旁朝镜头挥手，新娘坐在另一把太师椅上，一手托腮朝镜头笑；两人一左一右坐在太师椅上，一起朝镜头挥手；新娘站在新郎身旁，一手轻托新郎的脸颊歪头看他，新郎双手背在身后看镜头笑；新娘手拿一束花站在花丛后，新郎牵着她的手看镜头；新郎掀起新娘头上的红盖头，新娘仰脸看着他笑。',
             staging='两人紧挨着站，落脚在两把太师椅和窄木桌所在的地面上，和桌椅站成一排，站在太师椅旁、前景低矮花丛的后面；前景的玫瑰牡丹花丛挡住两人膝盖以下的裙摆和裤腿。',
             placed=True),
), image_version=2)  # V7.213: body text all traditional, 尘 fixed (xijia2-scenes/v5)
_CALLIGRAPHY_BANNERS = Room('calligraphy_banners', '书法长幅', (
    RoomArea('bench', '长凳前',
             '喜嫁布景的主视角：一个黑色背景的影棚，黑色的地面；画面上方垂下一排四幅长长的朱红色纸条幅，挨着挂成一面，条幅下沿在人的胸口高度，下方露出黑色的墙；从左到右是黑色毛笔大字「吾家有喜」「佳偶天成」「我们结婚了」「百年好合」，条幅上端被画面上沿截掉，最上面的字只露出一部分或不在画面里，每幅旁边竖排大写拼音；两侧垂着深红色的丝绒帷幔；画面中间偏右放着一张浅木色的长条矮凳，凳旁和地上是几瓶红色和金色的插花、一篮红苹果和几只散落的苹果，左侧是一张铺红丝绒的小台子，台上和台边各有一盏竹编小灯笼。人坐在矮凳上，或站在矮凳前、条幅下。',
             '正前方偏高的柔光，两人和红纸条幅明亮饱满，下方的黑墙和地面是深黑色，反差强；色温中性。',
             play='两人并肩坐在长木凳上，各提一盏竹编小灯笼举到脸边，朝镜头笑；新郎站着手提一盏竹编灯笼，新娘一手叉腰、一手提着灯笼看镜头；新郎从身后搂住新娘，新娘双手在胸前比心；新娘坐在长凳一端，新郎坐在另一端歪身靠过来，两人头靠头；两人站在条幅下，一起朝镜头比 OK。',
             staging='两人紧挨着站，落脚在浅木色长条矮凳所在的地面上，和矮凳站成一排，站在矮凳旁或矮凳前，身后是垂落的朱红条幅。',
             placed=True),
), image_version=2)  # V7.213: 百年好合 laid out like the other three banners, duplicate pinyin removed (xijia2-scenes/v5/cb)
# V7.221 (2026-11-23, user: 这种的场景你不做？… 场景图开始做啊 … 修图也用Gemini … 继续): a set after
# 参考照/喜嫁新中式2 Camera_XHS_1795452843434 (blind-stripe shadow, 婚书, bamboo lanterns, gold confetti), made by Gemini
# Nano Banana 2.1 from that photo with the couple removed; its wrong characters rewritten by Gemini 2.1, 3–4 per crop
# (data/style-review/xijia2-scenes/v6).
_BLIND_SCROLL = Room('blind_scroll', '百叶婚书', (
    RoomArea('scroll', '婚书前',
             '喜嫁布景的主视角：影棚里一整面饱满的正红色墙，脚下是黑色的地面，铺满红色花瓣和金色彩纸屑；画面右侧高处挂着一幅婚书挂轴，米白色边框，中间红纸上是两个大大的黑色毛笔字「婚書」和三列竖排的黑色毛笔小楷繁体字，挂轴下端到人的胸口；画面左侧是一张深色木圆桌，桌面到人的腰部，桌上一只灰白斑驳的陶罐插着红色、橙色和黄色的花与枝条，桌下地上一罐红玫瑰；圆桌旁的地上立着两只竹编灯笼，一只上面是红色的「吾家有喜」，挂轴下方的地上还有一只贴着红色「囍」字的竹编灯笼；空中干干净净，没有飘落的彩纸。人站在圆桌和挂轴之间的空地上，一侧紧挨着圆桌和灯笼。',
             '正前方明亮柔和的大面积柔光，两人和挂轴最亮，脸是正面柔光；墙面四周自然变深；红色是饱满的正红，色温中性。',
             play='新郎双手扯开一条长长的红绸举过头顶，新娘举起捧花仰头欢呼；两人把手里的金色彩纸撒向空中，仰头大笑；新娘双手捧着捧花举到脸边，新郎从她身后探出头看镜头；新郎一手提起一只竹编灯笼举到两人脸旁，新娘靠在他肩上笑；两人一人拉着红绸的一端，隔着红绸相视而笑；新郎从身后搂住新娘，两人一起朝镜头挥手。',
             staging='两人紧挨着站，落脚在深色木圆桌和右侧挂轴之间的地面上，和圆桌的桌脚站成一排（离墙一样远）；新娘在靠圆桌和竹编灯笼的一侧，桌面在两人腰部，挂轴下端在两人胸口；靠近镜头的灯笼挡住一小段裙边。',
             placed=True),
), image_version=4)  # V7.222: blind-stripe light removed from the wall (xijia2-scenes/v7)  # V7.242: stem joined
# V7.238 (2026-11-24, user: 百叶婚书 场景图 空中不要彩条): no confetti in the air; scattered confetti on the floor stays. Gemini 2.1
# removed it, the scroll kept from the old picture except under confetti, 尋得良/自 rewritten one crop per column (xijia2-scenes/v8).
# V7.242 (2026-11-24, user: 桌子上往左边伸长的那根叶子，中间的枝呢？现在是悬空飘着？… 修吧): the leafy spray's stem joined into
# the arrangement and a loose twig removed; Gemini 2.1 on a crop, only the gap pasted back (xijia2-scenes/v9).
# V7.246 (2026-11-24, user: 喜嫁 新增一个这个背景 … 尽可能复刻他的构图，布景，审美): a set after 参考照/喜嫁新中式2 refs
# 1795452797269–1795452817750 (rust-red painted backdrop with leaf shadows, black floor, rosewood armchair, rosewood stand
# with a cloisonné vase and a round paper-cut 囍, a lattice screen at the left). Gemini Nano Banana 2.1 from ref
# 1795452810307 with the title erased locally and the couple removed (data/style-review/xijia2-scenes/v10). The paper-cut
# 囍 is stylised as Gemini drew it (user: 不要管喜，就用这个图).
_ROSEWOOD_CHAIR = Room('rosewood_chair', '红木圈椅', (
    RoomArea('chair', '圈椅旁',
             '喜嫁布景的主视角：影棚里一块手绘做旧的锈红色背景布，暖调的朱红和砖红深浅交错，有细腻的云雾状斑驳肌理，垂到黑色的地面；画面中间是一把深色红木明式扶手椅，椅背中间有镂空雕花；椅子右边不到一米是一张深色红木高几，几面到人的腰部，几腿之间有回纹木格；几上一只彩色景泰蓝细颈花瓶，插着深红色的玫瑰和牡丹，点缀几枝黄色小花和细枝，花束高到人的头顶，几面上还放着一捧深红色的花；几面前垂着一张很大的圆形红色剪纸「囍」，下半部是龙凤和花纹的镂空；画面左侧边缘立着一扇深色木框中式花窗隔扇，上半部是回纹窗格，下半部是兰草浮雕。人坐在扶手椅上或站在椅旁，一侧紧挨着高几上的花。',
             '正前方柔和的大面积柔光，脸是正面柔光；背景布右上方有窗外树叶投下的柔和斜向光影，向画面中间渐渐消失；墙面四周自然变深，黑色地面是深暗部；红色是暖调的锈红，色温中性偏暖，不发黄。',
             play='新娘坐在扶手椅上，双手在膝前拿着一把金色团扇，新郎站在椅子后侧，一手搭在椅背上，两人看镜头笑；新郎站在椅旁双手举起一块红盖头，从新娘头顶掀开，新娘坐着仰脸看他笑；新娘坐在扶手椅上，新郎从椅后俯身亲吻她的额头，新娘闭眼微笑；两人并肩站在高几旁，新郎双手捧一束红玫瑰，新娘挽着他的手臂看镜头；新郎站在新娘身后，替她扶正发髻上的金色发簪，新娘手拿团扇低头笑；新郎双手捧一张红色剪纸「囍」字放在胸前，歪头朝镜头眨眼，新娘在一旁用手指着他笑；两人额头相抵、闭眼微笑的近景；新娘手捧团扇独坐扶手椅，侧身看镜头，裙摆在脚边铺开；新郎站在椅后，双手搭在新娘肩上，弯腰凑到她脸旁，两人头靠着头朝镜头笑；新娘把戴戒指的手贴在脸边，眨一只眼，新郎歪头贴着她笑；新郎一手指向新娘、一手举着红色囍字团扇，新娘站在椅旁，一手叉腰歪头笑；新娘独自站在高几旁，一手扶着椅背，另一手轻托团扇，侧身看镜头，裙摆拖在地上。',
             staging='两人分站在家具的两侧：新娘站在红木扶手椅左边那块空着的地板上，紧挨着扶手椅；新郎站在红木高几右边空着的地板上，紧挨着高几；扶手椅和高几在两人中间，两人和家具离墙一样远，都不和家具重叠，也不挡住服饰。',
             placed=True),
), image_version=3)  # V7.248's 4K picture is not used (user: 4k的都停用): back to the 2K one, data/style-review/xijia2-scenes/v11-4k
# V7.213 (2026-11-23, user: 算了圆窗条案 灯笼风筝场景都去掉 … 还有复古接亲场景，去掉 … 喜字布景也去掉): all four retired;
# old photos still find them.
_CHINESE_CELEBRATION_ROOMS = (_RED_LIGHT_V4, _LATTICE_RED_V4, _MODERN_HALL_V4._replace(retired=True), _xi_sign._replace(image_version=5, retired=True),
                              _HUNSHU_SCROLL, _PAPER_KITE, _LANTERN_KITE._replace(retired=True), _BRUSH_XI, _VELVET_HALL, _CALLIGRAPHY_BANNERS, _BLIND_SCROLL, _ROSEWOOD_CHAIR,
                              _RETRO_STREET_V4._replace(retired=True), _TAN_WALL_V4._replace(retired=True),
                              _VERMILION_LIGHT._replace(retired=True), _lattice_wall._replace(retired=True),
                              _retro_red._replace(retired=True), _red_backdrop._replace(retired=True),
                              _lantern_hall._replace(retired=True))

# V7.70 (2026-11-06, user: 现在开始弄参考照\森系草坪吧，我们新增一个风格 森系草坪 … 发参考图，做5个): five lawn sets, each made
# from one of the reference photos (data/style-review/lawn-scenes/v1); one area each.
_GARDEN_LAWN_ROOMS = (
    Room('open_lawn', '开阔草坪', (
        RoomArea('lawn', '草坪中央',
                 '森系草坪的主视角：一片开阔平整的大草坪，修剪整齐，远处是一排茂密的深绿色树林，树林前一条浅色小径横穿草坪；'
                 '前景落着一片柔和的树影；草坪中央是大片能站两个人的空地。',
                 '柔和的天光，人物受光清楚，草坪是浓郁偏深的绿，远处的树林更深，有深浅层次；色温中性。',
                 play='两人牵手在草坪上朝镜头跑来，新娘提着裙摆笑；新郎把新娘抱起转圈；'
                      '两人张开双臂欢呼，把捧花抛向空中。'),
    ), image_version=3),  # V7.103: greens about a quarter darker by hand (lawn-scenes/v2)
    Room('flower_arch', '花艺拱门', (
        RoomArea('arch', '拱门前',
                 '森系草坪上的仪式布景：一座由白色和浅粉色花朵、绿叶搭成的花艺拱门，花枝自然垂落；拱门右侧立着白色古典雕塑和石柱；'
                 '前景两侧摆着几把浅木色弯木椅子，中间留出通道；身后是茂密的绿树；拱门前的草坪上零星落着白色花瓣，是能站两个人的空地。',
                 '柔和的阴天天光，花艺和雕塑受光柔和，身后的绿树偏深；色温中性。',
                 play='两人并肩站在拱门下，新娘挽着新郎的手臂看镜头；新郎把新娘的手举过头顶，两人一起欢呼；'
                      '新郎从身后拥抱新娘，两人脸贴脸笑；两人在拱门下深情对视。'),
    ), image_version=4),  # 2026-11-14: one whole statue on the column (fix-20261114)
    Room('dessert_table', '草坪甜品桌', (
        RoomArea('table', '甜品桌旁',
                 '森系草坪上的派对布景：几幅浅绿白色的纱幔从高处垂下，交叉搭成拱形，纱幔后隐约是一座灰色的石头小建筑和绿树；'
                 '画面左侧一张铺白桌布的长桌，桌上摆着面包、水果、甜点、香槟和香槟杯，桌下和纱幔边点缀着白色绣球花和绿植；'
                 '右侧一只木桶插满白花绿叶；中间是能站两个人的草坪空地。',
                 '柔和的阴天天光，纱幔微微透光；色温中性。',
                 play='两人站在甜品桌旁举杯相碰，朝镜头笑；新娘把花瓣撒向空中，新郎在一旁欢呼；'
                      '新郎把新娘抱起，新娘的裙摆和纱幔一起飘起；两人从纱幔间探出头笑。'),
    ), image_version=4),  # 2026-11-14: drapes on frames, clear desserts, garden house (fix-20261114)
    Room('petal_path', '花瓣小路', (
        RoomArea('path', '花路旁',
                 '森系草坪上的花瓣小路：开阔起伏的草坡上，一条由粉色、白色和浅橙色花朵铺成的弯曲花路，从画面前方蜿蜒伸向远处；'
                 '远处是深绿色的松树林和淡淡的远山；花路旁是平整的草坪空地。',
                 '侧逆光，阳光从远处树林后斜照过来，在草坡上留下明暗的光带，花路被照亮；暗部清透，白平衡准确，不发黄、不发橙。',
                 play='新娘走在花路上，回头朝镜头笑，新郎在后面伸手牵她；'
                      '新娘坐在花路旁，裙摆铺在花瓣上，新郎蹲在她身边；两人站在花路中间额头相抵。'),
    )),
    Room('lighthouse', '灯塔栅栏', (
        RoomArea('fence', '栅栏前',
                 '森系草坪上的灯塔：一片青绿色的草坪，画面中间偏左立着一座红白条纹相间的小灯塔，顶上是红色灯室；'
                 '灯塔前后是一段白色木栅栏；远处是绿色的山坡和树林，天空是柔和的浅灰白色；灯塔右边是大片能站两个人的草坪空地。',
                 '柔和的阴天天光，色温中性略冷，色彩清新。',
                 play='两人一前一后跑过草坪，新娘张开双臂；新郎倚着白栅栏，新娘站在他面前回头看镜头；'
                      '新郎把新娘抱起，裙摆被风扬起；两人站在灯塔旁仰头大笑。'),
    ), image_version=4),  # 2026-11-14: one fence behind the lighthouse (fix-20261114, gpt-image-2.6-sunburst)
)
# V7.174 (2026-11-17, user: 现在开始森系草坪吧。参考 参考照\森系草坪 … 开始 … 都重做 … 一起做): every 森系草坪 room made again
# by Gemini Nano Banana 2.1, one cleaned reference each from 参考照/森系草坪 (collage cells for the arch, the dessert table and
# the lighthouse; data/style-review/lawn-scenes/v3), bright with no dark corners; two new sets after the references: a big
# tree with a tea table (L33) and a bench on a slope (L59). The petal path is now petals scattered on the lawn (L57).
# V7.215 (2026-11-23, user: 参考照\森系草坪 我们做出的成片根本不行，太low了 … 新旧两批都要兼顾。我们需要重新弄场景图和服饰 …
# 都用Gemini Nano Banana 2.1生成，长椅和甜品桌也重新弄 … 甜品桌 不要那些白布(只去掉纱幔)。长椅重新设计): the sets were bright
# yellow-green parks with props, while half of the references (and all ten new ones, 微信图片 307-316) are empty, close-mown
# rolling slopes under dark pines in soft overcast or dusk light. Three empty slopes now lead (the rolling slope again, a
# misty mountain lawn, a lake lawn) plus a white flower-cloud slope; the prop sets keep their layouts with soft light and no
# dappled sun. Gemini Nano Banana 2.1, one cleaned reference each (data/style-review/lawn-scenes/v4); each set's light follows
# its own reference, the bench and the petal path cooled locally (warmth 59 → 35, 40 → 25). The lighthouse is unchanged.
_OPEN_LAWN_V3 = Room('open_lawn', '起伏草坡', (
    RoomArea('lawn', '草坡上',
             '森系草坪的主视角：一大片修剪得很短、像绒毯一样平滑的草坡，几道柔和起伏的缓坡层层向远处延伸、慢慢升高；树只是画面角落里一小团暗而虚的深绿色树影（左侧一棵松柏，坡顶一条窄窄的深色树线），不入焦，不是一排清晰的松林。常用长焦对着身后升高的草坡拍：全身照里两人占画面高度约三分之一到一半，人比身后的草坡小得多，站在画面中下部，头顶上方留出一半以上的空草坡，坡顶线落在两人头顶上方，不穿过头颈，天空基本不入画；两人沿对角线一前一后错开，裙摆和拖尾顺着对角线铺开，不并排站成一排。人站在前景或中景的草坡上。',
             '阴天或太阳刚落山后柔和的天光，没有直射阳光和斑驳的光斑；光从画面一侧的前方斜着照过来，不是正前方的平光：朝光一侧的脸和裙面略亮，另一侧有很柔的阴影，明暗过渡很柔；脸和白纱没有边缘光、轮廓光，也没有闪光灯式的硬光；草坡有柔和的明暗渐变：近处深、中景稍亮、远处沉下去，起伏处有柔和的明暗，树影压成深色；画面低亮度、低反差，草是浓郁饱满的深绿，带一点橄榄调，不提亮成明亮的嫩绿或嫩黄绿；白纱是画面里最亮的颜色，但不过曝；色温中性。',
             play='新娘提着裙摆走在前面回头笑，新郎牵着她的手跟上；两人拉着手，新郎把新娘的手举过头顶让她转圈，裙摆和头纱扬起；两人面对面站在草坡上相望。',
             # V7.266 (2026-11-25, user: B): Seedream 5.5 left the pink and blue marker dots of the points flow in the art.
             staging='站在空草坡上，离左边那棵松柏有几步远、不挨着树干，身后是升高的草坡；周围没有别的陈设。',
             placed=True, outdoor=True),
), image_version=6)  # V7.215: a rolling slope with pines, after 微信图片 309
# V7.220: the set came out with a wall of pines and sky behind heads, front flat light and bright grass (grass
# luminance scene 73 -> art 84 -> shots 85-107; references 62-74): the words now say long lens from slightly above
# toward the rising slope, side light and no brightening. The picture made again (user: 做) from the same reference as a
# long-lens view: slopes fill the frame, a thin dark tree line at the top edge, no sky (the old prompt had asked for a
# pine row and a sky strip); a watermark line and a white dot copied from the reference painted out, warmth 38 -> 33.
_MIST_LAWN = Room('mist_lawn', '远山薄雾', (
    RoomArea('mist', '雾中草坪',
             '森系草坪：前景和中景是一片平整、修剪整齐的草坪；草坪后面是陡峭的青山和山崖，山上长满深绿的树木，山间飘着淡淡的白色薄雾，越远越朦胧，远处的山只剩淡淡的轮廓。人站在草坪上，身后是雾中的青山。',
             '阴天柔和的天光，山间有雾气，空气感强，没有直射阳光；草是浓郁饱满的深绿，远山被雾气冲淡成灰绿和灰蓝；画面中等偏暗、低反差，色温中性略冷。',
             play='两人牵着手在草坪上慢慢走，新郎侧头看新娘，新娘看着他笑；两人面对面拉着手，新娘微微后仰笑；新郎从身后拥抱新娘，两人一起望向远山。'),
))  # V7.215: after 参考照/森系草坪 55 (the couple removed by Gemini)
_LAKE_LAWN = Room('lake_lawn', '湖边草坡', (
    RoomArea('lake', '湖边草坡',
             '森系草坪：前景是一片开阔、修剪整齐的草坡，草坡尽头是一片平静的湖面，湖对岸是层层叠叠、长满深绿树木的山，远处的山渐渐变淡；天空干净，在画面上方。人站在草坡上，身后是湖面和远山。',
             '傍晚太阳快落山时柔和的天光，没有强烈的直射光；草是浓郁的深绿，湖面平静、是淡蓝灰色，远山从深绿到灰蓝；画面中等偏暗、低反差，干净安静，色温中性。',
             play='两人在草坡上牵手奔跑，头纱被风扬起；新娘提着裙摆走在前面回头看，新郎跟在后面；两人面对面站着，新郎低头亲吻新娘的额头。'),
))  # V7.215: after a lake cell of 参考照/森系草坪 46 (tower on the far hill erased locally)
_FLOWER_CLOUD = Room('flower_cloud', '白花云草坡', (
    RoomArea('flowers', '花团间',
             '森系草坪：一片宽阔起伏的长草坡，坡的左侧是一片整齐浓密的深绿色杉树林，沿着坡往远处延伸，远处是长满树林的山；草坡中景铺着一大片白色绣球花和白色小花堆成的花团，像一朵朵云落在草地上，绕成一个半圆，花团高低起伏，最高处到人的腰部；花团中间是一块能站两个人的草地，人站在这里时花团就在身旁和身前。',
             '多云时柔和明亮的天光，没有斑驳的光斑；草坡是浓郁饱满的绿，杉树林是深绿，白花干净柔和、保留花瓣层次，不过曝；色温中性。',
             play='两人站在花团中间面对面，新娘捂嘴笑，新郎看着她；新娘坐在花团边，裙摆铺开，新郎蹲在她身旁；两人在花团间相拥。'),
))  # V7.215: after the top cell of 参考照/森系草坪 21
_BIG_TREE_V3 = Room('big_tree', '大树草坪', (
    RoomArea('tree', '大树下',
             '森系草坪：草坪上一棵枝叶繁茂的大树，粗壮的树干在画面左侧，树冠在画面上方展开；树干右边几步远摆着一张铺白色桌布的小圆桌，桌面到人的腰部，桌上一只白瓷花瓶插着白色和浅绿色的花，还有两只茶杯，桌旁两把白色雕花铁椅；背景是一片茂密的绿树和灌木。人站在树干和小桌之间，一侧是树干、一侧是小桌，或坐在桌边的椅子上。',
             '阴天或薄云时柔和的天光，没有斑驳的光斑和硬树影，树荫下柔和通透；草是浓郁自然的绿，远处的树更深；色温中性，不发黄。',
             play='新娘坐在桌边，新郎站在她身旁牵起她的手，两人相视而笑；两人站在树下面对面，新郎牵着新娘的手轻吻手背；新郎倚着树干，新娘靠在他怀里；两人隔着小桌举起茶杯相碰。'),
), image_version=5)  # V7.215: the same layout in soft light, no dappled sun
_FOREST_BENCH_V3 = Room('forest_bench', '草坡长椅', (
    RoomArea('bench', '长椅旁',
             '森系草坪：前景是一道平缓隆起、修剪整齐的草坡；草坡上画面左侧摆着一张复古长椅，椅面和靠背是几条做旧的浅色木条，椅框、扶手和椅脚是弧形的黑色铸铁，侧对镜头，高度到人的腰部；长椅后面是一条浅灰色石板小路横过画面；小路后面又是一片草坡，再往后是一排高大茂密的绿树。人坐在长椅上，或倚着、坐在长椅的椅背上，长椅两侧是能站人的草地。',
             '薄云时柔和的天光，从一侧斜照过来，没有斑驳的光斑和硬树影；草是浓郁自然的绿，远处的树林更深；色温中性，不发黄。',
             play='新娘坐在长椅上，裙摆铺在草坡上，新郎坐在椅背上看向远处；两人并肩坐在长椅上，新娘把头靠在新郎肩上；新郎倚着椅背站着，新娘坐在长椅上回头看他笑；两人背对镜头坐在长椅上看着树林。'),
), image_version=5)  # V7.215: redesigned after 参考照/森系草坪 53 (the couple removed by Gemini)
_PETAL_PATH_V3 = Room('petal_path', '花瓣小路', (
    RoomArea('path', '花瓣路上',
             '森系草坪：一片起伏的长草坡，坡顶和右侧是一排高大的深绿色松树林，远处是层叠的山；草坡上撒着一条浅粉、白色和淡杏色玫瑰花瓣铺成的弯曲小路，从画面前方蜿蜒伸向坡上，越往远处越窄；花瓣薄薄一层平贴在草上，中间密、往两边渐渐稀疏，花瓣之间能看见草，没有整朵的花和花茎叶子；小路两侧是干净的草坡。人站在小路上，花瓣在脚边铺开。',
             '太阳快落山时柔和的侧逆光，从松林后斜照过来，在草坡上留下长长的柔和光带，松林边缘透亮；暗处是浓郁的深绿；色温中性，只带一点点暖意，不泛金、不发黄。',
             play='新娘沿着花瓣路走向坡上，回头看镜头，长长的头纱铺在花瓣上；两人站在花瓣路上面对面，牵着手相望；新郎在坡上张开双臂，新娘提着裙摆朝他走去；两人把花瓣抛向空中，仰头大笑。'),
), image_version=4)  # V7.215: a curving petal path on a pine slope, after the centre cell of 参考照/森系草坪 20
# V7.220 (2026-11-23, user: 这花是真花啊?不应该是铺满的花瓣吗 … 都改吧): the path was whole roses, sprigs and gypsophila heaped
# like a flower bed (as in reference 20); Gemini Nano Banana 2.1 edited only the path into loose petals lying flat
# (data/style-review/lawn-scenes/v5), everything else unchanged.
_FLOWER_ARCH_V3 = Room('flower_arch', '花艺拱门', (
    RoomArea('arch', '拱门下',
             '森系草坪上的仪式布景：一座白色花艺拱门，用白色玫瑰、白色绣球、白色小花和绿叶搭成，花枝自然垂落，拱门脚下堆着几丛白花；拱门右下角放着几把金色竹节小椅子；拱门后面是一排浓密的深绿树林。人站在拱门下，或站在拱门旁。',
             '阴天柔和的天光，白花干净柔和、保留花瓣层次不过曝，树林有自然的暗部；草是浓郁自然的绿，色温中性。',
             play='两人并肩站在拱门下，新娘挽着新郎的手臂看镜头；两人在拱门下面对面深情对视；新郎从身后拥抱新娘，两人脸贴脸笑；新郎把新娘的手举过头顶，两人一起欢呼。'),
), image_version=6)  # V7.215: the same layout, slightly darker soft light
_DESSERT_TABLE_V3 = Room('dessert_table', '草坪甜品桌', (
    RoomArea('table', '甜品桌旁',
             '森系草坪上的派对布景：湖边草坪上，画面右侧是一张铺白色桌布的长桌，桌面到人的腰部，桌上摆着白色多层蛋糕、几层甜点架、香槟杯和白色、浅杏色花艺，蛋糕和花艺到人胸口的高度；画面中间是一棵大树，背后是平静的湖面和湖边的绿树。人站在甜品桌旁，身旁是蛋糕和花艺。',
             '柔和的阴天天光，湖面反着天光，白色桌布和蛋糕干净柔和、不过曝；草是浓郁自然的绿，色温中性。',
             play='两人站在甜品桌旁举杯相碰，朝镜头笑；新郎从身后拥抱新娘，两人一起看向湖面；新娘用叉子喂新郎一口蛋糕，两人笑；两人站在大树下面对面，身后是湖面。'),
), image_version=7)  # V7.215: the gauze canopy removed (user: 只去掉纱幔), the table and its cloth kept
_LIGHTHOUSE_V3 = Room('lighthouse', '灯塔栅栏', (
    RoomArea('fence', '栅栏前',
             '森系草坪上的灯塔：一片青绿色的草坪，画面左侧立着一座红白条纹相间的小灯塔，顶上是红色灯室；灯塔前后是一段白色木栅栏，周围是几丛绿色灌木；远处是平缓的绿色山坡和树林，天空是柔和的浅灰白色；灯塔右边是大片草坪。人站在灯塔旁或栅栏前的草坪上。',
             '柔和的阴天天光，色彩清新，红白灯塔颜色清楚，红色是正红不发橙，四周不发黑；草坪是浓郁自然的绿，白平衡准确，不发黄。',
             play='两人一前一后走过草坪，新娘回头笑；新郎倚着白栅栏，新娘站在他面前回头看镜头；两人站在灯塔旁面对面相望；新郎把新娘抱起，裙摆被风扬起。'),
), image_version=5)
_GARDEN_LAWN_ROOMS = (_OPEN_LAWN_V3, _MIST_LAWN, _LAKE_LAWN, _FLOWER_CLOUD, _PETAL_PATH_V3, _BIG_TREE_V3, _FLOWER_ARCH_V3,
                      _FOREST_BENCH_V3, _DESSERT_TABLE_V3, _LIGHTHOUSE_V3)

# V7.71 (2026-11-06, user: 新增一个花房风格。参考参考照\花房，先弄场景图 … 继续 … 重试): six flower-house sets, each made from one
# of the six reference photos (data/style-review/flowerhouse-scenes/v1); one area each.
# V7.138 (2026-11-17, user: 花房、海岛 森系的「湖畔」房间都改): every 花房 and 海岛 picture and 森系 lake_shore darkened
# by hand toward the reference photos, in five bands top to bottom (gain = reference / room, smoothed, never brighter;
# floor 0.6 for 花房, 0.75 for 海岛 toward the brighter quarter of 参考照/海岛海岸 to keep the sunny days, 0.7 for the lake;
# data/style-review/room-darken/v1, originals in old/). Same edit as V7.137's meadow; its test lost bride likeness
# 0.645 -> 0.571 (n=3), the user took it.
_FLOWER_HOUSE_ROOMS = (
    # V7.140 (2026-11-17, user: 参考参考照\花房，重新弄场景图，现在得你只能留几个，现在得太没有质感，很平，没有层次感 …
    # 不留童话花房 … 压暖色，木柜不用提亮): six new sets made from words with two of 参考照/花房 each as reference for light
    # and materials only (data/style-review/flowerhouse-scenes/v2, gpt-image-2.6-sunburst 2K). Each names where the light
    # comes from, where its shadows fall and where the room goes dark; the old sets were evenly lit (light spread 36,
    # deep shadow 7%; the references 51 and 15%). Warmth taken to 12 by hand (the cabinet to 14, it is candle-lit).
    # V7.143 (user: 要不我们生场景图就用Gemini Nano Banana 2.1 … 生场景图最好发参考图去然后生成，不要全文字 … 所有得都重做):
    # all six made again by Gemini Nano Banana 2.1 (88API, 2K) from ONE cleaned reference each (watermark cut, the couple
    # and the train blurred) with a short layout text (data/style-review/flowerhouse-scenes/v3; the GPT pictures in
    # old_gpt/); the words below describe the new pictures.
    Room('sunlit_piano', '阳光钢琴房', (
        RoomArea('piano', '钢琴旁',
                 '花房布景：一面做旧的米白色灰泥墙，左上方挂着一幅深色木框的小画；画面左侧靠墙是一架深棕色的旧木立式钢琴，钢琴上和墙角堆着绿植和白色、浅粉色的小花；墙顶垂下绿叶藤蔓；画面右下角也有一丛绿植和白花；脚下是深色的旧木地板；人在画面左侧，倚着钢琴或坐在钢琴旁的花丛边，墙脚和钢琴上的花枝挨着手臂和裙摆，不在画面中间的空地板上。',
                 '阳光从画面右侧看不见的窗户斜照进来，在白墙上投下清晰的窗格和叶子的影子；人物站在光里最亮，光影以外的墙面柔和变暗，钢琴背光处和墙角是深暗的阴影；色温中性。',
                 play='新娘侧身倚着钢琴，新郎站在她身前低头看她；两人站进墙上的窗格光斑里，阳光落在脸和肩上，新郎从身后环住新娘；新娘站在窗光里低头闻花，新郎倚着钢琴看她笑；隔着前景虚化的花枝拍两人额头相抵；新娘坐在钢琴旁，蓬裙铺开盖住身下，新郎倚着钢琴低头看她笑。'),
    )),
    Room('vintage_cabinet', '复古木柜', (
        RoomArea('cabinet', '木柜旁',
                 '花房布景：一面斑驳做旧的米褐色灰泥墙，墙上方横挂着一串绿叶和黄白小花的花环，一侧垂下长长的绿穗；画面左侧靠墙立着一只深红褐色的老式木写字柜，上半部是玻璃格子门；柜子脚下和画面右侧堆着蓝色绣球、白色百合、淡紫色小花和绿植，地上立着一组装在玻璃杯里的白色蜡烛；脚下是浅灰色的旧石板地；人在画面一侧，倚着木柜或坐在柜脚的绣球和烛光之间，花挨着裙摆，不在画面中间的空地板上。',
                 '窗光从画面一侧斜照进来，在灰泥墙上落下几块明亮的窗格光斑和叶影；人物站在光里最亮，墙面往四角暗成深褐色，木柜背光处和花丛深处是深暗部；蜡烛是暖色的小光点；整体是温暖的中暗调，不发黄。',
                 play='新娘倚着木柜侧身看镜头，新郎站在她面前；两人站进墙上的光斑里，新郎低头亲吻新娘的额角；新娘蹲在花丛和烛光之间整理裙摆，新郎俯身看她；隔着前景的蓝色绣球拍两人相视而笑；新娘侧坐在花丛和烛光之间的地上，裙摆铺开，新郎蹲在她身旁。'),
    )),
    Room('green_arch', '绿植拱门', (
        RoomArea('arch', '拱门下',
                 '花房布景：墙面是斑驳做旧的浅米灰色灰泥墙；画面正中是一座用蕨类和绿叶搭成的茂密高大的花艺拱门，绿叶里夹着橙色小花、白色小花和少量淡蓝色的花；画面右侧墙上有一扇深色木框的小窗，窗外是绿树；画面左侧是一段深红褐色的木楼梯，有扶手和几级台阶，楼梯旁有一丛绿植；脚下是浅灰色的水泥地；人站进拱门的绿叶里或坐在左侧楼梯的台阶上，叶子挨着肩膀和裙摆，不在拱门前的空地板上。',
                 '阳光从画面右侧的小窗照进来，在拱门里的墙面和右下方的墙上投下明亮的光斑和叶子的影子；人物站在拱门下受光最亮，拱门叶子深处、楼梯下方和房间角落是深暗部；色温中性，墙面不发黄。',
                 play='新娘坐在楼梯的台阶上，裙摆顺着台阶铺开，新郎站在台阶下牵着她的手；两人站在拱门下，各举一张誓言卡片朝镜头挥手；两人站进窗户照来的光里，阳光落在脸上，新郎从身后环住新娘；隔着前景的蕨叶拍两人在拱门下相视而笑。'),
    )),
    Room('lily_door', '木门百合', (
        RoomArea('door', '木门边',
                 '花房布景：一面做旧的白色灰泥墙，墙中间是一座圆拱形门洞，门洞里是一扇高大的深棕色旧木门，门上有黑色铁合页；门洞左右两侧堆满高过人头的白色百合、白色小花和深绿的阔叶绿植；脚下是深灰色的旧水泥地；人靠着木门或站进门洞两侧的百合丛里，百合挨着手臂和裙摆，不在门前的空地中间。',
                 '阳光从左上方照进来，在木门上半部落下一块明亮的光斑，木门下半部和门洞边缘是阴影；人物站在光里最亮，白百合的边缘被光勾亮，叶子深处是深墨绿的暗部，墙面上方和画面两侧偏暗；色温中性，白百合是干净的白色。',
                 play='新郎推开半扇门，回头牵新娘进来；新娘走进百合花丛里，花枝挡住一部分裙摆，她低头闻花，新郎在一旁看她；两人倚着木门，门上的阳光斑落在两人身上；隔着前景虚化的百合拍两人额头相抵；新娘坐在木门前，蓬裙铺满门前的地面盖住身下，新郎站在她身后俯身靠近。'),
    )),
    Room('pink_glasshouse', '粉色玻璃花房', (
        RoomArea('window', '窗边花丛',
                 '花房布景：一间明亮的玻璃花房，背景是几扇白色窗框的高大玻璃窗，窗外是绿树；窗顶垂下一片粉白色的花藤和绿叶；画面左右两侧堆满粉色玫瑰、白色玫瑰、浅粉色小花和绿叶，右侧有一张浅色木桌，桌上也摆满了花；脚下是浅色的地板；人站进窗边的玫瑰丛里或倚着右侧摆满花的木桌，玫瑰挨着手臂和裙摆，不在画面中间的空地板上。',
                 '明亮的阳光从窗外逆光照进来，窗户最亮，花瓣边缘透亮，地板上落着窗框的淡淡影子；人物朝镜头的一侧受柔和的反光，花丛深处和画面两侧的角落自然暗下去；明亮清新但有明暗层次，色温中性。',
                 play='新郎单膝跪地牵起新娘的手；新娘站进窗边的花丛里，前景是虚化的粉色玫瑰，新郎从身后环住她；新娘倚着摆满花的木桌回头笑，新郎在桌边看她；两人在逆光的窗前牵手转圈，裙摆扬起；新娘坐在花丛前，蓬裙铺开盖住身下，捧着花朝镜头笑，新郎蹲在她身旁。'),
    )),
    Room('arch_window', '大拱窗藤椅', (
        RoomArea('bench', '藤椅旁',
                 '花房布景：一面做旧的暖灰色灰泥墙上，嵌着一扇高大的深色木框半圆拱形大窗，挂着白色薄纱帘；拱窗上方挂着一盏水晶吊灯；窗前一张深色木框、浅色坐垫的藤编靠背长椅；长椅两侧是高高低低的绿植和淡紫色、白色、浅蓝色的花，左侧有一棵细枝绿树；脚下是深色的旧木地板；人坐在藤编长椅上或倚着长椅站在花丛边，花挨着裙摆，不在长椅前的空地板上。',
                 '窗户是主光源：纱帘透亮，光从窗户往房间里铺开，照亮长椅、地板和人物；灰泥墙从窗户向左右和上方逐渐暗成深灰褐色，画面四角明显偏暗，花丛深处是暗部；色温中性，不发黄。',
                 play='新娘坐在藤椅上，裙摆铺开，新郎站在椅子后面俯身靠近；两人挨着坐在藤椅上，托腮相视而笑；新娘侧身坐着回头看镜头，新郎坐在她身旁；两人站在拱窗透进来的光里，逆光勾亮头纱和发丝的边缘。'),
    )),
    # V7.147 (2026-11-17, user: 要不花房多做一些场景，现在得不够 … 推荐的 5 个 … 玫瑰花墙：重做 1 张去掉泡泡，其他按你说的做):
    # five more sets by the V7.143 method, one cleaned reference each (参考照/花房 N2, N4, N18, N27, N30;
    # data/style-review/flowerhouse-scenes/v4). The ribbon arch warmth pressed by hand 57 -> 35; the rose wall made
    # twice to drop the reference's soap bubbles.
    Room('ribbon_arch', '纱幔拱窗', (
        RoomArea('arch', '拱窗边',
                 '花房布景：米白色纱幔从天花板垂挂下来，在画面上方形成柔软的褶皱吊顶，后墙也垂着米色纱幔，墙上系着几只白色缎带大蝴蝶结；画面左侧是一扇被绿叶和黄白小花框住的小拱窗，窗外是明亮的绿意；拱窗左边靠墙是一架深棕色的旧木立式钢琴，琴上放着一只小座钟；画面右侧和右下角堆满绿植和白色、黄色、淡紫色的小花；脚下是浅色的旧木地板；人倚着左侧的钢琴、站在拱窗边的花藤旁，或坐进右侧的花丛里，花挨着手臂和裙摆，垂下的缎带蝴蝶结在身边，不在画面中间的空地板上。',
                 '阳光从拱窗照进来，窗前的地板上落着一片明亮的光，纱幔和蝴蝶结被照出柔和的明暗；人物站在窗光里最亮，房间角落、花丛深处和纱幔褶皱里是暗部；色温偏暖但不发黄。',
                 play='新娘站在拱窗透进来的光里，逆光勾亮头纱和发丝，新郎从身后环住她；新娘倚着钢琴回头笑，新郎站在琴边看她；两人隔着垂下的缎带蝴蝶结相视而笑；新娘坐在拱窗前的地上，蓬裙铺满窗前的地板盖住身下，新郎蹲在她身旁；隔着前景虚化的小花拍两人额头相抵。'),
    )),
    Room('tapestry_wall', '油画墙裙', (
        RoomArea('wall', '护墙板旁',
                 '花房布景：一面斑驳做旧的浅灰米色灰泥墙，下半部分是深棕色的旧木护墙板；墙上居中挂着一幅深色木框的古典田园挂毯画；画面右侧有一大丛绿叶藤蔓从上方垂到地面，夹着浅粉色的小玫瑰；脚下是深色的旧木地板；人倚着护墙板，或站在右侧垂下的藤蔓旁，藤蔓挨着肩膀和裙摆，不在离墙一段距离的空地板上。',
                 '柔和的窗光从画面左侧照过来，墙面左亮右暗，挂画和护墙板有清楚的明暗过渡；人物站在左侧的光里最亮，墙角、护墙板下方和藤蔓深处是暗部；色温中性。',
                 play='新娘倚着护墙板侧身看镜头，新郎站在她面前低头看她；两人站在挂画下，新郎低头亲吻新娘的额角，新娘闭眼微笑；新郎从身后环住新娘，两人朝左侧的窗光侧过脸；隔着前景虚化的藤蔓拍两人相视而笑；新娘坐在护墙板前，蓬裙铺开盖住身下，新郎倚着墙站在她身旁。'),
    )),
    Room('rose_wall', '玫瑰花墙', (
        RoomArea('wall', '花墙边',
                 '花房布景：一整面从地面铺到顶部的粉色和白色玫瑰花墙，花朵大小不一、深浅交错，夹着少量绿叶和细草；花墙左上角露出一扇明亮的白框窗户；花墙底部是一圈蕨类和绿植，右下角的花丛一直铺到地面；脚下是浅色的木地板；人贴着玫瑰花墙坐或站，或坐进右下角铺到地面的花丛里，玫瑰挨着肩膀和裙摆，不在离花墙一段距离的空地板上。',
                 '明亮柔和的光从左侧的窗户照进来，地板左侧落着一片柔和的光斑；花墙整体明亮清新，花朵之间和花墙底部的蕨叶里有真实的阴影；人物受柔和的侧前光；色温中性，粉色是柔和的玫瑰粉。',
                 play='两人并肩坐在花墙前的地上，蓬裙铺开盖住身下，凑在一起朝镜头比心；新娘侧身倚进花墙，新郎从她身后歪头探出来笑；新郎单膝跪地向新娘递上捧花；两人在花墙前额头相抵，前景是虚化的玫瑰；新娘捧着花朝镜头大笑，新郎在一旁看她。'),
    )),
    Room('shutter_room', '百叶窗木屋', (
        RoomArea('window', '百叶窗下',
                 '花房布景：一间复古木屋，墙面是斑驳做旧的灰白色灰泥墙；画面左侧是两扇深色木框的窗户，挂着半拉下的木百叶窗；右侧墙上挂着一幅金色雕花框的古典油画，下方是两把深色雕花木扶手椅、一张小木桌和一只深色木柜，旁边是一大盆龟背竹和蕨类；脚下是深色的旧木地板；人倚着百叶窗下的墙、坐在扶手椅上，或站在龟背竹旁，不在房间中间的空地板上。',
                 '阳光从左侧的百叶窗照进来，在墙上和地板上投下清楚的条纹光和窗影；人物站进条纹光里最亮，房间右侧、扶手椅周围和墙角是深暗部，明暗对比强；色温中性偏暖，不发黄。',
                 play='两人站进百叶窗投下的条纹光里，光纹落在脸上和肩上，新郎从身后环住新娘；新娘坐在扶手椅上，裙摆铺开，新郎倚着椅背俯身靠近；新娘倚着窗边回头看镜头，新郎站在暗处看她；新郎牵着新娘从房间暗处走进窗光里；隔着前景虚化的龟背竹叶拍两人额头相抵。'),
    )),
    Room('iron_window', '格子窗花墙', (
        RoomArea('window', '格子窗边',
                 '花房布景：画面右侧是一扇高大的深红棕色格子落地窗，窗外是柔和的绿树；画面左侧是一整面爬满绿叶和花的墙，夹着白色、浅绿色和浅粉色的绣球，上方垂下长长的藤蔓，一直垂到窗前；窗边角落有一把浅粉色坐垫的复古雕花小椅子；墙面是灰绿色的做旧灰泥；脚下是深色的木地板；人倚着格子窗、坐在窗边的粉色小椅子上，或站进左侧的绣球花墙边，绣球和藤蔓挨着肩膀和裙摆，不在画面中间的空地板上。',
                 '柔和的天光从格子窗透进来，窗前和地面最亮，地板上有淡淡的窗格影子；人物站在窗前受柔和的侧光，花墙深处、画面左边缘和房间上方是暗部；色温中性偏冷，清新。',
                 play='新娘倚着格子窗侧身看镜头，新郎站在她身前；两人站在垂下的藤蔓下，新郎拨开藤蔓低头看新娘；新娘坐在粉色小椅子上，裙摆铺开，新郎蹲在她身旁牵着她的手；新郎从身后环住新娘，两人朝窗光侧过脸；隔着前景虚化的绣球拍两人相视而笑。'),
    )),
    Room('spring_room', '春日花房', (
        RoomArea('sofa', '沙发前',
                 '花房布景：窗边挂着白色蕾丝纱帘，窗前一张棕色皮质复古沙发，左边一张铺蕾丝桌布的小圆桌；沙发四周的铁桶和藤篮里插满粉色、紫色、浅蓝色的花和绿叶；脚下是浅色木地板，沙发前是能站两个人的空地。',
                 '窗光透过纱帘从一侧照进来，人物最亮，地板上落着窗影，沙发和花丛背光处自然变暗；色温中性偏暖，不发黄。',
                 play='两人并肩坐在沙发上，新娘托腮靠向新郎笑；新娘侧坐在沙发扶手上，新郎站在她身旁；两人凑在一起比心；新郎俯身在沙发背后，从新娘肩头探出头笑。'),
    ), image_version=4, retired=True),
    Room('fresh_arch', '清新花房', (
        RoomArea('arch', '拱门前',
                 '花房布景：米色做旧的墙面前，一座由蕨类、绿叶和白色百合、橙色玫瑰搭成的绿植拱门；拱门右侧一张深色木质小桌，桌上有几支白色蜡烛和一只复古相框；拱门前是能站两个人的空地，地上零星落着花瓣。',
                 '窗光从画面一侧照来，人物最亮，墙面和拱门的花墙往四周自然变暗，绿叶深处是深绿的暗部；色温中性偏暖。',
                 play='两人站在拱门下，各举一张誓言卡片朝镜头挥手；两人并肩站在拱门前看镜头；新郎从身后环住新娘，两人一起笑；两人在拱门下相视而笑。'),
    ), image_version=4, retired=True),
    Room('fairy_window', '童话花房', (
        RoomArea('chair', '扶手椅旁',
                 '花房布景：一面高大的落地格子窗，挂着垂到地面的白色纱帘，窗外是绿树；窗前一把米白色复古单人扶手椅；椅子四周是高大的棕榈叶、蕨类和绿植，夹着少量浅黄、浅粉和浅紫的小花；扶手椅旁是能站两个人的空地。',
                 '明亮的窗光从窗外斜照进来，纱帘透亮，在浅灰的地面上投下清晰的窗影，远离窗户的一侧和绿植深处自然变暗；色温中性。',
                 play='新娘坐在扶手椅上低头闻花，新郎站在椅子旁看着她；新郎坐在扶手椅上，新娘倚着椅背；两人并肩站在落地窗前，侧脸迎着窗光；新郎俯身在新娘耳边说话，新娘笑着低头。'),
    ), image_version=5, retired=True),  # 2026-11-14: mullions aligned (fix-20261114)
    Room('vintage_meadow', '复古花房', (
        RoomArea('window', '花丛中',
                 '花房布景：一面白色格子窗，窗外透进明亮的光；窗前是大片高低错落的野花和绿草，有白色、紫色、粉色的小花和绒球花；空气里有一点淡淡的薄雾；花丛中间是能站两个人的空地。',
                 '柔和的逆光从窗外照进来，薄雾里有淡淡的光晕，人物朝镜头的一侧有柔和的反光，花丛深处保留暗部；暗部干净，白平衡准确，不发黄。',
                 play='两人站在花丛中，新郎从身后环住新娘，一起看镜头笑；新娘捧着花束凑近镜头，新郎在她身后比心；两人额头相抵，身边是虚化的野花；新娘回头看新郎，新郎低头笑。'),
    ), image_version=5, retired=True),  # 2026-11-14: even haze (fix-20261114)
    Room('forest_hall', '森系花房', (
        RoomArea('window', '拱窗前',
                 '花房布景：浅色的欧式浮雕墙板，一侧是一扇高大的拱形窗，窗边和墙角垂挂着大量蕨类和白色小花的藤蔓；空气里有一点淡淡的薄雾；拱形窗前是能站两个人的空地。',
                 '柔和的窗光从拱形窗斜照进来，薄雾透亮，人物最亮，护墙板和花丛深处自然变暗；色温中性，不发黄。',
                 play='新郎牵起新娘的手，两人在拱窗前相视而笑；新娘侧坐在地上，裙摆铺开，新郎蹲在她身旁；两人脸贴脸，身边是虚化的白花；两人并肩站在拱窗前，一起看镜头。'),
    ), image_version=4, retired=True),
    Room('french_wall', '法式花房', (
        RoomArea('wall', '花墙边',
                 '花房布景：暖褐色的做旧墙面，墙的上方和两侧爬满茂密的花草藤蔓，夹着浅粉玫瑰和白色小花；右侧一只深色木质半圆边柜，柜上有一座点着的银色烛台和一只小相框；上方垂着一盏复古吊灯；脚下是深色木地板；人倚着边柜或贴着花墙站，花草挨着肩膀和裙摆，不在离墙一段距离的空地板上。',
                 '柔和的主光从左前方照亮两人，花墙和暖褐色的墙面往四周和上方自然变暗，烛光是暖色的小光点；暗部干净，不发黄、不发脏。',
                 play='新娘倚着边柜侧身看镜头，新郎站在她面前；两人并肩站在花墙前看镜头；新郎从身后拥抱新娘，两人脸贴脸；新郎低头亲吻新娘的额角，新娘闭眼微笑。'),
    ), image_version=4),  # V7.101: orange pulled back, edges darker (flowerhouse-scenes/v2)
)

# V7.148: the 花房 arts are placed against the set now (prompts.STYLE_ART_COMBINE_STAGING), so every active room's
# picture version goes up by one and its arts are made again the next time a shot needs them. The pictures are the same.
# V7.149: and one more for the art placed beside a side cluster or piece of furniture.
_FLOWER_HOUSE_ROOMS = tuple(room if room.retired else room._replace(image_version=(room.image_version or ROOM_IMAGE_VERSION) + 2)
                            for room in _FLOWER_HOUSE_ROOMS)

# V7.72 (2026-11-06, user: 开始做海岛海岸的场景图 参考 参考照\海岛海岸 … 前3个重试 … 重做): five seaside sets, each made from one
# of the reference photos (data/style-review/seaside-scenes/v1); one area each.
_SEASIDE_ROOMS = (
    Room('rock_glitter', '礁石波光', (
        RoomArea('rocks', '礁石上',
                 '海岸海岛的主视角：近处是一大片平整的黑色火山礁石海岸，礁石延伸到海边，浪花轻拍礁石边缘；海面开阔，在阳光下闪着大片细碎的波光；远处海平线上有一座淡淡的海岛；天空是干净的浅蓝色；礁石上平整的地方能站两个人。',
                 '晴朗白天的侧逆光：太阳在两人身后偏一侧，照在海面上形成大片闪烁的波光，头发、肩膀和头纱的边缘有一道亮边；'
                 '脸在柔和的逆光里，由礁石和海面的反光补亮，面部柔和清楚、不发黑；礁石有清楚的明暗，色温中性，色彩清透。',
                 play='两人站在礁石上，新娘把长头纱迎风扬起；新郎从身后拥抱新娘，两人背后是闪烁的海面；两人并肩站在礁石边看海，背对镜头；新娘捧着花朝镜头笑，新郎低头看着她。'),
    ), image_version=4),
    Room('pebble_beach', '卵石海滩', (
        RoomArea('beach', '卵石滩上',
                 '一片灰色和深灰色的卵石海滩，卵石大小均匀、干净，缓缓伸向海边；蔚蓝的海水，岸边翻着白色的浪花；天空晴朗，飘着几朵白云；远处海平线上有淡淡的岸线；卵石滩上是能站两个人的地方。',
                 '晴朗明亮的日光，海水蓝得通透；色温中性。',
                 play='新娘提着裙摆在浪边奔跑，回头朝镜头笑，新郎在后面追；新郎单膝跪地递上捧花，新娘捂嘴笑；两人凑在一起比心；新郎把新娘抱起，裙摆被海风吹开。'),
    ), image_version=4),
    # V7.72 (user: 岩石海岸可以用啊 … 那改吧): redone from the cropped photo with rock right down to the bottom of the frame.
    Room('rocky_coast', '岩石海岸', (
        RoomArea('rocks', '岩石上',
                 '近处是大块平整的深色岩石，一直铺到画面底部，浪花拍在岩石上溅起白色的水花；海水是深浅不一的蔚蓝色；左侧是长满绿树的岬角，远处是一片海湾和绿色的山，山脚下有一点城市的轮廓；天空晴朗，飘着白云；岩石上平整的地方能站两个人。',
                 '晴朗的白天，阳光明亮，海水和天空蓝得通透；色温中性。',
                 play='新郎把新娘抱起，裙摆被海风吹开，浪花在身后溅起；两人站在岩石上相拥，新娘仰头笑；两人面对面站着，新郎低头看着新娘，身后是海湾和远山；新娘提着裙摆踩上岩石，新郎伸手扶她。'),
    ), image_version=4),
    Room('cliff_dusk', '悬崖暮色', (
        RoomArea('slope', '草坡上',
                 '海边悬崖顶上一片平整的绿色草坡，草坡边缘下面就是大海；远处是平静的海湾和几座深色的海岛、海岬；天空是日落后的粉紫色和淡蓝色，飘着细长的粉色云彩；草坡上是能站两个人的空地。',
                 '日落后柔和的天光，天空是粉紫色，海面映着天光，草坡在暮色里有柔和的明暗；面部受光柔和清楚，暗部干净，不发黄。',
                 play='两人站在草坡边缘并肩看海；新郎低头亲吻新娘的额角，新娘闭眼微笑；两人额头相抵，身后是粉紫色的天空；新娘拖着长裙摆走过草坡，新郎在一旁看着她。'),
    ), image_version=4),
    # V7.98 (user: 都改吧): soft peach-gold haze after 参考照/海岛海岸 instead of deep orange with flare
    # (data/style-review/seaside-scenes/v2; the deck's colour also pulled back about a quarter by hand).
    Room('sunset_deck', '夕阳木栈台', (
        RoomArea('deck', '栈台上',
                 '一座伸向海面的木栈台，木板平整，延伸到画面中间；海面平静，夕阳在海面上铺开一条柔和的金色光带；远处是层层淡淡的山影；天空是淡淡的蜜桃粉和金色，空气里有一层薄薄的雾气，几乎没有云；栈台上能站两个人。',
                 '夕阳的逆光，太阳是一个柔和的小光球，低低地挂在远山上方；天空和海面是淡淡的蜜桃粉和金色，空气里有薄薄的暖色雾气；画面明亮，反差低，暗部通透；面部用天空和海面的反光照亮，肤色是通透的暖调，白纱是带一点暖意的干净白色。',
                 play='两人并肩坐在栈台边，背对镜头看夕阳；两人在栈台上相对站着，新郎牵起新娘的手；新郎背对镜头站在前景，新娘在对面笑着看他；新郎从身后拥抱新娘，夕阳在两人之间；两人牵着手一前一后走向栈台尽头。'),
    ), image_version=5),  # 2026-11-14: real deck boards and posts (fix-20261114)
    Room('sunset_beach', '夕阳沙滩', (
        RoomArea('beach', '沙滩上',
                 '一片平整细软的沙滩，浅浅的海浪一层层涌上沙滩；海面平静，夕阳的光在海面上闪着；远处海平线上有淡淡的岸线；天空是淡淡的蜜桃粉和金色，空气里有一层薄薄的雾气；沙滩上是能站两个人的地方。',
                 '柔和的夕阳逆光，太阳是一个柔和的小光球，低低地挂在海平线上方；天空和海面是淡淡的蜜桃粉和金色，空气里有薄薄的暖色雾气；画面明亮，反差低，暗部通透；面部受光清楚，肤色是通透的暖调，白纱是带一点暖意的干净白色。',
                 play='新娘提着裙摆站在浅浪里，新郎牵着她的手；两人牵着手跳舞，新郎举起手让新娘转圈；两人额头相抵，逆光里头纱透亮；两人把捧花举向空中欢呼；新郎把新娘抱起转圈，花瓣在空中飘。'),
    ), image_version=4),
)
# V7.158 (2026-11-17, user: 开始海岸海岛，参考参考照\海岛海岸 … 保留。重新考虑。做吧 … 可以): every 海岛 room made again
# by Gemini Nano Banana 2.1, one cleaned reference each from 参考照/海岛海岸 (data/style-review/seaside-scenes/v4); the
# sunsets soft peach instead of deep orange (sunset_deck warmth 87 -> 15); three new sets the user had withdrawn on
# 11-13 and allowed again after seeing they are most of the references: overcast rocks (41%), a golden granite cliff and
# a sunny sand beach. 礁石波光 stays the default.
_ROCK_GLITTER_V4 = Room('rock_glitter', '礁石波光', (
    RoomArea('rocks', '礁石上',
             '海岛外景地：海边一片深色礁石，画面左侧和下方是人可以站上去的大块礁石，礁石缝里长着几丛绿色灌木；前方是开阔的海面，太阳在画面上方偏左，海面上闪着一大片细碎耀眼的波光；天空晴朗，有一些白云，远处是低矮的岛影。人站在礁石上，背后是闪光的海面。',
             '晴朗白天的阳光从前上方逆光照来，海面铺满明亮细碎的波光，礁石是深色的暗部、边缘有清楚的亮边，人物朝镜头一侧受天空和海面的反光；画面通透明亮，色温中性偏冷，白平衡准确，不发黄。',
             play='两人站在礁石上面对面牵手，身后是闪光的海面；海风把头纱扬起，新娘侧身看向海面，新郎在一旁看她；新郎从身后拥抱新娘，逆光里头纱透亮。'),
), image_version=5)
_OVERCAST_ROCKS_V4 = Room('overcast_rocks', '阴天礁石', (
    RoomArea('rocks', '礁石上',
             '海岛外景地：海边一片深色的大礁石，画面下方和右侧是人可以站上去的平缓礁石，表面湿润、纹理清楚；画面左侧和中间是一块块散落在海里的黑色礁石，海浪拍在礁石上翻起白色的浪花；远处是开阔的深蓝灰色海面和平直的海平线，天空是浅浅的灰蓝色。人站在前面的礁石上，背后是浪花和海面。',
             '阴天或薄云的柔和天光，没有直射阳光和硬阴影；海水是清冷的深蓝灰色，浪花是干净的白色，礁石是深暗部，人物受光柔和均匀、面部清楚；整体安静、清冷、通透，不发灰发脏，白平衡准确，不发黄。',
             play='两人站在礁石上面对面，新郎扶着新娘的腰，两人低头相视而笑，身后浪花翻起；新郎牵起新娘的手轻吻手背；海风把新娘的长头纱和裙摆吹向一侧，新郎在一旁看她。'),
))
_ROCKY_COAST_V4 = Room('rocky_coast', '岩石海岸', (
    RoomArea('rocks', '岩石上',
             '海岛外景地：海边一片深灰色的大礁石，画面下方是人可以站上去的平缓礁石，表面有清楚的纹理和几处绿色的海苔；中间和远处是一层层叠起的礁石伸向海里，浪轻轻拍在礁石上翻起白色浪花；远处是开阔的海面和平直的海平线，天空清透。人站在前面的礁石上。',
             '傍晚前低角度的阳光从画面后方斜照过来，海面明亮，礁石的边缘被勾出亮边、背光面是深暗部，人物朝镜头一侧受海面的反光，明暗对比清楚；海水是清透的蓝灰色，色温中性，白平衡准确，不发黄。',
             play='两人并肩站在礁石上看镜头，新娘挽着新郎；两人在礁石上面对面牵手，侧脸相望；新郎扶着新娘走过礁石，新娘提着裙摆回头笑；新娘单人站在礁石高处，头纱被风吹起。'),
), image_version=5)
_GOLDEN_CLIFF_V4 = Room('golden_cliff', '海岛悬崖', (
    RoomArea('terrace', '岩石台地',
             '海岛外景地：海边一座高大的金黄色花岗岩悬崖，岩壁上有一道道风化的纹理和成片的绿色灌木，悬崖一直伸进海里，远处是连绵的海岸山峦；画面下方前景是一片平缓的金色岩石台地，边上长着几丛灌木；岩石之间是一湾清澈的蓝绿色海水。人站在前景的岩石台地上，背后是金色悬崖和海水。',
             '晴朗下午的阳光从侧面照来，金色岩石受光明亮温暖，岩缝和背光面是暖褐色的暗部，海水是清透的蓝绿色，人物受光清楚，明暗对比清楚；颜色饱满，色温中性偏暖，白平衡准确，不发黄。',
             play='两人在台地上面对面牵手，新娘的裙摆被风吹起；新郎牵着新娘走向台地边缘看海；两人并肩站着看镜头，背后是悬崖。'),
))
_SUNNY_BEACH_V4 = Room('sunny_beach', '晴天沙滩', (
    RoomArea('beach', '浪花边',
             '海岛外景地：一片晴朗的沙滩，画面下方和左侧是细腻的浅金色沙滩，左侧远处有一个长满绿树的小海岬；右侧是深浅有层次的蓝绿色海水，白色的浪花一层层涌上沙滩；天空是明亮的蔚蓝色，有几朵白云。人站在浪花边的沙滩上。',
             '晴朗白天的强阳光，沙滩明亮温暖，海水清透，浪花洁白，人物受光清楚、脚下有清楚的影子；天空蔚蓝通透，颜色饱满干净，色温中性，沙子不是橙色，白平衡准确，不发黄。',
             play='两人牵着手在浪花边奔跑，新娘提着裙摆回头笑；新郎把新娘抱起转圈，裙摆扬起；两人把捧花高高举起欢呼；两人背对镜头牵手走向海边。'),
))
_PEBBLE_BEACH_V4 = Room('pebble_beach', '卵石海滩', (
    RoomArea('beach', '卵石滩上',
             '海岛外景地：一片卵石海滩，画面下方和右侧堆满大小不一、圆润光滑的白色和灰色卵石，岸边有几块大石头和几丛绿草；左侧是平静清澈、颜色很浅的海水，能看到水下的石头；远处是平静的海面和一道蓝灰色的连绵山影，天空晴朗，有几朵白云。人坐在或站在卵石上，身旁是清澈的海水。',
             '晴朗白天的阳光从侧面照来，卵石有清楚的明暗和小小的影子，海水清澈透亮，远山有一点空气感，人物受光清楚；整体是清透的蓝白色调，色温中性偏冷，不发灰，白平衡准确，不发黄。',
             play='新娘坐在卵石上，裙摆铺开，新郎坐在她身旁，两人靠在一起看海；两人站在卵石滩边面对面牵手，身后是清澈的海水；新郎扶着新娘踩过卵石，新娘回头笑；新娘单人站在水边，头纱被风吹起。'),
), image_version=5)
_CLIFF_DUSK_V4 = Room('cliff_dusk', '悬崖暮色', (
    RoomArea('slope', '草坡上',
             '海岛外景地：海边悬崖顶上的一片草坡，画面下方是平缓的绿色草地，夹着几块浅色礁石和一条小土路，草坡向右下方的海面倾斜；画面中间是开阔平静的海湾，远处是连绵的绿色岛屿和海岸线。人站在草坡上，背后是海湾。',
             '日落后的柔和天光，天空是粉紫色和淡蜜桃色，海面反着粉紫色的天光，草地和礁石是柔和的暗部，反差低、通透，人物面部受天光柔和照亮；不发灰，不是浓重的橙红色，白平衡准确，不发黄。',
             play='两人站在草坡上面对面，新郎牵起新娘的手；海风把长头纱吹向海面，新娘侧身回望；两人背对镜头站在草坡边看海，新娘把头靠在新郎肩上。'),
), image_version=5)
_SUNSET_DECK_V4 = Room('sunset_deck', '夕阳木栈台', (
    RoomArea('deck', '栈台上',
             '海岛外景地：海边礁石旁一段深色的旧木栈台，从画面下方向海面延伸，栈台两侧是深色的礁石和平静的海水；前方是开阔的海面和远处几座小岛的剪影，太阳低低地挂在海平线上方。人站在木栈台上，背后是夕阳和海面。',
             '傍晚的夕阳从正前方逆光照来，太阳是一个柔和的小光球，海面铺着一条柔和的金色光带，天空是淡淡的蜜桃粉和金色，空气里有一点暖色薄雾，反差低、暗部通透；用天空和海面的反光照亮人物的脸，不拍成剪影；不是浓重的橙红色，白平衡准确，不发黄。',
             play='两人站在栈台尽头，新郎牵起新娘的手轻吻手背，身后是夕阳；两人在栈台上面对面，额头相抵，逆光勾出发丝和头纱的轮廓；两人背对镜头坐在栈台边看夕阳；新娘提着裙摆沿栈台走来，新郎在尽头等她。'),
), image_version=6)
_SUNSET_BEACH_V4 = Room('sunset_beach', '夕阳沙滩', (
    RoomArea('beach', '沙滩上',
             '海岛外景地：夕阳下的一片海滩，画面下方是湿润平整的浅褐色沙滩，一道道细小的浪花轻轻漫上沙滩，右下角有几块深色礁石；中间是开阔平静的海面，远处是朦胧的山影和一点城市的轮廓；天空和海面是柔和的蜜桃金色。人站在浪花边的沙滩上，背后是海面。',
             '傍晚低角度的柔和夕阳从画面右上方逆光照来，海面上铺着一层柔和的金色反光，空气里有一点暖色的薄雾，反差低、暗部通透；用天空和海面的反光照亮人物的脸，不拍成剪影；颜色是柔和的蜜桃金和浅粉，不是浓重的橙红色，白平衡准确，不发黄。',
             play='两人在浪花边牵手跳舞，新郎牵着新娘的手转圈；新郎牵起新娘的手轻吻手背；两人沿着浪花边慢慢走，裙摆被海风吹起；新郎从身后拥抱新娘，两人一起看海。'),
), image_version=5)
_SEASIDE_ROOMS = (_ROCK_GLITTER_V4, _OVERCAST_ROCKS_V4, _ROCKY_COAST_V4, _GOLDEN_CLIFF_V4, _SUNNY_BEACH_V4, _PEBBLE_BEACH_V4, _CLIFF_DUSK_V4, _SUNSET_DECK_V4, _SUNSET_BEACH_V4)

# V7.132 (2026-11-16, user: 新增一个风格 韩式极简 … 参考照\韩系清新 … 开始): five bright Korean backdrops,
# one area each like 主纱系列, after 参考照/韩系清新 (glass vases of branches 3, 9, 10; floor flowers 11, 17 in clean
# trays instead of moss; a potted tree 16; plain blush 8, 12, 14; a white arched set 99a5187d and 6). Afterwards the
# blue-grey wall (S 12) was taken to S 4 by hand like 9 and 10 (bluegray_branches_neutral.png), renamed 冷灰绿枝, and
# every light made flat and frontal as in the references.
# Made from words (gpt-image-2.6-sunburst, 2K 3:2,
# data/style-review/korean-fresh-scenes/v1); no warm cream, which turns yellow and 主纱系列 already has.
_KOREAN_FRESH_ROOMS = (
    Room('bluegray_branches', '冷灰绿枝', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块带一点冷调的浅灰色无缝背景纸，从墙面弧形过渡到同色地面，看不到墙角线和接缝；左侧地面上三只、右侧两只高低错落的透明玻璃长瓶，'
                 '插着细长舒展的雪柳和尤加利绿枝，枝间有零星白色小花，画面里没有其他陈设。',
                 '大面积柔和明亮的影棚光从正前方照亮人物，背景明亮通透，几乎没有暗角，人物的脸和白纱比背景亮，地面有浅淡的接触阴影，色温中性。',
                 play='新郎从身后环抱新娘，两人脸颊相贴大笑；两人朝镜头比 V，新郎把花束举过头顶；新娘歪头靠在新郎肩上，新郎低头看她笑；两人并肩看镜头，新娘挽着新郎的手臂。',
                 staging='落脚在两侧玻璃长瓶之间，与相邻的瓶底处在地面上相近的前后位置。靠前的绿枝可以从侧面掠过裙边，靠后的绿枝留在身后。'),
    ), image_version=5),
    Room('gray_floor_floral', '浅灰落地花艺', (
        RoomArea('backdrop', '背景前',
                 '中性浅灰色的无缝背景纸在后方弧形过渡到同色地面。弧形过渡前，左右各有一只落在地上的白色圆形浅托盘，'
                 '插着白色百合、白色小花和舒展的绿叶，左侧一组略大。两只花盘之间是可站人的地面，盘沿到镜头之间留着一段空地。',
                 '大面积柔和明亮的影棚光从正前方照亮人物，背景明亮通透，几乎没有暗角，人物的脸和白纱比背景亮，地面有浅淡的接触阴影，色温中性。',
                 play='新郎单膝跪地把花递给新娘，新娘嘟嘴或眨眼；两人站在两组花艺之间挥手笑；新娘提起裙摆，新郎牵着她的手；两人并肩看镜头，新娘挽着新郎的手臂。',
                 staging='落脚在两组落地花艺之间。以白色花盘贴地的前沿为界，脚底和裙摆的落地中心在花盘前沿朝背景的一侧。'
                         '新娘靠左侧花盘的内缘，几片靠近镜头的花叶挡住一小段外侧裙边。新郎靠右侧花盘的内缘。'),
    ), image_version=5),
    Room('gray_potted_plant', '浅灰盆栽', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块带一点点暖的中性浅灰色无缝背景纸，从墙面弧形过渡到同色地面，看不到墙角线和接缝；左侧地面上一棵高过人头顶的绿植，'
                 '种在简洁的白色哑光陶瓷圆盆里，枝叶舒展；其余地方都是空的，画面里没有其他陈设。',
                 '大面积柔和明亮的影棚光从正前方照亮人物，绿植在背景上留下很淡的影子，背景明亮通透，人物的脸和白纱比背景亮，地面有浅淡的接触阴影，色温中性。',
                 play='两人在绿植旁牵着手，新郎低头看新娘，新娘看镜头笑；新娘挽着新郎的手臂，两人沿背景前横向走两步；新郎从身后轻抱新娘；两人并肩看镜头。',
                 staging='落脚在左侧盆栽旁，与花盆处在地面上相近的前后位置。盆栽留在身体一侧，枝叶沿这一侧伸入取景。'),
    ), image_version=5),
    Room('blush_plain', '浅粉灰纯色', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块带一点粉调的浅灰色无缝背景纸，像淡淡的藕粉色，从墙面弧形过渡到同色地面，看不到墙角线和接缝；画面里没有任何陈设。',
                 '大面积柔和明亮的影棚光从正前方照亮人物，背景明亮通透，中间到四周只有很浅的明暗过渡，人物的脸和白纱比背景亮，地面有浅淡的接触阴影；粉调很淡，不染到肤色上。',
                 play='两人脸颊相贴的亲密半身，一起开怀大笑；新郎从身后环抱新娘，新娘举起捧花；新娘托腮比心，新郎在一旁逗她笑；两人额头相抵。',
                 staging='落脚在无缝背景纸弧形过渡前的平地上，以纸面的弧形过渡作为前后位置的参照，脚下有浅淡的接触阴影。'),
    ), image_version=5),
    # After reference 99a5187d (user: 这张得背景和服饰呢？) and 6: a white set with arched windows and flowers; neutral
    # white, not the reference's warm cream.
    Room('white_arch_floral', '白色拱窗花厅', (
        RoomArea('backdrop', '背景前',
                 '后方白墙上并排有三扇高拱窗，窗外一片柔和的亮白。两组落地花艺从窗墙两侧沿浅色地面向镜头伸出，以白玫瑰和白绣球为主，'
                 '夹着淡粉色玫瑰和绿叶。两组花丛内侧之间留出可站人的地面，花丛的落地前缘到镜头之间还有一段浅色空地。',
                 '柔和明亮的窗光从身后的拱窗透进来，再由正前方大面积的柔光照亮人物的脸，背景明亮通透，布景和人一样清楚，地面有浅淡的接触阴影；色温中性，是干净的白，不偏暖黄。',
                 play='两人挨着坐在铺开的裙摆旁，新娘托腮靠在新郎肩上，一起看镜头笑；新郎从身后环抱新娘，两人脸颊相贴；新郎低头看新娘，新娘举起捧花笑；两人并肩看镜头，新娘挽着新郎的手臂。',
                 staging='落脚在两组花丛内侧之间，处在窗墙和花丛落地前缘之间的浅色地面上。新郎鞋底落在花丛前缘靠窗墙的一侧，'
                         '新娘裙摆的落地中心与鞋底处在相近的前后位置。拱窗在后方，近侧花叶挡住一小段外侧裙边。'),
    ), image_version=5),
)
# V7.218 (2026-11-23, user: 参考参考照\韩系清新 我需要重做韩式清新的服饰和场景 … 替换 做): six sets after the 61 new
# references of 参考照/韩系清新 (Camera_XHS, numbered 1-61 by file name), Gemini Nano Banana 2.1, 2K 3:2, one reference
# each with the couple, phone lock-screen overlay and watermarks removed by Gemini (data/style-review/korean-fresh-scenes/v2).
# The five V7.132 backdrops are retired; pictures shot in them still find them.
_KOREAN_FRESH_ROOMS = (
    Room('glass_arch_flowers', '白色拱窗花帘', (
        RoomArea('window', '窗前',
                 '韩式实景影棚：白色护墙板的房间，后墙是两扇白色窗框的格子玻璃窗，右边一扇是高高的拱形窗，窗外是茂密明亮的绿树；'
                 '左上方从顶上垂下一道白色蝴蝶兰和白色小花的花帘，顺着窗边一直垂到地面；左右两侧墙脚地面上堆着白玫瑰和白色小花的落地花艺，'
                 '右侧花丛里夹着一团轻盈的白纱；窗下是齐腰高的白色护墙板，地面是干净的白色。两组花艺之间是能站两个人的地面。',
                 '明亮的窗光从后方的窗户透进来，再由正前方偏一侧的柔光照亮人物的脸，脸上有自然的明暗过渡，整体明亮通透，白色干净，不发黄、不发灰；'
                 '窗外的绿树是清爽自然的绿，人物的脸和白纱比窗外清楚。',
                 play='新郎从身后环抱新娘，两人脸颊相贴大笑；新娘站在花帘下举起捧花，新郎在旁边比心；两人站在拱窗前面对面，新郎低头看新娘，'
                      '新娘眨眼看镜头；新娘坐在铺开的裙摆里，新郎俯身靠近她。',
                 staging='落脚在左侧花帘旁、左边窗户下的白色地面上，两人紧挨着站，背靠窗下的护墙板，脚跟挨着墙脚线，身后没有空地板。新娘靠左侧的花帘和落地花，'
                         '垂落的花枝在她肩旁和头侧，靠近镜头的花叶挡住一小段外侧裙边。',
                 placed=True),
    ), image_version=5),  # after reference 2
    Room('sunroom_babybreath', '阳光房满天星', (
        RoomArea('window', '窗台前',
                 '韩式实景影棚：一间白色阳光房，后墙是一整面白色细窗框的大方格玻璃窗，左边一根白色方柱隔出一扇小窗，窗外是茂密柔和的绿树；'
                 '窗下是一条齐膝高的白色窗台，贯穿整面窗；窗台两端和前景地面上铺着一丛丛蓬松的满天星、白色洋桔梗和白色小花，带一点嫩绿的叶子，'
                 '前景的花丛离镜头很近，花朵清楚；窗台前是一片白色地面，能站两个人。',
                 '柔和明亮的窗光从身后的大窗透进来，再加上正前方偏一侧的柔和主光，脸上有自然的明暗过渡，整体明亮通透、反差适中，白色干净，带一点清爽的冷调，不发黄、不发灰；'
                 '颜色淡雅、饱和度低，窗外是带一点灰的柔和绿。',
                 play='两人并肩坐在窗台上，新郎侧身看新娘，新娘看镜头笑；新娘坐在窗台上，新郎站在她身旁牵着她的手；新郎单膝跪在花丛边牵起新娘的手，'
                      '新娘捂嘴笑；两人站在窗前，新郎从身后环抱新娘。',
                 staging='落脚在窗台前的白色地面上，或坐在窗台上，两人紧挨着，紧贴窗台站，身后没有空地板；两侧的满天星花丛在身边，前景的花丛挡住一小段裙摆。',
                 placed=True),
    ), image_version=5),  # after reference 20  # V7.232: outfits 15% larger (v15 test)  # V7.240: outfits 15% larger again
    Room('topiary_babybreath', '白墙满天星花塔', (
        RoomArea('wall', '花塔旁',
                 '韩式实景影棚：一间白色护墙板的房间，墙上是简洁的方形线条；左侧地面上立着一座比人略高的圆锥形花塔，由满天星、白色小花和嫩绿的叶子'
                 '密密堆成，点缀几朵白玫瑰；头顶上方悬着一大团满天星花云，像一朵白色的云，只露出下半部分；地面是干净的白色，'
                 '花塔右边是一大片能站两个人的地面。',
                 '大面积柔和明亮的光从正前方偏一侧和侧面的窗户照来，人物脸上有自然的明暗过渡，地面有一小片斜斜的窗光，整体明亮通透，白色干净，不发黄、不发灰；绿色是清爽自然的嫩绿。',
                 play='两人并肩站在花塔旁，新郎拿着捧花，新娘挽着他的手臂看镜头笑；新郎牵起新娘的手让她转圈，裙摆扬起；新郎捂着嘴笑，'
                      '新娘把捧花伸向镜头；两人并坐，新郎搭着新娘的肩，一起看镜头笑；新郎亲吻新娘的手背。',
                 staging='落脚在花塔右侧的白色地面上，新娘紧挨着花塔，花塔的枝叶在她身侧到肩头的高度；两人紧挨着，背靠后墙，脚跟挨着墙脚线，头顶上方是花云。',
                 placed=True),
    ), image_version=5),  # after reference 33  # V7.232: outfits 15% larger (v15 test)  # V7.240: outfits 15% larger again
    Room('wildflower_gray', '浅灰野花草丛', (
        RoomArea('backdrop', '背景前',
                 '影棚里一块很浅的、接近白色的浅灰色无缝背景纸，带一点点紫调，明亮通透，不发灰发闷，从墙面弧形过渡到同色地面，看不到墙角线和接缝；前景左右两侧地面上各有一丛高低错落的'
                 '野趣绿植，有蕨叶、细长的草叶和几枝高高的花枝，夹着淡紫色的小野花和白色小花，根部堆着几团青苔，花枝高过人的腰部；'
                 '两丛离得很近，中间只露出一小段白色地面，比两个人并肩站的宽度窄；右侧是大片干净的背景纸。',
                 '大面积柔和明亮的影棚光从正前方偏一侧照来，人物脸上有自然的明暗过渡，背景纸和参考图一样是明亮干净的近白色，不压暗，只有很浅的明暗过渡，没有窗光、窗影和树叶影，人物的脸和白纱比背景亮，地面有浅淡的接触阴影；'
                 '色温中性，不发黄；绿植是清爽自然的绿，紫色是淡雅的浅紫。',
                 play='两人站在两丛绿植之间朝镜头挥手；新郎蹲在绿植旁托腮看镜头，新娘站在他身后挥手；新娘捂嘴笑，新郎搂着她看镜头；'
                      '新娘在绿植后面双手比心，只露出上半身；两人并肩看镜头，新娘挽着新郎的手臂。',
                 staging='两人紧挨着站在两丛绿植后面，落脚在两丛之间、比青苔再靠后一点的背景纸上；'
                         '两丛绿植和青苔在两人身前，挡住裙摆和裤腿的下半部分和双脚，花枝高过两人的腰部。',
                 placed=True),
    ), image_version=14),  # after reference 43  # V7.232: outfits 15% larger (v15 test)  # V7.233: outfits further back  # V7.234: narrower, sharp  # V7.240: outfits 15% larger again  # V7.243: backdrop text near-white  # V7.245: front row  # V7.246: right clump moved in  # V7.248: clumps 1.3x, gap narrower, 4K
    Room('molding_petals', '法式白墙落地花', (
        RoomArea('wall', '白墙前',
                 '韩式实景影棚：一面白色法式墙面，墙上是三格优雅的白色石膏线方框，方框上方有卷草浮雕装饰，下面是一排矮一些的护墙板方框；'
                 '空中零星飘着一些淡粉色的花瓣；左右两侧墙脚地面上各有一组白色小花、白玫瑰和绿叶的落地花艺，高度到膝盖和腰部；'
                 '地面是深灰褐色的木地板；两组花艺之间是一大片能站两个人的地面。',
                 '大面积柔和明亮的光从正前方偏一侧照来，人物脸上有自然的明暗过渡，墙面明亮，白色干净，不发黄、不发灰；粉色花瓣是很淡的浅粉；地板上有浅淡的接触阴影。',
                 play='新娘举起捧花笑，新郎背着手侧身低头看她；新郎歪头探到新娘身边做鬼脸，新娘看镜头笑；两人并肩坐下，新郎抱着手臂、新娘托腮看他；'
                      '新郎拿着捧花朝镜头比心；新娘提起裙摆，花瓣从头顶飘落。',
                 staging='两人紧挨着站，落脚在两组落地花艺之间，背靠墙面，脚跟挨着墙脚线；新娘靠左侧花艺，花枝在她裙边和身侧，靠近镜头的花叶挡住一小段外侧裙边；新郎站在她身旁靠右。',
                 placed=True),
    ), image_version=5),  # after reference 49  # V7.232: outfits 15% larger (v15 test)  # V7.240: outfits 15% larger again
    Room('fern_arch', '绿植拱门', (
        RoomArea('arch', '拱门下',
                 '韩式实景影棚：后方是一面浅灰褐色的素墙；墙前左右两侧各立着一根比人高的绿植花柱，由浓密的蕨叶、垂枝绿叶和藤蔓堆成，'
                 '顶端向中间弯过来，中间上方留空，像一座不对称的绿植拱门；左侧花柱夹着几团白色绣球和一丛淡紫色的花，右侧花柱夹着白色的花、'
                 '粉色的玫瑰和几团淡蓝色绣球；两根花柱脚下和前景地面上有几丛低矮的绿草和白色绒球小花；地面是浅色木地板；'
                 '两根花柱之间是一大片能站两个人的地面。',
                 '柔和的光从侧前方照来，地板上落着一道斜斜的窗光，整体中等明亮，墙面比人物暗一些，绿植深处有自然的暗部；墙面是干净的浅灰褐色，'
                 '不发黄、不发脏；绿植是浓郁自然的绿，有清楚的层次，不是荧光绿。',
                 play='新郎牵着新娘的手，新娘提着裙摆侧身看镜头；新娘坐在铺开的裙摆里托腮，新郎在她身后俯身看镜头；两人并坐，新娘挽着新郎的手臂一起看镜头；'
                      '新娘掀起头纱看镜头挥手，新郎站在她身后；两人并肩站在拱门下，新娘双手交叠在身前。',
                 staging='两人紧挨着站，落脚在两根绿植花柱之间的地板上，背靠后墙，脚跟挨着墙脚线；新娘靠一侧花柱，花柱的枝叶和花在她身侧到头顶的高度，'
                         '靠近镜头的绿草和小花挡住一小段裙摆。',
                 placed=True),
    ), image_version=5),  # after reference 59  # V7.232: outfits 15% larger (v15 test)  # V7.240: outfits 15% larger again
    Room('wall_curtain', '花帘白墙', (
        RoomArea('wall', '白墙前',
                 '韩式实景影棚：一面白色法式护墙板墙，上排是几格高高的白色线条方框，下排是一排矮一些的护墙板方框；墙顶垂下一大片白色小花、满天星、白色蝴蝶兰和嫩绿枝叶的花帘，像一道花瀑布挂在画面上方，右侧一直垂到地面；右边是一整面白色细窗框的高大落地玻璃窗，窗外是阳光下的草坪和绿树；墙脚左右各有一丛白玫瑰、白色小花和绿叶的落地花艺，离墙有一小段距离，右前方还有几枝靠近镜头的白色花枝；地面是白色的木地板；两丛花艺之间是一段空白的白墙和能站两个人的地面。',
                 '明亮的窗光从右侧的落地窗照进来，再由正前方偏一侧的大面积柔光照亮人物的脸，脸上有自然的明暗过渡，整体明亮通透、反差适中，白色干净，不发黄、不发灰；窗外的草坪和绿树是清爽自然的绿，地板上有浅淡的接触阴影。',
                 play='两人并肩站在花帘下看镜头笑，新娘挽着新郎的手臂；新郎从身后环抱新娘，两人脸颊相贴；新娘站在落地窗边的窗光里回头笑，新郎牵着她的手；新娘坐在铺开的裙摆里托腮，新郎在她身后俯身看镜头；新郎在新娘耳边说悄悄话，新娘低头笑。',
                 staging='两人肩并肩挨着站，落脚在两丛落地花艺之间那段空白的白墙前，脚跟挨着墙脚线；两丛落地花艺在两人外侧，花帘垂在头顶上方和右侧，靠近镜头的花枝挡住一小段裙摆。',
                 placed=True),
    ), image_version=5),  # V7.226: after Camera_XHS_1795487975011 (data/style-review/korean-fresh-scenes/v8)  # V7.232: outfits 15% larger (v15 test)  # V7.240: outfits 15% larger again
    *(room._replace(retired=True) for room in _KOREAN_FRESH_ROOMS),
)

# V7.156 (2026-11-17, user: 新增夜景仪式 … 先把风格接进代码、只放这 1 个场景): the first 夜景仪式 scene, made by Gemini
# Nano Banana 2.1 from reference 35 of 参考照/夜景 with the couple blurred (data/style-review/night-scenes/v1).
# V7.299 (2026-11-28, user: 总结下参考照-按场景\夜景 的规律 … 优化我们的ai导演): each room's play gained the moves its
# folder of 参考照-按场景/夜景 shows most (the V-shaped fountains, over-the-shoulder seats, lanterns nose to nose, vows).
_NIGHT_CEREMONY_ROOMS = (
    Room('dusk_hill_sparklers', '暮色草坡冷焰火', (
        RoomArea('lawn', '草坡上',
                 '山顶一片平整、修剪整齐的深绿色草坡，草坡外是起伏的深色树林，往下是起雾的山谷，雾里隐约有一点湖面，远处是层层叠叠的蓝灰色山影；'
                 '天空是日落后的灰蓝色，铺着薄薄的云层，天边留着一点淡淡的粉色；草坡左右两侧靠前的地面上各插着一支正在喷射的冷焰火，'
                 '金色火花像喷泉一样向上散开；两支冷焰火之间是一大块干净的草地，能站两个人。',
                 '日落后的蓝调天光，天空和远山是干净的冷蓝；两支冷焰火是最亮的暖色光源，照亮附近的草地和裙摆；一盏柔和的灯从侧前方照亮人物，'
                 '面部清楚，有自然的明暗，不是剪影；暖光只在焰火附近，整体不发黄。',
                 play='两人站在两支冷焰火之间，牵着手相视而笑；两人各举一支手持冷焰火，外侧的手向斜上方举起，里侧的手牵在一起，仰头大笑；两人站在两支冷焰火之间拥吻；新郎牵起新娘的手让她转圈，裙摆和头纱扬起；新郎把新娘横抱起来，新娘一只手举向天空大笑；'
                      '两人低头凑近点燃手里的仙女棒，火花照亮两人的脸；两人并肩站在草坡边，背对镜头看远处的山谷。'),
    )),    # V7.188 (2026-11-18, user: 现在开始夜景仪式 … 新增 … 开始 … 可以): five more scenes after 参考照/夜景 N34, N23,
    # N33, N32 and N40, Gemini Nano Banana 2.1 with the couple blurred (data/style-review/night-scenes/v7.186); the
    # sunset coast was made again with a lawn instead of rocks and hills instead of the city skyline (user).
    Room('sea_blue_hour', '海边蓝调', (
        RoomArea('shore', '沙滩上',
                 '日落后的海边沙滩：前景是一片干净平整的深色湿沙滩，水边有一道道白色的浅浪；沙滩左侧靠前放着一盏点着暖黄色火苗的复古铜色马灯，旁边散落着几个白色贝壳；沙滩中间偏右是一大块平整的空地；往后是平静的海面，海面上远远停着几艘货船和小船，远处海岸有一排零星的暖黄色灯光，天边是低低的蓝灰色远山；天空从上方的钴蓝色渐变到天边柔和的粉紫色，铺着几缕薄云。人站在沙滩中间的空地上，或站在水边。',
                 '日落后的蓝调天光，天空和海面是干净的冷蓝和粉紫，环境比较暗；马灯的暖光只照亮附近的沙滩和贝壳；一盏柔和的暖色灯从画面左前方照亮人物，人站的位置最亮，向四周自然变暗，面部清楚，有自然的明暗，不是剪影；冷暖分明，不发黄。',
                 play='两人牵着手沿着水边慢慢走，新娘回头看新郎；新娘拿着捧花提起裙摆，两人沿着水边边走边笑，新郎侧头看着她；新郎举起新娘的手让她转圈；新郎搂着新娘在沙滩上慢舞；两人各举一支仙女棒，火花照亮两人的脸；新娘拿起沙滩上的马灯，新郎从身后环抱她；新娘双手提着马灯放在胸前，新郎贴近她，两人鼻尖相触；两人并肩站在水边，背对镜头看远处的海。'),
    ), image_version=4),  # V7.297 (2026-11-28, user: 重做海边蓝调): made again from 参考照/夜景 N17, with a lantern and shells (night-scenes/v2); the old empty beach is in night-scenes/v2/old
    Room('sunset_coast_sparklers', '日落海岸冷焰火', (
        RoomArea('lawn', '岸边草地上',
                 '日落时分的海边，前景是一片平整开阔的岸边短草地，草地靠海的边缘有一排低矮的礁石；草地左右两侧各插着一支正在喷射的冷焰火，金色火花像喷泉一样向上散开；往后是起伏的海面，远处天边是层层叠叠的低矮远山剪影；两支冷焰火之间是一大块平整的草地，能站两个人。',
                 '太阳刚落下，天边是浓郁的橙红色晚霞，往上渐变成灰紫色，海面映着晚霞的暖光；两支冷焰火是最亮的暖色光源，照亮附近的草地和裙摆；一盏柔和的灯从侧前方照亮人物，面部清楚，不是剪影，脸不被焰火和晚霞染成一片橙色；不发脏、不过曝。',
                 play='两人站在两支冷焰火之间，牵着手相视而笑；两人各举一支手持冷焰火，向上举过头顶欢呼；新郎牵起新娘的手让她转圈，裙摆扬起；新郎低头亲吻新娘的额头；两人并肩站在草地边，背对镜头看远处的晚霞。'),
    ))._replace(retired=True),  # V7.297 (2026-11-28, user: 停用日落海岸): near the same layout as dusk_hill_sparklers
    # V7.211: the tent and its table nearer, the table at the tent's front pole (interaction-scenes-v7.211); no rug or bench.
    Room('glamping_tent', '串灯露营帐篷', (
        RoomArea('tent', '帐篷前',
                 '林边的草地上搭着一顶米白色帆布天幕帐篷，占画面右半边，帐篷边缘、支杆和拉绳上缠着一串串暖黄色的小灯泡；帐篷前沿的支杆旁摆着一张藤编小方桌，桌面到人的腰部，桌上有红玫瑰、玻璃烛台和一盏小马灯，桌边一把白色帆布折叠椅；画面左侧是一个铁架篝火，火焰明亮，旁边有几截树桩和劈好的木柴，篝火后面停着一辆缠着小灯的复古自行车；草地上零星落着红色花瓣；背后是深色的树林，天空是日落后的钴蓝色，飘着几缕云。人站在帐篷前沿的支杆和小方桌旁，或坐在折叠椅上，或站在篝火旁。',
                 '日落后的蓝调天光，天空是干净的钴蓝，树林沉进暗处；串灯、蜡烛和篝火是暖色光源，照亮帐篷下和附近的草地；一盏柔和的灯从侧前方照亮人物，面部清楚，不是剪影；冷暖分明，暖光只在灯和火附近，整体不发黄。',
                 play='新娘坐在折叠椅上，新郎站在小方桌旁为她整理头纱；新娘坐在折叠椅上举起一杯酒，新郎俯身和她碰杯；两人站在篝火旁，各举一支仙女棒相视而笑；新娘提着桌上的马灯，新郎牵着她从帐篷里走出来；两人站在帐篷前，新郎从身后环抱新娘。'),
    ), image_version=4),
    Room('candle_dock', '湖边烛光长桌', (
        RoomArea('dock', '栈台上',
                 '平静的湖边，一座深色木栈台伸进湖面，栈台中间摆着一张铺白色桌布的长桌，桌上点满高低错落的白色蜡烛，摆着几瓶白花，桌边两把白色木椅相对；栈台两侧立着木杆，杆间挂着两串暖黄色的灯泡，横跨在湖面上空；栈台右侧立着一盏小马灯；湖面倒映着对岸茂密的深色树林、灯串和烛光；天空是日落后的紫蓝色。',
                 '日落后的蓝调天光，天空和湖面是紫蓝色，树林沉进暗处；串灯和桌上的蜡烛是暖色光源，照亮长桌和栈台，在湖面上映出光点；一盏柔和的灯从侧前方照亮人物，面部清楚，不是剪影；冷暖分明，整体不发黄。',
                 play='两人对坐在长桌两边，隔着烛光握着手相视而笑；新郎起身为新娘拉开椅子，新娘提着裙摆入座；新娘侧坐在长桌旁端起香槟杯笑，新郎站在桌边低头看她；两人站在长桌两边，新娘读着手里的誓言卡，新郎看着她听；两人站在栈台上，新郎搂着新娘在串灯下慢舞；新娘拿起马灯，两人并肩站在栈台边看湖面。'),
    )),
    Room('light_teepee', '三角串灯架野餐', (
        RoomArea('picnic', '野餐毯上',
                 '夜晚的海边沙滩上立着一个三角形的木架，木架上缠满暖黄色的小灯泡，顶上和一侧挂着绿叶和几朵橙红色的花；木架下铺着一块浅色的野餐毯，毯子上和周围摆着一圈高低不同的白色蜡烛、两只香槟杯和一盘红色的水果；背后是深蓝色的海面和远处海岸零星的灯光，天空是深钴蓝色，飘着几缕云。',
                 '夜色是深钴蓝色，海面暗下去；木架上的灯串和地上的蜡烛是暖色光源，照亮木架下和野餐毯，向四周很快变暗；一盏柔和的灯从侧前方照亮人物，面部清楚，不是剪影；冷暖分明，暖光只在灯和蜡烛附近，整体不发黄、不过曝。',
                 play='两人并肩坐在野餐毯上碰杯，新娘靠在新郎肩上；新娘跪坐在毯子上点蜡烛，新郎在一旁看她；两人站在三角架下，新郎低头亲吻新娘的额头；两人蹲在蜡烛旁凑近点燃仙女棒，火花照亮两人的脸。'),
    )),
    # V7.296 (2026-11-28, user: 按你的方案归类 … 把三个新房间写进代码 … 三张都生成): three scenes after the 95 new 参考照/夜景
    # photos, Gemini Nano Banana 2.1 with the couple blurred (data/style-review/night-scenes/v2): 草坡串灯 N39, 折叠椅烛光 N4, 篝火 N46.
    Room('coast_grass_lights', '海边草坡串灯烛光', (
        RoomArea('grass', '草坡上',
                 '日落后海边的一片草坡：前景是一块平整的深绿色草地，草地上蜿蜒散落着一串暖黄色的小灯串；画面左下角靠前摆着一张原木色折叠小桌，桌上点着几支白色柱形蜡烛，桌后是两把米色帆布折叠椅；草地右后方是茂密的深绿灌木丛，开着白色和淡紫色的小花，左侧是高高的芦苇；往后是一片平静的海面，远处天边有淡淡的城市灯光轮廓；天空是紫蓝色，铺着深灰蓝色的云层，天边留着粉橙色的晚霞。人站在草地中间的空地上，或坐在折叠椅上。',
                 '日落后的蓝调天光，天空是紫蓝色，天边留着粉橙色的晚霞，海面和草坡比天空暗；灯串和蜡烛是暖色光点，只照亮附近的草地和桌椅；一盏柔和的灯从侧前方照亮人物，面部清楚，有自然的明暗，不是剪影；冷暖分明，暖光只在灯和蜡烛附近，整体不发黄。',
                 play='新娘坐在折叠椅上，新郎站在她身后俯身，两人一起看小桌上的蜡烛；新娘坐在折叠椅上看镜头，新郎站在她身后，一只手搭在椅背上；两人站在草地上相拥，新郎贴着新娘的脸颊，长头纱被风吹起横过画面；两人站在草地中间，新郎从身后环抱新娘，一起看远处的海；新娘提起裙摆走过灯串，新郎牵着她的手；两人并肩坐在折叠椅上，新娘靠在新郎肩上；新郎单膝蹲在小桌旁，为新娘点蜡烛。'),
    )),
    Room('beach_chair_candles', '海边折叠椅烛光', (
        RoomArea('pier', '堤岸上',
                 '傍晚海边一条平整的浅灰色石板堤岸，堤岸左侧摆着两把木质折叠蝴蝶椅，椅子之间是一张原木色折叠小桌，桌上放着一盏复古马灯、几支白色蜡烛和玻璃烛杯，桌旁地上放着一盏暖黄色的小蜡烛灯；椅子和小桌周围是成丛的白玫瑰、绿叶和白色的蒲苇花艺；堤岸中间偏右是一大块空地；往后是平静的深蓝色海面，左后方是一条低矮的深色山岬；天空是深蓝紫色，右侧天边有一点淡淡的粉紫。人站在堤岸中间的空地上，或坐在折叠椅上。',
                 '日落后的蓝调天光，天空和海面是深蓝紫色，山岬沉进暗处；马灯、蜡烛和小蜡烛灯是暖色光点，只照亮椅子、小桌和附近的堤岸；一盏柔和的灯从侧前方照亮人物，面部清楚，有自然的明暗，不是剪影；冷暖分明，暖光只在灯和蜡烛附近，整体不发黄。',
                 play='新娘坐在折叠椅上，新郎坐在另一把椅子上，两人隔着小桌看着对方笑；过肩拍，新郎坐在画面一侧背对镜头，新娘坐在对面捧着杯子朝他笑；新郎从侧面抱住新娘，两人笑着低头；新娘拿起小桌上的马灯，新郎站在她身后环抱她；两人牵着手沿着堤岸慢慢走；新郎蹲在小桌旁点蜡烛，新娘站在一旁低头看他；两人并肩站在堤岸边，背对镜头看远处的海。'),
    )),
    Room('coast_bonfire', '海岸篝火', (
        RoomArea('shore', '石板岸上',
                 '夜色渐深的海边，前景是一片平整的深灰色石板岸；画面中间偏下放着一个黑色铁盆篝火，火焰明亮；篝火两侧各摆着一把原木扶手的黑色折叠椅，朝向篝火；椅子和篝火的外侧是成丛的白色洋桔梗、尤加利叶和绿叶花艺，花丛旁各有一盏复古小马灯和玻璃烛杯；石板岸边缘是一排碎礁石；往后是深蓝色的海面，远处一座跨海大桥横在海面上，桥上有零星的灯光；天空是深蓝色。人坐在折叠椅上，或站在两把椅子之间、篝火旁。',
                 '夜色渐深的蓝调，天空和海面是深蓝色，跨海大桥的灯是远处的小光点；篝火是最亮的暖色光源，照亮石板岸、椅子和花丛，向四周很快变暗；一盏柔和的灯从侧前方照亮人物，面部清楚，有自然的明暗，不是剪影，脸不被火光染成一片橙色；冷暖分明，暖光只在篝火和小马灯附近，整体不发黄、不过曝。',
                 play='新娘和新郎各坐一把折叠椅，隔着篝火看着对方笑；两人并肩站在篝火旁，向火伸出手取暖；新郎站在篝火后，牵起坐着的新娘的手；新郎单膝跪在篝火旁，握住坐着的新娘的双手，两人低头笑；两人站在篝火后拥吻，长头纱被风吹起；两人站在两把椅子之间，新郎从身后环抱新娘；新娘坐在折叠椅上，新郎蹲在她身旁。'),
    )),
)

# Every room, retired ones too; style_rooms gives the ones offered for new samples.
STYLE_ROOMS: dict[str, tuple[Room, ...]] = {'french_couture': _FRENCH_COUTURE_ROOMS, 'minimal_bridal': _MINIMAL_BRIDAL_ROOMS,
                                            'forest_film': _FOREST_FILM_ROOMS, 'city_story': _CITY_STORY_ROOMS,
                                            'chinese_celebration': _CHINESE_CELEBRATION_ROOMS,
                                            'garden_lawn': _GARDEN_LAWN_ROOMS,
                                            'flower_house': _FLOWER_HOUSE_ROOMS,
                                            'seaside_sunset': _SEASIDE_ROOMS,
                                            'korean_fresh': _KOREAN_FRESH_ROOMS,
                                            'night_ceremony': _NIGHT_CEREMONY_ROOMS}


def style_rooms(style_id: str) -> tuple[Room, ...]:
    """The rooms offered for new samples (V7.58: not the retired ones)."""
    return tuple(room for room in STYLE_ROOMS.get(style_id, ()) if not room.retired)


def has_rooms(style_id: str) -> bool:
    return bool(style_rooms(style_id))


def get_room(style_id: str, room_id: str | None) -> Room | None:
    """Any room of the style, retired ones too: a picture shot in a retired room keeps it."""
    return next((room for room in STYLE_ROOMS.get(style_id, ()) if room.id == room_id), None)


def default_room(style_id: str) -> str | None:
    """The room a sample is shot in when none is picked: the style's first."""
    rooms = style_rooms(style_id)
    return rooms[0].id if rooms else None


def room_area(style_id: str, room_id: str, area: int) -> RoomArea:
    """Area number `area` (from 1) of the room; ValueError for a room or number the style does not have."""
    room = get_room(style_id, room_id)
    if room is None or not 1 <= area <= len(room.areas):
        raise ValueError(f'unknown room area {style_id}/{room_id}/{area}')
    return room.areas[area - 1]


def room_placed(style_id: str, room_id: str | None) -> bool:
    """Whether the room's style art uses its staging text (RoomArea.placed)."""
    room = get_room(style_id, room_id)
    return room is not None and room.areas[0].placed


def room_image_version(style_id: str, room_id: str) -> int:
    """The version of the room's picture that its style arts are made from (V7.57: per room)."""
    room = get_room(style_id, room_id)
    return room.image_version if room is not None and room.image_version is not None else ROOM_IMAGE_VERSION


def main_image(style_id: str, room_id: str) -> Path:
    """The room's main picture (area 1), kept in the repository."""
    library_image = LIBRARY_ROOM_IMAGES.get((style_id, room_id))
    if library_image is not None:
        return library_image
    return ROOM_IMAGE_DIR / style_id / room_id / f'1_{room_area(style_id, room_id, 1).id}.jpg'


def area_image(style_id: str, room_id: str, area: int) -> Path | None:
    """The area's own picture: the main picture for area 1, an angle added in the library (V7.279) for another
    area; None for an area described only in words inside the main picture (V7.50)."""
    if area == 1:
        return main_image(style_id, room_id)
    return LIBRARY_AREA_IMAGES.get((style_id, room_id, room_area(style_id, room_id, area).id))
