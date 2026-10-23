"""Makers table (data/makers.json): maker -> country + the ways people write the name. Used when the typed name is not a gun the table knows ("Canik TP9").

Built by tools/build_makers.py from the "m" field of origins.json plus data/makers_hand.json (makers of weakly covered countries, each with a note of where it
was checked). Rules (D1): the maker must be the START of the query (whole words); a short code (FN, MKE, CZ ...) only counts when a model follows it; an ambiguous
maker (Arsenal: Bulgaria or Italy) is skipped; the country is only a hint (the normal bloc split stays), and the origin summary says "from maker Canik".
`kind` "replica" = a maker of replicas / blank guns only (blocked by name in regions.toml), "mixed" = real guns too (blocked only with blank / air words).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from wrf.origin import normalise

DATA = Path(__file__).parent / "data" / "makers.json"
SHORT_CODE = 3  # an alias this short (letters) needs a model after it


@dataclass(frozen=True)
class Maker:
    name: str
    country: str
    kind: str = "firearms"  # firearms | mixed | replica
    ambiguous: bool = False


@lru_cache(maxsize=1)
def _index() -> list[tuple[tuple[str, ...], Maker]]:
    try:
        data = json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for m in data.get("makers", []):
        maker = Maker(m["name"], m["country"], m.get("kind", "firearms"), bool(m.get("ambiguous")))
        for alias in [m["name"], *m.get("aliases", [])]:
            toks = tuple(normalise(alias).split())
            if toks:
                out.append((toks, maker))
    out.sort(key=lambda t: -len(t[0]))  # longer names first: "smith wesson" before "smith"
    return out


def find(query: str) -> tuple[Maker, str] | None:
    """(maker, the rest of the query = the model words) when the query starts with a maker's name; None otherwise."""
    tokens = normalise(query).split()
    for alias, maker in _index():
        if tuple(tokens[:len(alias)]) != alias:
            continue
        rest = tokens[len(alias):]
        if maker.ambiguous:
            continue
        if len("".join(alias)) <= SHORT_CODE and not any(any(c.isdigit() for c in t) for t in rest):
            continue  # a short code ("fn", "mke", "cz") must be followed by a model
        if maker.kind == "replica":
            continue  # a replica maker is not a source of real-gun pictures
        return maker, " ".join(rest)
    return None
