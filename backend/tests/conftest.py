"""Isolated local apps and deterministic provider controls."""

import base64
import io
import os
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
import httpx
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

# Set before importing app.main: its module-level app must never select a paid
# provider from a developer's local configuration during test collection.
os.environ['VOWFRAME_GENERATOR'] = 'mock'
os.environ['VOWFRAME_LOCAL_CONFIG'] = str(Path(__file__).resolve().parent / 'config.local.test-missing.json')

from app.config import Config
from app.main import create_app
from app.photo_prep import Face, PassthroughPhotoPreparer
from app.prompts import DEFAULT_PREVIEW_STYLE_IDS

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a/EcAAAAASUVORK5CYII=')


@pytest.fixture(autouse=True)
def force_mock_generator(monkeypatch, tmp_path):
    monkeypatch.setenv('VOWFRAME_GENERATOR', 'mock')
    monkeypatch.setenv('VOWFRAME_LOCAL_CONFIG', str(tmp_path / 'config.local.json'))
    monkeypatch.delenv('VOWFRAME_FACE_SWAPPER', raising=False)

    def forbid_network(*args, **kwargs):
        raise AssertionError('Tests must use an injected transport; real network calls are forbidden')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbid_network)


class ScriptedGenerator:
    def __init__(self, outcomes=()):
        self.outcomes = list(outcomes)
        self.calls = []
        self.models = []
        self.aspect_ratios = []
        self.providers = []
        self.qualities = []
        self.resolutions = []
        self.edits = []
        self.lock = threading.Lock()

    def generate_image(self, images: list[Path], prompt: str, model: str, aspect_ratio: str,
                       resolution: str | None = None, provider: str | None = None, quality: str | None = None,
                       edit=None) -> bytes:
        with self.lock:
            self.calls.append((list(images), prompt, time.monotonic()))
            self.models.append(model)
            self.providers.append(provider)
            self.qualities.append(quality)
            self.resolutions.append(resolution)
            self.edits.append(edit)
            self.aspect_ratios.append(aspect_ratio)
            outcome = self.outcomes.pop(0) if self.outcomes else None
        if isinstance(outcome, Exception):
            raise outcome
        return _png_of(images[0]) if images else PNG  # no images: a picture from words (the style art)


def _png_of(path: Path) -> bytes:
    """The first reference, as the picture the model answers with. The paired looks are a JPEG since V7.144; a shot
    made from them comes back as a PNG, as the models answer."""
    content = path.read_bytes()
    if not path.name.endswith(('-looks.jpg', '-sides.jpg')):
        return content
    with Image.open(io.BytesIO(content)) as source:
        picture = source.convert('RGB')
    if picture.width < 120 or picture.height < 80:
        picture = picture.resize((160, 120))
    output = io.BytesIO()
    picture.save(output, 'PNG')
    return output.getvalue()


def _test_faces(picture: Image.Image) -> list[Face]:
    return [Face(picture.width * left, picture.height / 4, picture.width / 5, picture.height / 3)
            for left in (0.15, 0.65)]


def _test_face_mask(picture: Image.Image, box: tuple[float, float, float, float]) -> np.ndarray:
    left, top, width, height = map(round, box)
    probability = np.zeros((picture.height, picture.width), np.float32)
    probability[top:top + height, left:left + width] = 1
    return probability


class BlockingGenerator(ScriptedGenerator):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.models = []

    def generate_image(self, images: list[Path], prompt: str, model: str, aspect_ratio: str, **_) -> bytes:
        with self.lock:
            self.calls.append((list(images), prompt, time.monotonic()))
            self.models.append(model)
            self.aspect_ratios.append(aspect_ratio)
        self.started.set()
        if not self.release.wait(10):
            raise RuntimeError('Test generator was not released')
        return _png_of(images[0])


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    @contextmanager
    def factory(*, generator=None, face_swapper=None, concurrency=2, data_dir=None, auto_face_fix='off', stylist=None,
                style_art='off'):
        config = Config(data_dir or tmp_path / 'data', concurrency, 'mock', 0)
        # Test photos are tiny placeholders without faces; photo preparation has its own tests.
        # Styled photos (V4.0) are edited by their own scripted model, so tests counting shot requests are not
        # thrown off by the styling edits; app.state.stylist lets a test inspect them.
        stylist = stylist or ScriptedGenerator()
        app = create_app(config, generator, face_swapper, PassthroughPhotoPreparer(), stylist)
        app.state.stylist = stylist
        monkeypatch.setattr('app.task_manager.detect_photo_faces', _test_faces)
        monkeypatch.setattr(app.state.task_manager._face_parser, 'face_skin', _test_face_mask)
        monkeypatch.setattr(app.state.director, 'translate_image_prompt', lambda prompt, target_language='en': prompt)
        # uvicorn[standard] uses uvloop on this Linux/Python 3.14 environment.
        # Match that loop in TestClient to avoid the stdlib portal wake-up stall.
        with TestClient(app, backend_options={'use_uvloop': True}) as client:
            # Most tests count tasks of one kind; automatic face fixes are opted into where they are the subject.
            app.state.db.set_auto_face_fix(auto_face_fix)
            # The style art (V7.33) adds a reference and three edits to every new shot; its own tests opt in.
            app.state.db.set_style_art_mode(style_art)
            try:
                yield client, app
            finally:
                if isinstance(generator, BlockingGenerator):
                    generator.release.set()
    return factory


@pytest.fixture
def client_app(app_factory):
    with app_factory() as pair:
        yield pair


def create_project(client, *, upload=True, role='bride'):
    response = client.post('/api/projects', json={})
    assert response.status_code == 201, response.text
    project = response.json()
    if role != 'bride':
        project = client.patch(f"/api/projects/{project['id']}", json={'person_a_role': role}).json()
    if upload:
        for person in ('a', 'b'):
            response = client.post(f"/api/projects/{project['id']}/images", data={'person': person}, files={'file': (person + '.png', PNG, 'image/png')})
            assert response.status_code == 200, response.text
            project = response.json()
    return project


# Batch-mechanics tests count tasks; pin them to six styles so adding styles does not change their numbers.
DEFAULT_TEST_STYLE_IDS = ['seaside_sunset', 'flower_house', 'city_story', 'forest_film', 'garden_lawn', 'chinese_celebration']


def ensure_makeup(client, project_id, style_id):
    """Give the bride a selected, ready makeup for this style (V7.8), or with style_id None the groom a retouched
    photo (V7.22), unless they have one; returns its id."""
    detail = client.get(f'/api/projects/{project_id}').json()
    role = 'bride' if style_id is not None else 'groom'
    person = next(which for which in ('a', 'b') if detail[f'person_{which}']['role'] == role)
    current = next((item for item in detail['makeups'] if item['person'] == person and item['style_id'] == style_id
                    and item['selected'] and item['usable']), None)
    if current is not None:
        return current['id']
    response = client.post(f'/api/projects/{project_id}/makeups', json={
        'client_request_id': f'makeup-{uuid.uuid4()}', 'person': person, 'style_id': style_id, 'count': 1})
    assert response.status_code == 201, response.text
    makeup_id = response.json()[0]['id']
    makeup = wait_until(lambda: next(item for item in client.get(f'/api/projects/{project_id}').json()['makeups'] if item['id'] == makeup_id),
                        lambda item: item['status'] in ('ready', 'failed', 'interrupted'))
    assert makeup['status'] == 'ready', makeup
    assert client.post(f'/api/makeups/{makeup_id}/select').status_code == 200
    return makeup_id


def ensure_looks(client, project_id, style_ids=None):
    """Give the groom a selected look and the bride a selected look for each style (V7.0) unless they have usable
    ones; returns the project detail.

    The bride gets an updo, which every style accepts; with short hair she keeps her own.
    """
    style_ids = style_ids or DEFAULT_TEST_STYLE_IDS
    detail = client.get(f'/api/projects/{project_id}').json()
    person = {detail[f'person_{which}']['role']: which for which in ('a', 'b')}
    bride_hair = 'keep' if detail['bride_hair_length'] == 'short' else 'low_bun'
    bodies = []
    if detail['style_looks'][style_ids[0]]['groom'] is None:
        bodies.append({'person': person['groom'], 'items': [{'hairstyle_id': 'keep'}]})
    bodies.extend({'person': person['bride'], 'style_id': style_id, 'items': [{'hairstyle_id': bride_hair}]}
                  for style_id in style_ids if detail['style_looks'][style_id]['bride'] is None)
    look_ids = []
    for body in bodies:
        ensure_makeup(client, project_id, body.get('style_id'))
        response = client.post(f'/api/projects/{project_id}/looks', json={'client_request_id': f'look-{uuid.uuid4()}', **body})
        assert response.status_code == 201, response.text
        look_ids.append(response.json()[0]['id'])
    for look_id in look_ids:
        look = wait_until(lambda: next(item for item in client.get(f'/api/projects/{project_id}').json()['looks'] if item['id'] == look_id),
                          lambda item: item['status'] in ('ready', 'failed', 'interrupted'))
        assert look['status'] == 'ready', look
        assert client.post(f'/api/looks/{look_id}/select').status_code == 200
    return client.get(f'/api/projects/{project_id}').json()


def preview_batch(client, project_id, *, request_id='request-1', style_ids=None, model=None):
    style_ids = style_ids or DEFAULT_TEST_STYLE_IDS
    ensure_looks(client, project_id, style_ids)
    body = {'client_request_id': request_id, 'style_ids': style_ids}
    if model is not None:
        body['model'] = model
    response = client.post(f'/api/projects/{project_id}/previews', json=body)
    assert response.status_code == 201, response.text
    return response.json()


def create_director_photo_batch(client, project_id, preview_slot_id, *, request_id, count=4, model=None):
    draft_response = client.post(f'/api/projects/{project_id}/moment-drafts', json={
        'preview_slot_id': preview_slot_id, 'count': count,
    })
    assert draft_response.status_code == 201, draft_response.text
    body = {'client_request_id': request_id, 'draft_id': draft_response.json()['id']}
    if model is not None:
        body['model'] = model
    return client.post(f'/api/projects/{project_id}/photo-batches', json=body)


def uploaded_ids(app, asset_ids):
    """Each reference as the uploaded photo it stands for: a styled photo (V4.0) maps to its source photo."""
    with app.state.db.connect() as conn:
        result = []
        for asset_id in asset_ids:
            row = conn.execute('SELECT asset_type,source_asset_id FROM image_assets WHERE id=?', (asset_id,)).fetchone() if asset_id else None
            result.append(row['source_asset_id'] if row is not None and row['asset_type'] == 'styled' else asset_id)
        return result


def wait_until(callback, predicate, *, timeout=5):
    deadline = time.monotonic() + timeout
    value = None
    while time.monotonic() < deadline:
        value = callback()
        if predicate(value):
            return value
        time.sleep(.01)
    raise AssertionError(f'Timed out waiting for expected state; last value: {value}')


def wait_batch(client, batch_id, *, status='completed', timeout=5):
    return wait_until(lambda: client.get(f'/api/batches/{batch_id}').json(), lambda batch: batch['status'] == status,
                      timeout=timeout)
