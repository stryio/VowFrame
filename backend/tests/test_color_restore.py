"""V7.135: whole-picture edits get the source's colour balance back."""
import io

import numpy as np
from PIL import Image

from app.color_restore import COLOR_RESTORE_MODES, channel_gains, restore_colors


def _picture(seed: int = 1) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = rng.integers(60, 200, size=(64, 96, 3)).astype(float)
    return Image.fromarray(base.astype(np.uint8), 'RGB').resize((640, 960))


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


def test_a_magenta_cast_is_taken_back_and_brightness_kept(tmp_path):
    source = _picture()
    source_path = tmp_path / 'source.png'
    source.save(source_path)
    # What a wash does: a little less green (pinker), a little brighter overall.
    shifted = np.asarray(source).astype(float) * np.array([1.06, 1.00, 1.05])
    edited = Image.fromarray(np.clip(shifted, 0, 255).astype(np.uint8), 'RGB')
    restored = np.asarray(Image.open(io.BytesIO(restore_colors(source_path, _png(edited))))).astype(float)
    original = np.asarray(source).astype(float)
    ratio = restored.mean(axis=(0, 1)) / original.mean(axis=(0, 1))
    assert np.ptp(ratio) < 0.01  # the three channels move together again: no cast
    assert abs(restored.mean() - np.asarray(edited).astype(float).mean()) < 1.5  # the edit's brightness stays


def test_a_changed_picture_is_left_alone(tmp_path):
    source_path = tmp_path / 'source.png'
    _picture().save(source_path)
    other = np.asarray(_picture(2)).astype(float) * np.array([1.0, 0.6, 0.6])  # different content, strongly red
    content = _png(Image.fromarray(other.astype(np.uint8), 'RGB'))
    assert channel_gains(Image.open(source_path), Image.open(io.BytesIO(content))) is None
    assert restore_colors(source_path, content) == content


def test_the_size_and_format_of_the_edit_stay(tmp_path):
    source_path = tmp_path / 'source.png'
    _picture().save(source_path)
    bigger = _picture().resize((1280, 1920))
    out = io.BytesIO()
    bigger.save(out, 'JPEG', quality=90)
    result = Image.open(io.BytesIO(restore_colors(source_path, out.getvalue())))
    assert result.size == (1280, 1920) and result.format == 'JPEG'


def test_only_edits_that_keep_the_whole_picture_are_restored():
    assert COLOR_RESTORE_MODES == {'wash', 'face_fix', 'hand_fix', 'retouch'}
    assert 'regional_edit' not in COLOR_RESTORE_MODES
