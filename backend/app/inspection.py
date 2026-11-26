"""Inspect one photo and turn the findings into a reviewable repair plan."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from math import isfinite
from pathlib import Path
from statistics import median
from typing import Literal

import httpx
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .api88 import AUTH_MESSAGE
from .color_grade import DEFAULT_GRADE_BY_STYLE
from .config import Config
from .director import director_key_problem
from .hand_analysis import Coordinate, HandRegion, open_analysis_photo, vision_completion, vision_image_parts, vision_json
from .inspect_prompts import GENERAL_REPAIR_CLOSING, RECONSTRUCT_OPENING, SYSTEM_PROMPT
from .photo_prep import Face, detect_photo_faces
from .schemas import GradeId

logger = logging.getLogger(__name__)
LIKENESS_MARGIN = 0.05
MIN_LIKENESS_COMPARISONS = 3
Person = Literal['bride', 'groom']
FaceFixMethod = Literal['ai', 'facefusion', 'off']
FindingCategory = Literal['hand', 'extra', 'accessory', 'hair', 'clothing', 'background', 'text']
INSPECTION_SIZE_ERROR = '原图超过照片巡检的像素限制（16777216 像素）'


class Finding(HandRegion):
    category: FindingCategory
    touches_face: bool = False

    def repair_prompt(self) -> str:
        if self.category == 'hand':
            return super().repair_prompt()
        if self.status == 'uncertain':
            return ''
        if self.status == 'reconstruct':
            parts = [RECONSTRUCT_OPENING, f'局部结构重建建议：{self.label}。',
                     '需要理顺的局部结构：' + '；'.join(self.problems) + '。', '建议重建：' + self.goal]
        else:
            parts = [f'修复目标：{self.label}。', '具体问题：' + '；'.join(self.problems) + '。',
                     '具体修复：' + self.goal]
        if self.preserve:
            parts.append('必须保留：' + '；'.join(self.preserve) + '。')
        if self.uncertainties:
            label = '原图无法确认的部分：' if self.status == 'reconstruct' else '无法确认，不擅自补画：'
            parts.append(label + '；'.join(self.uncertainties) + '。')
        parts.append(GENERAL_REPAIR_CLOSING)
        return '\n'.join(parts)


class InspectionModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class _OverallCheck(InspectionModel):
    status: str
    problem: str = Field(max_length=120)

    @model_validator(mode='after')
    def validate_problem(self):
        if (self.status == 'ok') == bool(self.problem):
            raise ValueError('A problem is required only for a failed check')
        return self


class ToneCheck(_OverallCheck):
    status: Literal['ok', 'off']


class CompositionCheck(_OverallCheck):
    status: Literal['ok', 'failed']


class InspectionReport(InspectionModel):
    summary: str = Field(min_length=1, max_length=200)
    findings: list[Finding] = Field(max_length=6)
    tone: ToneCheck
    composition: CompositionCheck


class RepairStep(InspectionModel):
    kind: Literal['face_fix', 'regional_edit', 'grade', 'suggest_regenerate']
    person: Person | None = None
    method: FaceFixMethod | None = None
    finding_index: int | None = None
    prompt: str | None = None
    bbox: list[Coordinate] | None = None
    grade_id: GradeId | None = None
    reason: str
    executable: bool
    default_selected: bool


class LikenessCheck(InspectionModel):
    score: float
    comparison_count: int
    median: float | None
    flagged: bool


class InspectionCreate(InspectionModel):
    source_version_id: str = Field(min_length=1, max_length=128)


class InspectionRecord(InspectionModel):
    id: str
    source_version_id: str
    report: InspectionReport
    plan: list[RepairStep]
    likeness: dict[Person, LikenessCheck]
    created_at: str


class InspectionError(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message
        super().__init__(message)


def _mark_face_overlaps(report: InspectionReport, image: Image.Image,
                        detect_faces: Callable[[Image.Image], list[Face]]) -> InspectionReport:
    try:
        faces = detect_faces(image)
    except Exception as exc:
        logger.warning('Inspection face detection failed: %s', type(exc).__name__)
        raise InspectionError('inspection_face_detection_failed', '人脸检测失败，无法核对修图范围，请重试') from None
    width, height = image.size
    findings = []
    for finding in report.findings:
        x0, y0, x1, y1 = finding.bbox
        touches_face = any(
            max(x0 * width, face.x) < min(x1 * width, face.x + face.width)
            and max(y0 * height, face.y) < min(y1 * height, face.y + face.height)
            for face in faces
        )
        findings.append(finding.model_copy(update={'touches_face': touches_face}))
    return report.model_copy(update={'findings': findings})


class ApiInspector:
    def __init__(self, config: Config, *, transport: httpx.BaseTransport | None = None,
                 detect_faces: Callable[[Image.Image], list[Face]] | None = None):
        self.config, self.transport, self.detect_faces = config, transport, detect_faces

    def inspect(self, path: Path, model: str, provider: str) -> InspectionReport:
        problem = director_key_problem(self.config, provider)
        if problem:
            raise InspectionError('inspection_unavailable', problem)
        image = open_analysis_photo(path, INSPECTION_SIZE_ERROR)
        parts = vision_image_parts('这是方向校正后的完整原图。所有 bbox 都相对这张图。', image, 1600)
        try:
            response = vision_completion(self.config, self.transport, model=model, provider=provider,
                                         system_prompt=SYSTEM_PROMPT, parts=parts)
        except httpx.HTTPError as exc:
            logger.warning('Inspection transport failed provider=%s model=%s error=%s', provider, model, type(exc).__name__)
            raise InspectionError('inspection_failed', '照片巡检连接失败，请稍后重试') from None
        if response.status_code in (401, 402, 403):
            raise InspectionError('inspection_failed', AUTH_MESSAGE)
        if response.status_code >= 400:
            logger.warning('Inspection rejected provider=%s model=%s status=%s', provider, model, response.status_code)
            raise InspectionError('inspection_failed', '照片巡检请求被拒绝，请检查 AI 导演模型是否支持图片输入')
        try:
            report = InspectionReport.model_validate(vision_json(response, max_length=20000))
        except (ValueError, KeyError, IndexError, TypeError):
            raise InspectionError('inspection_invalid_output', '模型未返回有效的照片巡检报告，请重试或更换支持看图的 AI 导演模型') from None
        return _mark_face_overlaps(report, image, self.detect_faces or detect_photo_faces)


class MockInspector:
    def __init__(self, *, detect_faces: Callable[[Image.Image], list[Face]] | None = None):
        self.detect_faces = detect_faces

    def inspect(self, path: Path, model: str, provider: str) -> InspectionReport:
        image = open_analysis_photo(path, INSPECTION_SIZE_ERROR)
        report = InspectionReport(
            summary='模拟巡检：一处手指粘连示例。',
            findings=[Finding(category='hand', status='repair', label='画面下方的手',
                              bbox=[0.40, 0.60, 0.58, 0.77], evidence=['两根指尖的轮廓连在一起'],
                              problems=['指尖粘连'], goal='分开相连的指尖，分别形成自然的指尖轮廓',
                              preserve=['原有手势和手腕位置'], uncertainties=[])],
            tone=ToneCheck(status='ok', problem=''), composition=CompositionCheck(status='ok', problem=''),
        )
        return _mark_face_overlaps(report, image, self.detect_faces or detect_photo_faces)


def evaluate_likeness(current: Mapping | None, others: Iterable[Mapping | None]) -> dict[Person, LikenessCheck]:
    """Use photo_versions.face_scores (ArcFace cosine similarity per role)."""
    others = [scores for scores in others if scores is not None]
    result = {}
    for person in ('bride', 'groom'):
        score = current.get(person) if current else None
        if score is None or not isfinite(score):
            continue
        comparisons = [scores.get(person) for scores in others]
        comparisons = [other for other in comparisons if other is not None and isfinite(other)]
        baseline = None
        if len(comparisons) >= MIN_LIKENESS_COMPARISONS:
            baseline = median(Decimal(str(other)) for other in comparisons)
        # Preserve the strict threshold at equality, even for scores represented as floats.
        flagged = baseline is not None and baseline - Decimal(str(score)) > Decimal(str(LIKENESS_MARGIN))
        result[person] = LikenessCheck(score=score, comparison_count=len(comparisons),
                                       median=float(baseline) if baseline is not None else None, flagged=flagged)
    return result


def plan_repairs(report: InspectionReport, likeness: Mapping[Person, LikenessCheck],
                 settings: Mapping[Person, FaceFixMethod], style: str) -> list[RepairStep]:
    steps = []
    for person, label in (('bride', '新娘'), ('groom', '新郎')):
        check = likeness.get(person)
        if check is None or not check.flagged:
            continue
        method = settings[person]
        reason = f'{label}的相似度 {check.score:.3f} 低于项目其他照片的中位数 {check.median:.3f}。'
        if method == 'off':
            reason += '此人已关闭自动修脸，可手动选择修脸方式。'
        steps.append(RepairStep(kind='face_fix', person=person, method=method, reason=reason,
                                executable=True, default_selected=method != 'off'))

    for index, finding in enumerate(report.findings):
        executable = not finding.touches_face and finding.status != 'uncertain'
        if finding.touches_face:
            reason = '定位框与检测到的人脸重叠，请核对范围。'
        elif finding.status == 'uncertain':
            reason = '现有画面无法支持具体修复，请人工核对。'
        elif finding.status == 'reconstruct':
            reason = '有可见依据的局部重建建议，请确认后采用。'
        else:
            reason = '可在标记范围内修复已确认的局部问题。'
        steps.append(RepairStep(kind='regional_edit', finding_index=index, prompt=finding.repair_prompt(),
                                bbox=finding.bbox, reason=reason, executable=executable,
                                default_selected=executable and finding.status == 'repair'))

    if report.tone.status == 'off':
        grade = DEFAULT_GRADE_BY_STYLE.get(style)
        suggestion = '可试用此风格的调色预设。' if grade else '请手动选择调色预设。'
        steps.append(RepairStep(kind='grade', grade_id=grade, reason=f'{report.tone.problem}\n{suggestion}',
                                executable=grade is not None, default_selected=False))
    if report.composition.status == 'failed':
        steps.append(RepairStep(kind='suggest_regenerate', reason=f'{report.composition.problem}\n建议重新生成。',
                                executable=False, default_selected=False))
    return steps
