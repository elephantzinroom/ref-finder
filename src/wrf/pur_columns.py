"""The left-to-right board layout (F3): every section is a BLOCK, side by side (pur.py draws the top-to-bottom one).

R38: a block is no longer one endless column: its pictures wrap into rows of `per_row` (pur_blocks.py), the same rows as in the vertical layout, with the heading
(and the sub-headings) above them and the notes under the manual pages and patents. A Max board stays a grid of reasonable blocks.
"""

from __future__ import annotations

from wrf import pur, pur_blocks
from wrf.models import ImageRecord

COLUMN_GAP = 400.0  # between two blocks


def layout(board: dict[str, list[ImageRecord]], per_row: int = 8) -> tuple[list[pur._Image], list[pur._Label], tuple[float, float]]:
    images: list[pur._Image] = []
    labels: list[pur._Label] = []
    pngs = pur.encode_all(board)
    x = 0.0
    tallest = 0.0
    for name in pur.SECTIONS:
        recs = board.get(name, [])
        if not recs:
            continue
        im, lb, w, h = pur_blocks.section_block(name, recs, pngs, per_row, x, 0.0)
        images += im
        labels += lb
        tallest = max(tallest, h)
        x += w + COLUMN_GAP
    return images, labels, (max(0.0, x - COLUMN_GAP), tallest)
