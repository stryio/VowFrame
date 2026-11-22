import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageOps

from backend.app.color_grade import grade_image


OUTPUT = Path(__file__).resolve().parent
SOURCE = Path('data/projects/79784c43415a4c608a75411f5bf0726d/images/e9145ee93a98402581cdfb1d92fc29bf.png')
RECIPES = {
    'v1': dict(ektar=0.85, cool=0.00, window=3.5, foliage=0.10, skin=0.38,
               forehead=2.1, under_eye=1.4, dress_warmth=0.16, dress_light=0.0, lace=0.33, suit=0.7),
    'v2': dict(ektar=0.50, cool=0.35, window=5.5, foliage=0.22, skin=0.22,
               forehead=2.5, under_eye=2.0, dress_warmth=0.30, dress_light=1.3, lace=0.26, suit=1.3),
}
FACE_CROP = (284, 294, 1200, 955)
LACE_CROP = (105, 1010, 1030, 1605)


def smooth(low, high, values):
    progress = np.clip((values - low) / (high - low), 0, 1)
    return progress * progress * (3 - 2 * progress)


def render_photo(image, recipe):
    pixels = np.asarray(image, dtype=np.float32) / 255
    graded = pixels.copy()
    for grade in ('ektar', 'cool'):
        if recipe[grade]:
            adjusted = np.asarray(grade_image(image, grade), dtype=np.float32) / 255
            graded += recipe[grade] * (adjusted - pixels)
    lab = cv2.cvtColor(np.clip(graded, 0, 1), cv2.COLOR_RGB2LAB)
    light, red, yellow = cv2.split(lab)
    scale = image.height / 1100
    ypos, xpos = np.ogrid[:image.height, :image.width]
    xpos, ypos = xpos.astype(np.float32) / scale, ypos.astype(np.float32) / scale

    def ellipse(center_x, center_y, radius_x, radius_y):
        distance = ((xpos - center_x) / radius_x) ** 2 + ((ypos - center_y) / radius_y) ** 2
        return (1 - np.minimum(distance, 1)) ** 2

    def zones(*ellipses):
        return np.maximum.reduce([ellipse(*bounds) for bounds in ellipses])

    def polygon(points, feather):
        mask = Image.new('L', image.size)
        ImageDraw.Draw(mask).polygon([(round(x * scale), round(y * scale)) for x, y in points], fill=255)
        return cv2.GaussianBlur(np.asarray(mask, np.float32) / 255, (0, 0), feather * scale)

    window = (1 - smooth(40, 151, xpos)) * (1 - smooth(386, 535, ypos))
    light_delta = -recipe['window'] * window * smooth(63, 97, light)
    greens = zones((41, 115, 202, 210), (1, 435, 112, 259))
    greens *= smooth(13, 36, yellow) * (1 - smooth(1, 11, red))
    yellow -= recipe['foliage'] * greens * yellow

    cheeks = zones((245, 411, 54, 36), (350, 423, 27, 27), (292, 327, 54, 37),
                   (523, 343, 56, 29), (507, 253, 75, 36), (484, 428, 25, 16))
    skin = cheeks * smooth(46, 66, light) * smooth(4, 12, red)
    low_pass = cv2.bilateralFilter(light, 11, 4, 3.2 * scale)
    light_delta += recipe['skin'] * skin * np.clip(low_pass - light, -2.0, 2.0)
    forehead = zones((488, 252, 81, 47), (289, 326, 47, 32))
    light_delta -= recipe['forehead'] * forehead * smooth(69, 83, light)
    under_eyes = zones((287, 401, 30, 12), (348, 413, 22, 12), (426, 341, 21, 13), (489, 334, 28, 15))
    light_delta += recipe['under_eye'] * under_eyes * (1 - smooth(67, 81, light))

    dress = polygon(((28, 870), (68, 593), (125, 553), (196, 546), (224, 503), (273, 519),
                     (321, 541), (353, 536), (388, 570), (459, 588), (493, 690), (456, 852),
                     (387, 862), (307, 882), (246, 948), (277, 1022), (245, 1063), (74, 1018), (14, 975)), 11)
    sleeve = polygon(((512, 541), (550, 541), (565, 593), (584, 761), (556, 809), (513, 808),
                      (484, 778), (480, 691)), 8)
    fabric = np.maximum(dress, sleeve) * smooth(60, 79, light) * (1 - smooth(9, 19, yellow))
    yellow -= recipe['dress_warmth'] * fabric * np.maximum(yellow, 0)
    fine_detail = light - cv2.GaussianBlur(light, (0, 0), 2.2 * scale)
    light_delta += fabric * (recipe['dress_light'] + recipe['lace'] * np.clip(fine_detail, -5, 5)) * (1 - smooth(92, 99, light))

    suit = zones((717, 559, 129, 138), (726, 835, 149, 221), (640, 950, 101, 149))
    light_delta += recipe['suit'] * suit * smooth(4, 14, light) * (1 - smooth(24, 38, light))
    finished = cv2.cvtColor(cv2.merge((np.clip(light + light_delta, 0, 100), red, yellow)), cv2.COLOR_LAB2RGB)
    return Image.fromarray(np.clip(np.rint(finished * 255), 0, 255).astype(np.uint8))


def open_source():
    with Image.open(SOURCE) as handle:
        return ImageOps.exif_transpose(handle).convert('RGB')


def save_jpeg(image, name):
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    image.save(OUTPUT / name, quality=96, subsampling=0, icc_profile=srgb)


def comparison(images, crop, bounds, filename, *, stacked=False):
    previews = [ImageOps.contain(image.crop(crop), bounds) for image in images]
    width, height = previews[0].size
    label_height = 28
    sheet = Image.new('RGB', (width, len(images) * (height + label_height)) if stacked else
                      (len(images) * width, height + label_height), '#222222')
    draw = ImageDraw.Draw(sheet)
    for index, (label, preview) in enumerate(zip(('ORIGINAL', 'V1', 'V2'), previews, strict=True)):
        left, top = (0, index * (height + label_height)) if stacked else (index * width, 0)
        draw.text((left + 10, top + 8), label, fill='white')
        sheet.paste(preview, (left, top + label_height))
    save_jpeg(sheet, filename)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('version', choices=(*RECIPES, 'compare'))
    version = parser.parse_args().version
    image = open_source()
    if version == 'compare':
        images = [image]
        for recipe in RECIPES:
            with Image.open(OUTPUT / f'{recipe}.jpg') as handle:
                images.append(handle.convert('RGB'))
        comparison(images, (0, 0, *image.size), (480, 640), 'comparison.jpg')
        comparison(images, FACE_CROP, (916, 661), 'faces-100pct.jpg', stacked=True)
        comparison(images, LACE_CROP, (925, 595), 'lace-100pct.jpg', stacked=True)
        return
    finished = render_photo(image, RECIPES[version])
    save_jpeg(finished, f'{version}.jpg')


if __name__ == '__main__':
    main()
