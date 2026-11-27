"""Colour restore after whole-picture edits (V7.135).

A wash, an AI face fix or a hand fix asks the model to keep everything of the picture, light and colour
temperature included, but the edit model pushes the whole picture toward magenta: on the 17 washed pictures the
whites lost 3.4 of green against blue and the skin hue fell 3.6 (pinker), in 17 of 17, whatever the wording (V7.81
named neutral whites and it still happened). Words cannot hold it, so the colour balance is put back by hand: each
channel of the result is scaled so its mean over the unclipped pixels matches the source's, normalised so the
overall brightness stays the edit's. Detail, cleanup and light layering stay the edit's; only the cast goes.
"""
import io

import numpy as np
from PIL import Image

# Picture modes whose edits keep the whole picture as it is (regional edits change content on purpose).
# 2026-11-26: 'wash' is left out on purpose, to test the wash prompt's own colour-fidelity paragraph without the
# code correction (the user: 不能代码补偿). Add it back to restore the V7.135 behaviour.
COLOR_RESTORE_MODES = frozenset({'face_fix', 'hand_fix', 'retouch'})
_SAMPLE_SIDE = 1024
# A larger correction than this means the content changed, not the cast; the result is then left alone.
_MAX_GAIN_STEP = 0.08


def channel_gains(source: Image.Image, result: Image.Image) -> np.ndarray | None:
    """Per-channel gains (R, G, B) that bring the result's colour balance back to the source's, or None."""
    size = result.size
    scale = min(1.0, _SAMPLE_SIDE / max(size))
    small = (max(1, round(size[0] * scale)), max(1, round(size[1] * scale)))
    s = np.asarray(source.convert('RGB').resize(small, Image.Resampling.BILINEAR)).astype(float)
    r = np.asarray(result.convert('RGB').resize(small, Image.Resampling.BILINEAR)).astype(float)
    lightness = r.mean(axis=2)
    usable = (lightness > 30) & (lightness < 235)  # clipped pixels carry no colour balance
    if usable.sum() < 1000:
        return None
    gains = s[usable].mean(axis=0) / np.maximum(r[usable].mean(axis=0), 1e-6)
    gains = gains / gains.mean()  # colour only: the edit keeps its brightness
    if np.any(np.abs(gains - 1) > _MAX_GAIN_STEP):
        return None
    return gains


def match_face_color(source: Image.Image, edited: Image.Image, blend: Image.Image) -> Image.Image:
    """Match the face's overall lightness and color to the source while keeping the edit's local detail."""
    import cv2

    original_lab = cv2.cvtColor(np.asarray(source, dtype=np.float32) / 255, cv2.COLOR_RGB2LAB)
    edited_lab = cv2.cvtColor(np.asarray(edited, dtype=np.float32) / 255, cv2.COLOR_RGB2LAB)
    original_lightness, edited_lightness = original_lab[..., 0], edited_lab[..., 0]
    samples = ((np.asarray(blend) >= 128) & (original_lightness > 8) & (original_lightness < 97)
               & (edited_lightness > 8) & (edited_lightness < 97))
    if np.count_nonzero(samples) < 32:
        return edited
    offset = np.median(original_lab[samples] - edited_lab[samples], axis=0)
    if np.max(np.abs(offset)) < 0.25:
        return edited
    corrected = cv2.cvtColor(edited_lab + offset, cv2.COLOR_LAB2RGB)
    return Image.fromarray(np.rint(corrected * 255).astype(np.uint8))


def restore_colors(source_path, content: bytes) -> bytes:
    """The edited picture with the source's colour balance; the content unchanged when no safe correction exists."""
    with Image.open(source_path) as source, Image.open(io.BytesIO(content)) as result:
        result.load()
        gains = channel_gains(source, result)
        if gains is None:
            return content
        image_format = result.format or 'PNG'
        corrected = np.clip(np.asarray(result.convert('RGB')).astype(float) * gains, 0, 255).astype(np.uint8)
    output = io.BytesIO()
    picture = Image.fromarray(corrected, 'RGB')
    if image_format.upper() in ('JPEG', 'JPG'):
        picture.save(output, 'JPEG', quality=95)
    elif image_format.upper() == 'WEBP':
        picture.save(output, 'WEBP', quality=95)
    else:
        picture.save(output, 'PNG')
    return output.getvalue()
