"""Priority photographers (T36): images whose Wikimedia Commons file page credits them rank high.

regions.toml [priority_credits] lists the names. The Commons file page of a candidate is read once
(polite, robots.txt, Crawl-delay) and searched for a name; a match sets `candidate.credit`. Such an image
is no longer treated as "mainstream" (Wikimedia normally ranks last) and gets a ranking bonus; the credit and the
licence go into sources.csv. Only Commons file pages are read, at most MAX_PAGES per run.
"""

from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import urlparse

from wrf.models import ImageRecord
from wrf.origin import load_regions

MAX_PAGES = 15
BONUS = 0.15  # added to the rank score of a priority photographer's image


@lru_cache(maxsize=1)
def names() -> tuple[str, ...]:
    return tuple(load_regions().get("priority_credits", {}).get("names", []))


def is_file_page(url: str | None) -> bool:
    u = urlparse(url or "")
    return (u.hostname or "").endswith("commons.wikimedia.org") and u.path.startswith("/wiki/File:")


def scan(html: str, wanted: tuple[str, ...] | None = None) -> str:
    """The first priority name found in the page's text ("" if none)."""
    text = re.sub(r"<[^>]+>", " ", html or "")
    flat = " ".join(text.split()).casefold()
    for name in wanted if wanted is not None else names():
        if name.casefold() in flat:
            return name
    return ""


def mark(records: list[ImageRecord], fetch, limit: int = MAX_PAGES) -> int:
    """Read the Commons file pages of `records` and set `candidate.credit`. Returns how many were marked."""
    if not names():
        return 0
    marked, read = 0, 0
    for rec in records:
        c = rec.candidate
        if not is_file_page(c.page_url) or c.credit:
            continue
        if read >= limit:
            break
        read += 1
        html = fetch(c.page_url)
        if isinstance(html, str):
            who = scan(html)
            if who:
                c.credit, marked = who, marked + 1
    return marked


def is_priority(c) -> bool:
    return bool(getattr(c, "credit", ""))
