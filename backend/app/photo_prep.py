"""Check an uploaded person photo and crop it to head and shoulders before it becomes a reference.

The image model shrinks every reference to about 1024 px before reading it. In a phone photo of a whole person the
face is a few percent of the frame and ends up some 100 px wide, too small for the model to keep the likeness.
Cropping to head and shoulders spends those pixels on the face and drops other people, clothes and background.
No AI upscaling or face restoration: those invent detail and would change the face being copied.
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from functools import lru_cache
from math import hypot
from pathlib import Path
from typing import Callable, Literal, Protocol

from PIL import Image, ImageOps

MODEL_PATH = Path(__file__).parent / 'assets' / 'face_detection_yunet_2023mar.onnx'
DETECT_LONG_SIDE = 1280  # faces are found on a reduced copy; boxes are scaled back to the photo
MIN_SCORE = 0.8
MIN_FACE_SIDE = 120  # shorter side of the face box, in photo pixels
OTHER_FACE_SHARE = 0.25  # another face this large (by area, relative to the main one) means another person
OUTPUT_LONG_SIDE = 2048
# Head and shoulders around the face box, in face widths/heights: hair and hairline above, shoulders below.
CROP_WIDTH, CROP_ABOVE, CROP_BELOW = 3.0, 0.7, 1.3

NO_FACE = '没有检测到人脸，请换一张五官清晰、正脸或接近正脸的照片'
SEVERAL_PEOPLE = '照片里不止一个人，请换一张只有本人的照片，或先把其他人裁掉'
FACE_TOO_SMALL = '脸在照片里太小或照片太模糊，请换一张离得更近、更清晰的照片'
FRONT_PHOTO_REQUIRED = '这张照片的脸太侧或五官看不清，请上传一张两只眼睛都清楚可见的正面照'
PAIR_FRONT_PHOTOS_REQUIRED = '合照中有人脸太侧或五官看不清，请换一张两人都露出正脸的合照，或分别上传正面照'
# V7.126: a couple photo split into the two people.
PAIR_NOT_TWO = '合照里没有检测到两张清晰的人脸，请换一张两人都露出正脸的合照，或分别上传单人照'
PAIR_MORE_PEOPLE = '合照里不止两个人，请换一张只有你们两人的照片，或先把其他人裁掉'
PAIR_OVERLAP = '合照里两人的脸挨得太近或前后重叠，拆不开，请换一张两人并排的合照，或分别上传单人照'
PAIR_FACE_TOO_SMALL = '合照里有人的脸太小或照片太模糊，请换一张离得更近、更清晰的合照，或分别上传单人照'

FrontPose = Literal['front', 'adjust', 'unusable']
FRONT_NOSE_OFFSET = 0.16
MAX_NOSE_OFFSET = 0.45
MIN_EYE_SPAN = 0.28


@dataclass(frozen=True)
class Face:
    x: float
    y: float
    width: float
    height: float
    eyes_and_nose: tuple[float, ...] = ()


def _front_pose(face: Face) -> FrontPose:
    """Estimate sideways turn from the nose offset along the eye line, in units of eye spacing."""
    if not face.eyes_and_nose:
        return 'unusable'
    first_x, first_y, second_x, second_y, nose_x, nose_y = face.eyes_and_nose
    eye_line_x, eye_line_y = second_x - first_x, second_y - first_y
    eye_span = hypot(eye_line_x, eye_line_y)
    if eye_span < MIN_EYE_SPAN * face.width:
        return 'unusable'
    nose_from_center_x = nose_x - (first_x + second_x) / 2
    nose_from_center_y = nose_y - (first_y + second_y) / 2
    offset = abs(nose_from_center_x * eye_line_x + nose_from_center_y * eye_line_y) / eye_span**2
    if offset >= MAX_NOSE_OFFSET:
        return 'unusable'
    return 'adjust' if offset >= FRONT_NOSE_OFFSET else 'front'


class PhotoRejected(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class PhotoPreparer(Protocol):
    def prepare(self, content: bytes, *, require_front: bool = False) -> bytes: ...

    def prepare_pair(self, content: bytes) -> tuple[bytes, bytes]: ...

    def front_pose(self, content: bytes) -> FrontPose: ...


class PassthroughPhotoPreparer:
    """Keeps the upload as it is (tests and tools that have no real faces); a couple photo becomes both people."""

    def prepare(self, content: bytes, *, require_front: bool = False) -> bytes:
        return content

    def prepare_pair(self, content: bytes) -> tuple[bytes, bytes]:
        return content, content

    def front_pose(self, content: bytes) -> FrontPose:
        return 'front'


@lru_cache(maxsize=1)
def _yunet_detector() -> Callable[[Image.Image], list[Face]]:
    import cv2
    import numpy as np

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    detector = cv2.FaceDetectorYN.create(str(MODEL_PATH), '', (320, 320), MIN_SCORE, 0.3, 50)
    lock = threading.Lock()  # one detector object, uploads arrive on worker threads

    def detect(image: Image.Image) -> list[Face]:
        array = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        with lock:
            detector.setInputSize((array.shape[1], array.shape[0]))
            _, rows = detector.detect(array)
        return [Face(*map(float, row[:4]), eyes_and_nose=tuple(map(float, row[4:10])))
                for row in ([] if rows is None else rows)]

    return detect


def detect_photo_faces(image: Image.Image, detect: Callable[[Image.Image], list[Face]] | None = None) -> list[Face]:
    detect = detect or _yunet_detector()
    scale = min(1.0, DETECT_LONG_SIDE / max(image.size))
    reduced = image.convert('RGB')
    if scale < 1.0:
        reduced = reduced.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.BILINEAR)
    return sorted((Face(face.x / scale, face.y / scale, face.width / scale, face.height / scale,
                        tuple(value / scale for value in face.eyes_and_nose))
                   for face in detect(reduced)), key=lambda face: face.width * face.height, reverse=True)


class FacePhotoPreparer:
    def __init__(self, detect: Callable[[Image.Image], list[Face]] | None = None):
        self._detect = detect or _yunet_detector()

    def prepare(self, content: bytes, *, require_front: bool = False) -> bytes:
        image, icc_profile = _open(content)
        face = self._main_face(image)
        if require_front and _front_pose(face) == 'unusable':
            raise PhotoRejected(FRONT_PHOTO_REQUIRED)
        return _encode(image.crop(_head_and_shoulders(face, image.size)), icc_profile)

    def front_pose(self, content: bytes) -> FrontPose:
        image, _ = _open(content)
        faces = self._faces(image)
        return _front_pose(faces[0]) if faces else 'unusable'

    def prepare_pair(self, content: bytes) -> tuple[bytes, bytes]:
        """A couple photo (V7.126): the head and shoulders of the left person and of the right one, each crop stopping
        before the other's face so every picture shows one person, as an upload of one would."""
        image, icc_profile = _open(content)
        faces = self._faces(image)
        if len(faces) < 2:
            raise PhotoRejected(PAIR_NOT_TWO)
        pair = faces[:2]
        smaller = min(face.width * face.height for face in pair)
        if any(other.width * other.height >= OTHER_FACE_SHARE * smaller for other in faces[2:]):
            raise PhotoRejected(PAIR_MORE_PEOPLE)
        if any(min(face.width, face.height) < MIN_FACE_SIDE for face in pair):
            raise PhotoRejected(PAIR_FACE_TOO_SMALL)
        left, right = sorted(pair, key=lambda face: face.x + face.width / 2)
        result = []
        for face, other in ((left, right), (right, left)):
            box_left, top, box_right, bottom = _head_and_shoulders(face, image.size)
            if other is right:
                box_right = min(box_right, round(other.x))
            else:
                box_left = max(box_left, round(other.x + other.width))
            if box_left > face.x or box_right < face.x + face.width:
                raise PhotoRejected(PAIR_OVERLAP)  # one face in front of the other: no crop holds only one
            if _front_pose(face) == 'unusable':
                raise PhotoRejected(PAIR_FRONT_PHOTOS_REQUIRED)
            result.append(_encode(image.crop((box_left, top, box_right, bottom)), icc_profile))
        return result[0], result[1]

    def _faces(self, image: Image.Image) -> list[Face]:
        """Faces found in the photo, largest first."""
        return detect_photo_faces(image, self._detect)

    def _main_face(self, image: Image.Image) -> Face:
        faces = self._faces(image)
        if not faces:
            raise PhotoRejected(NO_FACE)
        main = faces[0]
        if any(other.width * other.height >= OTHER_FACE_SHARE * main.width * main.height for other in faces[1:]):
            raise PhotoRejected(SEVERAL_PEOPLE)
        if min(main.width, main.height) < MIN_FACE_SIDE:
            raise PhotoRejected(FACE_TOO_SMALL)
        return main


def _open(content: bytes) -> tuple[Image.Image, bytes | None]:
    with Image.open(io.BytesIO(content)) as source:
        image = ImageOps.exif_transpose(source)
        icc_profile = source.info.get('icc_profile')
        image.load()
    return image.convert('RGBA' if 'A' in image.getbands() else 'RGB'), icc_profile


def _encode(image: Image.Image, icc_profile: bytes | None) -> bytes:
    if max(image.size) > OUTPUT_LONG_SIDE:
        image.thumbnail((OUTPUT_LONG_SIDE, OUTPUT_LONG_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    if image.mode == 'RGBA':
        image.save(output, 'PNG', icc_profile=icc_profile)
    else:
        image.save(output, 'JPEG', quality=95, subsampling=0, icc_profile=icc_profile)
    return output.getvalue()


def _head_and_shoulders(face: Face, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Crop box (left, top, right, bottom), clipped to the photo; the photo is never padded."""
    width, height = size
    centre = face.x + face.width / 2
    left = max(0, round(centre - face.width * CROP_WIDTH / 2))
    right = min(width, round(centre + face.width * CROP_WIDTH / 2))
    top = max(0, round(face.y - face.height * CROP_ABOVE))
    bottom = min(height, round(face.y + face.height * (1 + CROP_BELOW)))
    return left, top, right, bottom
