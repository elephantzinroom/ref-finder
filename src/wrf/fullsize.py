"""Full-size rule (T-18): when an image has a known bigger version, download the bigger one.

Two mechanisms: (1) URL rules in regions.toml [[fullsize_rules]] (swisswaffen: /bilder/ -> /full/bilder/;
Serbian MoD: thumbnail "i_" prefix); the original URL is kept as a fallback if the big one fails;
(2) links on pages whose text means "full size" in any region language (expand.py). The duplicate check
then keeps the largest copy of each picture, so the thumbnail disappears.
"""

from __future__ import annotations

import re
from dataclasses import replace
from functools import lru_cache

from wrf.models import Candidate
from wrf.origin import load_regions

# link text that means "the bigger version" (lower-case, whole text of the link)
FULL_TEXT = re.compile(
    r"^\s*(?:full[- ]?size(?:\s*\(.*\))?|vollformat(?:\s*\(.*\))?|full format|original(?:\s+size)?|download|zoom|enlarge|view full(?: size)?|"
    r"vollbild|originalgr(?:ö|o|oe)sse|gr(?:ö|o|oe)sseres bild|vergr(?:ö|o|oe)(?:ß|ss)ern|plein [ée]cran|"
    r"agrandir|taille r[ée]elle|полный размер|оригинал|увеличить|скачать|plná velikost|plna velikost|"
    r"originál|zvětšit|pełny rozmiar|oryginał|powiększ|大图|原图|原始大小|查看大图|"
    r"tama[ñn]o completo|dimensione reale|tamanho original)\s*$",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def _rules() -> tuple[tuple[re.Pattern, str], ...]:
    out = []
    for r in load_regions().get("fullsize_rules", []):
        out.append((re.compile(r["pattern"], re.IGNORECASE), r["replace"]))
    return tuple(out)


def upgrade_url(url: str) -> str:
    """The bigger version of an image URL by the first matching rule, else the URL unchanged."""
    for pattern, repl in _rules():
        new, n = pattern.subn(repl, url, count=1)
        if n and new != url:
            return new
    return url


def upgrade(cands: list[Candidate]) -> list[Candidate]:
    """Rewrite candidates with a known big version (size unknown again, original kept as fallback); drop repeats."""
    out, seen = [], set()
    for c in cands:
        big = upgrade_url(c.image_url)
        if big != c.image_url:
            c = replace(c, image_url=big, width=None, height=None, fallback_url=c.fallback_url or c.image_url)
        if c.image_url not in seen:
            seen.add(c.image_url)
            out.append(c)
    return out


def is_original(c: Candidate) -> bool:
    """True for pictures taken from a full-size rule or from a source page (not a search-result thumbnail)."""
    return bool(c.fallback_url) or c.source in ("page", "expand")
