"""Narrow the lower face of a finished look by moving pixels, not by generating a new picture.

A generative edit redraws the whole face (skin, makeup, light) and barely moves the jaw line it was asked to move.
This script keeps every pixel's colour and only shifts the two sides of the jaw towards the face's centre line,
like the liquify tool in a photo editor. Eyes, nose, mouth, chin tip and cheekbones are pinned and do not move.

Usage:
    python scripts/slim_jaw.py INPUT OUTPUT [--strength 0.05] [--compare COMPARE.jpg]

strength: how far the widest part of the jaw moves in, as a share of half the jaw width (0.05 = 5% narrower there).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.photo_prep import FaceLandmarker, detect_photo_faces  # noqa: E402

# 2DFAN4 68-point layout: 0-16 jaw (8 = chin tip), 17-26 brows, 27-35 nose, 36-47 eyes, 48-67 mouth.
# How much each jaw point moves, relative to the full strength. The cheekbone end (0-1, 15-16) and the chin tip (8)
# stay put so the face shape keeps its own character; the soft tissue between them comes in.
JAW_WEIGHT = {2: 0.25, 3: 0.6, 4: 0.9, 5: 1.0, 6: 0.85, 7: 0.45,
              9: 0.45, 10: 0.85, 11: 1.0, 12: 0.9, 13: 0.6, 14: 0.25}
PINNED = [0, 1, 8, 15, 16, *range(17, 68)]
SIGMA_SHARE = 0.16  # smoothness of the warp, as a share of the face width
FIELD_STEP = 4  # the displacement field is solved on a grid this many pixels apart and then smoothed up


def jaw_landmarks(image: Image.Image) -> np.ndarray:
    faces = detect_photo_faces(image)
    if not faces:
        raise SystemExit('没有检测到人脸')
    return FaceLandmarker().landmarks(image, faces[0])


def displacement_controls(points: np.ndarray, strength: float) -> tuple[np.ndarray, np.ndarray, float]:
    """Control points and how far each moves (dx, dy); a ring of still points keeps the warp local."""
    centre_x = (points[27:31, 0].mean() + points[8, 0]) / 2  # nose bridge and chin tip
    half_width = (points[11, 0] - points[5, 0]) / 2
    face_width = points[16, 0] - points[0, 0]
    controls, moves = [], []
    for index, weight in JAW_WEIGHT.items():
        x, y = points[index]
        side = 1 if x < centre_x else -1
        controls.append((x, y))
        moves.append((side * strength * half_width * weight, 0.0))
    for index in PINNED:
        controls.append(tuple(points[index]))
        moves.append((0.0, 0.0))
    # Still ring outside the jaw: background, hair and neck further than ~0.4 face widths away stay untouched.
    centre = np.array([centre_x, points[[0, 16, 8], 1].mean()])
    for angle in np.linspace(0, 2 * np.pi, 24, endpoint=False):
        controls.append(tuple(centre + 0.95 * face_width * np.array([np.cos(angle), np.sin(angle)])))
        moves.append((0.0, 0.0))
    return np.array(controls, float), np.array(moves, float), face_width


# Points makeup and hair do not move: eye corners and the nose bridge. They align the uploaded photo to the look.
ALIGN = [27, 28, 29, 30, 36, 39, 42, 45]
MAX_MOVE_SHARE = 0.06  # never move a jaw point more than this share of the face width, whatever the photo says


def like_controls(points: np.ndarray, reference: np.ndarray, amount: float) -> tuple[np.ndarray, np.ndarray, float]:
    """Move each jaw point sideways to where the uploaded photo's jaw line falls on this face.

    The generated look came out rounder than the person; the upload is the truth. Only horizontal moves: the look
    step also lifts the head a little, which changes vertical proportions without changing the jaw's real shape.
    """
    matrix, _ = cv2.estimateAffinePartial2D(reference[ALIGN], points[ALIGN])
    target = cv2.transform(reference[None], matrix)[0]
    face_width = points[16, 0] - points[0, 0]
    limit = MAX_MOVE_SHARE * face_width
    controls, moves = [], []
    for index in range(17):
        controls.append(tuple(points[index]))
        moves.append((float(np.clip(amount * (target[index, 0] - points[index, 0]), -limit, limit)), 0.0))
    for index in range(17, 68):
        controls.append(tuple(points[index]))
        moves.append((0.0, 0.0))
    centre = np.array([points[27:31, 0].mean(), points[[0, 16, 8], 1].mean()])
    for angle in np.linspace(0, 2 * np.pi, 24, endpoint=False):
        controls.append(tuple(centre + 0.95 * face_width * np.array([np.cos(angle), np.sin(angle)])))
        moves.append((0.0, 0.0))
    return np.array(controls, float), np.array(moves, float), face_width


def displacement_field(shape: tuple[int, int], controls: np.ndarray, moves: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian radial-basis interpolation: exact at every control point, smooth everywhere else."""
    def kernel(a, b):
        d2 = ((a[:, None, :] - b[None, :, :]) ** 2).sum(-1)
        return np.exp(-d2 / (2 * sigma ** 2))

    weights = np.linalg.solve(kernel(controls, controls) + 1e-6 * np.eye(len(controls)), moves)
    height, width = shape
    ys, xs = np.mgrid[0:height:FIELD_STEP, 0:width:FIELD_STEP]
    grid = np.stack([xs.ravel(), ys.ravel()], 1).astype(float)
    coarse = (kernel(grid, controls) @ weights).reshape(xs.shape + (2,)).astype(np.float32)
    return cv2.resize(coarse, (width, height), interpolation=cv2.INTER_CUBIC)


def slim(image: Image.Image, strength: float, like: Image.Image | None = None,
         amount: float = 1.0) -> tuple[Image.Image, np.ndarray, np.ndarray]:
    rgb = image.convert('RGB')
    points = jaw_landmarks(rgb)
    if like is not None:
        controls, moves, face_width = like_controls(points, jaw_landmarks(like.convert('RGB')), amount)
        jaw_moves = {index: moves[index] for index in range(17)}
    else:
        controls, moves, face_width = displacement_controls(points, strength)
        jaw_moves = {index: moves[i] for i, index in enumerate(JAW_WEIGHT)}
    field = displacement_field((rgb.height, rgb.width), controls, moves, SIGMA_SHARE * face_width)
    # Each output pixel takes its colour from where it came from (the move is small, so one step back is enough).
    ys, xs = np.mgrid[0:rgb.height, 0:rgb.width].astype(np.float32)
    out = cv2.remap(np.asarray(rgb), xs - field[..., 0], ys - field[..., 1],
                    interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    moved = points.copy()
    for index, move in jaw_moves.items():
        moved[index] += move
    return Image.fromarray(out), points, moved


def comparison(before: Image.Image, after: Image.Image, points: np.ndarray, moved: np.ndarray) -> Image.Image:
    """Before | after | after with the old jaw line (red) and the new one (green), cropped to the face."""
    face_width = points[16, 0] - points[0, 0]
    left, right = points[0, 0] - 0.35 * face_width, points[16, 0] + 0.35 * face_width
    top, bottom = points[19, 1] - 0.45 * face_width, points[8, 1] + 0.3 * face_width
    box = tuple(map(int, (left, top, right, bottom)))
    marked = after.convert('RGB').copy()
    draw = ImageDraw.Draw(marked)
    line = max(2, int(face_width / 250))
    draw.line([tuple(p) for p in points[:17]], fill=(230, 40, 40), width=line)
    draw.line([tuple(p) for p in moved[:17]], fill=(40, 200, 80), width=line)
    crops = [im.convert('RGB').crop(box) for im in (before, after, marked)]
    sheet = Image.new('RGB', (crops[0].width * 3, crops[0].height), 'white')
    for i, crop in enumerate(crops):
        sheet.paste(crop, (i * crop.width, 0))
    return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--strength', type=float, default=0.05)
    parser.add_argument('--compare', type=Path)
    parser.add_argument('--like', type=Path, help='uploaded photo whose jaw line the look should follow')
    parser.add_argument('--amount', type=float, default=1.0, help='with --like: 1 = all the way to the photo')
    args = parser.parse_args()
    if not 0 < args.strength <= 0.15:
        raise SystemExit('strength 应在 0 到 0.15 之间')
    before = Image.open(args.input)
    after, points, moved = slim(before, args.strength, Image.open(args.like) if args.like else None, args.amount)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    after.save(args.output)
    if args.compare:
        comparison(before, after, points, moved).save(args.compare, quality=92)
    print(f'{args.output}  jaw width at points 5–11: {points[11, 0] - points[5, 0]:.0f}px → '
          f'{moved[11, 0] - moved[5, 0]:.0f}px')
    print('moves per jaw point (px, + = right):', ' '.join(f'{i}:{moved[i, 0] - points[i, 0]:+.0f}' for i in range(17)))


if __name__ == '__main__':
    main()
