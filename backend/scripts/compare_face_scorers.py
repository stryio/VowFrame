"""Compare ArcFace and LVFace scores for the same local photos."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.face_swap import FaceFusionSwapper, ScoreItem  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--facefusion-dir', type=Path, required=True)
    parser.add_argument('--bride', type=Path, required=True)
    parser.add_argument('--groom', type=Path, required=True)
    parser.add_argument('targets', type=Path, nargs='+')
    args = parser.parse_args()

    missing = [path for path in (args.bride, args.groom, *args.targets) if not path.is_file()]
    if missing:
        parser.error('image does not exist: ' + ', '.join(map(str, missing)))
    swapper = FaceFusionSwapper(args.facefusion_dir)
    if not swapper.status['available']:
        parser.error(swapper.status['reason'])

    items = [ScoreItem(args.bride, args.groom, target) for target in args.targets]
    scores = swapper.compare_scorers(items)
    rankings = {
        model: {
            role: sorted(
                (index for index, score in enumerate(values) if score and score.get(role) is not None),
                key=lambda index: values[index][role],
                reverse=True,
            )
            for role in ('bride', 'groom')
        }
        for model, values in scores.items()
    }
    ranks = {
        model: {
            role: {index: rank for rank, index in enumerate(order, start=1)}
            for role, order in model_rankings.items()
        }
        for model, model_rankings in rankings.items()
    }
    print(json.dumps({
        'model': 'LVFace-B_Glint360K.onnx',
        'scores': {
            name: [{'target': str(target), **(score or {'bride': None, 'groom': None})}
                   for target, score in zip(args.targets, values)]
            for name, values in scores.items()
        },
        'ranking': {
            model: {
                role: [str(args.targets[index]) for index in order]
                for role, order in model_rankings.items()
            }
            for model, model_rankings in rankings.items()
        },
        'rank_changes': [
            {
                'target': str(target),
                **{
                    role: {
                        'arcface': ranks['arcface'][role].get(index),
                        'lvface': ranks['lvface'][role].get(index),
                    }
                    for role in ('bride', 'groom')
                },
            }
            for index, target in enumerate(args.targets)
        ],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
