from pathlib import Path

import cv2
import numpy as np


def smooth_step(value: np.ndarray, low: float, high: float) -> np.ndarray:
    fraction = np.clip((value - low) / (high - low), 0, 1)
    return fraction * fraction * (3 - 2 * fraction)


def build_city_reference_lut() -> np.ndarray:
    axis = np.linspace(0, 1, 33, dtype=np.float32)
    blue, green, red = np.meshgrid(axis, axis, axis, indexing='ij')
    rgb = np.stack((red, green, blue), axis=-1).reshape(-1, 33, 3)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    light, red_green, yellow_blue = np.moveaxis(lab, -1, 0)
    chroma = np.hypot(red_green, yellow_blue)
    shadow = np.interp(light, [0, 10, 24, 43, 58, 75, 92, 100], [0, -2, -5, -6, -3, -0.4, -1, 0])
    skin_like = (smooth_step(light, 47, 72) * (1 - smooth_step(light, 84, 98))
                 * smooth_step(red_green, 1, 9) * (1 - smooth_step(red_green, 20, 36))
                 * smooth_step(yellow_blue, 4, 12) * (1 - smooth_step(yellow_blue, 25, 44)))
    warm_midtone = (smooth_step(yellow_blue, 7, 25) * smooth_step(chroma, 12, 33)
                    * (1 - smooth_step(light, 63, 85)) * (1 - 0.75 * skin_like))
    greenery = smooth_step(-red_green, 1, 13) * smooth_step(yellow_blue, 4, 15)
    saturated = smooth_step(chroma, 30, 66)
    whites = smooth_step(light, 70, 93) * (1 - smooth_step(chroma, 10, 25))
    warm_highlight = (smooth_step(light, 64, 86) * smooth_step(yellow_blue, 2, 12)
                      * (1 - smooth_step(red_green, 9, 20)) * (1 - smooth_step(yellow_blue, 25, 40)))
    chroma_reduction = 0.12 * warm_midtone + 0.13 * greenery + 0.14 * saturated
    light += shadow * (1 - 0.88 * skin_like) - 1.4 * warm_midtone
    red_green *= 1 - (chroma_reduction + 0.08 * skin_like + 0.18 * whites)
    yellow_blue *= 1 - (chroma_reduction + 0.035 * skin_like + 0.30 * whites + 0.10 * warm_highlight)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB).reshape(33, 33, 33, 3)


if __name__ == '__main__':
    destination = Path(__file__).resolve().parents[1] / 'app' / 'assets' / 'luts' / 'city_reference.npy'
    np.save(destination, build_city_reference_lut(), allow_pickle=False)
