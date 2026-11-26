"""Inspection, repair planning and exam sampling use no remote service."""

import base64
import io
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.config import Config
from app.db import Database
from app.hand_analysis import HandRegion
from app.inspect_prompts import GENERAL_REPAIR_CLOSING, RECONSTRUCT_OPENING, SYSTEM_PROMPT
from app.inspection import ApiInspector, Finding, InspectionError, InspectionReport, MockInspector, evaluate_likeness, plan_repairs
from app.photo_prep import Face
from scripts.retouch_exam import Sample, inspect_sample, summarize


def finding(**overrides):
    value = {'category': 'hand', 'status': 'repair', 'label': '中央轮廓', 'bbox': [0.2, 0.2, 0.4, 0.4],
             'evidence': ['两处轮廓相连'], 'problems': ['轮廓粘连'], 'goal': '分开两处轮廓',
             'preserve': ['原有姿态'], 'uncertainties': ['遮挡处']}
    return {**value, **overrides}


def report(*findings, tone='ok', composition='ok'):
    return {'summary': '照片巡检', 'findings': list(findings),
            'tone': {'status': tone, 'problem': '肤色偏绿' if tone == 'off' else ''},
            'composition': {'status': composition, 'problem': '人物被裁切' if composition == 'failed' else ''}}


@pytest.mark.parametrize('overrides', [
    {'category': 'face'}, {'status': 'normal'}, {'status': 'uncertain'}, {'bbox': [0.4, 0.2, 0.4, 0.4]},
    {'bbox': [-0.1, 0.2, 0.4, 0.4]}, {'bbox': ['0.2', 0.2, 0.4, 0.4]}, {'evidence': []},
    {'status': 'reconstruct', 'problems': []}, {'goal': '   '}, {'preserve': ['动作'] * 4},
    {'label': '位' * 81}, {'unexpected': True},
])
def test_finding_validation(overrides):
    with pytest.raises(ValueError):
        Finding.model_validate(finding(**overrides))


@pytest.mark.parametrize('invalid', [
    report(*[finding()] * 7),
    {**report(), 'summary': '结' * 201},
    {**report(), 'tone': {'status': 'off', 'problem': ''}},
    {**report(), 'composition': {'status': 'ok', 'problem': '裁切'}},
])
def test_report_validation(invalid):
    with pytest.raises(ValueError):
        InspectionReport.model_validate(invalid)


@pytest.mark.parametrize('status', ['repair', 'reconstruct', 'uncertain'])
def test_hand_prompt_is_identical_and_other_categories_use_general_instructions(status):
    changes = {'status': status}
    if status == 'uncertain':
        changes['goal'] = ''
    hand = Finding.model_validate(finding(**changes))
    assert hand.repair_prompt() == HandRegion.model_validate(
        hand.model_dump(exclude={'category', 'touches_face'})
    ).repair_prompt()
    other = Finding.model_validate(finding(category='hair', **changes)).repair_prompt()
    if status == 'uncertain':
        assert other == ''
    else:
        assert other.endswith(GENERAL_REPAIR_CLOSING)
        assert other.startswith(RECONSTRUCT_OPENING if status == 'reconstruct' else '修复目标')
        assert '必须保留：原有姿态' in other and '遮挡处' in other


def test_api_inspector_uses_director_transport_and_marks_face_overlaps(tmp_path):
    path = tmp_path / 'photo.jpg'
    exif = Image.Exif()
    exif[274] = 6
    Image.new('RGB', (2000, 1000)).save(path, exif=exif)
    value = report(finding(), finding(bbox=[0.5, 0.5, 0.6, 0.6], touches_face=True))
    calls = []

    def response(request):
        calls.append('vision')
        payload = json.loads(request.content)
        assert request.url.path == '/v1/chat/completions'
        assert request.headers['Authorization'] == 'Bearer test-director'
        assert payload['model'] == 'vision' and payload['temperature'] == 0.2
        assert payload['messages'][0]['content'] == SYSTEM_PROMPT
        parts = payload['messages'][1]['content']
        urls = [part['image_url']['url'] for part in parts if part['type'] == 'image_url']
        assert len(urls) == 1
        data = base64.b64decode(urls[0].split(',', 1)[1])
        with Image.open(io.BytesIO(data)) as sent:
            assert sent.format == 'JPEG' and sent.size == (800, 1600) and sent.getexif().get(274) is None
        return httpx.Response(200, json={'choices': [{'message': {'content': '```json\n' + json.dumps(value) + '\n```'}}]})

    def faces(image):
        calls.append('faces')
        assert image.size == (1000, 2000)
        return [Face(260, 500, 100, 200), Face(600, 1040, 100, 120)]

    config = Config(tmp_path, 1, 'mock', 0, director_pptoken_api_key='test-director')
    inspector = ApiInspector(config, transport=httpx.MockTransport(response), detect_faces=faces)
    analysis = inspector.inspect(path, model='vision', provider='pptoken')
    assert calls == ['vision', 'faces']
    assert [item.touches_face for item in analysis.findings] == [True, False]


def test_face_detection_failure_stops_inspection(tmp_path):
    path = tmp_path / 'photo.png'
    Image.new('RGB', (30, 30)).save(path)

    def unavailable(_image):
        raise RuntimeError('detector unavailable')

    with pytest.raises(InspectionError) as exc:
        MockInspector(detect_faces=unavailable).inspect(path, model='mock', provider='88api')
    assert exc.value.code == 'inspection_face_detection_failed'


@pytest.mark.parametrize(('style', 'grade_id'), [('city_story', 'city_soft'), ('french_couture', 'french_soft'),
                                                ('other_style', None)])
def test_plan_rules(style, grade_id):
    analysis = InspectionReport.model_validate(report(
        finding(), finding(status='reconstruct'), finding(status='uncertain', goal=''),
        finding(category='hair', touches_face=True), tone='off', composition='failed',
    ))
    likeness = evaluate_likeness({'bride': 0.5, 'groom': 0.4}, [
        {'bride': 0.72, 'groom': 0.67}, {'bride': 0.9, 'groom': 0.9}, {'bride': 0.6, 'groom': 0.5},
    ])
    assert likeness['bride'].median == 0.72
    steps = plan_repairs(analysis, likeness, {'bride': 'facefusion', 'groom': 'off'}, style)
    assert [(step.kind, step.executable, step.default_selected) for step in steps] == [
        ('face_fix', True, True), ('face_fix', True, False),
        ('regional_edit', True, True), ('regional_edit', True, False),
        ('regional_edit', False, False), ('regional_edit', False, False),
        ('grade', grade_id is not None, False), ('suggest_regenerate', False, False),
    ]
    assert [(step.person, step.method) for step in steps[:2]] == [('bride', 'facefusion'), ('groom', 'off')]
    assert [step.finding_index for step in steps[2:6]] == list(range(4))
    assert [step.prompt for step in steps[2:6]] == [item.repair_prompt() for item in analysis.findings]
    assert steps[6].grade_id == grade_id
    if grade_id is None:
        assert '手动选择' in steps[6].reason


def test_likeness_needs_three_other_scores_per_person_and_a_strict_margin():
    current = {'bride': 0.72, 'groom': 0.2}
    others = [{'bride': 0.76, 'groom': 0.6}, {'bride': 0.77, 'groom': float('nan')}, {'bride': 0.9, 'groom': 0.8}]
    checks = evaluate_likeness(current, others)
    assert checks['bride'].median == 0.77 and not checks['bride'].flagged
    assert checks['groom'].comparison_count == 2 and checks['groom'].median is None and not checks['groom'].flagged
    assert evaluate_likeness({'bride': 0.71999}, others)['bride'].flagged


def seed_photo(db, slot_id, *, picked=False, score=0.8, kind='photo'):
    version = f'{slot_id}-version'
    path = f'{slot_id}.png'
    Image.new('RGB', (100, 200)).save(db.path.parent / path)
    with db.connect(write=True) as conn:
        conn.execute("INSERT OR IGNORE INTO projects(id,name,created_at,updated_at) VALUES ('p','Project','now','now')")
        conn.execute("INSERT OR IGNORE INTO generation_batches(id,project_id,batch_type,client_request_id,created_at) "
                     "VALUES ('b','p','photo','initial','now')")
        conn.execute("INSERT INTO photo_slots(id,project_id,batch_id,kind,style_id,created_at,proof_shown) "
                     "VALUES (?,'p','b',?,'city_story','now',?)", (slot_id, kind, picked))
        conn.execute("INSERT INTO image_assets(id,project_id,file_path,asset_type,created_at) VALUES (?,'p',?,'generated','now')",
                     (slot_id, path))
        conn.execute("INSERT INTO generation_tasks(id,project_id,batch_id,target_slot_id,status,reference_image_ids,"
                     "style_id,prompt,model_config_snapshot,created_at) VALUES (?,'p','b',?,'completed','[]','city_story','拍照','{}','now')",
                     (slot_id, slot_id))
        conn.execute("INSERT INTO photo_versions(id,photo_slot_id,image_asset_id,generation_task_id,version_number,created_at,face_scores) "
                     "VALUES (?,?,?,?,1,'now',?)", (version, slot_id, slot_id, slot_id, json.dumps({'bride': score})))
        conn.execute('UPDATE photo_slots SET current_version_id=? WHERE id=?', (version, slot_id))
    return version


def seed_edit(db, slot, task, prompt, *, kind='crop'):
    name = f'{task}.png'
    overlay = Image.new('RGBA', (100, 200), (0, 0, 0, 255 if kind == 'mask' else 0))
    overlay.paste((255, 0, 0, 0 if kind == 'mask' else 255), (10, 40, 30, 100))
    overlay.save(db.path.parent / name)
    with db.connect(write=True) as conn:
        conn.execute("INSERT INTO image_assets(id,project_id,file_path,asset_type,created_at) VALUES (?,'p',?,'edit','now')",
                     (task, name))
        conn.execute("INSERT INTO generation_tasks(id,project_id,batch_id,target_slot_id,status,reference_image_ids,"
                     "style_id,prompt,model_config_snapshot,regenerate_mode,source_version_id,created_at) "
                     "VALUES (?,'p','b',?,'completed','[]','city_story',?,?,'regional_edit',?,'now')",
                     (task, slot, prompt, json.dumps({'annotation_asset_id': task, 'annotation_kind': kind}), f'{slot}-version'))


def test_inspection_endpoint_saves_and_lists_without_scheduling_an_edit(app_factory):
    with app_factory() as (client, app):
        db = app.state.db
        source = seed_photo(db, 'photo', score=0.55)
        for slot, score in [('other-a', 0.6), ('other-b', 0.8), ('other-c', 0.9)]:
            seed_photo(db, slot, score=score)
        seed_photo(db, 'sample', score=0.61, kind='preview')
        db.set_auto_face_fix_roles(bride='off')
        app.state.inspector = MockInspector(detect_faces=lambda image: [])
        endpoint = '/api/slots/photo/inspect'
        listing = '/api/slots/photo/inspections'
        request = {'source_version_id': source}
        assert client.get(listing).json() == []
        first = client.post(endpoint, json=request)
        second = client.post(endpoint, json=request)
        assert first.status_code == second.status_code == 201, (first.text, second.text)
        record = second.json()
        assert record['source_version_id'] == source
        assert record['likeness']['bride'] == {'score': 0.55, 'comparison_count': 3, 'median': 0.8, 'flagged': True}
        assert record['plan'][0]['method'] == 'off' and record['plan'][1]['prompt'].startswith('修复目标')
        assert client.get(listing).json() == [record, first.json()]
        with db.connect() as conn:
            assert tuple(conn.execute('SELECT model,provider FROM photo_inspections WHERE id=?', (record['id'],)).fetchone()) == (
                'mock', '88api',
            )
            assert conn.execute('SELECT count(*) FROM generation_tasks').fetchone()[0] == 5


def test_inspect_checks_source_before_call_and_again_before_insert(app_factory):
    with app_factory() as (client, app):
        db = app.state.db
        source = seed_photo(db, 'photo')
        calls = []

        def change_source(_image):
            calls.append(source)
            with db.connect(write=True) as conn:
                conn.execute("UPDATE photo_slots SET current_version_id=NULL WHERE id='photo'")
            return []

        app.state.inspector = MockInspector(detect_faces=change_source)
        endpoint = '/api/slots/photo/inspect'
        stale = client.post(endpoint, json={'source_version_id': 'older'})
        assert stale.status_code == 409 and stale.json()['detail']['code'] == 'source_changed'
        assert not calls
        changed = client.post(endpoint, json={'source_version_id': source})
        assert changed.status_code == 409 and changed.json()['detail']['code'] == 'source_changed'
        assert calls == [source] and client.get('/api/slots/photo/inspections').json() == []


def test_exam_dry_run_samples_current_proofs_and_historical_annotation_boxes(tmp_path):
    db = Database(tmp_path / 'vowframe.db')
    db.initialize()
    db.set_director_provider('pptoken')
    db.set_director_model('mock-vision')
    seed_photo(db, 'positive', picked=True)
    seed_photo(db, 'negative', picked=True)
    seed_photo(db, 'unpicked')
    seed_edit(db, 'positive', 'hand-edit', '修正手指', kind='mask')
    seed_edit(db, 'positive', 'accessory-edit', '补齐耳环')
    seed_edit(db, 'positive', 'face-edit', '修正眼睛')
    before = db.path.read_bytes()
    out = tmp_path / 'report.json'
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'retouch_exam.py'
    result = subprocess.run([sys.executable, str(script), '--dry-run', '--data-dir', str(tmp_path), '--out', str(out)],
                            capture_output=True, text=True, check=True)
    lines = result.stdout.splitlines()
    samples = [json.loads(line.split(' ', 1)[1]) for line in lines[:-1]]
    assert {sample['task_id']: sample['bbox'] for sample in samples} == {
        'hand-edit': [0.1, 0.2, 0.3, 0.5], 'accessory-edit': [0.1, 0.2, 0.3, 0.5], 'negative': None,
    }
    summary = json.loads(lines[-1])
    assert summary['model'] == 'mock-vision' and summary['provider'] == 'pptoken'
    assert summary['negative_signal'] == 'proof_shown=1'
    assert summary['planned_model_calls'] == 3 and summary['model_calls'] == 0
    assert db.path.read_bytes() == before and not out.exists()


def test_exam_metrics_distinguish_category_uncertainty_and_false_alarms(tmp_path):
    path = tmp_path / 'photo.png'
    Image.new('RGB', (100, 200)).save(path)
    value = report(finding(category='hair', bbox=[0.2, 0.2, 0.26, 0.4]), finding(status='uncertain', goal=''))
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(value)}}]})
    )
    config = Config(tmp_path, 1, 'mock', 0, director_api_key='test-director')
    inspector = ApiInspector(config, transport=transport, detect_faces=lambda image: [])
    kwargs = dict(inspector=inspector, model='vision', provider='88api')
    positive = inspect_sample(Sample('p', 's', 'v', 't', path, '修正手指', 'hand', [0.2, 0.2, 0.4, 0.4]), **kwargs)
    negative = inspect_sample(Sample('p', 's2', 'v2', 't2', path, '拍照'), **kwargs)
    metrics = summarize([positive, negative, {'error': {'code': 'inspection_failed'}}])
    assert metrics['positive_recall'] == 0 and metrics['any_category_recall'] == 1
    assert metrics['recall_including_uncertain'] == 1
    assert metrics['negative_false_alarm_rate'] == 1 and metrics['mean_findings_per_negative'] == 2
    assert metrics['errors'] == 1 and metrics['tone'] == metrics['composition'] == {'ok': 2}
