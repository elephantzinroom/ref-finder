"""Wear / condition search: find condition words in the query and plan queries for them.

"AR-15 oil" = a gun plus a condition; "gun oil" (a condition alone) = any gun. Words live in data/conditions.toml for every region
language. Without a condition word nothing here is used and the run is exactly as before. Pure and offline (tests need no network).
"""

from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "conditions.toml"
CJK = ("zh", "ja", "ko")  # no spaces between words: their terms match inside the text
SHORT_OK = {"rez", "pas", "ruß"}  # three-letter Latin words that are real condition words (cs rust, tr rust); other non-English words need 4+ letters
GENERIC_NOUNS = {"gun", "guns", "firearm", "firearms", "weapon", "weapons", "rifle", "rifles", "pistol", "pistols", "handgun"}
_TOKEN = re.compile(r"[\w]+(?:[-'’][\w]+)*", re.UNICODE)


@dataclass(frozen=True)
class Parsed:
    gun: str  # the gun part of the query ("" when only a condition was typed: any gun)
    conditions: tuple[str, ...]  # condition keys, in the order they were typed
    languages: tuple[str, ...] = ()  # languages the condition words were found in

    @property
    def any_gun(self) -> bool:
        return not self.gun


@lru_cache(maxsize=1)
def data() -> dict:
    with open(DATA, "rb") as fh:
        return tomllib.load(fh)


def keys() -> list[str]:
    return list(data()["conditions"]["order"])


def label(key: str) -> str:
    return data()["labels"].get(key, key)


@lru_cache(maxsize=1)
def _entries() -> list[tuple[str, bool, str, str]]:
    """(word, prefix?, language, condition), longest words first so phrases win over single words."""
    out = []
    for lang, table in data()["words"].items():
        for cond, words in table.items():
            for w in words:
                prefix = w.endswith("*")
                out.append((w.rstrip("*").lower(), prefix, lang, cond))
    return sorted(out, key=lambda e: -len(e[0]))


def _word_ok(word: str, lang: str) -> bool:
    """English and CJK words always count. Words in other scripts (Cyrillic, Hebrew, Georgian ...) count at any length. Other Latin-script
    words need 4+ letters (or an accented letter like the German 'öl', or be one of SHORT_OK) so that short ordinary words in the
    query are not mistaken for a condition."""
    if lang == "en" or lang in CJK or not re.search(r"[a-zA-ZÀ-ɏ]", word):
        return True
    return len(word) >= 4 or word in SHORT_OK or not word.isascii()


def parse(query: str) -> Parsed:
    """Split a query into (gun, conditions). A query without a condition word comes back unchanged with no conditions."""
    text = query.strip()
    low = text.lower()
    found: list[tuple[int, str, str]] = []  # (position, condition, language)
    spans: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in spans)

    for word, prefix, lang, cond in _entries():
        if not _word_ok(word, lang):
            continue
        if lang in CJK:
            start = low.find(word)
            if start >= 0 and free(start, start + len(word)):
                spans.append((start, start + len(word)))
                found.append((start, cond, lang))
            continue
        for m in re.finditer(rf"(?<![\w]){re.escape(word)}" + (r"[\w]*" if prefix else r"(?![\w])"), low):
            if free(m.start(), m.end()):
                spans.append((m.start(), m.end()))
                found.append((m.start(), cond, lang))
    if not found:
        return Parsed(text, ())
    found.sort()
    conds: list[str] = []
    langs: list[str] = []
    for _, cond, lang in found:
        if cond not in conds:
            conds.append(cond)
        if lang not in langs:
            langs.append(lang)
    rest = text
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    rest = re.sub(r"\s+", " ", rest).strip(" ,;:-")
    nouns = GENERIC_NOUNS | {g["noun"].lower() for g in data()["generic"].values()}
    if not rest or all(t.lower() in nouns for t in _TOKEN.findall(rest)):
        rest = ""  # a condition alone: any gun
    return Parsed(rest, tuple(conds), tuple(langs))


def gun_label(p: Parsed) -> str:
    """The gun name for CLIP prompts and folders."""
    return p.gun or "gun"


def is_auction(domain: str) -> bool:
    d = domain.lower().removeprefix("www.")
    return any(d == a or d.endswith("." + a) for a in data()["auction"]["domains"])


def _plain(term: str) -> str:
    return term.rstrip("*")


def terms(cond: str, lang: str, limit: int = 3) -> list[str]:
    """Search words for a condition in a language: English owner phrases for 'en', else the language's own whole words (a word with a
    wildcard is only used when the language has no other)."""
    d = data()
    if lang == "en":
        return list(d["owners"]["en"].get(cond, []))[:limit]
    words = d["words"].get(lang, {}).get(cond) or []
    whole = [w for w in words if not w.endswith("*")]
    return (whole or [_plain(w) for w in words])[:limit]


def generic(lang: str, name: str) -> str:
    g = data()["generic"].get(lang) or data()["generic"]["en"]
    return g.get(name, data()["generic"]["en"].get(name, ""))


def plan(gun_name: str, origin, sites, budget: int, regions_data: dict, conds: tuple[str, ...]):
    """Queries for a condition search: the gun's names (English and each region's own) combined with the words owners use for the
    condition, plus range-report / torture-test / maintenance pages and used-gun auctions. Never longer than `budget`."""
    from wrf import regions as R

    Query = R.Query
    budget = max(1, budget)
    noun = generic("en", "noun")
    name = gun_name or noun
    out: list[Query] = []

    def add(q) -> None:
        key = (q.text.lower(), q.site)
        if len(out) < budget and all((x.text.lower(), x.site) != key for x in out):
            out.append(q)

    if gun_name:
        add(Query(gun_name, kind="plain"))
    # English: the gun with each asked condition's owner phrases (round-robin over conditions)
    n_en = max(1, round(budget * 0.25))
    phrases = [terms(c, "en", 4) for c in conds]
    for i in range(max(len(p) for p in phrases)):
        for p in phrases:
            if i < len(p) and sum(1 for q in out if q.kind == "condition") < n_en:
                add(Query(f"{name} {p[i]}", kind="condition"))
    # English: range reports, torture tests, maintenance threads (1 to 3 of them), then used / surplus guns
    for kind_ in ("range", "torture", "maintenance")[: max(1, min(3, budget // 6))]:
        add(Query(f"{name} {generic('en', kind_)}", kind="condition"))
    if budget >= 4:
        add(Query(f"{name} {generic('en', 'used')}", kind="condition"))
    # auctions of surplus / used guns (their pictures also rank up in the wear section, sorter.py)
    for domain in data()["auction"]["domains"][: min(2, budget // 8)]:
        add(Query(name, site=domain, kind="site"))
    # regional: the gun's own name in each region's language + that language's condition words
    shares = regions_data.get("routing", {}).get(origin.bloc if origin else "both") or regions_data.get("routing", {}).get("both", [])
    shares = [(r, s) for r, s in shares if r in regions_data.get("regions", {})]
    shares = R.with_home(shares, R.home_region(origin, regions_data), regions_data)
    left = budget - len(out)
    slots = R.allocate(left, shares)
    cands: dict[str, list] = {}
    for r, _ in shares:
        region = regions_data["regions"][r]
        lang = region["langs"][0] if region.get("langs") else "en"
        local = R.local_name(gun_name, region, origin) if gun_name else generic(lang, "noun") or noun
        qs = []
        forms = [local] + ([hy] if (hy := R.hyphenated(local)) else [])  # 'АК74' and 'АК-74'
        for i in range(3):
            for c in conds:
                t = terms(c, lang, 3)
                if i < len(t):
                    qs.append(Query(f"{forms[i % len(forms)]} {t[i]}", language=lang, region=r, kind="condition"))
        for kind_ in ("range", "torture", "maintenance", "used"):
            w = generic(lang, kind_)
            if w:
                qs.append(Query(f"{local} {w}", language=lang, region=r, kind="condition"))
        cands[r] = qs
    depth = max((slots.get(r, 0) for r, _ in shares), default=0)
    for i in range(depth):
        for r, _ in shares:
            if i < slots.get(r, 0) and i < len(cands[r]):
                add(cands[r][i])
    # whatever is still free: more English phrases
    for p in phrases:
        for term in p:
            add(Query(f"{name} {term}", kind="condition"))
    return R.assign_engines(out[:budget], origin.bloc if origin else "both")
