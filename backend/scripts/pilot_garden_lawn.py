import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageOps

from ..app.garden_lawn_finish import FinishResult, finish_garden_lawn
from ..app.photo_prep import _yunet_detector, detect_photo_faces


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data'
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))


def album_sources(data_dir: Path) -> list[tuple[str, Path]]:
    database = data_dir / 'vowframe.db'
    with closing(sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True)) as connection:
        rows = connection.execute('''
            WITH base_versions AS (
                SELECT s.kind, s.shot_size, a.file_path,
                    ROW_NUMBER() OVER (PARTITION BY s.id ORDER BY v.version_number DESC) AS rank
                FROM photo_slots s JOIN photo_versions v ON s.id=v.photo_slot_id
                JOIN image_assets a ON a.id=v.image_asset_id
                JOIN generation_tasks t ON t.id=v.generation_task_id
                WHERE s.style_id='garden_lawn' AND t.regenerate_mode IS NULL AND t.source_version_id IS NULL
            )
            SELECT kind, shot_size, file_path FROM base_versions WHERE rank=1 ORDER BY kind, shot_size, file_path
        ''').fetchall()
    return [(shot_size or kind, data_dir / file_path) for kind, shot_size, file_path in rows]


def open_source(path: Path) -> Image.Image:
    with Image.open(path) as handle:
        image = ImageOps.exif_transpose(handle).convert('RGB')
        profile = image.info.get('icc_profile')
        if not profile:
            return image
        import io
        return ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)), SRGB)


def save(image: Image.Image, path: Path):
    image.save(path, quality=96, subsampling=0, icc_profile=SRGB.tobytes())


def preview_row(frames: tuple[Image.Image, ...], labels: tuple[str, ...], size: tuple[int, int]) -> Image.Image:
    width, height = size
    strip = Image.new('RGB', (width * len(frames), height + 26), '#222222')
    draw = ImageDraw.Draw(strip)
    for column, (frame, label) in enumerate(zip(frames, labels, strict=True)):
        thumbnail = ImageOps.contain(frame, size)
        left = column * width
        draw.text((left + 8, 7), label, fill='white')
        strip.paste(thumbnail, (left + (width - thumbnail.width) // 2, 26 + (height - thumbnail.height) // 2))
    return strip


def mask_preview(result: FinishResult) -> Image.Image:
    masks = np.stack((result.face_highlights, result.vegetation, result.fabric), axis=2)
    return Image.fromarray(np.rint(np.clip(masks, 0, 1) * 255).astype(np.uint8))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('images', type=Path, nargs='*')
    parser.add_argument('--out', type=Path, required=True)
    options = parser.parse_args()
    sources = [('input', path) for path in options.images] or album_sources(DATA)
    if not sources:
        parser.error('No garden lawn sources found')
    options.out.mkdir(parents=True, exist_ok=True)
    detector = _yunet_detector()
    rows = []
    records = []
    for index, (label, path) in enumerate(sources, start=1):
        original = open_source(path)
        faces = detect_photo_faces(original, detector)
        result = finish_garden_lawn(original, faces)
        name = f'{index:02d}-{label}'
        save(result.graded, options.out / f'{name}-grade.jpg')
        save(result.finished, options.out / f'{name}-finish.jpg')
        frames = (original, result.graded, result.finished, mask_preview(result))
        labels = (f'{name} Original', 'Grade only', 'Auto finish', 'MASK: red face / green plants / blue whites')
        save(preview_row(frames, labels, (305, 420)), options.out / f'{name}-compare.jpg')
        rows.append(preview_row(frames[:3], labels[:3], (292, 335)))
        records.append({'name': name, 'source': str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path),
                        'size': original.size, 'face_sides': [round(min(face.width, face.height)) for face in faces],
                        'actions': result.actions})
        print(name, records[-1]['face_sides'], result.actions, flush=True)
    comparison = Image.new('RGB', (rows[0].width, sum(row.height for row in rows)))
    for index, row in enumerate(rows):
        comparison.paste(row, (0, index * row.height))
    save(comparison, options.out / 'comparison.jpg')
    (options.out / 'report.json').write_text(json.dumps(records, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
