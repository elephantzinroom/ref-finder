"""Autocomplete for the search box (R19): suggestions from the app's own lists only (guns, their aliases and local-language names, attachments). No internet, instant.

Order: an exact match, then names that START with what was typed, then names that contain it as whole words; inside a tier the better-known gun first (R28 popularity).
Matching is by whole words, the last typed word may be unfinished: "g3" shows the HK G3 and G3A3 but never the G43; "mp5" shows MP5 and MP5K but never the MP40.
A typo is repaired only when NOTHING matches (at most 2 suggestions); a closest guess is never added next to real matches. No match at all: NOT_IN_LIST.
A gun with versions gets a line "<gun> (all models)" and one line per version (G3A3, G3SG/1, G3K, HK91 ...), taken from the gun's own list of names.
Each line says what it is: "Heckler & Koch G3 - rifle, Germany", "Aimpoint T-1 - optic, United States".
Picking a line searches its `run_as` name: the exact gun (and its maker, when the name carries it).
"""

from __future__ import annotations

from wrf import config

import threading
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from wrf import attachments, origin, rivals, variants

MAX_LINES = config.SUGGEST_MAX_LINES
MAX_VERSIONS = config.SUGGEST_MAX_VERSIONS
NAMES_PER_ENTRY = config.SUGGEST_NAMES_PER_ENTRY
TYPO_MIN = config.SUGGEST_TYPO_MIN
TYPO_MAX = config.SUGGEST_TYPO_MAX
NOT_IN_LIST = "Not in the list. Press Search to look it up anyway."
EXACT, STARTS, WORDS = 0, 1, 2
COUNTRIES = {
    "US": "United States", "RU": "Russia", "DE": "Germany", "SU": "Soviet Union", "IT": "Italy", "FR": "France", "AT": "Austria", "GB": "United Kingdom", "CN": "China",
    "CH": "Switzerland", "BE": "Belgium", "JP": "Japan", "PL": "Poland", "ES": "Spain", "BR": "Brazil", "FI": "Finland", "SE": "Sweden", "CS": "Czechoslovakia",
    "IL": "Israel", "CZ": "Czech Republic", "TR": "Turkey", "UA": "Ukraine", "YU": "Yugoslavia", "RS": "Serbia", "AR": "Argentina", "HR": "Croatia", "KR": "South Korea",
    "ZA": "South Africa", "HU": "Hungary", "DK": "Denmark", "IN": "India", "RO": "Romania", "AU": "Australia", "NO": "Norway", "TW": "Taiwan", "ID": "Indonesia",
    "SG": "Singapore", "MX": "Mexico", "CA": "Canada", "AM": "Armenia", "PH": "Philippines", "AZ": "Azerbaijan", "BG": "Bulgaria", "SK": "Slovakia", "BY": "Belarus",
    "DD": "East Germany", "IR": "Iran", "PT": "Portugal", "GR": "Greece", "PE": "Peru", "KP": "North Korea", "EE": "Estonia", "MM": "Myanmar", "VN": "Vietnam",
    "CL": "Chile", "CU": "Cuba", "TH": "Thailand", "MY": "Malaysia", "ME": "Montenegro", "CO": "Colombia", "SI": "Slovenia", "AF": "Afghanistan", "DO": "Dominican Republic",
    "NZ": "New Zealand", "LI": "Liechtenstein", "PK": "Pakistan", "GT": "Guatemala", "NL": "Netherlands", "KZ": "Kazakhstan", "GE": "Georgia", "LU": "Luxembourg",
    "LV": "Latvia", "AE": "United Arab Emirates", "BA": "Bosnia and Herzegovina", "UY": "Uruguay",
}
GUN_KINDS = {"pistol": "pistol", "rifle": "rifle", "smg": "submachine gun", "shotgun": "shotgun"}
ATTACHMENT_KINDS = {"optic": "optic", "suppressor": "suppressor", "mount": "mount", "muzzle": "muzzle device", "stock": "stock", "grip": "grip", "light": "light",
                    "laser": "laser", "bipod": "bipod"}


@dataclass(frozen=True)
class Suggestion:
    text: str  # the line as shown
    run_as: str  # what a search then looks for
    kind: str = "gun"  # gun | version | attachment
    q: str = ""  # the table id of the gun, when it has one


@dataclass(frozen=True)
class _Name:
    tokens: tuple[str, ...]
    entry: int
    rank: int  # 0 = the label


@lru_cache(maxsize=2)
def _index(attachment: bool):
    table = attachments.table() if attachment else origin.bundled_table()
    names: list[_Name] = []
    for i, entry in enumerate(table.entries):
        for rank, name in enumerate([*(entry.get("n") or [])[:NAMES_PER_ENTRY], *(entry.get("syn") or [])]):
            tokens = tuple(origin.normalise(name).split())
            if tokens:
                names.append(_Name(tokens, i, 0 if rank == 0 else 1))
        fam = None if attachment else variants.family_for((entry.get("n") or [""])[0])
        for var in (fam or {}).get("variants", []):  # the versions of a family (0.24) find the family's entry, so "cz 75 comp" offers the Compact
            for name in [var["name"], *var.get("aliases", [])]:
                tokens = tuple(origin.normalise(name).split())
                if tokens:
                    names.append(_Name(tokens, i, 1))
        for lang_name in (entry.get("l") or {}).values():  # local-language names (Cyrillic ...)
            tokens = tuple(origin.normalise(lang_name).split())
            if tokens:
                names.append(_Name(tokens, i, 1))
    return table, names


def _match(typed: tuple[str, ...], name: tuple[str, ...]) -> int | None:
    """EXACT / STARTS / WORDS, or None: whole words in order, the last typed word may be unfinished ("3" is the start of "3a", not of "43")."""
    n = len(typed)
    if n > len(name):
        return None
    for start in range(len(name) - n + 1):
        window = name[start:start + n]
        if all(a == b for a, b in zip(typed[:-1], window[:-1])) and window[-1].startswith(typed[-1]):
            if start == 0:
                return EXACT if len(name) == n and window[-1] == typed[-1] else STARTS
            return WORDS
    return None


def _kind_text(entry: dict, attachment: bool) -> str:
    if attachment:
        kind = ATTACHMENT_KINDS.get(entry.get("type", ""), entry.get("type", "attachment"))
    else:
        kind = GUN_KINDS.get(rivals.gun_type(entry["n"][0]) or "", "firearm")
    countries = entry.get("c") or entry.get("mc") or []
    country = COUNTRIES.get(countries[0], countries[0]) if countries else ""
    return f"{kind}, {country}" if country else kind


def versions_of(entry: dict) -> list[str]:
    """The gun's own other short Latin names that are real versions (G3A3, G3SG/1, G3K, HK91 ...): they carry a number that differs from the label's, and
    they are not the label again in another spelling (G17, G 17, Glock G17), a foreign word for the gun or a description."""
    label = origin.normalise(entry["n"][0]).split()
    core = "".join(label[-2:] if label[-1:] and label[-1].isdigit() else label[-1:])  # "g3", "mp5", "glock17": a version contains the gun's model code
    out: list[str] = []
    seen: set[tuple[str, ...]] = {tuple(label)}
    for name in entry.get("n", [])[1:NAMES_PER_ENTRY]:
        tokens = origin.normalise(name).split()
        if (not tokens or not name.isascii() or len(name) > 24 or tokens[-1:] == label[-1:] or tuple(tokens) in seen
                or core not in "".join(tokens) or not any(c.isdigit() for c in name) or any(t.isalpha() and len(t) >= 5 and t not in label for t in tokens)):
            continue
        seen.add(tuple(tokens))
        out.append(name)
    return sorted(out, key=len)[:MAX_VERSIONS]  # the short names are the real versions (G3A3, G3K), the long ones are other spellings


def _common_spelling(short: str, names: list[str]) -> str:
    """(0.26.1) The spelling of the short name that the gun's own names use most like the usual one: hyphenated when a name has the hyphen ("AA-12", not "AA12")."""
    if not short:
        return short
    same = [n for n in names if n.isascii() and origin.normalise(n) == origin.normalise(short)]
    hyphen = [n for n in same if "-" in n]
    return hyphen[0] if hyphen else (same[0] if same else short)


def _initials_of(short: str, label: str) -> bool:
    """The short name ("AA-12") is the label's initials plus a number ("Atchisson Assault Shotgun"), and not already inside the label."""
    s = origin.normalise(short).replace(" ", "")
    letters = "".join(c for c in s if c.isalpha())
    words = [w for w in origin.normalise(label).split() if w.isalpha() and w not in ("the", "of", "and")]
    initials = "".join(w[0] for w in words)
    return len(letters) >= 2 and initials.startswith(letters) and s not in origin.normalise(label).replace(" ", "")


def _lines(entry: dict, attachment: bool, tier: int, typed: tuple[str, ...]) -> list[Suggestion]:
    label = entry["n"][0]
    kind = _kind_text(entry, attachment)
    fam = None if attachment else variants.family_for(label)
    if fam is not None:  # a family with many versions (0.24, data/variants.json): the general entry first, then the versions
        out = [Suggestion(f"{fam['general']} - {kind}", fam["general"], "gun", entry.get("q", ""))]
        shown = fam["variants"] if tier == EXACT else [v for v in fam["variants"] if any(_match(typed, tuple(origin.normalise(n).split())) is not None for n in [v["name"], *v.get("aliases", [])])]
        return out + [Suggestion(f"    {v['name']} - {kind}", v["name"], "version", entry.get("q", "")) for v in shown]
    versions = [] if attachment else versions_of(entry)
    short = _common_spelling(entry.get("short", ""), [*entry.get("n", [])[:NAMES_PER_ENTRY], *entry.get("syn", [])])
    shown_label = f"{short} ({label})" if short and _initials_of(short, label) else label  # (0.26, A1) "AA-12 (Atchisson Assault Shotgun)"
    out = [Suggestion(f"{shown_label} (all models) - {kind}" if versions else f"{shown_label} - {kind}", label, "attachment" if attachment else "gun", entry.get("q", ""))]
    shown = versions if tier == EXACT else [v for v in versions if _match(typed, tuple(origin.normalise(v).split())) is not None]
    out += [Suggestion(f"    {v} - {kind}", v, "version", entry.get("q", "")) for v in shown]
    return out


def suggestions(typed_text: str, limit: int = MAX_LINES) -> list[Suggestion]:
    """The lines of the dropdown for what is typed (empty when nothing is typed or nothing matches; then the caller shows NOT_IN_LIST)."""
    typed = tuple(origin.normalise(typed_text).split())
    if not typed or (len(typed) == 1 and len(typed[0]) < 1):
        return []
    found: list[tuple[tuple, Suggestion | list[Suggestion]]] = []
    for attachment in (False, True):
        table, names = _index(attachment)
        best: dict[int, tuple[int, int]] = {}  # entry -> (tier, rank)
        for name in names:
            tier = _match(typed, name.tokens)
            if tier is not None and (name.entry not in best or (tier, name.rank) < best[name.entry]):
                best[name.entry] = (tier, name.rank)
        for i, (tier, rank) in best.items():
            entry = table.entries[i]
            pop = -(entry.get("p") or 0)
            found.append(((tier, 1 if attachment else 0, pop, rank, len(entry["n"][0])), (entry, attachment, tier)))
    if not found:
        return _typo_lines(typed)
    found.sort(key=lambda f: f[0])
    out: list[Suggestion] = []
    for _, (entry, attachment, tier) in found:
        out += _lines(entry, attachment, tier, typed)
        if len(out) >= limit:
            break
    return out[:limit]


def _typo_lines(typed: tuple[str, ...]) -> list[Suggestion]:
    """Nothing matches: at most TYPO_MAX guns whose name is very close to a mistyped single word / name of 4+ letters (kolibro -> Kolibri)."""
    key = " ".join(typed)
    if len(key) < 4:
        return []
    scored: dict[str, tuple[float, Suggestion]] = {}
    for attachment in (False, True):
        table, names = _index(attachment)
        for name in names:
            candidate = " ".join(name.tokens)
            if abs(len(candidate) - len(key)) > 2 or candidate[0] != key[0]:
                continue
            ratio = SequenceMatcher(None, key, candidate).ratio()
            if ratio >= TYPO_MIN:
                entry = table.entries[name.entry]
                label = entry["n"][0]
                if label not in scored or ratio > scored[label][0]:
                    scored[label] = (ratio, Suggestion(f"{label} - {_kind_text(entry, attachment)}", label, "attachment" if attachment else "gun", entry.get("q", "")))
    best = sorted(scored.values(), key=lambda t: -t[0])
    return [s for _, s in best[:TYPO_MAX]]


_WARM = threading.Lock()
READY = threading.Event()  # set when the warm-up has built the lists: until then the window does not ask for a dropdown (it would wait for them on the UI thread)


def warm() -> None:
    """(0.28) Load the gun table, the synonyms and the lists behind the dropdown in a background thread at start-up, so the first keystroke does not wait for them (it took about a second)."""
    def go() -> None:
        with _WARM:
            try:
                suggestions("gl")
                suggestions("holographic", limit=3)
            except Exception:  # a failed warm-up is not an error: the first keystroke loads what is missing
                pass
            READY.set()

    threading.Thread(target=go, name="suggest-warm", daemon=True).start()
