"""Compare the current empty outfit-scene reference with a person-in-scene reference."""

from __future__ import annotations

import json
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.api88 import Api88Generator  # noqa: E402
from app.config import load_config  # noqa: E402
from app.face_swap import FaceFusionSwapper, ScoreItem  # noqa: E402
from app.styling import side_by_side  # noqa: E402
from app.rooms import main_image  # noqa: E402

PROJECT_NAME = '我的婚纱照111'
STYLE_ID = 'french_couture'
ROOM_ID = 'fireplace'
OUTFIT_ID = 'french_illusion_satin'
MODEL = 'gpt-image-2.6-sunburst'
PROVIDER = 'pptoken'
OUT = ROOT / 'data' / 'style-review' / 'person-scene-reference-ab-2026-11-19'

COMPOSITE_PROMPT = (
    '横构图，4:3 比例的真实婚纱摄影照片。第一张图是这对新人的造型照，左边新娘、右边新郎；'
    '第二张图是两人的礼服款式和面料参考；第三张图是壁炉拍摄场景。请生成一张两人穿着第二张图中的礼服、'
    '站在第三张图真实场景中的全身婚纱照片。人物的脸、发型、妆容严格依据第一张图，不改变身份特征；'
    '服饰款式、颜色、面料、头饰和配饰严格依据第二张图；场景家具、墙面、地面、光线方向和影调依据第三张图。'
    '两人自然并肩站在壁炉旁，衣摆和鞋落在地面，人与环境有真实接触阴影，人物与场景透视、光线一致。'
    '写实相机摄影，不添加文字或水印。'
)


def load_experiment_inputs():
    database = ROOT / 'data' / 'vowframe.db'
    connection = sqlite3.connect(f'file:{database}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    project = connection.execute('SELECT * FROM projects WHERE name=?', (PROJECT_NAME,)).fetchone()
    if project is None:
        raise RuntimeError(f'Project not found: {PROJECT_NAME}')
    row = connection.execute(
        "SELECT s.id slot_id,v.id version_id,v.face_scores,asset.file_path image_path,t.prompt,"
        "t.reference_image_ids,t.model_config_snapshot "
        "FROM photo_slots s JOIN photo_versions v ON v.id=s.current_version_id "
        "JOIN image_assets asset ON asset.id=v.image_asset_id "
        "JOIN generation_tasks t ON t.id=v.generation_task_id "
        "WHERE s.project_id=? AND s.kind='preview' AND s.style_id=? AND s.room_id=? AND s.outfit_id=? "
        'ORDER BY s.created_at DESC LIMIT 1',
        (project['id'], STYLE_ID, ROOM_ID, OUTFIT_ID),
    ).fetchone()
    if row is None:
        raise RuntimeError('Matching preview not found')
    model_config = json.loads(row['model_config_snapshot'])
    reference_ids = json.loads(row['reference_image_ids'])
    if len(reference_ids) < 3:
        raise RuntimeError('Preview does not have both looks and its current style-art reference')
    paths = {}
    for asset_id in reference_ids[:3]:
        asset = connection.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
        if asset is None:
            raise RuntimeError(f'Missing reference asset: {asset_id}')
        paths[asset_id] = ROOT / 'data' / asset['file_path']
    originals = []
    for role in ('bride', 'groom'):
        look_id = reference_ids[0] if role == ('bride' if project['person_a_role'] == 'bride' else 'groom') else reference_ids[1]
        source = connection.execute('SELECT source_asset_id FROM image_assets WHERE id=?', (look_id,)).fetchone()
        original_id = source['source_asset_id'] if source and source['source_asset_id'] else look_id
        asset = connection.execute('SELECT file_path FROM image_assets WHERE id=?', (original_id,)).fetchone()
        if asset is None:
            raise RuntimeError(f'Missing {role} source photo')
        originals.append(ROOT / 'data' / asset['file_path'])
    connection.close()

    # Project reference order is bride then groom, as recorded by the preview task.
    bride_id, groom_id, old_art_id = reference_ids[:3]
    return {
        'slot_id': row['slot_id'],
        'version_id': row['version_id'],
        'baseline_scores': json.loads(row['face_scores']) if row['face_scores'] else None,
        'baseline_image': ROOT / 'data' / row['image_path'],
        'prompt': row['prompt'],
        'model_config': model_config,
        'bride_look': paths[bride_id],
        'groom_look': paths[groom_id],
        'old_art': paths[old_art_id],
        'bride_original': originals[0],
        'groom_original': originals[1],
    }


def generator_for(config, model: str, provider: str):
    if provider == 'pptoken':
        if not config.pptoken_api_key:
            raise RuntimeError('PPTOKEN API key is not configured')
        selected = replace(config, base_url=config.pptoken_base_url, api_key=config.pptoken_api_key,
                           model=model, aspect_ratio='4:3', resolution='2K')
    elif provider == '88api':
        selected = replace(config, model=model, aspect_ratio='4:3', resolution='2K')
    else:
        raise RuntimeError(f'Unsupported provider for this experiment: {provider}')
    return Api88Generator(selected, provider=provider), selected


def save_image(generator, paths, prompt, model, ratio, provider, quality, destination):
    content = generator.generate_image(paths, prompt, model, ratio, resolution='2K', provider=provider, quality=quality)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)


def score_images(config, inputs, control: Path, candidate: Path):
    swapper = FaceFusionSwapper(config.facefusion_dir)
    if not swapper.status['available']:
        raise RuntimeError(f"FaceFusion unavailable: {swapper.status['reason']}")
    item = ScoreItem(inputs['bride_original'], inputs['groom_original'], control)
    candidate_item = ScoreItem(inputs['bride_original'], inputs['groom_original'], candidate)
    return swapper.score([item, candidate_item])


def comparison_sheet(control: Path, candidate: Path, scores: list[dict], destination: Path):
    font = ImageFont.load_default(size=24)
    tiles = []
    for label, path, score in (('Control: empty outfit-scene reference', control, scores[0]),
                               ('Test: person-in-scene outfit reference', candidate, scores[1])):
        image = Image.open(path).convert('RGB')
        image.thumbnail((700, 940), Image.Resampling.LANCZOS)
        tile = Image.new('RGB', (740, 1010), 'white')
        tile.paste(image, ((740 - image.width) // 2, 48))
        draw = ImageDraw.Draw(tile)
        draw.text((20, 12), label, fill='black', font=font)
        draw.text((20, 970), f"Bride {score['bride']}, Groom {score['groom']}", fill='black', font=font)
        tiles.append(tile)
    sheet = Image.new('RGB', (1480, 1010), '#dddddd')
    sheet.paste(tiles[0], (0, 0))
    sheet.paste(tiles[1], (740, 0))
    sheet.save(destination, quality=92)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = load_experiment_inputs()
    config = load_config()
    snapshot = inputs['model_config']
    model = snapshot.get('model', MODEL)
    provider = snapshot.get('provider', PROVIDER)
    quality = snapshot.get('gpt_quality', 'max')
    generator, selected_config = generator_for(config, model, provider)

    pair_path = OUT / 'paired-looks.jpg'
    side_by_side([inputs['bride_look'], inputs['groom_look']], pair_path)
    outfit_path = BACKEND / 'app' / 'outfit_images' / f'{OUTFIT_ID}.jpg'
    scene_path = main_image(STYLE_ID, ROOM_ID)
    person_reference = OUT / 'person-scene-outfit.jpg'

    if not person_reference.is_file():
        print('Generating the person-in-scene outfit reference...', flush=True)
        save_image(generator, [pair_path, outfit_path, scene_path], COMPOSITE_PROMPT,
                   model, '4:3', provider, quality, person_reference)

    shot_prompt = inputs['prompt']
    sentence = ('\u56fe\u4e2d\u7684\u670d\u9970\u662f\u65e0\u4eba\u7a7f\u6234\u7684\u5c55\u793a\uff0c'
                '\u4e0d\u53c2\u8003\u5176\u6784\u56fe\u548c\u6446\u653e\u3002')
    if sentence not in inputs['prompt']:
        raise RuntimeError('Could not find the expected reference-role sentence in the saved preview prompt')
    shot_prompt = inputs['prompt'].replace(
        sentence,
        '\u53ea\u53c2\u8003\u56fe\u4e2d\u7684\u670d\u9970\u6b3e\u5f0f\u3001\u9762\u6599\u3001'
        '\u989c\u8272\u548c\u573a\u666f\uff1b\u4e0d\u53c2\u8003\u56fe\u4e2d\u4eba\u7269\u7684\u8eab\u4efd\u3001'
        '\u59ff\u6001\u6216\u6784\u56fe\u3002',
    )
    paired_prompt = shot_prompt
    control = OUT / 'control-empty-reference.png'
    candidate = OUT / 'test-person-reference.png'
    print('Generating control sample with the current reference...', flush=True)
    save_image(generator, [pair_path, inputs['old_art']], paired_prompt,
               model, snapshot.get('aspect_ratio', '3:4'), provider, quality, control)
    print('Generating test sample with the new reference...', flush=True)
    save_image(generator, [pair_path, person_reference], paired_prompt,
               model, snapshot.get('aspect_ratio', '3:4'), provider, quality, candidate)

    scores = score_images(config, inputs, control, candidate)
    comparison = OUT / 'comparison.jpg'
    comparison_sheet(control, candidate, scores, comparison)
    metadata = {
        'project': PROJECT_NAME,
        'style': STYLE_ID,
        'outfit': OUTFIT_ID,
        'room': ROOM_ID,
        'source_preview_version': inputs['version_id'],
        'model': model,
        'provider': provider,
        'resolution': '2K',
        'baseline_preview_scores': inputs['baseline_scores'],
        'fresh_control_scores': scores[0],
        'person_reference_scores': scores[1],
        'delta_vs_fresh_control': {role: round(scores[1][role] - scores[0][role], 3)
                                   for role in ('bride', 'groom')},
        'files': {
            'person_reference': person_reference.name,
            'control_sample': control.name,
            'test_sample': candidate.name,
            'comparison': comparison.name,
        },
    }
    (OUT / 'results.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUT / 'prompt.txt').write_text(paired_prompt, encoding='utf-8')
    print(json.dumps(metadata, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
