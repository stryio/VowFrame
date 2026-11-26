"""Sample historical retouches and assess inspection on their original images."""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from math import isclose
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageOps

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import Config, load_config  # noqa: E402
from app.db import Database  # noqa: E402
from app.director import director_key_problem  # noqa: E402
from app.inspection import ApiInspector, InspectionError  # noqa: E402
from app.models import DIRECTOR_PROVIDERS  # noqa: E402
from app.regional_edit import oriented_size  # noqa: E402
from app.storage import asset_path  # noqa: E402

MIN_COVERAGE = 0.30
KEYWORDS = (
    ('hand', ('手', '指', '握', '拇')),
    ('accessory', ('胸花', '耳环', '项链', '头饰', '捧花', '花')),
    ('hair', ('头发', '发型')),
    ('extra', ('去掉', '多出', '多余')),
    ('clothing', ('衣', '裙', '袖', '领', '手套')),
)


@dataclass(frozen=True)
class Sample:
    project_id: str
    slot_id: str
    source_version_id: str
    task_id: str
    path: Path
    prompt: str
    label: str | None = None
    bbox: list[float] | None = None

    def details(self) -> dict:
        return dict(project_id=self.project_id, slot_id=self.slot_id, source_version_id=self.source_version_id,
                    task_id=self.task_id, label=self.label, bbox=self.bbox)


def prompt_label(prompt: str) -> str:
    # A glove is clothing. Ignore its 手 when checking standalone hand keywords.
    for category, words in KEYWORDS:
        text = prompt.replace('手套', '') if category == 'hand' else prompt
        if any(word in text for word in words):
            return category
    return 'unknown'


def annotation_box(path: Path, source: Path, kind: str | None) -> list[float]:
    width, height = oriented_size(source)
    with Image.open(path) as annotation:
        if (annotation.format != 'PNG' or annotation.size != (width, height)
                or ('A' not in annotation.getbands() and 'transparency' not in annotation.info)):
            raise ValueError('Invalid annotation')
        alpha = annotation.convert('RGBA').getchannel('A')
        box = (ImageOps.invert(alpha) if kind == 'mask' else alpha).getbbox()
    if box is None:
        raise ValueError('Empty annotation')
    x0, y0, x1, y1 = box
    return [x0 / width, y0 / height, x1 / width, y1 / height]


def positive_samples(conn: sqlite3.Connection, config: Config) -> list[Sample]:
    rows = conn.execute(
        "SELECT t.project_id,t.target_slot_id,t.id,t.prompt,t.source_version_id,source.file_path,"
        "annotation.file_path AS annotation_path,json_extract(t.model_config_snapshot,'$.annotation_kind') AS kind "
        "FROM generation_tasks t JOIN photo_versions v ON v.id=t.source_version_id AND v.photo_slot_id=t.target_slot_id "
        "JOIN image_assets source ON source.id=v.image_asset_id "
        "JOIN image_assets annotation ON annotation.id=json_extract(t.model_config_snapshot,'$.annotation_asset_id') "
        "WHERE t.status='completed' AND t.regenerate_mode='regional_edit' ORDER BY t.id"
    )
    samples = []
    for row in rows:
        prompt = row['prompt']
        if any(word in prompt for word in ('眼', '脸', '五官')):
            continue
        try:
            path = asset_path(config, row['file_path'])
            bbox = annotation_box(asset_path(config, row['annotation_path']), path, row['kind'])
        except (OSError, ValueError, Image.DecompressionBombError):
            continue  # Both historical assets must be usable to establish a ground-truth box.
        samples.append(Sample(row['project_id'], row['target_slot_id'], row['source_version_id'], row['id'],
                              path, prompt, prompt_label(prompt), bbox))
    return samples


def negative_samples(conn: sqlite3.Connection, config: Config) -> tuple[str, list[Sample]]:
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(photo_slots)')}
    if 'proof_shown' in columns:
        signal, picked = 'proof_shown=1', 's.proof_shown=1'
    elif 'proof_number' in columns:
        signal, picked = 'proof_number IS NOT NULL', 's.proof_number IS NOT NULL'
    else:
        signal, picked = '无选片记录列，使用未修过的当前版本', '1'
    # Proof exports accept both album photos and samples. A completed swap also counts as a face correction.
    rows = conn.execute(
        "SELECT s.project_id,s.id AS slot_id,v.id AS version_id,t.id AS task_id,t.prompt,a.file_path "
        "FROM photo_slots s JOIN photo_versions v ON v.id=s.current_version_id AND v.photo_slot_id=s.id "
        "JOIN generation_tasks t ON t.id=v.generation_task_id JOIN image_assets a ON a.id=v.image_asset_id "
        f"WHERE {picked} AND NOT EXISTS (SELECT 1 FROM generation_tasks repair WHERE repair.target_slot_id=s.id "
        "AND repair.status='completed' AND repair.regenerate_mode IN ('regional_edit','face_fix','face_swap','hand_fix')) "
        "ORDER BY s.id"
    )
    samples = []
    for row in rows:
        try:
            path = asset_path(config, row['file_path'])
            oriented_size(path)
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        samples.append(Sample(row['project_id'], row['slot_id'], row['version_id'], row['task_id'], path, row['prompt']))
    return signal, samples


def covers_box(finding: list[float], truth: list[float]) -> bool:
    x0, y0, x1, y1 = truth
    left, top, right, bottom = finding
    overlap = max(0, min(x1, right) - max(x0, left)) * max(0, min(y1, bottom) - max(y0, top))
    coverage = overlap / ((x1 - x0) * (y1 - y0))
    return coverage >= MIN_COVERAGE or isclose(coverage, MIN_COVERAGE)


def inspect_sample(sample: Sample, *, inspector: ApiInspector, model: str, provider: str) -> dict:
    row = {**sample.details(), 'prompt': sample.prompt, 'set': 'positive' if sample.bbox is not None else 'negative'}
    start = perf_counter()
    try:
        report = inspector.inspect(sample.path, model=model, provider=provider)
    except InspectionError as exc:
        row['error'] = {'code': exc.code, 'message': exc.message}
    except (OSError, ValueError, Image.DecompressionBombError):
        row['error'] = {'code': 'invalid_image', 'message': '无法读取照片，或照片超过巡检支持的尺寸'}
    else:
        row.update(report.model_dump(mode='json'))
        if sample.bbox is not None:
            overlapping = [finding for finding in report.findings if covers_box(finding.bbox, sample.bbox)]
            confirmed = [finding for finding in overlapping if finding.status != 'uncertain']
            row['hit'] = any(finding.category == sample.label for finding in confirmed)
            row['any_category_hit'] = bool(confirmed)
            row['hit_including_uncertain'] = any(finding.category == sample.label for finding in overlapping)
        else:
            row['false_alarm'] = any(finding.status == 'repair' for finding in report.findings)
    row['elapsed_ms'] = round((perf_counter() - start) * 1000, 1)
    return row


def summarize(rows: list[dict]) -> dict:
    def rate(hits: int, count: int) -> float | None:
        return hits / count if count else None

    reports = [row for row in rows if 'error' not in row]
    positives = [row for row in reports if row['set'] == 'positive']
    negatives = [row for row in reports if row['set'] == 'negative']
    labelled = [row for row in positives if row['label'] != 'unknown']
    totals = Counter(row['label'] for row in labelled)
    hits = Counter(row['label'] for row in labelled if row['hit'])
    return {
        'successful_positives': len(positives), 'successful_negatives': len(negatives),
        'errors': len(rows) - len(reports), 'unknown_positives': len(positives) - len(labelled),
        'positive_recall': rate(sum(row['hit'] for row in labelled), len(labelled)),
        'any_category_recall': rate(sum(row['any_category_hit'] for row in positives), len(positives)),
        'recall_including_uncertain': rate(sum(row['hit_including_uncertain'] for row in labelled), len(labelled)),
        'per_category_recall': {label: {'hits': hits[label], 'total': count, 'recall': rate(hits[label], count)}
                                for label, count in sorted(totals.items())},
        'negative_false_alarm_rate': rate(sum(row['false_alarm'] for row in negatives), len(negatives)),
        'mean_findings_per_negative': rate(sum(len(row['findings']) for row in negatives), len(negatives)),
        'tone': dict(Counter(row['tone']['status'] for row in reports)),
        'composition': dict(Counter(row['composition']['status'] for row in reports)),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description='Evaluate the photo inspector on historical retouches.')
    parser.add_argument('--data-dir', type=Path, default=Path('./data'))
    parser.add_argument('--positives', type=int, default=30)
    parser.add_argument('--negatives', type=int, default=20)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--out', type=Path, default=Path('exam.json'))
    parser.add_argument('--provider', choices=DIRECTOR_PROVIDERS)
    parser.add_argument('--model')
    parser.add_argument('--concurrency', type=int, choices=range(1, 5), default=1)
    args = parser.parse_args(argv)
    if min(args.positives, args.negatives) < 0:
        parser.error('sample counts must be non-negative')
    config = replace(load_config(), data_dir=args.data_dir)
    db = Database(config.db_path, read_only=True)
    try:
        provider = args.provider or db.get_director_provider()
        model = args.model or db.get_director_model(provider)
        with db.connect() as conn:
            positives = positive_samples(conn, config)
            signal, negatives = negative_samples(conn, config)
    except sqlite3.Error as exc:
        parser.error(f'无法读取数据库 {config.db_path}：{exc}')
    rng = random.Random(args.seed)
    chosen_positives = rng.sample(positives, min(args.positives, len(positives)))
    chosen_negatives = rng.sample(negatives, min(args.negatives, len(negatives)))
    samples = chosen_positives + chosen_negatives
    selection = {
        'provider': provider, 'model': model, 'seed': args.seed, 'negative_signal': signal,
        'available_positives': len(positives), 'available_negatives': len(negatives),
        'selected_positives': len(chosen_positives), 'selected_negatives': len(chosen_negatives),
        'positive_labels': dict(Counter(sample.label for sample in chosen_positives)),
        'planned_model_calls': len(samples),
    }
    if args.dry_run:
        for sample in samples:
            group = 'positive' if sample.bbox is not None else 'negative'
            print(group, json.dumps(sample.details(), ensure_ascii=False))
        print(json.dumps({**selection, 'model_calls': 0}, ensure_ascii=False))
        return

    if samples and not model:
        parser.error('请配置 AI 导演模型或指定 --model')
    if samples and (problem := director_key_problem(config, provider)):
        parser.error(problem)
    if args.out.resolve() == config.db_path.resolve():
        parser.error('输出路径必须与数据库不同')
    inspect = partial(inspect_sample, inspector=ApiInspector(config), model=model, provider=provider)
    if args.concurrency == 1:
        rows = list(map(inspect, samples))
    else:
        with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
            rows = list(executor.map(inspect, samples))
    result = {**selection, 'metrics': summarize(rows), 'samples': rows}
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result['metrics'], ensure_ascii=False))


if __name__ == '__main__':
    main()
