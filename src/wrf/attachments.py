"""Attachments (D4): optics, suppressors, muzzle devices, lights, lasers, grips, bipods, stocks, mounts.

src/wrf/data/attachments.json is a table of models (name, type, maker, country, local names, the guns each is typical for, a source note).
  * Lookup: a typed name that IS an attachment name (PSO-1, Trijicon ACOG, SilencerCo Omega, ПБС-1, PEQ-15, Harris bipod) is an attachment search;
    only whole-name matches count (type words such as "scope" or "suppressor" may be added), so a gun can never be taken for an attachment.
  * Gun boards: the attachments typical for the gun (PSO-1 for the SVD) are searched too, and pictures of them go to the "Attachments" section.
  * Attachment boards have their own sections (side, top, ends, mounts, markings, disassembled, mounted on a gun).
A picture is TAGGED (`Scores.attach`) when its title / address names an attachment of the board; tagged pictures are exempt from the gun gate, the
accessories rule, the gun-type rule and the right-gun score (a scope on its own is not "the gun"); the safety, collage, game and airsoft rules still apply.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf import config, origin_rules
from wrf.origin import Table, normalise

DATA_FILE = Path(__file__).parent / "data" / "attachments.json"

TYPE_WORDS = {  # words that may be added to an attachment name without changing what it is
    "scope", "optic", "optics", "sight", "suppressor", "silencer", "bipod", "light", "laser", "mount", "rail", "grip", "stock", "brace", "handguard",
    "прицел", "глушитель", "сошки", "фонарь", "kolimator", "schalldämpfer", "zielfernrohr", "zweibein", "tlumič", "zaměřovač", "tłumik", "celownik",
}
GROUP = {  # the sub-labels of the "Attachments" section on a gun board
    "optic": "Optics", "mount": "Optics", "suppressor": "Suppressors & muzzle devices", "muzzle": "Suppressors & muzzle devices",
    "light": "Lights & lasers", "laser": "Lights & lasers", "grip": "Grips, bipods & stocks", "bipod": "Grips, bipods & stocks", "stock": "Grips, bipods & stocks",
}
GROUP_ORDER = ("Optics", "Suppressors & muzzle devices", "Lights & lasers", "Grips, bipods & stocks")
QUERY_TERMS = {  # words added to an attachment name to find the views the board sections need
    "optic": ("mount", "reticle", "markings", "disassembly", "lens", "side view"),
    "suppressor": ("baffles", "disassembled", "mount", "markings", "end view", "side view"),
    "muzzle": ("mount", "markings", "end view", "side view", "disassembled"),
    "light": ("switch", "markings", "mount", "disassembled", "side view"),
    "laser": ("switch", "markings", "mount", "disassembled", "side view"),
    "grip": ("mount", "side view", "markings", "disassembled"),
    "bipod": ("legs", "mount", "folded", "side view", "markings"),
    "stock": ("mount", "side view", "markings", "folded"),
    "mount": ("mounted on rifle", "side view", "markings", "screws"),
}
SECTION_LABELS = {  # board section names of an attachment board (the gun sections are in pur.SECTION_LABELS)
    "top": "Top views", "ends": "Ends (lens, bore, emitter)", "mounts": "Mounts and interfaces", "markings": "Markings", "mounted": "Mounted on a gun",
    "attachments": "Attachments (optics, suppressors, lights, grips ...)",
}


@lru_cache(maxsize=1)
def table() -> Table:
    try:
        return Table(json.loads(DATA_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return Table({})


def _maker_words(entry: dict) -> set[str]:
    return set(normalise(entry.get("m", "")).split()) | {w for w in normalise(" ".join(entry.get("n", [])[:1])).split()[:1]}


def find_with_variant(query: str) -> tuple[dict | None, str]:
    """(attachment, variant letters) for a typed name, in this order (the same rules as for guns, B7: never borrow another model's names):
      1. the typed name IS a name of an entry (type words such as "scope" may be added);
      2. maker + name: "SureFire SOCOM556-RC2" = the maker's words in front of one of the entry's names, the maker agreeing with the entry;
      3. a variant: the typed name continues a name that ends in a number with letters ("PEQ-15A": variant "A"), every number in it explained."""
    t = table()
    tokens = normalise(query).split()
    if not tokens or not t.entries:
        return None, ""
    for variant in (tokens, [w for w in tokens if w not in TYPE_WORDS]):
        got = t.by_name.get(" ".join(variant)) if variant else None
        if got:
            return t.entries[got[0][0]], ""
    for k in (1, 2):
        head, rest = tokens[:k], tokens[k:]
        for i, _ in (t.by_name.get(" ".join(rest), []) if rest else []):
            if set(head) <= _maker_words(t.entries[i]):
                return t.entries[i], ""
    code = _model_codes().get(" ".join(tokens)) or _model_codes().get(" ".join(w for w in tokens if w not in TYPE_WORDS))
    if code is not None:
        return code, ""  # "UH-1" = Vortex AMG UH-1, "EXPS3" = EOTech EXPS3 (R18b)
    joined = "".join(tokens)
    for entry, name_keys in _joined_names():
        if any(joined.startswith(k) and len(joined) > len(k) for k in name_keys):  # cheap test first: the typed name must continue one of the names
            suffix = origin_rules.variant_suffix(tokens, entry)
            if suffix and origin_rules.digits_explained(tokens, entry):
                return entry, suffix
    if unlisted := _unlisted_by_maker(tokens, query):
        return unlisted, ""
    return None, ""


# (0.26, A5) Makers of optics / lights / suppressors: a name that starts with one of them and is not in any table is an UNLISTED attachment of that maker, never an unknown gun.
OPTIC_MAKERS = {"steiner", "vortex", "eotech", "aimpoint", "trijicon", "leupold", "holosun", "primary", "nightforce", "schmidt", "zeiss", "swarovski", "pulsar", "atn", "silencerco",
                "surefire", "streamlight", "burris", "bushnell", "hensoldt", "sightmark", "sig electro", "elcan", "meopta", "athlon", "nikon", "kahles", "swampfox", "american defense",
                "insight", "crimson", "cloud defensive", "modlite", "olight", "inforce", "viridian", "lasermax", "dnt", "tango", "daniel", "hawke", "yukon", "pard", "agm", "guide", "infiray", "hikmicro"}
MAKER_TYPE = {"silencerco": "suppressor", "surefire": "light", "streamlight": "light", "modlite": "light", "olight": "light", "inforce": "light", "insight": "light", "cloud": "light",
              "crimson": "laser", "viridian": "laser", "lasermax": "laser"}
MAKER_COUNTRY = {"zeiss": "DE", "schmidt": "DE", "hensoldt": "DE", "swarovski": "AT", "kahles": "AT", "meopta": "CZ", "pulsar": "LT", "yukon": "LT", "atn": "US", "guide": "CN", "infiray": "CN", "hikmicro": "CN", "pard": "CN", "agm": "CN"}
TYPE_GUESS = (("suppressor", ("suppressor", "silencer", "moderator")), ("light", ("flashlight", "light", "torch")), ("laser", ("laser",)), ("mount", ("mount", "rail")),
              ("bipod", ("bipod",)), ("grip", ("grip", "foregrip")), ("stock", ("stock", "brace")))


def _unlisted_by_maker(tokens: list[str], query: str) -> dict | None:
    if len(tokens) < 2 or tokens[0] not in OPTIC_MAKERS:
        return None
    from wrf import origin

    if origin.bundled_table().find(query) is not None:
        return None  # a gun the table knows is a gun
    if tokens[0] in {"sig", "heckler", "colt", "glock", "ruger", "mossberg"}:
        return None
    kind = next((t for t, words in TYPE_GUESS if any(w in tokens for w in words)), MAKER_TYPE.get(tokens[0], "optic"))
    return {"q": "U000", "n": [" ".join(query.split())], "type": kind, "m": tokens[0].title(), "c": [MAKER_COUNTRY.get(tokens[0], "US")], "fits": [], "need_maker": True, "unlisted": True,
            "v": "a name that starts with an optics / attachment maker and is in no table (0.26, A5)"}


_CODE_NOT_A_MODEL = {"gen", "mk", "mod", "type", "model", "version", "ver", "no", "mark"}


@lru_cache(maxsize=1)
def _model_codes() -> dict[str, dict]:
    """{normalised model code: attachment} for the last word of a name that is a model code (UH-1 of "Vortex UH-1", EXPS3 of "EOTech EXPS3"), so the code alone
    finds the attachment (R18b). Only a code that belongs to ONE attachment, that no gun in the gun table has as a name ("M4", "G33") and that is not a
    generation / mark word ("Gen 2") counts: the app has no helicopters, but it must never take a gun for an attachment."""
    from wrf import origin

    guns = origin.bundled_table()
    found: dict[str, set[int]] = {}
    for i, e in enumerate(table().entries):
        for name in e.get("n", [])[:14]:
            words = name.split()
            w = words[-1] if len(words) > 1 else ""
            if len(w) >= 4 and any(c.isdigit() for c in w) and any(c.isalpha() for c in w) and not re.search(r"\d+x\d*$", w, re.I):
                found.setdefault(normalise(w), set()).add(i)
    out = {}
    for code, ids in found.items():
        toks = code.split()
        if code in table().by_name or len(ids) != 1 or toks[0] in _CODE_NOT_A_MODEL:
            continue
        if guns.by_name.get(code) or guns.by_suffix.get(code) or guns.hits(toks):
            continue
        out[code] = table().entries[next(iter(ids))]
    return out


@lru_cache(maxsize=1)
def _joined_names() -> list[tuple[dict, tuple[str, ...]]]:
    return [(e, tuple(k for k in ("".join(normalise(n).split()) for n in e.get("n", [])[:14]) if len(k) >= 3 and k[-1].isdigit())) for e in table().entries]


def find(query: str) -> dict | None:
    """The attachment a typed name means (see find_with_variant); None for everything else, so a gun is never taken for an attachment."""
    return find_with_variant(query)[0]


@lru_cache(maxsize=1)
def maker_words() -> frozenset[str]:
    """The first word of every attachment maker (zenitco, trijicon, magpul ...)."""
    return frozenset(w for e in table().entries for w in normalise(e.get("m", "")).split()[:1] if len(w) >= 4)


def keys(entry: dict) -> set[str]:
    """Normalised names that count as naming this attachment in a title or address."""
    names = list(entry.get("n", [])) + list((entry.get("l") or {}).values())
    return {k for k in (normalise(n) for n in names) if k and (len(k) >= 4 or any(c.isdigit() for c in k))}


def typical(gun: str, limit: int = 3) -> list[dict]:
    """Attachments typical for `gun` (one per type group first: an optic, a suppressor, a light / laser, a grip / bipod / stock)."""
    from wrf import origin

    entry = origin.bundled_table().find(gun)
    mine = {normalise(gun)} | {normalise(n) for n in (entry or {}).get("n", [])[:12]}
    fits = [e for e in table().entries if mine & {normalise(f) for f in e.get("fits", [])}]
    fits.sort(key=lambda e: GROUP_ORDER.index(GROUP.get(e.get("type", ""), GROUP_ORDER[0])))
    out, seen = [], set()
    for e in fits:
        g = GROUP.get(e.get("type", ""))
        if g not in seen:
            seen.add(g)
            out.append(e)
    return out[:limit]


def query_terms(entry: dict) -> tuple[str, ...]:
    return QUERY_TERMS.get(entry.get("type", ""), QUERY_TERMS["optic"])


ANCHOR = {  # one word that says what the thing is: added to the queries of an ambiguous name
    "optic": "sight", "suppressor": "suppressor", "muzzle": "muzzle device", "light": "weapon light", "laser": "laser sight", "grip": "foregrip", "bipod": "bipod",
    "stock": "stock", "mount": "rail handguard",
}
ANCHOR_WORDS = {  # words of a title that confirm the type (a weak name only counts together with one of them or the maker)
    "optic": ("sight", "scope", "optic", "optics", "collimator", "reflex", "red dot", "holographic", "night vision", "прицел", "коллиматор", "kolimator", "visier", "zielfernrohr", "celownik", "mira"),
    "suppressor": ("suppressor", "silencer", "глушитель", "schalldämpfer", "tlumič", "tłumik", "moderator"),
    "muzzle": ("muzzle", "brake", "compensator", "flash hider", "дульный", "mündungsbremse"),
    "light": ("light", "flashlight", "torch", "фонарь", "taschenlampe", "lampe"),
    "laser": ("laser", "лазер", "целеуказатель", "aiming"),
    "grip": ("grip", "foregrip", "рукоятка", "handstop"),
    "bipod": ("bipod", "сошки", "zweibein", "dvojnožka"),
    "stock": ("stock", "brace", "приклад", "schaft", "kolba"),
    "mount": ("mount", "rail", "handguard", "планка", "цевье", "handschutz"),
}


def is_weak(typed: str, entry: dict | None = None) -> bool:
    """A name that other things carry too: one word without a number (Kobra, Tyulpan, Vudu, HAMR: a 3D printer called Kobra), or a name the entry lists
    under "weak" (PK-120: a plaster bucket and a laboratory press have it too)."""
    tokens = normalise(typed).split()
    if len(tokens) == 1 and not any(c.isdigit() for c in tokens[0]):
        return True
    return bool(entry) and normalise(typed) in {normalise(w) for w in entry.get("weak", [])}


def bare_model(key: str) -> bool:
    """0.24.1 (note Y.4): a model code with no maker ("ps 320": speakers, a turntable and a UV dryer carry it) counts only with the maker's name or a word of the attachment's type."""
    return bool(re.fullmatch(r"[a-zа-я]{1,4} ?\d{3,4}[a-zа-я]?", key))


def needs_maker(entry: dict) -> bool:
    """A name other things carry too (Bravo4, UH-1: pumps, a helicopter): the entry says so ("need_maker"), or its main name is weak (one word without a number)."""
    return bool(entry.get("need_maker")) or is_weak(entry["n"][0], entry)


SKU = re.compile(r"(?<![a-z0-9])[a-z]{2,4}\d{4,}[a-z]?(?![a-z0-9])")  # a maker's article number (SOB44001)


def keep_maker(queries: list, entry: dict) -> list:
    """(0.26, A4) Every query of an attachment search keeps the maker's name: "Bravo4" alone found boat pumps."""
    from dataclasses import replace

    if not needs_maker(entry):
        return queries
    maker = " ".join(entry.get("m", "").split()[:1])
    words = {w for w in normalise(maker).split() if len(w) >= 3}
    if not words:
        return queries
    out = []
    for q in queries:
        if q.kind == "site" or words & set(normalise(q.text).split()):
            out.append(q)
        else:
            out.append(replace(q, text=f"{maker} {q.text}"))
    return out


def name_rule(text: str, domain: str, entry: dict, title: str | None = None) -> bool:
    """(0.26, A4) The title (or address) of a picture that names the model of an attachment must also name the MAKER (or an article number of it) and a TYPE word
    (sight, scope, prism, red dot, thermal, прицел ...), unless the page is on a known gun / optics site; a magnification range after the model
    ("Bravo 4-16x44") is another product. True when the text passes (or does not name the model at all: other stages judge those)."""
    from wrf import rivals, sites as site_lists

    k = keys(entry)
    if not needs_maker(entry) or not rivals.names_ours(text, k):
        return True
    flat = f" {normalise(text)} "
    maker = {w for w in _maker_words(entry) if len(w) >= 3}
    maker_hit = any(f" {w} " in flat for w in maker) or bool(SKU.search(text.casefold()))
    for lo, hi in re.findall(r"(?<!\d)(\d{1,2})\s?-\s?(\d{1,2})\s?x\s?\d{2}", (title if title is not None else text).casefold()):
        if int(lo) < int(hi):  # "4-16x44" in the TITLE: a variable-power product, not this one (a slug like "bravo4-4x30" in the address is not a range)
            return False
    anchors = ANCHOR_WORDS.get(entry.get("type", ""), ())
    type_hit = any(f" {normalise(a)} " in flat for a in anchors if a)
    if site_lists.is_known_gun_site(domain) or site_lists.is_optics_site(domain):
        return maker_hit or type_hit  # (0.26.1) a known gun / optics site: the model plus the maker OR a type word
    return type_hit  # (any other site: the model plus a word for what it is; the maker alone is not enough: "Bravo4 review" may be a pump)


def anchor(entry: dict) -> str:
    return ANCHOR.get(entry.get("type", ""), "")


def tag(records: list, entries: list[dict]) -> int:
    """Mark the pictures whose title / address names one of `entries` (`Scores.attach` = the type, `attach_name` = the attachment); returns how many.
    A weak one-word name (Kobra) counts only with the maker's name or a word of its type in the same text."""
    from wrf import rivals

    named = []
    for e in entries:
        k = keys(e)
        weak = {x for x in k if is_weak(x, e) or bare_model(x)}
        brand = {t for b in re.findall(r"\(([^)]*)\)", e.get("m", "")) for t in normalise(b).split()}  # "Jupiter Optics (Valday)": Valday names it too
        named.append((e, k - weak, weak, set(normalise(e.get("m", "")).split()[:1]) | brand | {w for w in ANCHOR_WORDS.get(e.get("type", ""), ())}))
    n = 0
    for r in records:
        text = rivals.candidate_text(r.candidate)
        flat = f" {normalise(text)} "
        for e, k, weak, anchors in named:
            if rivals.names_ours(text, k) or (weak and rivals.names_ours(text, weak) and any(f" {normalise(a)} " in flat for a in anchors if a)):
                r.scores.attach, r.scores.attach_name = e.get("type", "optic"), e["n"][0]
                n += 1
                break
    return n


def exempt(rec) -> bool:
    """A tagged attachment picture: not judged as "the gun" (gun gate, accessories, gun type, right-gun score)."""
    return bool(rec.scores.attach)


def assign_section(s) -> tuple[str, str]:
    """(section, rule) of a picture on an ATTACHMENT board."""
    if s.drawing >= config.DRAWING_MIN:
        return "diagrams", f"drawing {s.drawing:.2f} >= {config.DRAWING_MIN}"
    if s.mount_named:
        return "mounts", "a mount is named in the title"  # (0.20.6) mounts go only to Mounts
    if s.attach_mounted >= config.ATTACH_MOUNTED_MIN:
        return "mounted", f"a gun in the picture {s.attach_mounted:.2f} >= {config.ATTACH_MOUNTED_MIN}"
    if s.disassembled >= config.DISASSEMBLED_MIN:
        return "disassembled", f"disassembled {s.disassembled:.2f} >= {config.DISASSEMBLED_MIN}"
    view = max(s.attach_view.items(), key=lambda kv: kv[1], default=("angled", 0.0))
    if view[1] >= config.ATTACH_VIEW_MIN and view[0] != "angled":
        return view[0], f"view {view[0]} {view[1]:.2f} >= {config.ATTACH_VIEW_MIN}"
    return "angles", f"no view clearly decided (best {view[0]} {view[1]:.2f})"
