"""Where does this gun come from? bundled table -> country -> bloc (eastern | western | both).

Fully offline (project rule: no runtime API calls, no keys/contact details). Order:
bundled origins table (src/wrf/data/origins.json, built from Wikidata by the developer-only
tools/build_origin_table.py and refreshed with app releases) -> alias list in regions.toml
-> Cyrillic text -> "both". Also returns the gun's names in ru/cs/de/pl for local-language
queries. Nothing here is user-facing.
"""

from __future__ import annotations

from wrf import config

import json
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from wrf import origin_pop, origin_rules

DATA_DIR = Path(__file__).parent / "data"
TABLE_FILE = DATA_DIR / "origins.json"
REGIONS_FILE = DATA_DIR / "regions.toml"
LANGS = ("ru", "cs", "de", "pl", "zh", "uk", "sr", "hr", "bg", "hu", "ro", "fi", "sv", "it", "fr", "es", "pt",
         "tr", "he", "ja", "ko", "ka", "hy", "az", "sr-cyrl")  # languages of the local gun names in origins.json
MAX_NGRAM = config.ORIGIN_MAX_NGRAM
_UKRAINIAN = re.compile(r"[іїєґІЇЄҐ]")  # letters only Ukrainian has (Russian: и ы э ё)
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_LETTER_DIGIT = re.compile(r"(?<=[^\W\d_])(?=\d)", re.UNICODE)  # between a letter and a following digit
GENERIC = {"gun", "guns", "rifle", "pistol", "revolver", "shotgun", "carbine", "machine", "model",
           "the", "a", "of", "and", "mk", "mark", "no", "type"}


@dataclass
class Origin:
    query: str
    bloc: str  # eastern | western | both
    country: str | None = None  # ISO-like code, e.g. SU, AT, CS
    manufacturer: str | None = None
    labels: dict[str, str] = field(default_factory=dict)  # lang -> local name (ru/cs/de/pl)
    source: str = "default"  # table | alias | maker | cyrillic | default
    wikidata_id: str | None = None
    variants: list[str] = field(default_factory=list)  # other names of the same gun (variants, spellings)
    variant: str = ""  # letters the typed name adds to the matched gun's name (SR-3M: "M"); kept in the local names and the queries
    corrected: str = ""  # the typed name with a typo repaired ("kolibro model 2" -> "kolibri model 2"); "" when nothing was repaired
    # design / introduction year from Wikidata (data/years.json); guns from before config.ERA_YEAR get era routing (G3)
    year: int | None = None
    attachment: dict | None = None  # the typed name is an attachment (PSO-1, Trijicon ACOG): its row of attachments.json (D4)
    # (0.27) the gun's official manual numbers ("TM 9-1005-222"): the Internet Archive add-on searches them
    manuals: list[str] = field(default_factory=list)
    # the table entry's own search name ("search" in origins_extra.json), when the generic rules would not find the right one
    search: str = ""
    # the matched table entry's own names (label first), for the search name (search_name.py)
    names: list[str] = field(default_factory=list)


# -- pure helpers --------------------------------------------------------------------

_SR = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш", ["a", "b", "v", "g", "d", "đ", "e", "ž", "z", "i", "j", "k", "l", "lj", "m", "n", "nj",
                                              "o", "p", "r", "s", "t", "ć", "u", "f", "h", "c", "č", "dž", "š"]))


def sr_latin(text: str) -> str:
    """Serbian Cyrillic -> Latin (Застава М70 -> Zastava M70). Other characters stay as they are."""
    out = []
    for ch in text:
        lat = _SR.get(ch.lower())
        out.append((lat.capitalize() if ch.isupper() else lat) if lat else ch)
    return "".join(out)


def has_ukrainian(text: str) -> bool:
    return bool(_UKRAINIAN.search(text))


def has_cyrillic(text: str) -> bool:
    return bool(_CYRILLIC.search(text))


_AMPERSAND = re.compile(r"(?<![^\W_])([^\W\d_])\s*[&+]\s*([^\W\d_])(?![^\W_])", re.UNICODE)  # one letter, & or +, one letter
_LOOKALIKE = str.maketrans("авсекмнортх", "abcekmhoptx")  # Cyrillic letters that look like Latin ones (А В С Е К М Н О Р Т Х)


def _lookalike(token: str, before: str = "", after: str = "") -> str:
    """(0.26) In a model CODE (a word with a digit: АА-12 written with Cyrillic letters, "МР9") the look-alike Cyrillic letters are the Latin ones; a word whose Cyrillic letters
    are not all look-alikes ("сайга12") stays as it is."""
    if token.isascii():
        return token
    if not any(c.isdigit() for c in token) and not (len(token) <= 4 and token.isalpha() and (any(c.isdigit() for c in after) or before.isdigit())):
        return token
    letters = [c for c in token if c.isalpha()]
    if all(c in "abcdefghijklmnopqrstuvwxyz" or c in "авсекмнортх" for c in letters):
        return token.translate(_LOOKALIKE)
    return token


def normalise(text: str, fold: bool = True) -> str:
    """casefold, accents folded, punctuation -> single spaces, a space between letters and a following number: 'AK-74M' and 'ak74m' -> 'ak 74m'."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    # a letter run joined to a number is the same name with or without the separator: ar15 = ar-15 = ar 15, ak74m = ak-74m, mp5 = mp-5, g36
    # = g-36
    folded = _AMPERSAND.sub(r'\1\2', folded)  # B&T = B+T = BT, H&K = HK
    toks = _TOKEN.findall(folded)
    if not fold:  # the script-sensitive form: Cyrillic АК-74 and Latin AK-74 stay two different spellings (the local-language queries)
        return " ".join(_LETTER_DIGIT.sub(" ", t) for t in toks)
    return " ".join(_LETTER_DIGIT.sub(" ", _lookalike(t, toks[i - 1] if i else "", toks[i + 1] if i + 1 < len(toks) else "")) for i, t in enumerate(toks))


def load_regions(path: Path | None = None) -> dict:
    with open(path or REGIONS_FILE, "rb") as fh:
        return tomllib.load(fh)


def bloc_for_country(code: str | None, regions: dict) -> str:
    """origin_to_bloc from regions.toml; anything not listed is western."""
    mapping = regions.get("origin_to_bloc", {})
    if code:
        for bloc in ("ukrainian", "eastern", "both"):
            if code.upper() in mapping.get(bloc, []):
                return bloc
    return "western"


def combine_blocs(blocs: list[str]) -> str:
    """Several countries of origin: one bloc if they agree, otherwise both."""
    unique = set(blocs)
    return unique.pop() if len(unique) == 1 else "both"


def from_alias(query: str, regions: dict) -> Origin | None:
    """Longest alias key contained in the query (case-insensitive)."""
    q = " ".join(query.casefold().split())
    best: tuple[str, dict] | None = None
    for key, value in regions.get("aliases", {}).items():
        if key in q and (best is None or len(key) > len(best[0])):
            best = (key, value)
    if best is None:
        return None
    value = best[1]
    code = value.get("origin")
    labels = {lang: value[lang] for lang in LANGS if lang in value}
    return Origin(query, bloc_for_country(code, regions), code, None, labels, "alias")


# -- the bundled table ---------------------------------------------------------------

class Table:
    """origins.json with a name index. Built once; lookups are dictionary hits."""

    def __init__(self, data: dict):
        self.entries: list[dict] = data.get("entries", [])
        self.by_name: dict[str, list[tuple[int, int]]] = {}  # name -> [(entry, rank)] rank 0 = label
        self.by_token: dict[str, set[int]] = {}
        self.by_prefix: dict[str, set[int]] = {}  # the first words of a label: "ash 12" -> ASh-12.7 (a unique one is a match)
        self._maker_words: set[str] | None = None
        # the end of a label without its maker: "heckler koch p 7" -> "p 7" (P7 finds the HK P7)
        self.by_suffix: dict[str, list[tuple[int, int]]] = {}
        for i, entry in enumerate(self.entries):
            raw = (entry.get("n") or [""])[0]
            label = [] if "/" in raw else normalise(raw).split()  # "SIG 510 / Stgw.57" is two names in one label, not maker + model
            for k in range(1, min(3, len(label))):  # only the maker (one or two words) is cut off
                tail = label[k:]
                if len(tail) >= 2 and tail[0].isalpha() and any(c.isdigit() for c in tail[-1]):
                    self.by_suffix.setdefault(" ".join(tail), []).append((i, 1))
            for rank, name in enumerate(entry.get("n", [])):
                key = normalise(name)
                if not key:
                    continue
                if rank < 3:
                    parts = key.split()
                    for k in range(2, len(parts)):
                        self.by_prefix.setdefault(" ".join(parts[:k]), set()).add(i)
                self.by_name.setdefault(key, []).append((i, min(rank, 1)))
                for tok in key.split():
                    if len(tok) >= 2 and tok not in GENERIC:
                        self.by_token.setdefault(tok, set()).add(i)

    @staticmethod
    def _quality(entry: dict, rank: int, gram: str = "") -> tuple:
        # label before alias; then the entry whose own label is closest to the words typed (an exact
        # model beats a family that merely lists the name as an alias: AK-74 must not take AK-47's
        # names); entries that carry an origin; more names = better documented
        names = entry.get("n", [])
        label = normalise(names[0]) if names else ""
        close = SequenceMatcher(None, gram, label).ratio() if gram and names else 0.0
        # the entry whose OWN label is exactly the typed name wins (Glock 36 for "Glock 36"); then the one whose label ends with it, only
        # the maker
        # in front ("Heckler & Koch G36" for "G36"): letter-digit joins make "g36" an alias of several guns, the typed name decides
        exact = 2 if gram and label == gram else 1 if gram and label.endswith(" " + gram) else 0
        # "preferred": the better-known gun of an ambiguous short name (Daewoo K2)
        return (exact, -rank, 1 if entry.get("preferred") else 0, round(close, 1), entry.get("p", 0), round(close, 3), 1 if entry.get("c") else 0, len(names))

    def find(self, query: str) -> dict | None:
        return self.find_corrected(query)[0]

    def find_corrected(self, query: str) -> tuple[dict | None, str]:
        """(entry, corrected query text): a mistyped distinctive word is repaired when the plain query finds nothing (kolibro -> kolibri)."""
        tokens = normalise(query).split()
        if not tokens:
            return None, ""
        entry = self._find_tokens(tokens)
        if entry is not None:
            return entry, ""
        fixed = origin_rules.typo_fix(self, tokens)
        if fixed:
            entry = self._find_tokens(fixed)
            if entry is not None:
                return entry, " ".join(fixed)
        from wrf import variants  # (2026-12-16) a version of a family the table has no name for ("M&P Shield Plus", "Tavor SAR"): the family's entry

        ctx = variants.resolve(query)
        if ctx is not None and normalise(ctx.family) != " ".join(tokens):
            entry = self._find_tokens(normalise(ctx.family).split())
            if entry is not None:
                return entry, ""
        return None, ""

    def hits(self, tokens: list[str]) -> list[tuple[int, int, str]]:
        """(entry, rank, name) of every entry that has the longest run of query words that is a known name (anywhere in the query). Empty = no name."""
        for size in range(min(len(tokens), MAX_NGRAM), 0, -1):
            hits: list[tuple[int, int, str]] = []
            for start in range(len(tokens) - size + 1):
                gram = tokens[start:start + size]
                # (a lone two-letter name like PM is allowed)
                if size == 1 and ((len(gram[0]) < 3 and len(tokens) > 1) or gram[0] in GENERIC or gram[0].isdigit()):
                    continue
                rest = origin_rules.leftover(tokens, gram)
                # "model 2" explains nothing about "kolibro": only a maker named in the query may stand in for the rest
                generic = origin_rules.is_generic_gram(gram) and bool(origin_rules.distinctive(rest))
                if origin_rules.maker_only_gram(self, gram, rest):
                    continue  # "glock 44x": the maker alone must not borrow the names of Glock 18C; the maker route takes it
                key = " ".join(gram)
                hits += [(i, r, key) for i, r in self.by_name.get(key, []) + self.by_suffix.get(key, [])
                         if origin_rules.maker_ok(self, self.entries[i], rest) and (not generic or origin_rules.maker_explains(self.entries[i], rest))]
            if hits:
                return hits
        return []

    def _find_tokens(self, tokens: list[str]) -> dict | None:
        # 1) the longest run of query words that is a known name (anywhere in the query)
        hits = self.hits(tokens)
        if hits:
            idx, _, _ = max(hits, key=lambda h: self._quality(self.entries[h[0]], h[1], h[2]))
            return self.entries[idx]
        # 1b) the typed words are the start of one gun's label (ash 12 -> ASh-12.7)
        got = origin_rules.prefix_match(self, tokens)
        if got is not None:
            return got
        # 1c) a model with variant letters (590A1 = 590 + A1): the same words without the letters after the number, when that is a known
        # name
        for k, tok in enumerate(tokens):
            m = re.fullmatch(r"(\d+)[a-z]+", tok)
            if m and k >= 1:
                phrase = tokens[:k] + [m.group(1)]
                # the WHOLE phrase must be a known name (SR-3 + M, Mossberg 590 + A1); "taurus g 2" is only the end of "taurus ct g2": the
                # G2C is not the G2 (R28: no guessing)
                got = [h for h in self.hits(phrase) if h[2] == " ".join(phrase)]
                if got:
                    idx, _, _ = max(got, key=lambda h: self._quality(self.entries[h[0]], h[1], h[2]))
                    return self.entries[idx]
        # (no closest-name guess any more, R28: an unknown name goes to the picker or is not found; a typo is repaired in find_corrected)
        return None


@lru_cache(maxsize=1)
def bundled_table() -> Table:
    try:
        return Table(origin_pop.settle_shared_aliases(origin_pop.merge_popularity(origin_rules.merge_years(origin_rules.merge_extra(json.loads(TABLE_FILE.read_text(encoding="utf-8")))))))
    except (OSError, ValueError):
        return Table({})  # no table shipped: aliases, Cyrillic and "both" still work


def pick_variants(query: str, entry: dict, limit: int = 4) -> list[str]:
    """Other Latin-script names of the matched gun that share a word with what was typed (vz. 58 -> Sa vz. 58, vz. 58 P)."""
    typed = set(normalise(query).split())
    seen = {normalise(query)}
    out: list[str] = []
    # (0.21.2) names that are searched as variants whatever was typed: "m7" also asks for the "SIG MCX Spear" it is
    for name in entry.get("also_search", []):
        if normalise(name) not in seen:
            seen.add(normalise(name))
            out.append(name)
    for name in entry.get("n", []):
        key = normalise(name)
        if (not key or key in seen or len(name) > 40 or has_cyrillic(name) or not name.isascii()
                or not (set(key.split()) & {t for t in typed if len(t) > 1 or t.isdigit()})):
            continue
        seen.add(key)
        out.append(name)
        if len(out) >= limit:
            break
    return out


def _from_entry(query: str, entry: dict, regions: dict) -> Origin:
    codes = entry.get("c") or entry.get("mc") or []
    bloc = combine_blocs([bloc_for_country(c, regions) for c in codes]) if codes else "both"
    return Origin(
        query=query,
        bloc=bloc,
        country=codes[0] if codes else None,
        manufacturer=entry.get("m"),
        labels={k: v for k, v in entry.get("l", {}).items() if k in LANGS},
        source="table",
        wikidata_id=entry.get("q"),
        variants=pick_variants(query, entry),
        year=entry.get("y"),
        names=list(entry.get("n", [])[:40]),
        search=entry.get("search", ""),
        manuals=list(entry.get("manuals", [])),
    )


# -- entry point ---------------------------------------------------------------------

def lookup(query: str, *, regions: dict | None = None, table: Table | None = None) -> Origin:
    """Decide the bloc for `query`. Pure and offline; never raises."""
    regions = regions if regions is not None else load_regions()
    table = table if table is not None else bundled_table()
    from wrf import attachments

    # a name, maker + name or a variant of one: a gun is never taken for an attachment
    att, att_variant = attachments.find_with_variant(query)
    if att is not None and (att.get("c") or att.get("mc")):
        got = _from_entry(query, att, regions)
        got.source, got.attachment, got.variant = "attachment", att, att_variant
        return got
    entry, corrected = table.find_corrected(query)
    if entry is None:  # (0.28) Cyrillic spellings of a maker (глок 19), then the same typo repair on the Latin words
        fixed = origin_rules.translit_fix(normalise(query).split())
        if fixed:
            entry, corrected = table.find_corrected(" ".join(fixed))
            corrected = corrected or (" ".join(fixed) if entry is not None else "")
    if corrected and attachments.maker_words() & set(normalise(query).split()):
        # "Zenitco PK-120": a typo repair (zenitco -> zenit) must not turn an attachment maker into a gun; the pre-check decides (D5)
        entry, corrected = None, ""
    if entry is not None and (entry.get("c") or entry.get("mc")):
        got = _from_entry(corrected or query, entry, regions)
        got.query, got.corrected = query, corrected
        got.variant = origin_rules.variant_suffix(normalise(corrected or query).split(), entry)
        if got.variant:
            got.labels = {lang: origin_rules.with_variant(text, got.variant, lang) for lang, text in got.labels.items()}
        return got
    alias = from_alias(query, regions)
    if alias:
        return alias
    from wrf import makers

    found = makers.find(corrected or query)  # "Canik TP9": not a gun the table knows, but the maker is
    if found:
        maker, _model = found
        return Origin(query, bloc_for_country(maker.country, regions), maker.country, maker.name, {}, "maker", None, [], corrected)
    if has_ukrainian(query):  # і ї є ґ: Ukrainian, not Russian (B6)
        return Origin(query, bloc_for_country("UA", regions), "UA", None, {}, "cyrillic-uk")
    if has_cyrillic(query):
        return Origin(query, "eastern", None, None, {}, "cyrillic")
    return Origin(query, "both", None, None, {}, "default")
