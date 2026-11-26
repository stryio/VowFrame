"""V7.267: the 森系胶片 grade. The shots' grass is duller than 参考照/森系 (green saturation 0.30 vs 0.445) whatever the
style art gives (data/style-review/forest-art-test-v7264): the render caps it, so the colour is set here, colour only.
Greens gain chroma; mid-dark greens (the lawn) are lifted a little, the near-black cypress wall stays; skin, whites and
neutrals are left alone."""
from pathlib import Path

import cv2
import numpy as np

CHROMA_GAIN = 1.2    # greens' chroma x (1 + gain) at full weight
LAWN_LIFT = 8.0      # L* added to mid greens (the lawn), none to the near-black wall


def smooth_step(value: np.ndarray, low: float, high: float) -> np.ndarray:
    fraction = np.clip((value - low) / (high - low), 0, 1)
    return fraction * fraction * (3 - 2 * fraction)


def build_forest_green_lut(chroma_gain: float = CHROMA_GAIN, lawn_lift: float = LAWN_LIFT) -> np.ndarray:
    axis = np.linspace(0, 1, 33, dtype=np.float32)
    blue, green, red = np.meshgrid(axis, axis, axis, indexing='ij')
    rgb = np.stack((red, green, blue), axis=-1).reshape(-1, 33, 3)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    light, red_green, yellow_blue = np.moveaxis(lab, -1, 0)
    chroma = np.hypot(red_green, yellow_blue)
    hue = np.degrees(np.arctan2(yellow_blue, red_green)) % 360
    # Grass and leaves: hue 100-170 degrees in Lab (yellow-green to green), fading out at the edges.
    greenery = smooth_step(hue, 95, 115) * (1 - smooth_step(hue, 165, 190))
    coloured = smooth_step(chroma, 4, 12)            # neutrals (grey sky, white gown, black suit) stay
    not_highlight = 1 - smooth_step(light, 85, 97)   # white fabric stays
    weight = greenery * coloured * not_highlight
    lawn = smooth_step(light, 18, 32) * (1 - smooth_step(light, 60, 75))  # the wall (darker) and highlights not lifted
    scale = 1 + chroma_gain * weight
    red_green *= scale
    yellow_blue *= scale
    light += lawn_lift * weight * lawn
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    return np.clip(out, 0, 1).reshape(33, 33, 33, 3).astype(np.float32)


if __name__ == '__main__':
    folder = Path(__file__).resolve().parents[1] / 'app' / 'assets' / 'luts'
    np.save(folder / 'forest_green.npy', build_forest_green_lut(), allow_pickle=False)
    # V7.270: 森系草坪's grass is already 0.50 saturated (the 森系胶片 cypress lawn 0.25), so a gentler gain and no lift:
    # green saturation 0.50 -> about 0.72 on the 8 shots of 11-25 (参考照 0.62-0.83, mean 0.75), brightness -1.5.
    np.save(folder / 'lawn_green.npy', build_forest_green_lut(0.45, 0.0), allow_pickle=False)
    print('saved', folder)
