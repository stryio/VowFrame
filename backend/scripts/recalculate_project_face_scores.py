"""Recalculate ArcFace and LVFace scores for every scored image in one project."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import load_config  # noqa: E402
from app.db import Database  # noqa: E402
from app.face_swap import FaceFusionSwapper, ScoreItem, single_person_score  # noqa: E402
from app.styling import uploaded_asset_id  # noqa: E402

CHUNK_SIZE = 20


def asset_file(conn, config, asset_id):
    row = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
    path = config.data_dir / row['file_path'] if row else None
    return path if path is not None and path.is_file() else None


def collect_project_images(conn, config, project):
    items, records, missing = [], [], 0

    def add(record, bride_id, groom_id, target_id):
        nonlocal missing
        bride = asset_file(conn, config, bride_id)
        groom = asset_file(conn, config, groom_id)
        target = asset_file(conn, config, target_id)
        if not bride or not groom or not target:
            missing += 1
            return
        items.append(ScoreItem(bride, groom, target))
        records.append(record)

    versions = conn.execute(
        'SELECT version.id,task.reference_image_ids FROM photo_versions version '
        'JOIN photo_slots slot ON slot.id=version.photo_slot_id '
        'JOIN generation_tasks task ON task.id=version.generation_task_id '
        'WHERE slot.project_id=? ORDER BY version.created_at,version.rowid', (project['id'],),
    )
    for row in versions:
        references = json.loads(row['reference_image_ids'])[:2]
        if len(references) != 2:
            missing += 1
            continue
        bride_id, groom_id = (uploaded_asset_id(conn, asset_id) for asset_id in references)
        add(('photo_versions', row['id'], None), bride_id, groom_id, _version_asset(conn, row['id']))

    looks = conn.execute(
        "SELECT id,role,source_asset_id,image_asset_id,makeup_asset_id,makeup_id FROM looks "
        "WHERE project_id=? AND status='ready' AND discarded_at IS NULL AND image_asset_id IS NOT NULL "
        'ORDER BY created_at,rowid', (project['id'],),
    )
    for look in looks:
        source_id = uploaded_asset_id(conn, look['source_asset_id'])
        add(('looks', look['id'], 'face_score', look['role']), source_id, source_id, look['image_asset_id'])
        if look['makeup_asset_id'] and not look['makeup_id']:
            add(('looks', look['id'], 'makeup_face_score', look['role']), source_id, source_id,
                look['makeup_asset_id'])

    makeups = conn.execute(
        "SELECT id,role,source_asset_id,image_asset_id FROM makeups "
        "WHERE project_id=? AND status='ready' AND discarded_at IS NULL AND image_asset_id IS NOT NULL "
        'ORDER BY created_at,rowid', (project['id'],),
    )
    for makeup in makeups:
        source_id = uploaded_asset_id(conn, makeup['source_asset_id'])
        add(('makeups', makeup['id'], None, makeup['role']), source_id, source_id, makeup['image_asset_id'])
    return items, records, missing


def _version_asset(conn, version_id):
    row = conn.execute('SELECT image_asset_id FROM photo_versions WHERE id=?', (version_id,)).fetchone()
    return row['image_asset_id'] if row else None


def write_scores(conn, record, arcface, lvface):
    table, row_id, column, *role_values = record
    if table == 'photo_versions':
        conn.execute("UPDATE photo_versions SET face_scores=?,lvface_scores=?,face_scores_basis='upload' WHERE id=?",
                     (json.dumps(arcface), json.dumps(lvface) if lvface is not None else None, row_id))
        return
    role = role_values[0]
    arcface_score = single_person_score(arcface, role)
    lvface_score = single_person_score(lvface, role)
    if table == 'makeups':
        conn.execute('UPDATE makeups SET face_score=?,lvface_face_score=? WHERE id=?',
                     (arcface_score, lvface_score, row_id))
        conn.execute('UPDATE looks SET makeup_face_score=?,lvface_makeup_face_score=? WHERE makeup_id=?',
                     (arcface_score, lvface_score, row_id))
        return
    lv_column = {'face_score': 'lvface_face_score', 'makeup_face_score': 'lvface_makeup_face_score'}[column]
    conn.execute(f'UPDATE looks SET {column}=?,{lv_column}=? WHERE id=?',
                 (arcface_score, lvface_score, row_id))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-name', required=True)
    args = parser.parse_args()

    config = load_config()
    if config.facefusion_dir is None:
        parser.error('本地配置没有设置 facefusion_dir')
    db = Database(config.db_path)
    swapper = FaceFusionSwapper(config.facefusion_dir)
    if not swapper.status['available']:
        parser.error(swapper.status['reason'])

    with db.connect(write=True) as conn:
        projects = conn.execute('SELECT * FROM projects WHERE name=?', (args.project_name,)).fetchall()
        if len(projects) != 1:
            parser.error(f'项目名应唯一匹配一条记录，实际匹配 {len(projects)} 条')
        project = projects[0]
        pending = conn.execute(
            'SELECT EXISTS(SELECT 1 FROM photo_versions version JOIN photo_slots slot ON slot.id=version.photo_slot_id '
            'WHERE slot.project_id=? AND version.face_score_pending=1 '
            'UNION ALL SELECT 1 FROM looks WHERE project_id=? AND face_score_pending=1 '
            'UNION ALL SELECT 1 FROM makeups WHERE project_id=? AND face_score_pending=1)',
            (project['id'], project['id'], project['id']),
        ).fetchone()[0]
        active = conn.execute(
            "SELECT COUNT(*) FROM generation_tasks WHERE project_id=? AND status IN ('waiting','running')",
            (project['id'],),
        ).fetchone()[0]
        if pending or active:
            parser.error('项目仍有生成或评分任务，请等它们结束后再重算')
        items, records, missing = collect_project_images(conn, config, project)
        for table in ('photo_versions', 'looks', 'makeups'):
            ids = [(record[1],) for record in records if record[0] == table]
            conn.executemany(f'UPDATE {table} SET face_score_pending=1 WHERE id=?', ids)

    try:
        completed = 0
        for start in range(0, len(items), CHUNK_SIZE):
            end = min(start + CHUNK_SIZE, len(items))
            scores = swapper.score_models(items[start:end])
            with db.connect(write=True) as conn:
                for index in range(start, end):
                    write_scores(conn, records[index], scores['arcface'][index - start], scores['lvface'][index - start])
                    table, row_id = records[index][:2]
                    conn.execute(f'UPDATE {table} SET face_score_pending=0 WHERE id=?', (row_id,))
            completed = end
            print(f'已重算 {completed}/{len(items)} 张')
    finally:
        with db.connect(write=True) as conn:
            conn.execute(
                'UPDATE photo_versions SET face_score_pending=0 WHERE photo_slot_id IN '
                '(SELECT id FROM photo_slots WHERE project_id=?)', (project['id'],))
            for table in ('looks', 'makeups'):
                conn.execute(f'UPDATE {table} SET face_score_pending=0 WHERE project_id=?', (project['id'],))
    print(json.dumps({'project': args.project_name, 'images_scored': completed, 'missing_images': missing},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
