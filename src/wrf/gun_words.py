"""The gun words that several checks share (cleanup step C7): one list instead of a copy in each check.

Three checks ask "does this text have a gun word" and build a search pattern for it:
  * the name gate (name_gate.GUN_WORDS): KINDS only;
  * the ambiguous-name gate (ambiguity.WEAPON_WORD): KINDS, WEAPON_AND_AMMO and a few words of its own;
  * the document check (documents.FIREARM_WORD): KINDS, WEAPON_AND_AMMO and a few words of its own.
A new word for a kind of gun goes into `kinds` of data/words_gun_words.toml and all three know it.

NOT merged, on purpose (they are plain word lists with a different job each, and a merged list would change what they decide):
rivals.GUN_WORDS (words that never count as another gun's name, with the deactivated-gun words), regions._GUN_WORDS (the typed name
already has a gun word), documents.FIREARM_WORDS (words counted in a PDF's text: barrel, trigger, sight ...).
"""

from __future__ import annotations

from wrf import words

_WORDS = words.load("gun_words")

KINDS = tuple(_WORDS["kinds"])
WEAPON_AND_AMMO = tuple(_WORDS["weapon_and_ammo"])


def pattern(*more) -> str:
    """The alternatives of a search pattern: KINDS, then every list of `more` in turn."""
    return "|".join([*KINDS, *(w for part in more for w in part)])
