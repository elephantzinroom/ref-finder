"""How well known each gun is (R28): the number of Wikipedia language articles about it (data/popularity.json, tools/build_popularity.py), and what it decides.

* `p` on every entry: the count of its Wikidata id or the highest count of the ids it was merged with (`q_alias`); a hand entry's own `p` is kept.
* The lookup's tie-break after an exact name match (origin.Table._quality) and the autocomplete order (R19): g3 offers the HK G3 before the HK32.
* A name that several guns list as an ALIAS stays only on the best-known one when that one is clearly better known (at least 3 times the articles of the
  runner-up and at least MIN_LEAD of them); otherwise it stays on both, and the "Did you mean?" picker asks (origin_pick). A gun's own label is never touched.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

POP_FILE = Path(__file__).parent / "data" / "popularity.json"
MIN_LEAD = 8  # articles the best-known gun must have at least
FACTOR = 3  # ... and times the runner-up's
ALIAS_NAMES = 12  # the first names of an entry that count (as in tools/audit_table.py)


def merge_popularity(data: dict, path: Path | None = None) -> dict:
    try:
        counts = json.loads((path or POP_FILE).read_text(encoding="utf-8")).get("popularity", {})
    except (OSError, ValueError):
        return data
    for e in data.get("entries", []):
        ids = [e.get("q", ""), *e.get("q_alias", [])]
        found = [counts[i] for i in ids if i in counts]
        if found and "p" not in e:
            e["p"] = max(found)
    return data


def settle_shared_aliases(data: dict) -> dict:
    """Remove an alias from the entries that are clearly less known than the entry that also lists it (see the module text). Returns the same dict."""
    entries = data.get("entries", [])
    norm = _normalise()
    owners: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(entries):
        names = e.get("n") or []
        label = norm(names[0]) if names else ""
        for n in names[1:ALIAS_NAMES]:
            key = norm(n)
            if key and key != label and i not in owners[key]:
                owners[key].append(i)
    for key, idx in owners.items():
        if len(idx) < 2:
            continue
        families = [entries[i].get("family") for i in idx if entries[i].get("family")]
        if len(families) != len(set(families)):
            continue  # two members of one family (Zastava M70 rifle / pistol): they are asked about, never settled by popularity
        ranked = sorted(idx, key=lambda i: -(entries[i].get("p") or 0))
        top, second = entries[ranked[0]].get("p") or 0, entries[ranked[1]].get("p") or 0
        if top >= MIN_LEAD and top >= FACTOR * second:
            for i in ranked[1:]:
                e = entries[i]
                e["n"] = e["n"][:1] + [n for n in e["n"][1:] if norm(n) != key]
    return data


def _normalise():
    from wrf.origin import normalise

    return normalise
