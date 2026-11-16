"""Page expansion (T30): dig deeper into the pages the best images came from.

After the first ranking, the source pages of the top images (forum threads, auction lots, shop
listings, galleries, museum objects, blog posts; never mainstream or blocked sites) are fetched
once each, politely (robots.txt, per-host delay, size cap) and every other full-size picture on
them becomes a new candidate: links to image files, lazy-loaded `data-src` images, the largest
`srcset` entry, forum attachments, `og:image`. A forum thread is followed through its "next page"
link up to THREAD_PAGES pages. The new candidates go through the same filters and sorting as
everything else (pipeline.py). Dead image links get one try at their Web Archive copy
(web.archive.org/web/2id_/<url>, a plain download: no API, no key).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

from wrf import blocklist, config, download, fullsize, guard, learned, museum_pages, runctl
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.sites import is_mainstream, normalise
from wrf.expand_page import (  # noqa: F401  (re-exported: callers and tests use expand.<name>)
    PER_PAGE,
    IMAGE_EXT,
    _LAZY,
    _JUNK,
    _SKIP_BLOCK,
    _SKIP_TAGS,
    _VOID_TAGS,
    _NEXT_TEXT,
    is_image_url,
    largest_srcset,
    _Page,
    parse_page,
)

EXPAND_PAGES = config.EXPAND_EXPAND_PAGES
PER_DOMAIN = config.EXPAND_PER_DOMAIN
THREAD_PAGES = config.EXPAND_THREAD_PAGES
BUDGET_SECONDS = config.EXPAND_BUDGET_SECONDS
MAX_NEW = config.EXPAND_MAX_NEW
WAYBACK_MAX = config.EXPAND_WAYBACK_MAX
PAGE_BYTES = config.EXPAND_PAGE_BYTES


# Pages that list one person's posts or a search / tag / category feed are not "the page of this gun": expanding them pulls in pictures of
# every gun that person posted about (a forum profile feed gave an HK MR762, AR-15 pistols and suppressors for a SPAS-12 search).
_FEED_PAGE = re.compile(
    r"/(profile|profiles|members?|users?|author|authors|tag|tags|search|archive|archives|category|categories|feed|feeds|"
    r"whats-?new|activity|newest|latest)/|/content/page/|[?&](do|action|act)=(search|findpost|getnew|getdaily)|"
    r"[?&]type=forums_topic_post",
    re.IGNORECASE,
)


def is_feed_page(url: str) -> bool:
    return bool(_FEED_PAGE.search(url or ""))


def choose_pages(board: dict[str, list[ImageRecord]], sites: SiteList, bl: blocklist.Blocklist,
                 limit: int = EXPAND_PAGES, per_domain: int = PER_DOMAIN, named: Callable[[ImageRecord], bool] | None = None) -> list[Candidate]:
    """Source pages of the best-ranked images, round-robin over the sections, best first. With `named` (does this picture's text name the gun), the
    pages of the pictures that name it come first (2026-11-16: the FDP-9 run dug into 80 pages of Magpul stocks and never opened a page about the gun)."""
    sections = [v for v in board.values() if v]
    ordered: list[ImageRecord] = []
    for rank in range(max((len(v) for v in sections), default=0)):
        ordered += [v[rank] for v in sections if rank < len(v)]
    if named is not None:
        ordered.sort(key=lambda rec: not named(rec))
    chosen: list[Candidate] = []
    seen_pages: set[str] = set()
    per: dict[str, int] = {}
    for rec in ordered:
        c = rec.candidate
        page = c.page_url or ""
        host = blocklist.host_of(page)
        if (urlparse(page).scheme not in ("http", "https") or page in seen_pages
                or is_image_url(page) or page == c.image_url or (config.GUN_RULES and is_feed_page(page))):
            continue
        if is_mainstream(normalise(host), sites) or any(blocklist.domain_matches(host, d) for d in learned.NOT_SOURCES):
            continue  # mainstream sites and platforms (YouTube, VK, Facebook ...) are never expanded
        if blocklist.check(Candidate(page, page, host, None, None, "expand"), bl):
            continue
        if per.get(c.domain, 0) >= per_domain:
            continue
        seen_pages.add(page)
        per[c.domain] = per.get(c.domain, 0) + 1
        chosen.append(c)
        if len(chosen) >= limit:
            break
    return chosen


_LINK = re.compile(r"""<a\b[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)
_WEB_PAGE = re.compile(r"\.(?:html?|php|aspx?|jsp|cfm)$|/$", re.IGNORECASE)
_NOT_A_MANUAL = re.compile(r"privacy|legal|cookie|terms|copyright|returns?|shipping|warranty", re.IGNORECASE)
MANUAL_LINKS = 2  # links per page followed because their words say "manual", although the address does not end in .pdf


def parse_pdfs(html: str, base_url: str) -> list[str]:
    """Absolute URLs of PDF files linked from a page, in page order: the addresses that end in .pdf, then (2026-11-16) up to MANUAL_LINKS links whose own
    words say manual / instructions and whose address is not a web page (a maker's file store: cdn.example/54455fe8-..., the FDP-9 manual). Only a file
    that answers as a PDF is ever kept (documents.download_pdfs)."""
    out: list[str] = []
    for raw in re.findall(r"""href\s*=\s*["']([^"'#]+\.pdf(?:\?[^"'#]*)?)(?:#[^"']*)?["']""", html or "", re.IGNORECASE):
        url = urljoin(base_url, raw.replace("&amp;", "&"))
        if urlparse(url).scheme in ("http", "https") and url not in out:
            out.append(url)
    from wrf import documents

    extra = 0
    for raw, inner in _LINK.findall(html or ""):
        words = " ".join(re.sub(r"<[^>]+>", " ", inner).split())
        url = urljoin(base_url, raw.replace("&amp;", "&"))
        path = urlparse(url).path
        if (extra >= MANUAL_LINKS or url in out or urlparse(url).scheme not in ("http", "https") or path in ("", "/") or _WEB_PAGE.search(path)
                or len(words) > 80 or not documents.MANUAL_WORDS.search(words) or _NOT_A_MANUAL.search(words)):
            continue
        out.append(url)
        extra += 1
    return out


MAX_PAGE_WORKERS = config.EXPAND_MAX_PAGE_WORKERS


def _read_site(pages: list[Candidate], fetch: guard.Fetch, bl: blocklist.Blocklist, thread_pages: int, deadline: float,
               clock: Callable[[], float], stats: dict | None = None) -> list[tuple[int, list[str], str, str, str, str]]:
    """Read one site's chosen pages (and the next pages of a thread) in order. Returns (page index, images, page url, title, PDFs, the item's licence)."""
    out = []
    for index, cand in pages:
        url, visited = cand.page_url, set()
        for _ in range(thread_pages):
            if clock() > deadline or url in visited or runctl.current().cancelled:
                break
            visited.add(url)
            html = fetch(url)
            if html is None or html is guard.DISALLOWED or guard.page_trips(html, bl):
                break  # unreadable, forbidden by robots.txt, or an airsoft / game page
            images, nxt, title = parse_page(html, url, stats)
            more, licence = museum_pages.read(url, html)  # Europeana item pages: the full-size download and the item's licence
            out.append((index, more + [i for i in images if i not in more], url, title, parse_pdfs(html, url), licence))
            if not nxt or blocklist.host_of(nxt) != blocklist.host_of(url):
                break
            url = nxt
    return out


def collect(pages: list[Candidate], fetch: guard.Fetch, bl: blocklist.Blocklist, *, pdfs: list[str] | None = None, pdf_sources: dict[str, str] | None = None,
            budget: float = BUDGET_SECONDS,
            thread_pages: int = THREAD_PAGES, max_new: int = MAX_NEW,
            clock: Callable[[], float] = time.monotonic, workers: int = MAX_PAGE_WORKERS,
            stats: dict | None = None) -> tuple[int, list[Candidate]]:
    """Fetch the pages and return (pages read, new candidates). Stops at the time budget.

    Pages of different sites are read at the same time (up to `workers`); every site still gets one request at a time with its
    delay, so the load on a site is the same as before. The result is put back in the order of `pages`."""
    deadline = clock() + budget
    stats = stats if stats is not None else {}  # (also carries the pictures' alt texts: stats["alts"])
    by_host: dict[str, list[tuple[int, Candidate]]] = {}
    for i, cand in enumerate(pages):
        by_host.setdefault(blocklist.host_of(cand.page_url), []).append((i, cand))
    if workers > 1 and len(by_host) > 1:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(workers, len(by_host))) as pool:
            parts = list(pool.map(lambda group: _read_site(group, fetch, bl, thread_pages, deadline, clock, stats), by_host.values()))
    else:
        parts = [_read_site(group, fetch, bl, thread_pages, deadline, clock, stats) for group in by_host.values()]
    reads = sorted((r for part in parts for r in part), key=lambda r: r[0])
    read, found, known = 0, [], set()
    for index, images, url, title, page_pdfs, licence in reads:
        if len(found) >= max_new:
            break
        read += 1
        if pdfs is not None:
            pdfs += [u for u in page_pdfs if u not in pdfs]
        if pdf_sources is not None:
            for u in page_pdfs:
                pdf_sources.setdefault(u, url)  # the page this PDF was linked from
        for image in images:
            if image not in known:
                known.add(image)
                found.append(Candidate(image, url, pages[index].domain, None, None, "expand", title=title, licence=licence, alt=stats.get("alts", {}).get(image, "")))
    return read, found[:max_new]


def wayback_url(url: str) -> str:
    """Raw saved copy of a URL (the nearest snapshot; `id_` = the original bytes, no rewriting)."""
    return f"https://web.archive.org/web/2id_/{url}"


def _is_dead(error: str | None) -> bool:
    return bool(error) and any(k in error for k in ("404", "410", "ConnectError", "Gone"))


def repair(results: list[download.FetchResult], cache_dir: Path, limit: int = WAYBACK_MAX,
           **kwargs) -> list[ImageRecord]:
    """One Web Archive try for each dead image link (404/410/host gone). Only plain downloads."""
    tries: list[Candidate] = []
    for r in results:
        c = r.candidate
        if not r.ok and _is_dead(r.error) and urlparse(c.image_url).scheme in ("http", "https") \
                and "web.archive.org" not in c.image_url and len(tries) < limit:
            tries.append(Candidate(wayback_url(c.image_url), c.page_url, c.domain, None, None, c.source,
                                   title=c.title, region=c.region, original_url=c.original_url or c.image_url,
                                   via="archive"))
    if not tries:
        return []
    return download.to_records(download.fetch_all(tries, cache_dir, **kwargs))
