"""Read the text in render-like pictures and drop the ones that show a game title or studio (an "S.T.A.L.K.E.R. 2 / GSC Game World" logo bar).

Only pictures whose CLIP game / render score is at least config.OCR_GAME_MIN are read (a few per run): a normal photo of a real gun is never OCR'd.
The reader is RapidOCR (Apache-2.0, ONNX models, no torch) when it is installed; without it nothing is read and nothing is dropped. The words come from
regions.toml [blocked.games] (titles, studios, local names; ocr_words only count when read out of a picture).
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

from wrf import blocklist, config
from wrf.models import ImageRecord

MAX_READ = 25  # pictures read per run: the most render-like first
BUDGET_SECONDS = 25.0  # and no more than this much time (about a second per picture; the AK-74 check spent 165 s reading 40 pictures for nothing)
_CACHE: dict[str, str] = {}


@lru_cache(maxsize=1)
def _engine():
    try:
        from wrf import ort_tuning

        ort_tuning.apply()  # before the reader makes its sessions: no spinning worker threads (F5)
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except Exception:  # not installed / no model: the check is skipped, never an error
        return None


def read_text(path: Path) -> str:
    """The text found in the picture, joined by spaces ('' when nothing is read or no reader is installed)."""
    key = str(path)
    if key in _CACHE:
        return _CACHE[key]
    text = ""
    engine = _engine()
    if engine is not None:
        try:
            import cv2

            from wrf import breadcrumb

            breadcrumb.mark(key)
            img = cv2.imread(key)
            if img is not None:
                h, w = img.shape[:2]
                if max(h, w) > 1000:
                    k = 1000 / max(h, w)
                    img = cv2.resize(img, (max(1, int(w * k)), max(1, int(h * k))))
                result, _ = engine(img)
                text = " ".join(str(r[1]) for r in (result or []))
        except Exception:
            text = ""
    _CACHE[key] = text
    return text


def game_word(text: str, bl: blocklist.Blocklist | None = None) -> str | None:
    """The game title / studio word found in `text` (read from a picture), or None."""
    bl = bl or blocklist.load()
    flat = blocklist.squash(text)
    if not flat:
        return None
    for t in bl.game_squashed:
        if t in flat:
            return t
    for w in bl.ocr_words:
        if w and w in flat:
            return w
    low = text.casefold()
    for p in bl.game_terms:
        m = p.search(low)
        if m:
            return m.group(0)
    return None


def split(records: list[ImageRecord], read=read_text) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(kept, dropped): render-like pictures that show a game title or studio are dropped."""
    gone: list[ImageRecord] = []
    todo = sorted((r for r in records if r.path is not None and r.scores.game >= config.OCR_GAME_MIN), key=lambda r: -r.scores.game)[:MAX_READ]
    started = time.monotonic()
    for r in todo:
        if time.monotonic() - started > BUDGET_SECONDS:
            break
        word = game_word(read(Path(r.path)))
        if word:
            r.scores.game_text = word
            gone.append(r)
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
