"""Styling face fixes use the prepared upload and preserve selectable source candidates."""

import io
import pytest
from PIL import Image

from app.face_fix import styling_face_fix_prompt
from app.generator import GeneratorError
from app.photo_prep import Face
from app.storage import asset_path
from conftest import ScriptedGenerator, create_project, wait_until
from test_makeups import detail, make_bride_looks, make_makeups


class FaceFixGenerator(ScriptedGenerator):
    def __init__(self, outcomes=()):
        super().__init__(outcomes)
        self.references = []

    def generate_image(self, images, prompt, model, aspect_ratio, **kwargs):
        self.references.append(images[2].read_bytes())
        super().generate_image(images, prompt, model, aspect_ratio, **kwargs)
        output = io.BytesIO()
        Image.new('RGB', (128, 128), (0, 0, 0)).save(output, 'PNG')
        return output.getvalue()


def candidate_source(client, app, table, person='a'):
    project_id = create_project(client)['id']
    if person == 'a':
        makeup_id, = make_makeups(client, project_id, 1)
        candidate_id = makeup_id if table == 'makeups' else make_bride_looks(client, project_id, ['keep'])[0]
    else:
        body = {'person': person}
        makeup = client.post(f'/api/projects/{project_id}/makeups/skip', json=body).raise_for_status().json()
        candidate_id = makeup['id'] if table == 'makeups' else client.post(
            f'/api/projects/{project_id}/looks/skip', json=body,
        ).raise_for_status().json()['id']
    source = next(item for item in detail(client, project_id)[table] if item['id'] == candidate_id)
    with app.state.db.connect() as conn:
        path = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (source['asset_id'],)).fetchone()[0]
    Image.new('RGB', (256, 384), (238, 230, 223)).save(asset_path(app.state.config, path), 'PNG')
    return project_id, source


def completed_candidate(client, project_id, table, candidate_id):
    return wait_until(
        lambda: next(item for item in detail(client, project_id)[table] if item['id'] == candidate_id),
        lambda item: item['status'] not in ('waiting', 'running'),
    )


@pytest.mark.parametrize('table', ['makeups', 'looks'])
@pytest.mark.parametrize('person', ['a', 'b'])
def test_styling_face_fix_uses_original_crop_and_keeps_the_source(app_factory, monkeypatch, table, person):
    generator = FaceFixGenerator()
    with app_factory(generator=generator, concurrency=1) as (client, app):
        monkeypatch.setattr('app.task_manager.detect_photo_faces', lambda image: [Face(80, 90, 64, 80)])
        project_id, source = candidate_source(client, app, table, person)
        client.patch('/api/settings', json={'face_provider': 'pptoken', 'face_model': 'gpt-image-2.6-flare',
                                           'gpt_quality': 'high'}).raise_for_status()
        url = f"/api/styling/{table}/{source['id']}/face-fix"
        body = {'client_request_id': 'styling-face', 'source_asset_id': source['asset_id']}
        stale = client.post(url, json={**body, 'source_asset_id': 'wrong'})
        assert stale.status_code == 409 and stale.json()['detail']['code'] == 'source_changed'
        response = client.post(url, json=body)
        assert response.status_code == 201, response.text
        candidate_id = response.json()['id']
        duplicate = client.post(url, json=body)
        assert duplicate.status_code == 200 and duplicate.json()['id'] == candidate_id
        conflict = client.post(url, json={**body, 'model': 'gpt-image-2.6-sunburst'})
        assert conflict.status_code == 409 and conflict.json()['detail']['code'] == 'request_conflict'
        fixed = completed_candidate(client, project_id, table, candidate_id)
        assert fixed['status'] == 'ready', fixed
        assert fixed['face_fixed'] and fixed['regional_edited'] and not fixed['selected']
        assert fixed['source_asset_id'] == source['source_asset_id']
        assert fixed['edit_source_asset_id'] == source['asset_id']
        assert fixed['candidate_number'] != source['candidate_number']
        original = next(item for item in detail(client, project_id)[table] if item['id'] == source['id'])
        assert original['asset_id'] == source['asset_id'] and original['selected']
        with app.state.db.connect() as conn:
            reference = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (source['source_asset_id'],)).fetchone()[0]
            row = dict(conn.execute(f'SELECT * FROM {table} WHERE id=?', (candidate_id,)).fetchone())
        assert generator.calls[0][0][2] == asset_path(app.state.config, reference)
        assert generator.references == [client.get(f"/api/assets/{source['source_asset_id']}").content]
        assert generator.calls[0][1] == styling_face_fix_prompt()
        assert generator.models == ['gpt-image-2.6-flare']
        assert generator.providers == ['pptoken'] and generator.qualities == ['high']
        assert generator.resolutions == ['1K'] and generator.aspect_ratios == ['1:1']
        assert app.state.task_manager._lane_key(table, row) == ('pptoken', 'gpt-image-2.6-flare')
        with Image.open(io.BytesIO(client.get(f"/api/assets/{fixed['asset_id']}").content)) as image:
            assert image.size == (256, 384)
            assert image.getpixel((0, 0)) == (238, 230, 223)
            assert image.getpixel((110, 125)) == (0, 0, 0)
        repeated = client.post(f'/api/styling/{table}/{candidate_id}/face-fix', json={
            'client_request_id': 'styling-face-again', 'source_asset_id': fixed['asset_id'],
        }).raise_for_status().json()
        assert completed_candidate(client, project_id, table, repeated['id'])['status'] == 'ready'
        assert generator.references[1] == generator.references[0]
        assert client.post(f'/api/{table}/{candidate_id}/select').raise_for_status().json()['selected']
        if table == 'makeups' and person == 'a':
            look_id, = make_bride_looks(client, project_id, ['keep'])
            look = next(item for item in detail(client, project_id)['looks'] if item['id'] == look_id)
            assert look['makeup_asset_id'] == fixed['asset_id'] and look['makeup_id'] == candidate_id
        elif table == 'looks':
            role = 'bride' if person == 'a' else 'groom'
            assert detail(client, project_id)['style_looks']['city_story'][role] == candidate_id


@pytest.mark.parametrize('table', ['makeups', 'looks'])
def test_styling_face_fix_retry_keeps_the_recorded_reference_and_service(app_factory, monkeypatch, table):
    generator = FaceFixGenerator([GeneratorError('rejected')])
    with app_factory(generator=generator, concurrency=1) as (client, app):
        monkeypatch.setattr('app.task_manager.detect_photo_faces', lambda image: [Face(80, 90, 64, 80)])
        project_id, source = candidate_source(client, app, table)
        client.patch('/api/settings', json={'face_provider': 'pptoken', 'face_model': 'gpt-image-2.6-flare',
                                           'gpt_quality': 'high'}).raise_for_status()
        candidate = client.post(f"/api/styling/{table}/{source['id']}/face-fix", json={
            'client_request_id': 'retry-face', 'source_asset_id': source['asset_id'],
        }).raise_for_status().json()
        assert completed_candidate(client, project_id, table, candidate['id'])['status'] == 'failed'
        client.patch('/api/settings', json={'face_provider': '88api', 'face_model': 'gpt-image-2.6-sunburst',
                                           'gpt_quality': 'medium'}).raise_for_status()
        client.post(f"/api/{table}/{candidate['id']}/retry").raise_for_status()
        assert completed_candidate(client, project_id, table, candidate['id'])['status'] == 'ready'
        assert generator.references[0] == generator.references[1]
        assert generator.providers == ['pptoken', 'pptoken']
        assert generator.models == ['gpt-image-2.6-flare', 'gpt-image-2.6-flare']
        assert generator.qualities == ['high', 'high']


@pytest.mark.parametrize('faces', [[], [Face(30, 30, 40, 40), Face(100, 100, 40, 40)]])
def test_styling_face_fix_requires_one_clear_face_before_calling_the_model(app_factory, monkeypatch, faces):
    generator = FaceFixGenerator()
    with app_factory(generator=generator) as (client, app):
        project_id, source = candidate_source(client, app, 'makeups')
        monkeypatch.setattr('app.task_manager.detect_photo_faces', lambda image: faces)
        candidate = client.post(f"/api/styling/makeups/{source['id']}/face-fix", json={
            'client_request_id': 'no-single-face', 'source_asset_id': source['asset_id'],
        }).raise_for_status().json()
        failed = completed_candidate(client, project_id, 'makeups', candidate['id'])
        assert failed['status'] == 'failed' and failed['error_code'] == 'face_not_found'
        assert not generator.calls


def test_styling_face_fix_rejects_replaced_uploads_and_missing_references(app_factory):
    with app_factory() as (client, app):
        project_id, source = candidate_source(client, app, 'makeups')
        url = f"/api/styling/makeups/{source['id']}/face-fix"
        body = {'client_request_id': 'missing-face', 'source_asset_id': source['asset_id']}
        with app.state.db.connect() as conn:
            path = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (source['source_asset_id'],)).fetchone()[0]
        original = asset_path(app.state.config, path)
        content = original.read_bytes()
        original.unlink()
        response = client.post(url, json=body)
        assert response.status_code == 409 and response.json()['detail']['code'] == 'reference_missing'
        original.write_bytes(content)
        client.post(f'/api/projects/{project_id}/images', data={'person': 'a'},
                    files={'file': ('replacement.png', content, 'image/png')}).raise_for_status()
        response = client.post(url, json=body)
        assert response.status_code == 409 and response.json()['detail']['code'] == 'candidate_unusable'
