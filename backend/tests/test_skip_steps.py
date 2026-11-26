"""Skipping a styling step (V7.126): a person who sends a photo already made up or styled can skip the makeup
(retouch) step, the hair step, or both. A skipped step is the photo before it, used as it is: no edit, nothing paid,
ready at once and selected as the user's choice, never picked by likeness."""

from conftest import PNG, ScriptedGenerator, create_project, preview_batch, uploaded_ids, wait_until
from test_makeups import detail, make_makeups, makeup_state


def skip_makeup(client, project_id, person='a', style_id='city_story', status=201):
    response = client.post(f'/api/projects/{project_id}/makeups/skip', json={'person': person, 'style_id': style_id})
    assert response.status_code == status, response.text
    return response.json()


def skip_hair(client, project_id, person='a', style_id='city_story', status=201):
    response = client.post(f'/api/projects/{project_id}/looks/skip', json={'person': person, 'style_id': style_id})
    assert response.status_code == status, response.text
    return response.json()


def asset_bytes(app, asset_id):
    from app.storage import asset_path
    with app.state.db.connect() as conn:
        row = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
    return asset_path(app.state.config, row['file_path']).read_bytes()


def test_skipping_the_makeup_uses_the_uploaded_photo_without_an_edit(app_factory):
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        project = create_project(client)
        upload = project['person_a']['asset_id']
        # The groom's retouched photo serves every style, as when it is made.
        response = client.post(f"/api/projects/{project['id']}/makeups/skip", json={'person': 'b', 'style_id': 'city_story'})
        assert response.status_code == 422 and response.json()['detail']['code'] == 'invalid_style'
        skipped = skip_makeup(client, project['id'])
        assert (skipped['status'], skipped['skipped'], skipped['selected_by'], skipped['usable']) == ('ready', True, 'user', True)
        assert skipped['asset_id'] != upload and asset_bytes(app, skipped['asset_id']) == asset_bytes(app, upload)
        assert uploaded_ids(app, [skipped['asset_id']]) == [upload]
        assert app.state.stylist.calls == []
        # Asking again gives the same one.
        again = skip_makeup(client, project['id'], status=200)
        assert again['id'] == skipped['id'] and len(makeup_state(client, project['id'])) == 1
        groom = skip_makeup(client, project['id'], person='b', style_id=None)
        assert (groom['role'], groom['skipped'], groom['selected']) == ('groom', True, True)


def test_a_skipped_makeup_is_never_picked_by_likeness(app_factory):
    from app.styling import auto_select_makeup
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        project = create_project(client)
        [made] = make_makeups(client, project['id'], 1)
        skipped = skip_makeup(client, project['id'])
        state = makeup_state(client, project['id'])
        assert (state[made]['selected'], state[skipped['id']]['selected_by']) == (False, 'user')
        # Were it ranked, the photo itself would always be the most similar.
        with app.state.db.connect(write=True) as conn:
            conn.execute("UPDATE makeups SET selected_by='auto',face_score=0.99 WHERE id=?", (skipped['id'],))
            conn.execute('UPDATE makeups SET face_score=0.5 WHERE id=?', (made,))
            row = conn.execute('SELECT * FROM makeups WHERE id=?', (made,)).fetchone()
            auto_select_makeup(conn, conn.execute('SELECT * FROM projects WHERE id=?', (project['id'],)).fetchone(), row)
        assert makeup_state(client, project['id'])[made]['selected_by'] == 'auto'
        # Deleting the user's skip selects a made one, not another skip.
        assert client.post(f"/api/makeups/{skipped['id']}/select").status_code == 200
        assert client.delete(f"/api/makeups/{skipped['id']}").status_code == 204
        assert makeup_state(client, project['id'])[made]['selected_by'] == 'auto'


def test_skipping_the_hair_makes_the_selected_makeup_the_look(app_factory):
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        project = create_project(client)
        response = client.post(f"/api/projects/{project['id']}/looks/skip", json={'person': 'a', 'style_id': 'city_story'})
        assert response.status_code == 409 and response.json()['detail']['code'] == 'makeup_required'
        [made] = make_makeups(client, project['id'], 1)
        calls = len(app.state.stylist.calls)
        look = skip_hair(client, project['id'])
        makeup = makeup_state(client, project['id'])[made]
        assert (look['status'], look['hair_skipped'], look['makeup_skipped'], look['hairstyle_name']) == ('ready', True, False, '未改发型')
        assert (look['selected_by'], look['makeup_id'], look['makeup_asset_id']) == ('user', made, makeup['asset_id'])
        assert asset_bytes(app, look['asset_id']) == asset_bytes(app, makeup['asset_id'])
        assert uploaded_ids(app, [look['asset_id']]) == [project['person_a']['asset_id']]
        assert len(app.state.stylist.calls) == calls
        assert detail(client, project['id'])['style_looks']['city_story']['bride'] == look['id']
        assert skip_hair(client, project['id'], status=200)['id'] == look['id']


def test_a_photo_used_as_it_is_keeps_its_own_makeup_in_the_side_look_and_the_shot(app_factory):
    from app.prompts import KEEP_OWN_MAKEUP, _OWN_MAKEUP_REMINDER
    with app_factory(generator=ScriptedGenerator(), concurrency=1) as (client, app):
        project = create_project(client)
        for person, style_id in (('a', 'city_story'), ('b', None)):
            skip_makeup(client, project['id'], person, style_id)
            look = skip_hair(client, project['id'], person, style_id)
            assert (look['makeup_skipped'], look['hair_skipped'], look['face_score']) == (True, True, None)
        bride = detail(client, project['id'])['style_looks']['city_story']['bride']
        assert app.state.stylist.calls == []
        # The side look keeps the side photo's makeup instead of painting the style's.
        client.post(f"/api/projects/{project['id']}/images", data={'person': 'a', 'angle': 'left'},
                    files={'file': ('a-left.png', PNG, 'image/png')})
        assert client.post(f'/api/looks/{bride}/side-looks').status_code == 201
        wait_until(lambda: detail(client, project['id'])['side_looks'], lambda sides: len(sides) == 1 and sides[0]['status'] == 'ready')
        side_prompt = app.state.stylist.calls[-1][1]
        assert KEEP_OWN_MAKEUP['bride'] in side_prompt and '新娘妆色' not in side_prompt
        # The sample is shot from the uploaded photos and names no style makeup.
        preview_batch(client, project['id'], style_ids=['city_story'])
        with app.state.db.connect() as conn:
            task = conn.execute('SELECT prompt,reference_image_ids FROM generation_tasks WHERE project_id=?', (project['id'],)).fetchone()
        assert _OWN_MAKEUP_REMINDER in task['prompt'] and '新娘妆色' not in task['prompt']
        import json
        references = json.loads(task['reference_image_ids'])
        assert uploaded_ids(app, references[:2]) == [project['person_a']['asset_id'], project['person_b']['asset_id']]


def test_hair_made_on_a_skipped_makeup_is_a_hair_edit_of_the_uploaded_photo(app_factory):
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        project = create_project(client)
        skip_makeup(client, project['id'])
        response = client.post(f"/api/projects/{project['id']}/looks", json={
            'client_request_id': 'hair', 'person': 'a', 'style_id': 'city_story', 'items': [{'hairstyle_id': 'low_bun'}]})
        assert response.status_code == 201, response.text
        look_id = response.json()[0]['id']
        look = wait_until(lambda: next(item for item in detail(client, project['id'])['looks'] if item['id'] == look_id),
                          lambda item: item['status'] == 'ready')
        [(images, prompt, _aspect)] = app.state.stylist.calls
        assert 'Hairstyle: A low bun' in prompt and look['makeup_skipped'] is True and look['hair_skipped'] is False
        assert 'background to a uniform light grey studio backdrop' in prompt
        assert uploaded_ids(app, [look['makeup_asset_id']]) == [project['person_a']['asset_id']]


def test_a_look_that_skips_the_hair_takes_both_models_scores_from_its_makeup(app_factory):
    # The UI shows one model's score (Settings face_score_model); the copy used to carry ArcFace only, so a
    # look on LVFace showed no score and nothing ever filled it in.
    from test_face_swap import ScriptedFaceSwapper
    with app_factory(generator=ScriptedGenerator(), face_swapper=ScriptedFaceSwapper()) as (client, _app):
        project = create_project(client)
        [made] = make_makeups(client, project['id'], 1)
        wait_until(lambda: makeup_state(client, project['id'])[made],
                   lambda item: item['face_score'] is not None and item['lvface_face_score'] is not None)
        look = skip_hair(client, project['id'])
        assert (look['face_score'], look['lvface_face_score']) == (0.55, 0.46)
        assert (look['makeup_face_score'], look['lvface_makeup_face_score']) == (0.55, 0.46)


def test_a_look_that_skipped_the_hair_before_its_makeup_was_scored_gets_the_score_later(app_factory):
    from test_face_swap import ScriptedFaceSwapper
    swapper = ScriptedFaceSwapper()
    with app_factory(generator=ScriptedGenerator(), face_swapper=swapper) as (client, app):
        project = create_project(client)
        [made] = make_makeups(client, project['id'], 1)
        wait_until(lambda: makeup_state(client, project['id'])[made], lambda item: item['face_score'] is not None)
        with app.state.db.connect(write=True) as conn:
            conn.execute('UPDATE makeups SET face_score=NULL,lvface_face_score=NULL WHERE id=?', (made,))
        look = skip_hair(client, project['id'])
        assert (look['face_score'], look['lvface_face_score']) == (None, None)
        with app.state.db.connect(write=True) as conn:
            app.state.task_manager._queue_face_score(conn, 'makeups', made)
        done = wait_until(lambda: next(item for item in detail(client, project['id'])['looks'] if item['id'] == look['id']),
                          lambda item: item['face_score'] is not None and item['lvface_face_score'] is not None)
        assert (done['face_score'], done['lvface_face_score']) == (0.55, 0.46)
