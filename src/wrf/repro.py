"""Reproductions of an antique gun (0.24.4): modern copies are real guns (or props) but not the original, so they leave the board and go to the extra folder.
Per gun, in data/repro.json: markers (lower case, matched as whole words in the picture's title / page / file-name text) keyed by the table entry's id. Guns without an entry are untouched."""

from __future__ import annotations

import json
from pathlib import Path

from wrf import origin
from wrf.models import ImageRecord
from wrf.rivals import candidate_text, normalise

FILE = Path(__file__).parent / "data" / "repro.json"


def markers(gun: str) -> set[str]:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    entry = origin.bundled_table().find(gun)
    return {normalise(m) for m in data.get("guns", {}).get(entry.get("q") if entry else "", [])}


def is_repro(r: ImageRecord, marks: set[str]) -> bool:
    padded = f" {normalise(candidate_text(r.candidate))} "
    return any(f" {m} " in padded for m in marks)


def split(board: dict[str, list[ImageRecord]], gun: str) -> tuple[dict[str, list[ImageRecord]], dict[str, list[ImageRecord]]]:
    """(the board without reproductions, {section: [reproductions for the extra folder]})."""
    marks = markers(gun)
    if not marks:
        return board, {}
    out: dict[str, list[ImageRecord]] = {}
    extra: dict[str, list[ImageRecord]] = {}
    for name, recs in board.items():
        out[name] = [r for r in recs if not is_repro(r, marks)]
        if len(out[name]) != len(recs):
            extra[name] = [r for r in recs if is_repro(r, marks)]
    return out, extra
