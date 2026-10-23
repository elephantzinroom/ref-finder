"""Which way a side-view gun points: muzzle left or muzzle right (never mirrors or rotates a picture).

The gun is cut out of its background (the colour along the picture's border is the background), and two cues are read from the silhouette:
  * thickness: the muzzle end is thin and long (barrel), the other end is tall (stock, or grip and slide); mean column thickness of the two end quarters;
  * grip / magazine: the lowest part of the silhouette (grip, magazine) sits at the rear; its position along the gun.
Both cues must agree and be clear, the gun must lie roughly horizontal, and the background must be plain, otherwise the answer is "other" (the picture
stays exactly as it is). Muzzle left = the gun's RIGHT side is shown, muzzle right = its LEFT side.
Left-hand models (words in the title / address) are tagged and kept out of the left / right groups unless the search asked for them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LABELS = ("left", "right", "other", "left_hand")  # sort order inside the Side section
TEXT = {"left": "Left side", "right": "Right side", "other": "Other", "left_hand": "Other: left-hand models"}
LEFT_HAND = re.compile(
    r"(?<![^\W_])(?:left[\s\-_]?hand(?:ed)?|lefty|lh[\s\-_]?(?:model|version|rifle|variant)|linksh(?:ä|ae)nder\w*|linkshand\w*|links[\s\-_]?(?:ausf|version)\w*"
    r"|левш\w+|для\s+левш\w+|леворук\w+|gaucher\w*|zurdo\w*|mancino\w*|lev[ée]\s?(?:ruk|hand)\w*|leworęczn\w+|leworeczn\w+|levák\w*|levacky\w*)(?![^\W_])",
    re.IGNORECASE)
MAX_SIDE = 320  # the picture is looked at at this long side
MIN_ASPECT = 1.5  # silhouette box width / height: a gun lying roughly horizontal is long
MAX_TILT = 25.0  # degrees between the silhouette's long axis and the horizontal
MIN_FILL = 0.03  # silhouette area / picture area
MAX_FILL = 0.75
MIN_THICK = 0.12  # |thickness cue| needed
MIN_GRIP = 0.04  # |grip cue| needed (a rifle magazine sits near the middle of the silhouette: small but it must point the same way)
BORDER_STD = 15.0  # the border colour may vary this much (a plain background)


@dataclass
class Result:
    label: str  # left | right | other
    thick: float = 0.0  # + : the right end is thicker (stock / grip at the right: muzzle left)
    grip: float = 0.0  # + : the lowest part (grip / magazine) is on the right half
    confidence: float = 0.0
    why: str = ""


def asked_left_hand(gun_query: str) -> bool:
    return bool(LEFT_HAND.search(gun_query or ""))


def is_left_hand_model(*texts: str) -> bool:
    return any(LEFT_HAND.search(t or "") for t in texts)


def silhouette(path: Path) -> tuple[np.ndarray | None, str]:
    """(mask of the gun, "") or (None, why not)."""
    import cv2

    img = cv2.imread(str(path))
    if img is None:
        return None, "unreadable picture"
    h, w = img.shape[:2]
    k = MAX_SIDE / max(h, w)
    if k < 1:
        img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    b = max(2, min(h, w) // 40)
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    if float(np.mean(np.std(border, axis=0))) > BORDER_STD:
        return None, "busy background"
    dist = np.linalg.norm(lab - bg, axis=2)
    d8 = np.clip(dist * 2, 0, 255).astype(np.uint8)
    thr, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (d8 > max(thr, 40)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return None, "no gun found"
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    mask = (labels == big).astype(np.uint8)
    fill = mask.mean()
    if not MIN_FILL <= fill <= MAX_FILL:
        return None, f"silhouette covers {fill:.0%} of the picture"
    return mask, ""


def analyse(path: Path) -> Result:
    """Orientation of the gun in `path` (label "other" with the reason when it is not clear)."""
    import cv2

    try:
        mask, why = silhouette(Path(path))
    except Exception as exc:  # a broken file never stops a run
        return Result("other", why=f"unreadable ({type(exc).__name__})")
    if mask is None:
        return Result("other", why=why)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    if bw / bh < MIN_ASPECT:
        return Result("other", why=f"not lying horizontal (box {bw}x{bh})")
    m = cv2.moments(mask, binaryImage=True)
    tilt = abs(np.degrees(0.5 * np.arctan2(2 * m["mu11"], m["mu20"] - m["mu02"])))
    if tilt > MAX_TILT:
        return Result("other", why=f"tilted {tilt:.0f} degrees")
    cols = mask[y0:y1 + 1, x0:x1 + 1].sum(axis=0).astype(np.float64)
    q = max(2, bw // 4)
    left_t, right_t = cols[:q].mean(), cols[-q:].mean()
    thick = float((right_t - left_t) / max(1.0, right_t + left_t))
    lowest = np.array([np.nonzero(mask[y0:y1 + 1, x0 + i])[0].max() if mask[y0:y1 + 1, x0 + i].any() else 0 for i in range(bw)], dtype=np.float64)
    top = np.argsort(lowest)[-max(3, bw // 20):]
    grip = float((np.mean(top) / max(1, bw - 1) - 0.5) * 2)
    res = Result("other", thick, grip, 0.0)
    if abs(thick) < MIN_THICK or abs(grip) < MIN_GRIP:
        res.why = f"not clear (thickness {thick:+.2f}, grip {grip:+.2f})"
    elif (thick > 0) != (grip > 0):
        res.why = f"cues disagree (thickness {thick:+.2f}, grip {grip:+.2f}): bullpup, folded stock or a busy picture"
    else:
        res.label = "right" if thick > 0 else "left"
        res.confidence = float(min(abs(thick) / 0.4, 1.0) * 0.5 + min(abs(grip) / 0.6, 1.0) * 0.5)
        res.why = f"muzzle {'left' if thick > 0 else 'right'}: thickness {thick:+.2f}, grip {grip:+.2f}"
    return res


def label_for(rec, asked_left: bool = False) -> Result:
    """The orientation of a Side-section record, with left-hand models tagged. Pictures without a readable file are 'other'."""
    cand = rec.candidate
    if is_left_hand_model(cand.title, cand.page_url or "", cand.image_url) and not asked_left:
        return Result("left_hand", why="the title or page says left-hand model")
    if rec.path is None:
        return Result("other", why="no picture file")
    return analyse(Path(rec.path))
