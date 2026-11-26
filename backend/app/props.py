"""Reusable props available to selected styles."""

from typing import NamedTuple


class Prop(NamedTuple):
    id: str
    name: str
    look: str
    use: str
    styles: tuple[str, ...]
    suited_outfits: tuple[str, ...] = ()


PROPS = (
    Prop(
        'prop_bamboo_xi_fan', '竹编囍字团扇',
        '一把米白色细竹编的团扇，扇面是上端略尖的圆形，约一个脸大，正中贴一个红色毛毡剪成的「囍」字，扇面上沿别一朵红色绸花，扇柄缠红绳，垂一小段红流苏。',
        '新娘把团扇举在脸边半遮下巴，看镜头笑；两人各拿一把，扇面并排挡在胸前；新郎把团扇举过新娘头顶。',
        ('chinese_celebration',)),
    Prop(
        'prop_xi_cards', '小囍字手牌',
        '一对红色硬卡纸镂空剪成的「囍」字手牌，每枚约一个手掌大，字形规整、红色饱满，没有其他图案和文字。',
        '两人各举一枚凑在脸颊边，嘟嘴或歪头看镜头；新娘把手牌贴在新郎脸边，新郎笑着看她。',
        ('chinese_celebration',)),
    Prop(
        'prop_persimmon_tray', '一盘柿子',
        '一只浅口圆形深红色木托盘，直径约四十厘米，盘里堆着八九个橙红色、带绿色果蒂的圆柿子。',
        '新娘双手端着一盘柿子举到脸边，侧头看镜头；两人各拿一个柿子挡住一只眼，一起朝镜头笑；新郎从盘里拿起一个递向镜头。',
        ('chinese_celebration',)),
    Prop(
        'prop_silk_ball', '红绸绣球',
        '一只红色缎面绸带扎成的大绣球，直径约四十厘米，绸瓣层层翻卷，两侧各连一条约两米长的红色缎面绸带。',
        '新郎提着绣球，新娘拉着红绸的另一端，两人隔着红绸相视而笑；新郎坐在地上提着绣球，新娘站在一旁拉着绸带低头看他。',
        ('chinese_celebration',)),
    Prop(
        'prop_red_sash', '红绸带',
        '一条约三米长、二十厘米宽的正红色缎面绸带，叠成几折，有柔和的光泽。',
        '两人各拉一端，新娘向后仰身笑，新郎被拉得歪过身子；新郎把红绸绕过新娘肩头，两人凑在一起看镜头。',
        ('chinese_celebration',)),
    Prop(
        'prop_gold_round_fan', '金色刺绣团扇',
        '一把圆形团扇，扇面是金色缎面，绣着金色和浅彩色的花鸟纹，深色木扇柄，柄端垂一小段金红色流苏。',
        '新娘坐在椅上，团扇拿在胸前看镜头，新郎站在身后；新娘用团扇半遮下巴，新郎俯身贴近她。',
        ('chinese_celebration',),
        ('celebration_xiuhe_crane', 'celebration_dragon_phoenix', 'celebration_gold_phoenix')),
)

PROP_BY_ID = {prop.id: prop for prop in PROPS}
MAX_PROPS = 2


def props_for_style(style_id: str) -> tuple[Prop, ...]:
    return tuple(prop for prop in PROPS if style_id in prop.styles)
