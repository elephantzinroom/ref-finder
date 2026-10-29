"""Fallback when every search engine is blocked for the run: search a few verified sites on their own search pages.

regions.toml [direct_search] lists sites whose own search page robots.txt allows (checked by the page fetcher too). For
each: the search page is read, the links to item pages that name the gun are followed (at most MAX_ITEMS per site), and the
pictures on those pages become candidates (source "direct"). The run summary says plainly that the search engines were
unavailable. Sites whose search page is disallowed (digitaltmuseum.org: /search/) cannot be used this way.
"""

from __future__ import annotations

import re
from urllib.parse import quote, quote_plus, urljoin, urlparse

from wrf import blocklist, expand, guard, museum_pages, search_name
from wrf.models import Candidate
from wrf.origin import Origin, normalise
from wrf.origin import load_regions

MAX_ITEMS = 6  # item pages followed per site
_LINK = re.compile(r"""<a\s[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)


def templates() -> dict[str, str]:
    return dict(load_regions().get("direct_search", {}))


def search_names(gun: str, origin: Origin | None) -> list[str]:
    """The names a site's own search page is asked, best first: the SEARCH NAME of the run ("HK G3", pass it as `gun`), the gun's other full names
    (variants: "Heckler & Koch G3") and its local names, then the spaced form (auction houses write "MP 40" and "P 08" where the typed name is MP40 / P08).
    The bare typed text ("g3") is not asked unless nothing better is known (R18b)."""
    names = [gun]
    if origin:
        names += [v for v in origin.variants[:2] if not search_name.is_bare(v)]
        names += [v for k, v in origin.labels.items() if k in ("en", "de", "ru", "cs", "pl") and v]
    names = list(dict.fromkeys(names))
    spaced = [re.sub(r"([A-Za-z])(\d)", r"\1 \2", n) for n in names]
    return list(dict.fromkeys(names + [n for n in spaced if n not in names]))[:4]


def _words(names: list[str]) -> set[str]:
    out: set[str] = set()
    for n in names:
        out |= {w for w in normalise(n).split() if len(w) >= 2}
    return out


_LANG_PREFIX = re.compile(r"^/[a-z]{2}(?:-[a-z]{2})?(?=/)")


def _same_listing(url: str, base: str) -> bool:
    """The search page itself in another language (/fr/search/...), the site's front page or a next-page link of the results: not an item."""
    u, b = urlparse(url), urlparse(base)
    path, bpath = _LANG_PREFIX.sub("", u.path).rstrip("/"), _LANG_PREFIX.sub("", b.path).rstrip("/")
    return path == "" or path == bpath or "/page/" in u.path or re.search(r"(?:^|&)(?:page|p)=\d", u.query) is not None


def item_links(html: str, base: str, names: list[str]) -> list[str]:
    """Same-site links whose address or text names the gun (all its words, so 'luger p08' needs both); never the search page again, the front page or paging."""
    host = urlparse(base).hostname or ""
    need = [set(normalise(n).split()) for n in names if normalise(n)]
    out: list[str] = []
    for href, text in _LINK.findall(html or ""):
        url = quote(urljoin(base, href.replace("&amp;", "&")), safe=":/?&=%#+@,;~-_.!*()'")  # (Hermann Historica writes a space into its result links)
        u = urlparse(url)
        if u.scheme not in ("http", "https") or (u.hostname or "") != host or url == base or url in out or _same_listing(url, base):
            continue
        blob = set(normalise(re.sub(r"<[^>]+>", " ", text) + " " + u.path + " " + u.query).split())
        if any(words and words <= blob for words in need):
            out.append(url)
    return out


def run(gun: str, origin: Origin | None, fetch, bl: blocklist.Blocklist, *, sites: dict[str, str] | None = None,
        max_items: int = MAX_ITEMS, limits: dict[str, int] | None = None) -> tuple[list[Candidate], list[str]]:
    """(candidates, sites that gave something). `limits`: {domain: item pages} for sites that get fewer than `max_items` (low priority)."""
    sites = templates() if sites is None else sites
    names = search_names(gun, origin)
    cands: list[Candidate] = []
    used: list[str] = []
    for domain, template in sites.items():
        before = len(cands)
        for name in names[:3]:  # the typed name first, then its other names and the spaced form (MP 40): a site knows one of them
            url = template.format(q=quote_plus(name))
            html = fetch(url)
            if not isinstance(html, str) or guard.page_trips(html, bl):
                continue  # unreachable, forbidden by robots.txt, or an airsoft / game page
            for item in item_links(html, url, names)[:(limits or {}).get(domain, max_items)]:
                page = fetch(item)
                if not isinstance(page, str) or guard.page_trips(page, bl):
                    continue
                images, _, title = expand.parse_page(page, item)
                more, licence = museum_pages.read(item, page)  # Europeana: the full-size download and the item's own licence
                images = more + [i for i in images if i not in more]
                cands += [Candidate(i, item, domain, None, None, "direct", title=title, licence=licence) for i in images]
            if len(cands) > before:
                break
        if len(cands) > before:
            used.append(domain)
    return cands, used
