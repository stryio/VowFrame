"""Style art (V7.33, docs/prompts.md section 12): one picture per live style of its outfit, worn by no one, standing
in the style's main scene. Shots copy the clothes and the place from it.

The art is shared by every project. It is made the first time a shot needs it (or when the user asks for it again),
in three edits: the outfit on white, the empty scene, and the two put together.

V7.34: a style with rooms (app/rooms.py) has one art per area of each room. The empty scene is then the area's
picture from the repository (no edit), and the outfit on white is shared by all of the outfit's arts, so every
area wears the same clothes and a new area costs one edit, the combination. A project's task refers to the art
through an image_assets row of its own whose file path is the shared file, so every per-project rule (asset lookup,
stale checks, deleting a project) keeps working and never removes the shared file.
"""

import io
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .config import Config
from .db import new_id
from .prompts import set_headpiece_removed, STYLE_ART_ASPECT_RATIO, STYLE_ART_COMBINE_ASPECT_RATIO, STYLE_OUTFITS, has_style_art, style_art_version
from .rooms import area_image, main_image, room_image_version, room_placed
from .storage import asset_path

STYLE_ART_ASSET_TYPE = 'style_art'
PLACED_ART_ASPECT_RATIO = '3:2'
# User 11-26: 韩系缎面抹胸直身长裙 uses its 2K outfit picture again; the 4K file stays on disk but is unused.
PLACED_STYLE_ART_4K_GROUPS: set[tuple[str, str, str]] = set()
STYLE_ART_4K_MIN_PIXELS = 8_000_000
STYLE_ART_SHOT_LONG_EDGE = 2048
# V7.35: outfit-on-white pictures made and checked before an outfit went live; an art of such an outfit starts from
# this file instead of a paid edit.
OUTFIT_IMAGE_DIR = Path(__file__).resolve().parent / 'outfit_images'
LIBRARY_OUTFIT_IMAGES: dict[str, Path] = {}


def outfit_product_image(outfit_id: str) -> Path | None:
    path = LIBRARY_OUTFIT_IMAGES.get(outfit_id, OUTFIT_IMAGE_DIR / f'{outfit_id}.jpg')
    return path if path.is_file() else None


def style_art_master_resolution(style_id: str, outfit_id: str, room: str | None) -> str | None:
    return '4K' if (style_id, outfit_id, room) in PLACED_STYLE_ART_4K_GROUPS else None


def master_source(path: Path) -> Path:
    return path.with_name(f'{path.stem}_4k.jpg')


def default_outfit(style_id: str) -> str:
    return STYLE_OUTFITS[style_id][0]


def source_key(style_id: str, outfit_id: str, room: str | None, kind: str, use_master: bool = True) -> str:
    identity = ((style_id, room, room_image_version(style_id, room)) if kind == 'scene' and room is not None else
                (style_id,) if kind == 'scene' else (outfit_id, style_art_version(outfit_id)))
    if use_master and style_art_master_resolution(style_id, outfit_id, room):
        identity += (style_id, room, outfit_id, '4K')
    return json.dumps((kind, *identity), separators=(',', ':'))


def source_original(conn, config: Config, style_id: str, outfit_id: str, room: str | None, kind: str) -> Path | None:
    path = (main_image(style_id, room) if room is not None else None) if kind == 'scene' else outfit_product_image(outfit_id)
    if kind == 'product' and style_art_master_resolution(style_id, outfit_id, room):
        path = master_source(path) if path else None
    elif path is None and kind == 'product':
        stored = shared_product(conn, config, outfit_id)
        path = asset_path(config, stored) if stored else None
    elif path is None and kind == 'scene':
        rows = conn.execute("SELECT scene_path FROM style_arts WHERE style_id=? AND room_id IS NULL AND scene_path IS NOT NULL "
                            "AND scene_source_version_id IS NULL ORDER BY status='ready' DESC,created_at,rowid", (style_id,))
        path = next((path for row in rows if (path := asset_path(config, row['scene_path'])).is_file()), None)
    return path if path is not None and path.is_file() else None


def selected_source(conn, key: str) -> str | None:
    edited = conn.execute('SELECT id FROM style_source_versions WHERE source_key=? AND is_current=1', (key,)).fetchone()
    return edited['id'] if edited is not None else None


# V7.294: the prompt text of a version made from the outfit picture with its headpiece taken out (a stored version, no paid
# edit); the outfits whose current picture is one of these do not name the headpiece in their prompts (prompts.outfit_headpiece).
NO_HEADWEAR_MARK = 'V7.294 no headwear: the outfit picture with the bride\'s headpiece removed'


def refresh_headpiece_removed(conn) -> None:
    rows = conn.execute('SELECT source_key FROM style_source_versions WHERE is_current=1 AND prompt=?', (NO_HEADWEAR_MARK,))
    keys = (json.loads(row['source_key']) for row in rows)
    set_headpiece_removed(key[1] for key in keys if key[0] == 'product')


def select_source(conn, key: str, version_id: str) -> None:
    conn.execute('UPDATE style_source_versions SET is_current=0 WHERE source_key=? AND is_current=1', (key,))
    if version_id != 'original':
        conn.execute('UPDATE style_source_versions SET is_current=1 WHERE source_key=? AND id=?', (key, version_id))
    refresh_headpiece_removed(conn)


def selected_sources(conn, style_id: str, outfit_id: str, room: str | None) -> tuple[str | None, str | None]:
    return tuple(selected_source(conn, source_key(style_id, outfit_id, room, kind))
                 for kind in ('scene', 'product'))


def marked_style_art_scene(scene: Path, points: tuple[tuple[int, int], tuple[int, int]]) -> bytes:
    with Image.open(scene) as source:
        picture = source.convert('RGB')
    draw = ImageDraw.Draw(picture)
    radius = max(3, round(min(picture.size) * 0.014))
    for (x_coordinate, y_coordinate), color in zip(points, ('#ff00b8', '#00ddff'), strict=True):
        center_x = round(x_coordinate * (picture.width - 1) / 1000)
        center_y = round(y_coordinate * (picture.height - 1) / 1000)
        draw.ellipse((center_x - radius, center_y - radius, center_x + radius, center_y + radius),
                     outline='black', fill=color, width=max(1, radius // 5))
    buffer = io.BytesIO()
    picture.save(buffer, 'PNG')
    return buffer.getvalue()


def style_art_applies(db, style_id: str, outfit: str | None) -> bool:
    """Whether a new shot of this style is made from its style art: a live style, a recorded outfit, the setting on."""
    return outfit is not None and has_style_art(style_id) and db.get_style_art_mode() == 'on'


_KEY = ('style_id=? AND outfit_id=? AND art_version=? AND room_id IS ? AND area IS ? AND scene_version IS ? '
        'AND COALESCE(aspect_ratio,?)=? AND props=? AND master_resolution IS ? '
        'AND scene_source_version_id IS ? AND product_source_version_id IS ?')


def canonical_props(props=()) -> str:
    """Stable comma-separated prop ids used by the shared art cache."""
    if isinstance(props, str):
        props = props.split(',') if props else ()
    return ','.join(sorted(set(props)))


def art_area(style_id: str, room: str | None, area: int | None) -> int | None:
    """The area whose art a shot uses: since V7.50 a room has one art, of its main picture (area 1), whatever area the
    shot stands in; V7.279: an area with a picture of its own (an angle added in the library) has its own art. None
    without a room."""
    if room is None:
        return None
    return area if area is not None and area != 1 and area_image(style_id, room, area) is not None else 1


def art_sources(style_id: str, room: str | None, area: int | None, sources=(None, None)) -> tuple:
    """The edited source versions an art uses. The scene versions are edits of the room's main picture, so an angle's
    art (V7.279) keeps its own picture and only takes the outfit's version."""
    return (None, sources[1]) if art_area(style_id, room, area) not in (None, 1) else tuple(sources)


def _key(style_id, outfit_id, room, area, props=(), *, use_master=True, sources=(None, None)):
    """V7.38: a room area's art also belongs to the room's pictures it was made from (ROOM_IMAGE_VERSION; V7.57: per room, room_image_version). V7.49: and
    has its shape; arts from before had none and were all STYLE_ART_ASPECT_RATIO. V7.52: every new art is
    STYLE_ART_COMBINE_ASPECT_RATIO (4:3 since V7.141; 3:2 for the art of a placed room, V7.256), so arts of another shape are
    distinct. A placed room's art ignores the props (its prompt has none)."""
    sources = art_sources(style_id, room, area, sources)
    area = art_area(style_id, room, area)
    placed = room_placed(style_id, room)
    return (style_id, outfit_id, style_art_version(outfit_id), room, area, room_image_version(style_id, room) if room is not None else None,
            STYLE_ART_ASPECT_RATIO, PLACED_ART_ASPECT_RATIO if placed else STYLE_ART_COMBINE_ASPECT_RATIO,
            '' if placed else canonical_props(props), style_art_master_resolution(style_id, outfit_id, room) if use_master else None,
            *sources)


def current_style_art(conn, style_id: str, outfit_id: str, room: str | None = None, area: int | None = None,
                      props=(), *, use_master: bool = True, sources=(None, None)):
    """The art new shots use: the latest ready one of this version that was not thrown away. room and area: the
    room area it shows (V7.34); None for a style's single main-scene art."""
    return conn.execute(
        f"SELECT * FROM style_arts WHERE {_KEY} AND status='ready' AND discarded_at IS NULL "
        'ORDER BY created_at DESC,rowid DESC LIMIT 1',
        _key(style_id, outfit_id, room, area, props, use_master=use_master, sources=sources)).fetchone()


def latest_style_art(conn, style_id: str, outfit_id: str, room: str | None = None, area: int | None = None,
                     props=(), *, sources=(None, None)):
    """The latest attempt of this version, whatever became of it (what the style art page shows)."""
    return conn.execute(
        f'SELECT * FROM style_arts WHERE {_KEY} AND discarded_at IS NULL ORDER BY created_at DESC,rowid DESC LIMIT 1',
        _key(style_id, outfit_id, room, area, props, sources=sources)).fetchone()


def failed_style_art(conn, style_id: str, outfit_id: str, room: str | None = None, area: int | None = None,
                     props=(), *, use_master: bool = True, sources=(None, None)):
    """The latest failed or interrupted attempt, whose finished steps the next attempt reuses."""
    return conn.execute(
        f"SELECT * FROM style_arts WHERE {_KEY} AND status IN ('failed','interrupted') AND discarded_at IS NULL "
        'ORDER BY created_at DESC,rowid DESC LIMIT 1',
        _key(style_id, outfit_id, room, area, props, use_master=use_master, sources=sources)).fetchone()


def shared_product(conn, config: Config, outfit_id: str) -> str | None:
    """The outfit-on-white picture the outfit's room arts share (V7.34): the one of its latest ready art, else of
    its latest attempt that made one; None when there is none yet."""
    rows = conn.execute(
        "SELECT product_path FROM style_arts WHERE outfit_id=? AND art_version=? AND product_path IS NOT NULL "
        "AND discarded_at IS NULL AND master_resolution IS NULL AND product_source_version_id IS NULL "
        "ORDER BY status='ready' DESC,created_at DESC,rowid DESC",
        (outfit_id, style_art_version(outfit_id)))
    return next((row['product_path'] for row in rows if asset_path(config, row['product_path']).is_file()), None)


def art_files_present(config: Config, art) -> bool:
    columns = ('product_path', 'scene_path', 'image_path')
    if art['master_resolution']:
        columns += ('shot_reference_path',)
    return all(art[column] and asset_path(config, art[column]).is_file()
               for column in columns)


def project_art_asset(conn, project_id: str, art, now: str) -> str:
    """This project's image asset of the reference sent with shots, not the full-resolution master."""
    path = art['shot_reference_path'] if art['master_resolution'] else art['image_path']
    row = conn.execute('SELECT id FROM image_assets WHERE project_id=? AND file_path=? AND asset_type=?',
                       (project_id, path, STYLE_ART_ASSET_TYPE)).fetchone()
    if row is not None:
        return row['id']
    asset_id = new_id()
    conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at) VALUES (?,?,?,?,?)',
                 (asset_id, project_id, path, STYLE_ART_ASSET_TYPE, now))
    return asset_id


def ready_art_asset(conn, config: Config, project_id: str, style_id: str, outfit_id: str, now: str,
                    room: str | None = None, area: int | None = None, props=()) -> str | None:
    """The project's asset of the style's ready art when there is one; None leaves the art to the task."""
    art = current_style_art(conn, style_id, outfit_id, room, area, props,
                            sources=selected_sources(conn, style_id, outfit_id, room))
    if art is None or not art_files_present(config, art):
        return None
    return project_art_asset(conn, project_id, art, now)


def style_art_snapshot(style_id: str, outfit_id: str, room: str | None = None, area: int | None = None,
                       props=(), *, sources=(None, None)) -> dict:
    snapshot = {'style': style_id, 'outfit': outfit_id, 'version': style_art_version(outfit_id)}
    if master_resolution := style_art_master_resolution(style_id, outfit_id, room):
        snapshot['master_resolution'] = master_resolution
    if prop_ids := canonical_props(props):
        snapshot['props'] = prop_ids
    if room is not None:
        snapshot.update(room=room, area=art_area(style_id, room, area))
    for kind, version_id in zip(('scene', 'product'), art_sources(style_id, room, area, sources), strict=True):
        if version_id is not None:
            snapshot[f'{kind}_source_version_id'] = version_id
    return snapshot


def art_pending(references: list, snapshot: dict) -> bool:
    """A task made before its style's art was ready: the art's slot is the last one and has no image yet."""
    return bool(snapshot.get('style_art')) and len(references) < len(snapshot.get('reference_slots') or [])
