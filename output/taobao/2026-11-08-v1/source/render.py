"""Compose Taobao artwork from existing catalogue assets; never call a model API."""

from __future__ import annotations

import html
import json
import math
import shutil
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[2]
CREAM = '#FAF8F5'
INK = '#292725'
MUTED = '#736A60'
GOLD = '#A38663'
LINE = '#DDD4C8'
PALE = '#EEE7DC'
FOREST = '#324039'
WHITE = '#FFFFFF'

STYLE_DATA = [
    ('french', '法式复古', '窗光与旧时光', 'data/examples_raw/styles/french_couture.jpg'),
    ('bridal', '主纱系列', '纯粹的仪式感', 'data/examples_raw/styles/minimal_bridal.jpg'),
    ('forest', '森系胶片', '走进自然里', 'data/examples_raw/styles/forest_film.jpg'),
    ('city', '街拍故事', '一起走过的街', 'data/examples_raw/styles/city_story.jpg'),
    ('sea', '海岸海岛', '海风与白纱', 'data/style-review/seaside-example/seaside_sunset.jpg'),
    ('celebration', '喜嫁新中式', '属于你们的红', 'data/style-review/xijia-example/chinese_celebration_b.jpg'),
    ('lawn', '森系草坪', '清新的户外心动', 'data/style-review/lawn-example/garden_lawn.jpg'),
    ('flower', '花房', '把温柔藏进花里', 'data/style-review/flowerhouse-example/flower_house.jpg'),
]
SCENE_DATA = [
    ('piano', '钢琴角', '复古陈设 · 温润窗光', 'backend/app/room_images/french_couture/piano_corner/1_piano.jpg'),
    ('green', '绿植老墙', '深绿层次 · 静谧氛围', 'backend/app/room_images/french_couture/green_wall/1_greenery.jpg'),
    ('door', '木门窗厅', '雕花木门 · 明亮日光', 'backend/app/room_images/french_couture/wood_door/1_hall.jpg'),
    ('window', '高窗纱帘', '薄纱与光 · 自然柔和', 'data/style-review/french-scenes/v7-reference-4k/01_tall_window.png'),
]
EXTRA_DATA = [
    ('french_pose', '另一种互动构图', 'data/style-review/v720/sets/french_couture/02.jpg'),
    ('outfit_lace', '一字肩蕾丝鱼尾长纱', 'backend/app/outfit_images/french_lace_offshoulder.jpg'),
    ('outfit_satin', '薄纱长袖缎面鱼尾', 'backend/app/outfit_images/french_illusion_satin.jpg'),
    ('outfit_hat', '挂脖褶皱蓬裙礼帽', 'backend/app/outfit_images/french_hat_ballgown.jpg'),
]
ASSETS: dict[str, Path] = {}
MANIFEST: list[dict] = []


def prepare_assets():
    provenance = []
    for key, name, *rest in STYLE_DATA + SCENE_DATA + EXTRA_DATA:
        relative = rest[-1]
        bundled = BASE / 'assets' / f'{key}.jpg'
        source = ROOT / relative
        if not source.is_file() and bundled.is_file():
            source = bundled
        if not source.is_file():
            raise FileNotFoundError(source)
        with Image.open(source) as original:
            picture = ImageOps.exif_transpose(original).convert('RGB')
            size = picture.size
            target = BASE / 'assets' / f'{key}.jpg'
            # Strip source metadata and avoid adding customer-photo inputs.
            picture.save(target, quality=96, subsampling=0)
        ASSETS[key] = target
        provenance.append({'key': key, 'name': name, 'source': relative,
                           'asset': str(target.relative_to(BASE)), 'source_size': size})
    (BASE / 'source' / 'assets.json').write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2), encoding='utf-8')


@lru_cache(maxsize=180)
def font(size: int, family: str = 'sans', weight: int = 400):
    path = BASE / 'fonts' / ('NotoSerifSC.ttf' if family == 'serif' else 'NotoSansSC.ttf')
    loaded = ImageFont.truetype(str(path), size)
    loaded.set_variation_by_axes([weight])
    return loaded


class Canvas:
    def __init__(self, width, height, background=CREAM):
        self.width, self.height = width, height
        self.image = Image.new('RGB', (width, height), background)
        self.draw = ImageDraw.Draw(self.image)
        self.svg = [f'<rect width="{width}" height="{height}" fill="{background}"/>']
        self.texts = []
        self.boxes = []

    def rect(self, x, y, width, height, fill, radius=0, stroke=None):
        box = (x, y, x + width, y + height)
        if radius:
            self.draw.rounded_rectangle(box, radius=radius, fill=fill, outline=stroke, width=2)
        else:
            self.draw.rectangle(box, fill=fill, outline=stroke, width=2)
        self.svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
                        f'rx="{radius}" fill="{fill}" stroke="{stroke or "none"}" stroke-width="2"/>')

    def line(self, x1, y1, x2, y2, fill=LINE, width=2):
        self.draw.line((x1, y1, x2, y2), fill=fill, width=width)
        self.svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                        f'stroke="{fill}" stroke-width="{width}"/>')

    def text(self, x, y, value, size=36, fill=INK, family='sans', weight=400,
             align='left', line_height=1.4, max_width=None):
        for index, row in enumerate(value.split('\n')):
            face = font(size, family, weight)
            width = self.draw.textlength(row, font=face)
            if max_width is not None and width > max_width + 1:
                raise ValueError(f'Text too wide: {row}: {width} > {max_width}')
            left = x - width / 2 if align == 'center' else x - width if align == 'right' else x
            top = y + index * size * line_height
            if row:
                bounds = self.draw.textbbox((left, top), row, font=face, anchor='lt')
                if bounds[0] < -1 or bounds[1] < -1 or bounds[2] > self.width + 1 or bounds[3] > self.height + 1:
                    raise ValueError(f'Text outside canvas: {row}, {bounds}')
                self.draw.text((left, top), row, font=face, fill=fill, anchor='lt')
                self.boxes.append({'text': row, 'bounds': bounds})
            self.svg.append(f'<text x="{left:.2f}" y="{top + size * .88:.2f}" '
                            f'font-family="Noto {"Serif" if family == "serif" else "Sans"} SC" '
                            f'font-size="{size}" font-weight="{weight}" fill="{fill}">{html.escape(row)}</text>')
        self.texts.append(value)

    def photo(self, key, x, y, width, height, position=(.5, .5), crop=None, contain=False):
        picture = Image.open(ASSETS[key]).convert('RGB')
        if crop:
            picture = picture.crop(tuple(int(a * b) for a, b in zip(crop, picture.size * 2)))
        if contain:
            fitted = ImageOps.contain(picture, (int(width), int(height)), method=Image.Resampling.LANCZOS)
            picture = Image.new('RGB', (int(width), int(height)), WHITE)
            picture.paste(fitted, ((int(width) - fitted.width) // 2, (int(height) - fitted.height) // 2))
        else:
            picture = ImageOps.fit(picture, (int(width), int(height)), method=Image.Resampling.LANCZOS, centering=position)
        self.image.paste(picture, (int(x), int(y)))
        # Each used crop is saved for a portable, editable SVG composition.
        asset_name = f'{key}-{x}-{y}-{width}-{height}' + ('-crop' if crop else '') + ('-contain' if contain else '')
        cropped = BASE / 'assets' / (asset_name + '.jpg')
        if not cropped.exists():
            picture.save(cropped, quality=95, subsampling=0)
        self.svg.append(f'<image href="../assets/{cropped.name}" x="{x}" y="{y}" width="{width}" height="{height}"/>')

    def shade(self, x, y, width, height, start=0, end=180):
        overlay = Image.new('RGBA', (width, height))
        od = ImageDraw.Draw(overlay)
        for row in range(height):
            alpha = int(start + (end - start) * row / max(1, height - 1))
            od.line((0, row, width, row), fill=(25, 23, 21, alpha))
        self.image.paste(overlay, (x, y), overlay)
        gid = f'gradient{len(self.svg)}'
        self.svg.append(f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
                        f'<stop offset="0%" stop-color="#191715" stop-opacity="{start/255}"/>'
                        f'<stop offset="100%" stop-color="#191715" stop-opacity="{end/255}"/>'
                        f'</linearGradient></defs><rect x="{x}" y="{y}" width="{width}" height="{height}" fill="url(#{gid})"/>')

    def pill(self, x, y, value, width, dark=False, size=29):
        self.rect(x, y, width, 66, INK if dark else PALE, radius=33)
        self.text(x + width / 2, y + 17, value, size, WHITE if dark else INK, align='center', max_width=width - 26)

    def footer(self, page, category='AI 婚纱照定制', note='AI 生成风格示例 · 实际效果以确认样片为准'):
        y = self.height - 104
        self.line(68, y, self.width - 68, y)
        self.text(68, y + 31, note, 25, MUTED)
        self.text(self.width - 68, y + 31, f'{category}  /  {page:02}', 24, MUTED, align='right')

    def section(self, number, tag, title, subtitle=None):
        self.text(72, 76, f'{number:02}  /  {tag}', 29, GOLD, weight=500)
        self.text(68, 157, title, 82, family='serif', weight=550, line_height=1.32)
        if subtitle:
            title_rows = title.count('\n') + 1
            self.text(72, 157 + title_rows * 108 + 36, subtitle, 33, MUTED, line_height=1.5)

    def save(self, kind, number, slug, title):
        name = f'{number:02}_{slug}'
        self.image.save(BASE / 'masters' / f'{kind}_{name}.png', optimize=True)
        export = self.image.resize((800, 800) if kind == 'main' else (750, 1000), Image.Resampling.LANCZOS)
        target = BASE / 'upload' / kind / f'{name}.jpg'
        export.save(target, quality=94, subsampling=0, optimize=True)
        svg_header = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
                      f'viewBox="0 0 {self.width} {self.height}"><style>'
                      '@font-face{font-family:"Noto Sans SC";src:url("../fonts/NotoSansSC.ttf");font-weight:100 900;}'
                      '@font-face{font-family:"Noto Serif SC";src:url("../fonts/NotoSerifSC.ttf");font-weight:200 900;}'
                      '</style>')
        (BASE / 'source' / f'{kind}_{name}.svg').write_text(svg_header + ''.join(self.svg) + '</svg>', encoding='utf-8')
        MANIFEST.append({'kind': kind, 'number': number, 'title': title, 'file': str(target.relative_to(BASE)),
                         'master': f'masters/{kind}_{name}.png', 'editable': f'source/{kind}_{name}.svg',
                         'size': export.size, 'master_size': self.image.size, 'bytes': target.stat().st_size,
                         'copy': self.texts, 'text_bounds': self.boxes})


def main_images():
    c = Canvas(1600, 1600)
    c.photo('french', 618, 48, 934, 1410)
    c.text(72, 100, 'AI 婚纱照定制', 39, weight=600)
    c.line(74, 186, 244, 186, GOLD, 3)
    c.text(68, 300, '把你们，\n放进浪漫里', 87, family='serif', weight=550, line_height=1.46, max_width=530)
    c.text(73, 641, '一套属于你们的\n风格婚纱照', 40, MUTED, line_height=1.7)
    for y, value in [(879, '多种风格可选'), (974, '场景服饰搭配'), (1069, '先看样片再制作')]:
        c.line(76, y + 16, 104, y + 16, GOLD, 3)
        c.text(126, y, value, 34)
    c.pill(72, 1278, '联系客服 · 先看选款', 438, dark=True, size=32)
    c.footer(1, note='AI 生成风格示例 · 非线下实拍')
    c.save('main', 1, 'hero', 'AI婚纱照定制首图')

    c = Canvas(1600, 1600)
    c.text(74, 67, 'STYLE COLLECTION  /  风格选择', 27, GOLD)
    c.text(68, 146, '8 种风格，选你喜欢', 88, family='serif', weight=550)
    c.text(74, 283, '复古、主纱、森系、街拍、海岸、喜嫁、草坪、花房', 32, MUTED)
    for i, (key, name, _, _) in enumerate(STYLE_DATA):
        x, y = 72 + i % 4 * 371, 392 + i // 4 * 516
        c.photo(key, x, y, 343, 423, position=(.5, .33))
        c.text(x + 171, y + 447, name, 33, align='center', weight=500)
    c.footer(2)
    c.save('main', 2, 'styles', '八种风格总览')

    c = Canvas(1600, 1600)
    c.text(74, 67, 'SCENE SELECTION  /  场景选择', 27, GOLD)
    c.text(68, 146, '同一种风格，也能选场景', 80, family='serif', weight=550)
    c.text(74, 280, '以法式复古为例 · 先选氛围，再定搭配', 35, MUTED)
    for i, (key, name, _, _) in enumerate(SCENE_DATA):
        x, y = 72 + i % 2 * 742, 391 + i // 2 * 454
        c.photo(key, x, y, 714, 334)
        c.text(x, y + 358, name, 37, weight=500)
        c.text(x + 712, y + 365, f'{i+1:02}', 29, GOLD, align='right')
    c.rect(72, 1321, 1456, 108, FOREST)
    c.text(800, 1356, '钢琴角  /  绿植老墙  /  木门窗厅  /  高窗纱帘', 35, WHITE, align='center')
    c.footer(3, note='AI 生成场景示意 · 场景按所属风格选择')
    c.save('main', 3, 'scenes', '法式复古四种场景')

    c = Canvas(1600, 1600)
    c.text(74, 67, 'YOUR PREFERENCE  /  妆发与修饰', 27, GOLD)
    c.text(68, 146, '妆发与修饰，听你的', 88, family='serif', weight=550)
    c.text(74, 280, '喜欢清透自然，还是精致一点？先告诉客服。', 34, MUTED)
    c.photo('city', 72, 405, 678, 993)
    c.text(826, 438, '两人的偏好\n分别沟通', 58, family='serif', weight=550, line_height=1.45)
    for i, (name, description) in enumerate([
        ('妆容与发型', '让整体造型更合心意'),
        ('瘦脸与轮廓', '说明偏好，样片确认程度'),
        ('肤色与遮瑕', '自然提亮，保留人物特点'),
    ]):
        y = 702 + i * 201
        c.line(828, y - 26, 1515, y - 26)
        c.text(828, y, name, 43, weight=500)
        c.text(828, y + 78, description, 31, MUTED)
    c.text(828, 1320, '调整以样片效果沟通为准', 29, MUTED)
    c.footer(4)
    c.save('main', 4, 'retouch', '妆发与精细修饰')

    c = Canvas(1600, 1600)
    c.text(74, 67, 'SAMPLE FIRST  /  先确认再制作', 27, GOLD)
    c.text(68, 146, '先看样片，再制作整组', 87, family='serif', weight=550)
    c.text(74, 280, '人物、妆发、服饰、场景，先把方向确认好。', 34, MUTED)
    c.photo('french', 72, 405, 686, 900)
    c.photo('french_pose', 842, 405, 686, 900)
    c.rect(72, 1204, 686, 101, CREAM)
    c.rect(842, 1204, 686, 101, CREAM)
    c.text(101, 1238, '01  确认样片方向', 35, weight=500)
    c.text(871, 1238, '02  延展姿势与构图', 35, weight=500)
    c.text(800, 1393, '你先选喜欢的，我们再一起把细节定下来。', 35, MUTED, align='center')
    c.footer(5, note='AI 生成风格示例 · 套餐内容请先咨询客服')
    c.save('main', 5, 'sample_first', '样片确认与制作流程')


def detail_images():
    c = Canvas(1500, 2000)
    c.photo('city', 0, 0, 1500, 1640, position=(.5, .35))
    c.shade(0, 1000, 1500, 640, 0, 205)
    c.rect(72, 75, 465, 76, CREAM, radius=38)
    c.text(304, 97, 'AI 婚纱照 · 在线定制', 31, align='center', weight=500)
    c.text(74, 1242, '把你们的日常\n写成浪漫的模样', 91, WHITE, family='serif', weight=550, line_height=1.36)
    c.text(78, 1531, '提供两人的照片，选择喜欢的风格与场景。', 34, WHITE)
    c.text(76, 1721, '选风格', 39, weight=500)
    c.text(530, 1721, '定搭配', 39, weight=500)
    c.text(1035, 1721, '看样片', 39, weight=500)
    c.text(76, 1794, '找到心动氛围', 30, MUTED)
    c.text(530, 1794, '场景服饰妆发', 30, MUTED)
    c.text(1035, 1794, '确认后再制作', 30, MUTED)
    c.line(429, 1738, 466, 1738, GOLD, 3)
    c.line(933, 1738, 970, 1738, GOLD, 3)
    c.footer(1, note='AI 生成风格示例 · 非线下实拍')
    c.save('detail', 1, 'intro', '服务介绍与氛围')

    c = Canvas(1500, 2000)
    c.section(2, '选风格', '先选一种，让你心动的风格', '喜欢复古的温润，还是海边的清透？从这里开始。')
    for i, (key, name, description, _) in enumerate(STYLE_DATA):
        x, y = 72 + i % 4 * 346, 462 + i // 4 * 616
        c.photo(key, x, y, 318, 424)
        c.text(x + 159, y + 448, name, 31, align='center', weight=500)
        c.text(x + 159, y + 501, description, 24, MUTED, align='center')
    c.rect(72, 1745, 1356, 103, PALE)
    c.text(750, 1780, '把喜欢的风格名称发给客服，再查看对应场景与服饰。', 31, align='center')
    c.footer(2)
    c.save('detail', 2, 'style_catalogue', '八种风格选款图')

    c = Canvas(1500, 2000)
    c.section(3, '选场景', '同样是法式复古\n也有不同的浪漫', '先选风格，再看属于这个风格的场景。')
    for i, (key, name, description, _) in enumerate(SCENE_DATA):
        x, y = 72 + i % 2 * 694, 584 + i // 2 * 501
        c.photo(key, x, y, 662, 373)
        c.text(x, y + 395, name, 39, weight=500)
        c.text(x, y + 455, description, 27, MUTED)
    c.rect(72, 1665, 1356, 182, FOREST)
    c.text(109, 1703, '选款这样说，更清楚', 33, '#DED2BE', weight=500)
    c.text(109, 1773, '“我想要法式复古，选高窗纱帘，再看看能搭哪些婚纱。”', 32, WHITE)
    c.footer(3, note='AI 生成场景示意 · 不同风格有各自的可选场景')
    c.save('detail', 3, 'french_scenes', '法式四种场景与选款话术')

    c = Canvas(1500, 2000)
    c.section(4, '定服饰', '场景选好了\n再选喜欢的那件婚纱', '法式复古服饰示例 · 在同一风格内挑选搭配')
    for i, (key, title, description) in enumerate([
        ('outfit_lace', '一字肩蕾丝鱼尾', '长袖蕾丝与长头纱，细节温柔。'),
        ('outfit_satin', '薄纱长袖缎面鱼尾', '薄纱与缎面层次，清透而优雅。'),
        ('outfit_hat', '挂脖褶皱蓬裙礼帽', '蓬裙与宽檐礼帽，复古有个性。'),
    ]):
        y = 558 + i * 370
        c.rect(72, y, 1356, 340, WHITE)
        c.photo(key, 89, y + 13, 522, 314, contain=True)
        c.text(662, y + 45, f'0{i+1}', 31, GOLD)
        c.text(662, y + 109, title, 43, family='serif', weight=550)
        c.text(662, y + 202, description, 29, MUTED)
    c.text(750, 1753, '服饰、头纱与配饰按所选款式搭配，制作前一起确认。', 31, MUTED, align='center')
    c.footer(4, note='AI 生成服饰示意 · 不包含实体服装寄送')
    c.save('detail', 4, 'outfits', '法式三套服饰展示')

    c = Canvas(1500, 2000)
    c.section(5, '妆发与修饰', '想自然一点\n还是更精致一点？', '两人的妆发与修饰偏好，可以分别沟通。')
    c.photo('french', 72, 564, 619, 1027, crop=(.42, .02, .99, .82))
    c.text(755, 584, '先说偏好，再看样片', 43, family='serif', weight=550)
    rows = [
        ('妆容与发型', '清透自然，或更精致的妆发风格。'),
        ('瘦脸程度', '希望少修一点，还是适度收整轮廓。'),
        ('肤色提亮与遮瑕', '说明提亮与遮瑕偏好，保留人物特点。'),
        ('下巴轮廓与法令纹', '沟通需要整理的部位与自然程度。'),
    ]
    for i, (name, description) in enumerate(rows):
        y = 723 + i * 204
        c.line(758, y - 26, 1428, y - 26)
        c.text(758, y, name, 37, weight=500)
        c.text(758, y + 74, description, 27, MUTED, max_width=670)
    c.rect(72, 1656, 1356, 187, PALE)
    c.text(109, 1698, '告诉我们你想保留的特点', 35, weight=500)
    c.text(109, 1770, '修饰以样片确认效果为准，不承诺精确瘦脸比例或完全复刻。', 30, MUTED)
    c.footer(5)
    c.save('detail', 5, 'makeup_preferences', '妆发与五项精细修饰沟通')

    c = Canvas(1500, 2000)
    c.section(6, '制作流程', '先把方向定好\n再留下更多好看的瞬间', '选款、样片、整组，分步确认更清楚。')
    c.photo('french', 72, 563, 653, 703, position=(.5, .23))
    c.photo('french_pose', 775, 563, 653, 703, position=(.5, .23))
    c.pill(99, 1175, '先确认样片', 278, dark=True)
    c.pill(802, 1175, '再延展整组', 278, dark=True)
    for i, (title, description) in enumerate([
        ('沟通选款', '确认风格、场景、服饰与妆发。'),
        ('制作样片', '看人物、搭配和整体氛围。'),
        ('确认方向', '按约定沟通需要调整的部分。'),
        ('整组制作', '延展姿势与构图，交付电子照片。'),
    ]):
        x = 72 + i % 2 * 703
        y = 1365 + i // 2 * 212
        c.text(x, y, f'0{i+1}', 34, GOLD)
        c.text(x + 81, y, title, 39, weight=500)
        c.text(x + 81, y + 76, description, 29, MUTED)
    c.footer(6, note='AI 生成风格示例 · 张数、交期及修改范围下单前确认')
    c.save('detail', 6, 'workflow', '样片确认与整组制作流程')

    c = Canvas(1500, 2000)
    c.section(7, '准备照片', '照片清楚一点\n我们更好理解你们的样子', '联系客服后，按要求提供两人的清晰照片。')
    c.photo('lawn', 840, 575, 588, 1037, position=(.5, .25))
    for i, (title, body) in enumerate([
        ('五官清楚', '正面、清晰，面部不要太小。'),
        ('自然光线', '避免强烈逆光、过暗或过曝。'),
        ('减少遮挡', '避免口罩、墨镜或头发遮住五官。'),
        ('保留原貌', '尽量不用厚重滤镜与过度美颜。'),
    ]):
        y = 602 + i * 242
        c.text(75, y, f'0{i+1}', 33, GOLD)
        c.text(160, y - 4, title, 42, weight=500)
        c.text(160, y + 80, body, 31, MUTED)
        c.line(160, y + 163, 773, y + 163)
    c.rect(72, 1674, 1356, 169, FOREST)
    c.text(110, 1710, '不确定照片能不能用？', 36, WHITE, weight=500)
    c.text(110, 1781, '先发给客服查看，再确认选款与制作安排。', 30, '#E1DDD6')
    c.footer(7, note='右侧为 AI 风格示例，不是需要上传的原照示范')
    c.save('detail', 7, 'photo_guide', '原始照片准备指南')

    c = Canvas(1500, 2000)
    c.section(8, '下单前确认', '先聊清楚\n再开始你们的定制', '把喜欢的风格发给客服，一起确认制作需求。')
    c.photo('celebration', 72, 562, 532, 746, position=(.5, .25))
    questions = [
        ('喜欢哪种风格？', '风格名称、场景、服饰、妆发偏好。'),
        ('套餐具体包含什么？', '风格套数、交付张数与图片规格。'),
        ('什么时候可以收到？', '制作排期、样片时间与交付时间。'),
        ('可以怎么调整？', '可调整内容、次数及超出范围的处理。'),
    ]
    for i, (title, body) in enumerate(questions):
        y = 586 + i * 190
        c.text(660, y, title, 39, weight=500)
        c.text(660, y + 74, body, 29, MUTED, max_width=770)
        if i < 3:
            c.line(660, y + 143, 1428, y + 143)
    c.line(72, 1396, 1428, 1396)
    c.text(74, 1441, '服务说明', 36, weight=500)
    c.text(74, 1520, '本服务为 AI 辅助制作的婚纱风格电子照片，非线下实拍。\n'
           '展示图用于风格参考，人物相似度与细节效果以样片确认为准。\n'
           '价格、交期、修改范围及其他约定，以商品说明和双方确认为准。', 30, MUTED, line_height=1.9)
    c.rect(72, 1752, 1356, 91, INK, radius=12)
    c.text(750, 1779, '联系客服  ·  先看选款，再定套餐', 34, WHITE, align='center', weight=500)
    c.footer(8, note='AI 生成风格示例 · 具体服务内容以双方确认为准')
    c.save('detail', 8, 'before_order', '下单咨询与服务说明')


def make_previews():
    for kind, columns, tile_width, title in [
        ('main', 5, 320, '淘宝主图 · 5 张'),
        ('detail', 4, 375, '淘宝详情图 · 8 张'),
    ]:
        entries = [item for item in MANIFEST if item['kind'] == kind]
        tile_height = tile_width if kind == 'main' else int(tile_width * 4 / 3)
        rows = math.ceil(len(entries) / columns)
        board = Image.new('RGB', (columns * tile_width, 92 + rows * (tile_height + 54)), '#E5DED5')
        draw = ImageDraw.Draw(board)
        draw.text((20, 23), title, font=font(30, weight=500), fill=INK, anchor='lt')
        for i, item in enumerate(entries):
            x, y = i % columns * tile_width, 92 + i // columns * (tile_height + 54)
            image = Image.open(BASE / item['file']).resize((tile_width - 12, tile_height - 12), Image.Resampling.LANCZOS)
            board.paste(image, (x + 6, y))
            draw.text((x + 12, y + tile_height + 6), f'{i+1:02} {item["title"]}', font=font(18), fill=INK, anchor='lt')
        board.save(BASE / 'preview' / f'{kind}_overview.jpg', quality=94, subsampling=0)
    details = [item for item in MANIFEST if item['kind'] == 'detail']
    long = Image.new('RGB', (750, 1000 * len(details)), CREAM)
    for i, item in enumerate(details):
        long.paste(Image.open(BASE / item['file']), (0, i * 1000))
    long.save(BASE / 'preview' / 'detail_long.jpg', quality=94, subsampling=0)
    Image.open(BASE / 'upload/main/01_hero.jpg').resize((400, 400), Image.Resampling.LANCZOS).save(
        BASE / 'preview' / 'main_thumbnail_400.jpg', quality=95)


def write_gallery():
    sections = []
    for kind, title in [('main', '5 张主图'), ('detail', '8 张详情图')]:
        figures = []
        for entry in [e for e in MANIFEST if e['kind'] == kind]:
            label = f'{entry["number"]:02} / {entry["title"]}'
            figures.append(f'<figure><a href="{entry["file"]}"><img src="{entry["file"]}" alt="{label}"></a>'
                           f'<figcaption>{label}</figcaption><a href="{entry["editable"]}">可编辑 SVG</a></figure>')
        sections.append(f'<section><h2>{title}</h2><div class="grid {kind}">{"".join(figures)}</div></section>')
    document = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>AI婚纱照｜淘宝商品图片初稿</title><style>'
                'body{margin:0;background:#FAF8F5;color:#292725;font:16px/1.7 system-ui,sans-serif}'
                'header,section{max-width:1600px;margin:auto;padding:36px}h1{font-size:36px}h2{margin-top:18px}'
                'header{border-bottom:1px solid #DDD4C8}p{color:#736A60}.grid{display:grid;gap:20px}'
                '.main{grid-template-columns:repeat(5,1fr)}.detail{grid-template-columns:repeat(4,1fr)}'
                'figure{margin:0}img{display:block;width:100%;height:auto}figcaption{margin-top:12px}'
                'a{color:#736A60}figure>a:last-child{font-size:13px}'
                '@media(max-width:950px){.main,.detail{grid-template-columns:repeat(2,1fr)}header,section{padding:20px}}'
                '</style><header><p>商品视觉初稿 / 2026.11.08</p><h1>AI 婚纱照 · 淘宝主图与详情图</h1>'
                '<p>主图 800 × 800；详情图 750 × 1000。点图可查看原图，高清 PNG 位于 masters 文件夹。</p>'
                '<p>采用项目现有 AI 风格素材。未写入价格、交期、赠品或未确定的售后承诺。上架前请确认店铺服务约定与素材商用权限。</p>'
                '<a href="preview/detail_long.jpg">查看详情长图</a> · <a href="README.md">查看使用说明</a></header>'
                + ''.join(sections) + '</html>')
    (BASE / 'index.html').write_text(document, encoding='utf-8')


def run():
    for directory in ['source', 'assets', 'fonts', 'masters', 'upload/main', 'upload/detail', 'preview']:
        (BASE / directory).mkdir(parents=True, exist_ok=True)
    # Fonts are bundled so the sources remain editable after moving the directory.
    cache = Path('/tmp/vowframe-taobao-materials/fonts')
    for name in ['NotoSansSC.ttf', 'NotoSerifSC.ttf', 'OFL-NotoSansSC.txt', 'OFL-NotoSerifSC.txt']:
        target = BASE / 'fonts' / name
        if not target.exists():
            shutil.copy2(cache / name, target)
    prepare_assets()
    main_images()
    detail_images()
    make_previews()
    write_gallery()
    (BASE / 'source' / 'manifest.json').write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'directory': str(BASE), 'images': len(MANIFEST),
                      'files': [{k: row[k] for k in ['kind', 'number', 'title', 'file', 'size', 'bytes']}
                                for row in MANIFEST]}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
