"""Base quality checks: decodable, big enough, sharp enough (SPEC "Base checks")."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from wrf import checkerboard, config
from wrf.models import Candidate, ImageRecord

# Sharpness is measured on a copy scaled to this long side, so a big photo and a small
# photo of equal quality get comparable scores.
BLUR_MEASURE_SIDE = 800
MIN_SIDE = 8  # a picture thinner than this (a 1 px image, a 2000 x 1 strip) is not a photo and would give a zero-size resize


@dataclass
class Dropped:
    record: ImageRecord
    reason: str  # "missing" | "broken" | "small" | "blurry" | "checkerboard"


def load_gray(path: Path) -> tuple[np.ndarray, int, int]:
    """Decode with Pillow (raises on broken files); return grayscale array and size."""
    from wrf import breadcrumb

    breadcrumb.mark(path)
    with Image.open(path) as im:
        im.load()
        width, height = im.size
        gray = np.asarray(im.convert("L"))
    return gray, width, height


def laplacian_variance(gray: np.ndarray, measure_side: int = BLUR_MEASURE_SIDE) -> float:
    """Variance of the Laplacian after scaling the long side down to `measure_side`."""
    h, w = gray.shape
    scale = measure_side / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def is_big_enough(width: int, height: int, min_long_side: int = config.MIN_LONG_SIDE) -> bool:
    return max(width, height) >= min_long_side


def floor_for(off) -> int:
    """The size floor of a run: 1200 px, or 800 px when the user switched the small-pictures filter off."""
    return config.SMALL_MIN_LONG_SIDE if "small" in off else config.MIN_LONG_SIDE


def is_sharp(variance: float, threshold: float = config.BLUR_THRESHOLD) -> bool:
    return variance >= threshold


def split_reported_size(
    candidates: list[Candidate], min_long_side: int = config.MIN_LONG_SIDE
) -> tuple[list[Candidate], list[Candidate]]:
    """Split candidates into (big enough or unknown size, reported too small).

    Only counts as small when both sides are reported; unknown size is downloaded and
    checked for real in `basic`. Both lists keep input order.
    """
    kept: list[Candidate] = []
    small: list[Candidate] = []
    for c in candidates:
        too_small = c.width and c.height and not is_big_enough(c.width, c.height, min_long_side)
        (small if too_small else kept).append(c)
    return kept, small


def prefilter_reported_size(
    candidates: list[Candidate], min_long_side: int = config.MIN_LONG_SIDE
) -> tuple[list[Candidate], int]:
    """Skip candidates the search engine already says are too small, before downloading.

    Returns (kept in input order, number skipped).
    """
    kept, small = split_reported_size(candidates, min_long_side)
    return kept, len(small)


def basic(
    records: list[ImageRecord],
    min_long_side: int = config.MIN_LONG_SIDE,
    blur_threshold: float = config.BLUR_THRESHOLD,
    keep_blurry: bool = False,
) -> tuple[list[ImageRecord], list[Dropped]]:
    """Fill width/height/blur on each record; split into (kept, dropped with reason).

    Input order is preserved in `kept`. With `keep_blurry` soft images are kept and marked
    `scores.blurry` (the sorter ranks them below every sharp one). A picture below the usual 1200 px (allowed by a lower `min_long_side`) is marked
    `scores.small` and must be sharp whatever `keep_blurry` says: a small soft picture is never worth keeping.
    """
    kept: list[ImageRecord] = []
    dropped: list[Dropped] = []
    for rec in records:
        if rec.path is None or not Path(rec.path).is_file():
            dropped.append(Dropped(rec, "missing"))
            continue
        try:
            gray, rec.width, rec.height = load_gray(Path(rec.path))
            if min(rec.width, rec.height) < MIN_SIDE:
                dropped.append(Dropped(rec, "broken"))
                continue
            if not is_big_enough(rec.width, rec.height, min_long_side):
                dropped.append(Dropped(rec, "small"))
                continue
            if checkerboard.has_fake_transparency(gray):  # R9: a cut-out picture with the editor's grey / white chequer baked into its background
                dropped.append(Dropped(rec, "checkerboard"))
                continue
            rec.scores.blur = laplacian_variance(gray)
            rec.scores.brightness = float(gray.mean()) / 255.0
        except Exception:  # Pillow / OpenCV raise many different errors on bad files: this picture only (the run goes on)
            dropped.append(Dropped(rec, "broken"))
            continue
        rec.scores.small = not is_big_enough(rec.width, rec.height)
        if not is_sharp(rec.scores.blur, blur_threshold):
            if not keep_blurry or rec.scores.small:
                dropped.append(Dropped(rec, "blurry"))
                continue
            rec.scores.blurry = True
        kept.append(rec)
    return kept, dropped
