"""Launchers and their ammunition (0.24.1, note W.4).

A rocket or grenade launcher (RShG-2, RPG-7, GP-25, M203, Carl Gustaf ...) is not a pistol / rifle / SMG / shotgun. Its board keeps the "Magazines" section label (user decision
2026-10-31), but the section shows the AMMUNITION: rockets, grenades and rounds (for a single-use tube the rocket inside: inert or training rounds, cutaways, museum displays).
data/launchers.json lists, per launcher, the names it is written with and the ammunition names. What changes for a launcher:
  * the plan has no field-strip query, and the magazine queries are ammunition queries ("RPG-7 grenade", "РПГ-7 выстрел ...", "PG-7V");
  * ammunition names count as the launcher's name for the Magazines section ONLY (rivals-style name check: the page must name the launcher or its ammunition);
  * CLIP judges "a rocket / grenade round lying alone" instead of "a detached gun magazine" (magazines.LAUNCHER_PROMPTS)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from wrf.origin import normalise

FILE = Path(__file__).parent / "data" / "launchers.json"


@lru_cache(maxsize=1)
def table() -> list[dict]:
    try:
        return list(json.loads(FILE.read_text(encoding="utf-8")).get("launchers", []))
    except (OSError, ValueError):
        return []


def find(gun: str, names: list[str] | None = None) -> dict | None:
    """The launcher entry of this search (its typed name or any of the table's names for it), or None for every other gun."""
    have = {normalise(gun), *(normalise(n) for n in (names or []))}
    for entry in table():
        if have & {normalise(n) for n in entry["names"]}:  # (normalise splits "m72" into "m 72": the table's names are normalised the same way)
            return entry
    return None


def ammo_keys(gun: str, names: list[str] | None = None) -> set[str]:
    """Normalised ammunition names of the launcher (empty for every other gun)."""
    entry = find(gun, names)
    return {normalise(a) for a in entry["ammo"]} if entry else set()


def queries(gun: str, name_ru: str | None = None, home_ru: bool = False) -> list[tuple[str, str]]:
    """[(query text, language)] instead of the magazine queries: English ammunition words, and for an eastern gun the Russian ones."""
    entry = find(gun)
    if entry is None:
        return []
    words = " ".join(entry.get("words", ["ammunition"])[:2])
    out = [(f"{gun} {words}", "en")]
    ru = entry.get("ru") or name_ru
    if ru and home_ru:
        out.append((f"выстрел к {ru} граната инертный", "ru"))
    return out


AMMO_WORDS = frozenset(w for w in (
    "выстрел", "выстрелы", "выстрела", "граната", "гранаты", "гранату", "гранаты", "ракета", "ракеты", "ракету", "боеприпас", "боеприпасы", "боеприпаса",
    "rocket", "rockets", "round", "rounds", "grenade", "grenades", "warhead", "inert", "cutaway", "training", "ammunition", "ammo"))


STRONG_AMMO_WORDS = frozenset(("выстрел", "выстрелы", "выстрела", "warhead", "round", "rounds", "cutaway", "grenade", "grenades", "граната", "гранаты", "гранату"))
TUBE_WORDS = frozenset(("launcher", "launchers", "tube", "tubes", "тубус", "тубусы", "гранатомет", "гранатомёт", "пусковая", "пусковой"))


def ammo_named(gun: str, names: list[str] | None, text: str) -> bool:
    """(0.24.4) A picture counts for the launcher's Magazines section when its text names the launcher (any of its names, Cyrillic too) AND has a rocket / grenade / round word,
    or when it names one of the exact ammunition names. False for every other gun."""
    from wrf import rivals

    entry = find(gun, names)
    if entry is None:
        return False
    if rivals.names_ours(text, {normalise(a) for a in entry["ammo"]}):
        return True
    launcher = {normalise(n) for n in entry["names"]} | ({normalise(entry["ru"])} if entry.get("ru") else set())
    if not rivals.names_ours(text, launcher):
        return False
    words = set(normalise(text).split())
    if words & STRONG_AMMO_WORDS:
        return True
    return bool(words & AMMO_WORDS) and not words & TUBE_WORDS  # "inert M72 rocket launcher" is the whole tube, not its ammunition
