"""The one name a run searches with (R18a): the typed text made complete with the maker when the tables know the gun.

"g3" alone finds Gen 3 receivers and a jacket; "HK G3" finds the rifle. The origin lookup already knows the gun, so the planner asks for
`for_origin(typed, origin)` in every query (plain, site, view, detail, regional). Pure and offline; nothing here is shown in the window.
"""

from __future__ import annotations

import re

from wrf import makers, origin_rules
from wrf.origin import Origin, normalise

# the legal / long form of a maker -> the short form people type and websites use
SHORT_MAKER = {
    "heckler & koch": "HK", "heckler und koch": "HK", "h&k": "HK",
    "fabrique nationale de herstal": "FN", "fabrique nationale": "FN", "fn herstal": "FN",
    "ceska zbrojovka": "CZ", "česká zbrojovka": "CZ",
    "daewoo precision industries": "Daewoo",
}
_LEGAL = re.compile(r"\b(ges\.?\s?m\.?\s?b\.?\s?h\.?|gmbh|inc\.?|ltd\.?|llc|corporation|corp\.?|s\.?p\.?a\.?|a\.?s\.?|ag|co\.?|company|concern|plant|works)\b\.?", re.I)
_GENERIC = {"rifle", "pistol", "gun", "carbine", "revolver", "shotgun", "smg", "firearm", "machine", "submachine", "model", "the", "of"}


def shorten(name: str) -> str:
    """'Heckler & Koch G3' -> 'HK G3', 'Fabrique Nationale de Herstal FAL' -> 'FN FAL'; other names stay as they are."""
    out = name
    for long, short in sorted(SHORT_MAKER.items(), key=lambda kv: -len(kv[0])):
        out = re.sub(re.escape(long), short, out, flags=re.I)
    return " ".join(out.split())


def short_maker(manufacturer: str | None) -> str:
    """'Heckler & Koch GmbH' -> 'HK'; 'Glock Ges.m.b.H.' -> 'Glock'; '' when there is nothing usable."""
    if not manufacturer:
        return ""
    text = " ".join(_LEGAL.sub(" ", re.sub(r"\([^)]*\)", " ", manufacturer)).split())  # (a bracket is a brand or a licence note: "(Erika)" is another Pfannl pistol)
    text = shorten(text)
    return text if 0 < len(text.split()) <= 2 and text.isascii() else ""


def _prefixed(typed_tokens: list[str], name: str, maker_words: set[str] = frozenset()) -> bool:
    """`name` is the typed words with a MAKER in front: 'Daewoo K2' for 'K2'. The maker is one the makers table knows, or made of words of this gun's own
    manufacturer ('Walther PPK', 'FN FAL'). Another prefix ('MPi-AK-74', 'karabin Mosin') or anything after the typed words ('Glock 17L' is another
    model than 'Glock 17') does not count."""
    found = makers.find(name)
    if found is not None and found[1].split() == typed_tokens:
        return True
    toks = normalise(name).split()
    n = len(typed_tokens)
    return len(toks) > n and toks[-n:] == typed_tokens and set(toks[:-n]) <= maker_words


def _wider(typed_words: list[str], name: str) -> bool:
    """`name` is the typed words with more whole words INSIDE them: the typed text is a shortened form of a longer name of this gun ("FN 150" of "FN Browning 150").
    Words are the space-separated words as written ("G17" is not "17"; "G3A3" is not "G3"); the first and the last word are the typed ones (an addition at the
    start is a maker, handled by `_prefixed`; at the end it is another model: Glock 17L)."""
    words = name.casefold().split()
    n = len(typed_words)
    if len(words) <= n or n < 2 or words[0] != typed_words[0] or words[-1] != typed_words[-1] or len(words) - n > 3:
        return False
    it = iter(words)
    return all(t in it for t in typed_words) and not (set(words) - set(typed_words)) & _GENERIC


def for_origin(typed: str, origin: Origin | None) -> str:
    """The name to search with. The typed text when nothing better is known (unknown names, attachments, makers typed already)."""
    typed = " ".join(typed.split())
    if not typed or origin is None or origin.source not in ("table", "attachment"):
        return typed
    tokens = normalise(typed).split()
    if not tokens:
        return typed
    if origin.search:  # the entry says which name finds it ("search" in origins_extra.json: PL-15 -> "Lebedev PL-15"; a typed variant letter is kept: PL-15K)
        return origin_rules.with_variant(origin.search, origin.variant, "en")
    if origin.attachment and origin.attachment.get("search"):
        return origin.attachment["search"]  # the table says which name finds it ("search" in attachments.json: "Vortex AMG UH-1")
    if origin.attachment:  # an attachment: its full name from attachments.json ("UH-1" -> "Vortex UH-1"), the maker being the attachment's own
        maker_words = set(normalise(origin.attachment.get("m") or "").split())
        names = [n for n in origin.attachment.get("n", []) if n.isascii() and len(n) <= 40]
        found = [n for n in names if _prefixed(tokens, n, maker_words)]
        return min(found, key=lambda n: len(normalise(n).split())) if found else typed
    names = [n for n in (origin.names or []) if n.isascii() and len(n) <= 40 and "/" not in n]
    wider = [shorten(n) for n in names if _wider(typed.casefold().split(), n)]
    if wider:  # R29: "fn 150" is a short form of the gun's own longer name "FN Browning 150"
        return min(wider, key=lambda n: (len(normalise(n).split()), len(n)))
    maker = normalise(short_maker(origin.manufacturer) or "").split()
    long_maker = {t for t in normalise(origin.manufacturer or "").split() if len(t) > 2}
    words = set(long_maker) | {t for v in SHORT_MAKER.values() for t in normalise(v).split()} | set(maker)
    if makers.find(typed) or (maker and set(maker) <= set(tokens)) or (long_maker and long_maker & set(tokens)):
        return typed  # "Glock 17", "FN FAL", "Heckler & Koch G3": the maker is in it
    candidates = [shorten(n) for n in names if _prefixed(tokens, n, words)]
    if candidates:
        return min(candidates, key=lambda n: (len(normalise(n).split()), len(n)))  # the shortest: "HK G3" before "Heckler & Koch G3"
    for n in names[:3]:  # one word of a longer name ("mosin" -> "Mosin Nagant"): the first listed name that starts with the typed words
        toks = normalise(n).split()
        if len(toks) > len(tokens) and toks[: len(tokens)] == tokens and len(toks) <= 3 and not set(toks) & _GENERIC:
            return n
    return typed  # (no "<maker> <model>" guess: "Kalashnikov pl-15" found every Kalashnikov product; the table's own names or a `search` name decide)
