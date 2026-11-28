"""Local image composition primitives; no network or model calls."""

from __future__ import annotations

import html
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE = Path(__file__).resolve().parents[1]
CREAM='#FAF8F5'
INK='#292725'
MUTED='#736A60'
GOLD='#A38663'
LINE='#DDD4C8'
PALE='#EEE7DC'
FOREST='#324039'
WHITE='#FFFFFF'
ASSETS={}
MANIFEST=[]

@lru_cache(maxsize=180)
def font(size: int, family: str = 'sans', weight: int = 400):
    path = BASE / 'fonts' / ('NotoSerifSC.ttf' if family == 'serif' else 'NotoSansSC.ttf')
    loaded = ImageFont.truetype(str(path), size)
    loaded.set_variation_by_axes([weight])
    return loaded

class Canvas:

    def __init__(self, width, height, background=CREAM):
        self.width, self.height = (width, height)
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
        self.svg.append(f'''<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}" stroke="{stroke or 'none'}" stroke-width="2"/>''')

    def circle(self, cx, cy, r, fill):
        self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
        self.svg.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}"/>')

    def round_photo(self, path, cx, cy, r, border=8, border_fill=WHITE, position=(0.5, 0.3)):
        picture = ImageOps.fit(Image.open(path).convert('RGB'), (2 * r, 2 * r), method=Image.Resampling.LANCZOS, centering=position)
        mask = Image.new('L', (2 * r, 2 * r), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 2 * r - 1, 2 * r - 1), fill=255)
        self.circle(cx, cy, r + border, border_fill)
        self.image.paste(picture, (cx - r, cy - r), mask)
        name = f'{Path(path).stem}-round-{2 * r}.jpg'
        picture.save(BASE / 'assets' / name, quality=95)
        cid = f'clip{len(self.svg)}'
        self.svg.append(f'<clipPath id="{cid}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath><image href="../assets/{name}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" clip-path="url(#{cid})"/>')

    def polygon(self, points, fill):
        self.draw.polygon(points, fill=fill)
        self.svg.append('<polygon points="' + ' '.join(f'{x},{y}' for x, y in points) + f'" fill="{fill}"/>')

    def line(self, x1, y1, x2, y2, fill=LINE, width=2):
        self.draw.line((x1, y1, x2, y2), fill=fill, width=width)
        self.svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{fill}" stroke-width="{width}"/>')

    def text(self, x, y, value, size=36, fill=INK, family='sans', weight=400, align='left', line_height=1.4, max_width=None):
        for index, row in enumerate(value.split('\n')):
            face = font(size, family, weight)
            width = self.draw.textlength(row, font=face)
            if max_width is not None and width > max_width + 1:
                raise ValueError(f'Text too wide: {row}: {width} > {max_width}')
            left = x - width / 2 if align == 'center' else x - width if align == 'right' else x
            top = y + index * size * line_height
            if row:
                bounds = self.draw.textbbox((left, top), row, font=face, anchor='lt')
                if bounds[0] < -1 or bounds[1] < -1 or bounds[2] > self.width + 1 or (bounds[3] > self.height + 1):
                    raise ValueError(f'Text outside canvas: {row}, {bounds}')
                self.draw.text((left, top), row, font=face, fill=fill, anchor='lt')
                self.boxes.append({'text': row, 'bounds': bounds})
            self.svg.append(f'''<text x="{left:.2f}" y="{top + size * 0.88:.2f}" font-family="Noto {('Serif' if family == 'serif' else 'Sans')} SC" font-size="{size}" font-weight="{weight}" fill="{fill}">{html.escape(row)}</text>''')
        self.texts.append(value)

    def photo(self, key, x, y, width, height, position=(0.5, 0.5), crop=None, contain=False):
        picture = Image.open(ASSETS[key]).convert('RGB')
        if crop:
            picture = picture.crop(tuple((int(a * b) for a, b in zip(crop, picture.size * 2))))
        if contain:
            fitted = ImageOps.contain(picture, (int(width), int(height)), method=Image.Resampling.LANCZOS)
            picture = Image.new('RGB', (int(width), int(height)), WHITE)
            picture.paste(fitted, ((int(width) - fitted.width) // 2, (int(height) - fitted.height) // 2))
        else:
            picture = ImageOps.fit(picture, (int(width), int(height)), method=Image.Resampling.LANCZOS, centering=position)
        self.image.paste(picture, (int(x), int(y)))
        asset_name = f'{key}-{x}-{y}-{width}-{height}-p{position[0]:.2f}-{position[1]:.2f}' + ('-crop' if crop else '') + ('-contain' if contain else '')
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
        self.svg.append(f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#191715" stop-opacity="{start / 255}"/><stop offset="100%" stop-color="#191715" stop-opacity="{end / 255}"/></linearGradient></defs><rect x="{x}" y="{y}" width="{width}" height="{height}" fill="url(#{gid})"/>')

    def save(self, kind, number, slug, title):
        name = f'{number:02}_{slug}'
        self.image.save(BASE / 'masters' / f'{kind}_{name}.png', optimize=True)
        export_width = {'main': 1600, 'main34': 1500, 'detail': 1500, 'chat': 1500}.get(kind, 1500)
        export = self.image.resize((export_width, round(self.height * export_width / self.width)), Image.Resampling.LANCZOS)
        target = BASE / 'upload' / kind / f'{name}.jpg'
        export.save(target, quality=94, subsampling=0, optimize=True)
        svg_header = f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}"><style>@font-face{{font-family:"Noto Sans SC";src:url("../fonts/NotoSansSC.ttf");font-weight:100 900;}}@font-face{{font-family:"Noto Serif SC";src:url("../fonts/NotoSerifSC.ttf");font-weight:200 900;}}</style>'
        (BASE / 'source' / f'{kind}_{name}.svg').write_text(svg_header + ''.join(self.svg) + '</svg>', encoding='utf-8')
        MANIFEST.append({'kind': kind, 'number': number, 'title': title, 'file': str(target.relative_to(BASE)), 'master': f'masters/{kind}_{name}.png', 'editable': f'source/{kind}_{name}.svg', 'size': export.size, 'master_size': self.image.size, 'bytes': target.stat().st_size, 'copy': self.texts, 'text_bounds': self.boxes})
