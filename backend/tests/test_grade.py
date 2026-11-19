"""V7.146: film-look colour grades of a finished picture, done locally with lookup tables."""
import json

import numpy as np
from PIL import Image

from app.color_grade import DEFAULT_GRADE, GRADES, GRADE_BY_ID, LUT_DIR, grade_image, style_grade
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


def test_the_style_chooses_the_grade_and_the_cool_one_is_at_sixty_percent():
    assert style_grade('korean_fresh') == 'cool' and GRADE_BY_ID['cool'].strength == 0.6
    assert style_grade('forest_film') == 'ektar' and 'portra_pushed' in GRADE_BY_ID
    assert style_grade('french_couture') == 'french_portra'  # V7.163
    assert style_grade('city_story') == 'city_portra'  # V7.166
    assert style_grade('chinese_celebration') == 'xijia_portra'  # V7.173
    assert style_grade('flower_house') == style_grade(None) == DEFAULT_GRADE == 'ektar'


def test_a_grade_is_a_new_version_made_without_any_model(app_factory):
    generator = ScriptedGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        assert [option['id'] for option in client.get('/api/grades').json()] == ['ektar', 'portra', 'cool', 'portra_pushed', 'french_portra', 'city_portra', 'xijia_velvet', 'xijia_portra']
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['city_story'])['id'])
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
        assert json.loads(task['model_config_snapshot'])['grade'] == 'city_portra'  # V7.166: 街拍's own grade
        assert follow_ups == 0
        assert client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': 'bad', 'grade': 'nope'}).status_code == 422


def test_a_second_grade_starts_again_from_the_picture_before_the_grades(app_factory):
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, app):
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['city_story'])['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        ungraded = slot['current_version']['id']
        for request_id, grade in (('first', 'ektar'), ('second', 'portra'), ('third', 'cool')):
            response = client.post(f"/api/slots/{slot['id']}/grade", json={'client_request_id': request_id, 'grade': grade})
            wait_batch(client, response.json()['id'])
            current = client.get(f"/api/projects/{project['id']}").json()['previews'][0]['current_version']
            assert current['regenerate_mode'] == 'grade' and current['source_version_id'] == ungraded
        with app.state.db.connect() as conn:
            grades = [json.loads(row[0])['grade'] for row in conn.execute(
                "SELECT model_config_snapshot FROM generation_tasks WHERE regenerate_mode='grade' ORDER BY created_at")]
        assert grades == ['ektar', 'portra', 'cool']
