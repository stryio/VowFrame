"""Build image-led product artwork with concise customer-facing service copy."""

from __future__ import annotations

import html
import json
import math
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

import drawing as art


BASE = Path(__file__).resolve().parents[1]
PREVIOUS = BASE.with_name('2026-11-08-v3')
STYLES = [
    ('french', '法式复古'), ('bridal', '主纱系列'), ('forest', '森系胶片'), ('city', '街拍故事'),
    ('sea', '海岸海岛'), ('celebration', '喜嫁新中式'), ('lawn', '森系草坪'), ('flower', '花房'),
    ('korean_fresh', '韩系清新'),
]


def prepare():
    for folder in ['assets', 'fonts', 'masters', 'upload/main', 'upload/detail', 'preview', 'source']:
        (BASE / folder).mkdir(parents=True, exist_ok=True)
    for key, _ in STYLES:
        target = BASE / 'assets' / f'{key}.jpg'
        if not target.exists():
            source = BASE / 'source/manual_img' / f'{key}.jpg' if key == 'korean_fresh' else PREVIOUS / 'assets' / f'{key}.jpg'
            shutil.copy2(source, target)
        art.ASSETS[key] = target
    for name in ['NotoSansSC.ttf', 'NotoSerifSC.ttf', 'OFL-NotoSansSC.txt', 'OFL-NotoSerifSC.txt']:
        target = BASE / 'fonts' / name
        if not target.exists():
            shutil.copy2(PREVIOUS / 'fonts' / name, target)


RED = '#A3192F'
GOLD_LIGHT = '#F7DFA4'
GOLD_DEEP = '#D9A954'
PINK = '#FFE1E1'


def record(c, kind, number, slug, title, role):
    c.save(kind, number, slug, title)
    art.MANIFEST[-1]['purpose'] = role


def band(c, headline, line=None):
    """Red bottom band with one big headline, one short line, and the gold AI婚纱照 seal."""
    c.rect(0, 1290, 1600, 310, RED)
    if line:
        c.text(60, 1318, headline, 116, art.WHITE, weight=900, max_width=1040)
        c.text(64, 1485, line, 46, PINK, weight=500, max_width=1040)
    else:
        c.text(60, 1376, headline, 124, art.WHITE, weight=900, max_width=1040)
    c.rect(1140, 1236, 410, 300, GOLD_DEEP, radius=18)
    c.rect(1152, 1248, 386, 276, GOLD_LIGHT, radius=12)
    c.text(1345, 1290, 'AI婚纱照', 84, RED, family='serif', weight=900, align='center')
    c.rect(1176, 1420, 338, 74, RED, radius=8)
    c.text(1345, 1430, '多种风格可选', 42, GOLD_LIGHT, weight=700, align='center')


def selfies(c, cx, cy, r, gap):
    """The couple's own plain photos, the input every style shot was made from."""
    for i, key in enumerate(['selfie_bride', 'selfie_groom']):
        c.round_photo(art.BASE / 'assets' / f'{key}.jpg', cx, cy + i * gap, r)
    c.rect(cx - 86, cy + gap + r - 10, 172, 60, RED, radius=30)
    c.text(cx, cy + gap + r - 2, '原图', 38, art.WHITE, weight=800, align='center')


def main_images():
    art.ASSETS['hero_bridal'] = art.BASE / 'assets' / 'hero_bridal.png'
    for key in ['selfie_bride', 'selfie_groom']:
        art.ASSETS[key] = art.BASE / 'assets' / f'{key}.jpg'

    c = art.Canvas(1600, 1600)
    c.photo('hero_bridal', 0, 0, 1600, 1600, position=(.5, 0))
    selfies(c, 170, 690, 135, 300)
    band(c, '发张自拍就能拍', '不用到店  ·  线上定制')
    record(c, 'main', 1, 'service_hero', '发张自拍就能拍', '首图：用自己的照片定制')

    c = art.Canvas(1600, 1600)
    style_grid(c, 24, 24, 1552, 338, 68, 8, 38)
    c.rect(0, 1290, 1600, 310, RED)
    c.text(800, 1348, '9 种风格随心选', 112, art.WHITE, weight=900, align='center')
    c.text(800, 1500, '告诉客服喜欢的风格即可', 46, PINK, align='center')
    record(c, 'main', 2, 'style_choice', '9种风格随心选', '一张九宫格展示全部风格，名称与详情、客服目录一致')

    c = art.Canvas(1600, 1600, '#F4EEE8')
    c.photo('city', 560, 0, 1040, 1290, position=(.5, .05))
    for i, key in enumerate(['selfie_bride', 'selfie_groom']):
        c.photo(key, 50, 60 + i * 600, 450, 560, position=(.5, .3))
    c.rect(150, 1170, 250, 70, RED, radius=35)
    c.text(275, 1179, '你的原图', 40, art.WHITE, weight=800, align='center')
    band(c, '真实像本人', '保留你的五官，告别一眼假')
    record(c, 'main', 3, 'online_service', '真实像本人', '原图与成片对比')

    c = art.Canvas(1600, 1600)
    c.photo('celebration', 0, 0, 1600, 1290, position=(.5, .05))
    band(c, '不像免费重做')
    record(c, 'main', 4, 'guarantee', '不像免费重做', '修改保障')

    c = art.Canvas(1600, 1600)
    c.photo('lawn', 0, 0, 796, 1290, position=(.5, .05))
    c.photo('flower', 804, 0, 796, 1290, position=(.5, .05))
    band(c, '可以放在婚礼上', '婚礼展示  ·  纪念日留念')
    record(c, 'main', 5, 'personal_choice', '可以放在婚礼上', '用途：婚礼展示和纪念')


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


def style_page():
    c = art.Canvas(1500, 2200)
    header(c, '9 种风格，一张选好', '告诉客服喜欢的风格名称即可，每张照片都可以选不同风格。')
    style_grid(c, 64, 350, 1372, 470, 80, 24, 38)
    c.text(750, 2072, '婚纱款式、发型有偏好，可以告诉客服。', 32, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 2, 'style_menu', '9 种风格，一张选好', '一张九宫格展示全部风格，直接按风格名称选择')
    art.MANIFEST[-1]['section'] = 'styles'
    art.MANIFEST[-1]['style_names'] = [name for _, name in STYLES]


def detail_images():
    c = art.Canvas(1500, 2200)
    c.photo('city', 0, 0, 1500, 1510, position=(.5, 0))
    c.text(64, 1571, '用你们的照片\n定制一套婚纱合照', 84, family='serif', weight=550, line_height=1.32)
    c.text(67, 1822, '把喜欢的婚纱风格，变成属于你们的纪念。', 35, art.MUTED)
    for x, title, body in [(66, '线上定制', '无需到店'), (550, '多种风格', '选择喜欢的氛围'), (1035, '电子照片', '保存你们的浪漫')]:
        c.text(x, 1963, title, 38, weight=500)
        c.text(x, 2034, body, 29, art.MUTED)
    footer(c)
    record(c, 'detail', 1, 'what_you_buy', '这是一项怎样的服务', '讲清楚买的是以本人照片定制的婚纱风格电子合照')

    style_page()

    c = art.Canvas(1500, 2200)
    header(c, '照片里的你们\n也该有自己的喜好', '场景、服饰可选，喜欢的搭配先和客服聊聊。')
    c.photo('french', 64, 508, 672, 1268, position=(.5, 0))
    c.photo('flower', 764, 508, 672, 1268, position=(.5, 0))
    c.text(67, 1842, '喜欢复古的优雅，也可以喜欢花间的清新。', 40, family='serif', weight=500)
    c.text(67, 1940, '把喜欢的图发给客服，一起确定适合你们的搭配。', 34, art.MUTED)
    footer(c)
    record(c, 'detail', 4, 'choose_your_favourite', '场景服饰简短说明', '说明选择自由，不展开内部选项和操作方法')

    c = art.Canvas(1500, 2200)
    header(c, '让值得纪念的日子\n多一张你们的合照', '不必等到某个大日子，想留念的时候就可以。')
    for i, (key, name) in enumerate([('celebration', '领证纪念'), ('sea', '情侣纪念'), ('bridal', '婚纱留念')]):
        x = 64 + i * 468
        c.photo(key, x, 510, 436, 1240, position=(.5, 0))
        c.text(x + 218, 1798, name, 37, family='serif', weight=550, align='center')
    c.text(750, 1967, '纪念的是你们，风格可以慢慢选。', 37, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 5, 'occasions', '适合哪些纪念场合', '讲清服务用途，而不是重复风格名称')

    c = art.Canvas(1500, 2200)
    header(c, '想定制一套？\n先和客服聊聊', '把需求说清楚，下单更安心。')
    c.photo('lawn', 730, 510, 706, 1370, position=(.5, 0))
    for i, (title, body) in enumerate([
        ('聊喜欢的风格', '把心动的图和想法发给客服。'),
        ('确认套餐内容', '确认交付张数、价格与交期。'),
        ('提供两人的照片', '按客服要求发送清晰照片。'),
    ]):
        y = 641 + i * 356
        c.text(64, y, f'0{i+1}', 31, art.GOLD)
        c.text(64, y + 66, title, 44, family='serif', weight=550)
        c.text(64, y + 156, body, 30, art.MUTED, max_width=625)
        if i < 2:
            c.line(64, y + 260, 658, y + 260)
    c.text(750, 1970, '具体服务内容，以商品说明与客服确认为准。', 32, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 6, 'how_to_order', '买家怎么下单', '仅说明买家需要做什么，不涉及后台制作步骤')

    # Recent close-ups stay as examples; other accepted photo types are text-only options.
    c = art.Canvas(1500, 2200)
    header(c, '每人提供近期近照', '也可以发近期证件照或结婚证上的合影。')
    for key, suffix in [('selfie_bride', '.jpg'), ('selfie_groom', '.jpg')]:
        art.ASSETS[key] = art.BASE / 'assets' / (key + suffix)
    for i, (key, name) in enumerate([('selfie_bride', '新娘 · 近照'), ('selfie_groom', '新郎 · 近照')]):
        x = 64 + i * 700
        c.photo(key, x, 480, 672, 640, position=(.5, 0 if key == 'selfie_bride' else .2))
        caption_strip(c, x, 1120, 672, name)
    c.text(64, 1290, '也可以发', 48, family='serif', weight=550)
    for i, text in enumerate(['近期证件照', '结婚证上的合影']):
        y = 1380 + i * 100
        c.circle(78, y + 22, 9, art.GOLD)
        c.text(108, y, text, 36)
    c.text(64, 1620, '照片要求', 44, family='serif', weight=550)
    for i, text in enumerate(['照片清晰，光线充足', '照片不要美颜', '不戴墨镜，头发不要遮住脸']):
        y = 1695 + i * 72
        c.circle(78, y + 20, 9, art.GOLD)
        c.text(108, y, text, 34)
    c.text(750, 1995, '聊天发送时请勾选「原图」。', 30, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 7, 'photo_upload', '近期近照与照片要求', '每人提供近期近照，也可以发送近期证件照或结婚证上的合影；照片不要美颜')

    c = art.Canvas(1500, 2200)
    header(c, '收到的是\n属于你们的电子照片', '一套喜欢的婚纱风格，留住两个人的纪念。')
    c.photo('city', 64, 514, 672, 1277, position=(.5, 0))
    c.photo('french', 764, 514, 672, 1277, position=(.5, 0))
    c.text(750, 1854, '电子交付 · 保存留念', 44, family='serif', weight=550, align='center')
    c.text(750, 1964, '交付张数与图片规格，按所选套餐约定。', 33, art.MUTED, align='center')
    footer(c)
    record(c, 'detail', 8, 'what_you_receive', '买家会收到什么', '交代电子照片交付，不虚构数量和清晰度承诺')

    c = art.Canvas(1500, 2200)
    header(c, '下单前\n你可能还想问', '先把关心的事聊清楚，再开始你们的定制。')
    c.photo('celebration', 64, 512, 600, 1260, position=(.5, 0))
    for i, (question, answer) in enumerate([
        ('需要到店拍摄吗？', '线上沟通即可，无需到店。'),
        ('能选喜欢的风格吗？', '可以，把喜欢的图发给客服。'),
        ('多少钱，多久能收到？', '按所选套餐与确认的排期。'),
        ('调整怎么约定？', '下单前确认可调整内容和次数。'),
    ]):
        y = 568 + i * 283
        c.text(726, y, question, 39, weight=500, max_width=710)
        c.text(726, y + 85, answer, 30, art.MUTED, max_width=710)
        if i < 3:
            c.line(726, y + 195, 1436, y + 195)
    c.rect(64, 1870, 1372, 165, art.FOREST)
    c.text(750, 1918, '把喜欢的图发给客服，聊聊你们的定制。', 39, art.WHITE, align='center', weight=500)
    footer(c)
    record(c, 'detail', 9, 'questions', '下单前常见问题', '回答买家的常见顾虑，不承诺未确定的套餐规则')


def previews():
    for kind, columns, tw, title in [('main', 5, 320, '主图 · 竞品风格大字'), ('detail', 4, 375, '详情图 · 看效果，也看懂服务')]:
        entries = [e for e in art.MANIFEST if e['kind'] == kind]
        th = tw if kind == 'main' else round(tw * 22 / 15)
        rows = math.ceil(len(entries) / columns)
        board = Image.new('RGB', (tw * columns, 80 + rows * (th + 42)), '#E6DFD6')
        d = ImageDraw.Draw(board)
        d.text((18, 21), title, font=art.font(29, weight=500), fill=art.INK, anchor='lt')
        for i, entry in enumerate(entries):
            x, y = i % columns * tw, 80 + i // columns * (th + 42)
            im = Image.open(BASE / entry['file'])
            im.thumbnail((tw - 12, th - 12), Image.Resampling.LANCZOS)
            board.paste(im, (x + (tw-im.width)//2, y))
            d.text((x + 10, y + th), entry['title'], font=art.font(17), fill=art.INK, anchor='lt')
        board.save(BASE / 'preview' / f'{kind}_overview.jpg', quality=95, subsampling=0)
    details = [e for e in art.MANIFEST if e['kind'] == 'detail']
    long_image = Image.new('RGB', (750, 1100 * len(details)), art.CREAM)
    for i, entry in enumerate(details):
        long_image.paste(Image.open(BASE / entry['file']), (0, 1100 * i))
    long_image.save(BASE / 'preview/detail_long.jpg', quality=94, subsampling=0)
    Image.open(BASE / 'upload/main/01_service_hero.jpg').resize((400,400), Image.Resampling.LANCZOS).save(BASE / 'preview/main_thumbnail_400.jpg', quality=95)
    styles = [e for e in art.MANIFEST if e.get('section') == 'styles']
    shutil.copy2(BASE / styles[0]['file'], BASE / 'preview/styles_overview.jpg')


def gallery():
    sections=[]
    for kind, title in [('main','商品主图'),('detail','商品详情')]:
        figures=''.join(f'<figure><a href="{e["file"]}"><img src="{e["file"]}" alt="{html.escape(e["title"])}"></a>'
                        f'<figcaption>{html.escape(e["title"])}</figcaption></figure>' for e in art.MANIFEST if e['kind']==kind)
        sections.append(f'<section><h2>{title}</h2><div class="grid {kind}">{figures}</div></section>')
    page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
          '<title>AI婚纱照定制</title><style>body{margin:0;background:#FAF8F5;color:#292725;font:16px/1.7 system-ui,sans-serif}'
          'header,section{max-width:1600px;margin:auto;padding:30px}header{border-bottom:1px solid #DDD4C8}'
          'h1{font-size:36px;font-weight:500}.grid{display:grid;gap:16px}.main{grid-template-columns:repeat(5,1fr)}'
          '.detail{grid-template-columns:repeat(4,1fr)}figure{margin:0}img{display:block;width:100%}'
          'figcaption,p{color:#736A60}figcaption{margin-top:10px}@media(max-width:950px){.main,.detail{grid-template-columns:repeat(2,1fr)}}'
          '</style><header><h1>用你们的照片，定制一套婚纱合照。</h1><p>多种风格 · 线上定制 · 电子照片交付</p></header>'
          + ''.join(sections) + '</html>')
    (BASE/'index.html').write_text(page,encoding='utf-8')


def validate():
    forbidden=['瘦脸','遮瑕','提亮','法令纹','修脸','换脸','参数','模型','API','提示词','参考图','生成器','定妆','分镜']
    overlaps=[]
    for e in art.MANIFEST:
        text='\n'.join(e['copy'])
        assert not any(word in text for word in forbidden),e['file']
        with Image.open(BASE/e['file']) as im:
            assert im.size==((800,800) if e['kind']=='main' else (750,1100))
        for i,a in enumerate(e['text_bounds']):
            for b in e['text_bounds'][i+1:]:
                ax1,ay1,ax2,ay2=a['bounds'];bx1,by1,bx2,by2=b['bounds']
                if min(ax2,bx2)-max(ax1,bx1)>1 and min(ay2,by2)-max(ay1,by1)>1:
                    overlaps.append([e['file'],a['text'],b['text']])
    assert not overlaps,overlaps
    style_entries = [e for e in art.MANIFEST if e.get('section') == 'styles']
    assert len(style_entries) == 1
    assert len(style_entries[0]['style_names']) == 9
    assert [name for e in style_entries for name in e['style_names']] == [name for _,name in STYLES]
    report={'images':len(art.MANIFEST),'main_count':5,'detail_count':8,'internal_technical_copy_matches':0,
            'style_page_count':1,'styles_per_page':[9],
            'text_overlaps':0,'service_content':['服务介绍','九种风格','场景服饰一句说明','纪念用途','买家下单方式','近期近照与照片要求','电子交付','常见问题']}
    (BASE/'source/validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report


def run():
    prepare();main_images();detail_images();previews();gallery()
    for slug in ('02_styles_classic', '03_styles_romantic'):
        for path in (BASE / 'upload/detail' / f'{slug}.jpg', BASE / 'masters' / f'detail_{slug}.png',
                     BASE / 'source' / f'detail_{slug}.svg'):
            path.unlink(missing_ok=True)
    (BASE/'source/manifest.json').write_text(json.dumps(art.MANIFEST,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(validate(),ensure_ascii=False,indent=2))


if __name__=='__main__':
    run()
