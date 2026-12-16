"""Variant boards (0.24, note B): a gun family with many versions (CZ 75, Glock 19, Mauser C96 ...), data/variants.json.

* The family name, or the general entry "CZ 75 (all models)" shown in the autocomplete, searches every version: as before.
* A version typed or picked ("CZ 75 Compact"): the search name keeps the version; a picture whose text names ANOTHER version of the family is dropped (rivals.names_other_gun);
  a picture that names only the family is kept but ranked below the pictures that name the version (a rank bonus in the pipeline).
Pictures with no version in their text are not judged by their looks (CLIP cannot tell a Compact from a full-size gun); a size / proportion check trained on the user's labels may
come later. Pure and offline."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from wrf.origin import normalise

FILE = Path(__file__).parent / "data" / "variants.json"
GENERAL = re.compile(r"\s*\((?:all models|all versions)\)\s*$", re.I)


@dataclass(frozen=True)
class Context:
    family: str
    general: str
    variant: str | None = None  # the version typed (None: the family / the general entry)
    own_keys: frozenset = frozenset()  # normalised names of the typed version
    other_keys: frozenset = frozenset()  # normalised names of the other versions (not shared with the typed one)
    names: tuple = field(default_factory=tuple)  # the version's own names


@lru_cache(maxsize=1)
def families() -> tuple:
    try:
        return tuple(json.loads(FILE.read_text(encoding="utf-8")).get("families", []))
    except (OSError, ValueError):
        return ()


def strip_general(typed: str) -> str:
    """'CZ 75 (all models)' -> 'CZ 75' (what a run searches for the general entry)."""
    return GENERAL.sub("", typed or "").strip()


def _keys(variant: dict) -> set:
    return {normalise(n) for n in [variant["name"], *variant.get("aliases", [])] if normalise(n)}


@lru_cache(maxsize=256)
def resolve(typed: str):
    """The family context of a typed name: a version of a family, the family itself / its general entry, or None."""
    text = normalise(strip_general(typed))
    if not text:
        return None
    for fam in families():
        if text in {normalise(fam["family"]), normalise(fam.get("general", ""))} | {normalise(n) for n in fam.get("names", [])}:
            return Context(fam["family"], fam.get("general", ""))
        for var in fam["variants"]:
            own = _keys(var)
            if text in own:
                others = set().union(*(_keys(v) for v in fam["variants"] if v is not var)) - own
                return Context(fam["family"], fam.get("general", ""), var["name"], frozenset(own), frozenset(others), tuple([var["name"], *var.get("aliases", [])]))
    return None


def other_gun(toks: list, family: str) -> str | None:
    """(2026-12-16) The family's own rules for another gun, on any board of the family (the family or a version typed). `other_guns`: names of
    guns that CONTAIN the family's name (the Galil ACE on a Galil board). `bare_word`: a text naming the word without any of `unless` shows the
    gun `means` (a picture that says Galil but not ACE is the original Galil, not a Galil ACE). Whole words, like every name here."""
    fam = next((f for f in families() if f["family"] == family), None)
    if fam is None or not toks:
        return None
    grams = {" ".join(toks[i:i + n]) for n in range(1, 5) for i in range(len(toks) - n + 1)}
    for name in fam.get("other_guns", []):
        if normalise(name) in grams:
            return normalise(name)
    bare = fam.get("bare_word")
    if bare and any(normalise(w) in grams for w in bare["words"]) and not any(normalise(u) in grams for u in bare["unless"]):
        return normalise(bare["means"])
    return None


def family_for(label: str):
    """The family whose name is this table label (autocomplete: the entry 'CZ 75' gets its general line and its versions)."""
    key = normalise(label)
    return next((f for f in families() if key in {normalise(f["family"])} | {normalise(n) for n in f.get("names", [])}), None)

def loose_other_version(toks: list, ctx) -> str | None:
    """(2026-12-16) A family's `loose_versions`: a version word anywhere in a text that names the family ("Galil ACE 5.56 Gen 2" on the Gen 1
    board), when the text has no word of the typed version. None: nothing to say."""
    fam = next((f for f in families() if f["family"] == ctx.family), None)
    loose = (fam or {}).get("loose_versions")
    if not loose or not ctx.variant or ctx.variant not in loose or not toks:
        return None
    grams = {" ".join(toks[i:i + n]) for n in range(1, 4) for i in range(len(toks) - n + 1)}
    if not any(normalise(w) in grams for w in loose.get("needs", [])):
        return None
    if any(normalise(w) in grams for w in loose[ctx.variant]):
        return None
    for name, words in loose.items():
        if name not in (ctx.variant, "needs", "_note") and (hit := next((normalise(w) for w in words if normalise(w) in grams), None)):
            return hit
    return None
