import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageOps

from backend.app.color_grade import grade_image


OUTPUT = Path(__file__).resolve().parent
SOURCE = Path('data/projects/46c62a13b3054de6b635e5c70ff226ed/images/354a3a342e2c41e09a0ef2025120094d.png')
RECIPES = {
    'v1': dict(portra=0.62, ektar=0.15, greens=0.17, tree_dark=6.0, lawn_dark=4.0, sky=0.12,
               skin=0.30, face_shine=2.5, shoulder_shine=3.0, under_eye=1.5, suit=1.0,
               whites=10.0, white_end=97.0, white_release=1.0, texture=0.28),
    'v2': dict(portra=0.34, ektar=0.20, greens=0.11, tree_dark=7.8, lawn_dark=2.3, sky=0.14,
               skin=0.25, face_shine=2.5, shoulder_shine=4.5, under_eye=2.2, suit=1.5,
               whites=2.8, white_end=100.0, white_release=0.0, texture=0.21),
}


def ramp(low, high, values):
    weight = np.clip((values - low) / (high - low), 0, 1)
    return weight * weight * (3 - 2 * weight)


def render(image, recipe):
    original = np.asarray(image, np.float32) / 255
    graded = original.copy()
    for amount, name in ((recipe['portra'], 'portra_pushed'), (recipe['ektar'], 'ektar')):
        graded += amount * (np.asarray(grade_image(image, name), np.float32) / 255 - original)
    light, red, yellow = cv2.split(cv2.cvtColor(np.clip(graded, 0, 1), cv2.COLOR_RGB2LAB))
    hue, saturation, _ = cv2.split(cv2.cvtColor(original, cv2.COLOR_RGB2HSV))
    scale = image.height / 1100
    rows, cols = np.ogrid[:image.height, :image.width]
    xpos, ypos = cols.astype(np.float32) / scale, rows.astype(np.float32) / scale

    def zones(*ellipses):
        return np.maximum.reduce([
            (1 - np.minimum(((xpos - cx) / rx) ** 2 + ((ypos - cy) / ry) ** 2, 1)) ** 2
            for cx, cy, rx, ry in ellipses
        ])

    def polygon(points, feather):
        mask = Image.new('L', image.size)
        ImageDraw.Draw(mask).polygon([(round(x * scale), round(y * scale)) for x, y in points], fill=255)
        return cv2.GaussianBlur(np.asarray(mask, np.float32) / 255, (0, 0), feather * scale)

    grass = ramp(55, 73, hue) * (1 - ramp(132, 150, hue)) * ramp(0.13, 0.30, saturation)
    flowers = polygon(((61, 748), (132, 677), (268, 630), (352, 681), (395, 758), (294, 931),
                       (315, 1060), (194, 1060), (151, 902), (89, 831)), 15)
    boutonniere = polygon(((582, 474), (589, 423), (661, 385), (695, 462), (620, 526)), 10)
    grass *= (1 - flowers) * (1 - boutonniere)
    tree = 1 - ramp(383, 492, ypos)
    delta = -grass * (recipe['lawn_dark'] + tree * (recipe['tree_dark'] - recipe['lawn_dark'])) * ramp(15, 34, light)
    red *= 1 - recipe['greens'] * grass
    yellow *= 1 - recipe['greens'] * grass

    sky = ramp(182, 204, hue) * (1 - ramp(228, 245, hue)) * ramp(0.13, 0.22, saturation) * (1 - ramp(225, 295, ypos))
    yellow *= 1 - recipe['sky'] * sky

    cheeks = zones((268, 340, 39, 32), (361, 351, 25, 24), (334, 268, 52, 32),
                   (560, 278, 39, 27), (486, 205, 45, 25), (536, 321, 29, 20))
    skin = cheeks * ramp(41, 68, light) * ramp(4, 12, red)
    soft = cv2.bilateralFilter(light, 11, 4, 3.1 * scale)
    delta += recipe['skin'] * skin * np.clip(soft - light, -2, 2)
    delta -= recipe['face_shine'] * zones((341, 265, 57, 43), (478, 201, 41, 27)) * ramp(68, 91, light)
    delta -= recipe['shoulder_shine'] * zones((457, 494, 47, 48), (484, 612, 30, 77),
                                             (450, 807, 58, 43)) * ramp(72, 96, light)
    delta += recipe['under_eye'] * zones((288, 325, 26, 13), (371, 336, 22, 12),
                                         (457, 237, 14, 11), (525, 263, 29, 14)) * (1 - ramp(68, 82, light))

    dress = polygon(((153, 576), (254, 565), (373, 552), (427, 610), (416, 795), (367, 844),
                     (462, 845), (534, 921), (655, 1099), (0, 1099), (39, 974), (127, 875),
                     (152, 803), (144, 647)), 11)
    veil = polygon(((12, 628), (75, 477), (151, 324), (209, 236), (259, 186), (279, 184),
                    (231, 314), (169, 444), (113, 532), (105, 671), (45, 652)), 10)
    cloth = np.maximum(dress * (1 - flowers * 0.85), veil * 0.7) * ramp(60, 82, light) * (1 - ramp(8, 18, red))
    detail = light - cv2.GaussianBlur(light, (0, 0), 2.7 * scale)
    delta -= recipe['whites'] * cloth * ramp(83, recipe['white_end'], light) * (1 - recipe['white_release'] * ramp(98, 100, light))
    delta += recipe['texture'] * cloth * np.clip(detail, -5, 5) * (1 - ramp(92, 99, light))
    suit = zones((669, 623, 158, 248), (685, 907, 139, 215), (737, 421, 104, 115))
    delta += recipe['suit'] * suit * ramp(5, 15, light) * (1 - ramp(31, 43, light))

    result = cv2.cvtColor(cv2.merge((np.clip(light + delta, 0, 100), red, yellow)), cv2.COLOR_LAB2RGB)
    return Image.fromarray(np.clip(np.rint(result * 255), 0, 255).astype(np.uint8))


def save(image, name):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    image.save(OUTPUT / name, quality=96, subsampling=0, icc_profile=profile)


def comparison(images, labels, filename, *, crop=None):
    frames = [image.crop(crop) if crop else ImageOps.contain(image, (480, 640)) for image in images]
    width, height = frames[0].size
    sheet = Image.new('RGB', (width, (height + 28) * len(frames)) if crop else
                      (width * len(frames), height + 28), '#222222')
    draw = ImageDraw.Draw(sheet)
    for index, (label, frame) in enumerate(zip(labels, frames, strict=True)):
        left, top = (0, index * (height + 28)) if crop else (index * width, 0)
        draw.text((left + 10, top + 8), label.upper(), fill='white')
        sheet.paste(frame, (left, top + 28))
    save(sheet, filename)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('version', choices=(*RECIPES, 'compare'))
    version = parser.parse_args().version
    with Image.open(SOURCE) as handle:
        image = ImageOps.exif_transpose(handle).convert('RGB')
    if version != 'compare':
        save(render(image, RECIPES[version]), f'{version}.jpg')
        return
    images = [image]
    labels = ['original', *RECIPES]
    for label in RECIPES:
        with Image.open(OUTPUT / f'{label}.jpg') as handle:
            images.append(handle.convert('RGB'))
    comparison(images, labels, 'comparison.jpg')
    comparison(images, labels, 'faces-100pct.jpg', crop=(350, 285, 1255, 875))
    comparison(images, labels, 'fabric-100pct.jpg', crop=(215, 865, 1175, 1280))


if __name__ == '__main__':
    main()
