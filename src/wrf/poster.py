"""C&Rsenal gallery posters cut into their views (0.21.1).

A poster of the Arms Gallery (site_index.py, candidate source "poster") is a card: a banner with the gun's name on top, three or four photographs of ONE gun on a plain
background (left side, top, right side, three-quarter view) and a round badge in the bottom corner. Left whole it looks like a collage to every check. Here it is cut at the
full-width background bands between the photographs: the banner is dropped, each photograph becomes a picture of its own (source "poster-view", the poster's page address
and credit kept, the poster's file address plus "#view1" .. as its own address) and goes through the normal checks, sorting and ranking like any other picture; the
poster itself is not used. Two photographs that overlap in height (the right side and the three-quarter view) have no band between them and stay in one piece.
Nothing is repaired or painted over: the badge in the corner stays in the last piece.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image

from wrf import trace
from wrf.models import ImageRecord

BANNER = 0.12  # share of the poster's height taken by the banner (the name and year cartouche)
ROW_INK = 0.012  # a row is "background" when fewer than this share of its pixels differ from the background colour
INK_DISTANCE = 38  # grey levels away from the background that count as picture (the watermark text is fainter than this)
MIN_BAND = 4  # rows of background that make a cut
MIN_PIECE = 0.045  # a piece shorter than this share of the poster's height is not a photograph
MARGIN = 6  # rows of background kept above and below a piece


def pieces_of(gray: np.ndarray) -> list[tuple[int, int]]:
    """[(top row, bottom row)] of the photographs of a poster (grey picture), below the banner, cut at full-width bands of background."""
    h, w = gray.shape
    top = int(h * BANNER)
    body = gray[top:].astype(np.int16)
    bg = int(np.median(body[:, :max(2, w // 12)]))  # the background colour: the typical grey at the left edge
    ink = np.abs(body - bg) > INK_DISTANCE
    rows = ink.mean(axis=1) > ROW_INK
    out, start = [], None
    quiet = 0
    for y, busy in enumerate(rows):
        if busy:
            if start is None:
                start = y
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet >= MIN_BAND:
                out.append((start, y - quiet + 1))
                start, quiet = None, 0
    if start is not None:
        out.append((start, len(rows)))
    return [(top + a, top + b) for a, b in out if (b - a) >= h * MIN_PIECE]


def cut_file(path: Path) -> list[Path]:
    """Write each view of the poster at `path` next to it as <stem>_view1.png ... and return the files ([] when no view could be found)."""
    with Image.open(path) as im:
        im.load()
        rgb = im.convert("RGB")
    gray = np.asarray(rgb.convert("L"))
    h, w = gray.shape
    out = []
    for n, (a, b) in enumerate(pieces_of(gray), start=1):
        a, b = max(0, a - MARGIN), min(h, b + MARGIN)
        target = path.with_name(f"{path.stem}_view{n}.png")
        rgb.crop((0, a, w, b)).save(target, format="PNG")
        out.append(target)
    return out


def cut_records(records: list[ImageRecord]) -> tuple[list[ImageRecord], int]:
    """The records with every poster replaced by its views (a poster that cannot be cut is dropped: never shown as a collage). Returns (records, posters cut)."""
    out: list[ImageRecord] = []
    cut = 0
    for rec in records:
        if rec.candidate.source != "poster" or rec.path is None:
            out.append(rec)
            continue
        try:
            files = cut_file(Path(rec.path))
        except Exception as exc:  # a broken poster: this one only
            trace.current().log(f"poster not cut ({type(exc).__name__}): {rec.candidate.image_url}")
            continue
        if not files:
            trace.current().log(f"poster has no separate views: {rec.candidate.image_url}")
            continue
        cut += 1
        for n, f in enumerate(files, start=1):
            with Image.open(f) as im:
                w, h = im.size
            cand = replace(rec.candidate, image_url=f"{rec.candidate.image_url}#view{n}", source="poster-view", width=w, height=h)
            out.append(ImageRecord(cand, path=f, width=w, height=h))
    return out, cut
