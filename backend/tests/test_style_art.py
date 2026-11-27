"""The style art (V7.33): one shared picture per live style of its outfit, worn by no one, in its main scene."""

import io
import json
from math import floor
from pathlib import Path
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.generator import GeneratorError, OutcomeKind
from app.api88 import OPENAI_SIZES, Api88Generator
from app.prompts import (HAT_RULE, OUTFIT_BY_ID, STYLE_ART_COMBINE_PROMPT, STYLE_ART_TEXT, STYLE_BY_ID, STYLE_OUTFITS,
                         compose_moment_prompt, compose_preview_prompt, has_style_art, outfit_text, scene_from_prompt,
                         style_art_product_prompt, style_art_scene_prompt, style_art_version, uses_style_art)
from app.rooms import get_room
from conftest import (ScriptedGenerator, create_director_photo_batch, create_project, ensure_looks, preview_batch,
                      wait_batch, wait_until)

STYLE = 'city_story'
OUTFIT = STYLE_OUTFITS[STYLE][0]


def test_station_fusion_request_keeps_2k_size_and_the_selected_quality(tmp_path):
    import base64
    import json

    import httpx
    from app.config import Config

    received = []
    answer = io.BytesIO()
    Image.new('RGB', (2400, 1600)).save(answer, 'PNG')

    def handler(request):
        received.append((request.url.path, request.content))
        payload = {'data': [{'b64_json': base64.b64encode(answer.getvalue()).decode()}]}
        return httpx.Response(200, json=payload)

    config = Config(tmp_path / 'data', 1, '88api', 0, api_key='secret-key',
                    base_url='https://images.example')
    generator = Api88Generator(config, transport=httpx.MockTransport(handler))
    images = []
    for index in range(2):
        path = tmp_path / f'image-{index}.png'
        Image.new('RGB', (48, 32)).save(path)
        images.append(path)
    generator.generate_image(images, 'station fusion', 'gpt-image-2.6-sunburst', '3:2',
                              resolution='2K', quality='high')
    assert received[0][0] == '/v1/images/edits'
    body = received[0][1].decode(errors='replace')
    assert f'name="size"\r\n\r\n{OPENAI_SIZES["3:2"]["2K"]}' in body
    assert 'name="quality"\r\n\r\nhigh' in body


def test_old_style_art_rows_load_after_the_station_column_went_unused(tmp_path):
    from app.db import Database
    from app.style_art import current_style_art

    db = Database(tmp_path / 'legacy.sqlite3')
    db.initialize()
    with db.connect(write=True) as conn:
        conn.execute('ALTER TABLE style_arts DROP COLUMN station')
        conn.execute("INSERT INTO style_arts (id,style_id,outfit_id,art_version,status,model,created_at,aspect_ratio) "
                     "VALUES ('old',?,?,?,'ready','gpt-image-2','2026-11-23','4:3')",
                     (STYLE, OUTFIT, style_art_version(OUTFIT)))
    db.initialize()
    db.initialize()
    with db.connect() as conn:
        row = current_style_art(conn, STYLE, OUTFIT)
        assert row['id'] == 'old' and row['station'] is None


def test_placed_art_sends_the_room_and_the_outfit_to_seedream_when_configured(app_factory):
    from app.prompts import placed_art_combine_prompt
    from app.rooms import default_room, main_image

    style_id = 'korean_fresh'
    staging = get_room(style_id, default_room(style_id)).areas[0].staging
    combine_choice = ('ark', 'doubao-seedream-5-5-261028')
    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        settings = client.patch('/api/settings', json={
            'style_art_combine_provider': combine_choice[0], 'style_art_combine_model': combine_choice[1],
        })
        assert settings.status_code == 200, settings.text
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=[style_id])['id'], timeout=30)
        stylist = app.state.stylist
        [index] = [i for i, (_, prompt, _) in enumerate(stylist.calls) if prompt == placed_art_combine_prompt(staging, STYLE_OUTFITS[style_id][0])]
        scene, product = stylist.calls[index][0]
        with Image.open(scene) as picture, Image.open(main_image(style_id, default_room(style_id))) as room_picture:
            assert picture.size == room_picture.size
        assert product.is_file()
        assert (stylist.providers[index], stylist.models[index]) == combine_choice
        assert stylist.aspect_ratios[index] == '3:2' and stylist.resolutions[index] == '2K'
        assert staging in stylist.calls[index][1]
        with app.state.db.connect() as conn:
            art = conn.execute('SELECT * FROM style_arts').fetchone()
        assert art['aspect_ratio'] == '3:2' and art['model'] == combine_choice[1]


@pytest.fixture
def master_stylist(monkeypatch):
    stylist = ScriptedGenerator()
    generate = stylist.generate_image
    master = io.BytesIO()
    Image.new('RGB', (5056, 3392)).save(master, 'JPEG')

    def generate_image(*args, **kwargs):
        content = generate(*args, **kwargs)
        return master.getvalue() if kwargs.get('resolution') == '4K' else content

    monkeypatch.setattr(stylist, 'generate_image', generate_image)
    return stylist


def test_4k_group_keeps_the_master_but_sends_only_the_2k_reference_to_shots(app_factory, monkeypatch, master_stylist):
    from app import style_art
    from app.rooms import main_image

    style_id, outfit_id, room = 'korean_fresh', 'korean_fresh_satin_column', 'wildflower_gray'
    monkeypatch.setattr(style_art, 'OUTFIT_IMAGE_DIR', Path(style_art.__file__).parent / 'outfit_images')

    with app_factory(generator=ScriptedGenerator(), stylist=master_stylist, style_art='on') as (client, app):
        project = create_project(client)
        ensure_looks(client, project['id'], [style_id])

        def sample(room_id, outfit, request_id=None):
            response = client.post(f"/api/projects/{project['id']}/previews", json={
                'client_request_id': request_id or room_id + outfit, 'style_ids': [style_id], 'rooms': {style_id: room_id},
                'outfits': {style_id: outfit},
            })
            assert response.status_code == 201, response.text
            wait_batch(client, response.json()['id'], timeout=30)

        with monkeypatch.context() as legacy_settings:
            legacy_settings.setattr(style_art, 'PLACED_STYLE_ART_4K_GROUPS', set())
            sample(room, outfit_id, 'before-4k')
        old_task = shot_tasks(app, project['id'])[0]
        assert app.state.generator.calls[0][0][-1].name == 'art.jpg'

        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        [pending] = client.get(f"/api/slots/{slot['id']}/style-arts").json()
        assert pending['image_url'] is None
        style = next(item for item in client.get('/api/styles').json() if item['id'] == style_id)
        picked_room = next(item for item in style['rooms'] if item['id'] == room)
        assert set(picked_room['source_previews']) == {outfit_id}
        for kind, size in [('scene_url', (2328, 1552)), ('product_url', (4800, 3584))]:
            assert pending[kind] == picked_room['source_previews'][outfit_id][kind]
            preview = client.get(pending[kind])
            assert preview.status_code == 200
            with Image.open(io.BytesIO(preview.content)) as source:
                assert source.size == size
        assert next(item for item in style['rooms'] if item['id'] == 'wall_curtain')['source_previews'] == {}

        sample(room, outfit_id)
        shot = shot_tasks(app, project['id'])[-1]
        assert json.loads(shot['model_config_snapshot'])['style_art']['master_resolution'] == '4K'
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        photos = create_director_photo_batch(client, project['id'], slot['id'], request_id='photos')
        assert photos.status_code == 201, photos.text
        wait_batch(client, photos.json()['id'], timeout=30)

        stylist = app.state.stylist
        [combine_index] = [index for index, size in enumerate(stylist.resolutions) if size == '4K']
        scene, product = stylist.calls[combine_index][0]
        with Image.open(scene) as scene_image, Image.open(product) as product_image:
            assert scene_image.size == (2328, 1552)
            assert product_image.size == (4800, 3584)
        with app.state.db.connect() as conn:
            art = conn.execute("SELECT * FROM style_arts WHERE master_resolution='4K'").fetchone()
        served = client.get(f"/api/style-arts/{art['id']}/files/image")
        assert served.status_code == 200
        with Image.open(io.BytesIO(served.content)) as master:
            assert master.size == (5056, 3392)
        sent = app.state.generator.calls[1][0][-1]
        assert sent.name == 'art_2k.jpg'
        with Image.open(sent) as reference:
            assert reference.size == (2048, round(3392 * 2048 / 5056))
        assert all(sent in images for images, _, _ in app.state.generator.calls[1:])
        assert shot_tasks(app, project['id'])[0]['reference_image_ids'] == old_task['reference_image_ids']

        other_room = 'wall_curtain'
        sample(other_room, outfit_id)
        sample(room, 'korean_fresh_satin_peplum')
        with app.state.db.connect() as conn:
            legacy = conn.execute('SELECT * FROM style_arts WHERE master_resolution IS NULL ORDER BY created_at').fetchall()
        assert [(art['room_id'], art['outfit_id']) for art in legacy] == [
            (room, outfit_id), (other_room, outfit_id), (room, 'korean_fresh_satin_peplum'),
        ]
        assert all(art['shot_reference_path'] is None and art['discarded_at'] is None for art in legacy)
        with Image.open(app.state.config.data_dir / legacy[1]['product_path']) as product_image:
            assert product_image.size == (2048, 1536)
        assert stylist.resolutions.count('4K') == 1 and stylist.resolutions.count('2K') == 3
        assert main_image(style_id, room).name == '1_backdrop.jpg'


def test_source_edits_preserve_resolution_and_change_only_future_compositions(app_factory, monkeypatch, master_stylist):
    from app import style_art
    from app.storage import asset_path

    style_id, room, outfit_id = 'korean_fresh', 'wildflower_gray', 'korean_fresh_satin_column'
    monkeypatch.setattr(style_art, 'OUTFIT_IMAGE_DIR', Path(style_art.__file__).parent / 'outfit_images')
    base = f'/api/style-arts/sources/{style_id}/{room}/{outfit_id}'
    generator = ScriptedGenerator()
    with app_factory(generator=generator, stylist=master_stylist, style_art='on') as (client, app):
        project = create_project(client)
        ensure_looks(client, project['id'], [style_id])

        def sample(request_id, target_room=room):
            response = client.post(f"/api/projects/{project['id']}/previews", json={
                'client_request_id': request_id, 'style_ids': [style_id], 'rooms': {style_id: target_room},
                'outfits': {style_id: outfit_id},
            })
            assert response.status_code == 201, response.text
            wait_batch(client, response.json()['id'], timeout=30)
            return shot_tasks(app, project['id'])[-1]

        old = sample('before-edit')
        fixed = {}
        for kind, size in [('scene', (2328, 1552)), ('product', (4800, 3584))]:
            versions_url = f'{base}/{kind}/versions'
            original = client.get(f'{base}/{kind}').content
            mask = Image.new('RGBA', size)
            ImageDraw.Draw(mask).rectangle((100, 100, 220, 220), fill='red')
            markup = io.BytesIO()
            mask.save(markup, 'PNG')
            data = {'client_request_id': kind, 'source_version_id': 'original', 'prompt': '修正标记内的细节',
                    'model': 'gpt-image-2.6-flare', 'provider': '88api'}
            files = {'markup': ('crop.png', markup.getvalue(), 'image/png')}
            response = client.post(versions_url, data=data, files=files)
            assert response.status_code == 201, response.text
            version_id = response.json()['id']
            duplicate = client.post(versions_url, data=data, files=files)
            assert duplicate.status_code == 200 and duplicate.json()['id'] == version_id
            rows = wait_until(lambda: client.get(versions_url).json(),
                              lambda rows: rows[-1]['status'] not in ('waiting', 'running'), timeout=30)
            assert rows[-1]['status'] == 'ready', rows[-1]
            assert len(rows) == 2 and rows[0]['is_current'] and not rows[-1]['is_current']
            assert client.get(f'{base}/{kind}').content == original
            image = client.get(rows[-1]['image_url'])
            assert image.status_code == 200
            with Image.open(io.BytesIO(original)) as before, Image.open(io.BytesIO(image.content)) as after:
                assert after.size == size
                assert before.convert('RGB').crop((0, 0, 64, 64)).tobytes() == after.crop((0, 0, 64, 64)).tobytes()
            ordinary = f'/api/style-arts/sources/{style_id}/wall_curtain/{outfit_id}/{kind}/versions'
            assert client.put(f'{ordinary}/{version_id}/current').status_code == 404
            selected = client.put(f'{versions_url}/{version_id}/current')
            assert selected.status_code == 200 and selected.json()['image_url'] == rows[-1]['image_url']
            fixed[kind] = version_id

        new = sample('after-edit')
        snapshot = json.loads(new['model_config_snapshot'])['style_art']
        assert {kind: snapshot[f'{kind}_source_version_id'] for kind in fixed} == fixed
        with app.state.db.connect() as conn:
            art = conn.execute('SELECT * FROM style_arts WHERE scene_source_version_id=? AND product_source_version_id=?',
                               (fixed['scene'], fixed['product'])).fetchone()
            scene, product = (asset_path(app.state.config, art[f'{kind}_path']) for kind in ('scene', 'product'))
            assert [scene, product] in [paths for paths, _, _ in app.state.stylist.calls]
            assert scene.parent.name == fixed['scene'] and product.parent.name == fixed['product']
            with Image.open(asset_path(app.state.config, art['shot_reference_path'])) as reference:
                assert max(reference.size) == 2048
        other = sample('other-combination', 'wall_curtain')
        assert not any(key.endswith('_source_version_id') for key in json.loads(other['model_config_snapshot'])['style_art'])
        for kind in fixed:
            assert client.put(f'{base}/{kind}/versions/original/current').status_code == 200
        restored = sample('restored')
        assert restored['reference_image_ids'] == old['reference_image_ids']
        assert shot_tasks(app, project['id'])[0]['reference_image_ids'] == old['reference_image_ids']
        assert generator.resolutions.count('1K') == 2

def test_4k_group_rejects_a_smaller_model_result_instead_of_publishing_it():
    from app.task_manager import TaskManager

    output = io.BytesIO()
    Image.new('RGB', (2528, 1696)).save(output, 'JPEG')
    with pytest.raises(GeneratorError) as failure:
        TaskManager._master_shot_reference(output.getvalue())
    assert failure.value.error_code == 'style_art_master_too_small'


@pytest.fixture(autouse=True)
def _style_without_sets(monkeypatch, tmp_path):
    """V7.73: every style in use has sets now; the art made from a generated scene is checked on one without them,
    and without a shipped outfit picture, so all three steps are made."""
    from app import rooms, style_art
    monkeypatch.setitem(rooms.STYLE_ROOMS, STYLE, ())
    monkeypatch.setattr(style_art, 'OUTFIT_IMAGE_DIR', tmp_path)


def art_calls(stylist):
    """The stylist's requests that made style art: (step, images)."""
    steps = {style_art_product_prompt(OUTFIT): 'product', style_art_scene_prompt(STYLE): 'scene',
             STYLE_ART_COMBINE_PROMPT: 'combine'}
    return [(steps[prompt], images) for images, prompt, _ in stylist.calls if prompt in steps]


def shot_tasks(app, project_id):
    with app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM generation_tasks WHERE project_id=? AND regenerate_mode IS NULL ORDER BY created_at,rowid", (project_id,))]


def test_a_shot_prompt_from_the_art_names_the_picture_instead_of_the_clothes_and_the_place():
    prompt = compose_moment_prompt('french_couture', '两人看向镜头。', '3:4', scene=2, side_references=[('bride', 'left')],
                                   styled=True, outfit='french_flower_hat', art=True)
    identity, style = prompt.split('\n\n')[1:3]
    assert '第四张图是服饰和场景参考' in identity
    assert style.startswith('服装与风格：服装与场景以第四张图为准。') and HAT_RULE in style
    look, light = STYLE_ART_TEXT['french_couture']
    assert look not in prompt and light not in prompt
    assert style.endswith('场景：第四张图中的场景。具体布光以「镜头」段为准。')
    assert OUTFIT_BY_ID['french_flower_hat'].bride not in prompt and '雕花护墙板' not in style
    assert uses_style_art(prompt) and scene_from_prompt('french_couture', prompt) is None
    assert not uses_style_art(compose_preview_prompt('french_couture', '3:4', styled=True, outfit='french_flower_hat'))


def test_every_live_style_has_art_words_and_the_art_prompts_leave_out_people():
    for style_id, outfits in STYLE_OUTFITS.items():
        if style_id not in STYLE_ART_TEXT:
            continue
        product = style_art_product_prompt(outfits[0])
        assert '不改变造型照的发型' not in product and '没有任何人' in product
        # V7.109: on the looks' light gray, so white sheer gloves and veils keep their edges.
        assert '浅灰色纯色背景' in product and '纯白色背景' not in product
        assert STYLE_BY_ID[style_id]['variants'][0][1] in style_art_scene_prompt(style_id)


def test_the_first_sample_makes_the_art_and_later_shots_reuse_it(app_factory):
    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        project = create_project(client)
        batch = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, batch['id'])
        stylist = app.state.stylist
        # Three edits: the outfit on white and the empty scene from words, then the two together.
        steps = art_calls(stylist)
        assert [step for step, _ in steps] == ['product', 'scene', 'combine']
        assert steps[0][1] == steps[1][1] == [] and len(steps[2][1]) == 3
        task = shot_tasks(app, project['id'])[0]
        references, snapshot = json.loads(task['reference_image_ids']), json.loads(task['model_config_snapshot'])
        assert snapshot['style_art'] == {'style': STYLE, 'outfit': OUTFIT, 'version': style_art_version(OUTFIT)}
        assert snapshot['reference_slots'] == [['bride', 'front'], ['groom', 'front'], None]
        assert len(references) == 3 and uses_style_art(task['prompt'])
        # V7.41: the two looks go as one picture, so the art is the second.
        assert '第二张图是服饰和场景参考' in task['prompt'] and outfit_text(OUTFIT) not in task['prompt']
        # The art was sent with the shot, as this project's asset of the shared file.
        sent = app.state.generator.calls[0][0]
        assert len(sent) == 2 and 'style_art' in str(sent[1])

        # A set from the sample: the art is ready, so the tasks carry it from the start; nothing is made again.
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        response = create_director_photo_batch(client, project['id'], slot['id'], request_id='set', count=4)
        assert response.status_code == 201, response.text
        wait_batch(client, response.json()['id'])
        assert len(art_calls(stylist)) == 3
        photos = shot_tasks(app, project['id'])[1:]
        assert all(json.loads(item['reference_image_ids'])[-1] == references[2] for item in photos)

        # Another project shares the same art.
        other = create_project(client)
        batch = preview_batch(client, other['id'], request_id='other', style_ids=[STYLE])
        wait_batch(client, batch['id'])
        assert len(art_calls(stylist)) == 3


def test_samples_waiting_for_the_art_share_one_and_a_set_stays_in_one_scene_without_the_sample(app_factory):
    with app_factory(generator=ScriptedGenerator(), style_art='on', concurrency=3) as (client, app):
        client.patch('/api/settings', json={'batch_reference_mode': 'with_preview'})
        projects = [create_project(client) for _ in range(2)]
        batches = [preview_batch(client, project['id'], request_id=f'p{index}', style_ids=[STYLE])
                   for index, project in enumerate(projects)]
        for batch in batches:
            wait_batch(client, batch['id'])
        assert [step for step, _ in art_calls(app.state.stylist)] == ['product', 'scene', 'combine']
        slot = client.get(f"/api/projects/{projects[0]['id']}").json()['previews'][0]
        response = create_director_photo_batch(client, projects[0]['id'], slot['id'], request_id='set', count=4)
        assert response.status_code == 201, response.text
        for task in shot_tasks(app, projects[0]['id'])[1:]:
            snapshot = json.loads(task['model_config_snapshot'])
            # The art replaces the sample as a reference.
            assert len(json.loads(task['reference_image_ids'])) == 3 and snapshot['reference_slots'][-1] is None
            assert '风格参考' not in task['prompt'] and uses_style_art(task['prompt'])


def test_a_failed_art_fails_the_shot_and_the_next_try_keeps_the_finished_steps(app_factory):
    failing = GeneratorError(OutcomeKind.REJECTED, 'rejected')

    class FailCombine(ScriptedGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            if prompt == STYLE_ART_COMBINE_PROMPT and not getattr(self, 'failed', False):
                self.failed = True
                with self.lock:
                    self.calls.append((list(images), prompt, 0))
                raise failing
            return super().generate_image(images, prompt, model, aspect_ratio, **kwargs)

    stylist = FailCombine()
    with app_factory(generator=ScriptedGenerator(), stylist=stylist, style_art='on') as (client, app):
        project = create_project(client)
        batch = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, batch['id'], status='needs_attention')
        with app.state.db.connect() as conn:
            art = dict(conn.execute('SELECT * FROM style_arts').fetchone())
        assert art['status'] == 'failed' and art['product_path'] and art['scene_path'] and art['image_path'] is None
        assert app.state.generator.calls == []  # the paid shot was never sent
        # Trying the sample again only redoes the step that failed.
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        retry = client.post(f"/api/slots/{slot['id']}/regenerate", json={'client_request_id': 'again', 'mode': 'same'})
        assert retry.status_code == 201, retry.text
        wait_batch(client, retry.json()['id'])
        assert [step for step, _ in art_calls(stylist)] == ['product', 'scene', 'combine', 'combine']


def test_a_failed_placement_stops_before_image_composition(app_factory, monkeypatch):
    from app.director import DirectorFailed

    def fail_placement(scene, outfit, staging):
        raise DirectorFailed('AI 导演没有返回有效的服饰落点，请重试')

    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        monkeypatch.setattr(app.state.director, 'plan_style_art', fail_placement)
        project = create_project(client)
        batch = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, batch['id'], status='needs_attention')
        assert [step for step, _ in art_calls(app.state.stylist)] == ['product', 'scene']
        with app.state.db.connect() as conn:
            art = conn.execute('SELECT * FROM style_arts').fetchone()
        assert art['error_code'] == 'style_art_placement_failed'
        assert art['product_path'] and art['scene_path'] and not art['image_path']


def test_the_art_page_lists_live_styles_and_making_it_again_replaces_it_for_new_shots(app_factory):
    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        arts = client.get('/api/style-arts').json()
        assert {item['style_id'] for item in arts} == {style_id for style_id in STYLE_ART_TEXT if has_style_art(style_id)}
        entry = next(item for item in arts if item['style_id'] == STYLE)
        assert entry['status'] is None and entry['outfit_id'] == OUTFIT and entry['image_url'] is None

        assert client.post(f'/api/style-arts/{STYLE}/generate').status_code == 202
        first = wait_until(lambda: next(item for item in client.get('/api/style-arts').json() if item['style_id'] == STYLE),
                           lambda item: item['status'] == 'ready')
        assert first['in_use_id'] == first['id']
        for kind in ('product', 'scene', 'image'):
            assert client.get(first[f'{kind}_url']).status_code == 200
        assert client.post(f'/api/style-arts/{STYLE}/generate').status_code == 202
        second = wait_until(lambda: next(item for item in client.get('/api/style-arts').json() if item['style_id'] == STYLE),
                            lambda item: item['status'] == 'ready' and item['id'] != first['id'])
        assert second['in_use_id'] == second['id']
        assert len(art_calls(app.state.stylist)) == 6  # made again from scratch, not from the first one's steps
        assert client.post('/api/style-arts/retired_or_unknown/generate').status_code == 404


def test_with_the_setting_off_shots_are_made_as_before(app_factory):
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        assert client.get('/api/settings').json()['style_art_mode'] == 'off'
        project = create_project(client)
        batch = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, batch['id'])
        task = shot_tasks(app, project['id'])[0]
        assert 'style_art' not in json.loads(task['model_config_snapshot']) and not uses_style_art(task['prompt'])
        assert art_calls(app.state.stylist) == []
        assert client.patch('/api/settings', json={'style_art_mode': 'on'}).json()['style_art_mode'] == 'on'


def test_style_art_uses_the_selected_language_for_each_generated_step(app_factory, monkeypatch):
    prompts = [style_art_product_prompt(OUTFIT), style_art_scene_prompt(STYLE), STYLE_ART_COMBINE_PROMPT]
    translations = dict(zip(prompts, ('English outfit prompt', 'English scene prompt', 'English combine prompt')))
    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        monkeypatch.setattr(app.state.director, 'translate_image_prompt', lambda prompt: translations.get(prompt, 'English sample prompt'))
        assert client.patch('/api/settings', json={'style_art_prompt_language': 'en'}).status_code == 200
        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=[STYLE])['id'])
        assert [prompt for _, prompt, _ in app.state.stylist.calls if prompt in translations.values()] == list(translations.values())
        assert app.state.generator.calls[-1][1] == shot_tasks(app, project['id'])[0]['prompt']
        assert client.patch('/api/settings', json={'photo_prompt_language': 'en'}).status_code == 200

        def current_art():
            return next(item for item in client.get('/api/style-arts').json() if item['style_id'] == STYLE)

        for language, expected in (('zh', prompts), ('en', list(translations.values()))):
            prior_id = current_art()['id']
            settings = client.patch('/api/settings', json={'style_art_prompt_language': language}).json()
            assert settings['photo_prompt_language'] == 'en'
            assert client.post(f'/api/style-arts/{STYLE}/generate').status_code == 202
            wait_until(current_art, lambda item: item['status'] == 'ready' and item['id'] != prior_id)
            assert [prompt for _, prompt, _ in app.state.stylist.calls[-3:]] == expected


def test_style_art_combine_can_use_a_different_model_and_service(app_factory):
    with app_factory(generator=ScriptedGenerator(), style_art='on') as (client, app):
        source = ('pptoken', 'gpt-image-2.6-sunburst')
        combine = ('88api', 'gemini-nano-banana-2.1')
        assert client.patch('/api/settings', json={'style_art_provider': source[0], 'style_art_model': source[1]}).status_code == 200
        assert app.state.db.get_edit_choice('style_art_combine') == source
        assert client.patch('/api/settings', json={'style_art_combine_model': combine[1]}).status_code == 422
        settings = client.patch('/api/settings', json={'style_art_combine_provider': combine[0], 'style_art_combine_model': combine[1]})
        assert settings.status_code == 200, settings.text

        project = create_project(client)
        wait_batch(client, preview_batch(client, project['id'], style_ids=[STYLE])['id'])
        stylist = app.state.stylist
        assert list(zip(stylist.providers[-3:], stylist.models[-3:])) == [source, source, combine]
        assert '服饰整体在画面中大小适中。没有文字、水印和标记。' in stylist.calls[-1][1]

        def current_art():
            return next(item for item in client.get('/api/style-arts').json() if item['style_id'] == STYLE)

        first = current_art()
        assert first['model'] == combine[1]
        assert client.patch('/api/settings', json={'style_art_combine_provider': None, 'style_art_combine_model': None}).status_code == 200
        assert client.post(f'/api/style-arts/{STYLE}/generate').status_code == 202
        second = wait_until(current_art, lambda item: item['status'] == 'ready' and item['id'] != first['id'])
        assert second['model'] == source[1]
        assert list(zip(stylist.providers[-3:], stylist.models[-3:])) == [source] * 3
        assert stylist.calls[-1][1] == STYLE_ART_COMBINE_PROMPT


def test_an_art_being_made_when_the_backend_stops_is_marked_interrupted(app_factory, tmp_path):
    data_dir = tmp_path / 'restart'
    with app_factory(data_dir=data_dir) as (_client, app):
        with app.state.db.connect(write=True) as conn:
            conn.execute("INSERT INTO style_arts (id,style_id,outfit_id,art_version,status,model,created_at,aspect_ratio) "
                         "VALUES ('a1',?,?,?,'running','gpt-image-2','2026-11-04T00:00:00+00:00','4:3')", (STYLE, OUTFIT, style_art_version(OUTFIT)))
    with app_factory(data_dir=data_dir) as (client, _app):
        entry = next(item for item in client.get('/api/style-arts').json() if item['style_id'] == STYLE)
        assert entry['status'] == 'interrupted' and '可能已经扣费' in entry['error_message']


def test_boosting_likeness_makes_the_new_shot_from_the_art_and_same_replays_the_old_one(app_factory):
    with app_factory(generator=ScriptedGenerator()) as (client, app):
        project = create_project(client)
        batch = preview_batch(client, project['id'], style_ids=[STYLE])
        wait_batch(client, batch['id'])
        slot = client.get(f"/api/projects/{project['id']}").json()['previews'][0]
        # Made before the setting was turned on: replaying it keeps its two references.
        app.state.db.set_style_art_mode('on')
        same = client.post(f"/api/slots/{slot['id']}/regenerate", json={'client_request_id': 'same', 'mode': 'same'})
        wait_batch(client, same.json()['id'])
        boost = client.post(f"/api/slots/{slot['id']}/regenerate", json={'client_request_id': 'boost', 'mode': 'identity_boost'})
        assert boost.status_code == 201, boost.text
        wait_batch(client, boost.json()['id'])
        with app.state.db.connect() as conn:
            replay, boosted = [dict(row) for row in conn.execute(
                "SELECT * FROM generation_tasks WHERE regenerate_mode IN ('same','identity_boost') ORDER BY created_at")]
        first = shot_tasks(app, project['id'])[0]
        assert replay['reference_image_ids'] == first['reference_image_ids'] and not uses_style_art(replay['prompt'])
        assert len(json.loads(boosted['reference_image_ids'])) == 3 and uses_style_art(boosted['prompt'])
        assert '本次是加强长相的重新生成' in boosted['prompt']


def test_jpeg_copy_keeps_the_size_and_leaves_a_jpeg_as_it_is():
    """V7.143/V7.144: the style art's references and the art are full-size JPEG 100; a JPEG is not encoded again."""
    import io
    from PIL import Image
    from app.storage import jpeg_copy
    png = io.BytesIO()
    Image.new('RGB', (2304, 1728), (200, 180, 160)).save(png, 'PNG')
    copy = jpeg_copy(png.getvalue())
    with Image.open(io.BytesIO(copy)) as image:
        assert image.format == 'JPEG' and image.size == (2304, 1728)
    assert jpeg_copy(copy) == copy


def test_flower_house_arts_place_the_outfits_against_the_set():
    """V7.148: 花房 couples sit or stand right against the set in the references, and shots copy the art's placing."""
    from pathlib import Path
    from app.prompts import style_art_combine_prompt
    flower = style_art_combine_prompt('flower_house')
    assert '并排站在画面中央' not in flower and '靠前的花枝可以挡住一部分裙摆' in flower
    forest = style_art_combine_prompt('forest_film')
    # V7.268: the 森系胶片 exposure sentence goes in before 没有文字 (STYLE_ART_COMBINE_EXPOSURE).
    from app.prompts import STYLE_ART_COMBINE_EXPOSURE
    forest_tail = STYLE_ART_COMBINE_EXPOSURE['forest_film'][1]
    assert forest.startswith(STYLE_ART_COMBINE_PROMPT.replace('没有文字、水印和标记。', forest_tail + '没有文字、水印和标记。')
                             + '\n场景布局参考：')
    assert forest_tail in (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    assert '近乎墨黑的深绿色柏树' in forest and '场景站位要求' not in forest
    docs = (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    assert STYLE_ART_COMBINE_PROMPT in docs and flower.splitlines()[-1] in docs


def test_french_couture_arts_keep_the_scene_exposure():
    """V7.191: the combine lifted the darks of the 法式复古 scenes (茶桌 40% → 19%); its prompt now keeps them."""
    from pathlib import Path
    from app.prompts import style_art_combine_prompt
    from app.rooms import STYLE_ROOMS, room_image_version
    french = style_art_combine_prompt('french_couture')
    nano_pro = style_art_combine_prompt('french_couture', model_id='gemini-3-pro-image')
    assert '服饰整体在画面中大小适中。' in nano_pro and '暗部面积与第二张图相同' in nano_pro
    assert '四周留出自然空间' not in nano_pro
    assert french.startswith('最重要的要求是明暗') and '暗部面积与第二张图相同' in french
    assert '没有文字、水印和标记。写实摄影。' in french
    assert '并排站在画面中央' not in french and '服饰和后墙之间不留出一大片空地板' in french
    for prompt in (french, nano_pro):
        assert '已有方向明确、边缘清楚的投影' in prompt and '沿用同一方向和相近的边缘软硬' in prompt
        assert '看不出明确的投影方向' in prompt and '不另加硬影子' in prompt
        assert '阳光' not in prompt and '聚光' not in prompt
    assert '不另加硬影子' not in style_art_combine_prompt('flower_house')
    assert '明暗' not in style_art_combine_prompt('flower_house').split('写实摄影')[0][:20]
    assert '最重要的要求是明暗' not in style_art_combine_prompt('forest_film')
    assert french.splitlines()[-1] in (Path(__file__).resolve().parents[2] / 'docs' / 'prompts.md').read_text()
    assert all(room_image_version('french_couture', room.id) >= 4 for room in STYLE_ROOMS['french_couture'] if not room.retired)


def test_the_combine_prompts_say_the_headpiece_is_hers_and_stays_when_the_outfit_has_one():
    from app.prompts import OUTFIT_HEADPIECES, placed_art_combine_prompt, style_art_combine_prompt

    with_piece = 'korean_fresh_satin_column'
    without_piece = next(outfit for outfit in STYLE_OUTFITS['korean_fresh'] if outfit not in OUTFIT_HEADPIECES)
    placement = get_room('korean_fresh', 'wall_curtain').areas[0].staging
    station = placed_art_combine_prompt(placement, with_piece)
    assert OUTFIT_HEADPIECES[with_piece] in station and 'do not remove, hide or replace it' in station
    assert 'headpiece' not in placed_art_combine_prompt(placement, without_piece)
    assert 'is not part of the outfit' not in station
    legacy = style_art_combine_prompt('korean_fresh', outfit_id=with_piece)
    assert OUTFIT_HEADPIECES[with_piece] in legacy and '不省略、不隐藏' in legacy
    assert style_art_combine_prompt('korean_fresh', outfit_id=without_piece) == style_art_combine_prompt('korean_fresh')


def test_the_placed_combine_prompt_names_a_lapel_flower_only_for_a_groom_who_has_one():
    """V7.295 (user: 传统的服饰，Seedream 5.5 老是会给新郎服饰加胸花)."""
    from app.prompts import placed_art_combine_prompt

    placement = get_room('korean_fresh', 'wall_curtain').areas[0].staging
    with_flower = placed_art_combine_prompt(placement, 'korean_fresh_satin_column')
    assert 'tie, flower on the lapel and shoes' in with_flower and 'has no flower' not in with_flower
    for plain in ('xiuhe', 'celebration_dragon_phoenix', 'celebration_white_sculpt'):
        prompt = placed_art_combine_prompt(placement, plain)
        assert 'flower on the lapel' not in prompt and 'has no flower, boutonniere, pin' in prompt
    assert 'has no flower' not in placed_art_combine_prompt(placement)


def test_every_outfit_with_a_headpiece_names_it_in_the_shot_prompt():
    from app.prompts import OUTFIT_HEADPIECES, headpiece_sentence

    for outfit_id, piece in OUTFIT_HEADPIECES.items():
        assert piece in headpiece_sentence(outfit_id, '第三张') and '每张照片都戴着' in headpiece_sentence(outfit_id, '第三张')


def test_an_outfit_whose_picture_has_no_headwear_version_selected_names_no_headpiece():
    """V7.294 (user: 头饰要有两个版本，接入现有的版本机制): the headpiece is named in the shot and combine prompts only while
    the outfit's current picture is not the no-headwear version."""
    import json
    import sqlite3

    from app.prompts import (OUTFIT_HEADPIECES, combine_headpiece_sentence, headpiece_sentence, placed_art_combine_prompt,
                             set_headpiece_removed)
    from app.style_art import NO_HEADWEAR_MARK, refresh_headpiece_removed, source_key

    outfit = 'bridal_satin_pleat'
    assert outfit in OUTFIT_HEADPIECES
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE style_source_versions (source_key TEXT, prompt TEXT, is_current INTEGER)')
    try:
        refresh_headpiece_removed(conn)
        assert OUTFIT_HEADPIECES[outfit] in headpiece_sentence(outfit, '第三张')
        conn.execute('INSERT INTO style_source_versions VALUES (?,?,1)', (source_key('', outfit, None, 'product'), NO_HEADWEAR_MARK))
        conn.execute('INSERT INTO style_source_versions VALUES (?,?,0)', (source_key('', 'forest_knot_mermaid', None, 'product'), NO_HEADWEAR_MARK))
        conn.execute('INSERT INTO style_source_versions VALUES (?,?,1)', (source_key('', 'celebration_halter_scarf', None, 'product'), 'a hand edit'))
        refresh_headpiece_removed(conn)
        assert headpiece_sentence(outfit, '第三张') == '' and combine_headpiece_sentence(outfit, english=True) == ''
        assert 'headpiece' not in placed_art_combine_prompt('', outfit)
        # Only a current version counts, and only one of this kind.
        assert headpiece_sentence('forest_knot_mermaid', '第三张') != '' and headpiece_sentence('celebration_halter_scarf', '第三张') != ''
        conn.execute('UPDATE style_source_versions SET is_current=0')
        refresh_headpiece_removed(conn)
        assert headpiece_sentence(outfit, '第三张') != ''
    finally:
        set_headpiece_removed(())
