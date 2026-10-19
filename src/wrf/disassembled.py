"""Text side of the Disassembled section: words in the title / URLs that say the gun is taken apart.

The words live in regions.toml [disassembly_terms] (every region language). A hit raises
`scores.disassembled` to config.DISASSEMBLED_MIN for an image CLIP already finds somewhat taken apart (>= TEXT_FLOOR); a complete gun
is never moved by words alone.
"""

from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import unquote

from wrf import config
from wrf.blocklist import _term_pattern
from wrf.models import Candidate, ImageRecord
from wrf.origin import load_regions


TEXT_FLOOR = 0.5  # CLIP "taken apart" probability a picture needs before a title word may lift it to the bar


@lru_cache(maxsize=1)
def _patterns() -> tuple[re.Pattern, ...]:
    words: list[str] = []
    for terms in load_regions().get("disassembly_terms", {}).values():
        words += terms
    return tuple(_term_pattern(w) for w in dict.fromkeys(w.casefold() for w in words))


def text_hit(cand: Candidate) -> bool:
    text = " ".join([cand.title or "", unquote(cand.image_url or ""), unquote(cand.page_url or "")]).casefold()
    return any(p.search(text) for p in _patterns())


def apply_text(records: list[ImageRecord]) -> int:
    """Raise the score of text hits; returns how many records were raised."""
    n = 0
    for rec in records:
        # a word alone is not enough: a complete assembled gun with "field strip" in its title goes to side / angles. CLIP must already
        # see something taken apart (TEXT_FLOOR); the word then lifts it over the bar.
        if TEXT_FLOOR <= rec.scores.disassembled < config.DISASSEMBLED_MIN and text_hit(rec.candidate):
            rec.scores.disassembled = config.DISASSEMBLED_MIN
            n += 1
    return n
