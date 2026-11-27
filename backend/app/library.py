"""File-backed review workflow and live catalogue registration for V7.208."""

import base64
from contextlib import contextmanager
import io
import json
import logging
from pathlib import Path
from threading import RLock
from typing import TypeVar

from fastapi import HTTPException
from PIL import Image, ImageOps
from pydantic import ValidationError

from . import library_reference
from .config import Config
from .db import Database, new_id, utc_now
from .director import Api88Director, DirectorFailed, _require_json
from .generator import GeneratorError, ImageGenerator, OutcomeKind
from .library_models import (AngleLayout, ImageChoice, ImageOptions, ItemPatch, JobKind, Kind, LibraryEvent, LibraryItem,
                             LibraryJob, LibraryModel, Mode, OutfitDraft, OutfitText, RoomAreaText, RoomLayout, RoomText,
                             Status)
from .library_prompts import (ANGLE_LAYOUT_PROMPT, OUTFIT_DESIGN_PROMPT, ROOM_AREA_PROMPT, ROOM_LAYOUT_PROMPT,
                              angle_image_prompt, room_image_prompt)
from .prompts import (OUTFIT_BY_ID, OUTFITS, RETIRED_STYLE_IDS, SHORT_BRIDAL_OUTFIT_IDS, STYLE_ART_ASPECT_RATIO,
                      STYLE_BY_ID, STYLE_OUTFITS, Outfit, style_art_product_prompt)
from .rooms import (LIBRARY_AREA_IMAGES, LIBRARY_ROOM_IMAGES, MAX_ROOM_AREAS, STYLE_ROOMS, Room, RoomArea, area_image,
                    main_image, room_placed, style_rooms)
from .style_art import LIBRARY_OUTFIT_IMAGES
from .regional_edit import MAX_ANNOTATION_BYTES
from .library_reference import ReferenceBlurError, atomic_write, encode_jpeg, open_reference

logger = logging.getLogger(__name__)
LIBRARY_DIR = Path(__file__).resolve().parent / 'library'
ROOM_IMAGE = ImageChoice(provider='88api', model='gemini-nano-banana-2.1')
INTERRUPTED = '后端重启时任务还在进行，结果无法确认，重新生成可能产生额外费用'
Result = TypeVar('Result', bound=LibraryModel)

MOCK_OUTFIT = OutfitDraft(name='象牙缎面礼服', bride='象牙白哑光缎面方领细肩带礼服，高腰A字裙及地，短拖尾。',
                          groom='深灰羊毛两件套，平驳领双扣，配白衬衫、黑领结和黑皮鞋。',
                          headwear='头纱与头饰：单层象牙白齐腰素边纱自然垂落，无头饰，配白玫瑰捧花。不改变造型照的发型。',
                          note='低光泽的缎面配灰色西装，画面简洁。')
MOCK_LAYOUT = RoomLayout(name='白墙高窗', layout='左侧高窗和白色纱帘，右侧浅木长凳，中间留出干净的浅灰石材地面。')
MOCK_ANGLE = AngleLayout(name='白框窗前', layout='同一间房的窗边：左侧白色木框窗和米白窗帘，窗前几盆绿植，中间留出深色木地板。')
MOCK_AREA = RoomAreaText(name='高窗前', text='白墙左侧开高窗，窗下有浅木长凳，中央是浅灰石材地面。',
                         light='左侧高窗透入柔和的午后暖光，窗边最亮，向右逐渐变暗。',
                         play='两人并坐在长凳上；新娘扶着窗边的纱帘；两人在石材地面上牵手')


def fail(status: int, code: str, message: str):
    raise HTTPException(status, {'code': code, 'message': message})


def _validation_message(exc: ValidationError) -> str:
    return '；'.join('.'.join(map(str, field['loc'])) + ' ' + field['msg'] for field in exc.errors(include_input=False))


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _outfit(item: LibraryItem) -> Outfit:
    return Outfit(item.id, item.name, item.outfit.bride, item.outfit.groom, item.outfit.headwear)


def _register(item: LibraryItem, image: Path):
    if item.kind == 'outfit':
        if item.id not in LIBRARY_OUTFIT_IMAGES:
            outfit = _outfit(item)
            OUTFIT_BY_ID[item.id] = outfit
            OUTFITS.append(outfit)
            LIBRARY_OUTFIT_IMAGES[item.id] = image
        for style_id in item.style_ids:
            choices = STYLE_OUTFITS.get(style_id, ())
            if item.id not in choices:
                index = next((i for i, outfit_id in enumerate(choices) if outfit_id in SHORT_BRIDAL_OUTFIT_IDS), len(choices))
                STYLE_OUTFITS[style_id] = (*choices[:index], item.id, *choices[index:])
    elif item.room.base_room is not None:
        _register_angle(item, image)
    else:
        style_id = item.style_ids[0]
        if all(room.id != item.id for room in STYLE_ROOMS[style_id]):
            area = item.room.area
            room = Room(item.id, item.name, (RoomArea('main', area.name, area.text, area.light, area.play),))
            LIBRARY_ROOM_IMAGES[style_id, item.id] = image
            STYLE_ROOMS[style_id] = (*STYLE_ROOMS[style_id], room)


def _register_angle(item: LibraryItem, image: Path):
    """V7.279: an approved angle gives its room a picture for one of its word-only areas, or a new area."""
    style_id, room_id, number = item.style_ids[0], item.room.base_room, item.room.base_area
    rooms = STYLE_ROOMS[style_id]
    index = next(index for index, room in enumerate(rooms) if room.id == room_id)
    room, text = rooms[index], item.room.area
    if number is None:
        if any(area.id == item.id for area in room.areas):
            return
        areas = (*room.areas, RoomArea(item.id, text.name, text.text, text.light, text.play))
        area_id = item.id
    else:
        old = room.areas[number - 1]
        if LIBRARY_AREA_IMAGES.get((style_id, room_id, old.id)) == image:
            return
        # The area keeps its id and number (shots already in it keep finding it); its words follow the new picture.
        areas = tuple(old._replace(name=text.name, text=text.text, light=text.light, play=text.play) if area is old else area
                      for area in room.areas)
        area_id = old.id
    STYLE_ROOMS[style_id] = (*rooms[:index], room._replace(areas=areas), *rooms[index + 1:])
    LIBRARY_AREA_IMAGES[style_id, room_id, area_id] = image


def _preview_jpeg(path: Path) -> bytes:
    """A room's main picture made small enough to send to the text model with a reference photo."""
    with Image.open(path) as source:
        picture = ImageOps.exif_transpose(source).convert('RGB')
    picture.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    return encode_jpeg(picture)


class Library:
    def __init__(self, config: Config, db: Database, generator: ImageGenerator, director, root: Path | None = None):
        self.config = config
        self.db = db
        self.generator = generator
        self.director = director
        self.root = root if root is not None else LIBRARY_DIR
        self.private_root = config.data_dir / 'library' / 'rooms'
        self.person_detector = library_reference.PersonDetector(config.data_dir / 'models')
        self.lock = RLock()

    def _folder(self, kind: Kind, item_id: str) -> Path:
        return self.root / ('outfits' if kind == 'outfit' else 'rooms') / item_id

    def image_path(self, item: LibraryItem) -> Path:
        filename = 'image.jpg' if item.kind == 'outfit' else '1_main.jpg'
        return self._folder(item.kind, item.id) / filename

    def reference_path(self, item: LibraryItem) -> Path:
        directory = self.private_root / item.id if item.room.mode == 'studio' else self._folder('room', item.id)
        return directory / 'reference.jpg'

    def original_path(self, item_id: str) -> Path:
        return self.private_root / item_id / 'original.upload'

    def _read(self, path: Path, kind: Kind) -> LibraryItem:
        try:
            item = LibraryItem.model_validate_json(path.read_bytes())
            if item.id != path.parent.name or item.kind != kind:
                raise ValueError('Library item identity disagrees with its path')
            return item
        except (OSError, ValueError) as exc:
            logger.error('Could not read library item %s', path, exc_info=True)
            fail(500, 'library_item_unreadable', '无法读取素材库条目，请检查条目文件')

    def _items(self, kind: Kind | None = None) -> list[LibraryItem]:
        return [self._read(path, group)
                for group in ((kind,) if kind else ('outfit', 'room'))
                for path in self._folder(group, '').glob('lib_*/item.json')]

    def _get(self, item_id: str) -> LibraryItem:
        for kind in ('outfit', 'room'):
            path = self._folder(kind, item_id) / 'item.json'
            if path.is_file():
                return self._read(path, kind)
        fail(404, 'library_not_found', '素材库条目不存在')

    def _urls(self, item: LibraryItem):
        for field, path in (('image', self.image_path(item)),
                            ('reference', self.reference_path(item) if item.room is not None else None)):
            try:
                url = f'/api/library/{item.id}/{field}?v={path.stat().st_mtime_ns}' if path is not None else None
            except FileNotFoundError:
                url = None
            setattr(item, f'{field}_url', url)
        return item

    def _save(self, item: LibraryItem, action: str | None = None, note: str = '') -> LibraryItem:
        item.updated_at = utc_now()
        if action:
            item.history.append(LibraryEvent(at=item.updated_at, action=action, note=note))
        self._urls(item)
        path = self._folder(item.kind, item.id) / 'item.json'
        atomic_write(path, (item.model_dump_json(indent=2) + '\n').encode())
        return item

    def get(self, item_id: str) -> LibraryItem:
        with self.lock:
            return self._urls(self._get(item_id))

    def list(self, kind: Kind | None, status: Status | None) -> list[LibraryItem]:
        with self.lock:
            items = (self._urls(item) for item in self._items(kind) if status is None or item.status == status)
            return sorted(items, key=lambda item: (item.updated_at, item.id), reverse=True)

    def load(self):
        with self.lock:
            items = sorted(self._items(), key=lambda item: (
                next((event.at for event in reversed(item.history) if event.action == 'approve'), item.created_at),
                item.id,
            ))
            for item in items:
                if item.job.status == 'running':
                    item.job = LibraryJob(kind=item.job.kind, status='failed', error=INTERRUPTED)
                    self._save(item, 'interrupted', INTERRUPTED)
                if item.status == 'approved':
                    try:
                        self._approval_requirements(item, item.style_ids)
                    except HTTPException as exc:
                        logger.error('Skipping invalid approved library item %s: %s', item.id, exc.detail['message'])
                        continue
                    _register(item, self.image_path(item))

    @staticmethod
    def validate_styles(kind: Kind, style_ids: list[str]):
        if (not style_ids or len(set(style_ids)) != len(style_ids)
                or any(style_id not in STYLE_BY_ID or style_id in RETIRED_STYLE_IDS for style_id in style_ids)):
            fail(422, 'library_invalid_style', '请选择可用且不重复的风格')
        if kind == 'room' and (len(style_ids) != 1 or style_ids[0] not in STYLE_ROOMS):
            fail(422, 'library_invalid_style', '场景必须选择一个支持场景的风格')

    def _draft(self, item_id: str) -> LibraryItem:
        item = self._get(item_id)
        if item.status != 'draft':
            fail(409, 'library_not_draft', '只有草稿可以修改、出图或审核')
        if item.job.status == 'running':
            fail(409, 'library_job_running', '该条目有任务正在运行，请等待完成')
        return item

    def _existing_file(self, item: LibraryItem, kind: str, status: int = 409) -> Path:
        path = self.image_path(item) if kind == 'image' else self.reference_path(item) if item.room else None
        if path is None or not path.is_file():
            fail(status, f'library_{kind}_missing', '该条目的图片文件不存在')
        return path

    def file(self, item_id: str, kind: str) -> Path:
        return self._existing_file(self.get(item_id), kind, 404)

    def _director(self) -> Api88Director:
        provider = self.db.get_director_provider()
        return Api88Director(self.config, model=self.db.get_director_model(provider), provider=provider,
                             transport=getattr(self.director, 'transport', None))

    def _write(self, prompt: str, user: str, mock: Result, picture: bytes | list[bytes] | None = None) -> Result:
        if self.config.generator == 'mock' and not isinstance(self.director, Api88Director):
            return mock.model_copy()
        director = self._director()
        parts = []
        for content in ([] if picture is None else [picture] if isinstance(picture, bytes) else picture):
            encoded = base64.b64encode(content).decode('ascii')
            parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + encoded}})
        correction = ''
        for attempt in range(2):
            try:
                text = user + correction
                content = [*parts, {'type': 'text', 'text': text}] if parts else text
                return type(mock).model_validate(_require_json(director._complete(prompt, content)))
            except DirectorFailed as exc:
                fail(502, 'library_write_failed', exc.reason)
            except ValidationError as exc:
                problem = _validation_message(exc)
            except ValueError:
                problem = '模型没有返回完整的 JSON'
            if attempt == 0:
                correction = '\n\n上面的输出不符合要求：' + problem + '。请修正后重新输出完整 JSON。'
        fail(502, 'library_invalid', '模型未能写出有效的素材草稿：' + problem)

    @staticmethod
    def _style_context(style_ids: list[str]) -> list[dict]:
        fields = ('name', 'description', 'costume', 'look', 'finish')
        return [{key: STYLE_BY_ID[style_id][key] for key in fields if key in STYLE_BY_ID[style_id]}
                for style_id in style_ids]

    def _outfit_draft(self, style_ids: list[str], request: str, rewrite: str = '') -> OutfitDraft:
        with self.lock:
            examples = {
                STYLE_BY_ID[style_id]['name']: [
                    {key: value for key, value in OUTFIT_BY_ID[outfit_id]._asdict().items() if key != 'id'}
                    for outfit_id in STYLE_OUTFITS.get(style_id, ())
                ] for style_id in style_ids
            }
            rejections = [
                (item.updated_at, {'name': item.name, **item.outfit.model_dump(), 'note': item.note,
                                   'reason': item.reject_reason})
                for item in self._items('outfit') if item.status == 'rejected'
            ]
        latest = [record for _, record in sorted(rejections, key=lambda entry: entry[0], reverse=True)[:10]]
        user = (f'「设计需求」\n{request}\n\n「所属风格」\n{_json(self._style_context(style_ids))}'
                f'\n\n「这个风格已有的服饰」\n{_json(examples)}\n\n「以前没通过的设计」\n{_json(latest)}')
        return self._write(OUTFIT_DESIGN_PROMPT, user + rewrite, MOCK_OUTFIT)

    def _room_layout(self, style_id: str, request: str, picture: bytes, rewrite: str = '') -> RoomLayout:
        user = f'「所属风格」\n{_json(self._style_context([style_id]))}'
        if request:
            user = f'想要的效果：{request}\n\n{user}'
        return self._write(ROOM_LAYOUT_PROMPT, user + rewrite, MOCK_LAYOUT, picture)

    @staticmethod
    def _angle_target(style_id: str, room_id: str, number: int | None, own_image: Path | None = None) -> Room:
        """V7.279: the room an angle belongs to, checked: offered for new samples, not placed (its art follows the
        main picture's staging), and with room for the angle (a word-only area, or fewer than MAX_ROOM_AREAS)."""
        room = next((room for room in style_rooms(style_id) if room.id == room_id), None)
        if room is None:
            fail(422, 'library_invalid_room', '要加角度的场景不存在或已停用')
        if room_placed(style_id, room_id):
            fail(422, 'library_placed_room', '这个场景的服饰场景图按固定站位合成，暂不支持加角度')
        if number is None:
            if len(room.areas) >= MAX_ROOM_AREAS:
                fail(409, 'library_room_full', f'这个场景已经有 {MAX_ROOM_AREAS} 个区域，请选一个还没有图的区域配图')
        elif not 2 <= number <= len(room.areas):
            fail(422, 'library_invalid_area', '要配图的区域不存在')
        elif (picture := area_image(style_id, room_id, number)) is not None and picture != own_image:
            fail(409, 'library_area_has_image', '这个区域已经有图了')
        return room

    def _angle_layout(self, item_style: str, room_id: str, number: int | None, request: str, picture: bytes,
                      rewrite: str = '') -> AngleLayout:
        room = self._angle_target(item_style, room_id, number)
        user = f'「所属风格」\n{_json(self._style_context([item_style]))}\n\n「场景」\n{room.name}'
        if number is not None:
            area = room.areas[number - 1]
            user += f'\n\n「要配图的区域」\n{area.name}：{area.text}'
        if request:
            user = f'想要的效果：{request}\n\n{user}'
        main = _preview_jpeg(main_image(item_style, room_id))
        return self._write(ANGLE_LAYOUT_PROMPT, user + rewrite, MOCK_ANGLE, [main, picture])

    def create_outfit(self, style_ids: list[str], request: str, source_brief_id: str | None) -> LibraryItem:
        self.validate_styles('outfit', style_ids)
        draft = self._outfit_draft(style_ids, request)
        outfit = OutfitText(bride=draft.bride, groom=draft.groom, headwear=draft.headwear)
        now = utc_now()
        item = LibraryItem(id='lib_' + new_id()[:12], kind='outfit', name=draft.name, style_ids=style_ids,
                           request=request, note=draft.note, outfit=outfit, source_brief_id=source_brief_id,
                           created_at=now, updated_at=now)
        with self.lock:
            return self._save(item, 'create')

    def _open_reference(self, source, *, status: int = 409) -> Image.Image:
        try:
            return open_reference(source)
        except (OSError, ValueError, Image.DecompressionBombError):
            fail(status, 'library_invalid_reference', '请上传可读取的 JPEG、PNG 或 WebP 参考图')

    def _clean(self, picture: Image.Image, mode: Mode, boxes: list[list[float]]) -> bytes:
        try:
            return library_reference.clean_reference(picture, mode, boxes, self.person_detector)
        except ReferenceBlurError as exc:
            fail(409, 'library_person_model_unavailable', str(exc))

    def create_room(self, style_id: str, request: str, mode: Mode, reference, source_brief_id: str | None,
                    base_room: str | None = None, base_area: int | None = None) -> LibraryItem:
        """base_room (V7.279): the new item is an angle of that room; base_area the word-only area it gives a picture to."""
        self.validate_styles('room', [style_id])
        if base_room is None and base_area is not None:
            fail(422, 'library_invalid_area', '只有角度条目可以指定区域')
        if base_room is not None:
            self._angle_target(style_id, base_room, base_area)
        raw = reference.read(MAX_ANNOTATION_BYTES + 1)
        if len(raw) > MAX_ANNOTATION_BYTES:
            fail(422, 'library_invalid_reference', '参考图不能超过 50 MB')
        picture = self._open_reference(io.BytesIO(raw), status=422)
        cleaned = self._clean(picture, mode, [])
        layout = (self._angle_layout(style_id, base_room, base_area, request, cleaned) if base_room is not None else
                  self._room_layout(style_id, request, cleaned))
        now = utc_now()
        item = LibraryItem(id='lib_' + new_id()[:12], kind='room', name=layout.name, style_ids=[style_id],
                           request=request, source_brief_id=source_brief_id, created_at=now, updated_at=now,
                           room=RoomText(mode=mode, layout=layout.layout, base_room=base_room, base_area=base_area))
        original = self.original_path(item.id)
        preview = self.reference_path(item)
        with self.lock:
            try:
                atomic_write(original, raw)
                atomic_write(preview, cleaned)
                return self._save(item, 'create')
            except OSError:
                original.unlink(missing_ok=True)
                preview.unlink(missing_ok=True)
                raise

    def reference_boxes(self, item_id: str, boxes: list[list[float]]) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            if item.room is None:
                fail(422, 'library_wrong_kind', '只有场景可以调整参考图的模糊框')
            if item.room.mode == 'studio' and boxes:
                fail(409, 'library_studio_reference', '影棚模式使用原参考图，不能添加模糊框')
            original = self._open_reference(self.original_path(item_id))
        cleaned = self._clean(original, item.room.mode, boxes)
        with self.lock:
            current = self._draft(item_id)
            if current.updated_at != item.updated_at:
                fail(409, 'library_changed', '条目已经更新，请刷新后重新提交模糊框')
            atomic_write(self.reference_path(current), cleaned)
            current.room.extra_boxes = boxes
            return self._save(current, 'reference_boxes')

    @contextmanager
    def _writing(self, item: LibraryItem, action: str, note: str = ''):
        try:
            yield
            with self.lock:
                item.job = LibraryJob()
                self._save(item, action, note)
        except Exception as exc:
            message = exc.detail['message'] if isinstance(exc, HTTPException) else '素材写作任务失败'
            self._job_failed(item.id, message)
            raise

    def _job_start(self, item: LibraryItem, kind: JobKind) -> LibraryItem:
        item.job = LibraryJob(kind=kind, status='running')
        return self._save(item)

    def _job_failed(self, item_id: str, message: str):
        with self.lock:
            item = self._get(item_id)
            item.job = LibraryJob(kind=item.job.kind, status='failed', error=message)
            self._save(item, 'job_failed', message)

    def write(self, item_id: str, feedback: str | None) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            reference = self._existing_file(item, 'reference') if item.room else None
            self._job_start(item, 'layout' if item.room else 'text')
        previous = {'name': item.name, **(item.outfit.model_dump() if item.outfit else {'layout': item.room.layout}),
                    'note': item.note}
        rewrite = f'\n\n「当前草稿」\n{_json(previous)}\n\n「修改意见」\n{feedback or "（无）"}'
        with self._writing(item, 'write', feedback or ''):
            if item.room and item.room.base_room is not None:
                layout = self._angle_layout(item.style_ids[0], item.room.base_room, item.room.base_area, item.request,
                                            reference.read_bytes(), rewrite)
                item.name, item.room.layout = layout.name, layout.layout
            elif item.room:
                layout = self._room_layout(item.style_ids[0], item.request, reference.read_bytes(), rewrite)
                item.name, item.room.layout = layout.name, layout.layout
            else:
                draft = self._outfit_draft(item.style_ids, item.request, rewrite)
                item.name, item.note = draft.name, draft.note
                item.outfit = OutfitText(bride=draft.bride, groom=draft.groom, headwear=draft.headwear)
        return item

    def patch(self, item_id: str, body: ItemPatch) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            updates = body.model_dump(exclude_unset=True)
            data = item.model_dump()
            for field in ('outfit', 'room'):
                if field in updates:
                    if data[field] is None or updates[field] is None:
                        fail(422, 'library_wrong_kind', '修改的字段必须符合条目类型')
                    data[field].update(updates.pop(field))
            data.update(updates)
            try:
                edited = LibraryItem.model_validate(data)
            except ValidationError as exc:
                fail(422, 'library_invalid', _validation_message(exc))
            self.validate_styles(edited.kind, edited.style_ids)
            return self._save(edited, 'patch')

    def image_options(self) -> ImageOptions:
        provider, model = self.db.get_edit_choice('style_art')
        return ImageOptions(outfit=ImageChoice(provider=provider, model=model), room=ROOM_IMAGE)

    def queue_image(self, item_id: str, background) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            choice = getattr(self.image_options(), item.kind)
            reference = None
            if item.room:
                reference = self.original_path(item_id) if item.room.mode == 'studio' else self.reference_path(item)
                if not reference.is_file():
                    fail(409, 'library_reference_missing', '参考图缺失，请重新上传')
            self._job_start(item, 'image')
            background.add_task(self._generate_image, item, choice, reference)
            return item

    def _generate_image(self, item: LibraryItem, choice: ImageChoice, reference: Path | None):
        try:
            images = [reference] if reference else []
            if item.room and item.room.base_room is not None:
                # V7.279: the room's main picture first, so the angle is of the same place.
                images = [main_image(item.style_ids[0], item.room.base_room), *images]
                prompt = angle_image_prompt(item.room.layout, item.room.mode)
                aspect = '3:2'
            elif item.room:
                prompt = room_image_prompt(item.room.layout, item.room.mode)
                aspect = '3:2'
            else:
                prompt = style_art_product_prompt(_outfit(item))
                aspect = STYLE_ART_ASPECT_RATIO
            content = self.generator.generate_image(images, prompt, choice.model, aspect,
                                                    resolution='2K', provider=choice.provider)
            with Image.open(io.BytesIO(content)) as source:
                picture = ImageOps.exif_transpose(source).convert('RGB')
            if item.outfit:
                picture = ImageOps.fit(picture, (1600, 1200), method=Image.Resampling.LANCZOS)
            image = encode_jpeg(picture)
            with self.lock:
                current = self._get(item.id)
                if current.room and current.room.area is not None:
                    current.room.area = None
                    self._save(current)
                atomic_write(self.image_path(current), image)
                current.job = LibraryJob()
                self._save(current, 'image')
        except GeneratorError as exc:
            message = '生成服务请求过于频繁，请稍后手动重试' if exc.kind == OutcomeKind.RATE_LIMITED else exc.message
            self._job_failed(item.id, message)
        except Exception:
            logger.exception('Library image generation failed for %s', item.id)
            self._job_failed(item.id, '图片生成或保存失败，若请求已发送，重新生成可能产生额外费用')

    def area(self, item_id: str) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            if item.room is None:
                fail(422, 'library_wrong_kind', '只有场景可以编写拍摄区域')
            image = self._existing_file(item, 'image')
            self._job_start(item, 'area')
        with self._writing(item, 'area'):
            item.room.area = self._write(ROOM_AREA_PROMPT, '请根据生成好的场景图写拍摄说明。', MOCK_AREA,
                                         encode_jpeg(self._open_reference(image)))
        return item

    def _approval_requirements(self, item: LibraryItem, style_ids: list[str]):
        self.validate_styles(item.kind, style_ids)
        self._existing_file(item, 'image')
        if item.room is not None and item.room.area is None:
            fail(409, 'library_area_missing', '请先为场景填写拍摄区域')
        if item.room is not None and item.room.base_room is not None:
            if style_ids != item.style_ids:
                fail(422, 'library_invalid_style', '角度只能挂在它所属场景的风格下')
            self._angle_target(style_ids[0], item.room.base_room, item.room.base_area, self.image_path(item))

    def approve(self, item_id: str, style_ids: list[str]) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            self._approval_requirements(item, style_ids)
            item.status, item.style_ids, item.job = 'approved', style_ids, LibraryJob()
            self._save(item, 'approve')
            _register(item, self.image_path(item))
            return item

    def reject(self, item_id: str, reason: str) -> LibraryItem:
        with self.lock:
            item = self._draft(item_id)
            item.status, item.reject_reason, item.job = 'rejected', reason, LibraryJob()
            return self._save(item, 'reject', reason)

    def reopen(self, item_id: str) -> LibraryItem:
        with self.lock:
            item = self._get(item_id)
            if item.status != 'rejected':
                fail(409, 'library_not_rejected', '只有已驳回的条目可以重新打开')
            item.status, item.reject_reason, item.job = 'draft', None, LibraryJob()
            return self._save(item, 'reopen')
