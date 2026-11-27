"""Install the no-headwear outfit pictures (V7.294) as a second version of each outfit's picture in the database.

The originals (app/outfit_images) stay the first version, 'original'. Each picture in app/outfit_images_v2 is stored as a
ready version of the same outfit picture and made the current one; the Settings page's version list can switch back to the
original at any time. Safe to run again: an outfit that already has its version is left as it is.

    cd backend && .venv/bin/python scripts/install_no_headwear_sources.py [--original]   # --original: select the originals again
"""

import hashlib
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import load_config  # noqa: E402
from app.db import Database, new_id, utc_now  # noqa: E402
from app.storage import save_style_art_image  # noqa: E402
from app.style_art import NO_HEADWEAR_MARK, outfit_product_image, refresh_headpiece_removed, select_source, source_key  # noqa: E402

V2_DIR = BACKEND / 'app' / 'outfit_images_v2'


def main(select_original: bool) -> None:
    config = load_config()
    db = Database(config.db_path)
    with db.connect(write=True) as conn:
        for picture in sorted(V2_DIR.glob('*.jpg')):
            outfit_id = picture.stem
            original = outfit_product_image(outfit_id)
            if original is None:
                print('skip (no original picture):', outfit_id)
                continue
            key = source_key('', outfit_id, None, 'product')
            request_id = f'no-headwear-v2:{outfit_id}:{hashlib.sha256(picture.read_bytes()).hexdigest()[:16]}'
            row = conn.execute('SELECT id FROM style_source_versions WHERE client_request_id=?', (request_id,)).fetchone()
            if row is None:
                version_id = new_id()
                path = save_style_art_image(config, version_id, 'source', picture.read_bytes())
                conn.execute("INSERT INTO style_source_versions (id,source_key,source_version_id,source_path,annotation_path,image_path,"
                             "client_request_id,request_fingerprint,prompt,model,provider,status,created_at,finished_at) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?,?,'ready',?,?)",
                             (version_id, key, 'original', str(original), '', path, request_id, request_id, NO_HEADWEAR_MARK,
                              'gpt-image-2.5', 'pptoken', utc_now(), utc_now()))
                print('installed', outfit_id)
            else:
                version_id = row['id']
            select_source(conn, key, 'original' if select_original else version_id)
        refresh_headpiece_removed(conn)


if __name__ == '__main__':
    main('--original' in sys.argv)
