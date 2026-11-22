"""Export photo-led wedding artwork without showing internal production details."""

from __future__ import annotations

import html
import json
import math
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

import drawing as art


BASE = Path(__file__).resolve().parents[1]
PREVIOUS = BASE.with_name('2026-11-08-v1')
STYLES = [
    ('french', '法式复古', '窗光与旧时光'),
    ('bridal', '主纱系列', '纯粹的仪式感'),
    ('forest', '森系胶片', '走进自然里'),
    ('city', '街拍故事', '一起走过的街'),
    ('sea', '海岸海岛', '海风与白纱'),
    ('celebration', '喜嫁新中式', '属于你们的红'),
    ('lawn', '森系草坪', '清新的户外心动'),
    ('flower', '花房', '把温柔藏进花里'),
]
PHOTO_AREAS = {}


def prepare():
    for folder in ['assets', 'fonts', 'masters', 'upload/main', 'upload/detail', 'preview', 'source']:
        (BASE / folder).mkdir(parents=True, exist_ok=True)
    for key, _, _ in STYLES:
        target = BASE / 'assets' / f'{key}.jpg'
        if not target.exists():
            with Image.open(PREVIOUS / 'assets' / f'{key}.jpg') as image:
                image.convert('RGB').save(target, quality=97, subsampling=0)
        art.ASSETS[key] = target
    for name in ['NotoSansSC.ttf', 'NotoSerifSC.ttf', 'OFL-NotoSansSC.txt', 'OFL-NotoSerifSC.txt']:
        target = BASE / 'fonts' / name
        if not target.exists():
            shutil.copy2(PREVIOUS / 'fonts' / name, target)


def label(c):
    # Keep the content label readable without adding sales or process copy.
    c.text(1534, 1553, 'AI 生成风格示例', 24, art.MUTED, align='right')


def main_footer(c, title, subtitle=None):
    c.rect(0, 1400, 1600, 200, art.CREAM)
    c.text(65, 1461, title, 70, family='serif', weight=550, max_width=1200)
    if subtitle:
        c.text(1534, 1492, subtitle, 34, art.MUTED, align='right')
    label(c)


def record(c, kind, number, slug, title, areas):
    c.save(kind, number, slug, title)
    key = art.MANIFEST[-1]['file']
    art.MANIFEST[-1]['photo_fraction'] = sum(width * height for _, _, width, height in areas) / (c.width * c.height)
    PHOTO_AREAS[key] = areas


def main_images():
    # Full-width images deliberately use a torso/three-quarter composition.
    c = art.Canvas(1600, 1600)
    c.photo('french', 0, 0, 1600, 1400, position=(.5, 0))
    main_footer(c, 'AI 婚纱照', '法式复古')
    record(c, 'main', 1, 'french_hero', '法式复古主图', [(0, 0, 1600, 1400)])

    c = art.Canvas(1600, 1600)
    c.photo('sea', 0, 0, 1600, 1400, position=(.5, 0))
    main_footer(c, '海岸海岛', '海风与白纱')
    record(c, 'main', 2, 'seaside', '海岸海岛主图', [(0, 0, 1600, 1400)])

    c = art.Canvas(1600, 1600)
    c.photo('forest', 0, 0, 792, 1400, position=(.5, 0))
    c.photo('lawn', 808, 0, 792, 1400, position=(.5, 0))
    main_footer(c, '森系婚纱照', '森系胶片 / 森系草坪')
    record(c, 'main', 3, 'nature', '森系胶片与草坪主图', [(0, 0, 792, 1400), (808, 0, 792, 1400)])

    c = art.Canvas(1600, 1600)
    c.photo('celebration', 0, 0, 1600, 1400, position=(.5, 0))
    main_footer(c, '喜嫁新中式', '属于你们的红')
    record(c, 'main', 4, 'celebration', '喜嫁新中式主图', [(0, 0, 1600, 1400)])

    c = art.Canvas(1600, 1600)
    c.photo('city', 0, 0, 792, 1400, position=(.5, 0))
    c.photo('bridal', 808, 0, 792, 692, position=(.5, 0))
    c.photo('flower', 808, 708, 792, 692, position=(.5, 0))
    main_footer(c, '多种风格，随心选', '街拍 / 主纱 / 花房')
    record(c, 'main', 5, 'collection', '街拍主纱花房主图', [(0, 0, 792, 1400), (808, 0, 792, 692), (808, 708, 792, 692)])


def detail_images():
    for i, (key, name, tagline) in enumerate(STYLES, 1):
        c = art.Canvas(1500, 2200)
        c.photo(key, 0, 0, 1500, 2000, position=(.5, 0))
        c.text(62, 2048, name, 73, family='serif', weight=550)
        c.text(1438, 2071, tagline, 34, art.MUTED, align='right')
        if i == 8:
            c.text(62, 2153, '场景、服饰可选 · 详情咨询客服', 29, art.MUTED)
        c.text(1438, 2153, 'AI 生成风格示例', 26, art.MUTED, align='right')
        record(c, 'detail', i, key, name, [(0, 0, 1500, 2000)])


def previews():
    for kind, columns, tw, title in [
        ('main', 5, 320, '主图 · 以作品为主'),
        ('detail', 4, 375, '详情图 · 八种风格'),
    ]:
        entries = [e for e in art.MANIFEST if e['kind'] == kind]
        th = tw if kind == 'main' else round(tw * 22 / 15)
        rows = math.ceil(len(entries) / columns)
        board = Image.new('RGB', (tw * columns, 80 + rows * (th + 40)), '#E6DFD6')
        d = ImageDraw.Draw(board)
        d.text((18, 22), title, font=art.font(29, weight=500), fill=art.INK, anchor='lt')
        for i, entry in enumerate(entries):
            x, y = i % columns * tw, 80 + i // columns * (th + 40)
            thumb = Image.open(BASE / entry['file']).resize((tw - 12, th - 12), Image.Resampling.LANCZOS)
            board.paste(thumb, (x + 6, y))
            d.text((x + 10, y + th + 1), entry['title'], font=art.font(18), fill=art.INK, anchor='lt')
        board.save(BASE / 'preview' / f'{kind}_overview.jpg', quality=95, subsampling=0)
    long_image = Image.new('RGB', (750, 8800), art.CREAM)
    for i, entry in enumerate(e for e in art.MANIFEST if e['kind'] == 'detail'):
        long_image.paste(Image.open(BASE / entry['file']), (0, 1100 * i))
    long_image.save(BASE / 'preview' / 'detail_long.jpg', quality=94, subsampling=0)
    Image.open(BASE / 'upload/main/01_french_hero.jpg').resize((400, 400), Image.Resampling.LANCZOS).save(
        BASE / 'preview' / 'main_thumbnail_400.jpg', quality=95)


def gallery():
    parts = []
    for kind, title in [('main', '主图'), ('detail', '风格欣赏')]:
        cards = ''.join(f'<figure><a href="{e["file"]}"><img src="{e["file"]}" alt="{html.escape(e["title"])}"></a>'
                        f'<figcaption>{html.escape(e["title"])}</figcaption></figure>'
                        for e in art.MANIFEST if e['kind'] == kind)
        parts.append(f'<section><h2>{title}</h2><div class="grid {kind}">{cards}</div></section>')
    document = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>婚纱风格欣赏</title><style>'
                'body{margin:0;background:#FAF8F5;color:#292725;font:16px/1.7 system-ui,sans-serif}'
                'header,section{max-width:1600px;margin:auto;padding:32px}header{border-bottom:1px solid #DDD4C8}'
                'h1{font-size:36px;font-weight:500}p,figcaption{color:#736A60}'
                '.grid{display:grid;gap:16px}.main{grid-template-columns:repeat(5,1fr)}'
                '.detail{grid-template-columns:repeat(4,1fr)}figure{margin:0}img{display:block;width:100%;height:auto}'
                'figcaption{margin-top:10px}@media(max-width:950px){.main,.detail{grid-template-columns:repeat(2,1fr)}'
                'header,section{padding:18px}}</style><header><h1>喜欢的风格，属于你们的浪漫。</h1>'
                '<p>场景、服饰可选 · 详情咨询客服</p></header>' + ''.join(parts) + '</html>')
    (BASE / 'index.html').write_text(document, encoding='utf-8')


def validate():
    forbidden = ['流程', '参数', '瘦脸', '遮瑕', '提亮', '法令纹', '修脸', '换脸', '模型', 'API', '提示词', '样片', '整组', '参考图', '生成器']
    intersections = []
    for entry in art.MANIFEST:
        copy = '\n'.join(entry['copy'])
        if any(word in copy for word in forbidden):
            raise ValueError(f'Internal process copy in customer image: {entry["file"]}')
        with Image.open(BASE / entry['file']) as image:
            assert image.size == tuple(entry['size']) and image.mode == 'RGB'
        for i, a in enumerate(entry['text_bounds']):
            for b in entry['text_bounds'][i + 1:]:
                ax1, ay1, ax2, ay2 = a['bounds']
                bx1, by1, bx2, by2 = b['bounds']
                if min(ax2, bx2) - max(ax1, bx1) > 1 and min(ay2, by2) - max(ay1, by1) > 1:
                    intersections.append((entry['file'], a['text'], b['text']))
    assert not intersections, intersections
    report = {'images': len(art.MANIFEST), 'main_count': 5, 'detail_count': 8,
              'photo_coverage_main': [round(e['photo_fraction'], 4) for e in art.MANIFEST if e['kind'] == 'main'],
              'photo_coverage_detail': round(2000 / 2200, 4), 'internal_process_copy_matches': 0, 'text_overlaps': 0,
              'max_jpeg_bytes': max(e['bytes'] for e in art.MANIFEST)}
    (BASE / 'source/validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def run():
    prepare()
    main_images()
    detail_images()
    previews()
    gallery()
    (BASE / 'source/manifest.json').write_text(json.dumps(art.MANIFEST, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(validate(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
