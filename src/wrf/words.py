"""The word lists of the modules (cleanup step B4): `data/words_<module>.toml` holds the lists that used to be written out in `<module>.py`.

A module reads its file once, when it is imported: `_WORDS = words.load("spam")`, then `STRONG = tuple(_WORDS["strong"])`. The names in the module are the
old ones, with the old values in the old order, so nothing else changed. A list that the module joins into a search pattern holds pattern pieces
(`pistols?`, `пистолет\\w*`) in the order the pattern had.

The files are part of the app (never user files): a missing or broken one is an error at start, not something to carry on without.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

DATA = Path(__file__).parent / "data"


def load(module: str) -> dict:
    """The lists of one module, by name."""
    return tomllib.loads((DATA / f"words_{module}.toml").read_text(encoding="utf-8"))
