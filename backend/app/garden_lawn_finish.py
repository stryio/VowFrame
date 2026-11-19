from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .color_grade import grade_image
from .photo_prep import Face


@dataclass(frozen=True)
class FinishResult:
    graded: Image.Image
    finished: Image.Image
    vegetation: np.ndarray
    fabric: np.ndarray
    face_highlights: np.ndarray
    actions: dict[str, str]


def _ramp(low: float, high: float, values: np.ndarray) -> np.ndarray:
    weight = np.clip((values - low) / (high - low), 0, 1)
    return weight * weight * (3 - 2 * weight)


def _components(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return labels, stats[1:, cv2.CC_STAT_AREA]


def _vegetation(hsv: np.ndarray) -> np.ndarray:
    hue, saturation = hsv[:, :, 0], hsv[:, :, 1]
    green = _ramp(56, 76, hue) * (1 - _ramp(130, 152, hue)) * _ramp(0.22, 0.43, saturation)
    labels, areas = _components(green > 0.42)
    border = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
    vegetation_ids = np.flatnonzero(areas >= green.size * 0.003) + 1
    connected = np.isin(labels, np.intersect1d(border, vegetation_ids))
    interior = cv2.distanceTransform(connected.astype(np.uint8), cv2.DIST_L2, 3)
    return green * _ramp(0, max(3, max(green.shape) * 0.004), interior)


def _bright_fabric(lab: np.ndarray, faces: list[Face]) -> np.ndarray:
    light, red, yellow = cv2.split(lab)
    neutral = np.hypot(red, yellow) < 14
    fabric = np.zeros_like(light)
    if len(faces) != 2:
        return fabric
    for face in faces:
        center = face.x + face.width / 2
        left = max(0, round(center - 1.6 * face.width))
        right = min(light.shape[1], round(center + 1.6 * face.width))
        top = max(0, round(face.y + 1.65 * face.height))
        bottom = min(light.shape[0], round(face.y + 5.5 * face.height))
        if right <= left or bottom <= top:
            continue
        crop = np.s_[top:bottom, left:right]
        labels, areas = _components(neutral[crop] & (light[crop] >= 78))
        seed_left = max(0, round(center - face.width * 0.72) - left)
        seed_right = min(right - left, round(center + face.width * 0.72) - left)
        seed_bottom = min(bottom - top, round(1.9 * face.height))
        if seed_right <= seed_left or seed_bottom <= 0:
            continue
        anchor_counts = np.bincount(labels[:seed_bottom, seed_left:seed_right].ravel(), minlength=len(areas) + 1)[1:]
        garment_ids = np.flatnonzero((areas >= face.width * face.height * 0.40)
                                     & (anchor_counts >= face.width * face.height * 0.16)) + 1
        inside = np.isin(labels, garment_ids).astype(np.uint8)
        distance = cv2.distanceTransform(np.pad(inside, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        region = _ramp(3, max(8, face.width * 0.12), distance)
        np.maximum(fabric[crop], region, out=fabric[crop])
    return fabric


def _face_highlights(lab: np.ndarray, faces: list[Face]) -> np.ndarray:
    light, red, yellow = cv2.split(lab)
    highlights = np.zeros_like(light)
    for face in faces:
        left = max(0, round(face.x + face.width * 0.17))
        right = min(light.shape[1], round(face.x + face.width * 0.83))
        top = max(0, round(face.y + face.height * 0.04))
        bottom = min(light.shape[0], round(face.y + face.height * 0.36))
        if right <= left or bottom <= top:
            continue
        crop = np.s_[top:bottom, left:right]
        skin = (red[crop] > 5) & (yellow[crop] > 7) & (light[crop] > 48)
        if skin.mean() < 0.6:
            continue
        light_values = light[crop][skin]
        median, upper = np.percentile(light_values, [50, 95])
        if upper < 77 or upper - median < 5:
            continue
        rows = np.linspace(-1, 1, bottom - top, dtype=np.float32)[:, None]
        cols = np.linspace(-1, 1, right - left, dtype=np.float32)[None, :]
        feather = np.clip(1 - rows**2 - cols**2, 0, 1)
        skin_weight = _ramp(3, 9, red[crop]) * _ramp(5, 12, yellow[crop])
        weight = feather * skin_weight * _ramp(max(72, median + 3), upper + 2, light[crop])
        np.maximum(highlights[crop], weight, out=highlights[crop])
    return highlights


def finish_garden_lawn(image: Image.Image, faces: list[Face]) -> FinishResult:
    """Render a style baseline and a conservative local candidate from the same source."""
    image = image.convert('RGB')
    source = np.asarray(image, dtype=np.float32) / 255
    portra = np.asarray(grade_image(image, 'portra_pushed'), dtype=np.float32) / 255
    ektar = np.asarray(grade_image(image, 'ektar'), dtype=np.float32) / 255
    graded_pixels = source + 0.34 * (portra - source) + 0.20 * (ektar - source)
    graded = Image.fromarray(np.rint(graded_pixels * 255).astype(np.uint8))
    source_lab = cv2.cvtColor(source, cv2.COLOR_RGB2LAB)
    hsv = cv2.cvtColor(source, cv2.COLOR_RGB2HSV)
    usable_faces = [face for face in faces if min(face.width, face.height) >= max(96, max(image.size) * 0.065)]
    if len(usable_faces) != 2:
        usable_faces = []

    vegetation = _vegetation(hsv)
    fabric = _bright_fabric(source_lab, usable_faces)
    face_highlights = _face_highlights(source_lab, usable_faces)
    light, red, yellow = cv2.split(cv2.cvtColor(graded_pixels, cv2.COLOR_RGB2LAB))

    foliage_strength = _ramp(18, 35, light) * (1 - 0.65 * _ramp(45, 69, light))
    foliage_shift = vegetation * foliage_strength
    fabric_highlights = fabric * _ramp(88, 99, source_lab[:, :, 0])
    fabric_applied = np.count_nonzero(fabric_highlights > 0.3) >= max(100, light.size * 0.00075)
    if not fabric_applied:
        fabric_highlights.fill(0)
    light -= 6.0 * foliage_shift + 2.6 * fabric_highlights + 3.0 * face_highlights
    red *= 1 - 0.12 * foliage_shift
    yellow *= 1 - 0.12 * foliage_shift

    affected = (foliage_shift + fabric_highlights + face_highlights) > 0.001
    output = np.asarray(graded).copy()
    if affected.any():
        rgb = cv2.cvtColor(cv2.merge((light, red, yellow)), cv2.COLOR_LAB2RGB)
        output[affected] = np.clip(np.rint(rgb[affected] * 255), 0, 255).astype(np.uint8)
    face_status = 'applied' if face_highlights.any() else 'no_strong_highlights'
    fabric_status = 'applied' if fabric_applied else 'no_reliable_bright_fabric'
    if not usable_faces:
        face_status = fabric_status = 'no_clear_pair'
    actions = {
        'vegetation': 'applied' if foliage_shift.any() else 'no_reliable_vegetation',
        'fabric': fabric_status,
        'face_highlights': face_status,
    }
    return FinishResult(graded, Image.fromarray(output), foliage_shift, fabric_highlights, face_highlights, actions)
