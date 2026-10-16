"""Fallback when every search engine is blocked for the run: search a few verified sites on their own search pages.

regions.toml [direct_search] lists sites whose own search page robots.txt allows (checked by the page fetcher too). For
each: the search page is read, the links to item pages that name the gun are followed (at most MAX_ITEMS per site), and the
pictures on those pages become candidates (source "direct"). The run summary says plainly that the search engines were
unavailable. Sites whose search page is disallowed (digitaltmuseum.org: /search/) cannot be used this way.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus, urljoin, urlparse

from wrf import blocklist, expand, guard
from wrf.models import Candidate
from wrf.origin import Origin, normalise
from wrf.origin import load_regions

MAX_ITEMS = 6  # item pages followed per site
_LINK = re.compile(r"""<a\s[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)


def templates() -> dict[str, str]:
    return dict(load_regions().get("direct_search", {}))


def search_names(gun: str, origin: Origin | None) -> list[str]:
    names = [gun]
    if origin:
        names += [v for k, v in origin.labels.items() if k in ("en", "de", "ru", "cs", "pl") and v]
    return list(dict.fromkeys(names))[:3]


def _words(names: list[str]) -> set[str]:
    out: set[str] = set()
    for n in names:
        out |= {w for w in normalise(n).split() if len(w) >= 2}
    return out


def item_links(html: str, base: str, names: list[str]) -> list[str]:
    """Same-site links whose address or text names the gun (all its words, so 'luger p08' needs both)."""
    host = urlparse(base).hostname or ""
    need = [set(normalise(n).split()) for n in names if normalise(n)]
    out: list[str] = []
    for href, text in _LINK.findall(html or ""):
        url = urljoin(base, href.replace("&amp;", "&"))
        u = urlparse(url)
        if u.scheme not in ("http", "https") or (u.hostname or "") != host or url == base or url in out:
            continue
        blob = set(normalise(re.sub(r"<[^>]+>", " ", text) + " " + u.path + " " + u.query).split())
        if any(words and words <= blob for words in need):
            out.append(url)
    return out


def run(gun: str, origin: Origin | None, fetch, bl: blocklist.Blocklist, *, sites: dict[str, str] | None = None,
        max_items: int = MAX_ITEMS) -> tuple[list[Candidate], list[str]]:
    """(candidates, sites that gave something)."""
    sites = templates() if sites is None else sites
    names = search_names(gun, origin)
    cands: list[Candidate] = []
    used: list[str] = []
    for domain, template in sites.items():
        url = template.format(q=quote_plus(names[0]))
        html = fetch(url)
        if not isinstance(html, str) or guard.page_trips(html, bl):
            continue  # unreachable, forbidden by robots.txt, or an airsoft / game page
        before = len(cands)
        for item in item_links(html, url, names)[:max_items]:
            page = fetch(item)
            if not isinstance(page, str) or guard.page_trips(page, bl):
                continue
            images, _, title = expand.parse_page(page, item)
            cands += [Candidate(i, item, domain, None, None, "direct", title=title) for i in images]
        if len(cands) > before:
            used.append(domain)
    return cands, used
