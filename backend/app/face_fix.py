"""AI face fix uses a crop, one look per face and compositing limited to the visible face mask.

FaceFusion's swap re-renders the face from the uploaded photo, and the bare-faced photo washes the makeup out.
Legacy tasks used one edit of the whole picture with both looks (V7.4; the uploaded
photos before, whose bare skin and old hair the edit copied onto the faces). V7.78 (the user: AI修脸改成只修脸): new
tasks edit only the faces again, at the configured size (no 4K); tasks recorded with 'retouch' (V7.32–V7.77) keep the hands and the wash.
V7.9–V7.13 used the bride's made-up
photo before the hair edit, and the edit copied its old hair even though the prompt said not to; V7.14 is back to her
look. Tasks recorded as 'makeup' keep their prompt.
V7.13 split mode edits only the bride, using the picture and her reference; a local FaceFusion task then swaps
only the groom. Manual face fixes and the explicit 'ai' mode continue editing both people.

V7.1 edited a crop around each face and laid only the face back. The laid-back face did not belong to the head
around it (a different expression and light inside the same outline), and looked like a pasted meme face, so the
whole edit is kept as it comes back.
"""

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw

from .face_parse import FaceParser
from .photo_prep import Face
from .prompts import with_hands_and_wash, FACE_FIX_BRIDE_MAKEUP_PROMPT, FACE_FIX_BRIDE_PROMPT, FACE_FIX_GROOM_PROMPT, FACE_FIX_MAKEUP_PROMPT, FACE_FIX_PROMPT, HAND_FIX_PROMPT, WASH_PROMPT
from .regional_edit import crop_edit_prompt


ROLES = ('bride', 'groom')
MAX_FACE_CANDIDATES = 6
MIN_EDIT_FACE_SIDE = 24


def face_fix_snapshot(model: str, aspect_ratio: str, *, roles: list[str] | None = None, swap_roles: list[str] | None = None,
                      provider: str | None = None, quality: str | None = None) -> str:
    """New tasks record crop editing. Tasks without edit_scope use their original whole-image edit.
    bride_reference: 'look' (V7.14);
    tasks from V7.9–V7.13 may say 'makeup', and tasks older than V7.9 have no key and used the look.
    roles: who the edit corrects, recorded only when it is one person (V7.13 the bride, V7.29 either). swap_roles
    (V7.29): who FaceFusion swaps afterwards ('then' 'swap'); V7.13–V7.28 tasks say 'then' 'groom_swap'.
    retouch (V7.32–V7.77 only): the edit also fixed the hands and washed the picture. resolution: 4K on V7.32–V7.77 tasks only."""
    snapshot = {'generator': 'face_fix', 'model': model, 'aspect_ratio': aspect_ratio, 'bride_reference': 'look',
                'edit_scope': 'crop'}
    if provider:
        snapshot['provider'] = provider  # V7.27: the service the edit goes to; older tasks follow Settings
    if quality:
        snapshot['gpt_quality'] = quality  # 2026-11-16: the GPT tier the edit is sent with; older tasks follow Settings
    if roles and set(roles) != set(ROLES):
        snapshot['roles'] = list(roles)
    if swap_roles:
        snapshot.update(then='swap', swap_roles=list(swap_roles))
    return json.dumps(snapshot, ensure_ascii=False)


def fix_roles(snapshot: dict) -> list[str]:
    """Who a face-fix task corrects: both unless it records one person."""
    return list(snapshot.get('roles') or ROLES)


def follow_up_swap_roles(snapshot: dict) -> list[str]:
    """Who FaceFusion swaps after this face fix (V7.13 the groom, V7.29 anyone); empty when nobody."""
    if snapshot.get('then') == 'groom_swap':
        return ['groom']
    return list(snapshot.get('swap_roles') or []) if snapshot.get('then') == 'swap' else []


def face_fix_prompt(snapshot: dict) -> str:
    """The edit prompt for the references and the people the task recorded, with the hands and the wash only for
    tasks that recorded them (V7.32–V7.77)."""
    makeup = snapshot.get('bride_reference') == 'makeup'
    if snapshot.get('roles') == ['groom']:
        prompt = FACE_FIX_GROOM_PROMPT
    elif snapshot.get('roles') == ['bride']:
        prompt = FACE_FIX_BRIDE_MAKEUP_PROMPT if makeup else FACE_FIX_BRIDE_PROMPT
    else:
        prompt = FACE_FIX_MAKEUP_PROMPT if makeup else FACE_FIX_PROMPT
    return with_hands_and_wash(prompt) if snapshot.get('retouch') else prompt


def face_candidate_images(picture: Image.Image, faces: list[Face], folder: Path) -> list[Path]:
    paths = []
    for index, face in enumerate(faces, 1):
        path = folder / f'candidate-{index}.png'
        picture.crop(_face_box(face, picture.size)).save(path, 'PNG')
        paths.append(path)
    return paths


def _face_box(face: Face, size: tuple[int, int], margin: float = 0) -> tuple[int, int, int, int]:
    width, height = size
    return (max(0, round(face.x - face.width * margin)), max(0, round(face.y - face.height * margin)),
            min(width, round(face.x + face.width * (1 + margin))),
            min(height, round(face.y + face.height * (1 + margin))))


def face_edit_region(picture: Image.Image, faces: list[Face], index: int, parser: FaceParser) -> Image.Image:
    face = faces[index]
    box = _face_box(face, picture.size, margin=0.2)
    probability = parser.face_skin(picture, (face.x, face.y, face.width, face.height))
    eligible = Image.fromarray((probability >= 0.5).astype(np.uint8) * 255)
    region = Image.new('L', picture.size)
    region.paste(eligible.crop(box), box[:2])
    lower_limit = min(picture.height, round(face.y + face.height * 1.03))
    if lower_limit < picture.height:
        region_array = np.asarray(region).copy()
        region_array[lower_limit:] = 0
        region = Image.fromarray(region_array)
    draw = ImageDraw.Draw(region)
    for other_index, other in enumerate(faces):
        if other_index != index:
            left, top, right, bottom = _face_box(other, picture.size, margin=0.2)
            draw.rectangle((left, top, right - 1, bottom - 1), fill=0)
    return region


def local_face_fix_prompt() -> str:
    return crop_edit_prompt(
        '第三张图是标记中这位新人的造型照，只参考本人的五官特征和妆容样式。校正标记内可见的五官和妆面，'
        '保持本人的骨相、脸部比例、五官特征和年龄感。以第一张图为准保留头部角度、视线落点和方向、眼睛开合、嘴部开合及遮挡；'
        '眉眼张力和表情细节自然贴合当下动作与人物关系，不修成空洞、僵硬或与动作不符的神情。'
        '允许在不改变动作含义、视线方向和嘴部开合的前提下，轻微调整眼睑、眉眼张力和嘴角细节，让注视有焦点、表情自然连贯；'
        '不改变眼型、眼睛大小或五官位置，不套用造型照的表情，不添加眼神光或单独提亮眼睛。'
        '皮肤的底色、明暗和色温以第一张图为准。沿用原片的光向和阴影，让额头、脸颊和下颌与发际线、耳朵和脖子自然衔接。'
        '不要把造型照的肤色、光线、角度或表情带进来，不要给脸单独提亮、美白或加暖。'
        '不要替换整颗头，不要移动五官的位置来改变表情。'
    )


def styling_face_fix_prompt() -> str:
    return crop_edit_prompt(
        '第三张图是这位新人上传后经裁剪、尚未进行本项目妆发处理的本人原始照片，只用于确认本人身份、骨相、脸部比例和五官结构。'
        '依据第三张图校正标记内偏离本人的五官特征，保留本人年龄感和原有辨识特征。'
        '第一张图是待修正的妆容或造型候选，保留它现有的妆容、眉妆、眼妆、口红、妆面质感和肤色，'
        '保留头部角度、表情、视线方向、眼睛和嘴部开合，以及现有的摘眼镜效果。'
        '皮肤的明暗、冷暖、受光和阴影以第一张图为准，让脸与发际线、耳朵和脖子自然衔接。'
        '不要带入第三张图的素颜状态、妆容、肤色、光线、表情、头发或眼镜，不要重新上妆、提白或瘦脸。'
        '不要替换整颗头，头发、首饰、服饰、身体和背景保持第一张图原样。'
    )


def marked_face_fix_prompt(snapshot: dict) -> str:
    roles = fix_roles(snapshot)
    if set(roles) == set(ROLES):
        markup_prompt = (
            '第一张图是需要修正的整张婚纱照。透明标注层中有两块互相分开的半透明红色区域，分别覆盖新娘和新郎各自的整张脸；'
            '每块红色区域只对应一人。分别按第二张图修正新娘、按第三张图修正新郎；不要互换两人的身份。'
            '红色区域是编辑位置提示，不是照片内容，成片中不得保留红色。'
        )
    else:
        role = '新娘' if roles == ['bride'] else '新郎'
        markup_prompt = (
            f'第一张图是需要修正的整张婚纱照。透明标注层中的半透明红色区域覆盖了{role}的整张脸；'
            '只修正这块红色区域内的人脸。红色区域是编辑位置提示，不是照片内容，成片中不得保留红色。'
        )
    return '\n\n'.join((
        markup_prompt,
        face_fix_prompt(snapshot),
    ))


def save_face_markup(picture: Image.Image, regions: list[Image.Image], path: Path) -> None:
    import cv2

    mask = Image.new('L', picture.size, 0)
    for region in regions:
        if region.size != picture.size:
            raise ValueError('人脸标记与原图尺寸不一致')
        binary = (np.asarray(region.convert('L')) > 0).astype(np.uint8) * 255
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        solid = np.zeros(binary.shape, dtype=np.uint8)
        if contours:
            cv2.drawContours(solid, contours, -1, 255, cv2.FILLED)
        mask = ImageChops.lighter(mask, Image.fromarray(solid))
    markup = Image.new('RGBA', picture.size, (255, 0, 0, 0))
    markup.putalpha(mask.point(lambda value: value * 160 // 255))
    markup.save(path, 'PNG')


def hand_fix_snapshot(model: str, aspect_ratio: str, provider: str | None = None, quality: str | None = None) -> str:
    """Model record stored on hand-fix tasks (V7.25): one edit of the picture alone, in its own frame."""
    snapshot = {'generator': 'hand_fix', 'model': model, 'aspect_ratio': aspect_ratio}
    return json.dumps(_with_service(snapshot, provider, quality), ensure_ascii=False)


def wash_snapshot(model: str, aspect_ratio: str, provider: str | None = None, quality: str | None = None) -> str:
    """Model record stored on wash tasks (V7.26): one edit of the picture alone, asked for in 4K."""
    snapshot = {'generator': 'wash', 'model': model, 'aspect_ratio': aspect_ratio, 'resolution': '4K'}
    return json.dumps(_with_service(snapshot, provider, quality), ensure_ascii=False)


def _with_service(snapshot: dict, provider: str | None, quality: str | None) -> dict:
    """The record with the service (V7.27) and the GPT tier (2026-11-16) the edit is sent with, when known."""
    return {**snapshot, **({'provider': provider} if provider else {}), **({'gpt_quality': quality} if quality else {})}


def fix_prompt(mode: str, snapshot: dict) -> str:
    """The edit prompt of an AI fix task: 'face_fix', 'hand_fix' or 'wash'."""
    if mode == 'wash':
        return WASH_PROMPT
    return HAND_FIX_PROMPT if mode == 'hand_fix' else face_fix_prompt(snapshot)
