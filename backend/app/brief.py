"""V7.206 (2026-11-22): creative brief schema, catalogue and prompt."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from .prompts import (HEIGHT_GAPS, MAKEUP_COLORS, MAKEUP_COLOR_BY_ID, OUTFIT_BY_ID, RETIRED_STYLE_IDS, STYLES, STYLE_BY_ID,
                      STYLE_MAKEUP_COLORS, STYLE_OUTFITS, style_makeup_colors)
from .rooms import style_rooms
from .schemas import InputModel, MakeupLevel


ShortText = Annotated[str, Field(max_length=80)]
Question = Annotated[str, Field(max_length=120)]


class BriefStyle(InputModel):
    style_id: str
    reason: str = Field(max_length=200)
    direction: str = Field(max_length=200)
    outfit_id: str | None
    outfit_reason: str = Field(max_length=120)
    new_design: str | None = Field(max_length=300)
    room_ids: list[str] = Field(max_length=3)
    new_room: str | None = Field(max_length=200)
    makeup_color: str
    shot_count: Literal[4, 8, 12, 20]
    shot_notes: str = Field(max_length=200)

    @field_validator('shot_count', mode='before')
    @classmethod
    def integer_shot_count(cls, value):
        if type(value) is not int:
            raise ValueError('拍摄数量必须是整数')
        return value


class Plan(InputModel):
    summary: str = Field(max_length=200)
    customer_wants: list[ShortText] = Field(max_length=8)
    customer_avoids: list[ShortText] = Field(max_length=8)
    open_questions: list[Question] = Field(max_length=5)
    bride_makeup_level: MakeupLevel
    groom_makeup_level: MakeupLevel
    styles: list[BriefStyle] = Field(min_length=1, max_length=4)
    retouch_notes: str = Field(max_length=200)


class BriefPatch(InputModel):
    plan: Plan


class BriefEstimate(BaseModel):
    styles: int
    shot_images: int
    proposals: int


class Brief(BaseModel):
    id: str
    project_id: str
    text: str
    image_asset_ids: list[str]
    previous_brief_id: str | None
    feedback: str | None
    model: str
    plan: Plan
    edited: bool
    confirmed_at: str | None
    created_at: str
    updated_at: str
    estimate: BriefEstimate


def _text(description: str, nullable: bool = False) -> dict:
    return {'type': ['string', 'null'] if nullable else 'string', 'description': description}


def _list(description: str) -> dict:
    return {'type': 'array', 'items': {'type': 'string'}, 'description': description}


_LEVEL = {'type': 'string', 'enum': ['light', 'natural', 'refined']}
# Inline like the director's MOMENTS_RESPONSE_FORMAT: no $defs or length keywords, which some relayed models reject. The
# limits are told in the descriptions and checked by Plan after the reply.
_STYLE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    'style_id': _text('目录里的风格编号'),
    'reason': _text('为什么选这个风格：客户哪句话、哪张图，或为什么适合这对新人；不超过 200 字'),
    'direction': _text('本客户在这个风格上的调整，交给后面环节，不写五官长相；没有就写空字符串；不超过 200 字'),
    'outfit_id': _text('该风格可选服装里的编号；该风格没有可选服装时填 null', nullable=True),
    'outfit_reason': _text('为什么选这套服装；不超过 120 字'),
    'new_design': _text('客户明确要、目录里没有的服装提议；没有就填 null；不超过 300 字', nullable=True),
    'room_ids': _list('该风格可选场景里的编号，0 到 3 个，不重复'),
    'new_room': _text('客户明确要、目录里没有的场景提议；没有就填 null；不超过 200 字', nullable=True),
    'makeup_color': _text('该风格可选妆容色系里的编号'),
    'shot_count': {'type': 'integer', 'enum': [4, 8, 12, 20]},
    'shot_notes': _text('客户点名要拍的画面和动作，交给 AI 导演，不写五官长相；没有就写空字符串；不超过 200 字'),
}}
_STYLE_SCHEMA['required'] = list(_STYLE_SCHEMA['properties'])
_PLAN_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    'summary': _text('一两句话概括这对客户要什么样的婚纱照；不超过 200 字'),
    'customer_wants': _list('客户明确说要的，最多 8 条，每条不超过 80 字'),
    'customer_avoids': _list('客户明确说不要的，最多 8 条，每条不超过 80 字'),
    'open_questions': _list('需要向客户确认的问题，最多 5 条，每条不超过 120 字'),
    'bride_makeup_level': _LEVEL,
    'groom_makeup_level': _LEVEL,
    'styles': {'type': 'array', 'items': _STYLE_SCHEMA, 'description': '1 到 4 个风格'},
    'retouch_notes': _text('修图要特别注意的事，交给修图，不写五官长相；没有就写空字符串；不超过 200 字'),
}}
_PLAN_SCHEMA['required'] = list(_PLAN_SCHEMA['properties'])
BRIEF_RESPONSE_FORMAT = {'type': 'json_schema', 'json_schema': {'name': 'project_brief', 'strict': True, 'schema': _PLAN_SCHEMA}}


def _makeup_color_ids(style_id: str) -> tuple[str, ...]:
    return style_makeup_colors(style_id) if style_id in STYLE_MAKEUP_COLORS else tuple(color.id for color in MAKEUP_COLORS)


def _catalogue():
    for style in STYLES:
        style_id = style['id']
        if style_id in RETIRED_STYLE_IDS:
            continue
        yield {
            'id': style_id, 'name': style['name'], 'description': style['description'],
            'outfits': [{'id': outfit_id, 'name': OUTFIT_BY_ID[outfit_id].name} for outfit_id in STYLE_OUTFITS.get(style_id, ())],
            'rooms': [{'id': room.id, 'name': room.name} for room in style_rooms(style_id)],
            'makeup_colors': [{'id': color_id, 'name': MAKEUP_COLOR_BY_ID[color_id].name} for color_id in _makeup_color_ids(style_id)],
        }


def brief_prompt(project, text: str, previous_plan: str | None, feedback: str | None) -> str:
    height = project['height_gap']
    sections = [
        '「项目当前设置」\n'
        f'身高差：{HEIGHT_GAPS[height][0] if height else "未设置"}\n'
        f'新娘发长：{project["bride_hair_length"]}\n新郎发长：{project["groom_hair_length"]}\n'
        f'新娘妆容浓淡：{project["makeup_level"]}\n新郎妆容浓淡：{project["groom_makeup_level"]}',
        '「可选目录」\n' + '\n'.join(json.dumps(style, ensure_ascii=False) for style in _catalogue()),
        '「聊天记录」\n' + (text or '（无文字，见客户图片）'),
    ]
    if previous_plan is not None:
        sections.extend(['「上一版方案」\n' + previous_plan, '「摄影团队的修改意见」\n' + (feedback or '（无）')])
    return '\n\n'.join(sections)


def validate_plan(plan: Plan) -> list[str]:
    from .director import FORBIDDEN_WORDS

    problems = []
    downstream = [('修图备注', plan.retouch_notes)]
    seen = set()
    for index, item in enumerate(plan.styles, 1):
        label = f'第 {index} 个风格'
        style_id = item.style_id
        if style_id in seen:
            problems.append(f'{label}重复选择了同一个风格')
        seen.add(style_id)
        downstream.extend((f'{label}的{field}', value) for field, value in (
            ('拍摄方向', item.direction), ('镜头备注', item.shot_notes), ('服装提案', item.new_design), ('场景提案', item.new_room),
        ))
        if style_id not in STYLE_BY_ID or style_id in RETIRED_STYLE_IDS:
            problems.append(f'{label}不存在或已停用')
            continue
        outfits = STYLE_OUTFITS.get(style_id, ())
        if item.outfit_id is None and outfits:
            problems.append(f'{label}需要选择目录中的服装')
        elif item.outfit_id is not None and item.outfit_id not in outfits:
            problems.append(f'{label}没有这套服装')
        if len(set(item.room_ids)) != len(item.room_ids):
            problems.append(f'{label}的场景不能重复')
        if set(item.room_ids) - {room.id for room in style_rooms(style_id)}:
            problems.append(f'{label}包含不属于该风格或已停用的场景')
        if item.makeup_color not in _makeup_color_ids(style_id):
            problems.append(f'{label}没有这个妆容色系')
    for label, value in downstream:
        forbidden = [word for word in FORBIDDEN_WORDS if value and word in value]
        if forbidden:
            problems.append(f'{label}包含禁用词：' + '、'.join(forbidden))
    return problems


def mock_plan(project) -> Plan:
    style = next(_catalogue())
    outfits, rooms = style['outfits'], style['rooms']
    return Plan(summary='按目录安排一组婚纱照，请摄影团队核对客户需求。', customer_wants=[], customer_avoids=[],
                open_questions=[], bride_makeup_level=project['makeup_level'], groom_makeup_level=project['groom_makeup_level'],
                styles=[BriefStyle(style_id=style['id'], reason='选用工作室目录中的风格。', direction='',
                                   outfit_id=outfits[0]['id'] if outfits else None, outfit_reason='', new_design=None,
                                   room_ids=[rooms[0]['id']] if rooms else [], new_room=None,
                                   makeup_color=style['makeup_colors'][0]['id'], shot_count=4, shot_notes='')], retouch_notes='')
