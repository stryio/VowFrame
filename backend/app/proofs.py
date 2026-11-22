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
from functools import cache
from itertools import product
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from .color_grade import grade_file, grade_image

# Long side of a proof picture: enough to judge faces on a phone, too small to print or use as the final photo.
PROOF_LONG_SIDE = 1600
PROOF_QUALITY = 85
# 2026-11-17 (user: 我希望导出可以选择原图导出，也可以选择带不带水印，编号): a full-size picture with a number or a
# watermark drawn on it is saved as a high-quality JPEG; one with nothing drawn on it is the stored file itself.
ORIGINAL_QUALITY = 95
# The watermark is user text, often Chinese, which Pillow's default font cannot draw; Noto Sans SC (SIL OFL) is shipped.
_FONT_PATH = Path(__file__).parent / 'fonts' / 'NotoSansSC.ttf'
_FONT_WEIGHT = 500
_FOREGROUND_MODEL = Path(__file__).parent / 'assets' / 'proof_foreground_u2netp.onnx'
_FOREGROUND_SIDE = 320
_FOREGROUND_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_FOREGROUND_STD = np.array([0.229, 0.224, 0.225], np.float32)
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
                watermark: str | None = None, grade: str | None = None) -> tuple[str, bytes]:
    """The file name and content of one photo's proof picture.

    original: keep the full size (2026-11-17) instead of shrinking to PROOF_LONG_SIDE.
    show_number: draw the proof number in the lower left corner; the file is named by the number either way, so the
    number the customer sends back still finds the picture.
    watermark: text stamped in open background areas, or None."""
    if original and not show_number and not watermark:
        if grade is not None:
            return proof_name(number, '.png'), grade_file(source, grade)
        return proof_name(number, '.png' if source.suffix.lower() == '.png' else '.jpg'), source.read_bytes()
    with Image.open(source) as opened:
        picture = ImageOps.exif_transpose(opened).convert('RGB')
    if not original:
        picture.thumbnail((PROOF_LONG_SIDE, PROOF_LONG_SIDE), Image.Resampling.LANCZOS)
    foreground = _foreground_mask(picture) if watermark else None
    if grade is not None:
        picture = grade_image(picture, grade)
    if show_number:
        size = max(28, round(min(picture.size) * 0.06))
        number_box = _draw_number(ImageDraw.Draw(picture, 'RGBA'), picture.size, f'{number:02d}', size, round(size * 0.5))
        if foreground is not None:
            ImageDraw.Draw(foreground).rectangle(number_box, fill=255)
    if watermark and foreground is not None:
        _draw_watermark(picture, watermark, foreground)
    output = io.BytesIO()
    picture.save(output, 'JPEG', quality=ORIGINAL_QUALITY if original else PROOF_QUALITY, optimize=True)
    return proof_name(number), output.getvalue()


def _draw_number(draw: ImageDraw.ImageDraw, picture_size: tuple[int, int], label: str, size: int,
                 margin: int) -> tuple[int, int, int, int]:
    """The number on a dark rounded box in the lower left corner, as since 2026-11-16."""
    font = ImageFont.load_default(size=size)
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
    pad = round(size * 0.35)
    box = (margin, picture_size[1] - margin - (bottom - top) - 2 * pad,
           margin + (right - left) + 2 * pad, picture_size[1] - margin)
    draw.rounded_rectangle(box, radius=pad, fill=(0, 0, 0, 140))
    draw.text((box[0] + pad - left, box[1] + pad - top), label, font=font, fill=(255, 255, 255, 235))
    return box


@cache
def _foreground_session():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    return onnxruntime.InferenceSession(str(_FOREGROUND_MODEL), sess_options=options,
                                        providers=['CPUExecutionProvider'])


def _foreground_mask(picture: Image.Image) -> Image.Image:
    """Mark salient foreground with a safety margin around its edges."""
    session = _foreground_session()
    resized = picture.resize((_FOREGROUND_SIDE, _FOREGROUND_SIDE), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.float32) / 255.0
    tensor = ((pixels - _FOREGROUND_MEAN) / _FOREGROUND_STD).transpose(2, 0, 1)[None]
    scores = session.run([session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor})[0][0, 0]
    mask = Image.fromarray(np.where(scores < 0.15, 0, 255).astype(np.uint8))
    return mask.filter(ImageFilter.MaxFilter(13)).resize(picture.size, Image.Resampling.NEAREST)


def _watermark_stamp(text: str, picture_size: tuple[int, int], scale: float) -> Image.Image | None:
    width, height = picture_size
    size = max(1, round(min(picture_size) * 0.033))
    max_length = min(width * 0.32, height * 0.24)
    length = _font(size).getlength(text)
    if length > max_length:
        size = int(size * max_length / length)
    size = round(size * scale)
    if size < 9:
        return None
    font = _font(size)
    stroke = max(1, round(size * 0.06))
    left, top, right, bottom = font.getbbox(text, stroke_width=stroke)
    stamp = Image.new('RGBA', (right - left + 4, bottom - top + 4))
    ImageDraw.Draw(stamp).text((2 - left, 2 - top), text, font=font, fill=(255, 255, 255, 120),
                              stroke_width=stroke, stroke_fill=(0, 0, 0, 65))
    return stamp.rotate(23, resample=Image.Resampling.BICUBIC, expand=True)


def _draw_watermark(picture: Image.Image, text: str, blocked: Image.Image):
    """Place at most one stamp per row, only where the entire stamp fits on the background."""
    stamps = []
    for scale in (1.0, 0.62):
        stamp = _watermark_stamp(text, picture.size, scale)
        if stamp is not None:
            stamps.append((stamp, stamp.getchannel('A')))
    margin = round(picture.width * 0.04)
    bands = ((0.18, 0.12, 0.08, 0.24, 0.29), (0.49, 0.42, 0.56, 0.36, 0.62),
             (0.77, 0.70, 0.83, 0.88, 0.93))
    left_first = (0.0, 1.0, 0.25, 0.75, 0.5)
    right_first = (1.0, 0.0, 0.75, 0.25, 0.5)
    blocked_area = ImageDraw.Draw(blocked)
    gap = round(min(picture.size) * 0.025)
    for heights, sides in zip(bands, (left_first, right_first, left_first)):
        for (stamp, alpha), height_fraction, width_fraction in product(stamps, heights, sides):
            horizontal_space = picture.width - 2 * margin - stamp.width
            left = margin + round(horizontal_space * width_fraction)
            top = round(picture.height * height_fraction - stamp.height / 2)
            bottom = top + stamp.height
            if top < 0 or bottom > picture.height:
                continue
            right = left + stamp.width
            under_stamp = blocked.crop((left, top, right, bottom))
            if ImageChops.multiply(alpha, under_stamp).getbbox() is None:
                picture.paste(stamp, (left, top), stamp)
                blocked_area.rectangle((left - gap, top - gap, right + gap, bottom + gap), fill=255)
                break


def write_if_changed(path: Path, content: bytes) -> bool:
    """Writes only a changed picture, through a temporary file, so the Netdisk client neither uploads a half-written
    file nor uploads again every picture of a folder exported twice. True when the file was written."""
    if path.is_file() and path.read_bytes() == content:
        return False
    temporary = path.with_name(f'.{path.name}.tmp')
    temporary.write_bytes(content)
    os.replace(temporary, path)
    return True


def remove_replaced_proof(path: Path) -> Path | None:
    alternate = path.with_suffix('.png' if path.suffix == '.jpg' else '.jpg')
    if not alternate.is_symlink() and alternate.is_file():
        alternate.unlink()
        return alternate
    return None
