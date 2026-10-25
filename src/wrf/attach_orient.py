"""Which way an attachment on an attachment board points: front left or front right (W4). Never mirrors or rotates a picture.

Only two kinds of attachment have an end that can be told from a plain silhouette:
  * riflescopes: the objective bell (the wider end) is the front;
  * weapon lights: the head with the lens (the wider end) is the front.
Everything else (red dots, suppressors, lasers, grips, mounts ...) goes to "Other": no guess. The same silhouette cut-out as the gun boards is used
(orientation.py); the cue is the thickness of the two end windows. Labels are the gun boards' labels: the front on the left = "left", on the right = "right".
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from wrf import orientation

# Only modern riflescopes with a real objective bell. NOT the ACOG (its sloped sight housing is tallest at the REAR) and NOT the Soviet scopes (PSO-1, 1P29,
# POSP: the wide rubber eyecup makes the eyepiece the wider end): on the real boards the thickness cue pointed the wrong way for all of them (W4 real runs).
BELL = frozenset({  # attachments.json first names
    "Leupold Mark 4", "Leupold Mark 4 LR", "Leupold Mark 5HD", "Schmidt & Bender PM II", "Nightforce ATACR", "Nightforce NXS", "Kahles K318i",
    "Vortex Razor HD Gen II", "Hensoldt FF 4-16x56", "March Tactical 3-24x42",
})
END = 0.12  # each end window is this share of the silhouette's length
MIN_THICK = 0.12  # |end thickness difference| needed (scope objective bell against the eyepiece; light head against the tail cap)
MIN_ASPECT = 1.4  # a scope or light lying roughly horizontal is longer than tall (a scope with its mount below it is only about 1.5)
MAX_TILT = 30.0


def cue(scores) -> str:
    """"bell" (riflescope), "head" (weapon light) or "" (no end can be told: the picture goes to Other)."""
    if scores.attach == "light":
        return "head"
    return "bell" if scores.attach == "optic" and scores.attach_name in BELL else ""


def analyse(path: Path, what: str) -> orientation.Result:
    """Orientation of the attachment in `path`: front = the wider end. Label "other" with the reason when it is not clear."""
    import cv2

    try:
        mask, why = orientation.silhouette(Path(path))
    except Exception as exc:  # a broken file never stops a run
        return orientation.Result("other", why=f"unreadable ({type(exc).__name__})")
    if mask is None:
        return orientation.Result("other", why=why)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    if bw / bh < MIN_ASPECT:
        return orientation.Result("other", why=f"not lying horizontal (box {bw}x{bh})")
    m = cv2.moments(mask, binaryImage=True)
    tilt = abs(np.degrees(0.5 * np.arctan2(2 * m["mu11"], m["mu20"] - m["mu02"])))
    if tilt > MAX_TILT:
        return orientation.Result("other", why=f"tilted {tilt:.0f} degrees")
    cols = mask[y0:y1 + 1, x0:x1 + 1].sum(axis=0).astype(np.float64)
    q = max(2, int(bw * END))
    left_t, right_t = cols[:q].mean(), cols[-q:].mean()
    thick = float((right_t - left_t) / max(1.0, right_t + left_t))  # + : the right end is wider
    res = orientation.Result("other", thick, 0.0, 0.0)
    if abs(thick) < MIN_THICK:
        res.why = f"{what}: ends look alike (thickness {thick:+.2f})"
        return res
    res.label = "right" if thick > 0 else "left"
    res.confidence = float(min(abs(thick) / 0.25, 1.0))
    res.why = f"{what} (the wider end) at the {res.label}: thickness {thick:+.2f}"
    return res


def label_for(rec) -> orientation.Result:
    """The orientation of a Side-section record of an attachment board."""
    what = cue(rec.scores)
    if not what:
        return orientation.Result("other", why="no front end can be told from the outline for this kind of attachment")
    if rec.path is None:
        return orientation.Result("other", why="no picture file")
    return analyse(Path(rec.path), "objective bell" if what == "bell" else "lamp head")
