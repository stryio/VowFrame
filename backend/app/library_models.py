"""V7.208 library records and request validation."""

import re
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from .director import FORBIDDEN_WORDS
from .schemas import InputModel

Kind = Literal['outfit', 'room']
Status = Literal['draft', 'approved', 'rejected']
Mode = Literal['scene', 'studio']
JobKind = Literal['text', 'layout', 'image', 'area']
ItemId = Annotated[str, Field(pattern=r'^lib_[a-z0-9][a-z0-9_-]{0,47}$')]
RequestText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
RoomRequestText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
OutfitName = Annotated[str, Field(min_length=4, max_length=8)]
RoomName = Annotated[str, Field(min_length=4, max_length=6)]
AreaName = Annotated[str, Field(min_length=3, max_length=6)]
Note = Annotated[str, Field(max_length=120)]
Bride = Annotated[str, Field(min_length=1, max_length=260)]
Groom = Annotated[str, Field(min_length=1, max_length=200)]
Headwear = Annotated[str, Field(min_length=1, max_length=160)]
Layout = Annotated[str, Field(min_length=1, max_length=200)]
AreaText = Annotated[str, Field(min_length=1, max_length=260)]
Light = Annotated[str, Field(min_length=1, max_length=120)]
Play = Annotated[str, Field(min_length=1, max_length=200)]
Coordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Box = Annotated[list[Coordinate], Field(min_length=4, max_length=4)]


class LibraryModel(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)


def chinese_name(value: str) -> str:
    if not re.fullmatch(r'[\u3400-\u9fff]+', value):
        raise ValueError('名称须使用中文')
    return value


def safe_description(value: str) -> str:
    words = [word for word in FORBIDDEN_WORDS if word in value]
    if words:
        raise ValueError('包含禁用词：' + '、'.join(words))
    return value


class OutfitText(LibraryModel):
    bride: Bride
    groom: Groom
    headwear: Headwear

    _safe = field_validator('bride', 'groom', 'headwear')(safe_description)

    @field_validator('headwear')
    @classmethod
    def headwear_form(cls, value: str) -> str:
        if not value.startswith('头纱与头饰：') or not value.endswith('不改变造型照的发型。'):
            raise ValueError('headwear 须以「头纱与头饰：」开头，以「不改变造型照的发型。」结尾')
        return value


class OutfitDraft(OutfitText):
    name: OutfitName
    note: Note

    _name = field_validator('name')(chinese_name)


class RoomLayout(LibraryModel):
    name: RoomName
    layout: Layout

    _name = field_validator('name')(chinese_name)
    _safe = field_validator('layout')(safe_description)


class AngleLayout(LibraryModel):
    """V7.279: the layout of a new angle of an existing room; its name is the area's (三到六个字)."""
    name: AreaName
    layout: Layout

    _name = field_validator('name')(chinese_name)
    _safe = field_validator('layout')(safe_description)


class RoomAreaText(LibraryModel):
    name: AreaName
    text: AreaText
    light: Light
    play: Play

    _name = field_validator('name')(chinese_name)
    _safe = field_validator('text', 'light', 'play')(safe_description)


class ReferenceBoxes(LibraryModel):
    boxes: list[Box]

    @field_validator('boxes')
    @classmethod
    def positive_area(cls, boxes: list[Box]) -> list[Box]:
        if any(x0 >= x1 or y0 >= y1 for x0, y0, x1, y1 in boxes):
            raise ValueError('模糊框必须有面积')
        return boxes


class RoomText(LibraryModel):
    mode: Mode
    layout: Layout
    area: RoomAreaText | None = None
    extra_boxes: list[Box] = Field(default_factory=list)
    # V7.279: an angle of an existing room of the style, not a room of its own. base_area: the number of the room's
    # area (described only in words) that the angle gives a picture to; None adds a new area.
    base_room: str | None = None
    base_area: int | None = Field(default=None, ge=2)

    _safe = field_validator('layout')(safe_description)


class LibraryJob(LibraryModel):
    kind: JobKind | None = None
    status: Literal['idle', 'running', 'failed'] = 'idle'
    error: str | None = None


class LibraryEvent(LibraryModel):
    at: str
    action: str
    note: str


class LibraryItem(LibraryModel):
    id: ItemId
    kind: Kind
    status: Status = 'draft'
    name: str
    style_ids: list[str] = Field(min_length=1)
    request: str
    note: Note = ''
    outfit: OutfitText | None = None
    room: RoomText | None = None
    image_url: str | None = None
    reference_url: str | None = None
    job: LibraryJob = Field(default_factory=LibraryJob)
    reject_reason: str | None = None
    source_brief_id: str | None = None
    history: list[LibraryEvent] = Field(default_factory=list)
    created_at: str
    updated_at: str

    @model_validator(mode='after')
    def matching_kind(self):
        if self.kind == 'outfit' and self.outfit is not None and self.room is None:
            if not self.request:
                raise ValueError('服饰设计需求不能为空')
            OutfitDraft(name=self.name, note=self.note, **self.outfit.model_dump())
        elif self.kind == 'room' and self.room is not None and self.outfit is None and len(self.style_ids) == 1:
            if self.room.base_room is not None:
                AngleLayout(name=self.name, layout=self.room.layout)
            elif self.room.base_area is not None:
                raise ValueError('只有角度条目可以指定区域')
            else:
                RoomLayout(name=self.name, layout=self.room.layout)
        else:
            raise ValueError('条目的内容和所选风格须符合条目类型')
        return self


class StyleSelection(LibraryModel):
    style_ids: list[str] = Field(min_length=1)


class OutfitCreate(StyleSelection):
    request: RequestText
    source_brief_id: str | None = None


class WriteRequest(LibraryModel):
    feedback: str | None = None


class RejectRequest(LibraryModel):
    reason: str = Field(min_length=1, max_length=300)


class OutfitPatch(LibraryModel):
    bride: Bride | None = None
    groom: Groom | None = None
    headwear: Headwear | None = None


class RoomPatch(LibraryModel):
    layout: Layout | None = None
    area: RoomAreaText | None = None


class ItemPatch(LibraryModel):
    name: str | None = None
    style_ids: list[str] | None = None
    note: Note | None = None
    outfit: OutfitPatch | None = None
    room: RoomPatch | None = None


class ImageChoice(LibraryModel):
    provider: str
    model: str


class ImageOptions(LibraryModel):
    outfit: ImageChoice
    room: ImageChoice
