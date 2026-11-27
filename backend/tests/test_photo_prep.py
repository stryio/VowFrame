"""Upload checks and head-and-shoulders cropping (app/photo_prep.py)."""

import io
import json

import numpy as np
import pytest
from PIL import ExifTags, Image, ImageDraw, ImageFilter

from app.photo_prep import (DARK_FACE_L, TARGET_FACE_L, face_lightness, lift_dark_face, EYES_CLOSED, FACE_TOO_SMALL, FRONT_PHOTO_REQUIRED, MIN_SHARPNESS, MOUTH_OPEN, NO_FACE,
                            OUTPUT_LONG_SIDE, PAIR_EYES_CLOSED, PAIR_FACE_TOO_SMALL, PAIR_FRONT_PHOTOS_REQUIRED,
                            PAIR_MORE_PEOPLE, PAIR_NOT_TWO, PAIR_OVERLAP, SELFIE, SEVERAL_PEOPLE, Face, FaceLandmarker,
                            FacePhotoPreparer, PassthroughPhotoPreparer, PhotoRejected, PreparedPhoto, _eye_aspect_ratio,
                            _face_sharpness, _head_and_shoulders, _is_selfie, _mouth_ratio, _selfie_exif)
from conftest import create_project


def encoded(image, **kwargs):
    output = io.BytesIO()
    image.save(output, 'PNG' if 'A' in image.mode else 'JPEG', **kwargs)
    return output.getvalue()


def texture(image, box):
    left, top, right, bottom = box
    draw = ImageDraw.Draw(image)
    for y in range(top + 4, bottom, 14):
        draw.line((left, y, right - 1, y), fill='gray', width=3)


def photo(width=3000, height=4000, mode='RGB', *, textured=True, **kwargs) -> bytes:
    image = Image.new(mode, (width, height), 'white')
    if textured:
        texture(image, (0, 0, width, height))
    return encoded(image, **kwargs)


def landmarks(eye_gap=6, mouth_gap=2):
    points = np.zeros((68, 2))
    eye = np.array([[0, 0], [6, -eye_gap / 2], [14, -eye_gap / 2], [20, 0], [14, eye_gap / 2], [6, eye_gap / 2]])
    points[36:42], points[42:48] = eye, eye + (30, 0)
    points[48], points[54] = (0, 20), (40, 20)
    points[61:64] = [[10, 20 - mouth_gap / 2], [20, 20 - mouth_gap / 2], [30, 20 - mouth_gap / 2]]
    points[65:68] = [[30, 20 + mouth_gap / 2], [20, 20 + mouth_gap / 2], [10, 20 + mouth_gap / 2]]
    return points


def preparer(*faces_in_photo_pixels, long_side=4000, measure=lambda image, face: landmarks()):
    """Faces are given in photo pixels; the detector sees a copy reduced to 1280 px on the long side."""
    scale = min(1.0, 1280 / long_side)
    seen = []

    def detect(image):
        seen.append(image.size)
        return [Face(face.x * scale, face.y * scale, face.width * scale, face.height * scale,
                     tuple(value * scale for value in face.eyes_and_nose)) for face in faces_in_photo_pixels]

    return FacePhotoPreparer(detect, landmarks=measure), seen


@pytest.mark.parametrize('landmarks, expected', [
    ((1400, 960, 1600, 960, 1510, 1040), 'front'),
    ((1420, 900, 1580, 1020, 1440, 1040), 'front'),
    ((1400, 960, 1600, 960, 1550, 1040), 'adjust'),
    ((1400, 960, 1600, 960, 1450, 1040), 'adjust'),
    ((1400, 960, 1600, 960, 1600, 1040), 'unusable'),
    ((1490, 960, 1510, 960, 1500, 1040), 'unusable'),
])
def test_front_pose_uses_eye_spacing_and_is_relative_to_the_eye_line(landmarks, expected):
    prep, _ = preparer(Face(1300, 800, 400, 500, landmarks))
    assert prep.front_pose(photo()) == expected


def test_a_small_face_in_a_large_photo_is_cropped_to_head_and_shoulders():
    prep, seen = preparer(Face(1300, 800, 400, 500))
    result = Image.open(io.BytesIO(prep.prepare(photo()).content))
    assert seen == [(960, 1280)]  # detection runs on a reduced copy
    # 3 face widths wide; 0.7 face heights above the face and 1.3 below it.
    assert result.size == (1200, 1500)
    assert result.format == 'JPEG'


def test_crop_is_clipped_to_the_photo_and_never_padded():
    assert _head_and_shoulders(Face(50, 40, 400, 500), (1000, 1000)) == (0, 0, 850, 1000)


def test_large_crops_are_reduced_and_transparent_photos_stay_png():
    prep, _ = preparer(Face(1000, 1000, 2000, 2400), long_side=6000)
    result = Image.open(io.BytesIO(prep.prepare(photo(4000, 6000, 'RGBA')).content))
    assert max(result.size) == OUTPUT_LONG_SIDE and result.format == 'PNG'


@pytest.mark.parametrize('faces, message', [
    ((), NO_FACE),
    ((Face(1300, 800, 400, 500), Face(400, 900, 300, 300)), SEVERAL_PEOPLE),
    ((Face(1300, 800, 100, 130),), FACE_TOO_SMALL),
])
def test_unusable_photos_are_rejected_with_a_reason(faces, message):
    prep, _ = preparer(*faces)
    with pytest.raises(PhotoRejected) as raised:
        prep.prepare(photo())
    assert raised.value.message == message


def test_small_faces_in_the_background_do_not_count_as_another_person():
    prep, _ = preparer(Face(1300, 800, 400, 500), Face(200, 300, 150, 150))
    assert Image.open(io.BytesIO(prep.prepare(photo()).content)).size == (1200, 1500)


def test_the_bundled_face_detector_loads_and_finds_no_face_in_a_blank_photo():
    with pytest.raises(PhotoRejected) as raised:
        FacePhotoPreparer().prepare(photo(800, 1000, textured=False))
    assert raised.value.message == NO_FACE


def test_upload_stores_the_untouched_photo_and_uses_the_prepared_one(app_factory):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        prepared = photo(600, 800)
        app.state.photo_preparer = type('Fixed', (), {'prepare': lambda self, content, **kwargs: PreparedPhoto(prepared, (SELFIE,))})()
        url = f"/api/projects/{project['id']}"
        files = {'file': ('a.jpg', photo(600, 800), 'image/jpeg')}
        response = client.post(f'{url}/images', data={'person': 'a'}, files=files)
        assert response.status_code == 200, response.text
        asset_id = response.json()['person_a']['asset_id']
        with app.state.db.connect() as conn:
            asset = conn.execute('SELECT * FROM image_assets WHERE id=?', (asset_id,)).fetchone()
            upload = conn.execute('SELECT * FROM image_assets WHERE id=?', (asset['source_asset_id'],)).fetchone()
        assert asset['asset_type'] == 'original' and upload['asset_type'] == 'upload'
        assert json.loads(asset['prep_warnings']) == [SELFIE] and upload['prep_warnings'] is None
        assert response.json()['person_a']['photo_warnings'] == [SELFIE]
        assert client.get(url).json()['person_a']['photo_warnings'] == [SELFIE]
        assert client.get(f'/api/assets/{asset_id}').content == prepared
        app.state.photo_preparer = PassthroughPhotoPreparer()
        assert client.post(f'{url}/images', data={'person': 'a', 'angle': 'left'}, files=files).json()['person_a']['photo_warnings'] == [SELFIE]
        assert client.post(f'{url}/images', data={'person': 'a'}, files=files).json()['person_a']['photo_warnings'] == []
        chosen = client.put(f'{url}/images/a/front', json={'asset_id': asset_id})
        assert chosen.status_code == 200, chosen.text
        assert chosen.json()['person_a']['photo_warnings'] == [SELFIE]


def test_upload_of_an_unusable_photo_is_refused_and_stores_nothing(app_factory):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        app.state.photo_preparer = FacePhotoPreparer(lambda image: [])
        response = client.post(f"/api/projects/{project['id']}/images", data={'person': 'a'},
                               files={'file': ('a.jpg', photo(), 'image/jpeg')})
        assert response.status_code == 422
        assert response.json()['detail'] == {'code': 'unusable_photo', 'message': NO_FACE}
        with app.state.db.connect() as conn:
            assert conn.execute('SELECT COUNT(*) FROM image_assets').fetchone()[0] == 0


def test_upload_keeps_side_slots_available_for_side_photos(app_factory):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        app.state.photo_preparer = FacePhotoPreparer(
            lambda image: [Face(200, 120, 220, 240, (285, 190, 320, 192, 347, 240))])
        url = f"/api/projects/{project['id']}/images"
        files = {'file': ('a.jpg', photo(600, 800), 'image/jpeg')}
        response = client.post(url, data={'person': 'a', 'angle': 'front'}, files=files)
        assert response.status_code == 422
        assert response.json()['detail'] == {'code': 'unusable_photo', 'message': FRONT_PHOTO_REQUIRED}
        response = client.post(url, data={'person': 'a', 'angle': 'left_full'}, files=files)
        assert response.status_code == 200, response.text


def test_a_couple_photo_is_split_left_and_right_without_the_other_face():
    """V7.126: a 4000x3000 couple photo, faces 400 wide with their boxes 300 px apart. Each crop is head and shoulders
    (3 face widths) but stops at the edge of the other face."""
    image = Image.new('RGB', (4000, 3000), 'white')
    image.paste((255, 0, 0), (2100, 0, 4000, 3000))  # the right half is red: tells the two crops apart
    texture(image, (1500, 900, 1900, 1400))
    texture(image, (2200, 800, 2600, 1300))
    # The right face is listed first: the order of detection does not decide who is left.
    right_face = Face(2200, 800, 400, 500, (2300, 960, 2500, 960, 2400, 1040))
    left_face = Face(1500, 900, 400, 500, (1600, 1060, 1800, 1060, 1750, 1140))
    prep, _ = preparer(right_face, left_face, long_side=4000)
    left, right = (Image.open(io.BytesIO(item.content)) for item in prep.prepare_pair(encoded(image)))
    # Left person: centre 1700, from 1100 to the right face's edge at 2200; 0.7 / 1.3 face heights above / below.
    assert left.size == (1100, 1500) and left.getpixel((10, 10))[1] > 240  # white, not red
    # Right person: centre 2400, from the left face's edge at 1900 to 3000.
    assert right.size == (1100, 1500) and right.getpixel((right.width - 10, 10))[1] < 15  # red


@pytest.mark.parametrize('faces, message', [
    ((Face(1300, 800, 400, 500),), PAIR_NOT_TWO),
    ((Face(1000, 800, 400, 500), Face(2000, 800, 400, 500), Face(2800, 800, 300, 300)), PAIR_MORE_PEOPLE),
    ((Face(1000, 800, 400, 500), Face(2000, 800, 100, 130)), PAIR_FACE_TOO_SMALL),
    ((Face(1000, 800, 400, 500), Face(1200, 1000, 400, 500)), PAIR_OVERLAP),
    ((Face(1000, 800, 400, 500, (1100, 960, 1300, 960, 1200, 1040)),
      Face(2000, 900, 400, 500, (2180, 1060, 2220, 1060, 2245, 1140))), PAIR_FRONT_PHOTOS_REQUIRED),
])
def test_couple_photos_that_cannot_be_split_are_rejected_with_a_reason(faces, message):
    prep, _ = preparer(*faces)
    with pytest.raises(PhotoRejected) as raised:
        prep.prepare_pair(photo())
    assert raised.value.message == message


def test_a_couple_photo_becomes_both_front_photos(app_factory):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        left, right = photo(600, 800), photo(500, 700)
        app.state.photo_preparer = type('Fixed', (), {
            'prepare_pair': lambda self, content: (PreparedPhoto(left, (MOUTH_OPEN,)), PreparedPhoto(right, (SELFIE,)))})()
        response = client.post(f"/api/projects/{project['id']}/images/pair", files={'file': ('pair.jpg', photo(), 'image/jpeg')})
        assert response.status_code == 200, response.text
        a, b = response.json()['person_a']['asset_id'], response.json()['person_b']['asset_id']
        assert client.get(f'/api/assets/{a}').content == left and client.get(f'/api/assets/{b}').content == right
        with app.state.db.connect() as conn:
            rows = [conn.execute('SELECT * FROM image_assets WHERE id=?', (asset_id,)).fetchone() for asset_id in (a, b)]
            upload = conn.execute('SELECT * FROM image_assets WHERE id=?', (rows[0]['source_asset_id'],)).fetchone()
        assert {row['asset_type'] for row in rows} == {'original'} and rows[0]['source_asset_id'] == rows[1]['source_asset_id']
        assert upload['asset_type'] == 'upload'
        assert upload['prep_warnings'] is None
        assert [json.loads(row['prep_warnings']) for row in rows] == [[MOUTH_OPEN], [SELFIE]]
        detail = client.get(f"/api/projects/{project['id']}").json()
        assert detail['person_a']['photo_warnings'] == [MOUTH_OPEN]
        assert detail['person_b']['photo_warnings'] == [SELFIE]
        app.state.photo_preparer = FacePhotoPreparer(lambda image: [])
        response = client.post(f"/api/projects/{project['id']}/images/pair", files={'file': ('pair.jpg', photo(), 'image/jpeg')})
        assert response.json()['detail'] == {'code': 'unusable_photo', 'message': PAIR_NOT_TWO}


def test_eye_and_mouth_ratios_use_landmark_distances():
    points = landmarks(eye_gap=6, mouth_gap=12)
    assert _eye_aspect_ratio(points) == pytest.approx(.3)
    assert _mouth_ratio(points) == pytest.approx(.3)
    assert _eye_aspect_ratio(points * 3 + 50) == pytest.approx(.3)
    assert _eye_aspect_ratio(landmarks(eye_gap=0)) == 0
    assert _mouth_ratio(landmarks(mouth_gap=0)) == 0


def test_sharpness_normalizes_face_width_and_distinguishes_blur():
    image = Image.new('RGB', (256, 256), 'white')
    texture(image, (0, 0, 256, 256))
    face = Face(0, 0, 256, 256)
    sharpness = _face_sharpness(image, face)
    assert sharpness > MIN_SHARPNESS
    assert _face_sharpness(image.resize((512, 512), Image.Resampling.NEAREST), Face(0, 0, 512, 512)) == pytest.approx(sharpness, rel=.5)
    assert _face_sharpness(image.filter(ImageFilter.GaussianBlur(5)), face) < MIN_SHARPNESS


@pytest.mark.parametrize('angle', [False, True])
def test_blurry_single_photo_is_rejected_at_any_angle(angle):
    face = Face(100, 100, 200, 220, (140, 160, 260, 160, 200, 210))
    prep, _ = preparer(face, long_side=400)
    with pytest.raises(PhotoRejected, match=FACE_TOO_SMALL):
        prep.prepare(photo(400, 400, textured=False), require_front=angle)


def test_exif_selfie_checks_front_lens_or_wide_lens_with_large_face():
    face = Face(20, 20, 200, 240)
    exif = Image.Exif()
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.LensModel: 'iPhone 13 front camera 2.71mm f/2.2'}
    assert _is_selfie(_selfie_exif(photo(600, 800, exif=exif)), face, 900)
    assert not _is_selfie(_selfie_exif(photo(600, 800)), face, 300)
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.FocalLengthIn35mmFilm: 24}
    metadata = _selfie_exif(photo(600, 800, exif=exif))
    assert _is_selfie(metadata, face, 500)
    assert not _is_selfie(metadata, face, 600)


def test_front_checks_warn_about_mouth_and_selfie_and_reject_closed_eyes():
    face = Face(100, 100, 200, 220, (140, 160, 260, 160, 200, 210))
    prep, _ = preparer(face, long_side=400, measure=lambda image, face: landmarks(mouth_gap=16))
    exif = Image.Exif()
    exif[ExifTags.Base.LensModel] = 'Front camera'
    content = photo(400, 400, exif=exif)
    assert prep.prepare(content, require_front=True).warnings == (MOUTH_OPEN, SELFIE)
    assert prep.prepare(content).warnings == ()
    prep, _ = preparer(face, long_side=400, measure=lambda image, face: landmarks(eye_gap=0))
    with pytest.raises(PhotoRejected, match=EYES_CLOSED):
        prep.prepare(content, require_front=True)


def test_pair_checks_each_face_for_blur_closed_eyes_and_warnings():
    left = Face(50, 100, 200, 220, (90, 160, 210, 160, 150, 210))
    right = Face(350, 100, 200, 220, (390, 160, 510, 160, 450, 210))
    image = Image.new('RGB', (600, 400), 'white')
    texture(image, (50, 100, 250, 320))
    prep, _ = preparer(left, right, long_side=600)
    with pytest.raises(PhotoRejected, match=PAIR_FACE_TOO_SMALL):
        prep.prepare_pair(encoded(image))
    texture(image, (350, 100, 550, 320))
    prep, _ = preparer(left, right, long_side=600,
                       measure=lambda image, face: landmarks(eye_gap=0 if face == right else 6))
    with pytest.raises(PhotoRejected, match=PAIR_EYES_CLOSED):
        prep.prepare_pair(encoded(image))
    prep, _ = preparer(left, right, long_side=600,
                       measure=lambda image, face: landmarks(mouth_gap=16 if face == right else 2))
    exif = Image.Exif()
    exif[ExifTags.Base.LensModel] = 'Front camera'
    assert [p.warnings for p in prep.prepare_pair(encoded(image, exif=exif))] == [(SELFIE,), (MOUTH_OPEN, SELFIE)]


@pytest.mark.parametrize('eye_drop, expected_drop', [(40, 0), (2, 2), (85, 85)])
def test_roll_correction_levels_eyes_before_cropping(eye_drop, expected_drop):
    image = Image.new('RGB', (720, 640), 'white')
    texture(image, (240, 160, 480, 450))
    eye_y = 230 + eye_drop
    draw = ImageDraw.Draw(image)
    draw.ellipse((295, 225, 305, 235), fill='red')
    draw.ellipse((415, eye_y - 5, 425, eye_y + 5), fill='blue')
    prep, _ = preparer(Face(240, 160, 240, 290, (300, 230, 420, eye_y, 350, 290)), long_side=720)
    result = np.asarray(Image.open(io.BytesIO(prep.prepare(encoded(image)).content)))
    red_y = np.where((result[:, :, 0] > 160) & (result[:, :, 2] < 100))[0].mean()
    blue_y = np.where((result[:, :, 2] > 160) & (result[:, :, 0] < 100))[0].mean()
    assert blue_y - red_y == pytest.approx(expected_drop, abs=1)


def test_front_pose_checks_a_tighter_crop_at_a_second_detection_scale():
    seen = []

    def detect(image):
        seen.append(max(image.size))
        return [Face(100, 100, 200, 220, (140, 160, 260, 160, 200, 210))] if max(image.size) == 960 else []

    assert FacePhotoPreparer(detect).front_pose(photo(1000, 1500)) == 'front'
    assert seen == [1280, 960]


def test_missing_landmark_model_returns_install_hint(app_factory, tmp_path):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        landmarker = FaceLandmarker(tmp_path / '2dfan4.onnx')
        app.state.photo_preparer = FacePhotoPreparer(
            lambda image: [Face(100, 100, 200, 220, (140, 160, 260, 160, 200, 210))], landmarks=landmarker.landmarks)
        response = client.post(f"/api/projects/{project['id']}/images", data={'person': 'a'},
                               files={'file': ('a.jpg', photo(400, 400), 'image/jpeg')})
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'photo_prep_model_unavailable'
        assert 'README' in response.json()['detail']['message']


def _grey_photo(face_value: int, rest_value: int = 255) -> tuple[Image.Image, Face]:
    array = np.full((400, 300, 3), rest_value, np.uint8)
    array[100:300, 75:225] = face_value
    return Image.fromarray(array), Face(75, 100, 150, 200)


def test_a_dark_face_is_lifted_by_one_curve_that_keeps_white_white():
    """V7.277: a backlit upload is lifted before the makeup edit, so the edit does not brighten it twice."""
    image, face = _grey_photo(95)  # L* about 40
    assert face_lightness(image, face) < DARK_FACE_L
    lifted = lift_dark_face(image, face)
    assert lifted is not None and abs(face_lightness(lifted, face) - TARGET_FACE_L) < 1
    assert np.asarray(lifted)[0, 0].tolist() == [255, 255, 255]  # nothing new is blown out
    assert lifted.size == image.size


def test_a_face_that_is_not_dark_is_left_as_it_is():
    image, face = _grey_photo(170)  # L* about 69
    assert lift_dark_face(image, face) is None
