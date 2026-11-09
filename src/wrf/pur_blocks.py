"""One section of the board as a BLOCK (R38, 0.20.5): the section heading with the picture count, and the pictures under it.

Top to bottom (rows): the pictures wrap into rows of `per_row` (Preferences: "Pictures per row"), every picture of a row has the same height so the rows line up.
Left to right (columns): inside a section the pictures fill DOWNWARDS first, `per_row` of them (in this layout: per column), then wrap into a new column to the right;
every picture of a column has the same width. The sections stay side by side (pur_columns.py).
Sub-headings: only the Side profiles section has them for the sides - "Left side" first, then "Right side"; pictures with no clear side come
last, without a heading. In every other section the side only decides the ORDER (left, right, no clear side), in one block, with no heading. Other sub-headings (wear
conditions, attachment groups) stay. A sub-heading starts a fresh row (a fresh column)."""

from __future__ import annotations

from wrf.models import ImageRecord

DEFAULT_PER_ROW = 8
MIN_PER_ROW, MAX_PER_ROW = 2, 30
COLUMN_WIDTH_RATIO = 1.5  # the width of a column of the left-to-right layout, in row heights
MAX_PICTURE_HEIGHT_RATIO = 1.5  # a tall picture is scaled down to this many row heights


def heading_width(text: str) -> float:
    """The width a heading takes on the canvas (an estimate: pur_notes.CHAR_UNITS per character per unit of text scale)."""
    from wrf import pur, pur_notes

    return len(text) * pur_notes.CHAR_UNITS * pur.LABEL_SCALE


def sub_tag(name: str, rec: ImageRecord) -> tuple[str, bool]:
    """(the sub-label that starts a new row / column, whether it gets a heading). The side labels only count in the Side profiles section."""
    tag = rec.placement.label if rec.placement else ""
    if tag.startswith("side:"):
        if name != "side":
            return "", False
        return tag, tag in ("side:left", "side:right", "side:other")  # (0.26) a profile whose direction is unclear: a small third group "Side (direction unclear)"; left-hand models: at the end, no heading
    return tag, bool(tag)


def section_block(name: str, recs: list[ImageRecord], pngs: dict, per_row: int, x0: float, y0: float, columns: bool = False):
    """(images, labels, width, height) of one section whose top-left corner is (x0, y0)."""
    from wrf import pur

    per_row = max(1, per_row)
    images, labels = [], []
    labels.append(pur._Label(f"{pur.SECTION_LABELS[name]} ({len(recs)})", x0, y0))
    note = pur.NOTE_BAND if name in ("diagrams", "patents") else 0.0
    noted: set[str] = set()
    tags = [sub_tag(name, r) for r in recs]
    headed = any(h for _, h in tags)  # a section with sub-headings: every column starts below them, so the pictures line up
    top = y0 + pur.LABEL_BAND + (pur.LABEL_BAND / 2 if headed and columns else 0.0)
    col_w = pur.ROW_HEIGHT * COLUMN_WIDTH_RATIO
    max_h = pur.ROW_HEIGHT * MAX_PICTURE_HEIGHT_RATIO

    y = top  # rows: the top of the current row; columns: the next free y of the current column
    sub: str | None = None
    in_line, x, widest, tallest, col_x = 0, 0.0, 0.0, 0.0, 0.0
    for rec, (tag, heading) in zip(recs, tags):
        changed = tag != sub
        if in_line and (changed or in_line >= per_row):  # a new sub-label, or the row / column is full: a fresh row / column
            if columns:
                col_x += col_w + pur.GAP
                y = top
            else:
                y += pur.ROW_HEIGHT + pur.GAP + note
                x = 0.0
            in_line = 0
        if changed:
            sub = tag
            if heading:
                n = sum(1 for t, _ in tags if t == tag)
                if columns:
                    labels.append(pur._Label(f"{pur.heading(name, tag)} ({n})", x0 + col_x, y0 + pur.LABEL_BAND))
                else:
                    labels.append(pur._Label(f"{pur.heading(name, tag)} ({n})", x0, y))
                    y += pur.LABEL_BAND / 2
        png, pw, ph = pngs[id(rec)]
        if columns:
            h = min(col_w * ph / pw, max_h)
            w = h * pw / ph  # centred in its column
            cx = x0 + col_x + col_w / 2
            if note and pur.wants_note(name, rec, noted):
                words = pur.note_text(rec, w)
                labels.append(pur._Label(words, pur.centred_x(cx - w / 2, w, words), y + h + 8, pur.NOTE_SCALE))
            images.append(pur._Image(png, cx, y + h / 2, w, h, pw, ph, pur.source_of(rec), pur.picture_name(rec)))
            y += h + pur.GAP + note
            tallest = max(tallest, y - pur.GAP - y0)
            widest = col_x + col_w
        else:
            w = pur.ROW_HEIGHT * pw / ph  # the same height for every picture of a row
            if note and pur.wants_note(name, rec, noted):  # a manual page / a patent: its short note under it
                words = pur.note_text(rec, w)
                labels.append(pur._Label(words, pur.centred_x(x0 + x, w, words), y + pur.ROW_HEIGHT + 8, pur.NOTE_SCALE))
            images.append(pur._Image(png, x0 + x + w / 2, y + pur.ROW_HEIGHT / 2, w, pur.ROW_HEIGHT, pw, ph, pur.source_of(rec), pur.picture_name(rec)))
            x += w + pur.GAP
            widest = max(widest, x - pur.GAP)
        in_line += 1
    for lb in labels:  # a block is at least as wide as its headings (0.21.1): a section with one narrow picture must not run its heading into the next section
        if not lb.scale:
            widest = max(widest, lb.x - x0 + heading_width(lb.text))
    if columns:
        return images, labels, widest, tallest
    return images, labels, widest, y + pur.ROW_HEIGHT + note - y0
