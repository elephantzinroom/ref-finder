"""Rules that stop the origin table from matching the wrong gun (B4 / B5), and the hand-made additions to the table.

* A match made only of generic words ("model 2", "type 56 .." with other words around it) is not accepted while a distinctive word of the query stays
  unexplained: "kolibro model 2" is not Walther "Model 2". A typo is repaired first (kolibro -> kolibri); if the word still matches nothing, the name is unknown.
* A maker named in the query must agree with the matched entry: "HK G28" is not Glock 28.
* A unique prefix of a label is a match ("ash 12" -> ASh-12.7); two guns sharing the prefix are not (they go to the "Did you mean?" picker).
* src/wrf/data/origins_extra.json: guns added by hand (with a "v" note: where the country / maker was checked), names added to existing entries, entries dropped.
"""

from __future__ import annotations

import json
import re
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
    junk = [re.compile(p) for p in extra.get("drop_name_patterns", [])]  # slug-style names from web addresses ("walther p99 eng"): removed from every entry (R29)
    if junk:
        for e in entries:
            names = e.get("n", [])
            e["n"] = names[:1] + [n for n in names[1:] if not any(j.search(n) for j in junk)]
    for e in entries:
        patch = extra.get("patch", {}).get(e.get("q"))
        if patch:
            e["n"] = list(e.get("n", [])) + [n for n in patch.get("names", []) if n not in e.get("n", [])]
            if patch.get("label"):  # the entry's own label (first name): an English one where Wikidata has a foreign one
                e["n"] = [patch["label"]] + [n for n in e["n"] if n != patch["label"]]
            if patch.get("remove_names"):  # names that belong to another gun (R29 follow-up: "FN 150" on the Buck Mark, the rifle's name on the M70 pistol)
                e["n"] = [n for n in e["n"] if n not in patch["remove_names"]]
            for key, value in patch.items():
                if key not in ("names", "label", "remove_names"):  # m, c, mc, and the picker fields family / pick / run_as
                    e[key] = value
    entries += extra.get("entries", [])
    from wrf import synonyms

    synonyms.apply(entries)  # (0.26, A1) the gun's other common names, as its own names
    return {**data, "entries": fold_label_twins(entries)}


def fold_label_twins(entries: list[dict]) -> list[dict]:
    """A modernfirearms.net entry whose label is a display text ("Howa Type 20 assault rifle (Japan)") that is only ANOTHER entry's name with the kind of gun and the country
    added ("Howa Type 20", with its maker): it goes, (0.21.1: the autocomplete offered the display label, the run searched it
    and had no maker)."""
    from wrf.search_name import strip_display as clean_label

    def normalise(text: str) -> str:
        return " ".join(re.sub(r"[\W_]+", " ", text.casefold()).split())

    first: dict[str, list[dict]] = {}
    for e in entries:
        if not str(e.get("q", "")).startswith("MF:") and e.get("n"):
            for n in e["n"][:8]:
                lst = first.setdefault(normalise(n), [])
                if e not in lst:
                    lst.append(e)
    out = []
    for e in entries:
        names = e.get("n") or []
        found = first.get(normalise(clean_label(names[0])), []) if names and str(e.get("q", "")).startswith("MF:") and clean_label(names[0]) != names[0] else []
        twin = found[0] if len(found) == 1 else None  # only when exactly one entry has that name ("Zastava M70" is both a rifle and a pistol: no merge)
        if twin is None or twin is e:
            out.append(e)
            continue
        # (the folded entry's other names are NOT added to the real entry: its list carries junk aliases such as "howa type" that would make every Howa "ours")
    return out


def merge_years(data: dict, path: Path | None = None) -> dict:
    """data/years.json (tools/build_years.py, Wikidata inception / service entry / publication year) as `y` on the entries that have one; a hand
    entry's own `y` is kept."""
    try:
        years = json.loads((path or EXTRA_FILE.with_name("years.json")).read_text(encoding="utf-8")).get("years", {})
    except (OSError, ValueError):
        return data
    for e in data.get("entries", []):
        if "y" not in e and e.get("q") in years:
            e["y"] = years[e["q"]]
    return data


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
        if not (t.isalpha() and len(t) >= 4) or t in table.by_token or t in GENERIC_WORDS:
            continue
        short = len(t) == 4  # (0.28) a four-letter word ("glok") is repaired only to a MAKER the table knows ("glock"), and only when it is clearly that word
        best, score = None, (0.85 if short else TYPO_MIN) - 1e-9
        for known in (maker_words(table) if short else table.by_token):
            if known.isalpha() and len(known) >= 4 and known[0] == t[0] and abs(len(known) - len(t)) <= (1 if short else 2):
                s = SequenceMatcher(None, t, known).ratio()
                if s > score:
                    best, score = known, s
        if best:
            fixed[i], changed = best, True
    return fixed if changed else None


CYRILLIC_MAKERS = {  # (0.28) how Russian typists write a maker or gun name: "глок 19" is a Glock 19
    "глок": "glock", "кольт": "colt", "беретта": "beretta", "вальтер": "walther", "маузер": "mauser", "ругер": "ruger", "моссберг": "mossberg", "ремингтон": "remington",
    "винчестер": "winchester", "зауэр": "sauer", "сиг": "sig", "смит": "smith", "веблей": "webley", "браунинг": "browning", "ингрэм": "ingram", "узи": "uzi", "кларк": "clark",
    "макаров": "makarov", "токарев": "tokarev", "калашников": "kalashnikov", "мосин": "mosin", "драгунов": "dragunov", "стечкин": "stechkin", "ппш": "ppsh",
}


def translit_fix(tokens: list[str]) -> list[str] | None:
    """The query with Cyrillic maker / gun words written in Latin (глок 19 -> glock 19); None when no word is one of them."""
    out = [CYRILLIC_MAKERS.get(t, t) for t in tokens]
    return out if out != tokens else None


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


def maker_only_gram(table, gram: list[str], rest: list[str]) -> bool:
    """The matched words are just a maker (glock, colt) and the rest of the query holds a model number: the model is unknown, so no model is matched."""
    return all(t in maker_words(table) for t in gram) and any(any(c.isdigit() for c in t) for t in rest)


def maker_ok(table, entry: dict, rest: list[str]) -> bool:
    """A maker named in the unexplained part of the query must appear in the entry (its names or maker field)."""
    from wrf.origin import normalise

    makers = {MAKER_ABBREV.get(t, t) for t in rest if t in maker_words(table) or t in MAKER_ABBREV}
    if not makers:
        return True
    have = set(normalise(" ".join(entry.get("n", [])[:12]) + " " + (entry.get("m") or "")).split())
    return all(m in have for m in makers)


COMPANY_WORDS = {"arms", "firearms", "weapons", "weapon", "industries", "industry", "works", "company", "manufacturing", "armament", "armory", "defense", "defence", "systems", "group",
                 "corporation", "international", "nationale", "fabrique", "mannlicher"}  # the plain words of company names: "arms" in "Steyr Arms" names no gun


def maker_explains(entry: dict, rest: list[str]) -> bool:
    """Every distinctive word left over by a generic name ("walther" in "Walther Model 2") is the entry's own maker word, so the generic name is enough."""
    from wrf.origin import normalise

    have = set(normalise(entry.get("m") or "").split()) - COMPANY_WORDS
    return all(t in have for t in distinctive(rest))


def prefix_match(table, tokens: list[str]) -> dict | None:
    """The one entry whose label starts with the typed words ("ash 12" -> ASh-12.7); two entries = no match."""
    key = " ".join(tokens)
    found = table.by_prefix.get(key)
    if found and len(found) == 1 and len(tokens) >= 2:
        return table.entries[next(iter(found))]
    return None


# -- variants (B7): SR-3M is a variant of SR-3, AK-74M of AK-74, MP7A1 of MP7 ------------------------------------------------

_LATIN_TO_CYRILLIC = dict(zip("ABCEHKMOPTXY", "АВСЕНКМОРТХУ"))  # letters that look the same: the suffix of СР-3М, АК-74М, ВСС
CYRILLIC_LANGS = {"ru", "uk", "bg", "sr-cyrl", "sr"}
LATIN_LANGS = {"cs", "de", "pl", "hu", "ro", "fi", "sv", "it", "fr", "es", "pt", "tr", "hr", "az"}


def variant_suffix(typed: list[str], entry: dict) -> str:
    """The letters / digits the typed name adds to one of the entry's names ("sr 3m" vs "sr 3" -> "M"); "" when it is the entry's own name."""
    from wrf.origin import normalise

    joined = "".join(typed)
    names = [n for n in entry.get("n", [])[:14] if "".join(normalise(n).split())]
    if not names or "".join(normalise(names[0]).split()) == joined:
        return ""  # the typed name IS the gun's own label
    best = ""
    for name in names:
        key = "".join(normalise(name).split())
        rest = joined[len(key):]
        # the typed name continues a name that ends in a digit with a letter (SR-3 + M, MP7 + A1); "74" + "4x" would only continue a number
        if (len(key) >= 3 and key[-1].isdigit() and joined.startswith(key) and 1 <= len(rest) <= 3 and rest[0].isalpha() and rest.isalnum() and len(key) > len(best)):
            best = key
    return joined[len(best):].upper() if best else ""


def with_variant(label: str, suffix: str, lang: str) -> str:
    """The local label with the variant: "АК-74" + "M" -> "АК-74М" (a Cyrillic look-alike letter in Cyrillic languages), "MP7" + "A1" -> "MP7A1"."""
    import re

    if not suffix or lang not in CYRILLIC_LANGS | LATIN_LANGS | {"en"}:
        return label
    sfx = "".join(_LATIN_TO_CYRILLIC.get(c, c) for c in suffix) if lang in CYRILLIC_LANGS and re.search(r"[Ѐ-ӿ]", label) else suffix
    if label.upper().replace(" ", "").endswith(sfx.upper()) or re.search(r"\d+" + re.escape(sfx) + r"\b", label, re.IGNORECASE):
        return label  # already there
    m = re.search(r"\d+", label)
    if m:
        return label[:m.end()] + sfx + label[m.end():]
    words = label.split(" ")
    words[0] += sfx
    return " ".join(words)


def digits_explained(tokens: list[str], entry: dict) -> bool:
    """Every token with a digit in the query is, or is a letter-variant of, a token of one of the entry's names ("43x" ~ "43"). "99" is not "92", "43x" is not "18c": a maker match, not a model match."""
    from wrf.origin import normalise

    have = {t for n in entry.get("n", [])[:14] for t in normalise(n).split()}

    def same(t: str, u: str) -> bool:
        if t == u:
            return True
        short, long_ = sorted((t, u), key=len)
        return short.isdigit() and long_.startswith(short) and long_[len(short):][:1].isalpha()  # a letter continues the number (3 -> 3m, 590 -> 590a1); a digit would be another number

    for k, t in enumerate(tokens):
        if not any(c.isdigit() for c in t):
            continue
        if k and t.isdigit() and len(t) <= 2 and tokens[k - 1][-1:].isalpha() and any(c.isdigit() for c in tokens[k - 1]):
            continue  # "590a 1": the 1 belongs to the variant A1 (normalise splits letter and digit)
        if not any(same(t, u) for u in have):
            return False
    return True
