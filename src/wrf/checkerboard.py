"""Fake transparency (R9): a cut-out picture saved with the grey / white checkerboard of an image editor baked into its background (clip-art PNG sites,
re-saved screenshots). Such a picture is never a reference photo. Pure numpy on the grayscale picture; the corners are looked at (a cut-out gun is in the middle)."""

from __future__ import annotations

import numpy as np

BLOCK = 160  # side of the corner window (pixels at the picture's own size)
MIN_LEVEL = 100  # both squares must be light-to-mid grey (editors use white / light grey; dark themes mid / dark grey)
LEVEL_GAP = (10, 120)  # the two grey levels differ by this much (white 255 on grey 204 ...)
MIN_SQUARE, MAX_SQUARE = 4, 48  # square side in pixels
MATCH = 0.85  # share of the pixels that follow the checker rule
CORNERS_NEEDED = 2


def _runs(row: np.ndarray) -> list[int]:
    change = np.flatnonzero(np.diff(row.astype(np.int8))) + 1
    edges = np.concatenate(([0], change, [len(row)]))
    return list(np.diff(edges))


def _is_checker(block: np.ndarray) -> bool:
    """One corner window: two grey levels in a regular chequered pattern."""
    if block.shape[0] < 3 * MIN_SQUARE or block.shape[1] < 3 * MIN_SQUARE:
        return False
    hist = np.bincount((block // 8).ravel(), minlength=32)
    top = np.argsort(hist)[::-1][:2]
    if hist[top].sum() < 0.8 * block.size or hist[top].min() < 0.2 * block.size:
        return False  # not two dominant levels of about the same weight (a white studio background has one)
    lo, hi = sorted(int(t) * 8 + 4 for t in top)
    if lo < MIN_LEVEL or not LEVEL_GAP[0] <= hi - lo <= LEVEL_GAP[1]:
        return False
    mask = block >= (lo + hi) / 2
    runs = [r for y in range(0, block.shape[0], 7) for r in _runs(mask[y])[1:-1]]  # (the first / last run is cut by the window)
    if len(runs) < 6:
        return False
    k = int(np.median(runs))
    if not MIN_SQUARE <= k <= MAX_SQUARE or block.shape[0] <= 2 * k or block.shape[1] <= 2 * k:
        return False
    a, right, down, diag = mask[:-k, :-k], mask[:-k, k:], mask[k:, :-k], mask[k:, k:]
    return bool((a != right).mean() > MATCH and (a != down).mean() > MATCH and (a == diag).mean() > MATCH)


def has_fake_transparency(gray: np.ndarray) -> bool:
    """True when at least two corners of the picture show a checkerboard of two grey levels."""
    h, w = gray.shape
    if h < 2 * BLOCK // 2 or w < 2 * BLOCK // 2:
        return False
    b = min(BLOCK, h // 2, w // 2)
    corners = (gray[:b, :b], gray[:b, w - b:], gray[h - b:, :b], gray[h - b:, w - b:])
    return sum(_is_checker(c) for c in corners) >= CORNERS_NEEDED
