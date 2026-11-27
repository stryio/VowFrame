"""V7.208 library review, model boundaries, and live catalogue integration."""

import base64
import hashlib
import io
import json
from dataclasses import replace
from threading import Event, Thread

import httpx
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import library, library_reference
from app.brief import mock_plan, validate_plan
from app.director import Api88Director
from app.generator import GeneratorError, MockGenerator, OutcomeKind
from app.library_models import LibraryItem, LibraryJob
from app.library_prompts import (ANGLE_LAYOUT_PROMPT, OUTFIT_DESIGN_PROMPT, ROOM_AREA_PROMPT, ROOM_LAYOUT_PROMPT,
                                 angle_image_prompt, room_image_prompt)
from app.main import create_app
from app.photo_prep import Face
from app.prompts import (OUTFIT_BY_ID, OUTFITS, RETIRED_STYLE_IDS, SHORT_BRIDAL_OUTFIT_IDS, STYLE_OUTFITS,
                         style_art_product_prompt, style_art_version)
from app.api import _director_images
from app.prompts import STYLE_BY_ID, _style_paragraph
from app.rooms import LIBRARY_AREA_IMAGES, LIBRARY_ROOM_IMAGES, STYLE_ROOMS, area_image, get_room, main_image
from app.style_art import art_area, art_sources
from app.style_art import LIBRARY_OUTFIT_IMAGES, outfit_product_image

STYLE = 'french_couture'
OUTFIT = '/api/library/outfits'
ROOM = '/api/library/rooms'
BASE = '/api/library'


@pytest.fixture(autouse=True)
def isolated_catalogue(monkeypatch, tmp_path):
    monkeypatch.setattr(library, 'LIBRARY_DIR', tmp_path / 'library')
    outfits = list(OUTFITS)
    registries = (OUTFIT_BY_ID, STYLE_OUTFITS, STYLE_ROOMS, LIBRARY_OUTFIT_IMAGES, LIBRARY_ROOM_IMAGES, LIBRARY_AREA_IMAGES)
    before = [registry.copy() for registry in registries]
    yield
    OUTFITS[:] = outfits
    for registry, saved in zip(registries, before, strict=True):
        registry.clear()
        registry.update(saved)


def outfit(client, **values):
    response = client.post(OUTFIT, json={'style_ids': [STYLE], 'request': '想要素面缎面礼服', **values})
    assert response.status_code == 201, response.text
    return response.json()


def pattern_png():
    buffer = io.BytesIO()
    pattern = ((np.indices((128, 192)).sum(axis=0) % 2) * 255).astype(np.uint8)
    Image.fromarray(pattern).save(buffer, 'PNG')
    return buffer.getvalue()


def room_upload(client, mode='scene', original=None, **fields):
    return client.post(ROOM, data={'style_id': STYLE, 'request': '保留高窗', 'mode': mode, **fields},
                       files={'reference': ('studio.png', original or pattern_png(), 'image/png')})


def path(item, suffix=''):
    return f'{BASE}/{item["id"]}{suffix}'


def approve(client, item, style_ids=None):
    return client.post(path(item, '/approve'), json={'style_ids': style_ids if style_ids is not None else [STYLE]})


def value(response, code=200):
    assert response.status_code == code, response.text
    return response.json()


def latest(client, item):
    return value(client.get(path(item)))


def image(client, item):
    accepted = value(client.post(path(item, '/image')), 202)
    assert accepted['job'] == {'kind': 'image', 'status': 'running', 'error': None}
    return latest(client, item)


def model(app, outputs):
    messages = []

    def handle(request):
        assert request.url == 'https://library-model.test/v1/chat/completions'
        assert request.headers['Authorization'] == 'Bearer library-test-key'
        payload = json.loads(request.content)
        assert payload['model'] == 'director-library-test'
        messages.append(payload['messages'])
        reply = outputs.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, text='test provider failure')
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(reply, ensure_ascii=False)}}]})

    app.state.library.config = replace(app.state.config, pptoken_base_url='https://library-model.test',
                                       director_pptoken_api_key='library-test-key')
    app.state.db.set_director_provider('pptoken')
    app.state.db.set_director_model('director-library-test')
    app.state.library.director = Api88Director(app.state.library.config, transport=httpx.MockTransport(handle))
    return messages


def test_loader_merges_only_approved_before_short_bridal_and_recovers_running(client_app):
    client, app = client_app
    store = app.state.library
    previous = STYLE_OUTFITS[STYLE]
    approved = outfit(client)
    draft = outfit(client)
    rejected = outfit(client)
    value(client.post(path(rejected, '/reject'), json={'reason': '裁剪样式过重'}))
    image(client, approved)
    # Seed disk directly so startup loading, rather than approval, has to populate the registries.
    with store.lock:
        item = store.get(approved['id'])
        item.status = 'approved'
        store._save(item, 'approve')
        interrupted = store.get(draft['id'])
        interrupted.job = LibraryJob(kind='image', status='running')
        store._save(interrupted)
    references = (OUTFITS, OUTFIT_BY_ID, STYLE_OUTFITS)
    # Run the application startup hooks against the same files.
    restarted_app = create_app(app.state.config, photo_preparer=app.state.photo_preparer)
    with TestClient(restarted_app, backend_options={'use_uvloop': True}) as restarted:
        register_count = len(OUTFITS)
        restarted_app.state.library.load()
        assert len(OUTFITS) == register_count
        assert all(current is original for current, original in zip((OUTFITS, OUTFIT_BY_ID, STYLE_OUTFITS), references))
        assert STYLE_OUTFITS[STYLE] == previous[:-len(SHORT_BRIDAL_OUTFIT_IDS)] + (item.id,) + SHORT_BRIDAL_OUTFIT_IDS
        assert OUTFIT_BY_ID[item.id] in OUTFITS
        assert draft['id'] not in OUTFIT_BY_ID and rejected['id'] not in OUTFIT_BY_ID
        failed = latest(restarted, draft)
        assert failed['job']['status'] == 'failed'
        assert failed['history'][-1]['action'] == 'interrupted'
        assert [entry['id'] for entry in value(restarted.get(BASE, params={'kind': 'outfit', 'status': 'approved'}))] == [item.id]


def test_review_patch_reopen_and_picker_and_brief(client_app):
    client, _ = client_app
    plan = mock_plan({'makeup_level': 'light', 'groom_makeup_level': 'refined'})
    style_id = plan.styles[0].style_id
    item = outfit(client, style_ids=[style_id], source_brief_id='brief-origin')
    assert item['source_brief_id'] == 'brief-origin'
    assert approve(client, item, [style_id]).status_code == 409
    assert client.patch(path(item), json={'outfit': {'groom': '新郎肤色白皙'}}).status_code == 422
    changed = value(client.patch(path(item), json={'note': '缩短拖尾', 'outfit': {'groom': '黑色西装'}}))
    assert changed['outfit']['bride'] == item['outfit']['bride'] and changed['outfit']['groom'] == '黑色西装'
    assert client.post(path(item, '/reject'), json={'reason': ' '}).status_code == 422
    rejected = value(client.post(path(item, '/reject'), json={'reason': '裙摆较重'}))
    assert rejected['reject_reason'] == '裙摆较重'
    forbidden = client.patch(path(item), json={'note': '短纱'})
    assert forbidden.status_code == 409 and forbidden.json()['detail']['code'] == 'library_not_draft'
    reopened = value(client.post(path(item, '/reopen')))
    assert reopened['status'] == 'draft' and reopened['reject_reason'] is None
    assert {'action': 'reject', 'note': '裙摆较重'} == {
        key: reopened['history'][-2][key] for key in ('action', 'note')}
    assert client.post(path(item, '/reopen')).status_code == 409
    generated = image(client, item)
    assert generated['image_url'].startswith(path(item, '/image?v='))
    assert approve(client, item, [next(iter(RETIRED_STYLE_IDS))]).status_code == 422
    assert approve(client, item, [style_id, style_id]).status_code == 422
    approved = value(approve(client, item, [style_id, STYLE] if style_id != STYLE else [style_id]))
    assert approved['status'] == 'approved'
    for method, suffix, payload in (('PATCH', '', {'note': '已审核'}),
                                    ('POST', '/reject', {'reason': '撤回'}),
                                    ('POST', '/reopen', None)):
        assert client.request(method, path(item, suffix), json=payload).status_code == 409
    assert client.post(path(item, '/image')).status_code == 409
    assert client.post(path(item, '/write')).status_code == 409

    options = value(client.get('/api/look-options'))
    by_id = {entry['id']: entry for entry in options['outfits']}
    default = STYLE_OUTFITS[style_id][0]
    assert by_id[default]['image_url'] == f'/examples/outfits/{default}.webp'
    assert by_id[item['id']]['image_url'] == path(item, '/image')
    assert item['id'] in options['style_outfits'][style_id]
    assert style_art_version(item['id']) == style_art_version('unlisted')
    assert outfit_product_image(item['id']).name == 'image.jpg'
    with Image.open(io.BytesIO(client.get(approved['image_url']).content)) as picture:
        assert picture.size == (1600, 1200) and picture.format == 'JPEG'
    plan.styles[0].outfit_id = item['id']
    assert validate_plan(plan) == []


def test_outfit_director_retries_checks_rejections_and_rewrites(client_app):
    client, app = client_app
    older = outfit(client)
    value(client.post(path(older, '/reject'), json={'reason': '不要这么长的拖尾'}))
    good = library.MOCK_OUTFIT.model_dump()
    messages = model(app, [dict(good, bride='亮面的缎料，露出雪白肤色。'), good,
                           dict(good, groom='字' * 201), dict(good, headwear='没有头纱。'), 503,
                           dict(good, name='方领短拖礼服')])
    drafted = outfit(client)
    assert drafted['outfit']['bride'] == good['bride']
    assert messages[0][0]['content'] == OUTFIT_DESIGN_PROMPT
    context = messages[0][1]['content']
    for label in ('设计需求', '所属风格', '这个风格已有的服饰', '以前没通过的设计', '不要这么长的拖尾',
                  OUTFIT_BY_ID[STYLE_OUTFITS[STYLE][0]].bride):
        assert label in context
    assert '禁用词：肤色' in messages[1][1]['content']

    rejected = client.post(OUTFIT, json={'style_ids': [STYLE], 'request': '太长的字段'})
    assert rejected.status_code == 502 and rejected.json()['detail']['code'] == 'library_invalid'
    assert 'groom' in messages[3][1]['content']
    failed = client.post(OUTFIT, json={'style_ids': [STYLE], 'request': '服务错误'})
    assert failed.status_code == 502 and failed.json()['detail']['code'] == 'library_write_failed'
    rewritten = value(client.post(path(drafted, '/write'), json={'feedback': '改用方领，拖尾缩短'}))
    assert rewritten['name'] == '方领短拖礼服'
    assert '当前草稿' in messages[-1][1]['content'] and '改用方领，拖尾缩短' in messages[-1][1]['content']
    assert len(value(client.get(BASE))) == 2


def test_scene_upload_masks_faces_sends_cleaned_image_and_live_room_is_served(client_app, monkeypatch):
    client, app = client_app
    store = app.state.library
    calls = []

    def detect_people(picture):
        calls.append(picture.size)
        return [(20, 15, 45, 35)]

    monkeypatch.setattr(store.person_detector, 'detect', detect_people)
    monkeypatch.setattr(library_reference, 'detect_photo_faces', lambda _: [Face(100, 45, 12, 12)])
    layout, area = library.MOCK_LAYOUT.model_dump(), library.MOCK_AREA.model_dump()
    messages = model(app, [layout, dict(layout, name='高窗白墙'), dict(area, light='灯光打在皮肤上'), area])
    original = pattern_png()
    item = value(room_upload(client, original=original, source_brief_id='source-a'), 201)
    assert calls == [(192, 128)]
    assert item['source_brief_id'] == 'source-a'
    assert messages[0][0]['content'] == ROOM_LAYOUT_PROMPT
    assert store.original_path(item['id']).read_bytes() == original
    assert not (store.root / 'rooms' / item['id'] / 'original.upload').exists()
    cleaned = client.get(item['reference_url']).content
    sent = messages[0][1]['content'][0]['image_url']['url']
    assert base64.b64decode(sent.split(',', 1)[1]) == cleaned
    decoded = np.asarray(Image.open(io.BytesIO(cleaned)))[:, :, 0]
    # Pixel blocks suppress the original black-and-white pattern while allowing
    # small differences between averages of neighboring blocks.
    assert decoded[50:55, 103:109].std() < 25
    assert decoded[22:29, 25:32].std() < 25
    assert decoded[20:31, 18:20].std() < 25
    assert decoded[20:31, 13:18].std() > 70
    assert decoded[95:105, 152:162].std() > 70

    boxed = value(client.post(path(item, '/reference-boxes'), json={'boxes': [[0.75, 0.7, 0.88, 0.95]]}))
    assert len(calls) == 2 and boxed['reference_url'] != item['reference_url']
    assert boxed['room']['extra_boxes'] == [[0.75, 0.7, 0.88, 0.95]]
    newly_clean = client.get(boxed['reference_url']).content
    assert np.asarray(Image.open(io.BytesIO(newly_clean)))[95:105, 152:162].std() < 25
    assert client.post(path(item, '/reference-boxes'), json={'boxes': [[0.2, 0.6, 0.1, 0.8]]}).status_code == 422
    rewritten = value(client.post(path(item, '/write'), json={'feedback': '保留木凳'}))
    assert rewritten['name'] == '高窗白墙'
    assert base64.b64decode(messages[1][1]['content'][0]['image_url']['url'].split(',', 1)[1]) == newly_clean

    class RecordingGenerator(MockGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            assert images == [store.reference_path(LibraryItem.model_validate(boxed))]
            assert images[0].read_bytes() == newly_clean
            assert prompt == room_image_prompt(layout['layout'], 'scene')
            assert (model, aspect_ratio, kwargs) == ('gemini-nano-banana-2.1', '3:2',
                                                     {'resolution': '2K', 'provider': '88api'})
            return original

    store.generator = RecordingGenerator(0)
    generated = image(client, item)
    assert generated['image_url'] and generated['job']['status'] == 'idle'
    assert approve(client, item).json()['detail']['code'] == 'library_area_missing'
    described = value(client.post(path(item, '/area')))
    assert messages[2][0]['content'] == ROOM_AREA_PROMPT and '皮肤' in messages[3][1]['content'][-1]['text']
    assert described['room']['area'] == area
    assert approve(client, item, [STYLE, 'city_story']).status_code == 422
    approved = value(approve(client, item))
    assert approved['status'] == 'approved'
    live = main_image(STYLE, item['id'])
    assert live == store.root / 'rooms' / item['id'] / '1_main.jpg'
    assert STYLE_ROOMS[STYLE][-1].areas[0].id == 'main'
    styles = value(client.get('/api/styles'))
    style = next(entry for entry in styles if entry['id'] == STYLE)
    url = style['rooms'][-1]['areas'][0]['image_url']
    assert client.get(url).content == live.read_bytes()
    assert client.post(path(item, '/reference-boxes'), json={'boxes': []}).status_code == 409


def test_an_angle_gives_a_word_only_area_its_own_picture_and_art(client_app, monkeypatch):
    """V7.279: an angle is drawn from the room's main picture and a reference photo, and once approved the area has
    its own picture: its own art, its own picture for the director, and no walking into the main picture."""
    client, app = client_app
    store = app.state.library
    monkeypatch.setattr(store.person_detector, 'detect', lambda picture: [])
    monkeypatch.setattr(library_reference, 'detect_photo_faces', lambda _: [])
    room = 'piano_corner'
    before = get_room(STYLE, room)
    layout, area = library.MOCK_ANGLE.model_dump(), library.MOCK_AREA.model_dump()
    messages = model(app, [layout, area])
    assert room_upload(client, base_area=2).json()['detail']['code'] == 'library_invalid_area'
    assert room_upload(client, base_room=room).json()['detail']['code'] == 'library_room_full'
    assert room_upload(client, style_id='korean_fresh', base_room='fern_arch').json()['detail']['code'] == 'library_placed_room'
    item = value(room_upload(client, base_room=room, base_area=2), 201)
    assert item['name'] == layout['name'] and item['room']['base_room'] == room and item['room']['base_area'] == 2
    assert messages[0][0]['content'] == ANGLE_LAYOUT_PROMPT
    sent = messages[0][1]['content']
    assert [part['type'] for part in sent] == ['image_url', 'image_url', 'text']
    assert f'「要配图的区域」\n{before.areas[1].name}：{before.areas[1].text}' in sent[-1]['text']
    assert base64.b64decode(sent[1]['image_url']['url'].split(',', 1)[1]) == client.get(item['reference_url']).content

    class RecordingGenerator(MockGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            assert images == [main_image(STYLE, room), store.reference_path(LibraryItem.model_validate(item))]
            assert prompt == angle_image_prompt(layout['layout'], 'scene')
            return pattern_png()

    store.generator = RecordingGenerator(0)
    image(client, item)
    value(client.post(path(item, '/area')))
    assert approve(client, item, ['city_story']).status_code == 422
    assert area_image(STYLE, room, 2) is None and art_area(STYLE, room, 2) == 1
    value(approve(client, item))

    picture = store.image_path(LibraryItem.model_validate(item))
    after = get_room(STYLE, room)
    assert len(after.areas) == 3 and after.areas[1].id == before.areas[1].id and after.areas[1].name == area['name']
    assert area_image(STYLE, room, 2) == picture and area_image(STYLE, room, 3) is None
    assert (art_area(STYLE, room, 2), art_area(STYLE, room, 3), art_area(STYLE, room, 1)) == (2, 1, 1)
    assert art_sources(STYLE, room, 2, ('scene-edit', 'product-edit')) == (None, 'product-edit')
    assert art_sources(STYLE, room, 3, ('scene-edit', 'product-edit')) == ('scene-edit', 'product-edit')
    labels = [label for label, _ in _director_images(STYLE, room, False)]
    assert labels == [f'房间「{after.name}」的实景图，场景 1「{after.areas[0].name}」、3「{after.areas[2].name}」 都在这张图里：',
                      f'场景 2「{area["name"]}」的实景图（同一个地方的另一个角度）：']
    assert [picture for _, picture in _director_images(STYLE, room, False)][1] == picture
    styles = value(client.get('/api/styles'))
    listed = next(entry for entry in next(entry for entry in styles if entry['id'] == STYLE)['rooms'] if entry['id'] == room)
    assert client.get(listed['areas'][1]['image_url']).content == picture.read_bytes() and listed['areas'][2]['image_url'] is None
    def place(scene):
        return _style_paragraph(STYLE_BY_ID[STYLE], scene=scene, styled=True, outfit=STYLE_OUTFITS[STYLE][0], art='第三张', room=room)
    own, walk = place(2), place(3)
    assert '参考图拍的是整个房间' not in own and '参考图拍的是整个房间' in walk
    assert room_upload(client, base_room=room, base_area=2).json()['detail']['code'] == 'library_area_has_image'

    # Loading the library again keeps the area where it is.
    store.load()
    assert get_room(STYLE, room) == after


def test_an_angle_adds_a_new_area_to_a_room_with_fewer_than_three(client_app, monkeypatch):
    client, app = client_app
    store = app.state.library
    monkeypatch.setattr(store.person_detector, 'detect', lambda picture: [])
    monkeypatch.setattr(library_reference, 'detect_photo_faces', lambda _: [])
    room = 'window_hall'
    model(app, [library.MOCK_ANGLE.model_dump(), library.MOCK_AREA.model_dump()])
    item = value(room_upload(client, base_room=room), 201)
    assert item['room']['base_area'] is None
    image(client, item)
    value(client.post(path(item, '/area')))
    value(approve(client, item))
    areas = get_room(STYLE, room).areas
    assert len(areas) == 2 and areas[1].id == item['id'] and areas[1].name == library.MOCK_AREA.name
    assert area_image(STYLE, room, 2) == store.image_path(LibraryItem.model_validate(item))
    assert art_area(STYLE, room, 2) == 2


def test_room_request_is_optional_and_outfit_request_must_be_nonempty(client_app):
    client, app = client_app
    existing_outfit = outfit(client)
    assert client.post(OUTFIT, json={'style_ids': [STYLE], 'request': '  '}).status_code == 422
    with pytest.raises(ValidationError, match='服饰设计需求不能为空'):
        LibraryItem.model_validate({**existing_outfit, 'request': ''})

    messages = model(app, [library.MOCK_LAYOUT.model_dump()] * 5)
    for fields in ({}, {'request': ''}, {'request': '  \t  '}):
        response = client.post(ROOM, data={'style_id': STYLE, 'mode': 'studio', **fields},
                               files={'reference': ('studio.png', pattern_png(), 'image/png')})
        item = value(response, 201)
        assert item['request'] == latest(client, item)['request'] == ''
        assert '想要的效果' not in messages[-1][1]['content'][-1]['text']

    value(client.post(path(item, '/write'), json={'feedback': '保留窗帘'}))
    rewrite = messages[-1][1]['content'][-1]['text']
    assert '想要的效果' not in rewrite and '保留窗帘' in rewrite

    specified = value(room_upload(client, 'studio', request='  保留高窗  '), 201)
    assert specified['request'] == '保留高窗'
    assert '想要的效果：保留高窗' in messages[-1][1]['content'][-1]['text']
    assert room_upload(client, 'studio', request='字' * 2001).status_code == 422
    assert len(messages) == 5


def test_studio_keeps_unblurred_references_private_and_uses_original(client_app, monkeypatch):
    client, app = client_app
    store = app.state.library

    def forbid_blur(_):
        pytest.fail('Studio mode tried to detect people')

    monkeypatch.setattr(store.person_detector, 'detect', forbid_blur)
    monkeypatch.setattr(library_reference, 'detect_photo_faces', forbid_blur)
    original = pattern_png()
    item = value(room_upload(client, 'studio', original), 201)
    parsed = LibraryItem.model_validate(item)
    assert store.reference_path(parsed).is_relative_to(app.state.config.data_dir)
    assert not (store.root / 'rooms' / item['id'] / 'reference.jpg').exists()
    preview = client.get(item['reference_url'])
    assert preview.status_code == 200 and np.asarray(Image.open(io.BytesIO(preview.content))).std() > 70

    class RecordingGenerator(MockGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            assert images == [store.original_path(item['id'])]
            assert images[0].read_bytes() == original
            assert prompt == room_image_prompt(item['room']['layout'], 'studio')
            return original

    store.generator = RecordingGenerator(0)
    assert image(client, item)['image_url']
    assert client.post(path(item, '/reference-boxes'), json={'boxes': [[0, 0, 1, 1]]}).status_code == 409


@pytest.mark.parametrize('corrupt_download', [False, True])
def test_no_verified_person_model_returns_conflict_before_sending_to_director(client_app, monkeypatch, corrupt_download):
    client, app = client_app
    messages = model(app, [])
    requested = []

    def download(request):
        requested.append(str(request.url))
        assert request.extensions['timeout']['read'] == 600
        if corrupt_download:
            return httpx.Response(200, content=b'bad model')
        raise httpx.ConnectError('no network', request=request)

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda _, request: download(request))
    monkeypatch.setattr(library_reference, 'MODEL_SIZE', len(b'bad model'))
    response = room_upload(client)
    assert response.status_code == 409
    assert response.json()['detail']['code'] == 'library_person_model_unavailable'
    assert messages == [] and requested == [library_reference.MODEL_URL]
    assert value(client.get(BASE)) == []
    assert not app.state.library.private_root.exists()
    assert list(app.state.library.person_detector.path.parent.iterdir()) == []


def test_yolox_uses_bgr_letterbox_and_decodes_only_person_rows(monkeypatch, tmp_path):
    prediction = np.zeros((1, 3549, 85), dtype=np.float32)
    rows = prediction[0]
    rows[4 * 52 + 5, :6] = [0.5, 0.5, np.log(2), np.log(4), 0.9, 0.95]
    rows[4 * 52 + 6, :6] = [-0.5, 0.5, np.log(2), np.log(4), 0.8, 0.9]  # Same box.
    rows[20, :7] = [0.5, 0.5, np.log(2), np.log(4), 0.9, 0.3, 0.95]  # Another COCO class.
    rows[52**2 + 4 * 26 + 6, :6] = [0.5, 0.5, np.log(2), np.log(3), 0.7, 0.9]
    rows[52**2 + 26**2 + 4 * 13 + 6, :6] = [0.5, 0.5, 0, 0, 0.6, 0.9]

    class FakeSession:
        def run(self, outputs, inputs):
            assert outputs == ['output']
            tensor = inputs['images']
            assert tensor.shape == (1, 3, 416, 416) and tensor.dtype == np.float32
            assert np.all(tensor[0, :, :208] == np.array([13, 71, 204])[:, None, None])
            assert np.all(tensor[0, :, 208:] == 114)
            return [prediction]

    detector = library_reference.PersonDetector(tmp_path)
    monkeypatch.setattr(detector, '_session', FakeSession())
    image = Image.new('RGB', (208, 104), color=(204, 71, 13))
    np.testing.assert_allclose(detector.detect(image), [(18, 10, 26, 26), (44, 24, 60, 48), (96, 64, 112, 80)])


def test_yolox_download_is_cached_only_after_stream_verification(monkeypatch, tmp_path):
    chunks = (b'initial ', b'model ', b'bytes')
    payload = b''.join(chunks)
    path = tmp_path / 'models' / 'yolox_tiny.onnx'
    calls = []

    class Download(httpx.SyncByteStream):
        def __iter__(self):
            for chunk in chunks:
                assert not path.exists() and len(list(path.parent.glob('*.part'))) == 1
                yield chunk

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(200, stream=Download())

    monkeypatch.setattr(library_reference, 'MODEL_SIZE', len(payload))
    monkeypatch.setattr(library_reference, 'MODEL_SHA256', hashlib.sha256(payload).hexdigest())
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda _, request: transport.handle_request(request))
    library_reference._verified_model(path)
    library_reference._verified_model(path)
    assert path.read_bytes() == payload
    assert calls == [library_reference.MODEL_URL]
    assert list(path.parent.iterdir()) == [path]


def test_outfit_image_job_locks_review_and_does_not_retry_a_provider_failure(client_app):
    client, app = client_app
    item = outfit(client)
    started, release = Event(), Event()
    calls = []
    replies = []

    class BlockingGenerator(MockGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            calls.append((images, prompt, model, aspect_ratio, kwargs))
            started.set()
            assert release.wait(5)
            raise GeneratorError(OutcomeKind.RATE_LIMITED)

    app.state.library.generator = BlockingGenerator(0)
    thread = Thread(target=lambda: replies.append(client.post(path(item, '/image'))))
    thread.start()
    try:
        assert started.wait(5)
        assert client.post(path(item, '/image')).json()['detail']['code'] == 'library_job_running'
        assert client.patch(path(item), json={'note': '并行修改'}).status_code == 409
        assert latest(client, item)['job']['status'] == 'running'
    finally:
        release.set()
        thread.join(5)
    assert value(replies[0], 202)['job']['status'] == 'running'
    final = latest(client, item)
    assert final['job']['status'] == 'failed'
    assert final['job']['error'] and final['image_url'] is None
    options = value(client.get(BASE + '/image-options'))
    assert options['room'] == {'model': 'gemini-nano-banana-2.1', 'provider': '88api'}
    assert len(calls) == 1
    images, prompt, model_id, aspect, settings = calls[0]
    assert not images and '没有任何人' in prompt and aspect == '4:3'
    assert model_id == options['outfit']['model']
    assert settings == {'resolution': '2K', 'provider': options['outfit']['provider']}


def test_room_image_job_guards_edits_and_saves_onto_latest_item(client_app):
    client, app = client_app
    store = app.state.library
    original = pattern_png()
    item = value(room_upload(client, 'studio', original), 201)
    item_id = item['id']
    value(client.patch(path(item), json={'room': {'area': library.MOCK_AREA.model_dump()}}))
    started, release = Event(), Event()
    replies = []

    class BlockingGenerator(MockGenerator):
        def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
            started.set()
            assert release.wait(5)
            return original

    store.generator = BlockingGenerator(0)
    thread = Thread(target=lambda: replies.append(client.post(path(item, '/image'))))
    thread.start()
    try:
        assert started.wait(5)
        for method, suffix, payload in (
            ('PATCH', '', {'note': '等待出图'}),
            ('POST', '/write', {'feedback': '保留长凳'}),
            ('POST', '/area', None),
            ('POST', '/reference-boxes', {'boxes': []}),
        ):
            response = client.request(method, path(item, suffix), json=payload)
            assert response.status_code == 409 and response.json()['detail']['code'] == 'library_job_running'

        # Simulate a write already persisted by another caller, independent of the API guard.
        with store.lock:
            current = store._get(item_id)
            current.note = '已更新且保留'
            current.room.layout = '右侧窗边放置白色长凳。'
            store._save(current, 'patch')
    finally:
        release.set()
        thread.join(5)
    value(replies[0], 202)
    result = latest(client, item)
    assert result['job']['status'] == 'idle' and result['image_url']
    assert result['note'] == '已更新且保留'
    assert result['room']['layout'] == '右侧窗边放置白色长凳。'
    assert result['room']['area'] is None
    assert [entry['action'] for entry in result['history']][-2:] == ['patch', 'image']


def test_builtin_product_prompts_are_byte_identical_to_head():
    builtin = [item for item in OUTFITS if not item.id.startswith('lib_')]
    prompts = '\n'.join(item.id + '\n' + style_art_product_prompt(item.id) for item in builtin)
    # V7.214 (fabric sheen rule), V7.215 (森系草坪 outfits) and V7.217 (four 森系胶片 outfits) changed the built-in product prompts on purpose.
    assert hashlib.sha256(prompts.encode()).hexdigest() == 'd1f106edd49381a42e3a9303911f7eef2f9f904c8bbe82e66f0993423d4a222d'
    assert all(style_art_product_prompt(item) == style_art_product_prompt(item.id) for item in builtin)
