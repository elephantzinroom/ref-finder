"""DEVELOPER-ONLY: build src/wrf/data/makers.json from the "m" (maker) field of origins.json plus data/makers_hand.json.

    python tools/build_makers.py

Automatic part: every distinct maker of origins.json with its country (the most common maker country of its guns), its full name without corporate words
("Colt's Manufacturing Company" -> "colt s manufacturing"), and its first word as an alias when that word is distinctive (4+ letters, not shared with a maker
of another country). Hand part: makers_hand.json (weakly covered countries, replica / mixed makers, short spellings), each with a "v" note.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wrf.origin import normalise  # noqa: E402

DATA = ROOT / "src" / "wrf" / "data"
CORPORATE = {"company", "corporation", "corp", "gmbh", "ag", "inc", "ltd", "co", "works", "factory", "ges", "m", "b", "h", "ab", "sa", "spa", "plc", "llc", "group",
             "limited", "manufacturing", "concern", "the", "and", "arms", "armory", "armoury", "industries", "industry", "plant", "weapon", "weapons", "firearms",
             "repeating", "werke", "fabrik", "zbrojovka", "uherský", "brod"}
GENERIC_FIRST = {"german", "royal", "state", "national", "united", "american", "british", "russian", "soviet", "chinese", "japanese", "swiss", "belgian", "czech",
                 "polish", "bulgarian", "romanian", "hungarian", "indian", "israel", "israeli", "turkish", "italian", "french", "spanish", "swedish", "norwegian",
                 "finnish", "austrian", "danish", "dutch", "yugoslav", "serbian", "croatian", "ordnance", "military", "imperial", "kaiserliche", "kongelige"}


def main() -> int:
    origins = json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"]
    countries: dict[str, Counter] = defaultdict(Counter)
    for e in origins:
        m = e.get("m")
        if m:
            countries[m].update(e.get("mc") or e.get("c") or [])
    makers: dict[str, dict] = {}
    first_word: dict[str, set[str]] = defaultdict(set)
    for name, cnt in countries.items():
        if not cnt:
            continue
        country = cnt.most_common(1)[0][0]
        words = [w for w in normalise(name).split() if w not in CORPORATE]
        core = " ".join(words)
        aliases = [core] if core and core != normalise(name) else []
        makers[name] = {"name": name, "country": country, "aliases": aliases, "kind": "firearms", "v": "origins.json 'm' field (Wikidata)"}
        if words and len(words[0]) >= 4 and words[0] not in GENERIC_FIRST and "," not in name:  # "Sturm, Ruger & Co.": the first word is a surname, not the name
            first_word[words[0]].add(name)
    for word, names in first_word.items():
        if len({makers[n]["country"] for n in names}) == 1:
            for n in names:
                makers[n]["aliases"].append(word)
        else:
            for n in names:  # the same first word in two countries: ambiguous, needs a model match
                makers[n]["ambiguous_word"] = word
    hand = json.loads((DATA / "makers_hand.json").read_text(encoding="utf-8"))
    out = [m for m in makers.values()]
    names = {normalise(m["name"]) for m in out}
    for h in hand["makers"]:
        if normalise(h["name"]) in names:  # a hand entry replaces the automatic one
            out = [m for m in out if normalise(m["name"]) != normalise(h["name"])]
        out.append(h)
    for m in out:
        m["aliases"] = sorted(dict.fromkeys(m.get("aliases", [])))
        m.pop("ambiguous_word", None)
    out.sort(key=lambda m: normalise(m["name"]))
    (DATA / "makers.json").write_text(json.dumps({"about": "built by tools/build_makers.py", "makers": out}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(len(out), "makers,", len(hand["makers"]), "by hand")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
