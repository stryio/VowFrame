import base64
import io
import json
from dataclasses import replace

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from app.brief import Plan, mock_plan, validate_plan
from app.brief_prompts import SYSTEM_PROMPT
from app.director import Api88Director, moment_dict
from app.prompts import MAKEUP_COLORS, RETIRED_STYLE_IDS, STYLES, STYLE_MAKEUP_COLORS, STYLE_OUTFITS
from app.rooms import STYLE_ROOMS, style_rooms
from conftest import PNG, create_project, preview_batch, wait_batch


@pytest.fixture
def plan():
    return mock_plan({'makeup_level': 'light', 'groom_makeup_level': 'refined'}).model_dump()


@pytest.mark.parametrize('field,value', [
    ('summary', '字' * 201), ('customer_wants', ['字' * 81]), ('customer_avoids', ['不要'] * 9),
    ('open_questions', ['请确认'] * 6), ('retouch_notes', None), ('groom_makeup_level', 'heavy'),
    ('styles', []), ('extra', '补充'),
])
def test_plan_rejects_invalid_schema(plan, field, value):
    plan[field] = value
    with pytest.raises(ValidationError):
        Plan.model_validate(plan)


@pytest.mark.parametrize('field,value', [
    ('shot_count', 5), ('shot_count', 4.0), ('shot_count', '4'), ('new_design', '字' * 301),
    ('new_room', '字' * 201), ('room_ids', ['a', 'b', 'c', 'd']), ('outfit_reason', '字' * 121),
])
def test_plan_rejects_invalid_style_schema(plan, field, value):
    plan['styles'][0][field] = value
    with pytest.raises(ValidationError):
        Plan.model_validate(plan)


def test_nullable_fields_are_required_and_exact_limits_are_accepted(plan):
    plan['summary'] = '字' * 200
    plan['customer_wants'] = ['字' * 80] * 8
    plan['styles'][0]['new_design'] = '字' * 300
    assert validate_plan(Plan.model_validate(plan)) == []
    del plan['styles'][0]['new_room']
    with pytest.raises(ValidationError):
        Plan.model_validate(plan)


def test_catalogue_and_downstream_validation(plan, monkeypatch):
    item = plan['styles'][0]
    style_id = item['style_id']
    room = style_rooms(style_id)[0].id
    retired = style_rooms(style_id)[0]._replace(id='retired', retired=True)
    monkeypatch.setitem(STYLE_ROOMS, style_id, (*STYLE_ROOMS[style_id], retired))
    plan['styles'] = [item, dict(item, style_id=next(iter(RETIRED_STYLE_IDS))), dict(item)]
    item.update(outfit_id=None, room_ids=[room, room, retired.id], makeup_color='unknown',
                direction='眼睛', shot_notes='鼻子', new_design='嘴唇', new_room='脸型')
    plan['retouch_notes'] = '肤色'
    problems = '；'.join(validate_plan(Plan.model_validate(plan)))
    for message in ('已停用', '重复选择', '需要选择目录中的服装', '场景不能重复', '已停用的场景', '妆容色系',
                    '眼睛', '鼻子', '嘴唇', '脸型', '肤色'):
        assert message in problems
    plan['styles'] = [dict(item, outfit_id='wrong_outfit', room_ids=['wrong_room'], makeup_color='unknown')]
    assert '没有这套服装' in '；'.join(validate_plan(Plan.model_validate(plan)))

    monkeypatch.delitem(STYLE_OUTFITS, style_id)
    monkeypatch.delitem(STYLE_MAKEUP_COLORS, style_id)
    plan['styles'] = [dict(item, room_ids=[], makeup_color=MAKEUP_COLORS[-1].id, direction='', shot_notes='',
                           new_design=None, new_room=None)]
    plan['retouch_notes'] = ''
    assert validate_plan(Plan.model_validate(plan)) == []


def _post_brief(client, project_id, *, status=201, **kwargs):
    response = client.post(f'/api/projects/{project_id}/briefs', **kwargs)
    assert response.status_code == status, response.text
    return response.json()


def _patch_brief(client, brief_id, plan, status=200):
    response = client.patch(f'/api/briefs/{brief_id}', json={'plan': plan})
    assert response.status_code == status, response.text
    return response.json()


def _brief_action(client, brief_id, action):
    response = client.post(f'/api/briefs/{brief_id}/{action}')
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(client, brief_id):
    confirmed = _brief_action(client, brief_id, 'confirm')
    assert confirmed['confirmed_at'] is not None
    return confirmed


def test_mock_brief_lifecycle(client_app):
    client, _app = client_app
    project_id = create_project(client)['id']
    url = f'/api/projects/{project_id}/briefs'
    assert client.get(url).json() == []
    original = _post_brief(client, project_id, data={'text': '喜欢海边日落'})
    assert original['model'] == 'mock' and original['confirmed_at'] is None and not original['edited']
    updated = original['plan']
    item = updated['styles'][0]
    outfit = STYLE_OUTFITS[item['style_id']][1]
    item.update(outfit_id=outfit, new_design='白绿色捧花', new_room='海边露台', shot_count=12, shot_notes='眼睛')
    updated.update(bride_makeup_level='light', groom_makeup_level='refined')
    result = _patch_brief(client, original['id'], updated, 422)
    assert '眼睛' in result['detail']['message']
    item['shot_notes'] = '两人在海边牵手'
    edited = _patch_brief(client, original['id'], updated)
    assert edited['edited'] and edited['plan'] == updated
    assert edited['estimate'] == {'styles': 1, 'shot_images': 12, 'proposals': 2}
    _confirm(client, original['id'])
    detail = client.get(f'/api/projects/{project_id}').json()
    assert detail['style_outfits'][item['style_id']] == outfit
    assert (detail['makeup_level'], detail['groom_makeup_level']) == ('light', 'refined')
    assert _patch_brief(client, original['id'], updated, 409)['detail']['code'] == 'brief_confirmed'

    second = _post_brief(client, project_id, data={'text': '第二版'})
    _confirm(client, second['id'])
    history = client.get(url).json()
    assert [brief['id'] for brief in history] == [second['id'], original['id']]
    assert history[1]['confirmed_at'] is None
    assert _brief_action(client, second['id'], 'unconfirm')['confirmed_at'] is None
    assert _patch_brief(client, second['id'], updated)['edited']


def test_create_checks_materials_and_uploads(client_app, monkeypatch):
    client, _app = client_app
    project_id = create_project(client, upload=False)['id']
    result = _post_brief(client, project_id, status=409, data={'text': '聊天文字'})
    assert result['detail']['code'] == 'photos_missing'
    project_id = create_project(client)['id']
    result = _post_brief(client, project_id, status=422, data={'text': '  '})
    assert result['detail']['code'] == 'brief_empty'
    attachment = ('images', ('chat.png', PNG, 'image/png'))
    result = _post_brief(client, project_id, status=422, files=[attachment] * 11)
    assert result['detail']['code'] == 'too_many_images'
    result = _post_brief(client, project_id, status=422, files={'images': ('broken.png', PNG[:12], 'image/png')})
    assert result['detail']['code'] == 'invalid_image'
    monkeypatch.setattr('app.api.MAX_ANNOTATION_BYTES', 12)
    result = _post_brief(client, project_id, status=422, files=[attachment])
    assert result['detail']['code'] == 'invalid_image'
    assert client.get(f'/api/projects/{project_id}/briefs').json() == []


def test_regeneration_reuses_and_appends_materials(client_app):
    client, app = client_app
    project_id = create_project(client)['id']
    attachment = {'images': ('chat.png', PNG, 'image/png')}
    original = _post_brief(client, project_id, data={'text': '初始聊天'}, files=attachment)
    first_asset, = original['image_asset_ids']
    assert client.get(f'/api/assets/{first_asset}').content == PNG
    with app.state.db.connect() as conn:
        assert conn.execute('SELECT asset_type FROM image_assets WHERE id=?', (first_asset,)).fetchone()[0] == 'brief_reference'
    reused = _post_brief(client, project_id, data={'previous_brief_id': original['id'], 'feedback': '换一套婚纱'})
    assert reused['text'] == original['text'] and reused['image_asset_ids'] == [first_asset]
    assert reused['previous_brief_id'] == original['id'] and reused['feedback'] == '换一套婚纱'
    appended = _post_brief(client, project_id, data={'previous_brief_id': reused['id'], 'text': '补充聊天'}, files=attachment)
    assert appended['text'] == '初始聊天\n\n补充聊天'
    kept, added = appended['image_asset_ids']
    assert kept == first_asset and added != kept
    other_project = create_project(client)['id']
    result = _post_brief(client, other_project, status=404, data={'previous_brief_id': original['id']})
    assert result['detail']['code'] == 'brief_not_found'
    assert client.delete(f'/api/projects/{project_id}').status_code == 204
    assert client.get(f'/api/assets/{first_asset}').status_code == 404
    assert client.get(f'/api/assets/{added}').status_code == 404
    with app.state.db.connect() as conn:
        assert conn.execute('SELECT COUNT(*) FROM project_briefs').fetchone()[0] == 0


def _png(size, color):
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, 'PNG')
    return buffer.getvalue()


def _chat_response(content):
    return httpx.Response(200, json={'choices': [{'message': {'content': content}}]})


def test_model_prompt_uses_roles_catalogue_previous_plan_and_retries(client_app, plan):
    client, app = client_app
    project_id = create_project(client, upload=False, role='groom')['id']
    for person, color in [('a', 'blue'), ('b', 'red')]:
        uploaded = client.post(f'/api/projects/{project_id}/images', data={'person': person},
                               files={'file': ('photo.png', _png((1500, 1200), color), 'image/png')})
        assert uploaded.status_code == 200, uploaded.text
    original = _post_brief(client, project_id, files={'images': ('chat.png', _png((1000, 2200), 'white'), 'image/png')})
    assert original['text'] == ''
    requests = []

    def complete(request):
        assert request.headers['Authorization'] == 'Bearer director-test-key'
        requests.append(json.loads(request.content))
        # A writer can acquire the lock while the brief model is running.
        with app.state.db.connect(write=True) as conn:
            conn.execute('UPDATE projects SET updated_at=updated_at WHERE id=?', (project_id,))
        return _chat_response('{}' if len(requests) == 1 else json.dumps(plan))

    config = replace(app.state.config, director_pptoken_api_key='director-test-key')
    app.state.director = Api88Director(config, provider='pptoken', model='test-director', transport=httpx.MockTransport(complete))
    generated = _post_brief(client, project_id, data={'previous_brief_id': original['id'], 'feedback': '镜头更轻松'})
    assert generated['model'] == 'test-director' and generated['plan'] == plan
    assert len(requests) == 2
    first, second = requests
    assert first['model'] == 'test-director'
    assert first['messages'][0] == {'role': 'system', 'content': SYSTEM_PROMPT}
    schema = first['response_format']['json_schema']
    assert schema['strict'] is True and schema['schema']['additionalProperties'] is False
    assert set(schema['schema']['required']) == set(plan)
    parts = first['messages'][1]['content']
    assert [part['text'] for part in parts[:-1:2]] == ['新娘照片', '新郎照片', '客户图片 1']
    for part, expected_size, peak in zip(parts[1:-1:2], (1024, 1024, 1600), (0, 2, 0)):
        with Image.open(io.BytesIO(base64.b64decode(part['image_url']['url'].split(',', 1)[1]))) as picture:
            assert max(picture.size) == expected_size
            assert picture.getpixel((0, 0))[peak] > 240
    prompt = parts[-1]['text']
    assert all(field in prompt for field in ('身高差', '新娘发长', '新郎发长', '新娘妆容浓淡', '新郎妆容浓淡'))
    entries = prompt.split('「可选目录」\n')[1].split('\n\n「聊天记录」')[0]
    catalogue = {entry['id']: entry for entry in map(json.loads, entries.splitlines())}
    assert set(catalogue) == {style['id'] for style in STYLES} - RETIRED_STYLE_IDS
    assert all({room['id'] for room in entry['rooms']} == {room.id for room in style_rooms(style_id)}
               for style_id, entry in catalogue.items())
    assert '（无文字，见客户图片）' in prompt
    assert json.loads(prompt.split('「上一版方案」\n')[1].split('\n\n')[0]) == original['plan']
    assert '「摄影团队的修改意见」\n镜头更轻松' in prompt
    assert '请修正后重新输出完整 JSON' in second['messages'][1]['content'][-1]['text']


def test_two_invalid_outputs_and_provider_failure_are_reported(client_app, plan):
    client, app = client_app
    project_id = create_project(client)['id']
    plan['styles'][0]['direction'] = '强调眼睛'
    responses = iter([_chat_response(json.dumps(plan)), _chat_response(json.dumps(plan)), httpx.Response(403)])
    config = replace(app.state.config, director_api_key='director-test-key')
    app.state.director = Api88Director(config, model='test-director', transport=httpx.MockTransport(lambda _: next(responses)))
    upload = {'images': ('chat.png', PNG, 'image/png')}
    detail = _post_brief(client, project_id, status=502, files=upload)['detail']
    assert detail['code'] == 'brief_invalid' and '眼睛' in detail['message']
    detail = _post_brief(client, project_id, status=502, files=upload)['detail']
    assert detail['code'] == 'director_failed'
    assert client.get(f'/api/projects/{project_id}/briefs').json() == []
    with app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM image_assets WHERE asset_type='brief_reference'").fetchone()[0] == 0


def test_only_confirmed_matching_brief_reaches_the_draft_prompt(client_app):
    client, app = client_app
    project_id = create_project(client)['id']
    brief = _post_brief(client, project_id, data={'text': '想拍牵手看日落'})
    plan = brief['plan']
    item = plan['styles'][0]
    item.update(direction='色调清淡', shot_notes='两人牵手看日落')
    _patch_brief(client, brief['id'], plan)
    other_style = next(style['id'] for style in STYLES if style['id'] not in RETIRED_STYLE_IDS | {item['style_id']})
    batch = preview_batch(client, project_id, style_ids=[item['style_id'], other_style])
    wait_batch(client, batch['id'])
    previews = client.get(f'/api/projects/{project_id}').json()['previews']
    slots = {preview['style_id']: preview['id'] for preview in previews}
    moments = app.state.director.write_moments('风格', '', 4, '', [], scene_count=1, landscape_count=0,
                                              facings={'bride': ('front',), 'groom': ('front',)})
    payload = {'moments': [moment_dict(replace(moment, text='整体影调：清亮通透，远景保留水天层次。' + moment.text))
                           for moment in moments]}
    prompts = []

    def complete(request):
        prompts.append(json.loads(request.content)['messages'][1]['content'][-1]['text'])
        return _chat_response(json.dumps(payload))

    config = replace(app.state.config, director_api_key='director-test-key')
    app.state.director = Api88Director(config, model='test-director', transport=httpx.MockTransport(complete))

    def draft(style_id):
        response = client.post(f'/api/projects/{project_id}/moment-drafts', json={'preview_slot_id': slots[style_id], 'count': 4})
        assert response.status_code == 201, response.text
        return prompts[-1]

    assert '客户要求：' not in draft(item['style_id'])
    _confirm(client, brief['id'])
    assert '\n客户要求：色调清淡；两人牵手看日落\n' in draft(item['style_id'])
    assert '客户要求：' not in draft(other_style)
    _brief_action(client, brief['id'], 'unconfirm')
    assert '客户要求：' not in draft(item['style_id'])
