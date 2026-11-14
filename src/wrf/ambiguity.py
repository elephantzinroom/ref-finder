"""Names that also mean something else (0.28.8): RG-6 is a coax cable, a Colt Cobra is also a Shelby, M1 is a chip, M2 an SSD.

Lists of such names will never be complete, so the program tests it itself: after the FIRST plain query the titles are read. When most of them have no weapon word and share another topic
(cable, car, connector, phone ...) the name is AMBIGUOUS: it is logged, remembered for later runs (ambiguous_names.json in the cache folder), and for the rest of the run
  * every query gets the gun type added ("RG-6 grenade launcher", "РГ-6 гранатомёт"),
  * every title must also hold a weapon word, a maker or the gun's local name (`title_ok`).
The "collisions" section of data/banned_words.json is the fallback: names on it are ambiguous from the start, and their other-meaning words drop a title outright."""

from __future__ import annotations

from wrf import config

import json
import re
import time
from collections import Counter
from pathlib import Path

from wrf.origin import normalise
from wrf import gun_words, words

_WORDS = words.load("ambiguity")  # this module's word lists: data/words_ambiguity.toml

WEAPON_WORD = re.compile(r"(?<![^\W_])(?:" + gun_words.pattern(gun_words.WEAPON_AND_AMMO, _WORDS["weapon_extra"]) + r")(?![^\W_])", re.IGNORECASE)
NEUTRAL = frozenset(_WORDS["neutral"])
_STOP = frozenset(_WORDS["stop"])
TYPE_EN = dict(_WORDS["type_en"])
TYPE_RU = dict(_WORDS["type_ru"])
SHARE = config.AMBIGUITY_SHARE
TOPIC_SHARE = config.AMBIGUITY_TOPIC_SHARE
MIN_TITLES = config.AMBIGUITY_MIN_TITLES


def _collisions() -> list[dict]:
    try:
        return list(json.loads((Path(__file__).parent / "data" / "banned_words.json").read_text(encoding="utf-8")).get("collisions", []))
    except (OSError, ValueError):
        return []


def collision_for(gun: str) -> dict | None:
    """The collisions entry whose name is the typed gun (normalised, whole words), or None."""
    g = " " + normalise(gun) + " "
    for entry in _collisions():
        if any(f" {normalise(n)} " in g for n in entry.get("names", [])):
            return entry
    return None


def collision_hit(text: str, entry: dict) -> str | None:
    """A word of the entry's other meaning (cable, SSD, MacBook, horsepower ...) in `text`, or None."""
    low = " " + normalise(text) + " "
    raw = (text or "").casefold()
    for w in entry.get("words", []):
        n = normalise(w)
        if (n and f" {n} " in low) or w.casefold() in raw:
            return w
    return None


def _store(cache_dir: Path | None) -> Path | None:
    return None if cache_dir is None else Path(cache_dir) / "ambiguous_names.json"


def remembered(gun: str, cache_dir: Path | None) -> str:
    """The topic learned for this name in an earlier run ("" when none)."""
    path = _store(cache_dir)
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get(normalise(gun), {}).get("topic", "")) if path else ""
    except (OSError, ValueError):
        return ""


def remember(gun: str, topic: str, cache_dir: Path | None) -> None:
    path = _store(cache_dir)
    if path is None:
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        data = {}
    data[normalise(gun)] = {"topic": topic, "t": time.strftime("%Y-%m-%d")}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def topic_of(titles: list[str], gun: str) -> str:
    """The shared other topic of the first query's titles ("" when the name looks fine): most titles have no weapon word and one word (cable, car ...) stands in a large share of them."""
    titles = [t for t in titles if t and t.strip()]
    if len(titles) < MIN_TITLES:
        return ""
    own = set(normalise(gun).split())
    plain = [t for t in titles if not WEAPON_WORD.search(t)]
    if len(plain) < SHARE * len(titles):
        return ""
    words = Counter()
    for t in plain:
        for w in set(normalise(t).split()):
            if len(w) >= 4 and w not in own and w not in _STOP and w not in NEUTRAL and not w.isdigit():
                words[w] += 1
    if not words:
        return ""
    word, n = words.most_common(1)[0]
    return word if n >= TOPIC_SHARE * len(titles) else ""


def suffixes(gun: str, where=None) -> tuple[str, str]:
    """(English, Russian) words for the kind of gun, added to every query of an ambiguous name ("grenade launcher" / "гранатомёт"). "firearm" / "оружие" when the kind is unknown."""
    from wrf import launchers, magazines, rivals

    names = list(getattr(where, "names", None) or [])
    if launchers.find(gun, names) is not None:
        return TYPE_EN["launcher"], TYPE_RU["launcher"]
    # (a Colt Python is a revolver, whatever "pistol" words its names hold)
    kind = "revolver" if magazines.feed_kind(gun, where) == "revolver" else rivals.gun_type(gun)
    return (TYPE_EN.get(kind or "", "firearm"), TYPE_RU.get(kind or "", "оружие"))


def with_type(text: str, lang: str | None, en: str, ru: str) -> str:
    """The query with the gun type added, unless it already has a weapon word."""
    if WEAPON_WORD.search(text or ""):
        return text
    cyr = bool(re.search(r"[а-яё]", text or "", re.IGNORECASE)) or lang == "ru"
    return f"{text} {ru if cyr else en}"


def title_ok(text: str, maker_words: set[str], local_names: set[str]) -> bool:
    """For an ambiguous name: the title / address holds a weapon word, a maker word or the gun's local name."""
    if WEAPON_WORD.search(text or ""):
        return True
    low = " " + normalise(text) + " "
    return any(f" {m} " in low for m in maker_words) or any(n and normalise(n) in low for n in local_names)
