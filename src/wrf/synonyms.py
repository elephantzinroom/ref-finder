"""The other names of the guns (0.26, A1): data/synonyms.json, built by tools/build_synonyms.py from Wikidata aliases and Wikipedia redirects / language links.

`apply` adds them to the table entries as ordinary names right after the label, so they count everywhere a name counts: typing one finds the same gun, the name check, the
rival check and the reference match treat it as the gun's OWN name, and the autocomplete lists the gun under it. A synonym is only added when its model numbers fit the
gun: a single-model entry (all its numbered names share the same numbers, "AA-12" / "AA12" / "Auto Assault-12") takes a synonym with those numbers; a family entry (Glock)
takes none with other numbers (so "M14A1" never becomes a name of "M14" and "Glock 19" never of "Glock 17").
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).parent / "data" / "synonyms.json"
MAX_ADDED = 24  # per gun: the first ones (the short, common names) are searched first


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _digits(text: str) -> frozenset:
    return frozenset(re.findall(r"\d+", text))


def fits(synonym: str, names: list[str]) -> bool:
    """The synonym's numbers equal the numbers of one of the gun's own numbered names; a gun without any numbered name takes a synonym with none."""
    numbered = {_digits(n) for n in names if _digits(n)}
    mine = _digits(synonym)
    if not numbered:
        return not mine
    return bool(mine) and mine in numbered


def apply(entries: list[dict], data: dict | None = None) -> None:
    """Add the synonyms of `data` (default: the bundled file) to the entries (in place) and mark each gun's short name (entry["short"])."""
    data = load() if data is None else data
    syn, short = data.get("synonyms") or {}, data.get("short") or {}
    for e in entries:
        q = e.get("q")
        names = list(e.get("n", []))
        if q in syn:
            have = {re.sub(r"\W+", "", n.casefold()) for n in names}
            add = []
            for s in syn[q]:
                key = re.sub(r"\W+", "", s.casefold())
                if key and key not in have and fits(s, names[:40]):
                    have.add(key)
                    add.append(s)
            e["n"] = names[:1] + add[:MAX_ADDED] + names[1:]
        if q in short and fits(short[q], names[:40]):
            e["short"] = short[q]
