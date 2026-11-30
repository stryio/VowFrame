"""HTTP request and response models matching docs/API.md."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .retouch import RetouchSettings

Role = Literal['bride', 'groom']
FaceFixTarget = Literal['bride', 'groom', 'both']
TaskStatus = Literal['waiting', 'held', 'running', 'completed', 'failed', 'cancelled', 'interrupted']
GradeId = Literal[
    'french_soft',
    'city_reference', 'city_soft', 'xijia_velvet', 'xijia_portra', 'forest_green', 'lawn_green',
    'korean_clear',
]
# Shots written from now on; stored works may also carry the retired V3.4–V3.11 ladder.
ShotSize = Literal['wide', 'full', 'three_quarter', 'half', 'close']
StoredShotSize = Literal['full', 'three_quarter', 'half', 'close', 'wide', 'medium', 'extreme_close', 'detail']


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class ProjectCreate(InputModel):
    name: str = ''


MakeupLevel = Literal['light', 'natural', 'refined']
BrideHairLength = Literal['long', 'medium', 'short']
GroomHairLength = Literal['buzz', 'short', 'medium']
HeightGap = Literal['similar', 'slightly', 'half_head', 'one_head', 'bride_taller']  # V7.180, prompts.HEIGHT_GAPS


class ProjectPatch(InputModel):
    name: str | None = None
    person_a_role: Role | None = None
    makeup_level: MakeupLevel | None = None
    groom_makeup_level: MakeupLevel | None = None
    bride_retouch_settings: RetouchSettings | None = None
    groom_retouch_settings: RetouchSettings | None = None
    # V7.125: take off this person's glasses in their next makeup / retouched photos (and so their looks).
    bride_remove_glasses: bool | None = None
    groom_remove_glasses: bool | None = None
    bride_hair_length: BrideHairLength | None = None
    groom_hair_length: GroomHairLength | None = None
    height_gap: HeightGap | None = None

    @field_validator('name', 'person_a_role', 'makeup_level', 'groom_makeup_level', 'bride_hair_length', 'groom_hair_length',
                     'height_gap', 'bride_retouch_settings', 'groom_retouch_settings', 'bride_remove_glasses', 'groom_remove_glasses')
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class PreviewCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    style_ids: list[str] | None = None
    model: str | None = None
    # V7.34: the room each style with rooms is shot in ({style_id: room_id}); a style left out takes its first room.
    # V7.56: or several rooms ({style_id: [room_id, ...]}), one sample each; a style has a sample per room.
    rooms: dict[str, str | list[str]] | None = None
    # V7.37: the outfit each style is shot in ({style_id: outfit_id}), picked with the room; it also becomes the
    # project's choice for the style. A style left out wears the project's choice.
    outfits: dict[str, str] | None = None
    # V7.115: or the samples to make again, by id, each in its own style, room and outfit (instead of the three above).
    slot_ids: list[str] | None = None
    # Each sample is shot from its style's selected bride look and the selected groom look (V7.0).

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class PhotoBatchCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    draft_id: str
    model: str | None = None

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class MomentDraftCreate(InputModel):
    preview_slot_id: str
    count: int
    landscape_count: int = 0
    # V7.122: 'welcome' asks the director for photos for the welcome board at the banquet door.
    purpose: Literal['album', 'welcome'] = 'album'
    # V7.134: the user's own actions; the first shots follow them in order, one each, at most `count`.
    actions: list[str] = Field(default_factory=list)
    # V7.187: 强制正脸, every clearly visible face looks into the lens; album sets only.
    front_faces: bool = False


class RegeneratePrompt(InputModel):
    source_version_id: str = Field(min_length=1)
    prompt: str = Field(pattern=r'\S')


class RegenerateCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    mode: Literal['same', 'identity_boost']
    model: str | None = None
    prompt_edit: RegeneratePrompt | None = None

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class ChangePoseCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    model: str | None = None

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class BatchActionCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    slot_ids: list[str]
    action: Literal['same', 'identity_boost', 'change_pose', 'change_shot', 'face_swap', 'face_fix']
    shot_size: ShotSize | None = None
    model: str | None = None
    face_target: FaceFixTarget = 'both'

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class LookItem(InputModel):
    # The hairstyle; the bride's makeup colour and finish come from the style (V7.0).
    hairstyle_id: str
    # V7.61: the bride's earrings and necklace (prompts.JEWELRY); none when omitted. Not for the groom.
    jewelry_id: str | None = None


class CandidateFaceFixCreate(InputModel):
    client_request_id: str = Field(min_length=1, max_length=128)
    source_asset_id: str = Field(min_length=1)
    model: str | None = None


class LookCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    person: Literal['a', 'b']
    # The style a bride look is made for (V7.0); omitted for the groom, whose looks every style shares.
    style_id: str | None = None
    items: list[LookItem] = Field(min_length=1, max_length=16)


class MakeupCreate(InputModel):
    """Makeup candidates of the bride for one style (V7.8), or the groom's retouched photos (V7.22, no style): each
    is one paid edit of the person's uploaded photo."""
    client_request_id: str = Field(min_length=1)
    person: Literal['a', 'b']
    style_id: str | None = None
    count: int = Field(ge=1, le=4)
    # V7.162: the bride's colour family, one of the style's (recommended first); None for the recommended one.
    makeup_color: str | None = None


class CandidateAgain(InputModel):
    client_request_id: str = Field(min_length=1)
    prompt: str
    model: str | None = None
    provider: Literal['88api', 'pptoken', 'ark'] | None = None

    @field_validator('prompt', mode='before')
    @classmethod
    def strip_prompt(cls, value):
        if isinstance(value, str):
            value = value.strip()
        return value

    @field_validator('prompt')
    @classmethod
    def validate_prompt_length(cls, value):
        if len(value) > 20000:
            raise ValueError('提示词不能超过 20000 个字符')
        return value


class StepSkip(InputModel):
    """Skip the makeup (retouch) step or the hair step of one person's look (V7.126): the photo before the step is
    used as it is, with no edit. style_id: as MakeupCreate / LookCreate."""
    person: Literal['a', 'b']
    style_id: str | None = None


class MakeupReuse(InputModel):
    """Use a ready makeup of another style for this style too, with the looks made on it (V7.21); no new edit."""
    style_id: str


class RestoreCreate(InputModel):
    version_id: str


class ExportCreate(InputModel):
    slot_ids: list[str] | None = None
    grade: GradeId | None = None


class ProofExportCreate(InputModel):
    slot_ids: list[str]
    collection_id: str | None = None
    # 2026-11-17 (user: 我希望导出可以选择原图导出，也可以选择带不带水印，编号): full size instead of 1600 px, the
    # watermark text of the settings, and the number drawn on the picture (the file is named by it either way).
    original: bool = False
    watermark: bool = False
    number: bool = True
    grade: GradeId | None = None


class ProofExport(BaseModel):
    """A proof sheet written to the proof folder (2026-11-16)."""
    folder: str
    count: int
    # Pictures written this time (new or changed); the others were already there unchanged.
    written: int
    removed: list[str] = Field(description='Previous file formats of the selected photos replaced by this export.')


class SettingsPatch(InputModel):
    default_model: str | None = None
    batch_reference_mode: str | None = None
    director_model: str | None = None
    portrait_ratio: str | None = None
    # V7.1: replaces auto_face_swap. A preset that sets both people (V7.29: auto_face_fix_bride / _groom set one).
    auto_face_fix: Literal['split', 'ai', 'facefusion', 'off'] | None = None
    auto_face_fix_bride: Literal['ai', 'facefusion', 'off'] | None = None
    auto_face_fix_groom: Literal['ai', 'facefusion', 'off'] | None = None
    # The AI face fix's image model; null follows the default model.
    face_fix_model: str | None = None
    # V7.26: the wash's image model; null follows the default model.
    wash_model: str | None = None
    # V7.27: the image service of face fixes (hand fixes too) and of washes; null follows image_provider.
    face_fix_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    wash_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    # 2026-11-13: the other steps' own service and model (db.STAGE_KINDS); null follows image_provider / default_model.
    face_model: str | None = None
    face_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    regional_model: str | None = None
    regional_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    makeup_model: str | None = None
    makeup_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    look_model: str | None = None
    look_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    style_art_model: str | None = None
    style_art_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    style_art_combine_model: str | None = None
    style_art_combine_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    # 2026-11-18: previews (样片) and photos (成片).
    preview_model: str | None = None
    preview_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    photo_model: str | None = None
    photo_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    preview_resolution: Literal['2K', '4K'] | None = None
    photo_resolution: Literal['2K', '4K'] | None = None
    face_score_model: Literal['arcface', 'lvface'] | None = None
    # V7.11: the image service, '88api', 'pptoken' or 'ark' (2026-11-13).
    image_provider: Literal['88api', 'pptoken', 'ark'] | None = None
    # The service the AI director uses; director_model is that service's model.
    director_provider: Literal['88api', 'pptoken'] | None = None
    # V7.33: whether new shots of a live style copy the clothes and the place from its style art.
    style_art_mode: Literal['on', 'off'] | None = None
    # 2026-11-16: the proof folder; '' or null clears it.
    proof_dir: str | None = None
    # 2026-11-17: the watermark text proof pictures may carry; '' or null clears it.
    proof_watermark: str | None = Field(default=None, max_length=30)
    # 2026-11-16: the quality of GPT image requests, one setting for every service.
    gpt_quality: Literal['medium', 'high', 'xhigh', 'max'] | None = None
    photo_prompt_language: Literal['zh', 'en'] | None = None
    style_art_prompt_language: Literal['zh', 'en'] | None = None
    styling_prompt_language: Literal['zh', 'en'] | None = None

    @field_validator('default_model', 'batch_reference_mode', 'portrait_ratio', 'auto_face_fix')
    @classmethod
    def reject_null_default_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class ImageProvider(BaseModel):
    id: Literal['88api', 'pptoken', 'ark']
    name: str
    available: bool
    # Why it cannot be selected, written for the user; null when it can.
    reason: str | None


class Settings(BaseModel):
    default_model: str
    batch_reference_mode: Literal['prompt_only', 'with_preview']
    director_model: str | None
    portrait_ratio: Literal['3:4', '2:3', '9:16']
    # The preset the two people's methods make, or 'custom' for another pair (V7.29).
    auto_face_fix: Literal['split', 'ai', 'facefusion', 'off', 'custom']
    # V7.29: what each person gets after a picture is generated.
    auto_face_fix_bride: Literal['ai', 'facefusion', 'off']
    auto_face_fix_groom: Literal['ai', 'facefusion', 'off']
    # Null: AI face fixes use default_model.
    face_fix_model: str | None
    # V7.26: null, washes use default_model.
    wash_model: str | None
    # V7.27: the image service of face fixes (hand fixes too) and of washes; null follows image_provider.
    face_fix_provider: Literal['88api', 'pptoken', 'ark'] | None
    wash_provider: Literal['88api', 'pptoken', 'ark'] | None
    # 2026-11-13: the other steps' own service and model; null follows image_provider / default_model.
    face_model: str | None
    face_provider: Literal['88api', 'pptoken', 'ark'] | None
    regional_model: str | None
    regional_provider: Literal['88api', 'pptoken', 'ark'] | None
    makeup_model: str | None
    makeup_provider: Literal['88api', 'pptoken', 'ark'] | None
    look_model: str | None
    look_provider: Literal['88api', 'pptoken', 'ark'] | None
    style_art_model: str | None
    style_art_provider: Literal['88api', 'pptoken', 'ark'] | None
    style_art_combine_model: str | None
    style_art_combine_provider: Literal['88api', 'pptoken', 'ark'] | None
    # 2026-11-18: previews (样片) and photos (成片).
    preview_model: str | None
    preview_provider: Literal['88api', 'pptoken', 'ark'] | None
    photo_model: str | None
    photo_provider: Literal['88api', 'pptoken', 'ark'] | None
    preview_resolution: Literal['2K', '4K']
    photo_resolution: Literal['2K', '4K']
    face_score_model: Literal['arcface', 'lvface']
    # V7.11: the image service models both services offer go to, and whether each one can be selected.
    image_provider: Literal['88api', 'pptoken', 'ark']
    image_providers: list[ImageProvider]
    director_provider: Literal['88api', 'pptoken']
    director_providers: list[ImageProvider]
    style_art_mode: Literal['on', 'off']
    # 2026-11-16: the folder proof sheets go to (as typed, a Windows path is fine); null when not set.
    proof_dir: str | None = None
    # 2026-11-17: the watermark text proof pictures may carry; null when not set.
    proof_watermark: str | None = None
    # 2026-11-16: the quality of GPT image requests (models.GPT_QUALITIES); new tasks record it.
    gpt_quality: Literal['medium', 'high', 'xhigh', 'max']
    photo_prompt_language: Literal['zh', 'en']
    style_art_prompt_language: Literal['zh', 'en']
    styling_prompt_language: Literal['zh', 'en']


class StyleSource(BaseModel):
    image_url: str
    versions_url: str
    current_version_id: str


class StyleSourceVersion(BaseModel):
    id: str
    version_number: int
    status: Literal['waiting', 'running', 'ready', 'failed', 'interrupted']
    is_current: bool
    image_url: str | None = None
    source_version_id: str | None = None
    model: str | None = None
    error_message: str | None = None
    created_at: str | None = None


class StyleArt(BaseModel):
    """A live style's art (V7.33): its outfit, worn by no one, standing in its main scene."""
    style_id: str
    style_name: str
    outfit_id: str
    outfit_name: str
    # V7.34: the room this art shows, for a style with rooms (V7.50: one art per room, of its main picture, area 1);
    # null for a main-scene art.
    room_id: str | None = None
    room_name: str | None = None
    area: int | None = None
    area_name: str | None = None
    area_image_url: str | None = None
    # The latest attempt: null when the style has none yet (it is made when a shot first needs it).
    id: str | None = None
    status: Literal['running', 'ready', 'failed', 'interrupted'] | None = None
    model: str | None = None
    error_message: str | None = None
    created_at: str | None = None
    finished_at: str | None = None
    # URLs of the three pictures (outfit on white, empty scene, the two together); null until made.
    product_url: str | None = None
    scene_url: str | None = None
    scene_source: StyleSource | None = None
    product_source: StyleSource | None = None
    image_url: str | None = None
    # What new shots use when the latest attempt failed: the earlier ready art, if any.
    in_use_id: str | None = None
    # Paid edits that making it (again) costs now (V7.35): 3 for a main-scene art; 1 for a room, 2 while its outfit
    # has no outfit-on-white picture yet.
    cost: int = 3


class Model(BaseModel):
    id: str
    name: str
    family: Literal['openai', 'gemini', 'seedream']
    max_reference_images: int
    description: str
    # The image services offering it (V7.11).
    providers: list[Literal['88api', 'pptoken', 'ark']]


class RoomAreaBrief(BaseModel):
    name: str
    # The room's main picture for area 1; for another area its angle added in the library (V7.279), else null (V7.50).
    image_url: str | None = None


class StyleArtSourcePreview(BaseModel):
    scene_url: str
    product_url: str
    scene_source: StyleSource | None = None
    product_source: StyleSource | None = None


class RoomBrief(BaseModel):
    """A room a style is shot in (V7.34): its areas, the first being the room's main picture."""
    id: str
    name: str
    areas: list[RoomAreaBrief]
    # The room's art follows its main picture's staging (rooms.RoomArea.placed); V7.279: it takes no angles.
    placed: bool = False
    source_previews: dict[str, StyleArtSourcePreview] = Field(default_factory=dict)
    scene_source: StyleSource | None = None


class Style(BaseModel):
    id: str
    name: str
    description: str
    default_preview: bool
    retired: bool
    # V7.34: the rooms a sample of this style can be shot in; empty for a style without rooms.
    rooms: list[RoomBrief] = []
    outfit_sources: dict[str, StyleSource] = Field(default_factory=dict)


class SlotOutfit(BaseModel):
    """The fixed outfit a sample is shot in (V7.115)."""
    id: str
    name: str


class ShotRoom(BaseModel):
    """The room (V7.34) a picture was shot in, and the area (1 is the room's main picture)."""
    id: str
    name: str
    area: int | None = None
    area_name: str | None = None


class Person(BaseModel):
    asset_id: str | None
    left_asset_id: str | None = None
    right_asset_id: str | None = None
    # V7.48: the full side (profile) photos; left/right above are the half side ones.
    left_full_asset_id: str | None = None
    right_full_asset_id: str | None = None
    role: Role
    # Every photo uploaded for each facing ('front', 'left', ...), oldest first; replacing one keeps the old one.
    photo_history: dict[str, list[str]] = {}
    photo_warnings: list[str] = []


class FaceScores(BaseModel):
    """Similarity to each person's front photo from one face-recognition model."""
    bride: float | None
    groom: float | None


class VersionRef(BaseModel):
    id: str
    asset_id: str
    version_number: int
    created_at: str
    model: str | None
    source_version_id: str | None
    # V7.25: how this version was made ('face_swap', 'face_fix', 'hand_fix', …); null for a first generation.
    regenerate_mode: Literal['same', 'identity_boost', 'change_pose', 'change_shot', 'face_swap', 'face_fix', 'hand_fix', 'wash', 'grade', 'regional_edit', 'makeup'] | None = None
    face_scores: FaceScores | None = None
    lvface_scores: FaceScores | None = None
    # The service returned another size than requested, e.g. '要求 1728×2304，实际 1086×1448'; null when it did not.
    size_warning: str | None = None


class VersionDetail(BaseModel):
    id: str
    asset_id: str
    version_number: int
    created_at: str
    model: str | None
    pose_id: str | None
    pose_name: str | None
    shot_size: StoredShotSize | None = None
    regenerate_mode: Literal['same', 'identity_boost', 'change_pose', 'change_shot', 'face_swap', 'face_fix', 'hand_fix', 'wash', 'grade', 'regional_edit', 'makeup'] | None
    source_version_id: str | None
    is_current: bool
    face_scores: FaceScores | None = None
    lvface_scores: FaceScores | None = None
    # The service returned another size than requested, e.g. '要求 1728×2304，实际 1086×1448'; null when it did not.
    size_warning: str | None = None


class TaskBrief(BaseModel):
    id: str
    status: TaskStatus
    error_code: str | None
    error_message: str | None
    model: str | None
    regenerate_mode: Literal['same', 'identity_boost', 'change_pose', 'change_shot', 'face_swap', 'face_fix', 'hand_fix', 'wash', 'grade', 'regional_edit', 'makeup'] | None


class Slot(BaseModel):
    id: str
    kind: Literal['preview', 'photo']
    style_id: str
    style_name: str
    batch_id: str
    pose_id: str | None
    pose_name: str | None
    shot_size: StoredShotSize | None = None
    current_version: VersionRef | None
    version_count: int
    latest_task: TaskBrief | None
    is_stale: bool
    # The styled photos the current version was shot from (V4.0); null for older pictures.
    styled_asset_ids: dict[str, str] | None = None
    # The looks the current version was shot from (V5.0); null for older pictures.
    look_ids: dict[str, str] | None = None
    # The room the current version was shot in (V7.34); null for styles without rooms and older pictures.
    room: ShotRoom | None = None
    # The style art the current version was shot from (V7.35): its image asset; null without one.
    style_art_asset_id: str | None = None
    # V7.115: the outfit a sample's card is for, or a set photo's; null for pictures from before outfits.
    outfit: SlotOutfit | None = None
    # 2026-11-16: its number in the customer's proof sheet; null until it is first exported there.
    proof_number: int | None = None
    proof_shown: bool = False


class Look(BaseModel):
    id: str
    candidate_number: int
    person: Literal['a', 'b']
    role: Role
    # The style a bride look was made for (V7.0); null for the groom's and for looks of older versions.
    style_id: str | None
    hairstyle_id: str
    hairstyle_name: str
    # V7.61: the earrings and necklace the bride wears on this look; null for none.
    jewelry_id: str | None = None
    jewelry_name: str | None = None
    makeup_color: str | None
    makeup_color_name: str | None
    makeup_level: MakeupLevel
    hair_length: str
    retouch_settings: RetouchSettings
    # V7.125: the glasses were taken off in the makeup / retouch edit this look was made on (or in this side look).
    remove_glasses: bool = False
    status: Literal['waiting', 'running', 'ready', 'failed', 'interrupted']
    model: str | None = None
    error_code: str | None
    error_message: str | None
    asset_id: str | None
    source_asset_id: str
    selected: bool
    selected_order: int | None
    usable: bool
    unusable_reason: str | None
    # Likeness to the uploaded photo (FaceFusion's ArcFace cosine similarity); null until measured.
    face_score: float | None
    lvface_face_score: float | None = None
    # Scoring of this picture is still queued; a ready picture that is not pending and has no score was not scored.
    face_score_pending: bool = False
    created_at: str
    # V7.5: the bride's made-up photo before the hair edit, and its likeness; null for one-edit looks.
    makeup_asset_id: str | None
    makeup_face_score: float | None
    lvface_makeup_face_score: float | None = None
    # 'user' when the user picked the selected look, 'auto' when it was picked as the most similar; null otherwise.
    selected_by: Literal['user', 'auto'] | None
    # V7.8: the makeup candidate the hair was done on; null for the groom's and for looks made before V7.8.
    makeup_id: str | None
    # V7.21: the style whose colour family and finish the bride's makeup was painted in (style_id unless the look
    # was reused from another style); null for the groom's.
    makeup_style_id: str | None
    # V7.126: the makeup step was skipped (the person wears their own makeup from the photo) / the hair step was
    # skipped (the look is the makeup's picture itself).
    makeup_skipped: bool = False
    hair_skipped: bool = False
    regional_edited: bool = False
    face_fixed: bool = False
    edit_source_asset_id: str | None = None


class Makeup(BaseModel):
    """The bride's makeup for one style, hair unchanged (V7.8); new bride looks of the style use the selected one.
    V7.22: the groom's retouched photo, hair unchanged (role 'groom', no style or colour); his new looks use it."""
    id: str
    candidate_number: int
    person: Literal['a', 'b']
    role: Role
    style_id: str | None
    # V7.21: the style whose colour family and finish it was painted in; style_id unless reused from another style.
    makeup_style_id: str | None
    style_name: str | None
    makeup_style_name: str | None
    makeup_color: str | None
    makeup_color_name: str | None
    makeup_level: MakeupLevel
    status: Literal['waiting', 'running', 'ready', 'failed', 'interrupted']
    model: str | None = None
    retouch_settings: RetouchSettings
    # V7.125: this edit took off the person's glasses.
    remove_glasses: bool = False
    error_code: str | None
    error_message: str | None
    asset_id: str | None
    source_asset_id: str
    selected: bool
    # 'user' when the user picked it, 'auto' when it was picked as the most similar; null when not selected.
    selected_by: Literal['user', 'auto'] | None
    usable: bool
    unusable_reason: str | None
    # Likeness to the uploaded photo, as Look.face_score.
    face_score: float | None
    lvface_face_score: float | None = None
    # Scoring of this picture is still queued; a ready picture that is not pending and has no score was not scored.
    face_score_pending: bool = False
    created_at: str
    # V7.126: the step was skipped: this is the uploaded photo itself, with no edit.
    skipped: bool = False
    regional_edited: bool = False
    face_fixed: bool = False
    edit_source_asset_id: str | None = None


class HairstyleOption(BaseModel):
    id: str
    name: str
    role: Role
    lengths: list[str]
    updo: bool


class MakeupColorOption(BaseModel):
    id: str
    name: str
    text: str


class StyleMakeup(BaseModel):
    primary: str
    alternates: list[str]
    needs_updo: bool


class LookDefault(BaseModel):
    hairstyle_id: str


class OutfitOption(BaseModel):
    id: str
    name: str
    bride: str
    groom: str
    headwear: str
    image_url: str


class JewelryOption(BaseModel):
    id: str
    name: str
    text: str


class LookOptions(BaseModel):
    hairstyles: list[HairstyleOption]
    makeup_colors: list[MakeupColorOption]
    styles: dict[str, StyleMakeup]
    # The fixed outfits (V7.17), and which of them each style offers, the default first.
    outfits: list[OutfitOption]
    style_outfits: dict[str, list[str]]
    # V7.61: the bride's jewelry to choose from on a look, and the one each style suggests first.
    jewelry: list[JewelryOption]
    style_jewelry: dict[str, str]


class OutfitChoice(InputModel):
    outfit_id: str


class PropChoice(InputModel):
    prop_ids: list[str]


class PhotoChoice(InputModel):
    """An earlier uploaded photo of a person and angle to use again."""
    asset_id: str


class PhotoSet(BaseModel):
    style_id: str
    style_name: str
    slot_count: int
    completed_count: int
    batch_ids: list[str]


class PhotoCollectionName(InputModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class PhotoCollectionCreate(PhotoCollectionName):
    slot_ids: list[str] = Field(min_length=1)


class PhotoCollectionMembers(InputModel):
    slot_ids: list[str] = Field(min_length=1)
    action: Literal['add', 'remove']


class PhotoCollection(BaseModel):
    id: str
    name: str
    slot_ids: list[str]


class ProjectSummary(BaseModel):
    id: str
    name: str
    created_at: str
    updated_at: str
    stage: Literal['upload', 'style', 'shooting']
    cover_asset_id: str | None
    photo_count: int
    active_task_count: int
    has_pending_recovery: bool


class ProjectDetail(ProjectSummary):
    has_pending_face_scores: bool
    makeup_level: MakeupLevel
    groom_makeup_level: MakeupLevel
    bride_retouch_settings: RetouchSettings
    groom_retouch_settings: RetouchSettings
    bride_remove_glasses: bool = False
    groom_remove_glasses: bool = False
    bride_hair_length: BrideHairLength
    groom_hair_length: GroomHairLength
    height_gap: HeightGap | None = None  # V7.180: None until the user picks one
    person_a: Person
    person_b: Person
    previews: list[Slot]
    photo_sets: list[PhotoSet]
    photos: list[Slot]
    photo_collections: list[PhotoCollection]
    # Front look candidates of both people (V5.0), oldest first.
    looks: list[Look]
    # V7.24: the side looks new shots of these front looks use (one per look and angle, from the current side
    # photo), oldest first. Deleting one makes the next shot that needs it edit a new one.
    side_looks: list[SideLook]
    # Per style, the looks a new sample uses (V7.0): the bride's selected look for the style and the groom's
    # selected look; null where none is selected yet.
    style_looks: dict[str, dict[str, str | None]]
    # Per style, the fixed outfit a new sample wears (V7.17).
    style_outfits: dict[str, str]
    # The bride's makeup candidates of every style (V7.8), oldest first.
    makeups: list[Makeup]
    # Per person, the default candidates for their stated hair length.
    default_look_items: dict[str, list[LookDefault]]


class SideLook(BaseModel):
    """A side look (V5.0): a side photo edited into the same look as its front look. Since V7.30 the user makes it in
    the look step; a shot that needs one that is not ready still makes it then."""
    id: str
    parent_look_id: str
    person: Literal['a', 'b']
    role: Role
    angle: Literal['left', 'right']
    # V7.48: which side photo it was made from: 'left' / 'right' the half side, 'left_full' / 'right_full' the profile.
    facing: Literal['left', 'right', 'left_full', 'right_full']
    # V7.30: queued and running ones have no image yet; failed ones carry the reason.
    status: Literal['waiting', 'running', 'ready', 'failed', 'interrupted']
    error_message: str | None
    asset_id: str | None
    # The uploaded side photo it was made from.
    source_asset_id: str
    created_at: str
    # V7.45: likeness to that side photo; null until scored, or when no face was found or scoring is off.
    face_score: float | None = None
    lvface_face_score: float | None = None
    face_score_pending: bool = False


class Batch(BaseModel):
    id: str
    project_id: str
    batch_type: Literal['preview', 'photo', 'regenerate']
    style_id: str | None
    style_name: str | None
    created_at: str
    status: Literal['running', 'held', 'needs_attention', 'completed']
    total: int
    counts: dict[TaskStatus, int]
    # V7.12: the user paused it; its queued tasks are held until it continues.
    paused: bool


class FaceFixInput(BaseModel):
    role: Role
    clean_asset_id: str
    marked_asset_id: str
    reference_asset_id: str


class Task(BaseModel):
    id: str
    project_id: str
    batch_id: str
    target_slot_id: str
    status: TaskStatus
    style_id: str
    pose_id: str | None
    moment_title: str | None = None
    moment_shot_size: StoredShotSize | None = None
    prompt: str
    error_code: str | None
    error_message: str | None
    auto_retry_count: int
    retry_of_task_id: str | None
    regenerate_mode: Literal['same', 'identity_boost', 'change_pose', 'change_shot', 'face_swap', 'face_fix', 'hand_fix', 'wash', 'grade', 'regional_edit', 'makeup'] | None
    source_version_id: str | None
    model: str | None
    face_fix_inputs: list[FaceFixInput] = Field(default_factory=list)
    created_at: str
    started_at: str | None
    finished_at: str | None


class Moment(BaseModel):
    title: str
    shot_size: ShotSize
    orientation: Literal['portrait', 'landscape']
    bride_facing: Literal['front', 'left', 'right', 'left_full', 'right_full']
    groom_facing: Literal['front', 'left', 'right', 'left_full', 'right_full']
    text: str
    scene: int | None = None
    faces_clear: bool = True
    # V7.134: the user's action this shot was written from; null for the director's own shots.
    requested_action: str | None = None


class MomentDraft(BaseModel):
    id: str
    project_id: str
    preview_slot_id: str
    style_id: str
    style_name: str
    director_model: str | None
    purpose: Literal['album', 'welcome']
    front_faces: bool = False
    moments: list[Moment]
    used_by_batch_id: str | None
    created_at: str
    updated_at: str


class MomentPatch(InputModel):
    title: str | None = None
    shot_size: ShotSize | None = None
    orientation: Literal['portrait', 'landscape'] | None = None
    bride_facing: Literal['front', 'left', 'right', 'left_full', 'right_full'] | None = None
    groom_facing: Literal['front', 'left', 'right', 'left_full', 'right_full'] | None = None
    text: str | None = None
    faces_clear: bool | None = None


class MomentRewrite(InputModel):
    shot_size: ShotSize | None = None
    # V7.134: rewrite the shot from the user's own action, keeping its shot size and orientation.
    action: str | None = None


class ChangeShotCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    shot_size: ShotSize
    model: str | None = None

    @field_validator('model')
    @classmethod
    def reject_null_model(cls, value):
        if value is None:
            raise ValueError('字段不能为 null')
        return value


class PictureEditCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    # The image model for the edits; the default model when omitted.
    model: str | None = None


class FaceFixCreate(PictureEditCreate):
    face_target: FaceFixTarget = 'both'
    # Optional per-person override of the reference look; omitted means the look the picture was shot from.
    bride_reference_asset_id: str | None = None
    groom_reference_asset_id: str | None = None


class FinishedMakeupCreate(InputModel):
    client_request_id: str = Field(min_length=1)
    person: Literal['a', 'b']
    level: MakeupLevel
    retouch_settings: RetouchSettings
    model: str | None = None


class GradeCreate(InputModel):
    """V7.146: a film-look colour grade of the current picture, done locally; the style's grade when omitted."""
    client_request_id: str = Field(min_length=1)
    grade: GradeId | None = None


class GradeOption(BaseModel):
    id: str
    name: str
    note: str


class FaceSwapCreate(InputModel):
    client_request_id: str = Field(min_length=1)
