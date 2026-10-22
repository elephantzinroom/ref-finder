"""The universal gate: every picture, whatever found it, must look like something about firearms (a gun, a part, a drawing, a manual page,
an accessory, a person holding a gun) and not like an unrelated object (electronics, an appliance, clothing, a medal, a sword, a grenade ...).

CLIP scores "unrelated object" against "firearm" with its own prompt sets (clip_prompts.UNRELATED_PROMPTS / FIREARM_ANY_PROMPTS). The bar is
loose (config.UNRELATED_MIN): only clearly unrelated pictures go. The gate is not a user switch.
"""

from __future__ import annotations

from wrf import accessories, config
from wrf.models import ImageRecord


def split(records: list[ImageRecord]) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(related, unrelated)."""
    gone = [r for r in records if r.scores.unrelated >= config.UNRELATED_MIN and not accessories.rifle_grenade(r.candidate)]
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
