"""The one name a run searches with (R18a): the typed text made complete with the maker when the tables know the gun.

0.20.6: the search name is the MAKER plus the MODEL, every time. A short label ("M7", "M60", "K2") is never searched alone - in no query, the local-language ones included (the
M7 run searched plain "M7" and got trains, BMWs, the M7 Priest and bayonets). Guards: the brand is never repeated ("Colt M16", not "Colt Colt M16"), a catalogue maker (a state
plant or concern: Kalashnikov Concern, Izhevsk Mechanical Plant, Tula Arms Plant ...) is never put in front of a model (the "Kalashnikov pl-15" problem), and designations that
already carry their maker or designer (AK-74, PPSh-41, SVD ...) and the hand-made exceptions (PL-15, Mosin) keep their own names.

"g3" alone finds Gen 3 receivers and a jacket; "HK G3" finds the rifle. The origin lookup already knows the gun, so the planner asks for
`for_origin(typed, origin)` in every query (plain, site, view, detail, regional). Pure and offline; nothing here is shown in the window.
"""

from __future__ import annotations

import re
from functools import lru_cache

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
# state plants, concerns and design bureaus: the maker field of the table names them, but nobody types or writes them in front of a model
CATALOGUE_MAKERS = {"kalashnikov", "izhmash", "izhevsk", "tula", "tulamashzavod", "tsniitochmash", "tskib", "kbp", "degtyarev", "molot", "vyatskiye", "kovrov", "zavod", "obukhov",
                    "arsenal", "royal", "fegyver", "zastava", "swiss", "sig", "mauser", "birmingham", "manufacture"}
# a short typed label (letters, a number, a variant letter): "m7", "mp7", "k2", "g3", "pm"
BARE = re.compile(r"^[a-z]{1,3}\d{0,4}[a-z]{0,2}$")
# designations that carry their own maker / designer, and names that need a hand-made form: searched as they are (typed text normalised -> the name)
OWN_DESIGNATION = {"ak", "aks", "akm", "akms", "aku", "rpk", "rpg", "svd", "sks", "ppsh", "pps", "dp", "pkm", "pk", "vss", "val", "sv", "gp", "bk"}
EXCEPTIONS = {"mosin": "Mosin-Nagant M91/30", "mosin nagant": "Mosin-Nagant M91/30", "pl 15": "Lebedev PL-15", "pl15": "Lebedev PL-15"}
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


_TRAIL_BRACKET = re.compile(r"\s*\([^()]*\)\s*$")
_TRAIL_TYPE = re.compile(r"\s+(?:assault rifles?|battle rifles?|sniper rifles?|rifles?|pistols?|submachine guns?|light machine guns?|machine guns?|carbines?|shotguns?|revolvers?|guns?|pump[- ]action|semi[- ]automatic|automatic)\s*$", re.I)


_COUNTRY_WORDS = (
    "usa|us|uk|united states|united kingdom|england|scotland|germany|west germany|east germany|gdr|france|italy|spain|portugal|belgium|netherlands|luxembourg|switzerland|austria|"
    "sweden|norway|denmark|finland|iceland|ireland|poland|czechoslovakia|czech republic|czechia|slovakia|hungary|romania|bulgaria|serbia|yugoslavia|croatia|slovenia|bosnia and herzegovina|"
    "bosnia|macedonia|north macedonia|montenegro|albania|greece|turkey|cyprus|russia|ussr|soviet union|ukraine|belarus|lithuania|latvia|estonia|georgia|armenia|azerbaijan|kazakhstan|"
    "uzbekistan|israel|iran|iraq|egypt|syria|jordan|lebanon|saudi arabia|uae|libya|algeria|morocco|tunisia|sudan|ethiopia|south africa|rhodesia|nigeria|kenya|china|pr china|prc|taiwan|"
    "japan|south korea|north korea|korea|vietnam|north vietnam|thailand|philippines|indonesia|malaysia|singapore|india|pakistan|bangladesh|sri lanka|myanmar|australia|new zealand|canada|"
    "mexico|brazil|argentina|chile|colombia|peru|venezuela|cuba|nazi germany|third reich|austria-hungary|german empire|ottoman empire|russian empire|multinational|international")
_COUNTRIES = frozenset(_COUNTRY_WORDS.split("|"))


def _countries() -> frozenset[str]:
    """The words in brackets that end display labels of the table ("(Japan)", "(PR China)", "(USA)"): a country is cut off, "(3-K)" is part of a name."""
    return _COUNTRIES


def clean_label(name: str) -> str:
    """A display label of the table ("Howa Type 20 assault rifle (Japan)", "Remington 870DM pump action shotgun (USA)") is never searched as it stands: the
    country in brackets and the trailing kind of gun go ("Howa Type 20", "Remington 870DM"). Short names and names that would be left with one word are kept."""
    out = " ".join(name.split())
    m = _TRAIL_BRACKET.search(out)
    if not m or m.group(0).strip(" ()").casefold() not in _countries():
        return out  # no country in brackets: the name is the gun's real name ("Zastava M70 rifle" and "Zastava M70 pistol" are two guns)
    return strip_display(out)


def strip_display(name: str) -> str:
    """The name without its trailing bracket and kind of gun ("Howa Type 20 assault rifle (Japan)" -> "Howa Type 20"); the name itself when that would leave too little."""
    cut = _TRAIL_TYPE.sub("", _TRAIL_BRACKET.sub("", name))
    return cut if len(cut.split()) >= 2 and any(c.isdigit() for c in cut) else name


# Words for the TYPE of gun in the languages of the variant queries ("Strzelba KS-23", "Pistolet CZ 75", "Пистолет ТТ"): they are never part of a gun's name (0.24.1, notes V.1 / Y.2)
TYPE_WORDS = frozenset({
    "strzelba", "waffe", "pistolet", "karabin", "karabinek", "rewolwer", "bron", "pistole", "gewehr", "flinte", "revolver", "carabine", "fusil", "fucile", "pistola", "escopeta", "rifle", "pistol", "shotgun",
    "carbine", "zbran", "puska", "pistole", "brokovnice", "kulomet", "samopal", "пистолет", "ружье", "ружьё", "винтовка", "карабин", "автомат", "дробовик", "пулемет", "пулемёт", "револьвер",
    "пушка", "зброя", "рушниця", "пістолет", "кулемет",
})


def strip_type_words(text: str) -> str:
    """`text` without the words for a type of gun ("Strzelba Sajga" -> "sajga")."""
    return " ".join(w for w in normalise(text).split() if w not in TYPE_WORDS)


def _alike(a: str, b: str, level: float = 0.7) -> bool:
    from difflib import SequenceMatcher

    return len(a) >= 3 and len(b) >= 3 and SequenceMatcher(None, a, b).ratio() >= level


def respelling(variant: str, gun: str) -> bool:
    """A variant that only spells the gun's name another way (Azerbaijani "Sayqa-12" for "Saiga-12"): it also names a common word of its language, so it needs a gun word in the query."""
    v, g = [w for w in normalise(variant).split() if not w.isdigit()], [w for w in normalise(gun).split() if not w.isdigit()]
    return bool(v) and v != g and all(any(_alike(x, y, 0.55) for y in g) for x in v) and not set(v) <= set(g)


def lost_model(variant: str, gun: str) -> bool:
    """A variant name without any number while the gun's name has one is a maker + series only ("howa type" for "Howa Type 20"): it finds other products."""
    if not (any(c.isdigit() for c in gun) and not any(c.isdigit() for c in variant)):
        return False
    rest = strip_type_words(variant).split()  # the words that are left after the type word ("sajga"): still the gun's name, cut short, when they are alike the gun's words
    return set(normalise(variant).split()) <= set(normalise(gun).split()) or (bool(rest) and all(any(_alike(w, g) for g in normalise(gun).split() if not g.isdigit()) for w in rest))


def for_origin(typed: str, origin: Origin | None) -> str:
    """The name to search with. The typed text when nothing better is known (unknown names, attachments, makers typed already)."""
    typed = clean_label(typed)
    if not typed or origin is None or origin.source not in ("table", "attachment"):
        return typed
    tokens = normalise(typed).split()
    if not tokens:
        return typed
    if " ".join(tokens) in EXCEPTIONS:
        return origin_rules.with_variant(EXCEPTIONS[" ".join(tokens)], getattr(origin, "variant", ""), "en")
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
    own = normalise(names[0]).split() if names else []
    versions = [n for n in names if normalise(n).split()[:len(tokens)] == tokens and 1 <= len(normalise(n).split()) - len(tokens) <= 2
                and any(ch.isdigit() for tok in normalise(n).split()[len(tokens):] for ch in tok)]  # "FAMAS F1" (famas f 1), "FAMAS 5.56"
    if own == tokens and (len(tokens) > 1 or (tokens[0].isalpha() and len(tokens[0]) >= 5)) and versions:
        return typed  # (0.28) the typed text IS a family name ("FAMAS": F1, F2, FELIN ...): searched as typed, never as one version ("FAMAS F1")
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
    return with_maker(typed, tokens, origin, words)  # (a catalogue maker is never guessed: "Kalashnikov pl-15" found every Kalashnikov product; the table's own names or a `search` name decide)


def is_bare(name: str) -> bool:
    """A short label that is searched alone finds other things (0.20.6): \"PPSh\", \"M7\", \"K2\". Several words, or a longer name, are not bare."""
    tokens = normalise(name).split()
    return bool(tokens) and len(tokens) <= 2 and bool(BARE.match("".join(tokens)))


def with_maker(typed: str, tokens: list[str], origin: Origin, maker_words: set[str]) -> str:
    """A short typed label gets its maker in front (0.20.6): "m7" -> "SIG Sauer m7". Longer names, designations that carry their maker and catalogue makers stay as typed."""
    compact = "".join(tokens)
    if not BARE.match(compact) or tokens[0] in OWN_DESIGNATION or compact in OWN_DESIGNATION or tokens[0] in maker_words:
        return typed
    maker = short_maker(origin.manufacturer)
    mt = normalise(maker).split()
    if not mt or mt[0] in CATALOGUE_MAKERS and mt[0] != "sig" or set(mt) & set(tokens):
        return typed
    model = typed if any(c.isupper() for c in typed) else typed.upper()  # "m7" -> "M7"
    if len(tokens) == 2 and tokens[0].isalpha() and len(tokens[0]) <= 2 and tokens[1][:1].isdigit():
        model = "".join(model.split())  # "M 1911" -> "M1911" (the usual written form)
    return f"{maker} {model}"
