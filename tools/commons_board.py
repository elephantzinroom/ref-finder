r"""DEVELOPER-ONLY (0.24.1): a small PureRef board of the pictures that tools/commons_sample.py copied, every picture with a label under it (number, gun searched, section).

    python tools/commons_board.py [folder]      # default: tests/panel/commons_check; writes <folder>/commons_check.pur and prints its path

The label is the gun the board was searched for (not what the picture shows): the question to answer by eye is "is this the gun on the label?". Select a picture and press
Ctrl+Shift+O to open its Commons page."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import pur  # noqa: E402

COLUMNS = 6
CELL_W, CELL_H = 700.0, 640.0
BOX_W, BOX_H = 640.0, 480.0


def rows_of(folder: Path) -> list[dict]:
    out = []
    for line in (folder / "index.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and cells[0].isdigit():
            out.append({"n": int(cells[0]), "file": cells[1], "gun": cells[2], "section": cells[3], "title": cells[4], "page": cells[5]})
    return out


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "tests" / "panel" / "commons_check"
    images, labels = [], []
    for i, r in enumerate(rows_of(folder)):
        f = folder / r["file"]
        if not f.is_file():
            continue
        png, w, h = pur.to_png(f, 1600)
        k = min(BOX_W / w, BOX_H / h)
        col, row = i % COLUMNS, i // COLUMNS
        x0, y0 = col * CELL_W, row * CELL_H + pur.LABEL_BAND
        images.append(pur._Image(png, x0 + BOX_W / 2, y0 + BOX_H / 2, w * k, h * k, w, h, source=r["page"], name=f"{r['n']:02d} {r['gun']}"))
        text = f"{r['n']:02d}  {r['gun']}  ({r['section']})"
        labels.append(pur._Label(text, x0, y0 + BOX_H + 20, pur.NOTE_SCALE * 1.8))
    if not images:
        raise SystemExit("no pictures: run tools/commons_sample.py first")
    rows = (len(images) + COLUMNS - 1) // COLUMNS
    labels.insert(0, pur._Label("Commons pictures from test boards: is each one the gun on its label?", 0.0, 0.0, pur.NOTE_SCALE * 2.2))
    data = pur._build(images, labels, (COLUMNS * CELL_W, rows * CELL_H + pur.LABEL_BAND))
    target = folder / "commons_check.pur"
    target.write_bytes(data)
    print(target.resolve(), f"({len(images)} pictures, {len(data) / 1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
