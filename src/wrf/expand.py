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

from wrf import blocklist, config, download, fullsize, guard, learned
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.sites import is_mainstream, normalise

EXPAND_PAGES = 12  # source pages expanded per run
PER_DOMAIN = 2  # ... at most this many from one site, so one forum cannot use the whole budget
THREAD_PAGES = 3  # pages followed per forum thread (the first one included)
BUDGET_SECONDS = 90.0  # time spent fetching pages; the rest of the pages are skipped
PER_PAGE = 60  # candidates taken from one page
MAX_NEW = 150  # candidates per run
WAYBACK_MAX = 15  # dead links retried through the Web Archive per run
PAGE_BYTES = 1_500_000  # forum pages are long

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")
_LAZY = ("data-src", "data-original", "data-lazy-src", "data-url", "data-full", "data-large",
         "data-zoom-image", "data-lb-src", "data-image", "data-full-url", "data-hi-res-src")
_JUNK = re.compile(
    r"avatar|emoji|emoticon|smilie|icon|logo|sprite|banner|badge|favicon|spacer|blank\.|loader|"
    r"placeholder|gravatar|captcha|/ads?/|advert|/flags?/|/rank|/badges?/|pixel|tracking|1x1",
    re.IGNORECASE,
)
# Blocks that are not the page's own gallery: related / similar / recommended / other listings, sidebars, menus, footers, comments ...
# Pictures inside them belong to OTHER guns (an auction lot page lists a dozen unrelated lots), so they are not collected.
_SKIP_BLOCK = re.compile(
    r"related|similar|recommend|also[-_ ]?(viewed|bought|like|seen)|you[-_ ]?(may|might)|more[-_ ]?(from|like|items|products)|"
    r"other[-_ ]?(listings|items|products|lots|guns|offers|auctions)|suggest|upsell|cross[-_ ]?sell|sidebar|widget|footer|"
    r"navigation|(^|[-_ ])nav([-_ ]|$)|menu|comment|advert|promo|recently|popular|trending|latest[-_ ]|top[-_ ]?(sellers|rated)|"
    r"you[-_ ]?viewed|history|newsletter|breadcrumb",
    re.IGNORECASE,
)
_SKIP_TAGS = {"aside", "nav", "footer", "header"}
_VOID_TAGS = {"img", "br", "hr", "input", "meta", "link", "source", "area", "base", "col", "embed", "param", "track", "wbr"}
_NEXT_TEXT = {"next", "next page", "next »", "›", "»", "→", ">", "следующая", "далее", "вперед", "weiter",
              "další", "dalsi", "dalej", "następna", "nastepna"}


def is_image_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(IMAGE_EXT)


def largest_srcset(value: str) -> str:
    """The URL with the biggest width/density descriptor in a srcset attribute ("" if none)."""
    best, best_size = "", -1.0
    for part in value.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        size = 1.0
        if len(bits) > 1:
            try:
                size = float(bits[1].rstrip("wx"))
            except ValueError:
                pass
        if size > best_size:
            best, best_size = bits[0], size
    return best


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.images: list[str] = []
        self.next: str | None = None
        self._in_title = False
        self._a_href = ""  # href of the enclosing <a> when it points to an image file
        self._a_next = ""
        self._a_any = ""  # href of the enclosing <a>, whatever it points to
        self._a_text = ""
        self._stack: list[tuple[str, bool]] = []  # open elements and whether each one is a skipped block
        self._skip = 0  # how many skipped blocks we are inside
        self.skipped = 0  # pictures left out because they sat inside such a block

    def _add(self, url: str) -> None:
        if url and not url.startswith("data:"):
            if self._skip:
                self.skipped += 1
            else:
                self.images.append(url.strip())

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag not in _VOID_TAGS:
            bad = config.GUN_RULES and tag in _SKIP_TAGS or config.GUN_RULES and bool(_SKIP_BLOCK.search(" ".join((a.get("class", ""), a.get("id", ""), a.get("aria-label", "")))))
            self._stack.append((tag, bad))
            self._skip += bad
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "og:image:url"):
            self._add(a.get("content", ""))
        elif tag == "link" and "next" in a.get("rel", "").lower().split() and a.get("href"):
            self.next = self.next or a["href"]
        elif tag == "a":
            href = a.get("href", "")
            self._a_href = href if is_image_url(href) else ""
            self._a_next = href if "next" in a.get("rel", "").lower().split() else ""
            self._a_any = href
            self._a_text = ""
            if self._a_href:
                self._add(href)
            if self._a_next:
                self.next = self.next or self._a_next
        elif tag == "img":
            if self._a_href:  # a link to the full-size file is already taken; the <img> is its thumbnail
                return
            big = largest_srcset(a.get("srcset", "") or a.get("data-srcset", ""))
            self._add(big or next((a[k] for k in _LAZY if a.get(k)), "") or a.get("src", ""))
        elif tag in ("source",):
            self._add(largest_srcset(a.get("srcset", "")))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):  # close the matching element (and any element left unclosed inside it)
            if self._stack[i][0] == tag:
                self._skip -= sum(1 for _, bad in self._stack[i:] if bad)
                del self._stack[i:]
                break
        if tag == "title":
            self._in_title = False
        elif tag == "a":
            text = self._a_text.strip().lower()
            if self._a_any and not is_image_url(self._a_any) and fullsize.FULL_TEXT.match(text):
                self._add(self._a_any)  # "Full size", "Original", "Vollbild" ... may point to a viewer URL
            if not self.next and text in _NEXT_TEXT and self._a_any:
                self.next = self._a_any
            self._a_href = self._a_next = self._a_any = ""

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        self._a_text += data


def parse_page(html: str, base_url: str, stats: dict | None = None) -> tuple[list[str], str | None, str]:
    """(absolute image URLs in page order, next-page URL or None, page title). Pictures inside related / similar / recommended /
    sidebar blocks are left out; `stats["skipped"]` counts them when a dict is given."""
    parser = _Page()
    try:
        parser.feed(html)
    except Exception:  # broken markup: keep what was read
        pass
    if stats is not None:
        stats["skipped"] = stats.get("skipped", 0) + parser.skipped
    out: list[str] = []
    for raw in parser.images:
        url = urljoin(base_url, raw)
        if urlparse(url).scheme in ("http", "https") and url not in out and not _JUNK.search(url):
            out.append(url)
    nxt = urljoin(base_url, parser.next) if parser.next else None
    return out[:PER_PAGE], nxt, parser.title.strip()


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
                 limit: int = EXPAND_PAGES, per_domain: int = PER_DOMAIN) -> list[Candidate]:
    """Source pages of the best-ranked images, round-robin over the sections, best first."""
    sections = [v for v in board.values() if v]
    ordered: list[ImageRecord] = []
    for rank in range(max((len(v) for v in sections), default=0)):
        ordered += [v[rank] for v in sections if rank < len(v)]
    chosen: list[Candidate] = []
    seen_pages: set[str] = set()
    per: dict[str, int] = {}
    for rec in ordered:
        c = rec.candidate
        page = c.page_url or ""
        host = blocklist.host_of(page)
        if (urlparse(page).scheme not in ("http", "https") or page in seen_pages or c.timestamp is not None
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


def parse_pdfs(html: str, base_url: str) -> list[str]:
    """Absolute URLs of PDF files linked from a page, in page order."""
    out: list[str] = []
    for raw in re.findall(r"""href\s*=\s*["']([^"'#]+\.pdf(?:\?[^"'#]*)?)(?:#[^"']*)?["']""", html or "", re.IGNORECASE):
        url = urljoin(base_url, raw.replace("&amp;", "&"))
        if urlparse(url).scheme in ("http", "https") and url not in out:
            out.append(url)
    return out


MAX_PAGE_WORKERS = 8  # sites read at the same time; one site is always read by one worker, one request at a time, with its delay


def _read_site(pages: list[Candidate], fetch: guard.Fetch, bl: blocklist.Blocklist, thread_pages: int, deadline: float,
               clock: Callable[[], float], stats: dict | None = None) -> list[tuple[int, list[str], str, str, str]]:
    """Read one site's chosen pages (and the next pages of a thread) in order. Returns (page index, images, page url, title, PDFs)."""
    out = []
    for index, cand in pages:
        url, visited = cand.page_url, set()
        for _ in range(thread_pages):
            if clock() > deadline or url in visited:
                break
            visited.add(url)
            html = fetch(url)
            if html is None or html is guard.DISALLOWED or guard.page_trips(html, bl):
                break  # unreadable, forbidden by robots.txt, or an airsoft / game page
            images, nxt, title = parse_page(html, url, stats)
            out.append((index, images, url, title, parse_pdfs(html, url)))
            if not nxt or blocklist.host_of(nxt) != blocklist.host_of(url):
                break
            url = nxt
    return out


def collect(pages: list[Candidate], fetch: guard.Fetch, bl: blocklist.Blocklist, *, pdfs: list[str] | None = None,
            budget: float = BUDGET_SECONDS,
            thread_pages: int = THREAD_PAGES, max_new: int = MAX_NEW,
            clock: Callable[[], float] = time.monotonic, workers: int = MAX_PAGE_WORKERS,
            stats: dict | None = None) -> tuple[int, list[Candidate]]:
    """Fetch the pages and return (pages read, new candidates). Stops at the time budget.

    Pages of different sites are read at the same time (up to `workers`); every site still gets one request at a time with its
    delay, so the load on a site is the same as before. The result is put back in the order of `pages`."""
    deadline = clock() + budget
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
    for index, images, url, title, page_pdfs in reads:
        if len(found) >= max_new:
            break
        read += 1
        if pdfs is not None:
            pdfs += [u for u in page_pdfs if u not in pdfs]
        for image in images:
            if image not in known:
                known.add(image)
                found.append(Candidate(image, url, pages[index].domain, None, None, "expand", title=title))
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
