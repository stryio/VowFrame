"""Visible-face probability for AI face fixes, using SegFormer-B5."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
from PIL import Image

MODEL_PATH = Path(__file__).resolve().parents[2] / 'data' / 'models' / 'face_parsing_segformer_b5_512.onnx'
INPUT_SIDE = 512
MEAN = np.array([0.485, 0.456, 0.406], np.float32).reshape(1, 3, 1, 1)
STD = np.array([0.229, 0.224, 0.225], np.float32).reshape(1, 3, 1, 1)
# The face is parsed on a square around it, this many face-box sides wide: about the framing of CelebAMask-HQ,
# a whole head with some neck.
CROP_SIDE = 2.4


class FaceParseError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


class FaceParser:
    """Face probability of every pixel around a face. Thread-safe; the model loads on first use."""

    def __init__(self, model_path: Path = MODEL_PATH):
        self._path = Path(model_path)
        self._lock = threading.Lock()
        self._session = None

    def _load(self):
        if self._session is not None:
            return self._session
        try:
            import onnxruntime
        except ImportError:
            raise FaceParseError('face_model_runtime_missing',
                                 '缺少人脸分割的运行库，请在 backend 目录运行 uv pip install --python .venv/bin/python -r requirements.txt 后重启') from None
        if not self._path.is_file():
            raise FaceParseError('face_model_missing',
                                 f'缺少 AI 修脸模型 {self._path}，请按后端 README 安装 SegFormer-B5 权重')
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(str(self._path), sess_options=options,
                                                     providers=['CPUExecutionProvider'])
        return self._session

    def face_skin(self, image: Image.Image, box: tuple[float, float, float, float]) -> np.ndarray:
        """Probability (0..1) that each pixel of the image is face (skin, brows, eyes, nose, mouth, lips); 0 outside
        the square parsed around box."""
        x, y, width, height = box
        side = CROP_SIDE * max(width, height)
        centre_x, centre_y = x + width / 2, y + height / 2
        left, top = max(0, round(centre_x - side / 2)), max(0, round(centre_y - side / 2))
        right, bottom = min(image.width, round(centre_x + side / 2)), min(image.height, round(centre_y + side / 2))
        crop = image.crop((left, top, right, bottom)).resize((INPUT_SIDE, INPUT_SIDE), Image.Resampling.BICUBIC)
        tensor = ((np.asarray(crop, np.float32) / 255.0).transpose(2, 0, 1)[None] - MEAN) / STD
        with self._lock:
            session = self._load()
            face = session.run(['face_probability'], {'image': tensor.astype(np.float32)})[0][0]
        resized = np.asarray(Image.fromarray(face).resize((right - left, bottom - top), Image.Resampling.BILINEAR))
        result = np.zeros((image.height, image.width), np.float32)
        result[top:bottom, left:right] = resized
        return result
