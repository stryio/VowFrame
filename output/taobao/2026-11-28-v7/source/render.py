"""Build the v7 main images and detail pages: proof first (original vs result), then the promise."""

from __future__ import annotations

import html
import json
import math
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

import drawing as art


BASE = Path(__file__).resolve().parents[1]
STYLES = [
    ('french', '法式复古'), ('bridal', '主纱系列'), ('forest', '森系胶片'), ('street', '街拍故事'),
    ('sea', '海岸海岛'), ('chinese', '喜嫁新中式'), ('night', '夜景仪式'), ('greenhouse', '花房'),
    ('korean', '韩系清新'),
]

RED = '#A3192F'
GOLD_LIGHT = '#F7DFA4'
GOLD_DEEP = '#D9A954'
PINK = '#FFE1E1'

PROMISE = '先出小样 · 不满意全额退款'


def prepare():
    for folder in ['masters', 'upload/main', 'upload/main34', 'upload/detail', 'preview']:
        (BASE / folder).mkdir(parents=True, exist_ok=True)
    for key, _ in STYLES:
        art.ASSETS[key] = BASE / 'assets' / f'{key}.jpg'
    art.ASSETS['hero'] = BASE / 'assets' / 'hero.jpg'
    for key in ['selfie_bride', 'selfie_groom']:
        art.ASSETS[key] = BASE / 'assets' / f'{key}.jpg'


def record(c, kind, number, slug, title, role):
    c.save(kind, number, slug, title)
    art.MANIFEST[-1]['purpose'] = role


# ---------------------------------------------------------------- main images

def band(c, headline, line, seal_top='AI婚纱照', seal_bottom='先出小样', headline_size=116):
    """Red bottom band: one big headline, one short line, and the gold seal that repeats the promise."""
    c.rect(0, 1290, 1600, 310, RED)
    c.text(60, 1318, headline, headline_size, art.WHITE, weight=900, max_width=1040)
    c.text(64, 1485, line, 46, PINK, weight=500, max_width=1040)
    c.rect(1140, 1236, 410, 300, GOLD_DEEP, radius=18)
    c.rect(1152, 1248, 386, 276, GOLD_LIGHT, radius=12)
    c.text(1345, 1290, seal_top, 84, RED, family='serif', weight=900, align='center')
    c.rect(1176, 1420, 338, 74, RED, radius=8)
    c.text(1345, 1430, seal_bottom, 42, GOLD_LIGHT, weight=700, align='center')


def selfies(c, cx, cy, r, gap):
    """The couple's own plain photos, the input every result was made from."""
    for i, key in enumerate(['selfie_bride', 'selfie_groom']):
        c.round_photo(art.BASE / 'assets' / f'{key}.jpg', cx, cy + i * gap, r)
    c.rect(cx - 86, cy + gap + r - 10, 172, 60, RED, radius=30)
    c.text(cx, cy + gap + r - 2, '原图', 38, art.WHITE, weight=800, align='center')


def pill(c, cx, y, value, width=240, size=40, fill=RED, color=art.WHITE):
    c.rect(cx - width / 2, y, width, 70, fill, radius=35)
    c.text(cx, y + 11, value, size, color, weight=800, align='center')


def main_images():
    # 1 hero: result + the two selfies it came from
    c = art.Canvas(1600, 1600)
    c.photo('hero', 0, 0, 1600, 1600, position=(.5, 0))
    selfies(c, 170, 690, 135, 300)
    band(c, '一张自拍 定制婚纱照', PROMISE, seal_bottom='4K 高清', headline_size=106)
    record(c, 'main', 1, 'service_hero', '一张自拍定制婚纱照', '首图：自拍变婚纱照，并给出小样与退款承诺')

    # 2 style sample: night ceremony
    c = art.Canvas(1600, 1600)
    c.photo('night', 0, 0, 1600, 1290, position=(.5, .4))
    band(c, '夜景仪式', '暮色  ·  冷焰火  ·  串灯', seal_bottom='多种风格可选')
    record(c, 'main', 2, 'style_night', '夜景仪式样片', '风格样片：夜景仪式')

    # 3 original -> result
    c = art.Canvas(1600, 1600, '#F4EEE8')
    c.photo('street', 640, 0, 960, 1290, position=(.5, .1))
    for i, key in enumerate(['selfie_bride', 'selfie_groom']):
        y = 40 + i * 620
        c.photo(key, 40, y, 440, 590, position=(.5, .3))
        pill(c, 260, y + 500, '你的原图', width=230, size=38)
    c.polygon([(500, 575), (620, 645), (500, 715)], RED)
    pill(c, 1450, 40, '成片', width=200, size=44, fill=GOLD_DEEP, color=RED)
    band(c, '成片看得出是你', '五官特征高相似，告别一眼假', seal_bottom='高相似')
    record(c, 'main', 3, 'online_service', '成片看得出是你', '原图与成片并排对照')

    # 4 style sample: new-Chinese celebration
    c = art.Canvas(1600, 1600)
    c.photo('chinese', 0, 0, 1600, 1290, position=(.5, .25))
    band(c, '喜嫁新中式', '深红礼服  ·  红木  ·  灯笼', seal_bottom='多种风格可选')
    record(c, 'main', 4, 'style_chinese', '喜嫁新中式样片', '风格样片：喜嫁新中式')

    # 5 4K and unlimited revisions
    c = art.Canvas(1600, 1600)
    c.photo('french', 0, 0, 796, 1290, position=(.5, .15))
    c.photo('greenhouse', 804, 0, 796, 1290, position=(.5, .15))
    c.rect(40, 40, 200, 110, GOLD_LIGHT, radius=22)
    c.text(140, 52, '4K', 84, RED, weight=900, align='center')
    band(c, '4K 高清 · 无限修改', '放大看也清晰，改到满意为止', seal_bottom='无限修改', headline_size=106)
    record(c, 'main', 5, 'personal_choice', '4K高清无限修改', '交付规格与修改承诺')


def band34(c, headline, line, seal_top='AI婚纱照', seal_bottom='多种风格可选', size=118):
    """3:4 version of the red band: taller, because the picture itself is taller."""
    c.rect(0, 1560, 1500, 440, RED)
    c.text(60, 1640, headline, size, art.WHITE, weight=900, max_width=960)
    c.text(64, 1830, line, 54, PINK, weight=500, max_width=960)
    c.rect(1060, 1500, 390, 340, GOLD_DEEP, radius=18)
    c.rect(1072, 1512, 366, 316, GOLD_LIGHT, radius=12)
    c.text(1255, 1560, seal_top, 76, RED, family='serif', weight=900, align='center')
    c.rect(1090, 1715, 330, 80, RED, radius=8)
    c.text(1255, 1731, seal_bottom, 42, GOLD_LIGHT, weight=700, align='center')


def main34_images():
    c = art.Canvas(1500, 2000)
    c.photo('hero', 0, 0, 1500, 1560, position=(.5, 0))
    selfies(c, 160, 620, 125, 290)
    band34(c, '一张自拍 定制婚纱照', PROMISE, seal_bottom='4K 高清', size=104)
    record(c, 'main34', 1, 'service_hero', '一张自拍定制婚纱照', '3:4 首图：自拍变婚纱照，并给出小样与退款承诺')

    c = art.Canvas(1500, 2000)
    c.photo('night', 0, 0, 1500, 1560, position=(.5, .4))
    band34(c, '夜景仪式', '暮色  ·  冷焰火  ·  串灯')
    record(c, 'main34', 2, 'style_night', '夜景仪式样片', '3:4 风格样片：夜景仪式')

    c = art.Canvas(1500, 2000, '#F4EEE8')
    c.photo('street', 620, 0, 880, 1560, position=(.5, .1))
    for i, key in enumerate(['selfie_bride', 'selfie_groom']):
        y = 40 + i * 760
        c.photo(key, 40, y, 420, 740, position=(.5, .3))
        pill(c, 250, y + 640, '你的原图', width=230, size=38)
    c.polygon([(480, 740), (600, 800), (480, 860)], RED)
    pill(c, 1380, 40, '成片', width=200, size=44, fill=GOLD_DEEP, color=RED)
    band34(c, '成片看得出是你', '五官特征高相似，告别一眼假', seal_bottom='高相似')
    record(c, 'main34', 3, 'online_service', '成片看得出是你', '3:4 原图与成片并排对照')

    c = art.Canvas(1500, 2000)
    c.photo('chinese', 0, 0, 1500, 1560, position=(.5, .3))
    band34(c, '喜嫁新中式', '深红礼服  ·  红木  ·  灯笼')
    record(c, 'main34', 4, 'style_chinese', '喜嫁新中式样片', '3:4 风格样片：喜嫁新中式')

    c = art.Canvas(1500, 2000)
    c.photo('french', 0, 0, 746, 1560, position=(.5, .15))
    c.photo('greenhouse', 754, 0, 746, 1560, position=(.5, .15))
    c.rect(40, 40, 200, 110, GOLD_LIGHT, radius=22)
    c.text(140, 52, '4K', 84, RED, weight=900, align='center')
    band34(c, '4K 高清 · 无限修改', '放大看也清晰，改到满意为止', seal_bottom='无限修改', size=104)
    record(c, 'main34', 5, 'personal_choice', '4K高清无限修改', '3:4 交付规格与修改承诺')


# ---------------------------------------------------------------- detail pages

def header(c, title, subtitle=None):
    c.text(59, 136, title, 79, family='serif', weight=550, line_height=1.32, max_width=1380)
    if subtitle:
        rows = title.count('\n') + 1
        c.text(64, 136 + rows * 104 + 32, subtitle, 32, art.MUTED, max_width=1372)


def footer(c, note='AI 生成风格示例 · 定制效果因照片与选择而异'):
    c.text(1436, 2145, note, 24, art.MUTED, align='right')


def caption_strip(c, x, y, width, value):
    c.rect(x, y, width, 80, art.CREAM)
    c.text(x + 22, y + 22, value, 34, weight=500, max_width=width - 44)


def style_grid(c, left, top, width, photo_height, caption_height, gap, label_size):
    card_width = (width - gap * 2) // 3
    for index, (key, name) in enumerate(STYLES):
        column, row = index % 3, index // 3
        x = left + column * (card_width + gap)
        y = top + row * (photo_height + caption_height + gap)
        c.photo(key, x, y, card_width, photo_height, position=(.5, 0))
        c.rect(x, y + photo_height, card_width, caption_height, art.WHITE)
        c.text(x + card_width / 2, y + photo_height + (caption_height - label_size) / 2,
               name, label_size, weight=600, align='center', max_width=card_width - 20)


def arrow_down(c, cx, y, half=44, height=60):
    c.polygon([(cx - half, y), (cx + half, y), (cx, y + height)], RED)


def detail_hero():
    c = art.Canvas(1500, 2200)
    c.photo('french', 0, 0, 1500, 1400, position=(.5, .12))
    for cx, key, name in [(210, 'selfie_bride', '新娘原图'), (500, 'selfie_groom', '新郎原图')]:
        c.round_photo(art.BASE / 'assets' / f'{key}.jpg', cx, 1400, 130, border=10)
        c.text(cx, 1560, name, 34, weight=500, align='center')
    c.text(64, 1630, '一张自拍\n定制你们的婚纱照', 84, family='serif', weight=550, line_height=1.32)
    c.line(64, 1960, 1436, 1960)
    for i, label in enumerate(['先出小样', '不满意全额退款', '4K 高清', '无限次修改']):
        c.text(64 + 343 * i + 171, 2020, label, 38, RED, weight=600, align='center', max_width=330)
    footer(c)
    record(c, 'detail', 1, 'what_you_buy', '一张自拍定制婚纱照', '主视觉：原图头像、成片，一行说清四项承诺')


def detail_proof():
    c = art.Canvas(1500, 2200)
    header(c, '成片里，还是你们俩', '每人只需一张近期正面照，同样两张自拍可以选不同风格。')
    sx = 358
    for i, (key, name) in enumerate([('selfie_bride', '新娘 · 原图'), ('selfie_groom', '新郎 · 原图')]):
        x = sx + i * 404
        c.photo(key, x, 440, 380, 480, position=(.5, .1))
        pill(c, x + 190, 850, name, width=260, size=32)
    arrow_down(c, 750, 950)
    width = (1372 - 48) // 3
    for i, (key, name) in enumerate([('french', '法式复古'), ('sea', '海岸海岛'), ('chinese', '喜嫁新中式')]):
        x = 64 + i * (width + 24)
        c.photo(key, x, 1040, width, 800, position=(.5, 0))
        c.text(x + width / 2, 1868, name, 36, family='serif', weight=550, align='center')
    c.text(750, 2000, '五官特征高相似，告别一眼假。', 38, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 2, 'proof', '成片里还是你们俩', '同一对原图，三种风格成片，证明高相似')


def detail_promise():
    c = art.Canvas(1500, 2200)
    header(c, '先看小样\n满意再继续', '下单没有负担，每一步都说清楚。')
    c.photo('greenhouse', 920, 560, 516, 1200, position=(.5, .1))
    rows = [('1', '先出 1 张小样', '收到照片后，先做一张\n给你看效果。', False),
            ('2', '小样不满意，全额退款', '小样阶段不满意，\n退还全款。', True),
            ('3', '成片无限次修改', '确认继续后，哪里想改\n都可以说，改到满意。', False)]
    for i, (n, title, body, hot) in enumerate(rows):
        y = 560 + i * 410
        c.rect(64, y, 820, 380, RED if hot else art.WHITE, radius=28)
        c.circle(160, y + 190, 56, GOLD_LIGHT if hot else RED)
        c.text(160, y + 190 - 34, n, 68, RED if hot else art.WHITE, weight=900, align='center')
        c.text(250, y + 52, title, 44, art.WHITE if hot else art.INK, weight=800, max_width=600)
        c.text(252, y + 150, body, 33, PINK if hot else art.MUTED, line_height=1.5, max_width=600)
    c.rect(64, 1830, 1372, 130, GOLD_LIGHT, radius=24)
    c.text(750, 1865, '成片交付后不支持退款，修改次数不限。', 40, RED, weight=700, align='center')
    footer(c)
    record(c, 'detail', 3, 'promise', '先看小样满意再继续', '小样、退款、无限修改三项承诺，并写明成片后不退款')


def style_page():
    c = art.Canvas(1500, 2200)
    header(c, '9 种风格，一张选好', '告诉客服喜欢的风格名称即可，每张照片都可以选不同风格。')
    style_grid(c, 64, 350, 1372, 470, 80, 24, 38)
    c.text(750, 2072, '婚纱款式、发型有偏好，可以告诉客服。', 32, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 4, 'style_menu', '9 种风格，一张选好', '一张九宫格展示全部风格，直接按风格名称选择')
    art.MANIFEST[-1]['section'] = 'styles'
    art.MANIFEST[-1]['style_names'] = [name for _, name in STYLES]


def detail_chinese():
    c = art.Canvas(1500, 2200)
    c.photo('chinese', 0, 0, 1500, 1700, position=(.5, 0))
    c.text(64, 1760, '喜嫁新中式', 84, family='serif', weight=550)
    c.text(67, 1900, '深红礼服与新中式布景，适合领证纪念和婚礼现场展示。', 35, art.MUTED, max_width=1372)
    footer(c)
    record(c, 'detail', 5, 'chinese', '喜嫁新中式', '风格大图：新中式')


def detail_outdoor():
    c = art.Canvas(1500, 2200)
    header(c, '森林、海岸、夜晚\n风景由你选', '森系胶片、海岸海岛、夜景仪式。')
    for i, (key, name) in enumerate([('forest', '森系胶片'), ('sea', '海岸海岛'), ('night', '夜景仪式')]):
        x = 64 + i * 468
        c.photo(key, x, 510, 436, 1240, position=(.5, 0))
        c.text(x + 218, 1798, name, 37, family='serif', weight=550, align='center')
    c.text(750, 1967, '纪念的是你们，风格可以慢慢选。', 37, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 6, 'outdoor', '森林海岸夜晚三联', '风格大图：森系胶片、海岸海岛、夜景仪式')


def detail_flow():
    c = art.Canvas(1500, 2200)
    header(c, '4 步，拿到\n你们的婚纱照', '全程线上，不用到店。')
    c.photo('forest', 980, 510, 456, 1240, position=(.5, 0))
    steps = [('选好套餐下单', '按需要选择合适的套餐', False),
             ('发照片，选风格', '每人一张近期正面照，说出喜欢的风格', False),
             ('先收 1 张小样', '不满意，全额退款；满意，继续制作', True),
             ('收到 4K 成片', '网盘发送 4K 高清原图，可无限次修改', False)]
    for i, (title, body, hot) in enumerate(steps):
        y = 510 + i * 310
        c.rect(64, y, 880, 280, RED if hot else art.WHITE, radius=26)
        c.circle(160, y + 140, 50, GOLD_LIGHT if hot else RED)
        c.text(160, y + 140 - 30, str(i + 1), 60, RED if hot else art.WHITE, weight=900, align='center')
        c.text(240, y + 50, title, 46, art.WHITE if hot else art.INK, weight=800, max_width=680)
        c.text(242, y + 150, body, 29, PINK if hot else art.MUTED, max_width=680)
    c.text(750, 1900, '具体套餐内容，以商品说明与客服确认为准。', 32, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 7, 'how_to_order', '四步拿到婚纱照', '下单流程，第三步写明小样与退款')


def detail_photo_upload():
    c = art.Canvas(1500, 2200)
    header(c, '每人提供近期近照', '单人正面照，清晰自然。聊天发送时请勾选「原图」。')
    for i, (key, name) in enumerate([('selfie_bride', '新娘 · 近照'), ('selfie_groom', '新郎 · 近照')]):
        x = 64 + i * 700
        c.photo(key, x, 420, 672, 700, position=(.5, 0 if key == 'selfie_bride' else .2))
        caption_strip(c, x, 1120, 672, name)
    c.text(64, 1320, '照片要求', 44, family='serif', weight=550)
    for i, (text, reason) in enumerate([
        ('正脸看镜头，头摆正', '不侧头、不歪头、不低头、不抬头，脸型才不会被画错'),
        ('表情自然放松', '平静或微微一笑即可，不大笑、不闭眼、不做鬼脸'),
        ('光线均匀明亮', '白天面朝窗户，脸上没有阴影，避免逆光和偏黄的灯光'),
        ('五官完整，不美颜', '不戴墨镜口罩帽子，头发不遮脸，不用美颜和滤镜'),
    ]):
        y = 1420 + i * 150
        c.circle(78, y + 30, 9, art.GOLD)
        c.text(108, y, text, 40, weight=500)
        c.text(108, y + 62, reason, 32, art.MUTED)
    c.text(64, 2040, '小贴士：手机与眼睛同高，一臂距离拍，不要贴近广角自拍。', 30, art.MUTED)
    footer(c)
    record(c, 'detail', 8, 'photo_upload', '近期近照与照片要求', '每人提供近期单人正面照；头摆正、表情自然、光线均匀、不美颜')


def detail_delivery():
    c = art.Canvas(1500, 2200)
    header(c, '收到的是\n4K 高清电子照片', '放大细看，依然清晰。')
    c.photo('bridal', 64, 514, 672, 1150, position=(.5, 0))
    c.photo('night', 764, 514, 672, 1150, position=(.5, 0))
    for i, (big, small) in enumerate([('4K', '高清分辨率'), ('网盘', '链接发送下载'), ('不限次', '成片修改')]):
        x = 64 + i * 468
        c.rect(x, 1730, 436, 230, art.WHITE, radius=24)
        c.text(x + 218, 1760, big, 70, RED, family='serif', weight=900, align='center')
        c.text(x + 218, 1880, small, 32, art.MUTED, align='center')
    c.text(750, 2030, '交付电子照片，不含实物相册和冲印。', 32, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 9, 'what_you_receive', '收到4K高清电子照片', '交付规格：4K、网盘、不限次修改，不含实物')


def detail_questions():
    c = art.Canvas(1500, 2200)
    header(c, '下单前\n你可能还想问', '先把关心的事聊清楚，再开始你们的定制。')
    c.photo('bridal', 64, 512, 600, 1260, position=(.5, 0))
    for i, (question, answer) in enumerate([
        ('需要到店拍摄吗？', '线上沟通即可，无需到店。'),
        ('小样不满意怎么办？', '小样阶段不满意，全额退款。'),
        ('成片可以修改吗？', '可以，次数不限；成片交付后不退款。'),
        ('能选喜欢的风格吗？', '可以，9 种风格任选。'),
        ('多少钱，多久能收到？', '按所选套餐与确认的排期。'),
    ]):
        y = 548 + i * 244
        c.text(726, y, question, 39, weight=500, max_width=710)
        c.text(726, y + 78, answer, 30, art.MUTED, max_width=710)
        if i < 4:
            c.line(726, y + 170, 1436, y + 170)
    c.rect(64, 1870, 1372, 165, art.FOREST)
    c.text(750, 1918, '把喜欢的图发给客服，先出一张小样看看。', 39, art.WHITE, align='center', weight=500)
    footer(c)
    record(c, 'detail', 10, 'questions', '下单前常见问题', '回答买家的常见顾虑，退款与修改规则写清')


def detail_images():
    detail_hero()
    detail_proof()
    detail_promise()
    style_page()
    detail_chinese()
    detail_outdoor()
    detail_flow()
    detail_photo_upload()
    detail_delivery()
    detail_questions()


# ---------------------------------------------------------------- outputs

def previews():
    for kind, columns, tw, title in [('main', 5, 320, '主图 1:1'), ('main34', 5, 300, '主图 3:4'), ('detail', 5, 300, '详情图 · 先证明，再承诺')]:
        entries = [e for e in art.MANIFEST if e['kind'] == kind]
        th = tw if kind == 'main' else round(tw * 4 / 3) if kind == 'main34' else round(tw * 22 / 15)
        rows = math.ceil(len(entries) / columns)
        board = Image.new('RGB', (tw * columns, 80 + rows * (th + 42)), '#E6DFD6')
        d = ImageDraw.Draw(board)
        d.text((18, 21), title, font=art.font(29, weight=500), fill=art.INK, anchor='lt')
        for i, entry in enumerate(entries):
            x, y = i % columns * tw, 80 + i // columns * (th + 42)
            im = Image.open(BASE / entry['file'])
            im.thumbnail((tw - 12, th - 12), Image.Resampling.LANCZOS)
            board.paste(im, (x + (tw - im.width) // 2, y))
            d.text((x + 10, y + th), entry['title'], font=art.font(17), fill=art.INK, anchor='lt')
        board.save(BASE / 'preview' / f'{kind}_overview.jpg', quality=95, subsampling=0)
    details = [e for e in art.MANIFEST if e['kind'] == 'detail']
    long_image = Image.new('RGB', (750, 1100 * len(details)), art.CREAM)
    for i, entry in enumerate(details):
        long_image.paste(Image.open(BASE / entry['file']).resize((750, 1100), Image.Resampling.LANCZOS), (0, 1100 * i))
    long_image.save(BASE / 'preview/detail_long.jpg', quality=94, subsampling=0)
    Image.open(BASE / 'upload/main/01_service_hero.jpg').resize((400, 400), Image.Resampling.LANCZOS).save(BASE / 'preview/main_thumbnail_400.jpg', quality=95)
    styles = [e for e in art.MANIFEST if e.get('section') == 'styles']
    shutil.copy2(BASE / styles[0]['file'], BASE / 'preview/styles_overview.jpg')


def gallery():
    sections = []
    for kind, title in [('main', '商品主图 1:1'), ('main34', '商品主图 3:4'), ('detail', '商品详情')]:
        figures = ''.join(f'<figure><a href="{e["file"]}"><img src="{e["file"]}" alt="{html.escape(e["title"])}"></a>'
                          f'<figcaption>{html.escape(e["title"])}</figcaption></figure>' for e in art.MANIFEST if e['kind'] == kind)
        sections.append(f'<section><h2>{title}</h2><div class="grid {kind}">{figures}</div></section>')
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>AI婚纱照定制</title><style>body{margin:0;background:#FAF8F5;color:#292725;font:16px/1.7 system-ui,sans-serif}'
            'header,section{max-width:1600px;margin:auto;padding:30px}header{border-bottom:1px solid #DDD4C8}'
            'h1{font-size:36px;font-weight:500}.grid{display:grid;gap:16px}.main,.main34{grid-template-columns:repeat(5,1fr)}'
            '.detail{grid-template-columns:repeat(5,1fr)}figure{margin:0}img{display:block;width:100%}'
            'figcaption,p{color:#736A60}figcaption{margin-top:10px}@media(max-width:950px){.main,.main34,.detail{grid-template-columns:repeat(2,1fr)}}'
            '</style><header><h1>一张自拍，定制你们的婚纱照。</h1><p>先出小样 · 不满意全额退款 · 4K 高清 · 无限次修改</p></header>'
            + ''.join(sections) + '</html>')
    (BASE / 'index.html').write_text(page, encoding='utf-8')


def validate():
    forbidden = ['瘦脸', '遮瑕', '提亮', '法令纹', '修脸', '换脸', '参数', '模型', 'API', '提示词', '参考图', '生成器', '定妆', '分镜',
                 '相似度', '个工作日', '%', '万', '大师', '免费重做', '2 轮', '两轮']
    overlaps = []
    for e in art.MANIFEST:
        text = '\n'.join(e['copy'])
        assert not any(word in text for word in forbidden), (e['file'], [w for w in forbidden if w in text])
        with Image.open(BASE / e['file']) as im:
            assert im.size == {'main': (1600, 1600), 'main34': (1500, 2000), 'detail': (1500, 2200)}[e['kind']]
        for i, a in enumerate(e['text_bounds']):
            for b in e['text_bounds'][i + 1:]:
                ax1, ay1, ax2, ay2 = a['bounds']
                bx1, by1, bx2, by2 = b['bounds']
                if min(ax2, bx2) - max(ax1, bx1) > 1 and min(ay2, by2) - max(ay1, by1) > 1:
                    overlaps.append([e['file'], a['text'], b['text']])
    assert not overlaps, overlaps
    style_entries = [e for e in art.MANIFEST if e.get('section') == 'styles']
    assert len(style_entries) == 1 and len(style_entries[0]['style_names']) == 9
    assert [name for e in style_entries for name in e['style_names']] == [name for _, name in STYLES]
    report = {'images': len(art.MANIFEST), 'main_count': 5, 'main34_count': 5, 'detail_count': 10, 'text_overlaps': 0,
              'promises': ['先出 1 张小样', '小样不满意全额退款', '成片交付后不退款', '成片无限次修改', '4K 分辨率'],
              'service_content': ['主视觉', '原图对照', '小样与退款保障', '九种风格', '风格大图', '下单流程', '照片要求', '4K 交付', '常见问题']}
    (BASE / 'source/validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def run():
    prepare()
    main_images()
    main34_images()
    detail_images()
    previews()
    gallery()
    (BASE / 'source/manifest.json').write_text(json.dumps(art.MANIFEST, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(validate(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
