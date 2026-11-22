"""SegFormer-B5 inference and the local model installation contract."""

import numpy as np
import pytest
from PIL import Image

from app.face_parse import MODEL_PATH, FaceParseError, FaceParser

# A face box (x, y, width, height) in a 400 x 500 picture.
BOX = (150.0, 150.0, 100.0, 120.0)


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason='Local SegFormer-B5 weights are not installed')
def test_the_installed_face_parser_runs_and_gives_a_probability_per_pixel():
    image = Image.new('RGB', (400, 500), (230, 200, 180))
    skin = FaceParser().face_skin(image, BOX)
    assert skin.shape == (500, 400) and skin.dtype == np.float32
    assert 0 <= skin.min() and skin.max() <= 1.0001
    assert skin[:5, :5].max() == 0                                    # outside the square parsed around the face


def test_missing_face_parser_model_reports_the_installation_path(tmp_path):
    model_path = tmp_path / MODEL_PATH.name
    with pytest.raises(FaceParseError) as error:
        FaceParser(model_path).face_skin(Image.new('RGB', (400, 500)), BOX)

    assert error.value.code == 'face_model_missing'
    assert str(model_path) in error.value.message
