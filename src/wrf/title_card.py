"""Big printed titles on video thumbnails (R7b): "How to Field Strip a Glock 17" across the gun, "CZ 75" in yellow letters. Such a thumbnail is still a picture of the
gun (it is never removed) but it ranks after the clean ones. Only YouTube thumbnails are read (the OCR of the text reader, a fraction of a second each, at most MAX_READ
and BUDGET_SECONDS per run).

The measure: the share of the picture covered by LARGE text boxes (at least 7 % of the height) whose letters are saturated and bright (overlay text; the engraving on
a slide or the label of an ammunition box is grey / dark). Checked on 48 real thumbnails of the 0.18.0 panel boards: the 5 title thumbnails scored 0.098-0.32, the other
43 scored 0 (engraved text up to 0.12 of the picture scored 0 because it is not saturated).
"""

from __future__ import annotations

import time
from pathlib import Path

from wrf import config
from wrf.models import ImageRecord

MAX_READ = config.TITLE_CARD_MAX_READ
BUDGET_SECONDS = config.TITLE_CARD_BUDGET_SECONDS
MIN_BOX_HEIGHT = config.TITLE_CARD_MIN_BOX_HEIGHT
MIN_LETTER_COLOUR = config.TITLE_CARD_MIN_LETTER_COLOUR


def is_thumbnail(rec: ImageRecord) -> bool:
    from wrf.games import THUMBNAIL_HOSTS

    host = (rec.candidate.domain or "").lower()
    return any(host == d or host.endswith("." + d) for d in THUMBNAIL_HOSTS)


def coloured_text_share(boxes: list, height: int, width: int, letter_colour) -> float:
    """boxes: [(x0, y0, x1, y1, text, confidence)]; letter_colour(box) -> saturation x brightness of its letters. Share of the picture's area."""
    share = 0.0
    for x0, y0, x1, y1, text, conf in boxes:
        bh, bw = (y1 - y0) / height, (x1 - x0) / width
        if bh >= MIN_BOX_HEIGHT and conf >= 0.6 and len(text.strip()) >= 2 and letter_colour((x0, y0, x1, y1)) >= MIN_LETTER_COLOUR:
            share += bh * bw
    return share


def read_share(path: Path) -> float:
    """The coloured big-text share of one picture (0 when no reader is installed or the file cannot be read)."""
    from wrf import ocr_games

    engine = ocr_games._engine()
    if engine is None:
        return 0.0
    try:
        import cv2
        import numpy as np

        from wrf import breadcrumb

        breadcrumb.mark(path)
        img = cv2.imread(str(path))
        if img is None:
            return 0.0
        k = min(1.0, 1000 / max(img.shape[:2]))
        img = cv2.resize(img, (max(1, int(img.shape[1] * k)), max(1, int(img.shape[0] * k)))) if k < 1 else img
        h, w = img.shape[:2]
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        result, _ = engine(img)
        boxes = [(min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b), str(t), float(c)) for b, t, c in (result or [])]

        def colour(box) -> float:
            x0, y0, x1, y1 = (int(v) for v in box)
            reg = hsv[max(0, y0):y1, max(0, x0):x1]
            if reg.size == 0:
                return 0.0
            sv = (reg[..., 1].astype(float) / 255) * (reg[..., 2].astype(float) / 255)
            return float(np.sort(sv.ravel())[-max(1, sv.size // 8):].mean())

        return coloured_text_share(boxes, h, w, colour)
    except Exception:
        return 0.0


def score(records: list[ImageRecord], read=read_share) -> None:
    """`scores.title_card` for the YouTube thumbnails (most promising first is not needed: all are read until the budget is used)."""
    start = time.monotonic()
    n = 0
    for r in records:
        if r.path is None or not is_thumbnail(r):
            continue
        if n >= MAX_READ or time.monotonic() - start > BUDGET_SECONDS:
            break
        r.scores.title_card = read(Path(r.path))
        n += 1


def penalty(rec: ImageRecord) -> float:
    return -config.TITLE_CARD_PENALTY if rec.scores.title_card >= config.TITLE_CARD_MIN else 0.0
