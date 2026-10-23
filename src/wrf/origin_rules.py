"""Rules that stop the origin table from matching the wrong gun (B4 / B5), and the hand-made additions to the table.

* A match made only of generic words ("model 2", "type 56 .." with other words around it) is not accepted while a distinctive word of the query stays
  unexplained: "kolibro model 2" is not Walther "Model 2". A typo is repaired first (kolibro -> kolibri); if the word still matches nothing, the name is unknown.
* A maker named in the query must agree with the matched entry: "HK G28" is not Glock 28.
* A unique prefix of a label is a match ("ash 12" -> ASh-12.7); two guns sharing the prefix are not (they go to the "Did you mean?" picker).
* src/wrf/data/origins_extra.json: guns added by hand (with a "v" note: where the country / maker was checked), names added to existing entries, entries dropped.
"""

from __future__ import annotations

import json
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

EXTRA_FILE = Path(__file__).parent / "data" / "origins_extra.json"
GENERIC_WORDS = {"model", "type", "mk", "mark", "no", "mod", "m", "gun", "guns", "rifle", "pistol", "revolver", "shotgun", "carbine", "machine", "the", "a", "of",
                 "and", "gen", "series", "version", "variant", "ver", "pattern", "number", "army", "military", "original", "new", "old"}
# short maker spellings people type -> the word that stands in the table's labels
MAKER_ABBREV = {"hk": "heckler", "h&k": "heckler", "fn": "fn", "cz": "cz", "sig": "sig", "s&w": "smith", "bren": "bren", "kbp": "kbp", "izhmash": "izhmash"}
TYPO_MIN = 0.8  # similarity for repairing a typo in a word of the query
MIN_MAKER_LABELS = 3  # a word that starts at least this many labels is a maker word (glock, colt, walther, heckler ...)


def merge_extra(data: dict, path: Path | None = None) -> dict:
    """The table plus origins_extra.json: {"drop": [q ...], "patch": {q: {"names": [...], "m": ..., "c": [...]}}, "entries": [...]}."""
    try:
        extra = json.loads((path or EXTRA_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return data
    drop = set(extra.get("drop", []))
    entries = [e for e in data.get("entries", []) if e.get("q") not in drop]
    for e in entries:
        patch = extra.get("patch", {}).get(e.get("q"))
        if patch:
            e["n"] = list(e.get("n", [])) + [n for n in patch.get("names", []) if n not in e.get("n", [])]
            if patch.get("label"):  # the entry's own label (first name): an English one where Wikidata has a foreign one
                e["n"] = [patch["label"]] + [n for n in e["n"] if n != patch["label"]]
            for key, value in patch.items():
                if key not in ("names", "label"):  # m, c, mc, and the picker fields family / pick / run_as
                    e[key] = value
    entries += extra.get("entries", [])
    return {**data, "entries": entries}


def is_generic_gram(gram: list[str]) -> bool:
    """Only generic words and numbers ("model 2", "type 56", "mk 2", "m 2")."""
    return all(t in GENERIC_WORDS or t.isdigit() or (len(t) <= 2 and any(c.isdigit() for c in t)) for t in gram)


def distinctive(tokens: list[str]) -> list[str]:
    """Words that say WHICH gun: letters only, 4+ characters, not a generic word."""
    return [t for t in tokens if t.isalpha() and len(t) >= 4 and t not in GENERIC_WORDS]


def leftover(tokens: list[str], gram: list[str]) -> list[str]:
    rest = list(tokens)
    for t in gram:
        if t in rest:
            rest.remove(t)
    return rest


def typo_fix(table, tokens: list[str]) -> list[str] | None:
    """The query with a mistyped distinctive word replaced by the closest word the table knows (kolibro -> kolibri); None when nothing changed."""
    fixed, changed = list(tokens), False
    for i, t in enumerate(tokens):
        if not (t.isalpha() and len(t) >= 5) or t in table.by_token or t in GENERIC_WORDS:
            continue
        best, score = None, TYPO_MIN - 1e-9
        for known in table.by_token:
            if known.isalpha() and known[0] == t[0] and abs(len(known) - len(t)) <= 2:
                s = SequenceMatcher(None, t, known).ratio()
                if s > score:
                    best, score = known, s
        if best:
            fixed[i], changed = best, True
    return fixed if changed else None


def maker_words(table) -> set[str]:
    """Words that start many labels (glock, colt, walther, heckler, fn, cz ...): a maker named in a query."""
    if getattr(table, "_maker_words", None) is None:
        first = Counter()
        for e in table.entries:
            names = e.get("n") or [""]
            from wrf.origin import normalise

            toks = normalise(names[0]).split()
            if toks and toks[0].isalpha() and (len(toks[0]) >= 3 or toks[0] in ("fn", "cz")) and toks[0] not in GENERIC_WORDS:
                first[toks[0]] += 1
        table._maker_words = {w for w, n in first.items() if n >= MIN_MAKER_LABELS} | set(MAKER_ABBREV.values())
    return table._maker_words


def maker_ok(table, entry: dict, rest: list[str]) -> bool:
    """A maker named in the unexplained part of the query must appear in the entry (its names or maker field)."""
    from wrf.origin import normalise

    makers = {MAKER_ABBREV.get(t, t) for t in rest if t in maker_words(table) or t in MAKER_ABBREV}
    if not makers:
        return True
    have = set(normalise(" ".join(entry.get("n", [])[:12]) + " " + (entry.get("m") or "")).split())
    return all(m in have for m in makers)


def prefix_match(table, tokens: list[str]) -> dict | None:
    """The one entry whose label starts with the typed words ("ash 12" -> ASh-12.7); two entries = no match."""
    key = " ".join(tokens)
    found = table.by_prefix.get(key)
    if found and len(found) == 1 and len(tokens) >= 2:
        return table.entries[next(iter(found))]
    return None
