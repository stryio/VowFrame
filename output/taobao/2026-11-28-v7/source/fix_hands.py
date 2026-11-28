"""Local hand repair: crop a small box, let the Gemini image model redraw only the hands, paste the result back.

Only the cropped box is sent to the model and only a feathered core of it is pasted back, so the rest of the
photo (faces, dress, background) keeps its original pixels.

    python fix_hands.py IMAGE x0 y0 x1 y1 "what is wrong / what it should look like" OUTPUT
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

NANO_BANANA = Path.home() / '.claude/skills/nano-banana/scripts/nano_banana.py'
ASPECTS = {'1:1': 1, '3:4': 3 / 4, '4:3': 4 / 3, '2:3': 2 / 3, '3:2': 3 / 2, '4:5': 4 / 5, '5:4': 5 / 4}

PROMPT = (
    'This is a close crop from a professional wedding photograph. Repair ONLY the hands and fingers: {fix} '
    'Every hand must be anatomically correct and natural: five fingers per hand, correct finger lengths, joints '
    'and nails, natural skin tone matching the person, realistic grip and overlap. Keep everything else in the '
    'image pixel-identical: same framing and position, same clothing, fabric folds, background, lighting, color '
    'and sharpness. Do not move, resize or crop anything. Do not add text.'
)


def closest_aspect(width: int, height: int) -> str:
    ratio = width / height
    return min(ASPECTS, key=lambda key: abs(ASPECTS[key] - ratio))


def fix(image_path: Path, box: tuple[int, int, int, int], fix_text: str, output: Path, feather: int = 28) -> None:
    source = Image.open(image_path).convert('RGB')
    x0, y0, x1, y1 = box
    crop = source.crop(box)
    with tempfile.TemporaryDirectory(prefix='fix-hands-') as work:
        crop_path, result_path = Path(work) / 'crop.png', Path(work) / 'fixed.png'
        crop.save(crop_path)
        command = [sys.executable, str(NANO_BANANA), '--prompt', PROMPT.format(fix=fix_text), '--image', str(crop_path),
                   '--aspect', closest_aspect(*crop.size), '--resolution', '2K', '--output', str(result_path)]
        done = subprocess.run(command, capture_output=True, text=True)
        written = next(Path(work).glob('fixed.*'), None)
        if done.returncode != 0 or written is None:
            raise RuntimeError(f'Gemini edit failed: {done.stderr.strip() or done.stdout.strip()}')
        fixed = Image.open(written).convert('RGB')
    # The model may return a slightly different aspect; fit it back to the crop without distorting.
    fixed = ImageOps.fit(fixed, crop.size, method=Image.Resampling.LANCZOS)
    # Feathered mask: only the inner area is replaced, the border keeps original pixels so seams disappear.
    mask = Image.new('L', crop.size, 0)
    inner = Image.new('L', (crop.width - 2 * feather, crop.height - 2 * feather), 255)
    mask.paste(inner, (feather, feather))
    mask = mask.filter(ImageFilter.GaussianBlur(feather / 2))
    merged = Image.composite(fixed, crop, mask)
    result = source.copy()
    result.paste(merged, (x0, y0))
    output.parent.mkdir(parents=True, exist_ok=True)
    result.save(output, quality=96, subsampling=0)
    # Before/after crops side by side for a quick look.
    pair = Image.new('RGB', (crop.width * 2, crop.height), 'white')
    pair.paste(crop, (0, 0))
    pair.paste(merged, (crop.width, 0))
    pair.save(output.with_name(output.stem + '_compare.jpg'), quality=92)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path)
    parser.add_argument('x0', type=int)
    parser.add_argument('y0', type=int)
    parser.add_argument('x1', type=int)
    parser.add_argument('y1', type=int)
    parser.add_argument('fix', help='what is wrong with the hands and how they should look')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    fix(args.image, (args.x0, args.y0, args.x1, args.y1), args.fix, args.output)
    print(args.output)
