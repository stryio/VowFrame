"""V7.276: the 韩系清透 grade. 参考照/韩系清新 are brighter and airier than the shots: the lit area (L* > 70) is 74% of the
picture against 61%, and the brightest 5% reaches L* 93 against 90, while the whites are not yellow (b* +0.3 vs +1.7).
So this grade only lifts the light-to-bright tones (backgrounds, white gown, walls) and gives the near-white a faint
warmth; skin, saturated colours and pure white/black stay."""
from pathlib import Path

import cv2
import numpy as np

LIFT = 8.0        # L* added at the strongest point (about L* 60-78)
WARMTH = 1.2      # b* added to near-neutral bright tones


def smooth_step(value: np.ndarray, low: float, high: float) -> np.ndarray:
    fraction = np.clip((value - low) / (high - low), 0, 1)
    return fraction * fraction * (3 - 2 * fraction)


def build_korean_clear_lut(lift: float = LIFT, warmth: float = WARMTH) -> np.ndarray:
    axis = np.linspace(0, 1, 33, dtype=np.float32)
    blue, green, red = np.meshgrid(axis, axis, axis, indexing='ij')
    rgb = np.stack((red, green, blue), axis=-1).reshape(-1, 33, 3)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    light, red_green, yellow_blue = np.moveaxis(lab, -1, 0)
    chroma = np.hypot(red_green, yellow_blue)
    hue = np.degrees(np.arctan2(yellow_blue, red_green)) % 360
    # Skin and warm faces: orange-red hue, even pale cheeks and highlights (low chroma). They keep their own value (the
    # shots' faces are already brighter than 参考照: L* 72.7 vs 66.7).
    skin = smooth_step(hue, 15, 30) * (1 - smooth_step(hue, 80, 100)) * smooth_step(chroma, 4, 9) * (1 - smooth_step(chroma, 40, 52))
    saturated = smooth_step(chroma, 30, 55)          # strong colours (red gowns, flowers) are not lifted
    shape = smooth_step(light, 38, 60) * (1 - smooth_step(light, 80, 98))  # mid-light to bright; black and pure white stay
    lift_weight = shape * (1 - skin) * (1 - saturated)
    neutral = 1 - smooth_step(chroma, 6, 14)
    warm_weight = neutral * smooth_step(light, 70, 85) * (1 - smooth_step(light, 97, 100))
    light = light + lift * lift_weight
    yellow_blue = yellow_blue + warmth * warm_weight
    out = cv2.cvtColor(np.stack((light, red_green, yellow_blue), axis=-1), cv2.COLOR_LAB2RGB)
    return np.clip(out, 0, 1).reshape(33, 33, 33, 3).astype(np.float32)


if __name__ == '__main__':
    folder = Path(__file__).resolve().parents[1] / 'app' / 'assets' / 'luts'
    np.save(folder / 'korean_clear.npy', build_korean_clear_lut(), allow_pickle=False)
    print('saved', folder / 'korean_clear.npy')
