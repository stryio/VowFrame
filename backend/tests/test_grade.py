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
        graded_pixels = np.asarray(graded).astype(int)
        assert np.abs(graded_pixels - np.asarray(picture).astype(int)).mean() < 40


def test_optional_grade_settings_are_preserved():
    city = GRADE_BY_ID['city_reference']
    assert (city.file, city.strength, city.highlight_warmth_reduction) == ('city_reference.npy', 0.75, 0.0)
    city_soft = GRADE_BY_ID['city_soft']
    assert (city_soft.file, city_soft.strength) == ('city_portra400.npy', 0.4)


@pytest.mark.parametrize(('style_id', 'expected_grade'), [
    ('city_story', 'city_soft'),
    ('chinese_celebration', 'xijia_velvet'),
    ('forest_film', 'forest_green'),
    ('french_couture', 'french_soft'),
])
def test_a_default_grade_is_a_new_version_made_without_any_model(app_factory, style_id, expected_grade):
    generator = ScriptedGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        assert [option['id'] for option in client.get('/api/grades').json()] == [
            'french_soft', 'city_reference', 'city_soft', 'xijia_velvet', 'xijia_portra',
            'forest_green', 'lawn_green', 'korean_clear',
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
        for request_id, grade in (('first', 'xijia_velvet'), ('second', None), ('third', 'city_reference')):
            response = client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': request_id, 'grade': grade})
            wait_batch(client, response.json()['id'])
            current = client.get(f"/api/projects/{project['id']}").json()['previews'][0]['current_version']
            assert current['regenerate_mode'] == 'grade' and current['source_version_id'] == ungraded
        with app.state.db.connect() as conn:
            grades = [json.loads(row[0])['grade'] for row in conn.execute(
                "SELECT model_config_snapshot FROM generation_tasks WHERE regenerate_mode='grade' ORDER BY created_at")]
        assert grades == ['xijia_velvet', 'french_soft', 'city_reference']


def test_every_grade_is_accepted_by_the_api_schema():
    # V7.275: forest_green and lawn_green were in GRADES but not in GradeId, so picking them returned 422.
    import typing
    from app.schemas import GradeId
    assert {grade.id for grade in GRADES} == set(typing.get_args(GradeId))
