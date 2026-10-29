"""One section of the board as a BLOCK of rows (R38): the pictures wrap into rows of `per_row` (Preferences: "Pictures per row", 8), every picture of a row has the same
height so the rows line up, and a heading with the picture count stays above its rows. Sub-headings (Right side / Left side / No side, wear conditions, attachment groups)
start a fresh row. Both board directions use it: pur.layout stacks the blocks top to bottom, pur_columns.layout puts them side by side (left to right)."""

from __future__ import annotations

from wrf.models import ImageRecord

DEFAULT_PER_ROW = 8
MIN_PER_ROW, MAX_PER_ROW = 3, 20


def section_block(name: str, recs: list[ImageRecord], pngs: dict, per_row: int, x0: float, y0: float):
    """(images, labels, width, height) of one section whose top-left corner is (x0, y0)."""
    from wrf import pur

    per_row = max(1, per_row)
    images, labels = [], []
    labels.append(pur._Label(f"{pur.SECTION_LABELS[name]} ({len(recs)})", x0, y0))
    y = y0 + pur.LABEL_BAND
    note = pur.NOTE_BAND if name in ("diagrams", "patents") else 0.0
    noted: set[str] = set()
    sub, in_row, x, widest = "", 0, 0.0, 0.0
    for rec in recs:
        tag = rec.placement.label if rec.placement else ""
        if tag and tag != sub:  # a new sub-label: its own small heading and a fresh row
            if in_row:
                y += pur.ROW_HEIGHT + pur.GAP + note
            n = sum(1 for r in recs if r.placement and r.placement.label == tag)
            labels.append(pur._Label(f"{pur.heading(name, tag)} ({n})", x0, y))
            y += pur.LABEL_BAND / 2
            sub, in_row, x = tag, 0, 0.0
        elif in_row >= per_row:  # the row is full
            y += pur.ROW_HEIGHT + pur.GAP + note
            in_row, x = 0, 0.0
        png, pw, ph = pngs[id(rec)]
        w = pur.ROW_HEIGHT * pw / ph  # the same height for every picture of a row
        if note and pur.wants_note(name, rec, noted):  # a manual page / a patent: its short note under it
            words = pur.note_text(rec, w)
            labels.append(pur._Label(words, pur.centred_x(x0 + x, w, words), y + pur.ROW_HEIGHT + 8, pur.NOTE_SCALE))
        images.append(pur._Image(png, x0 + x + w / 2, y + pur.ROW_HEIGHT / 2, w, pur.ROW_HEIGHT, pw, ph, pur.source_of(rec), pur.picture_name(rec)))
        x += w + pur.GAP
        in_row += 1
        widest = max(widest, x - pur.GAP)
    return images, labels, widest, y + pur.ROW_HEIGHT + note - y0
