"""The left-to-right board layout (F3): every section is a COLUMN, side by side, with the pictures stacked inside it (pur.py draws the top-to-bottom one).

Same items as the vertical layout: a heading with the picture count above every column, the sub-headings (Left side / Right side / Other, wear
conditions, attachment groups) inside it, and the note under each manual page. Pictures keep their shape; they are scaled to the column width.
"""

from __future__ import annotations

from pathlib import Path

from wrf import pur
from wrf.models import ImageRecord

COLUMN_WIDTH = 750.0  # canvas units: every picture in a column is scaled to this width
COLUMN_GAP = 400.0  # between two columns


def layout(board: dict[str, list[ImageRecord]]) -> tuple[list[pur._Image], list[pur._Label], tuple[float, float]]:
    images: list[pur._Image] = []
    labels: list[pur._Label] = []
    pngs = pur.encode_all(board)
    x = 0.0
    tallest = 0.0
    for name in pur.SECTIONS:
        recs = board.get(name, [])
        if not recs:
            continue
        labels.append(pur._Label(f"{pur.SECTION_LABELS[name]} ({len(recs)})", x, 0.0))
        y = pur.LABEL_BAND
        sub = ""
        note = pur.NOTE_BAND if name in ("diagrams", "patents") else 0.0
        noted: set[str] = set()
        for rec in recs:
            tag = rec.placement.label if rec.placement else ""
            if tag and tag != sub:
                n = sum(1 for r in recs if r.placement and r.placement.label == tag)
                labels.append(pur._Label(f"{pur.heading(name, tag)} ({n})", x, y))
                y += pur.LABEL_BAND / 2
                sub = tag
            png, pw, ph = pngs[id(rec)]
            h = COLUMN_WIDTH * ph / pw
            if note and pur.wants_note(name, rec, noted):
                labels.append(pur._Label(pur.note_text(rec, COLUMN_WIDTH), x, y + h + 8, pur.NOTE_SCALE))
            images.append(pur._Image(png, x + COLUMN_WIDTH / 2, y + h / 2, COLUMN_WIDTH, h, pw, ph, pur.source_of(rec), rec.candidate.domain or ""))
            y += h + pur.GAP + note
        tallest = max(tallest, y - pur.GAP)
        x += COLUMN_WIDTH + COLUMN_GAP
    return images, labels, (max(0.0, x - COLUMN_GAP), tallest)
