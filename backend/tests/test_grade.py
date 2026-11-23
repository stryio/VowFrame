"""V7.146: film-look colour grades of a finished picture, done locally with lookup tables."""
import json

import numpy as np
import pytest
from PIL import Image

from app.color_grade import GRADES, GRADE_BY_ID, LUT_DIR, grade_image
from conftest import ScriptedGenerator, create_project, preview_batch, wait_batch, wait_until


def _picture():
    rng = np.random.default_rng(3)
    return Image.fromarray(rng.integers(0, 256, size=(300, 200, 3)).astype(np.uint8), 'RGB')


def test_every_grade_has_its_table_and_only_changes_colours():
    picture = _picture()
    for grade in GRADES:
        assert (LUT_DIR / grade.file).is_file()
        graded = grade_image(picture, grade.id)
        assert graded.size == picture.size and graded.mode == 'RGB'
        assert grade_image(picture, grade.id).tobytes() == graded.tobytes()  # the same picture every time
    # A grade only moves colours toward a look; it never turns the picture into something else.
    ektar = np.asarray(grade_image(picture, 'ektar')).astype(int)
    assert np.abs(ektar - np.asarray(picture).astype(int)).mean() < 40


def test_optional_grade_settings_are_preserved():
    assert GRADE_BY_ID['cool'].strength == 0.6
    city = GRADE_BY_ID['city_reference']
    assert (city.file, city.strength, city.highlight_warmth_reduction) == ('city_reference.npy', 0.75, 0.0)
    city_soft = GRADE_BY_ID['city_soft']
    assert (city_soft.file, city_soft.strength) == ('city_portra400.npy', 0.4)


def test_french_reference_grade_keeps_the_portra_base_with_a_small_highlight_adjustment():
    picture = Image.new('RGB', (4, 1))
    picture.putdata([(246, 237, 223), (217, 174, 142), (125, 98, 81), (183, 108, 77)])
    base_grade, reference_grade = GRADE_BY_ID['french_portra'], GRADE_BY_ID['french_reference']
    assert (base_grade.file, base_grade.strength) == (reference_grade.file, reference_grade.strength)
    base = np.asarray(grade_image(picture, base_grade.id), dtype=int)
    reference = np.asarray(grade_image(picture, reference_grade.id), dtype=int)
    np.testing.assert_array_equal(reference[:, 1:], base[:, 1:])
    base_white, reference_white = base[0, 0], reference[0, 0]
    assert 0 < reference_white[0] - reference_white[2] < base_white[0] - base_white[2]
    assert np.abs(reference_white - base_white).max() <= 3


@pytest.mark.parametrize(('style_id', 'expected_grade'), [
    ('city_story', 'city_soft'),
    ('chinese_celebration', 'xijia_velvet'),
    ('forest_film', 'xijia_velvet'),
    ('french_couture', 'french_soft'),
])
def test_a_default_grade_is_a_new_version_made_without_any_model(app_factory, style_id, expected_grade):
    generator = ScriptedGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        assert [option['id'] for option in client.get('/api/grades').json()] == [
            'ektar', 'portra', 'cool', 'portra_pushed', 'french_portra', 'french_reference', 'french_soft',
            'city_portra', 'city_reference', 'city_soft', 'xijia_velvet', 'xijia_portra',
        ]
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=[style_id])['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        original = slot['current_version']['id']
        calls = len(generator.calls)
        response = client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': 'grade'})
        assert response.status_code == 201, response.text
        wait_batch(client, response.json()['id'])
        assert len(generator.calls) == calls  # no image model was asked
        current = wait_until(lambda: client.get(f"/api/projects/{project['id']}").json()['previews'][0],
                             lambda slot: slot['current_version']['version_number'] == 2)['current_version']
        assert current['regenerate_mode'] == 'grade' and current['source_version_id'] == original
        with app.state.db.connect() as conn:
            task = conn.execute("SELECT * FROM generation_tasks WHERE regenerate_mode='grade'").fetchone()
            # A grade is never followed by an automatic face fix: it is a colour step, not a new shot.
            follow_ups = conn.execute("SELECT COUNT(*) FROM generation_tasks WHERE regenerate_mode IN ('face_fix','face_swap')").fetchone()[0]
        assert json.loads(task['model_config_snapshot'])['grade'] == expected_grade
        assert follow_ups == 0
        assert client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': 'bad', 'grade': 'nope'}).status_code == 422


def test_a_second_grade_starts_again_from_the_picture_before_the_grades(app_factory):
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, app):
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['french_couture'])['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        ungraded = slot['current_version']['id']
        for request_id, grade in (('first', 'xijia_velvet'), ('second', None), ('third', 'cool')):
            response = client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': request_id, 'grade': grade})
            wait_batch(client, response.json()['id'])
            current = client.get(f"/api/projects/{project['id']}").json()['previews'][0]['current_version']
            assert current['regenerate_mode'] == 'grade' and current['source_version_id'] == ungraded
        with app.state.db.connect() as conn:
            grades = [json.loads(row[0])['grade'] for row in conn.execute(
                "SELECT model_config_snapshot FROM generation_tasks WHERE regenerate_mode='grade' ORDER BY created_at")]
        assert grades == ['xijia_velvet', 'french_soft', 'cool']
