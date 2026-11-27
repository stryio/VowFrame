"""Draw the light reference of the makeup and retouch edits (V7.277): app/assets/makeup_light_reference.png.

A matte grey ball under a large soft light on the camera axis, on a neutral light grey backdrop. Drawn, not generated:
an image model put the light above and to the left and made the ball too large, while here every number is set.
- backdrop L* 78, about the looks' backdrops (76.7-79.0 measured);
- the ball's brightness is a + (1 - a) cos(theta) of its centre's: L* 76 at the centre, about the looks' cheeks
  (75-76), falling off evenly to L* 67.6 near every edge, so the light is frontal and symmetric;
- where a head is in a look: a third of the width across, its top an eighth of the height down; 3:4 like the looks.

Run from backend/: .venv/bin/python scripts/build_makeup_light_reference.py
"""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

OUTPUT = Path(__file__).resolve().parents[1] / 'app' / 'assets' / 'makeup_light_reference.png'
WIDTH, HEIGHT, SUPERSAMPLE = 1536, 2048, 4
BACKDROP_L, CENTRE_L, AMBIENT = 78, 76, 0.35


def luminance(l_star: float) -> float:
    return ((l_star + 16) / 116) ** 3


def to_srgb8(linear: np.ndarray) -> np.ndarray:
    linear = np.clip(linear, 0, 1)
    srgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return srgb * 255 + 0.5


def draw() -> Image.Image:
    w, h = WIDTH * SUPERSAMPLE, HEIGHT * SUPERSAMPLE
    radius, cx, cy = w / 6, w / 2, h / 8 + w / 6
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / radius ** 2
    cos_theta = np.sqrt(np.clip(1 - d2, 0, 1))
    linear = np.where(d2 < 1, luminance(CENTRE_L) * (AMBIENT + (1 - AMBIENT) * cos_theta), luminance(BACKDROP_L))
    value = to_srgb8(cv2.resize(linear, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA))
    value = value + np.random.default_rng(7).normal(0, 0.8, value.shape)  # a little grain, as in a photograph
    gray = np.clip(value + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(np.stack([gray] * 3, axis=2))


if __name__ == '__main__':
    draw().save(OUTPUT)
    print(OUTPUT)
