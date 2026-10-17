"""DEVELOPER-ONLY, run once: export the CLIP model (ViT-B-32, OpenAI weights, MIT) to two ONNX files plus the tokenizer vocabulary.

    python tools/export_clip_onnx.py [--out models/clip] [--int8]

Writes <out>/visual.onnx, <out>/text.onnx, <out>/meta.json (logit scale, sizes) and copies the CLIP BPE vocabulary. The app then loads
those files from disk with onnxruntime (src/wrf/clip_onnx.py): no torch, no download on first use. Needs torch + open_clip (the
`[export]` extra); the shipped app does not. The model files are large and are NOT committed (models/ is gitignored).
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "models" / "clip"))
    ap.add_argument("--int8", action="store_true", help="also write dynamically quantised int8 copies (visual_int8.onnx, text_int8.onnx); "
                    "tested: NOT accurate enough, for the record only")
    ap.add_argument("--fp16", action="store_true", help="also write visual_fp16.onnx / text_fp16.onnx: weights stored as float16 where that "
                    "is exact (OpenAI's weights are float16 to begin with), half the size; the app widens them to float32 on load")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    import open_clip
    import torch

    from wrf import classify

    model, _, _ = open_clip.create_model_and_transforms(classify.MODEL_NAME, pretrained=classify.PRETRAINED)
    model.eval()
    torch.backends.mha.set_fastpath_enabled(False)  # the fused attention kernel has no ONNX export

    class Visual(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, image):
            return self.m.encode_image(image)

    class Text(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, tokens):
            return self.m.encode_text(tokens)

    with torch.no_grad():
        torch.onnx.export(Visual(model), (torch.zeros(1, 3, 224, 224),), str(out / "visual.onnx"), input_names=["image"],
                          output_names=["features"], dynamic_axes={"image": {0: "batch"}, "features": {0: "batch"}},
                          opset_version=17, dynamo=False)
        torch.onnx.export(Text(model), (torch.zeros(2, 77, dtype=torch.long),), str(out / "text.onnx"), input_names=["tokens"],
                          output_names=["features"], dynamic_axes={"tokens": {0: "batch"}, "features": {0: "batch"}},
                          opset_version=17, dynamo=False)
    meta = {"model": classify.MODEL_NAME, "pretrained": classify.PRETRAINED, "logit_scale": float(model.logit_scale.exp().item()),
            "image_size": 224, "context_length": 77, "mean": list(open_clip.OPENAI_DATASET_MEAN), "std": list(open_clip.OPENAI_DATASET_STD)}
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    vocab = Path(open_clip.__file__).parent / "bpe_simple_vocab_16e6.txt.gz"
    shutil.copy(vocab, ROOT / "src" / "wrf" / "data" / "clip_bpe_vocab.txt.gz")  # MIT, OpenAI CLIP (see DECISIONS)
    if args.int8:
        from onnxruntime.quantization import QuantType, quantize_dynamic

        for name in ("visual", "text"):
            quantize_dynamic(str(out / f"{name}.onnx"), str(out / f"{name}_int8.onnx"), weight_type=QuantType.QInt8)
    if args.fp16:
        from wrf import clip_onnx

        for name in ("visual", "text"):
            clip_onnx.shrink_to_fp16(out / f"{name}.onnx", out / f"{name}_fp16.onnx")
    for f in sorted(out.iterdir()):
        print(f"{f.name:20s} {f.stat().st_size / 1e6:8.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
