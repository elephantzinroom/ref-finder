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

from wrf import wikimedia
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


# Wikimedia answers "400 Use thumbnail sizes listed" for a thumbnail width it does not list (1200px): the ORIGINAL file is asked for instead (0.21.1)
_WIKI_THUMB = re.compile(r"^(https?://upload\.wikimedia\.org/wikipedia/[a-z]+)/thumb/([0-9a-f]/[0-9a-f]{2}/([^/]+))/\d+px-[^/]+$", re.IGNORECASE)
WIKI_WIDTHS = (20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920, 3840)


def wikimedia_original(url: str) -> str:
    """upload.wikimedia.org/.../thumb/a/ab/File.jpg/1200px-File.jpg -> .../a/ab/File.jpg (never for an SVG, whose thumbnail is a rendering)."""
    m = _WIKI_THUMB.match(url)
    if not m:
        return url
    if m.group(3).lower().endswith(".svg"):  # an SVG thumbnail is a rendering: only a width Wikimedia lists is asked for (an unlisted one answers 400)
        w = re.search(r"/(\d+)px-[^/]+$", url)
        return url if (not w or int(w.group(1)) in WIKI_WIDTHS) else re.sub(r"/\d+px-", "/1280px-", url)
    width = re.search(r"/(\d+)px-[^/]+$", url)
    if width and int(width.group(1)) in WIKI_WIDTHS:
        return url  # a width Wikimedia lists: fine as it is
    return f"{m.group(1)}/{m.group(2)}"


def upgrade_url(url: str) -> str:
    """The bigger version of an image URL by the first matching rule, else the URL unchanged."""
    url = wikimedia.thumbnail(wikimedia_original(url))  # (0.28) Commons pictures are asked for as a thumbnail of a width Wikimedia lists, never the original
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
