"""Export jonathandinu/face-parsing SegFormer-B5 weights for the backend."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import torch
from safetensors.torch import load_file
from torch import nn
from torch.nn.functional import interpolate
from transformers import SegformerConfig, SegformerForSemanticSegmentation

MODEL_PATH = Path(__file__).resolve().parents[2] / 'data' / 'models' / 'face_parsing_segformer_b5_512.onnx'
INPUT_SIDE = 512
FACE_CLASSES = (1, 2, 4, 5, 6, 7, 10, 11, 12)


class FaceProbability(nn.Module):
    """Keep skin, nose, eyes, eyebrows, inner mouth and lips in the face mask."""

    def __init__(self):
        super().__init__()
        config = SegformerConfig(
            depths=[3, 6, 40, 3], hidden_sizes=[64, 128, 320, 512], decoder_hidden_size=768,
            num_attention_heads=[1, 2, 5, 8], sr_ratios=[8, 4, 2, 1], num_labels=19,
        )
        self.segmenter = SegformerForSemanticSegmentation(config)

    def forward(self, image):
        logits = self.segmenter(pixel_values=image).logits
        logits = interpolate(logits, size=(INPUT_SIDE, INPUT_SIDE), mode='bilinear', align_corners=False)
        return logits.softmax(dim=1)[:, FACE_CLASSES].sum(dim=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('weights', type=Path, help='Path to the source model.safetensors')
    parser.add_argument('--output', type=Path, default=MODEL_PATH)
    args = parser.parse_args()

    torch.set_num_threads(4)
    model = FaceProbability().eval()
    model.segmenter.load_state_dict(load_file(args.weights), strict=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as folder:
        exported = Path(folder) / args.output.name
        with torch.inference_mode():
            torch.onnx.export(
                model, torch.zeros(1, 3, INPUT_SIDE, INPUT_SIDE), exported,
                input_names=['image'], output_names=['face_probability'], opset_version=17, dynamo=False,
            )
        exported.replace(args.output)
    print(args.output)


if __name__ == '__main__':
    main()
