"""2026-11-13, user: 每个步骤/阶段的修图模型都可以自定义选择. The makeup, the look (side looks too), the style art, the
AI face fix and the regional edit each have their own service and model in Settings, like the hand fix and the wash."""

from conftest import create_project, ensure_looks, wait_until

NANO, GPT26, PRO = 'gemini-nano-banana-2.1', 'gpt-image-2.6', 'gemini-3-pro-image'


def test_makeups_looks_and_style_art_use_their_own_model_and_service(app_factory):
    with app_factory(style_art='on') as (client, app):
        settings = client.patch('/api/settings', json={
            'makeup_model': NANO, 'look_provider': 'pptoken', 'look_model': GPT26, 'style_art_model': PRO}).json()
        assert (settings['makeup_model'], settings['look_provider'], settings['look_model'], settings['style_art_model']) == (
            NANO, 'pptoken', GPT26, PRO)
        project = create_project(client)
        ensure_looks(client, project['id'], ['city_story'])
        stylist = app.state.stylist
        # Makeups on the image service (no service named: it follows), looks on PPTOKEN.
        assert set(zip(stylist.models, stylist.providers)) == {(NANO, None), (GPT26, 'pptoken')}
        made = len(stylist.models)
        from app.rooms import default_room
        response = client.post('/api/style-arts/city_story/generate', params={'room': default_room('city_story')})
        assert response.status_code == 202, response.text
        wait_until(lambda: next(item for item in client.get('/api/style-arts').json() if item['style_id'] == 'city_story'),
                   lambda item: item['status'] in ('ready', 'failed'))
        assert set(stylist.models[made:]) == {PRO}


def test_a_step_falls_back_to_the_default_model_and_follows_a_service_change(app_factory):
    with app_factory() as (client, app):
        db = app.state.db
        assert db.get_edit_choice('makeup') == ('88api', 'gpt-image-2')   # nothing chosen: the default model
        client.patch('/api/settings', json={'makeup_model': NANO})
        # PPTOKEN has no Nano Banana: moving the makeup there drops the model, which then follows the default.
        settings = client.patch('/api/settings', json={'makeup_provider': 'pptoken'}).json()
        assert (settings['makeup_provider'], settings['makeup_model']) == ('pptoken', None)
        assert client.patch('/api/settings', json={'look_provider': 'pptoken', 'look_model': PRO}).status_code == 422


def test_the_regional_edit_model_must_be_one_that_can_edit_regions(app_factory):
    with app_factory() as (client, app):
        assert client.patch('/api/settings', json={'regional_model': 'gpt-image-2'}).status_code == 422
        assert client.patch('/api/settings', json={'regional_model': PRO}).status_code == 422
        settings = client.patch('/api/settings', json={'regional_model': NANO}).json()
        assert settings['regional_model'] == NANO


def test_previews_and_photos_use_their_own_service_and_model(app_factory):
    """2026-11-18, user: 我肯定希望样片和成片的选项也分开啊？不然我改了生图服务，那其他都改了？"""
    from conftest import ScriptedGenerator, create_director_photo_batch, preview_batch, wait_batch
    generator = ScriptedGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        settings = client.patch('/api/settings', json={
            'preview_provider': 'pptoken', 'preview_model': GPT26, 'photo_provider': '88api', 'photo_model': NANO}).json()
        assert (settings['preview_provider'], settings['preview_model'], settings['photo_provider'], settings['photo_model']) == (
            'pptoken', GPT26, '88api', NANO)
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['city_story'])['id'])
        assert set(zip(generator.models, generator.providers)) == {(GPT26, 'pptoken')}
        # The image service moves; the photos keep the service and model they were given.
        client.patch('/api/settings', json={'image_provider': 'pptoken'})
        preview = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        batch = create_director_photo_batch(client, project['id'], preview['id'], request_id='photos', count=4)
        assert batch.status_code == 201, batch.text
        wait_batch(client, batch.json()['id'])
        assert set(zip(generator.models[1:], generator.providers[1:])) == {(NANO, '88api')}
        # A model the step's service does not offer is refused.
        refused = client.post(f"/api/projects/{project['id']}/previews", json={
            'client_request_id': 'refused', 'style_ids': ['city_story'], 'model': NANO})
        assert refused.status_code == 422


def test_a_redo_goes_to_the_slot_kinds_service_now(app_factory):
    from conftest import ScriptedGenerator, preview_batch, wait_batch
    generator = ScriptedGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['city_story'])['id'])
        assert generator.providers == ['88api']
        client.patch('/api/settings', json={'preview_provider': 'pptoken', 'preview_model': GPT26})
        preview = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        response = client.post(f"/api/slots/{preview['id']}/regenerate", json={'client_request_id': 'redo', 'mode': 'same'})
        assert response.status_code == 201, response.text
        wait_batch(client, response.json()['id'])
        # The source's model (PPTOKEN offers it too), sent to the preview's service as Settings has it now.
        assert (generator.models[-1], generator.providers[-1]) == ('gpt-image-2', 'pptoken')


def test_photo_prompt_language_can_switch_in_both_directions(app_factory, monkeypatch):
    from conftest import ScriptedGenerator, create_director_photo_batch, preview_batch, wait_batch

    generator = ScriptedGenerator()
    translations = []

    def translate(prompt):
        translations.append(prompt)
        return f'English photo prompt {len(translations)}'

    with app_factory(generator=generator, concurrency=1) as (client, app):
        assert client.get('/api/settings').json()['photo_prompt_language'] == 'zh'
        assert client.patch('/api/settings', json={'photo_prompt_language': 'en'}).json()['photo_prompt_language'] == 'en'
        project = create_project(client)
        ensure_looks(client, project['id'], ['city_story'])
        monkeypatch.setattr(app.state.director, 'translate_image_prompt', translate)
        wait_batch(client, preview_batch(client, project['id'], style_ids=['city_story'])['id'])
        assert [call[1] for call in generator.calls] == ['English photo prompt 1']
        preview = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        response = create_director_photo_batch(client, project['id'], preview['id'], request_id='language', count=4)
        assert response.status_code == 201, response.text
        batch_id = response.json()['id']
        wait_batch(client, batch_id)
        assert [call[1] for call in generator.calls[1:]] == [f'English photo prompt {number}' for number in range(2, 6)]

        with app.state.db.connect() as conn:
            first = conn.execute('SELECT * FROM generation_tasks WHERE batch_id=? AND prompt=?', (batch_id, translations[1])).fetchone()
        slot_id = first['target_slot_id']
        for language, expected in (('en', 'English photo prompt 2'), ('zh', translations[1])):
            assert client.patch('/api/settings', json={'photo_prompt_language': language}).status_code == 200
            response = client.post(f'/api/slots/{slot_id}/regenerate', json={'client_request_id': f'redo-{language}', 'mode': 'same'})
            assert response.status_code == 201, response.text
            wait_batch(client, response.json()['id'])
            assert generator.calls[-1][1] == expected
            assert len(translations) == 5

        response = client.post(f"/api/slots/{preview['id']}/regenerate", json={'client_request_id': 'redo-preview', 'mode': 'same'})
        assert response.status_code == 201, response.text
        wait_batch(client, response.json()['id'])
        assert generator.calls[-1][1] == translations[0]
        assert len(translations) == 5


def test_styling_can_translate_makeup_hair_and_side_looks_independently(app_factory, monkeypatch):
    from app.prompts import compose_groom_hair_prompt
    from conftest import PNG

    def translate(prompt, target_language='en'):
        return f'English styling: {prompt}' if target_language == 'en' else f'中文造型：{prompt}'

    with app_factory(concurrency=1) as (client, app):
        monkeypatch.setattr(app.state.director, 'translate_image_prompt', translate)
        stylist = app.state.stylist
        assert client.patch('/api/settings', json={'styling_prompt_language': 'default'}).status_code == 422
        for language in ('en', 'zh'):
            settings = client.patch('/api/settings', json={'styling_prompt_language': language}).json()
            assert (settings['photo_prompt_language'], settings['style_art_prompt_language']) == ('zh', 'zh')
            project_id = create_project(client)['id']
            first_call = len(stylist.calls)
            project = ensure_looks(client, project_id, ['city_story'])
            groom_look = project['style_looks']['city_story']['groom']
            assert client.post(f'/api/projects/{project_id}/images', data={'person': 'b', 'angle': 'left'},
                               files={'file': ('left.png', PNG, 'image/png')}).status_code == 200
            response = client.post(f'/api/looks/{groom_look}/side-looks')
            assert response.status_code == 201, response.text
            wait_until(lambda: client.get(f'/api/projects/{project_id}').json()['side_looks'],
                       lambda sides: sides and sides[0]['status'] == 'ready')
            makeup, hair, side = stylist.calls[first_call][1], stylist.calls[first_call + 1][1], stylist.calls[-1][1]
            assert makeup.startswith('English styling: ') == (language == 'en')
            original_hair = compose_groom_hair_prompt('keep')
            assert hair == (f'中文造型：{original_hair}' if language == 'zh' else original_hair)
            assert side.startswith('English styling: ' if language == 'en' else '中文造型：')
