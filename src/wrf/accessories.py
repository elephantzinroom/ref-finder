"""Accessories (pouches, holsters, bayonets, slings, cleaning kits, tools, caps / covers, cases): the text side.

CLIP scores every picture for "an accessory on its own" against "the gun or a part of it" (`Scores.accessory`; magazines count as the gun).
Words in a title or address (data/accessories.toml, every region language) can only RAISE that score for a picture CLIP already finds
somewhat accessory-like: a photo of a rifle "with bayonet" in its title is still a rifle. Above config.ACCESSORY_MIN the picture is an
accessory: dropped while the "accessories" filter is on (the default), kept in the last board section "Accessories" when it is off.
"""

from __future__ import annotations

import re
import tomllib
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from wrf import config
from wrf.blocklist import _term_pattern
from wrf.models import Candidate, ImageRecord

DATA = Path(__file__).parent / "data" / "accessories.toml"
TEXT_FLOOR = 0.3  # CLIP must already find the picture somewhat accessory-like before a word can raise it


@lru_cache(maxsize=1)
def _patterns() -> tuple[re.Pattern, ...]:
    with open(DATA, "rb") as fh:
        terms = tomllib.load(fh)["terms"]
    words = [w for lang in terms.values() for w in lang]
    return tuple(_term_pattern(w) for w in dict.fromkeys(w.casefold() for w in words))


@lru_cache(maxsize=1)
def _militaria() -> tuple[re.Pattern, ...]:
    with open(DATA, "rb") as fh:
        terms = tomllib.load(fh).get("militaria", {})
    words = [w for lang in terms.values() for w in lang]
    return tuple(_term_pattern(w) for w in dict.fromkeys(w.casefold() for w in words))


def _text(cand: Candidate) -> str:
    return " ".join([cand.title or "", unquote(cand.image_url or ""), unquote(cand.page_url or "")]).casefold()


# "... rifle with sling", "mit Bajonett", "avec baïonnette", "con funda", "с ремнём": an accessory that is only attached to a gun is not the subject
_WITH = re.compile(r"(?<![^\W_])(?:with|w/|and|plus|incl|including|mit|und|avec|et|con|y|com|с|со)[\s/.]+(?:(?:a|an|the|der|die|das|le|la|el)\s+)?(?:[^\W_]+[\s\-]+){0,2}[^\W_]+", re.IGNORECASE)


def text_hit(cand: Candidate) -> bool:
    text = _WITH.sub(" ", _text(cand))
    return any(p.search(text) for p in _patterns())


@lru_cache(maxsize=1)
def _section_patterns(name: str) -> tuple[re.Pattern, ...]:
    with open(DATA, "rb") as fh:
        terms = tomllib.load(fh).get(name, {})
    return tuple(_term_pattern(w) for w in dict.fromkeys(w.casefold() for lang in terms.values() for w in lang))


def forced_hit(cand: Candidate) -> bool:
    """A bayonet, knife or holster is the subject of the title (not "rifle with bayonet"): an accessory, whatever the scores say (0.20.6)."""
    text = _WITH.sub(" ", _text(cand))
    return any(p.search(text) for p in _section_patterns("forced"))


def forced_always_hit(cand: Candidate) -> bool:
    """A sticker, cover or wrap is the subject of the title: an accessory even when the title names the attachment it sits on."""
    text = _WITH.sub(" ", _text(cand))
    return any(p.search(text) for p in _section_patterns("forced_always"))


def mount_hit(cand: Candidate) -> bool:
    """A mount is named in the title (a "Mounts and interfaces" picture on an attachment board)."""
    return any(p.search(_text(cand)) for p in _section_patterns("mount"))


def part_hit(cand: Candidate) -> bool:
    """A part or accessory is named in the title (handguard, drum, case, sling, mag ...) and it is not just attached to a gun ("rifle with drum")."""
    text = _WITH.sub(" ", _text(cand))
    return any(p.search(text) for p in _section_patterns("parts"))


def whole_gun(s) -> bool:
    """CLIP sees a gun (the searched one) in the picture and is not very sure that an accessory is the subject: a complete gun with a sling,
    bayonet or light attached is a normal view picture, not an accessory."""
    if s.accessory_forced:
        return False
    return s.whole_gun >= config.WHOLE_GUN_MIN or (s.right_gun >= config.RIGHT_GUN_MIN and s.accessory - s.right_gun < config.ACCESSORY_MARGIN)  # (0.21.1: the whole gun in the frame is not an accessory picture)


@lru_cache(maxsize=1)
def _rifle_grenades() -> tuple[re.Pattern, ...]:
    with open(DATA, "rb") as fh:
        terms = tomllib.load(fh).get("rifle_grenade", {})
    return tuple(_term_pattern(w) for w in dict.fromkeys(w.casefold() for lang in terms.values() for w in lang))


def rifle_grenade(cand: Candidate) -> bool:
    """Title / address names a rifle grenade (fired from the gun): an accessory, never unrelated, never general militaria."""
    text = _text(cand)
    return any(p.search(text) for p in _rifle_grenades())


def militaria_hit(cand: Candidate) -> bool:
    """General militaria words (medal, sword, grenade, helmet, uniform ...) and no gun-accessory word."""
    text = _text(cand)
    return any(p.search(text) for p in _militaria()) and not any(p.search(text) for p in _patterns())


def drop_militaria(records: list[ImageRecord]) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(kept, dropped). General militaria is never a gun accessory: dropped whatever the accessories filter says. Only pictures CLIP does not
    see a gun in (accessory score at or above TEXT_FLOOR) are judged by their words, so a rifle on a "uniform and rifle" page stays."""
    gone = [r for r in records if r.scores.accessory >= TEXT_FLOOR and militaria_hit(r.candidate) and not rifle_grenade(r.candidate) and not r.scores.attach]
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone


def apply_text(records: list[ImageRecord]) -> int:
    """Raise the accessory score of text hits that CLIP already leans towards; returns how many records were raised."""
    n = 0
    for rec in records:
        s = rec.scores
        if TEXT_FLOOR <= s.accessory < config.ACCESSORY_MIN and not whole_gun(s) and text_hit(rec.candidate):
            s.accessory = config.ACCESSORY_MIN
            n += 1
    return n


def is_accessory(rec: ImageRecord) -> bool:
    if rec.scores.attach and not rec.scores.accessory_forced:  # an attachment named by its text (optic, suppressor, light, bipod ...) is not a pouch or a sling (D4)
        return False
    return rec.scores.accessory_forced or (rec.scores.accessory >= config.ACCESSORY_MIN and not whole_gun(rec.scores))


def split(records: list[ImageRecord]) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(not accessories, accessories). Text hits first raise the score of pictures CLIP already leans towards (apply_text)."""
    apply_text(records)
    for r in records:
        if forced_always_hit(r.candidate) or (forced_hit(r.candidate) and not r.scores.attach):
            r.scores.accessory = max(r.scores.accessory, config.ACCESSORY_MIN)
            r.scores.accessory_forced = True  # a bayonet / knife / holster is an accessory (0.20.6)
        r.scores.part_named = part_hit(r.candidate)
        r.scores.mount_named = mount_hit(r.candidate)
        if rifle_grenade(r.candidate):
            r.scores.accessory = max(r.scores.accessory, config.ACCESSORY_MIN)
            r.scores.accessory_forced = True  # a rifle grenade is shown with its gun: it is the subject anyway
    keep = [r for r in records if not is_accessory(r)]
    return keep, [r for r in records if is_accessory(r)]
