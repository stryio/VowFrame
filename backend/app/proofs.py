"""Proof sheets (选片包, 2026-11-16): small numbered JPEGs the customer picks from on their phone. Since 2026-11-17 an
export may instead keep the full size, leave the number off the picture and add a text watermark.

The pictures go into a local folder the user's Baidu Netdisk client uploads by itself. Each photo keeps one proof
number for life (photo_slots.proof_number), printed on the picture and used as its file name, so the number the
customer sends back always means the picture they saw.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

# Long side of a proof picture: enough to judge faces on a phone, too small to print or use as the final photo.
PROOF_LONG_SIDE = 1600
PROOF_QUALITY = 85
# 2026-11-17 (user: 我希望导出可以选择原图导出，也可以选择带不带水印，编号): a full-size picture with a number or a
# watermark drawn on it is saved as a high-quality JPEG; one with nothing drawn on it is the stored file itself.
ORIGINAL_QUALITY = 95
PROOF_FILE = re.compile(r'^\d+\.(jpg|png)$')
# The watermark is user text, often Chinese, which Pillow's default font cannot draw; Noto Sans SC (SIL OFL) is shipped.
_FONT_PATH = Path(__file__).parent / 'fonts' / 'NotoSansSC.ttf'
_FONT_WEIGHT = 500
WATERMARK_MAX_LENGTH = 30
_WINDOWS_PATH = re.compile(r'^([A-Za-z]):[\\/]*(.*)$')
# Windows' path into the WSL file system: \\wsl.localhost\<distro>\home\... (or the older \\wsl$\<distro>\...).
_WSL_SHARE = re.compile(r'^[\\/]{2}(?:wsl\.localhost|wsl\$)[\\/]+[^\\/]+(.*)$', re.IGNORECASE)


def local_folder(raw: str) -> Path:
    """The folder the user typed, as this process sees it. The backend runs in WSL while the Netdisk client runs on
    Windows, so a Windows path like ``D:\\百度网盘\\选片`` is read as ``/mnt/d/百度网盘/选片``, and Windows' path into
    WSL, ``\\\\wsl.localhost\\Ubuntu\\home\\me``, as ``/home/me``."""
    value = raw.strip().strip('"')
    share = _WSL_SHARE.match(value)
    if share and os.name != 'nt':
        return Path('/' + share.group(1).replace('\\', '/').strip('/'))
    match = _WINDOWS_PATH.match(value)
    if match and os.name != 'nt':
        rest = match.group(2).replace('\\', '/').strip('/')
        return Path('/mnt') / match.group(1).lower() / rest
    return Path(value).expanduser()


def proof_name(number: int, extension: str = '.jpg') -> str:
    return f'{number:02d}{extension}'


def _font(size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(_FONT_PATH), size)
    font.set_variation_by_axes([_FONT_WEIGHT])  # the variable font starts at its thinnest weight
    return font


def proof_image(source: Path, number: int, *, original: bool = False, show_number: bool = True,
                watermark: str | None = None) -> tuple[str, bytes]:
    """The file name and content of one photo's proof picture.

    original: keep the full size (2026-11-17) instead of shrinking to PROOF_LONG_SIDE.
    show_number: draw the proof number in the lower left corner; the file is named by the number either way, so the
    number the customer sends back still finds the picture.
    watermark: text drawn in the lower right corner, or None."""
    if original and not show_number and not watermark:
        return proof_name(number, '.png' if source.suffix.lower() == '.png' else '.jpg'), source.read_bytes()
    with Image.open(source) as opened:
        picture = ImageOps.exif_transpose(opened).convert('RGB')
    if not original:
        picture.thumbnail((PROOF_LONG_SIDE, PROOF_LONG_SIDE), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(picture, 'RGBA')
    size = max(28, round(min(picture.size) * 0.06))
    margin = round(size * 0.5)
    if show_number:
        _draw_number(draw, picture.size, f'{number:02d}', size, margin)
    if watermark:
        _draw_watermark(draw, picture.size, watermark, max(20, round(size * 0.6)), margin)
    output = io.BytesIO()
    picture.save(output, 'JPEG', quality=ORIGINAL_QUALITY if original else PROOF_QUALITY, optimize=True)
    return proof_name(number), output.getvalue()


def _draw_number(draw: ImageDraw.ImageDraw, picture_size: tuple[int, int], label: str, size: int, margin: int):
    """The number on a dark rounded box in the lower left corner, as since 2026-11-16."""
    font = ImageFont.load_default(size=size)
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
    pad = round(size * 0.35)
    box = (margin, picture_size[1] - margin - (bottom - top) - 2 * pad,
           margin + (right - left) + 2 * pad, picture_size[1] - margin)
    draw.rounded_rectangle(box, radius=pad, fill=(0, 0, 0, 140))
    draw.text((box[0] + pad - left, box[1] + pad - top), label, font=font, fill=(255, 255, 255, 235))


def _draw_watermark(draw: ImageDraw.ImageDraw, picture_size: tuple[int, int], text: str, size: int, margin: int):
    """Half-transparent white text in the lower right corner, opposite the number. A soft dark outline keeps it
    readable on a white dress or a pale sky without a box over the picture."""
    font = _font(size)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    stroke = max(1, round(size * 0.06))
    x = picture_size[0] - margin - (right - left) - left
    y = picture_size[1] - margin - (bottom - top) - top
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 170), stroke_width=stroke, stroke_fill=(0, 0, 0, 50))


def write_if_changed(path: Path, content: bytes) -> bool:
    """Writes only a changed picture, through a temporary file, so the Netdisk client neither uploads a half-written
    file nor uploads again every picture of a folder exported twice. True when the file was written."""
    if path.is_file() and path.read_bytes() == content:
        return False
    temporary = path.with_name(f'.{path.name}.tmp')
    temporary.write_bytes(content)
    os.replace(temporary, path)
    return True
