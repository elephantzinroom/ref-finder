"""CLIP (ViT-B-32, OpenAI weights, MIT) run with onnxruntime from files on disk: no torch, no download on first use.

The two ONNX towers and meta.json come from `tools/export_clip_onnx.py` (developer-only, run once). The image preprocessing and
the BPE tokenizer below follow the published CLIP recipe (OpenAI CLIP, MIT licence): resize the short side to 224 (bicubic), centre
crop, normalise; lower-case text, byte-pair encoding, <start>/<end> tokens, padded to 77. The vocabulary file
`data/clip_bpe_vocab.txt.gz` is OpenAI CLIP's (MIT).
"""

from __future__ import annotations

import gzip
import html
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

VOCAB = Path(__file__).parent / "data" / "clip_bpe_vocab.txt.gz"
SOT, EOT, CONTEXT = 49406, 49407, 77


def _has_files(d: Path) -> bool:
    both = lambda suffix: all((d / f"{n}{suffix}.onnx").is_file() for n in ("visual", "text"))  # noqa: E731
    return (d / "meta.json").is_file() and (both("") or both("_fp16"))


def model_dir() -> Path | None:
    """Where the model files are: $WRF_CLIP_DIR, <project>/models/clip, or models/clip next to a frozen app."""
    candidates = [os.environ.get("WRF_CLIP_DIR"), Path(__file__).resolve().parents[2] / "models" / "clip"]
    if getattr(sys, "frozen", False):
        candidates.insert(1, Path(sys.executable).parent / "models" / "clip")
    return next((Path(c) for c in candidates if c and _has_files(Path(c))), None)


def available() -> bool:
    return model_dir() is not None


@lru_cache(maxsize=1)
def _byte_map() -> dict[int, str]:
    keep = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    chars, extra = keep[:], 0
    for b in range(256):
        if b not in keep:
            keep.append(b)
            chars.append(256 + extra)
            extra += 1
    return dict(zip(keep, map(chr, chars)))


class Tokenizer:
    def __init__(self, vocab_path: Path = VOCAB):
        import regex  # \p{L} classes (the standard `re` has none)

        with gzip.open(vocab_path, "rt", encoding="utf-8") as fh:
            merges = fh.read().split("\n")[1 : 49152 - 256 - 2 + 1]
        pairs = [tuple(m.split()) for m in merges]
        vocab = list(_byte_map().values())
        vocab += [v + "</w>" for v in vocab]
        vocab += ["".join(p) for p in pairs]
        vocab += ["<start_of_text>", "<end_of_text>"]
        self.encoder = {t: i for i, t in enumerate(vocab)}
        self.ranks = {p: i for i, p in enumerate(pairs)}
        self.cache = {"<start_of_text>": "<start_of_text>", "<end_of_text>": "<end_of_text>"}
        self.pat = regex.compile(r"""<start_of_text>|<end_of_text>|'s|'t|'re|'ve|'m|'ll|'d|[\p{L}]+|[\p{N}]|[^\s\p{L}\p{N}]+""",
                                 regex.IGNORECASE)

    def _bpe(self, token: str) -> str:
        if token in self.cache:
            return self.cache[token]
        word = tuple(token[:-1]) + (token[-1] + "</w>",)
        while len(word) > 1:
            pairs = {(a, b) for a, b in zip(word, word[1:])}
            best = min(pairs, key=lambda p: self.ranks.get(p, float("inf")))
            if best not in self.ranks:
                break
            first, second = best
            merged, i = [], 0
            while i < len(word):
                if i < len(word) - 1 and word[i] == first and word[i + 1] == second:
                    merged.append(first + second)
                    i += 2
                else:
                    merged.append(word[i])
                    i += 1
            word = tuple(merged)
        self.cache[token] = " ".join(word)
        return self.cache[token]

    def encode(self, text: str) -> list[int]:
        text = re.sub(r"\s+", " ", html.unescape(html.unescape(text))).strip().lower()
        ids: list[int] = []
        for tok in self.pat.findall(text):
            mapped = "".join(_byte_map()[b] for b in tok.encode("utf-8"))
            ids += [self.encoder[t] for t in self._bpe(mapped).split(" ")]
        return ids

    def __call__(self, prompts) -> np.ndarray:
        out = np.zeros((len(prompts), CONTEXT), dtype=np.int64)
        for i, p in enumerate(prompts):
            ids = [SOT] + self.encode(p) + [EOT]
            if len(ids) > CONTEXT:
                ids = ids[:CONTEXT]
                ids[-1] = EOT
            out[i, : len(ids)] = ids
        return out


def shrink_to_fp16(src: Path, dst: Path) -> tuple[int, int]:
    """Store the big float32 weights (and every small one that survives a float16 round trip exactly) as float16. Returns
    (tensors shrunk, tensors kept)."""
    import onnx
    from onnx import TensorProto, numpy_helper

    model = onnx.load(str(src))
    shrunk = kept = 0
    for init in model.graph.initializer:
        if init.data_type != TensorProto.FLOAT:
            continue
        arr = numpy_helper.to_array(init)
        half = arr.astype(np.float16)
        if arr.size > 1 and (arr.size > 100_000 or np.array_equal(half.astype(np.float32), arr)):  # big weights: rounding is harmless
            init.CopyFrom(numpy_helper.from_array(half, init.name))
            shrunk += 1
        else:
            kept += 1
    onnx.save(model, str(dst))
    return shrunk, kept


def _model_bytes(path: Path) -> bytes | str:
    """The model file as onnxruntime wants it: a path for a normal file, widened bytes for a float16-stored one."""
    if "_fp16" not in path.name:
        return str(path)
    import onnx
    from onnx import TensorProto, numpy_helper

    model = onnx.load(str(path))
    for init in model.graph.initializer:
        if init.data_type == TensorProto.FLOAT16:
            init.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(init).astype(np.float32), init.name))
    return model.SerializeToString()


class ClipOnnx:
    def __init__(self, directory: Path | None = None, variant: str = ""):
        import onnxruntime as ort

        d = directory or model_dir()
        if d is not None and variant == "" and not (d / "visual.onnx").is_file():
            variant = "_fp16"  # a shipped folder holds only the half-size, float16-stored files
        if d is None:
            raise FileNotFoundError("CLIP model files not found (models/clip or $WRF_CLIP_DIR); run tools/export_clip_onnx.py")
        self.meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        from wrf import ort_tuning

        opts = ort_tuning.session_options()  # no spinning worker threads (F5)
        self._visual = ort.InferenceSession(_model_bytes(d / f"visual{variant}.onnx"), opts, providers=["CPUExecutionProvider"])
        self._text = ort.InferenceSession(_model_bytes(d / f"text{variant}.onnx"), opts, providers=["CPUExecutionProvider"])
        self.logit_scale = float(self.meta["logit_scale"])
        self.tokenizer = Tokenizer()
        self._mean = np.array(self.meta["mean"], dtype=np.float32).reshape(3, 1, 1)
        self._std = np.array(self.meta["std"], dtype=np.float32).reshape(3, 1, 1)

    def preprocess(self, path) -> np.ndarray:
        """Image file -> (3, 224, 224) float32, the CLIP recipe."""
        from PIL import Image

        size = int(self.meta["image_size"])
        from wrf import breadcrumb

        breadcrumb.mark(path)
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            short, long_ = (w, h) if w <= h else (h, w)
            new_short, new_long = size, int(size * long_ / short)
            new = (max(1, new_short), max(1, new_long)) if w <= h else (max(1, new_long), max(1, new_short))
            if new != (w, h):
                im = im.resize(new, Image.BICUBIC)
            w, h = im.size
            left, top = int(round((w - size) / 2.0)), int(round((h - size) / 2.0))
            im = im.crop((left, top, left + size, top + size))
            arr = np.asarray(im, dtype=np.float32).transpose(2, 0, 1) / 255.0
        return (arr - self._mean) / self._std

    @staticmethod
    def _unit(x: np.ndarray) -> np.ndarray:
        return (x / np.linalg.norm(x, axis=-1, keepdims=True)).astype(np.float32)

    def encode_image_arrays(self, batch: np.ndarray) -> np.ndarray:
        return self._unit(self._visual.run(None, {"image": batch.astype(np.float32)})[0])

    def encode_text(self, prompts) -> np.ndarray:
        return self._unit(self._text.run(None, {"tokens": self.tokenizer(list(prompts))})[0])
