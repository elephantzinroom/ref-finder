"""The gun-size detector (0.27): where the gun is in a picture, as a box. A tiny CPU model (data/gun_box.onnx, trained by tools/train_gun_box.py on pictures the developer boxed
by hand with tools/label_boxes.py), run with onnxruntime like CLIP. No file, no detector: every caller then keeps its older rule (CLIP "people are the main subject" for action
shots, the picture's own halves for the muzzle direction).

The picture is squashed to SIZE x SIZE; the model answers a grid of GRID x GRID cells with 5 numbers each: how likely the gun's centre is in the cell, where in the cell, and the
box's width and height as fractions of the picture. The best cell is the gun (one gun per picture); under `min_score` there is no gun.

Used for: the action-shot rule (the gun covers under ACTION_GUN_MAX of the frame) and the muzzle-direction check (the gun's box, not the whole frame, is read: `crop`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).parent / "data" / "gun_box.onnx"
META = Path(__file__).parent / "data" / "gun_box.json"
SIZE = 256
GRID = 8
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
ACTION_GUN_MAX = 0.15  # an action shot: the gun covers under this share of the frame (the user's rule)
NOT_ACTION_GUN_MIN = 0.35  # a gun this large in the frame is the subject: not an action shot, whatever CLIP thinks of the people
CROP_MARGIN = 0.06  # the box is cut out with this much extra on every side (a share of the box)
MIN_CROP_AREA = 0.04  # a box under 4 % of the frame is too small to read a direction from: the whole picture is used


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float
    score: float

    @property
    def area(self) -> float:
        """The share of the frame the box covers (0..1)."""
        return max(0.0, self.x1 - self.x0) * max(0.0, self.y1 - self.y0)


@lru_cache(maxsize=1)
def _meta() -> dict:
    try:
        return json.loads(META.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _session():
    if not MODEL.is_file():
        return None
    try:
        import onnxruntime as ort

        return ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])
    except Exception:  # a damaged model file is "no detector", never a crash
        return None


def available() -> bool:
    """The detector is used only when its flag `gun_detector` is on (data/sources.json; off = the app behaves as 0.26.x) and its model file loads."""
    from wrf import source_flags

    return source_flags.enabled("gun_detector") and _session() is not None


def min_score() -> float:
    return float(_meta().get("min_score", 0.35))


def prepare(im) -> np.ndarray:
    """A PIL image -> the model's input, 1 x 3 x SIZE x SIZE float32 (squashed, not cropped: the box fractions stay valid)."""
    from PIL import Image

    arr = np.asarray(im.convert("RGB").resize((SIZE, SIZE), Image.BILINEAR), dtype=np.float32) / 255.0
    return ((arr - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def decode(out: np.ndarray, threshold: float | None = None) -> Box | None:
    """The model's 1 x 5 x GRID x GRID answer -> the best box, or None when no cell reaches `threshold` (default: the model's own minimum)."""
    threshold = min_score() if threshold is None else threshold
    o = np.asarray(out, dtype=np.float32).reshape(5, GRID, GRID)
    logit = o[0]
    cy, cx = np.unravel_index(int(np.argmax(logit)), logit.shape)
    score = float(1.0 / (1.0 + np.exp(-logit[cy, cx])))
    if score < threshold:
        return None
    sig = lambda v: float(1.0 / (1.0 + np.exp(-v)))  # noqa: E731
    x, y = (cx + sig(o[1, cy, cx])) / GRID, (cy + sig(o[2, cy, cx])) / GRID
    w, h = sig(o[3, cy, cx]), sig(o[4, cy, cx])
    return Box(max(0.0, x - w / 2), max(0.0, y - h / 2), min(1.0, x + w / 2), min(1.0, y + h / 2), score)


def detect_image(im) -> Box | None:
    """The gun's box in one PIL image; None when there is no detector or no gun."""
    sess = _session()
    if sess is None:
        return None
    try:
        out = sess.run(None, {sess.get_inputs()[0].name: prepare(im)})[0]
    except Exception:
        return None
    return decode(out)


def detect(paths: list[Path]) -> list[Box | None]:
    """The gun's box in each picture (None for a file that cannot be read, no gun, or no detector)."""
    from PIL import Image

    out: list[Box | None] = []
    for p in paths:
        try:
            with Image.open(p) as im:
                out.append(detect_image(im))
        except Exception:
            out.append(None)
    return out


def crop(im, box: Box | None):
    """The picture cut to the gun's box (with a small margin); the picture itself when there is no box or it is too small."""
    if box is None or box.area < MIN_CROP_AREA:
        return im
    w, h = im.size
    mx, my = (box.x1 - box.x0) * CROP_MARGIN, (box.y1 - box.y0) * CROP_MARGIN
    x0, y0 = max(0.0, box.x0 - mx), max(0.0, box.y0 - my)
    x1, y1 = min(1.0, box.x1 + mx), min(1.0, box.y1 + my)
    cut = im.crop((int(x0 * w), int(y0 * h), max(int(x0 * w) + 2, int(x1 * w)), max(int(y0 * h) + 2, int(y1 * h))))
    return cut if cut.size[0] >= 8 and cut.size[1] >= 8 else im


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    inter = ix * iy
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0
