"""Local processing for V7.208 scene references."""

import hashlib
import io
import logging
import math
import os
from pathlib import Path
import tempfile
from threading import Lock

import cv2
import httpx
import numpy as np
from PIL import Image, ImageOps

from .photo_prep import detect_photo_faces

logger = logging.getLogger(__name__)
MODEL_URL = 'https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx'
MODEL_SHA256 = '427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7'
MODEL_SIZE = 20_219_662
MODEL_SIDE = 416
SCORE_THRESHOLD = 0.3
NMS_THRESHOLD = 0.45
MAX_REFERENCE_SIDE = 2048
PixelBox = tuple[float, float, float, float]


def _yolox_anchors() -> np.ndarray:
    anchors = []
    for stride in (8, 16, 32):
        axis = np.arange(MODEL_SIDE // stride, dtype=np.float32)
        x, y = np.meshgrid(axis, axis)
        anchors.append(np.stack((x, y, np.full_like(x, stride)), axis=-1).reshape(-1, 3))
    return np.concatenate(anchors)


ANCHORS = _yolox_anchors()


class ReferenceBlurError(Exception):
    pass


def atomic_write(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.library-', suffix='.tmp', delete=False) as output:
        try:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
            output.close()
            os.replace(output.name, path)
        finally:
            Path(output.name).unlink(missing_ok=True)


def _verified_model(path: Path):
    if path.is_file() and path.stat().st_size == MODEL_SIZE:
        with path.open('rb') as source:
            if hashlib.file_digest(source, 'sha256').hexdigest() == MODEL_SHA256:
                return
    # This request downloads the public weights only. No photo or metadata is sent.
    path.parent.mkdir(parents=True, exist_ok=True)
    timeout = httpx.Timeout(20, read=600)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.part', delete=False) as output:
        try:
            checksum = hashlib.sha256()
            size = 0
            with httpx.Client(timeout=timeout, follow_redirects=True) as client, client.stream('GET', MODEL_URL) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MODEL_SIZE:
                        raise ValueError('Person detection model has an unexpected size')
                    checksum.update(chunk)
                    output.write(chunk)
            if size != MODEL_SIZE or checksum.hexdigest() != MODEL_SHA256:
                raise ValueError('Person detection model checksum did not match')
            output.flush()
            os.fsync(output.fileno())
            output.close()
            os.replace(output.name, path)
        finally:
            Path(output.name).unlink(missing_ok=True)


class PersonDetector:
    """Find COCO person boxes locally with YOLOX-tiny on CPU."""

    def __init__(self, models_dir: Path):
        self.path = models_dir / 'yolox_tiny.onnx'
        self._lock = Lock()
        self._session = None

    def _load(self):
        with self._lock:
            if self._session is None:
                import onnxruntime

                _verified_model(self.path)
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = 1
                self._session = onnxruntime.InferenceSession(str(self.path), sess_options=options,
                                                             providers=['CPUExecutionProvider'])
            return self._session

    def detect(self, image: Image.Image) -> list[PixelBox]:
        ratio = min(MODEL_SIDE / image.height, MODEL_SIDE / image.width)
        width = max(1, int(image.width * ratio))
        height = max(1, int(image.height * ratio))
        bgr = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        padded = np.full((MODEL_SIDE, MODEL_SIDE, 3), 114, dtype=np.uint8)
        padded[:height, :width] = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_LINEAR)
        tensor = np.ascontiguousarray(padded.transpose(2, 0, 1)[None], dtype=np.float32)
        prediction, = self._load().run(['output'], {'images': tensor})
        rows = prediction[0]
        scores = rows[:, 4] * rows[:, 5]
        keep = scores > SCORE_THRESHOLD
        if not keep.any():
            return []
        rows, scores, anchors = rows[keep], scores[keep], ANCHORS[keep]
        strides = anchors[:, 2:]
        centers = (rows[:, :2] + anchors[:, :2]) * strides
        sizes = np.exp(rows[:, 2:4]) * strides
        boxes = np.concatenate((centers - sizes / 2, sizes), axis=1)
        indices = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), SCORE_THRESHOLD, NMS_THRESHOLD)
        selected = boxes[np.asarray(indices, dtype=int).reshape(-1)] / ratio
        return [(left, top, left + width, top + height) for left, top, width, height in selected.tolist()]


def _pixelate(image: Image.Image, box: PixelBox, margin: float = 0):
    left, top, right, bottom = box
    pad_x = (right - left) * margin
    pad_y = (bottom - top) * margin
    bounds = (max(0, math.floor(left - pad_x)), max(0, math.floor(top - pad_y)),
              min(image.width, math.ceil(right + pad_x)), min(image.height, math.ceil(bottom + pad_y)))
    x0, y0, x1, y1 = bounds
    if x0 >= x1 or y0 >= y1:
        return
    crop = image.crop(bounds)
    block = max(2, round(min(crop.size) / 8))
    small = crop.resize((max(1, round(crop.width / block)), max(1, round(crop.height / block))), Image.Resampling.BOX)
    image.paste(small.resize(crop.size, Image.Resampling.NEAREST), bounds)


def open_reference(source) -> Image.Image:
    with Image.open(source) as opened:
        if opened.format not in ('JPEG', 'PNG', 'WEBP'):
            raise ValueError('Unsupported reference format')
        picture = ImageOps.exif_transpose(opened).convert('RGB')
    picture.thumbnail((MAX_REFERENCE_SIDE, MAX_REFERENCE_SIDE), Image.Resampling.LANCZOS)
    return picture


def encode_jpeg(picture: Image.Image) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, 'JPEG', quality=95)
    return buffer.getvalue()


def clean_reference(picture: Image.Image, mode: str, boxes: list[list[float]], detector: PersonDetector) -> bytes:
    if mode == 'studio':
        return encode_jpeg(picture)

    try:
        people = detector.detect(picture)
        faces = detect_photo_faces(picture)
    except Exception as exc:
        logger.warning('Library reference detection failed (%s)', type(exc).__name__, exc_info=True)
        raise ReferenceBlurError('无法运行本地人物检测，请检查人物检测模型及下载网络后重试') from exc

    cleaned = picture.copy()
    for face in faces:
        _pixelate(cleaned, (face.x, face.y, face.x + face.width, face.y + face.height), 0.5)
    for box in people:
        _pixelate(cleaned, box, 0.08)
    for x0, y0, x1, y1 in boxes:
        _pixelate(cleaned, (x0 * picture.width, y0 * picture.height, x1 * picture.width, y1 * picture.height))
    return encode_jpeg(cleaned)
