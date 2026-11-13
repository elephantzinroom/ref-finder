"""Open museum collections (T32): full-size image URLs and licence / credit for sources.csv.

DigitaltMuseum (Swedish and Norwegian museums, CC BY 4.0 on most objects) serves each photo through
ems.dimu.org/image/<id>?dimension=WxH, and search engines report the 1200 px version. The same id
at dimension=4000x4000 is the full-size download, so those URLs are rewritten before anything is
downloaded. The licence lives in regions.toml [licenses] (domain -> text) and ends up in the
`license` and `credit` columns of sources.csv.
"""

from __future__ import annotations

from wrf import config

import re
from dataclasses import replace
from functools import lru_cache
from urllib.parse import urlparse

from wrf import blocklist
from wrf.models import Candidate
from wrf.origin import load_regions

FULL_SIDE = config.MUSEUMS_FULL_SIDE
_DIMU = re.compile(r"^(https://ems\.dimu\.org/image/[A-Za-z0-9]+)\?dimension=\d+x\d+$")


def full_size_url(url: str) -> str:
    """The 4000 px version of a DigitaltMuseum image URL; any other URL comes back unchanged."""
    m = _DIMU.match(url)
    return f"{m.group(1)}?dimension={FULL_SIDE}x{FULL_SIDE}" if m else url


def full_size(cands: list[Candidate]) -> list[Candidate]:
    """Rewrite museum image URLs to full size (reported size unknown again), dropping repeats."""
    out, seen = [], set()
    for c in cands:
        url = full_size_url(c.image_url)
        if url != c.image_url:
            c = replace(c, image_url=url, width=None, height=None)
        if url not in seen:
            seen.add(url)
            out.append(c)
    return out


@lru_cache(maxsize=1)
def _licenses() -> dict[str, str]:
    return {k.lower(): v for k, v in load_regions().get("licenses", {}).items()}


def is_open(cand: Candidate) -> bool:
    """True when the source's licence is an open one (Creative Commons or public domain)."""
    text = attribution(cand)[0].lower()
    return text.startswith(("cc", "public domain"))


def attribution(cand: Candidate) -> tuple[str, str]:
    """(licence text, credit) for sources.csv; ("", "") when the source has no known open licence. An item's own licence (Candidate.licence) wins."""
    if cand.licence:
        title = " ".join((cand.title or "").split())
        return cand.licence, (f"{title} - {cand.page_url}" if title and cand.page_url else (cand.page_url or title))
    hosts = {blocklist.host_of(cand.page_url), blocklist.host_of(cand.image_url), cand.domain.lower()} - {""}
    for host in hosts:
        for domain, text in _licenses().items():
            if blocklist.domain_matches(host, domain):
                title = " ".join((cand.title or "").split())
                credit = f"{title} - {cand.page_url}" if title and cand.page_url else (cand.page_url or title)
                if cand.credit:
                    credit = f"Photo: {cand.credit}; {credit}"
                return text, credit
    return "", ""
