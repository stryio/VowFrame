"""Film-look colour grading of a finished picture (V7.146).

The user asked for a last step that grades colour and tone only, never the faces' shapes. A model edit redraws pixels
(a wash once took a bride from 0.798 to 0.561 likeness) and a statistics match to the reference photos looked like
nothing much (V7.146 notes), so the look comes from film-emulation lookup tables chosen by eye from the RawTherapee
Film Simulation Collection: every pixel's colour is looked up in a 33-point colour cube (trilinear), blended with the
original by the grade's strength. Only colours change; positions, faces and detail are the picture's.
"""
import io
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image

LUT_DIR = Path(__file__).resolve().parent / 'assets' / 'luts'
_ROWS_PER_CHUNK = 256  # a 4K picture graded in strips keeps memory to tens of megabytes


class Grade(NamedTuple):
    id: str
    name: str
    file: str
    strength: float
    note: str
    highlight_warmth_reduction: float = 0.0


# Ektar and Portra 400 Pushed are no longer user-selectable (2026-11-25, user removed them from the menu); the 森系草坪
# finish (garden_lawn_finish.py) still blends them in internally, so they live apart from GRADES and are never listed.
FINISH_GRADES = (
    Grade('ektar', 'Ektar (internal)', 'ektar_100.npy', 1.0, 'internal finishing component'),
    Grade('portra_pushed', 'Portra 400 Pushed (internal)', 'portra400_pushed.npy', 1.0, 'internal finishing component'),
)
GRADES = (
    # V7.163 (user: 法式复古 调色 用 Kodak Portra 400 / 160 / Gold 200 试下 … 2_Portra_160_70%_+_压暗 就用这个吧): on the two
    # 法式复古 shots, RawTherapee 'Kodak Portra 160 1 -' turned the orange walls toward the references' warm yellow (hue 72
    # -> 79, references 78) but brightened them; the shots were already brighter than the references (midtones 64-67
    # vs 52). Baked into one table: Portra 160 at 70%, then the midtones darkened (each channel ** 1.35), which keeps the
    # whitest whites and the blacks.
    Grade('french_soft', '法式复古轻调', 'french_portra160.npy', 0.20, '淡淡胶片感，略收白纱的黄调，保留窗光和自然肤色',
          highlight_warmth_reduction=0.22),
    # V7.166 (user pasted a street recipe: Portra 400 at 30-50%, highlights -25, shadows +10, sat -10, yellow -15,
    # green -20, slightly warm, lifted blacks, grain; … Portra 400 40% + 参数（阴影加深）): on the 8 latest 街拍 shots the
    # references have far deeper shadows (28% vs 16%), so the shadows are pressed down instead of lifted and the blacks
    # stay; contrast +12. Portra 400 2 at 40%, then highlights -25, shadows deeper, contrast +12, saturation -10 (yellow
    # -15, green -20 more), R x1.02 B x0.975, baked into one table. No grain (a table cannot hold noise).
    Grade('city_reference', '街拍参考色', 'city_reference.npy', 0.75, '白纱去黄，收敛砖墙与绿植的颜色，保留自然肤色和阴影层次'),
    Grade('city_soft', '街拍 Portra 轻调', 'city_portra400.npy', 0.4, '统一街拍色感，轻微压住高光和黄绿，不做浓重暖调'),
    # V7.172 (user pasted a 喜嫁 recipe: Kodak 2383 at 25-40%, contrast +10, highlights -25, shadows +10, warm, red sat
    # -5..-12, orange lightness +5..+10, yellow sat -10, blacks deeper … 那就喜嫁丝绒吧): on the 7 latest 喜嫁 pictures
    # the reds were already brighter and more saturated than the references (chroma 59 vs 49) and every grade pushed
    # them further. RawTherapee 'Kodak Kodachrome 64' at 30% (no 2383 for rendered pictures), then highlights -25,
    # contrast +10, reds -18% saturation and -6% value, +2 degrees toward orange, orange +7% value, yellow -10%
    # saturation, R x1.015 B x0.98, blacks 2% deeper; no shadow lift, no grain. Baked into one table.
    # Same day (user: 不行，人脸偏黄了): the red steps took the pink out of cheeks and lips too (the same hue), so they
    # now touch only saturated reds (HSV saturation ramping from 0.5 to 0.75: walls, 囍, ties, red gowns), and the warm
    # step no longer lowers blue (R x1.01 only).
    Grade('xijia_velvet', '喜嫁丝绒', 'xijia_velvet.npy', 1.0, '红色更沉、像丝绒，不刺眼，暗部扎实，适合喜嫁'),
    # V7.173 (user: 喜嫁调色 改成Portra 160 NC 30% + 参数): RawTherapee 'Kodak Portra 160 NC 2' at 30%, then the user's
    # recipe: highlights -25, shadows +10, contrast +10, reds -8% saturation, orange +7% value, yellow -10% saturation,
    # blacks 2% deeper. As tested the faces turned yellow (skin b 15.1 -> 17.6), the fault the user rejected in
    # 喜嫁丝绒, so the red step has the same skin guard (saturated reds only) and the warm step is R x1.01 only.
    # Next day (user: 喜嫁的还是人脸不够白 … 做1): the faces were brighter than the references but redder (a* 19.7 vs
    # 14.7, from the looks), and this grade made them redder still (22.9). Light soft red-orange (HSV hue 18 +-22,
    # saturation 0.08-0.55, value above 0.45: faces, cheeks, blush) now loses 40% saturation: 16.7, clean, not grey;
    # 55% reached 14.7 but looked pale. Lips and red sets are too saturated to be touched.
    Grade('xijia_portra', '喜嫁 Portra 160', 'xijia_portra160.npy', 1.0, '红色鲜明不刺眼、肤色红润，适合喜嫁'),
    # V7.267 (2026-11-25, user: 森系胶片 … 我需要优化到这种程度 … 继续): the shots' greens stay at saturation 0.30 whatever
    # the style art gives (data/style-review/forest-art-test-v7264); 参考照/森系 cypress lawns are 0.37. Built by
    # scripts/build_forest_green_lut.py: greens (Lab hue 95-190) x2.2 chroma, mid greens +8 L*, the near-black wall,
    # skin, whites and neutrals untouched. On the 12 shots of 11-25: green saturation 0.245 -> 0.377, skin a/b unchanged.
    Grade('forest_green', '森系鲜绿', 'forest_green.npy', 1.0, '只把草和树叶的绿调鲜，树墙保持墨黑，肤色和白纱不变，适合森系胶片'),
    # V7.270 (2026-11-25, user: 调色，默认都是喜嫁啊): the same table with a gentler gain (x1.45 chroma, no lift) for 森系草坪.
    Grade('lawn_green', '森系草坪鲜绿', 'lawn_green.npy', 1.0, '只把草的绿调鲜一点、不提亮，树、肤色和白纱不变，适合森系草坪'),
    # V7.276 (user: 做一个"韩系清透"调色): 参考照/韩系清新 lit area 74% vs the shots' 61%, brightest 5% L* 93 vs 90, whites
    # not yellow. Built by scripts/build_korean_clear_lut.py: light-to-bright tones lifted, near-white faintly warm,
    # skin, saturated colours, black and pure white untouched.
    Grade('korean_clear', '韩系清透', 'korean_clear.npy', 1.0, '把背景和白纱提亮、更通透，白保持微暖，肤色不变，适合韩系清新'),
)
GRADE_BY_ID = {grade.id: grade for grade in GRADES + FINISH_GRADES}
DEFAULT_GRADE = 'xijia_velvet'
DEFAULT_GRADE_BY_STYLE = {'city_story': 'city_soft', 'french_couture': 'french_soft', 'forest_film': 'forest_green',
                         'garden_lawn': 'lawn_green', 'korean_fresh': 'korean_clear'}


def _cube(grade: Grade) -> np.ndarray:
    return np.load(LUT_DIR / grade.file)  # [b, g, r, rgb], float32 0..1


def _lookup(cube: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    n = cube.shape[0]
    x = rgb * (n - 1)
    i0 = np.floor(x).astype(np.int32)
    i1 = np.minimum(i0 + 1, n - 1)
    f = x - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    r1, g1, b1 = i1[..., 0], i1[..., 1], i1[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    low = (cube[b0, g0, r0] * (1 - fr) + cube[b0, g0, r1] * fr) * (1 - fg) + (cube[b0, g1, r0] * (1 - fr) + cube[b0, g1, r1] * fr) * fg
    high = (cube[b1, g0, r0] * (1 - fr) + cube[b1, g0, r1] * fr) * (1 - fg) + (cube[b1, g1, r0] * (1 - fr) + cube[b1, g1, r1] * fr) * fg
    return low * (1 - fb) + high * fb


def _reduce_highlight_warmth(rgb: np.ndarray, strength: float) -> np.ndarray:
    """Move bright, lightly tinted yellow pixels toward gray at the same luma."""
    red, green, blue = np.moveaxis(rgb, -1, 0)
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    channel_spread = rgb.max(axis=-1) - rgb.min(axis=-1)
    highlights = np.clip((luma - 0.76) / 0.16, 0, 1)
    near_neutral = np.clip((0.15 - channel_spread) / 0.10, 0, 1)
    yellow = np.clip((np.minimum(red, green) - blue) / 0.04, 0, 1)
    weight = strength * highlights * near_neutral * yellow
    return rgb + weight[..., None] * (luma[..., None] - rgb)


def grade_image(image: Image.Image, grade_id: str) -> Image.Image:
    grade = GRADE_BY_ID[grade_id]
    cube = _cube(grade)
    source = np.asarray(image.convert('RGB'))
    out = np.empty_like(source)
    for top in range(0, source.shape[0], _ROWS_PER_CHUNK):
        strip = source[top:top + _ROWS_PER_CHUNK].astype(np.float32) / 255
        graded = strip + grade.strength * (_lookup(cube, strip) - strip)
        if grade.highlight_warmth_reduction:
            graded = _reduce_highlight_warmth(graded, grade.highlight_warmth_reduction)
        out[top:top + _ROWS_PER_CHUNK] = (np.clip(graded, 0, 1) * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(out, 'RGB')


def grade_file(source_path, grade_id: str) -> bytes:
    """The graded picture as PNG bytes (lossless, like the generated pictures)."""
    with Image.open(source_path) as source:
        graded = grade_image(source, grade_id)
    output = io.BytesIO()
    graded.save(output, 'PNG')
    return output.getvalue()
