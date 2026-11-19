"""Confined asset paths and durable, atomic image writes."""

import io
import os
from pathlib import Path

from PIL import Image, ImageOps

from .config import Config
from .db import new_id


def image_format(content: bytes) -> tuple[str, str]:
    if content.startswith(bytes.fromhex('89504e470d0a1a0a')):
        return '.png', 'image/png'
    if content.startswith(bytes.fromhex('ffd8ff')):
        return '.jpg', 'image/jpeg'
    if content.startswith((b'GIF87a', b'GIF89a')):
        return '.gif', 'image/gif'
    if content.startswith(b'RIFF') and content[8:12] == b'WEBP':
        return '.webp', 'image/webp'
    if content.startswith(b'BM'):
        return '.bmp', 'image/bmp'
    if content.startswith((bytes.fromhex('49492a00'), bytes.fromhex('4d4d002a'))):
        return '.tiff', 'image/tiff'
    raise ValueError('无法识别图片格式，请上传 PNG、JPEG、GIF、WebP、BMP 或 TIFF 图片')



def outgoing_image(path: Path) -> tuple[str, bytes, str]:
    """(file name, bytes, MIME type) of a photo about to leave this machine.

    Phone photos carry EXIF/XMP metadata such as GPS position, capture time and device model. Re-encoding keeps
    only the pixels and the colour profile; the EXIF orientation is applied first so the picture stays upright.
    """
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        is_jpeg = source.format == 'JPEG'
    icc_profile = image.info.get('icc_profile')
    output = io.BytesIO()
    if is_jpeg:
        image.save(output, 'JPEG', quality=95, subsampling=0, icc_profile=icc_profile)
        return path.stem + '.jpg', output.getvalue(), 'image/jpeg'
    if image.mode not in ('1', 'L', 'LA', 'I', 'I;16', 'P', 'RGB', 'RGBA'):
        image = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
    image.save(output, 'PNG', icc_profile=icc_profile)
    return path.stem + '.png', output.getvalue(), 'image/png'


def asset_path(config: Config, stored_path: str) -> Path:
    root = config.data_dir.resolve()
    path = (root / stored_path).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError('图片路径无效')
    return path


def save_image(config: Config, project_id: str, asset_id: str, content: bytes, *, original: bool = False) -> str:
    extension, _ = image_format(content)
    relative = Path('projects') / project_id / ('originals' if original else 'images') / f'{asset_id}{extension}'
    return _write(config, relative, content)


def save_style_art_image(config: Config, art_id: str, name: str, content: bytes) -> str:
    """A file of a style art (V7.33), shared by every project: style_art/<art id>/<name><extension>."""
    extension, _ = image_format(content)
    return _write(config, Path('style_art') / art_id / f'{name}{extension}', content)


def save_room_area_image(config: Config, area_id: str, content: bytes) -> str:
    """A room area's picture (V7.38), shared by every project: room_area/<id>/area<extension>."""
    extension, _ = image_format(content)
    return _write(config, Path('room_area') / area_id / f'area{extension}', content)


def jpeg_copy(content: bytes, quality: int = 100, *, scale: float | None = None) -> bytes:
    """Copy a picture as JPEG, optionally scaling both dimensions by the same factor."""
    if scale is None and image_format(content)[0] == '.jpg':
        return content
    icc_profile = None
    with Image.open(io.BytesIO(content)) as source:
        if scale is None:
            image = source.convert('RGB')
        else:
            upright = ImageOps.exif_transpose(source)
            icc_profile = upright.info.get('icc_profile')
            image = upright.convert('RGB')
            dimensions = tuple(max(1, round(dimension * scale)) for dimension in image.size)
            image = image.resize(dimensions, Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, 'JPEG', quality=quality, icc_profile=icc_profile)
    return output.getvalue()


def _write(config: Config, relative: Path, content: bytes) -> str:
    destination = asset_path(config, str(relative))
    destination.parent.mkdir(parents=True, exist_ok=True)
    config.temp_dir.mkdir(parents=True, exist_ok=True)
    temporary = config.temp_dir / f'{new_id()}.tmp'
    try:
        with temporary.open('xb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)
    return relative.as_posix()
