"""Check an uploaded person photo and crop it to head and shoulders before it becomes a reference.

The image model shrinks every reference to about 1024 px before reading it. In a phone photo of a whole person the
face is a few percent of the frame and ends up some 100 px wide, too small for the model to keep the likeness.
Cropping to head and shoulders spends those pixels on the face and drops other people, clothes and background.
Blur and closed eyes hide identity details. Wide smiles and close selfies can carry unwanted expressions and
proportions into later edits. Leveling modest head tilt puts the reference on the same axis as the intended shot.
No AI upscaling or face restoration: those invent detail and would change the face being copied.
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from functools import lru_cache
from math import atan2, ceil, degrees, hypot
from pathlib import Path
from typing import Callable, Literal, Protocol

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageOps

MODEL_PATH = Path(__file__).parent / 'assets' / 'face_detection_yunet_2023mar.onnx'
LANDMARK_MODEL_PATH = Path(__file__).resolve().parents[2] / 'data' / 'models' / '2dfan4.onnx'
LANDMARK_INPUT_SIDE = 256
LANDMARK_FACE_SIDE = 195  # FaceFusion scales the longer side of the face box to this many pixels
LANDMARK_GRID_SIDE = 64
SHARPNESS_WIDTH = 256  # compare faces at the same scale before taking the Laplacian
MIN_SHARPNESS = 25.0  # the softest usable upload measured 31.7 at this scale
MIN_EYE_ASPECT_RATIO = 0.20  # the narrowest naturally open eyes measured 0.218
MAX_MOUTH_RATIO = 0.17  # separates broad smiles and visibly open mouths in the upload sample
ROLL_MIN, ROLL_MAX = 3, 30  # leave tiny tilts alone and large ones to the makeup step
SELFIE_FOCAL_LENGTH, SELFIE_FACE_SHARE = 28, 0.35  # 35 mm equivalent and fraction of image width
DETECT_LONG_SIDE = 1280  # faces are found on a reduced copy; boxes are scaled back to the photo
REFERENCE_DETECT_LONG_SIDE = 960  # YuNet can miss a face that occupies much of the prepared crop at 1280 px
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
EYES_CLOSED = '照片里眼睛闭着或眯得太厉害，请换一张眼睛自然睁开、看向镜头的照片'
PAIR_EYES_CLOSED = '合照里有人眼睛闭着或眯得太厉害，请换一张两人眼睛自然睁开、看向镜头的合照，或分别上传单人照'
MOUTH_OPEN = '照片里嘴张得比较大（大笑或说话），造型照会照着这个表情做，之后不想笑的镜头可能不像本人；建议换一张闭嘴或微笑的照片'
SELFIE = '这张像是手机自拍，近距离拍会让鼻子显大、脸显窄，造型照会照着这个比例做；建议请别人站在一两米外，用后置镜头平视拍一张'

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


class LandmarkModelUnavailable(RuntimeError):
    pass


class FaceLandmarker:
    """Measure 68 facial landmarks on the CPU. Load one session on first use."""

    def __init__(self, model_path: Path = LANDMARK_MODEL_PATH):
        self._path = model_path
        self._lock = threading.Lock()
        self._session = None

    def _load(self):
        if self._session is None:
            if not self._path.is_file():
                raise LandmarkModelUnavailable(f'缺少上传照片校验模型 {self._path}，请按后端 README 安装 2DFAN4 权重')
            try:
                import onnxruntime
            except ImportError:
                raise LandmarkModelUnavailable('缺少人脸关键点运行库，请按后端 README 安装 requirements.txt 后重启') from None
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 1
            self._session = onnxruntime.InferenceSession(str(self._path), sess_options=options,
                                                         providers=['CPUExecutionProvider'])
        return self._session

    def landmarks(self, image: Image.Image, face: Face) -> np.ndarray:
        # Match FaceFusion's upright 2DFAN4 input: centered BGR crop, optional dark-image contrast, CHW in [0, 1].
        scale = LANDMARK_FACE_SIDE / max(face.width, face.height, 1)
        centre = np.array([face.x + face.width / 2, face.y + face.height / 2])
        tx, ty = LANDMARK_INPUT_SIDE / 2 - centre * scale
        matrix = np.array([[scale, 0, tx], [0, scale, ty]])
        crop = cv2.warpAffine(np.asarray(image), matrix, (LANDMARK_INPUT_SIDE, LANDMARK_INPUT_SIDE))
        crop = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
        lab = cv2.cvtColor(crop, cv2.COLOR_RGB2Lab)
        if lab[:, :, 0].mean() < 30:
            lab[:, :, 0] = cv2.createCLAHE(clipLimit=2).apply(lab[:, :, 0])
        crop = cv2.cvtColor(lab, cv2.COLOR_Lab2RGB)
        tensor = crop.transpose(2, 0, 1)[None].astype(np.float32) / 255
        with self._lock:
            points = self._load().run(['landmarks'], {'input': tensor})[0][0, :, :2]
        points = points * (LANDMARK_INPUT_SIDE / LANDMARK_GRID_SIDE)
        return cv2.transform(points[None], cv2.invertAffineTransform(matrix))[0]


def _face_corners(face: Face) -> np.ndarray:
    return np.array([[face.x, face.y], [face.x + face.width, face.y],
                     [face.x, face.y + face.height], [face.x + face.width, face.y + face.height]])


def _face_sharpness(image: Image.Image, face: Face) -> float:
    left, top, right, bottom = map(round, (max(0, face.x), max(0, face.y),
                                           min(image.width, face.x + face.width), min(image.height, face.y + face.height)))
    if right <= left or bottom <= top:
        return 0.0
    crop = image.crop((left, top, right, bottom)).convert('L')
    height = max(1, round(SHARPNESS_WIDTH * crop.height / crop.width))
    normalized = crop.resize((SHARPNESS_WIDTH, height), Image.Resampling.LANCZOS)
    return float(cv2.Laplacian(np.asarray(normalized), cv2.CV_64F).var())


def _opening_ratio(points: np.ndarray, pairs: tuple[tuple[int, int], ...], corners: tuple[int, int]) -> float:
    width = np.linalg.norm(points[corners[0]] - points[corners[1]])
    if width == 0:
        return 0.0
    return float(sum(np.linalg.norm(points[top] - points[bottom]) for top, bottom in pairs) / (len(pairs) * width))


def _eye_aspect_ratio(points: np.ndarray) -> float:
    left = _opening_ratio(points, ((37, 41), (38, 40)), (36, 39))
    right = _opening_ratio(points, ((43, 47), (44, 46)), (42, 45))
    return (left + right) / 2


def _mouth_ratio(points: np.ndarray) -> float:
    return _opening_ratio(points, ((61, 67), (62, 66), (63, 65)), (48, 54))


def _head_roll(face: Face) -> float:
    if not face.eyes_and_nose:
        return 0.0
    first, second = sorted((face.eyes_and_nose[:2], face.eyes_and_nose[2:4]))
    return degrees(atan2(second[1] - first[1], second[0] - first[0]))


def _selfie_exif(content: bytes) -> tuple[bool, bool]:
    """Read the original camera metadata before any crop or JPEG re-encode."""
    with Image.open(io.BytesIO(content)) as source:
        exif = source.getexif()
        camera = exif.get_ifd(ExifTags.IFD.Exif)
        lens = camera.get(ExifTags.Base.LensModel, exif.get(ExifTags.Base.LensModel))
        focal = camera.get(ExifTags.Base.FocalLengthIn35mmFilm, exif.get(ExifTags.Base.FocalLengthIn35mmFilm))
    front = isinstance(lens, str) and 'front' in lens.casefold()
    wide = isinstance(focal, (int, float)) and 0 < focal < SELFIE_FOCAL_LENGTH
    return front, wide


def _is_selfie(metadata: tuple[bool, bool], face: Face, image_width: int) -> bool:
    front, wide = metadata
    return front or (wide and face.width > SELFIE_FACE_SHARE * image_width)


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


@dataclass(frozen=True)
class PreparedPhoto:
    content: bytes
    warnings: tuple[str, ...] = ()


class PhotoPreparer(Protocol):
    def prepare(self, content: bytes, *, require_front: bool = False) -> PreparedPhoto: ...

    def prepare_pair(self, content: bytes) -> tuple[PreparedPhoto, PreparedPhoto]: ...

    def front_pose(self, content: bytes) -> FrontPose: ...


class PassthroughPhotoPreparer:
    """Keeps the upload as it is (tests and tools that have no real faces); a couple photo becomes both people."""

    def prepare(self, content: bytes, *, require_front: bool = False) -> PreparedPhoto:
        return PreparedPhoto(content)

    def prepare_pair(self, content: bytes) -> tuple[PreparedPhoto, PreparedPhoto]:
        return PreparedPhoto(content), PreparedPhoto(content)

    def front_pose(self, content: bytes) -> FrontPose:
        return 'front'


@lru_cache(maxsize=1)
def _yunet_detector() -> Callable[[Image.Image], list[Face]]:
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


def detect_photo_faces(image: Image.Image, detect: Callable[[Image.Image], list[Face]] | None = None, *,
                       long_side: int = DETECT_LONG_SIDE) -> list[Face]:
    detect = detect or _yunet_detector()
    scale = min(1.0, long_side / max(image.size))
    reduced = image.convert('RGB')
    if scale < 1.0:
        reduced = reduced.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.BILINEAR)
    return sorted((Face(face.x / scale, face.y / scale, face.width / scale, face.height / scale,
                        tuple(value / scale for value in face.eyes_and_nose))
                   for face in detect(reduced)), key=lambda face: face.width * face.height, reverse=True)


class FacePhotoPreparer:
    def __init__(self, detect: Callable[[Image.Image], list[Face]] | None = None, *,
                 landmarks: Callable[[Image.Image, Face], np.ndarray] | None = None):
        self._detect = detect or _yunet_detector()
        self._landmarks = landmarks if landmarks is not None else FaceLandmarker().landmarks

    def prepare(self, content: bytes, *, require_front: bool = False) -> PreparedPhoto:
        image, icc_profile = _open(content)
        face = self._main_face(image)
        if require_front and _front_pose(face) == 'unusable':
            raise PhotoRejected(FRONT_PHOTO_REQUIRED)
        if _face_sharpness(image, face) < MIN_SHARPNESS:
            raise PhotoRejected(FACE_TOO_SMALL)
        warnings = self._front_warnings(image, face, _selfie_exif(content), EYES_CLOSED) if require_front else ()
        return PreparedPhoto(_encode(_crop_reference(image, face), icc_profile), warnings)

    def front_pose(self, content: bytes) -> FrontPose:
        image, _ = _open(content)
        faces = self._faces(image)
        pose = _front_pose(faces[0]) if faces else 'unusable'
        if pose == 'unusable' and max(image.size) > REFERENCE_DETECT_LONG_SIDE:
            faces = detect_photo_faces(image, self._detect, long_side=REFERENCE_DETECT_LONG_SIDE)
            return _front_pose(faces[0]) if faces else 'unusable'
        return pose

    def prepare_pair(self, content: bytes) -> tuple[PreparedPhoto, PreparedPhoto]:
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
        if left.x + left.width > right.x:
            raise PhotoRejected(PAIR_OVERLAP)
        if any(_front_pose(face) == 'unusable' for face in pair):
            raise PhotoRejected(PAIR_FRONT_PHOTOS_REQUIRED)
        if any(_face_sharpness(image, face) < MIN_SHARPNESS for face in pair):
            raise PhotoRejected(PAIR_FACE_TOO_SMALL)
        metadata = _selfie_exif(content)
        left_warnings = self._front_warnings(image, left, metadata, PAIR_EYES_CLOSED)
        right_warnings = self._front_warnings(image, right, metadata, PAIR_EYES_CLOSED)
        return (PreparedPhoto(_encode(_crop_reference(image, left, right, other_is_right=True), icc_profile), left_warnings),
                PreparedPhoto(_encode(_crop_reference(image, right, left), icc_profile), right_warnings))

    def _front_warnings(self, image: Image.Image, face: Face, metadata: tuple[bool, bool],
                        eyes_closed: str) -> tuple[str, ...]:
        points = self._landmarks(image, face)
        if _eye_aspect_ratio(points) < MIN_EYE_ASPECT_RATIO:
            raise PhotoRejected(eyes_closed)
        warnings = []
        if _mouth_ratio(points) > MAX_MOUTH_RATIO:
            warnings.append(MOUTH_OPEN)
        if _is_selfie(metadata, face, image.width):
            warnings.append(SELFIE)
        return tuple(warnings)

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
    """Crop box (left, top, right, bottom), clipped to the image canvas."""
    width, height = size
    centre = face.x + face.width / 2
    left = max(0, round(centre - face.width * CROP_WIDTH / 2))
    right = min(width, round(centre + face.width * CROP_WIDTH / 2))
    top = max(0, round(face.y - face.height * CROP_ABOVE))
    bottom = min(height, round(face.y + face.height * (1 + CROP_BELOW)))
    return left, top, right, bottom


def _transform_face(face: Face, matrix: np.ndarray) -> Face:
    corners = cv2.transform(_face_corners(face)[None], matrix)[0]
    left, top = corners.min(axis=0)
    width, height = corners.max(axis=0) - (left, top)
    return Face(left, top, width, height)


def _fit_rotated_crop(box: tuple[int, int, int, int], face: Face, inverse: np.ndarray,
                      original_size: tuple[int, int]) -> tuple[int, int, int, int]:
    # Both rectangles are convex. Slide each crop corner toward the face rectangle by the same fraction
    # until all four inverse-mapped corners fit. If the face rectangle itself cannot fit, keep the crop.
    left, top, right, bottom = box
    crop = np.array([[left, top], [right - 1, top], [left, bottom - 1], [right - 1, bottom - 1]], dtype=float)
    inner = _face_corners(face)
    inner[[1, 3], 0] -= 1
    inner[[2, 3], 1] -= 1
    crop_source = cv2.transform(crop[None], inverse)[0]
    inner_source = cv2.transform(inner[None], inverse)[0]
    limit = np.array(original_size) - 1
    if np.any(inner_source < 0) or np.any(inner_source > limit):
        return box
    fraction = 1.0
    for outer, inside in zip(crop_source.flat, inner_source.flat):
        if outer < 0:
            fraction = min(fraction, inside / (inside - outer))
    for outer, inside, upper in zip(crop_source.flat, inner_source.flat, np.tile(limit, 4)):
        if outer > upper:
            fraction = min(fraction, (upper - inside) / (outer - inside))
    if fraction == 1:
        return box
    fitted = inner + fraction * (crop - inner)
    return ceil(fitted[0, 0]), ceil(fitted[0, 1]), int(fitted[3, 0]) + 1, int(fitted[3, 1]) + 1


def _crop_reference(image: Image.Image, face: Face, other: Face | None = None, *,
                    other_is_right: bool = False) -> Image.Image:
    roll = _head_roll(face)
    size = image.size
    matrix = None
    # Only when both eyes are visible: on a profile the far eye is a guess, so its eye line is not the head's tilt.
    if ROLL_MIN < abs(roll) <= ROLL_MAX and _front_pose(face) != 'unusable':
        matrix = cv2.getRotationMatrix2D((face.x + face.width / 2, face.y + face.height / 2), roll, 1)
        corners = cv2.transform(np.array([[[0., 0.], [image.width, 0.], [0., image.height], image.size]]), matrix)[0]
        origin = np.floor(corners.min(axis=0))
        size = tuple((np.ceil(corners.max(axis=0)) - origin).astype(int))
        matrix[:, 2] -= origin
        face = _transform_face(face, matrix)
        if other is not None:
            other = _transform_face(other, matrix)

    left, top, right, bottom = _head_and_shoulders(face, size)
    if other is not None:
        if other_is_right:
            right = min(right, round(other.x))
        else:
            left = max(left, round(other.x + other.width))
        if left > round(face.x) or right < round(face.x + face.width):
            raise PhotoRejected(PAIR_OVERLAP)
    box = left, top, right, bottom
    if matrix is not None:
        box = _fit_rotated_crop(box, face, cv2.invertAffineTransform(matrix), image.size)
        rotated = cv2.warpAffine(np.asarray(image), matrix, size, borderMode=cv2.BORDER_REPLICATE)
        image = Image.fromarray(rotated)
    return image.crop(box)


# V7.277: a dark upload is lifted before the makeup or retouch edit, not left to the model. That edit asks for a
# well-exposed face and also for brightening by a shade or two of the photo; on a backlit bride (face L* 45) the model
# did both, one on top of the other, and drew a pale face (L* 68-70 against 61-64 for the others) that was also the
# least like her. One tone curve for the whole picture changes no shape, and the stored upload stays as it is. The
# curve is k*x / (1 + (k - 1)*x) on linear light: shadows and mid-tones gain about k, white stays white. A plain gain
# blew out 38% of the backlit photo (backdrop and white T-shirt), a high-key hint to an edit already making her pale.
DARK_FACE_L = 55.0  # mean L* inside the face box; the bright uploads measured 68, the backlit one 45
TARGET_FACE_L = 60.0


def _relative_luminance(l_star: float) -> float:
    return ((l_star + 16) / 116) ** 3 if l_star > 8 else l_star / 903.3


def face_lightness(image: Image.Image, face: Face) -> float:
    """Mean CIE L* inside the face box."""
    left, top = max(0, round(face.x)), max(0, round(face.y))
    box = np.asarray(image.convert('RGB'))[top:round(face.y + face.height), left:round(face.x + face.width)]
    return float(cv2.cvtColor(box, cv2.COLOR_RGB2LAB)[:, :, 0].mean() * 100 / 255)


def lift_dark_face(image: Image.Image, face: Face) -> Image.Image | None:
    """The picture with its face lifted to about TARGET_FACE_L by one tone curve; None when it is not dark."""
    lightness = face_lightness(image, face)
    if lightness >= DARK_FACE_L:
        return None
    now, target = _relative_luminance(lightness), _relative_luminance(TARGET_FACE_L)
    k = target * (1 - now) / (now * (1 - target))  # the curve takes the face's luminance to the target's
    srgb = np.asarray(image.convert('RGB'), dtype=np.float32) / 255
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    linear = k * linear / (1 + (k - 1) * linear)
    lifted = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return Image.fromarray((lifted * 255 + 0.5).astype(np.uint8))


def exposure_corrected(content: bytes, detect: Callable[[Image.Image], list[Face]] | None = None) -> bytes | None:
    """The photo for a makeup or retouch edit (V7.277): lifted when its face is dark; None to send it as it is,
    also when no face is found."""
    image, icc_profile = _open(content)
    image = image.convert('RGB')
    faces = detect_photo_faces(image, detect) or detect_photo_faces(image, detect, long_side=REFERENCE_DETECT_LONG_SIDE)
    if not faces:
        return None
    lifted = lift_dark_face(image, faces[0])
    return None if lifted is None else _encode(lifted, icc_profile)
