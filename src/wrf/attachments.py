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
from functools import lru_cache
from pathlib import Path

from wrf import config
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


def find(query: str) -> dict | None:
    """The attachment whose name IS the typed name (type words may be added); None for everything else."""
    t = table()
    tokens = normalise(query).split()
    if not tokens or not t.entries:
        return None
    for variant in (tokens, [w for w in tokens if w not in TYPE_WORDS]):
        got = t.by_name.get(" ".join(variant)) if variant else None
        if got:
            return t.entries[got[0][0]]
    return None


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


def tag(records: list, entries: list[dict]) -> int:
    """Mark the pictures whose title / address names one of `entries` (`Scores.attach` = the type, `attach_name` = the attachment); returns how many."""
    from wrf import rivals

    named = [(e, keys(e)) for e in entries]
    n = 0
    for r in records:
        text = rivals.candidate_text(r.candidate)
        for e, k in named:
            if rivals.names_ours(text, k):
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
    if s.attach_mounted >= config.ATTACH_MOUNTED_MIN:
        return "mounted", f"a gun in the picture {s.attach_mounted:.2f} >= {config.ATTACH_MOUNTED_MIN}"
    if s.disassembled >= config.DISASSEMBLED_MIN:
        return "disassembled", f"disassembled {s.disassembled:.2f} >= {config.DISASSEMBLED_MIN}"
    view = max(s.attach_view.items(), key=lambda kv: kv[1], default=("angled", 0.0))
    if view[1] >= config.ATTACH_VIEW_MIN and view[0] != "angled":
        return view[0], f"view {view[0]} {view[1]:.2f} >= {config.ATTACH_VIEW_MIN}"
    return "angles", f"no view clearly decided (best {view[0]} {view[1]:.2f})"
