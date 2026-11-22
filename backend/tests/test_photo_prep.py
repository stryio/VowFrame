"""Upload checks and head-and-shoulders cropping (app/photo_prep.py)."""

import io

import pytest
from PIL import Image

from app.photo_prep import (FACE_TOO_SMALL, FRONT_PHOTO_REQUIRED, NO_FACE, OUTPUT_LONG_SIDE, PAIR_FACE_TOO_SMALL,
                            PAIR_FRONT_PHOTOS_REQUIRED, PAIR_MORE_PEOPLE, PAIR_NOT_TWO, PAIR_OVERLAP, SEVERAL_PEOPLE,
                            Face, FacePhotoPreparer, PhotoRejected, _head_and_shoulders)
from conftest import create_project


def photo(width=3000, height=4000, mode='RGB') -> bytes:
    output = io.BytesIO()
    Image.new(mode, (width, height), 'white').save(output, 'PNG' if 'A' in mode else 'JPEG')
    return output.getvalue()


def preparer(*faces_in_photo_pixels, long_side=4000):
    """Faces are given in photo pixels; the detector sees a copy reduced to 1280 px on the long side."""
    scale = min(1.0, 1280 / long_side)
    seen = []

    def detect(image):
        seen.append(image.size)
        return [Face(face.x * scale, face.y * scale, face.width * scale, face.height * scale,
                     tuple(value * scale for value in face.eyes_and_nose)) for face in faces_in_photo_pixels]

    return FacePhotoPreparer(detect), seen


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
    result = Image.open(io.BytesIO(prep.prepare(photo())))
    assert seen == [(960, 1280)]  # detection runs on a reduced copy
    # 3 face widths wide; 0.7 face heights above the face and 1.3 below it.
    assert result.size == (1200, 1500)
    assert result.format == 'JPEG'


def test_crop_is_clipped_to_the_photo_and_never_padded():
    assert _head_and_shoulders(Face(50, 40, 400, 500), (1000, 1000)) == (0, 0, 850, 1000)


def test_large_crops_are_reduced_and_transparent_photos_stay_png():
    prep, _ = preparer(Face(1000, 1000, 2000, 2400), long_side=6000)
    result = Image.open(io.BytesIO(prep.prepare(photo(4000, 6000, 'RGBA'))))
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
    assert Image.open(io.BytesIO(prep.prepare(photo()))).size == (1200, 1500)


def test_the_bundled_face_detector_loads_and_finds_no_face_in_a_blank_photo():
    with pytest.raises(PhotoRejected) as raised:
        FacePhotoPreparer().prepare(photo(800, 1000))
    assert raised.value.message == NO_FACE


def test_upload_stores_the_untouched_photo_and_uses_the_prepared_one(app_factory):
    with app_factory() as (client, app):
        project = create_project(client, upload=False)
        prepared = photo(600, 800)
        app.state.photo_preparer = type('Fixed', (), {'prepare': lambda self, content, **kwargs: prepared})()
        response = client.post(f"/api/projects/{project['id']}/images", data={'person': 'a'},
                               files={'file': ('a.jpg', photo(), 'image/jpeg')})
        assert response.status_code == 200, response.text
        asset_id = response.json()['person_a']['asset_id']
        with app.state.db.connect() as conn:
            asset = conn.execute('SELECT * FROM image_assets WHERE id=?', (asset_id,)).fetchone()
            upload = conn.execute('SELECT * FROM image_assets WHERE id=?', (asset['source_asset_id'],)).fetchone()
        assert asset['asset_type'] == 'original' and upload['asset_type'] == 'upload'
        assert client.get(f'/api/assets/{asset_id}').content == prepared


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
    output = io.BytesIO()
    image.save(output, 'PNG')
    # The right face is listed first: the order of detection does not decide who is left.
    right_face = Face(2200, 800, 400, 500, (2300, 960, 2500, 960, 2400, 1040))
    left_face = Face(1500, 900, 400, 500, (1600, 1060, 1800, 1060, 1750, 1140))
    prep, _ = preparer(right_face, left_face, long_side=4000)
    left, right = (Image.open(io.BytesIO(item)) for item in prep.prepare_pair(output.getvalue()))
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
        app.state.photo_preparer = type('Fixed', (), {'prepare_pair': lambda self, content: (left, right)})()
        response = client.post(f"/api/projects/{project['id']}/images/pair", files={'file': ('pair.jpg', photo(), 'image/jpeg')})
        assert response.status_code == 200, response.text
        a, b = response.json()['person_a']['asset_id'], response.json()['person_b']['asset_id']
        assert client.get(f'/api/assets/{a}').content == left and client.get(f'/api/assets/{b}').content == right
        with app.state.db.connect() as conn:
            rows = [conn.execute('SELECT * FROM image_assets WHERE id=?', (asset_id,)).fetchone() for asset_id in (a, b)]
            upload = conn.execute('SELECT * FROM image_assets WHERE id=?', (rows[0]['source_asset_id'],)).fetchone()
        assert {row['asset_type'] for row in rows} == {'original'} and rows[0]['source_asset_id'] == rows[1]['source_asset_id']
        assert upload['asset_type'] == 'upload'
        app.state.photo_preparer = FacePhotoPreparer(lambda image: [])
        response = client.post(f"/api/projects/{project['id']}/images/pair", files={'file': ('pair.jpg', photo(), 'image/jpeg')})
        assert response.json()['detail'] == {'code': 'unusable_photo', 'message': PAIR_NOT_TWO}
