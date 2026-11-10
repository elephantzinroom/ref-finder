"""Which way a gun points in a picture: muzzle RIGHT = the gun's RIGHT side is shown (the ejection port of an AR-15 is visible), muzzle LEFT = its LEFT side (R6).

A small classifier on the CLIP embeddings of the left and of the right half of the picture (data/side_model.json, trained by tools/train_side_model.py on 100 pictures
labelled by eye, each also as its own mirror image): d = CLIP(left half) - CLIP(right half), score = d . w; score > 0 = the muzzle points left, < 0 = right. A side is only
placed when |score| reaches the model's minimum; everything else is "No side" (the picture stays exactly as it is, never mirrored or rotated). Hold-out check: 89 % and 96 %
right on the clearly labelled pictures. Left-hand models (words in the title / address) are tagged and kept out of the left / right rows unless the search asked for them.
The old outline method is gone for guns; `silhouette` stays for the attachment boards (attach_orient.py).
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

LABELS = ("left", "right", "other", "left_hand")  # the order of the rows: muzzle left first, then muzzle right, then no clear side
TEXT = {"right": "Right side", "left": "Left side", "other": "Side (direction unclear)", "left_hand": "Other: left-hand models"}  # (0.26, A10: "other" is headed only in the Side section)
SECTIONS = ("side", "angles", "closeups", "disassembled", "wear")  # sections whose pictures are read for the side rows (wear: not in a condition search)
MODEL = Path(__file__).parent / "data" / "side_model.json"
MODEL_BOX = Path(__file__).parent / "data" / "side_model_box.json"  # (0.27) the same model trained on the gun's box (tools/train_side_model.py --use-box)
LEFT_HAND = re.compile(
    r"(?<![^\W_])(?:left[\s\-_]?hand(?:ed)?|lefty|lh[\s\-_]?(?:model|version|rifle|variant)|linksh(?:ä|ae)nder\w*|linkshand\w*|links[\s\-_]?(?:ausf|version)\w*"
    r"|левш\w+|для\s+левш\w+|леворук\w+|gaucher\w*|zurdo\w*|mancino\w*|lev[ée]\s?(?:ruk|hand)\w*|leworęczn\w+|leworeczn\w+|levák\w*|levacky\w*)(?![^\W_])",
    re.IGNORECASE)
MAX_SIDE = 320  # the picture is looked at at this long side (attachment outlines)
MIN_FILL = 0.03  # silhouette area / picture area
MAX_FILL = 0.75
BORDER_STD = 15.0  # the border colour may vary this much (a plain background)


@dataclass
class Result:
    label: str  # right | left | other | left_hand
    thick: float = 0.0  # gun boards: the model's score (+ = muzzle left); attachment boards: + = the right end is wider
    grip: float = 0.0
    confidence: float = 0.0
    why: str = ""


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


CROP_FORCE: bool | None = None  # tools/train_side_model.py --use-box sets it: the halves are read from the gun's box instead of the whole frame


def crop_on() -> bool:
    """(0.27) The halves are read from the gun's box (gun_box.py), not from the whole frame, with the model trained that way (data/side_model_box.json). Only when the detector is on
    (flag `gun_detector`, its model file there); otherwise exactly the 0.26.x check: whole frames, data/side_model.json."""
    from wrf import gun_box

    wanted = CROP_FORCE if CROP_FORCE is not None else MODEL_BOX.is_file()
    return bool(wanted) and gun_box.available()


def _file() -> str:
    return str(MODEL_BOX if crop_on() and MODEL_BOX.is_file() else MODEL)


def model() -> tuple[np.ndarray | None, float]:
    """(weights, minimum |score|) of data/side_model.json (or side_model_box.json with the detector on); (None, 0) when the file is missing (every picture is then "No side")."""
    d = _load(_file())
    try:
        return np.array(d["w"], dtype=np.float32), float(d.get("min_score", 0.3))
    except (KeyError, TypeError, ValueError):
        return None, 0.0


def section_minimums() -> dict[str, float]:
    """A stricter minimum |score| for a kind of picture ("section_min" of the model file: close-ups, where only part of the barrel shows)."""
    return {k: float(v) for k, v in (_load(_file()).get("section_min") or {}).items()}


def asked_left_hand(gun_query: str) -> bool:
    return bool(LEFT_HAND.search(gun_query or ""))


def is_left_hand_model(*texts: str) -> bool:
    return any(LEFT_HAND.search(t or "") for t in texts)


def silhouette(path: Path) -> tuple[np.ndarray | None, str]:
    """(mask of the gun, "") or (None, why not)."""
    import cv2

    from wrf import breadcrumb

    breadcrumb.mark(path)
    img = cv2.imread(str(path))
    if img is None:
        return None, "unreadable picture"
    h, w = img.shape[:2]
    k = MAX_SIDE / max(h, w)
    if k < 1:
        img = cv2.resize(img, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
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


def half_embeddings(paths: list[Path], flip: bool = False) -> list[tuple[np.ndarray, np.ndarray] | None]:
    """CLIP embeddings of the left and right half of each picture (None for a file that cannot be read); one CLIP pass for all. `flip`: of the picture's mirror image."""
    from PIL import Image, ImageOps

    from wrf import classify, gun_box

    crop = crop_on()
    out: list[tuple[np.ndarray, np.ndarray] | None] = [None] * len(paths)
    with tempfile.TemporaryDirectory() as tmp:
        crops, owners = [], []
        for n, path in enumerate(paths):
            try:
                with Image.open(path) as im:
                    im = im.convert("RGB")
                    if crop:
                        im = gun_box.crop(im, gun_box.detect_image(im))
                    if flip:
                        im = ImageOps.mirror(im)
                    width, height = im.size
                    for side, box in (("l", (0, 0, width // 2, height)), ("r", (width // 2, 0, width, height))):
                        f = Path(tmp) / f"{n}{side}.jpg"
                        im.crop(box).save(f, quality=90)
                        crops.append(str(f))
                owners.append(n)
            except Exception:
                continue
        if crops:
            emb = classify.encode_images(crops)
            for k, n in enumerate(owners):
                out[n] = (emb[2 * k], emb[2 * k + 1])
    return out


def scores_for(paths: list[Path]) -> list[float]:
    """The model's score of each picture (+ = the muzzle points left), from the CLIP embeddings of its two halves. 0.0 for a file that cannot be read."""
    w, _ = model()
    if w is None or not paths:
        return [0.0] * len(paths)
    return [0.0 if h is None else float((h[0] - h[1]) @ w) for h in half_embeddings(paths)]


MIRROR_BELOW = 1.2  # a picture the plain score reads this clearly needs no second look; weaker ones are read mirrored too
MIN_DIRECTION = 0.5  # (0.26, A10) below this the direction is not stated: the picture goes after Left and Right as "Side (direction unclear)"


def mirror_scores(paths: list[Path], scores: list[float]) -> list[float]:
    """(0.26, A10) The mirror test: the picture and its horizontal flip are both scored (the flip must read the opposite way); the score is the mean of the two, and 0.0 when
    they disagree on the side. A picture the plain score reads clearly (|score| >= MIRROR_BELOW) is not looked at twice."""
    w, _ = model()
    weak = [i for i, s in enumerate(scores) if abs(s) < MIRROR_BELOW]
    if w is None or not weak:
        return list(scores)
    out = list(scores)
    flipped = half_embeddings([paths[i] for i in weak], flip=True)
    for i, h in zip(weak, flipped):
        if h is None:
            out[i] = 0.0
            continue
        mirror = -float((h[0] - h[1]) @ w)  # the flip should read the opposite way, so its negative is this picture's score again
        out[i] = 0.0 if (scores[i] > 0) != (mirror > 0) else (scores[i] + mirror) / 2
    return out


def result_for(score: float, section: str | None = None) -> Result:
    _, minimum = model()
    minimum = max(minimum, MIN_DIRECTION)
    minimum = max(minimum, section_minimums().get(section or "", 0.0))  # (0.26: also in Side; a profile whose direction is not clear is said so)  # 0.20.5: the limit is for angled shots, close-ups and the other sections
    if abs(score) < minimum:
        return Result("other", score, 0.0, 0.0, f"no clear muzzle direction (score {score:+.2f}, needs {minimum:.2f})")
    label = "left" if score > 0 else "right"
    return Result(label, score, 0.0, float(min(abs(score) / 1.0, 1.0)), f"muzzle {label}: score {score:+.2f}")


def label_records(recs: list, asked_left: bool = False) -> list[Result]:
    """The orientation of each record (one CLIP pass over all the readable pictures). Left-hand models are tagged; a record without a file is "No side"."""
    out: list[Result | None] = [None] * len(recs)
    todo = []
    for n, rec in enumerate(recs):
        c = rec.candidate
        if is_left_hand_model(c.title, c.page_url or "", c.image_url) and not asked_left:
            out[n] = Result("left_hand", why="the title or page says left-hand model")
        elif rec.path is None:
            out[n] = Result("other", why="no picture file")
        else:
            todo.append(n)
    fresh = [n for n in todo if not recs[n].scores.side_read]
    got = dict(zip(fresh, scores_for([Path(recs[n].path) for n in fresh])))
    for n, sc in got.items():
        recs[n].scores.side_score, recs[n].scores.side_read = sc, True
    for n in todo:  # (a picture already read by the sorter keeps its score: no second CLIP pass)
        got.setdefault(n, recs[n].scores.side_score)
    mirrored = mirror_scores([Path(recs[n].path) for n in todo], [got[n] for n in todo])  # (0.26, A10) the direction is stated only when the picture and its mirror image agree
    got.update(dict(zip(todo, mirrored)))
    for n, sc in ((n, got[n]) for n in todo):
        out[n] = result_for(sc, recs[n].placement.section if recs[n].placement is not None else None)
    return out  # type: ignore[return-value]


def label_for(rec, asked_left: bool = False) -> Result:
    return label_records([rec], asked_left)[0]


def apply(recs: list, asked_left: bool = False) -> bool:
    """Set `scores.orient` (+ score / why) on every record; True when at least one side is decided."""
    decided = False
    for rec, res in zip(recs, label_records(recs, asked_left)):
        s = rec.scores
        s.orient, s.orient_thick, s.orient_grip, s.orient_conf, s.orient_why = res.label, res.thick, res.grip, res.confidence, res.why
        decided = decided or res.label in ("left", "right")
    return decided
