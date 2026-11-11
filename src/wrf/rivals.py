"""Guns that get mistaken for the searched gun, and a check of picture text against the names of other guns.

CLIP's "a photo of a real <gun> firearm" against generic negatives cannot tell a SPAS-12 from an HK MR762 (it scored 0.95), so the
searched gun is also scored AGAINST named rivals and must clearly win (`Scores.rival`). `pick` chooses the rivals: common guns of every
kind, the guns of the same type (guessed from the name), and guns of the same maker or sharing the model word. `names_other_gun`
drops a picture whose title / URL names a different gun from origins.json and does not name ours.
"""

from __future__ import annotations

import re
from difflib import get_close_matches
from functools import lru_cache

from wrf import config, origin, origin_rules, search_name, variants
from wrf.origin import normalise

COMMON = ["AR-15 rifle", "AK-47 rifle", "Glock 17 pistol", "Remington 870 pump-action shotgun", "M1911 pistol", "Mosin-Nagant rifle"]
TYPES = {
    "shotgun": (("shotgun", "spas", "benelli", "mossberg", "remington 870", "winchester 1897", "ithaca", "saiga 12", "ksg", "aa 12", "striker",
                 "m1014", "model 12", "browning auto 5", "stoeger", "beretta 1301", "m4 super 90"),
                ["Remington 870 pump-action shotgun", "Mossberg 500 pump-action shotgun", "Benelli M4 semi-automatic shotgun", "Franchi SPAS-15",
                 "Winchester Model 1897 trench shotgun", "Ithaca 37 pump shotgun", "Saiga-12 shotgun", "KelTec KSG shotgun",
                 "Browning Auto-5 shotgun", "double-barreled shotgun", "a generic pump-action shotgun"]),
    "pistol": (("pistol", "revolver", "glock", "m1911", "colt 1911", "hi power", "luger", "walther", "beretta 92", "sig sauer p", "makarov",
                "tokarev", "cz 75", "usp", "python", "smith wesson", "mauser c96", "tt 33", "browning"),
               ["Glock 17 pistol", "Colt M1911 pistol", "Beretta 92 pistol", "SIG Sauer P226 pistol", "Walther PPK pistol", "CZ 75 pistol",
                "Makarov PM pistol", "Tokarev TT-33 pistol", "Luger P08 pistol", "Smith & Wesson Model 29 revolver", "Colt Python revolver",
                "Browning Hi-Power pistol", "Heckler & Koch USP pistol"]),
    "smg": (("submachine", "smg", "mp5", "mp 5", "uzi", "thompson", "mp40", "mp 40", "ppsh", "sten", "m3 grease", "mac 10", "sterling", "skorpion"),
            ["Heckler & Koch MP5 submachine gun", "Uzi submachine gun", "Thompson submachine gun", "MP 40 submachine gun", "PPSh-41 submachine gun",
             "Sten submachine gun", "M3 Grease Gun", "MAC-10 submachine gun", "Skorpion vz. 61"]),
    "mg": (("machine gun", "mg 42", "mg 34", "m60", "pkm", "m249", "browning m2", "lewis gun", "vickers", "maxim", "dp 28", "bren"),
           ["MG 42 machine gun", "M60 machine gun", "PKM machine gun", "M249 SAW", "Browning M2 machine gun", "Lewis gun", "Bren gun"]),
    "bolt": (("bolt action", "mosin", "mauser 98", "kar98", "lee enfield", "springfield 1903", "model 70", "remington 700", "arisaka", "trapdoor",
              "springfield 1873", "carcano", "sniper", "svd", "dragunov"),
             ["Mosin-Nagant rifle", "Mauser Karabiner 98k", "Lee-Enfield rifle", "Springfield M1903 rifle", "Winchester Model 70 hunting rifle",
              "Remington 700 rifle", "Springfield Model 1873 trapdoor rifle", "Arisaka rifle", "Carcano rifle", "Dragunov SVD",
              "a scoped bolt-action rifle"]),
    "rifle": (("rifle", "carbine", "ak 47", "akm", "ak 74", "ar 15", "m16", "m4", "fal", "g3", "scar", "aug", "famas", "sks", "m14", "stgw",
               "sig 55", "sg 550", "sg 55", "sturmgewehr", "stg 44", "galil", "vz 58", "cetme", "mr762", "mr 762", "hk 416", "garand", "m1 carbine"),
              ["AR-15 rifle", "AK-47 rifle", "M16 rifle", "FN FAL rifle", "Heckler & Koch G3 rifle", "Heckler & Koch MR762 rifle", "M14 rifle",
               "SKS carbine", "StG 44", "Steyr AUG", "FAMAS", "SIG SG 550", "FN SCAR rifle", "Galil rifle", "M1 Garand", "AR-15 pistol"]),
}
# One-word gun names that are never part of another gun's title: a title naming one of them is that gun (an AR-15 board must not get a CETME sporter).
SINGLE_NAMES = {"cetme", "famas", "galil", "garand", "carcano", "arisaka", "mosin", "tavor", "minimi", "fnc", "vector", "scorpion"} - {"vector", "scorpion"}
# submachine guns that turn up on pages about the PPSh-41 and are not in the table under their short names (0.21.0; "sten" alone is Danish for "stone": only with a gun word)
SINGLE_NAMES |= {"thompson", "tommy gun", "uzi", "sten gun", "sten mk", "sten mk2", "sten mk3", "sten mk5", "sten smg", "pps 50", "pps50", "томпсон", "стен смг"}
MAX_RIVALS = 28


def _digits(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def _own_keys(entry: dict | None, gun: str) -> set[str]:
    """The typed name plus the entry's aliases of THIS model: an alias counts only when its numbers fit ours ('G17', 'AK-74M' for
    'AK-74'; not 'Glock 19' for 'Glock 17'), so a family entry cannot make its sibling models "ours"."""
    keys = {normalise(gun)}
    if entry:
        keys |= {normalise(n) for n in (entry.get("twin") or [])}  # the gun's other official names count whatever their numbers (M7 = MCX Spear)
        mine = _digits(gun)
        sets = {frozenset(_digits(n)) for n in entry.get("n", [])[:40] if _digits(n)}
        if len(sets) == 1:  # (0.26, A1) a single-model entry (AA-12 / AA12 / Auto Assault-12): typing its words-only name still counts its numbered names
            mine = mine | set(next(iter(sets)))
        for n in [*entry.get("n", [])[:30], *entry.get("syn", [])]:  # (0.26: the synonyms of data/synonyms.json)
            if _digits(n) <= mine and (mine or True):
                keys.add(normalise(n))
        keys |= {normalise(v) for v in (entry.get("l") or {}).values() if _digits(v) <= mine}
    return {k for k in keys if k and (len(k) >= 3 or _digits(k))}


def _is_ours(name: str, own: set[str]) -> bool:
    """A rival name that is our gun or a variant of it ('AK-74M' for 'AK-74') is not a rival. A bare brand alias ('glock') does not
    count: only names with a number or two words (or the typed name itself) name OUR model."""
    n = normalise(name)
    specific = {o for o in own if _digits(o) or " " in o} or own
    return bool(n) and any(n == o or (len(o) >= 4 and len(n) >= 4 and (o in n or n in o)) for o in specific)


def pick(gun: str, table: origin.Table | None = None) -> list[str]:
    """Rival names for `gun`: guns of OTHER types that get mistaken for it (a rifle photographed among shotguns). Same-type and same-family
    guns (SPAS-15 for SPAS-12) cannot be told apart by this small CLIP model; the name check (names_other_gun) handles those by their
    titles. Never our own gun or its variants; at most MAX_RIVALS."""
    table = table or origin.bundled_table()
    entry = table.find(gun)
    own = _own_keys(entry, gun)
    hay = normalise(" ".join([gun] + (entry.get("n", [])[:6] if entry else [])))
    kinds = [k for k, (words, _) in TYPES.items() if any(w in hay for w in words)]
    rivals: list[str] = []
    for kind, (_, names) in TYPES.items():
        if kind not in kinds:
            rivals += [n for n in names if "generic" not in n][:5]
    rivals += [n for n in COMMON if not any(n in TYPES[k][1] for k in kinds)]
    out: list[str] = []
    seen: set[str] = set()
    for r in rivals:
        key = normalise(r)
        if key not in seen and not _is_ours(r, own):
            seen.add(key)
            out.append(r)
    return out[:MAX_RIVALS]


COARSE = {"pistol": "pistol", "smg": "smg", "shotgun": "shotgun", "rifle": "rifle", "bolt": "rifle"}


def gun_type(gun: str, table: origin.Table | None = None) -> str | None:
    """pistol | rifle | smg | shotgun when the name says so unambiguously (machine guns, unknown names: None)."""
    table = table or origin.bundled_table()
    entry = table.find(gun)
    hay = normalise(" ".join([gun] + (entry.get("n", [])[:6] if entry else [])))
    if any(w in hay for w in ("cz 805", "bren 2")):
        return "rifle"  # (0.26: "CZ 805 BREN" holds the machine-gun word bren, but it is a rifle)
    kinds = {COARSE[k] for k, (words, _) in TYPES.items() if k in COARSE and any(w in hay for w in words)}
    if any(w in hay for w in TYPES["mg"][0]):
        return None
    return kinds.pop() if len(kinds) == 1 else None


def evidence_filter(records: list, gun: str, report=None):
    """None when plenty of the pictures name the gun (config.NAMED_ENOUGH or more): the normal rules apply. Otherwise the web has little on this gun
    (an unknown name, an obscure pistol): a function telling whether a picture's title / address names it, so that unnamed pictures (a S&W revolver on a
    Kolibri board) are not used to fill the board. `report.name_evidence` records which case it was."""
    nk = naming_keys(gun)
    strict = bool(getattr(nk, "need_word", False))  # a short-code gun (KS-23): only pictures that name it, however many do (0.24.2: the KS-23 board was 86 of 110 unnamed pictures)
    keys = KeySet(k for k in (set(nk) | {normalise(gun), *origin_rules.distinctive(normalise(gun).split())}) if k)
    keys.need_word = strict

    def named(r) -> bool:
        return names_ours(candidate_text(r.candidate), keys)

    count = sum(1 for r in records if named(r))
    if report is not None:
        report.named_pictures = count
    return None if count >= config.NAMED_ENOUGH and not strict else named


# ---- name check ---------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _index() -> dict[str, int]:
    """normalised gun name -> entry index, only names distinctive enough to be found in a title (5+ letters; with a space or a digit)."""
    idx: dict[str, int] = {}
    entries = origin.bundled_table().entries
    for labels_first in (True, False):  # a name is first given to the entry that has it as its main name (Glock 19 -> the Glock 19 entry)
        for i, e in enumerate(entries):
            names = e.get("n", [])[:40] + e.get("syn", [])
            for n in (names[:1] if labels_first else names):
                k = normalise(n)
                if len(k) >= 5 and (" " in k or any(c.isdigit() for c in k)) and k not in origin.GENERIC and not k.isdigit():
                    idx.setdefault(k, i)
    return idx


# The civilian (modern) AR-15 is not the military M16 / M4 family: M16, M16A1 / A2 / A4, XM16E1, M4, M4A1 ... (normalised text: "m 16a1", "m 4a1").
_M16_FAMILY = re.compile(r"(?:^| )(?:xm )?m (?:16|4)(?:a\d|e\d)?(?= |$)")
_NOT_MODERN = {"colt", "sp1", "sp 1", "armalite", "vintage", "m16", "xm16", "m4", "a1", "a2", "sporter", "1960s", "1964", "1950s", "military"}


TUBE_WORDS = ("rpg", "panzerfaust", "carl gustaf", "carl gustav", "bazooka", "rocket launcher", "recoilless", "m72", "at4", "at 4", "javelin", "stinger", "grenade launcher", "pzf", "spg 9", "nlaw", "law 80")


def is_tube_weapon(gun: str, table: origin.Table | None = None) -> bool:
    """A tube launcher (RPG-7, Carl Gustaf, Panzerfaust ...): its front / rear / top views need a surer score (sorter.decide)."""
    table = table or origin.bundled_table()
    entry = table.find(gun)
    hay = " " + " ".join(normalise(n) for n in [gun] + (entry.get("n", [])[:6] if entry else [])) + " "
    return any(f" {w} " in hay or (len(w) > 6 and w in hay) for w in TUBE_WORDS)


def is_modern_ar15(gun: str) -> bool:
    """The search is the civilian AR-15 ("AR-15", "ar15 rifle", "AR-15 build", "AR-15 lower"): not Colt / SP1 / ArmaLite / M16 / A1 / A2."""
    text = normalise(gun)
    toks = text.split()
    return "ar 15" in text and not any(w in toks or w in text for w in _NOT_MODERN)


_M4_FAMILY = re.compile(r"(?<![a-z0-9])(?:m\s?4(?:\s?a\s?1)?|mk\s?18|cqb-?r|m\s?1\s?carbine)(?![a-z0-9])", re.I)  # the M4 family and the M1 carbine: not on an M16 board (0.20.6)


def is_m16(gun: str) -> bool:
    toks = normalise(gun).split()
    return "m" in toks and "16" in toks or "m16" in toks


def _glued(toks: list[str]) -> list[str]:
    """A file name often glues the model onto a word ("PraugePPS-43-rs": 'praugepps 43'): the ends of a letters-only word followed by a number
    ("pps 43", "ps 43") are tried as names too."""
    out = []
    for a, b in zip(toks, toks[1:]):
        if a.isalpha() and len(a) > 3 and any(ch.isdigit() for ch in b):
            out += [f"{a[i:]} {b}" for i in range(1, len(a) - 2)]
    return out


CALIBRE_WORDS = {"acp", "auto", "lr", "nato", "mm", "win", "winchester", "rem", "remington", "mag", "magnum", "fury", "parabellum", "luger", "special", "spl", "spec", "x", "r",
                 "short", "long", "colt", "creedmoor", "blackout", "blk", "wsm", "swiss", "mauser", "para", "cal", "caliber", "calibre", "rimfire", "kurz", "makarov", "tokarev",
                 "grendel", "gauge", "ga", "cartridge", "round", "rounds", "ammo", "ammunition", "sp", "sig", "sauer", "express", "wby", "weatherby", "norma", "savage", "swedish"}
_CALIBRE_TOKEN = re.compile(r"\d+(?:mm|x\d*r?|in|cal|gr|grain)?")


def is_calibre(name: str) -> bool:
    """A cartridge name (".45 ACP", "9x19", "7.62x39", "5.56 NATO", ".277 Fury", "6.8x51", ".308 Winchester") is never a gun's name: it has a number and only calibre words."""
    toks = normalise(name).split()
    return bool(toks) and any(t[0].isdigit() for t in toks) and all(_CALIBRE_TOKEN.fullmatch(t) or t in CALIBRE_WORDS for t in toks)


def _suffixed(toks: list[str]) -> list[str]:
    """Model numbers with a letter on the end ("type 89f", "89r") also as the bare number's names ("type 89")."""
    out = []
    for a, b in zip(toks, toks[1:]):
        m = re.fullmatch(r"(\d+)[a-z]{1,2}", b)
        if m:
            out.append(f"{a} {m.group(1)}")
    return out


def _extends_ours(g: str, toks: list[str], own: set[str], twins: set[str] | None = None) -> bool:
    """The rival name `g` ('sig sauer mcx') is only the start or end of OUR longer name ('sig sauer mcx spear' for our 'sig mcx spear'): the words of our name that
    `g` lacks ('spear') stand right next to it in the text. Applies to every family: MCX inside MCX Spear, Glock inside Glock 17 Gen4, AK inside AK-74M."""
    gt = g.split()
    for o in own | (twins or set()):
        ot = o.split()
        extra = [t for t in ot if t not in gt]
        if not extra or len(extra) == len(ot) or len(set(ot) & set(gt)) < 1:
            continue
        n = len(gt)
        for i in range(len(toks) - n + 1):
            if toks[i:i + n] == gt and (toks[i + n:i + n + len(extra)] == extra or toks[max(0, i - len(extra)):i] == extra):
                return True
    return False


_ZASTAVA_CZ = re.compile(r"(?<![a-z0-9])(?:(?:crvena\s+)?zastava\s+cz[\s-]?\d+|cz[\s-]?99\d?|cz[\s-]?999\s*scorpion|crvena\s+zastava)(?![a-z0-9])", re.I)
_CESKA = re.compile(r"(?<![a-z0-9])(?:cz[\s-]?(?:75|82|83|85|52|50|2000|550|452|455|557|805|bren)\w*|ceska\s+zbrojovka|česká\s+zbrojovka|(?:sa\s)?vz\.?\s?58|(?:š|s)korpion)(?![a-z0-9])", re.I)


def _brand_rival(flat: str, entry: dict, own: set[str]) -> str | None:
    """(0.25) A new gun with few photos (Zastava M19): the maker's name plus ANOTHER model number (M70, M66, Z 10) names another gun of that maker. The entry's
    "brand_rivals" lists the maker words; text that names our own number is left alone."""
    brands = [normalise(b) for b in (entry.get("brand_rivals") or [])]
    padded = f" {flat} "
    if not entry.get("brand_models_alone") and not any(f" {b} " in padded for b in brands):  # (a new gun nobody else numbers like: "M70AB2.jpg" alone is another Zastava)
        return None
    if any(f" {o} " in padded for o in own if len(o) >= 4):
        return None  # ours is named too
    mine = {d for o in own for d in re.findall(r"\d+", o)}
    for m in re.finditer(r"(?<![a-z0-9])((?:[mz]|pap|papm|zpap|zpapm)) (\d{2,3})(?![0-9])", padded):
        if m.group(2) not in mine:
            return m.group(0)
    return None


def _listed_rival(plain: set[str], entry: dict, specific: set[str]) -> str | None:
    """(0.25) A rival the entry lists by name, found in the text. It wins when ours is not named, or when ours is only named by a shorter key INSIDE the rival
    ("silencerco omega" inside "silencerco omega 9k" on an Omega 36M board); a text naming our own model as well as the rival is kept."""
    explicit = {normalise(r) for r in (entry.get("rivals") or [])}
    found = sorted((g for g in plain if g in explicit), key=len, reverse=True)
    glued = [r for r in explicit if len(r) >= 7 and " " not in r and not _digits(r) and any(g.endswith(r) and g != r for g in plain if " " not in g)]
    found = sorted(set(found) | set(glued), key=len, reverse=True)  # (0.25.1) a one-word rival glued to a prefix: "DGTAMinigun.jpg"
    if not found:
        return None
    own_hits = [g for g in plain if g in specific]
    if entry.get("model_only_protects"):  # (Gatling 1874) a model number is part of our name: the bare words ("gatling gun") do not protect a text that names a listed rival
        own_hits = [g for g in own_hits if _digits(g)]
    if not own_hits or all(any(o in h for h in found) for o in own_hits):
        return found[0]
    return None


def names_other_gun(text: str, gun: str, table: origin.Table | None = None, *, glued: bool = False) -> str | None:
    """The name of another gun if `text` (title + URL words) names one and does NOT name ours; else None. `glued`: a picture's file name (see _glued)."""
    table = table or origin.bundled_table()
    toks = normalise(text).split()
    if not toks:
        return None
    entry = table.find(gun)
    own = _own_keys(entry, gun)
    grams = {" ".join(toks[i:i + n]) for n in (1, 2, 3, 4) for i in range(len(toks) - n + 1)}
    if glued:
        grams |= set(_glued(toks))
    grams |= set(_suffixed(toks))
    if entry is None:
        return None  # a name we do not know (an alias such as Stgw 57): cannot tell what is "another" gun, so nothing is dropped
    ctx = variants.resolve(gun)
    if ctx is not None and ctx.variant:  # a version of a family was typed (0.24): its own name keeps a picture, another version's name drops it, the family alone is judged as before
        vgrams = {" ".join(toks[i:i + n]) for n in range(1, 9) for i in range(len(toks) - n + 1)}  # (0.28.5) version names have up to 7 words ("CZ 75 No. 1,000,001")
        longer = [g for g in sorted(vgrams, key=len, reverse=True) if g in ctx.other_keys and any(k in g for k in ctx.own_keys)]  # another version's name that CONTAINS ours ("cz 75 compact shadow")
        if longer:
            return longer[0]
        if any(g in ctx.own_keys for g in vgrams):
            return None
        for g in sorted(vgrams, key=len, reverse=True):
            if g in ctx.other_keys:
                return g
    specific = {o for o in own if _digits(o) or " " in o}  # a bare brand ("glock") does not name OUR model
    plain = {" ".join(toks[i:i + n]) for n in (1, 2, 3, 4) for i in range(len(toks) - n + 1)}
    if hit := _listed_rival(plain, entry, specific):  # (0.24.4) a listed rival is judged on the words as written: "M1A" is not "M1" + suffix A
        return hit
    if hit := _brand_rival(normalise(text), entry, own):
        return hit
    if any(g in specific or any(o in g for o in specific if len(o) >= 4) for g in grams):
        return None  # ours is named too
    maker = normalise(entry.get("m") or "")
    if "zbrojovka" in maker and (hit := _ZASTAVA_CZ.search(text)):
        return hit.group(0).strip()  # (0.23, note T) Crvena Zastava's CZ 99 / CZ 999 are not Ceska zbrojovka guns
    if "zastava" in maker and (hit := _CESKA.search(text)):
        return hit.group(0).strip()  # ... and the other way round
    if is_m16(gun):
        hit = _M4_FAMILY.search(text)
        if hit:
            return hit.group(0).strip()
    if is_modern_ar15(gun):
        hit = _M16_FAMILY.search(" ".join(toks))
        if hit:
            return hit.group(0).strip()  # the military M16 / M4 family: its own searches, not the civilian AR-15's
    twins = {normalise(n) for n in (entry.get("twin") or [])}
    if twins and any(g in twins or any(t in g for t in twins if len(t) >= 4) for g in grams):
        return None  # the gun's other official name (M7 / XM7 / NGSW-R for the MCX Spear)
    for g in sorted(grams, key=len, reverse=True):  # the entry's own list of lookalikes of the same family (MCX Virtus, Rattler ... on the MCX Spear board)
        if any(g == normalise(r) for r in (entry.get("rivals") or [])):
            return g
    idx = _index()
    own_index = next((i for i, e in enumerate(table.entries) if e is entry), -1) if entry is not None else -1
    for g in sorted(grams, key=len, reverse=True):
        i = idx.get(g)
        if i is not None and i != own_index and not _is_ours(g, own) and not is_calibre(g) and not _extends_ours(g, toks, own, twins):
            return g
    for g in sorted(grams):  # one-word model names the index leaves out (a bare word is too generic for most guns)
        if g in SINGLE_NAMES and not any(g in o for o in own) and not is_calibre(g):
            return g
    for g in sorted(t for t in toks if len(t) >= 5 and t not in SINGLE_NAMES):  # R7: the same names misspelled or transposed (CEMTE for CETME, Mozin, Garrand)
        close = get_close_matches(g, SINGLE_NAMES, n=1, cutoff=0.8)
        if close and not any(close[0] in o for o in own):
            return close[0]
    return None


# ---- naming: does the text name OUR gun? ---------------------------------------------------------------------

_CYRILLIC = re.compile(r"[а-яё ]+")


def _without_type_words(keys: set[str], gun: str = "") -> set[str]:
    """Keys without the words for a TYPE of gun in any language ("strzelba mossberg 500" -> "mossberg 500", "pps 41 samopal" -> "pps 41"). What is left must still be a name:
    a model number, two or more words, or one long word that is not itself generic; otherwise the key goes ("samopal" alone, "pistole")."""
    out = set()
    for k in keys:
        words = k.split()
        if not any(w in search_name.TYPE_WORDS for w in words):
            out.add(k)
            continue
        rest = [w for w in words if w not in search_name.TYPE_WORDS]
        left = " ".join(rest)
        if _digits(gun) and not _digits(left):  # "strzelba sajga" names every Saiga, not the Saiga-12 (0.24.1, note Y.2)
            continue
        if left and (_digits(left) or len(rest) >= 2 or (len(left) >= 5 and left not in origin.GENERIC)):
            out.add(left)
    return out


def naming_keys(gun: str, table: origin.Table | None = None) -> set[str]:
    """Normalised names that count as naming OUR gun in a title or URL: the typed name, the aliases of this model (own numbers only),
    and its names in the other languages (origins labels / variants)."""
    table = table or origin.bundled_table()
    entry = table.find(gun)
    keys = set(_own_keys(entry, gun))
    where = origin.lookup(gun)
    mine = _digits(gun)
    for text in list(where.labels.values()) + list(where.variants) + [search_name.for_origin(where.corrected or gun, where)]:  # (the search name: "HK G3")
        if _digits(text) <= mine:
            keys.add(normalise(text))
    own3 = {k for k in _own_keys(entry, gun) if len(k) == 3 and " " not in k}  # (0.24.4) a 3-letter name of the gun itself (AKM, FAL, АКМ) counts; other 3-letter bits of labels still do not
    own2 = {k for k in (normalise(n) for n in ([*(entry.get("n") or [])[:40], *((entry.get("l") or {}).values())] if entry else [])) if re.fullmatch(r"[а-яё]{2}", k)}  # ПМ: a Cyrillic 2-letter name
    keys = {k for k in keys | own2 if k and (len(k) >= 4 or _digits(k) or k in own3 or k in own2)}
    keys = _without_type_words(keys, gun)  # (0.26, A3) type words are never part of a name, with or without a model number
    keys = _ppsh_rules(gun, keys)
    if (weak := frozenset(k for k in keys if (k in own2 or (k in own3 and not _CYRILLIC.fullmatch(k))) and k not in PPSH_WORDS | PPSH_DESIGNER)):  # Latin short codes (AKM, RPD, FAL) and the 2-letter ПМ need a gun word; a 3-letter Cyrillic name (АКМ, РПД, ППШ) is the gun's usual name
        keys = KeySet(keys)
        keys.weak = weak
    if entry and entry.get("gunword"):  # short-code guns (KS-23): the bare code needs a gun word or a longer name in the same text (0.24.1, note V.2)
        weak = getattr(keys, "weak", frozenset())
        keys = KeySet(keys)
        keys.weak = weak
        keys.need_word = True
    return keys


PPSH_WORDS = {"ppsh", "ппш", "ppš", "ppsz", "ppsch", "ppsj"}
PPSH_DESIGNER = {"ппш", "shpagin", "spagin", "špagin", "szpagin", "шпагин", "шпагина", "шпагіна"}


def _ppsh_rules(gun: str, keys: set[str]) -> set[str]:
    """PPSh-41 (0.20.6): the WHOLE token counts - PPSh, ППШ, PPŠ, PPSz, PPSch, Shpagin / Шпагин(а). \"PPS\" by itself never counts as our gun (PPS-43 is its rival, and PPS 041 pumps, PPS 35
    cabinets and PPS-41 polymer posts are not guns at all)."""
    toks = set(normalise(gun).split())
    if not any(t in PPSH_WORDS or t.startswith("ppsh") for t in toks):
        return keys
    return keys | PPSH_DESIGNER  # (the bare \"PPS\" is cut out of the TEXT in names_ours: the Czech PPŠ folds to \"pps\" when normalised)


_PPS_BARE = re.compile(r"(?i)(?<![a-zšž])pps(?=[\s\-]?\d)")


# Names that are the start of ANOTHER name (R26b item 10): "Rock Island Armory" (Armscor, Philippines) is not "Rock Island Auction" (the auction house whose pages carry the
# words on every page). The clashing phrase is taken out of the text before our names are looked for.
NAME_CLASH = (("rock island", re.compile(r"rock[\s_-]*island[\s_-]*auctions?|rockislandauction", re.I)),)


_CYR_END = {"а": ("ы", "и", "е", "у", "ой", "ою"), "я": ("и", "е", "ю", "ей", "ею"), "ь": ("я", "ю", "ем", "е")}


def case_forms(key: str) -> list[str]:
    """(0.24.4) The other Russian case forms of a name like "сайга 12" or "дегтярев рпд" (key is normalised, lower case): only a FIRST word of 4+ Cyrillic letters ending
    in а / я / ь changes, and only when more words follow (a model number), so a bare common word is never widened. Latin keys give []."""
    first, _, rest = key.partition(" ")
    if not rest or len(first) < 4 or not re.fullmatch(r"[а-яё]+", first) or first[-1] not in _CYR_END:
        return []
    return [first[:-1] + e + " " + rest for e in _CYR_END[first[-1]]]


_CYR_END = {"а": ("ы", "и", "е", "у", "ой", "ою"), "я": ("и", "е", "ю", "ей", "ею"), "ь": ("я", "ю", "ем", "е")}


def case_forms(key: str) -> list[str]:
    """(0.24.4) The other Russian case forms of a name like "сайга 12" (key is normalised, lower case): only a FIRST word of 4+ Cyrillic letters ending in а / я / ь changes,
    and only when more words follow (a model number), so a bare common word is never widened. Latin keys give []."""
    first, _, rest = key.partition(" ")
    if not rest or len(first) < 4 or not re.fullmatch(r"[а-яё]+", first) or first[-1] not in _CYR_END:
        return []
    return [first[:-1] + e + " " + rest for e in _CYR_END[first[-1]]]


class KeySet(set):
    """Our naming keys with a flag: `need_word` - a SHORT code (KS-23: a KS 23 licence plate, a KS23 crutch) names our gun only together with a gun word or one of the longer names."""

    need_word = False
    weak: frozenset = frozenset()  # (0.24.4) 3-letter names of the gun itself (AKM, RPD): they name it only together with a gun word or a longer name


SHORT_KEY = 6  # letters and digits: "ks 23", "ks23", "ks 23m"
GUN_WORDS = frozenset({"gun", "guns", "shotgun", "carbine", "rifle", "firearm", "firearms", "pistol", "weapon", "drozd", "strzelba", "karabin", "puska", "flinta", "gewehr", "fusil", "escopeta",
                       "ружье", "ружьё", "карабин", "дробовик", "дрозд", "оружие", "винтовка", "автомат", "пулемет", "пулемёт", "пистолет", "магазин", "патрон", "ствол",
                       "ммг", "схп", "охолощенныи", "охолощеныи", "деактив", "деактивированныи"})  # (as normalise() writes them: й -> и, ё -> е)


def names_ours(text: str, keys: set[str]) -> bool:
    """True when `text` (title, page URL, image file name) contains one of our names as whole words."""
    for start, clash in NAME_CLASH:
        if any(k.startswith(start) for k in keys):
            text = clash.sub(" ", text)
    if "ppsh 41" in keys:  # the PPSh-41 board: \"PPS-41\" / \"PPS 35\" written with a plain S and no h / z / ch is not our gun (PPŠ with its caron is)
        text = _PPS_BARE.sub("ppsx", text)
    padded = f" {normalise(text)} "
    # a longer word that starts with our name still counts (kar 98 in kar 98k), but a longer NUMBER does not: "hk g 3" is not in "hk g 36" (R18a)
    hits = [k for k in keys if f" {k} " in padded or (len(k) >= 6 and re.search(re.escape(k) + (r"(?!\d)" if k[-1].isdigit() else ""), padded))]
    if not hits:
        hits = [k for k in keys if any(f" {f} " in padded for f in case_forms(k))]  # Russian case endings: "Сайги-12", "ружья Сайга-12К"
    if not hits:
        hits = [k for k in keys if any(f" {f} " in padded for f in case_forms(k))]  # Russian case endings: "Сайги-12", "ружья Сайга-12К"
    if hits and (weak := getattr(keys, "weak", None)) and all(h in weak for h in hits):
        return any(w in GUN_WORDS for w in padded.split())
    if hits and getattr(keys, "need_word", False) and all(len(k.replace(" ", "")) <= SHORT_KEY for k in hits):
        return any(w in GUN_WORDS for w in padded.split())
    return bool(hits)


AGGREGATOR_HOSTS = ("mavink.com", "wiki2.org", "wiki2.com")  # (0.28) pages that only re-show pictures of other sites and whose titles / addresses just repeat the search words


def is_aggregator(c) -> bool:
    """A repost page (mavink, wiki2, a spam .html page on storage.googleapis.com): its title and address say nothing about the picture, so only the REAL image address counts."""
    from urllib.parse import urlparse

    u = urlparse(getattr(c, "page_url", "") or "")
    host = (u.hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in AGGREGATOR_HOSTS) or (host == "storage.googleapis.com" and u.path.lower().endswith((".html", ".htm")))


_CALIBRE_WITH_MAKER = re.compile(r"(?i)(?<![a-z0-9])\.?\d{2}\s*(?:long\s+|l\.?\s*)?(?:colt|lc)(?![a-z0-9])")
_O_FOR_ZERO = re.compile(r"(?<=-)O(?=\d)|(?<=[0-9])O(?=[0-9]|)")


def clean_codes(text: str) -> str:
    """(0.28.6) A calibre that holds the maker's name (".45 Colt", "45 LC", ".38 Colt") is not the gun's name; a letter O inside a model code is a zero ("SP-O1" = "SP-01")."""
    return _O_FOR_ZERO.sub("0", _CALIBRE_WITH_MAKER.sub(" ", text or ""))


def candidate_text(c) -> str:
    """Title plus the words of the page and image addresses. A repost page (is_aggregator) counts by its picture's own address only."""
    from urllib.parse import unquote, urlparse

    agg = is_aggregator(c)
    bits = [] if agg else [c.title or ""]
    for url in ((c.image_url,) if agg else (c.page_url, c.image_url)):
        if url:
            u = urlparse(url)
            bits.append(unquote(u.path) + " " + unquote(u.query))
    return clean_codes(" ".join(bits))


def file_text(c) -> str:
    """The picture's own file name (no folders, no extension): 'sg-550-sniper.jpg' -> 'sg-550-sniper'."""
    from pathlib import PurePosixPath
    from urllib.parse import unquote, urlparse

    return clean_codes(PurePosixPath(unquote(urlparse(c.image_url or "").path)).stem.replace("_", " "))


MAGNIFIER = re.compile(r"(?<![a-z0-9])(?:magnifiers?|g\s?[23][345]|увеличител\w*)(?![a-z0-9])", re.I)  # a magnifier on its own (EOTech G23 / G33 / G45) is not a sight


def sibling_named(text: str, keys: set[str]) -> str | None:
    """The sibling model (same letters, another number: "exps 2" for our "exps 3") if `text` names one and does NOT name ours; else None."""
    padded = f" {normalise(text)} "
    if names_ours(text, keys):
        return None
    for k in keys:
        m = re.fullmatch(r"([a-z]{2,}) (\d{1,3})", k)
        if not m:
            continue
        hit = re.search(rf" {re.escape(m.group(1))} (\d{{1,3}})(?![\d]) ", padded)
        if hit and hit.group(1) != m.group(2):
            return f"{m.group(1)} {hit.group(1)}"
    return None


def drop_other_gun(candidates: list, gun: str, on_drop=None) -> tuple[list, int]:
    """Candidates whose title / page address / file name name a DIFFERENT gun and not ours are dropped before anything is downloaded.
    Returns (kept, dropped)."""
    from wrf import attachments

    if gun == "gun" or not config.GUN_RULES:
        return candidates, 0
    att = attachments.find(gun)
    if att:  # an attachment board: "PSO-1 on an SVD" is a good title, but the SIBLING model (EXPS2 on an EXPS3 board) is another sight (0.20.6)
        entry = att[0] if isinstance(att, tuple) else att
        keys = attachments.keys(entry)
        kept = []
        for c in candidates:
            text = candidate_text(c)
            other = sibling_named(text, keys) or sibling_named(file_text(c), keys) or listed_rival(candidate_text(c), gun) or _attachment_rival(text, entry, keys) or _attachment_rival(file_text(c), entry, keys)
            if other is None and not attachments.name_rule(text, c.domain or "", entry, c.title or ""):
                other = "no maker / type word with the model"  # (0.26, A4)
            if other is None and not names_ours(text, keys) and MAGNIFIER.search(text) and not att.get("type") == "magnifier":
                other = "magnifier"
            if other is None:
                kept.append(c)
            elif on_drop is not None:
                on_drop(c, other)
        return kept, len(candidates) - len(kept)
    kept = []
    for c in candidates:
        other = names_other_gun(candidate_text(c), gun)
        if other is None:  # the PAGE names ours too (a review of two guns): the picture's own file name decides (0.20.6), and its alt text / caption (0.21.1)
            other = names_other_gun(file_text(c), gun, glued=True)
        if other is None and getattr(c, "alt", ""):
            other = names_other_gun(c.alt, gun)
        if other is None and (both := listed_rival(candidate_text(c), gun, both=True)):  # (0.26, A6) a page that names two or more guns ("ППД, ППШ, ППС"): the picture's own file name or caption must name ours
            if not names_ours(file_text(c), keys_of_gun(gun)) and not names_ours(getattr(c, "alt", "") or "", keys_of_gun(gun)):
                other = f"the page names {both} too and the picture's own file name / caption does not name ours"
        if other is None:
            kept.append(c)
        elif on_drop is not None:
            on_drop(c, other)
    return kept, len(candidates) - len(kept)


def _attachment_rival(text: str, entry: dict, keys: set[str]) -> str | None:
    """(0.28) A sibling the attachment entry lists by name (EOTech XPS2 / EXPS2 / 512 on an XPS3 board), when ours is not named."""
    listed = {normalise(r) for r in (entry.get("rivals") or [])}
    if not listed or names_ours(text, keys):
        return None
    toks = normalise(text).split()
    for n in (4, 3, 2, 1):
        for i in range(len(toks) - n + 1):
            if " ".join(toks[i:i + n]) in listed:
                return " ".join(toks[i:i + n])
    return None


def keys_of_gun(gun: str) -> set[str]:
    return naming_keys(gun)


def listed_rival(text: str, gun: str, table: origin.Table | None = None, both: bool = False) -> str | None:
    """(0.25) The rival named in `text` from the gun's own table entry list ("Omega 9K" on an Omega 36M board); None when the entry lists none or ours is named."""
    entry = (table or origin.bundled_table()).find(gun)
    if entry is None or not entry.get("rivals"):
        return None
    toks = normalise(text).split()
    plain = {" ".join(toks[i:i + n]) for n in (1, 2, 3, 4) for i in range(len(toks) - n + 1)} | set(_suffixed(toks))
    return _listed_rival(plain, entry, set() if both else {o for o in _own_keys(entry, gun) if _digits(o) or " " in o})
