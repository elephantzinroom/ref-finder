"""Find full-size originals for thumbnails by following the result's source page.

Search engines often return a thumbnail (or the page only reports a small size). The
source page usually names the real picture in `og:image` / `twitter:image` / `image_src`.
We fetch each page politely (per-domain delay, size cap, timeout), take those URLs,
download them through the normal downloader, and let the usual checks judge real size.
"""

from __future__ import annotations

import asyncio
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from wrf import blocklist, config, download, learned
from wrf.models import Candidate, ImageRecord

HOST_SECONDS = 120.0  # the waiting one site may cost this step (its Crawl-delay x pages): forum.guns.ru asks 30 s a page, so only 4 of its pages are followed
TOTAL_SECONDS = 300.0  # the whole step stops asking for pages after this long
PAGE_BYTES = 512 * 1024  # enough to reach <head>, small enough to be polite
_META_KEYS = {"og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"}


class _HeadParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in _META_KEYS and a.get("content"):
                self.urls.append(a["content"].strip())
        elif tag == "link" and "image_src" in a.get("rel", "").lower() and a.get("href"):
            self.urls.append(a["href"].strip())


def find_original_urls(html: str, base_url: str) -> list[str]:
    """Absolute http(s) image URLs a page advertises as its main picture, in page order."""
    parser = _HeadParser()
    try:
        parser.feed(html)
    except Exception:  # broken markup: use whatever was parsed before the error
        pass
    out: list[str] = []
    for raw in parser.urls:
        url = urljoin(base_url, raw)
        if urlparse(url).scheme in ("http", "https") and url not in out:
            out.append(url)
    return out


async def _page_urls(
    client: httpx.AsyncClient,
    cand: Candidate,
    throttle: download.DomainThrottle,
    sem: asyncio.Semaphore,
    deadline: float = float("inf"),
) -> list[str]:
    page = cand.page_url or ""
    if urlparse(page).scheme not in ("http", "https") or time.monotonic() > deadline:
        return []
    host = urlparse(page).hostname or ""
    try:
        async with sem:
            await throttle.wait(host)
            if time.monotonic() > deadline:
                return []
            async with client.stream("GET", page) as resp:
                resp.raise_for_status()
                if "html" not in resp.headers.get("content-type", "html").lower():
                    return []
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) >= PAGE_BYTES:
                        break
        return find_original_urls(body.decode(resp.encoding or "utf-8", errors="replace"), page)
    except Exception:  # a dead or hostile page just means no upgrade for this one
        return []
    finally:
        throttle.finished(host)  # (0.21.2: a known image CDN host lets only CDN_PARALLEL requests in at once; without this the 4th page of such a host waited for ever)


async def _collect(
    cands: list[Candidate], delay: float, transport: httpx.AsyncBaseTransport | None
) -> list[list[str]]:
    throttle = download.DomainThrottle(delay)
    sem = asyncio.Semaphore(4)
    deadline = time.monotonic() + TOTAL_SECONDS
    async with httpx.AsyncClient(
        headers={"User-Agent": config.USER_AGENT},
        timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT),
        follow_redirects=True,
        transport=transport,
    ) as client:
        return await asyncio.gather(*(_page_urls(client, c, throttle, sem, deadline) for c in cands))


def upgrade(
    thumbnails: list[Candidate],
    cache_dir: Path,
    *,
    limit: int = config.MAX_UPGRADES,
    delay: float = config.DOMAIN_DELAY,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ImageRecord]:
    """Try to replace small results with the page's own main image.

    At most `limit` source pages are fetched (one per distinct page URL). Returns records
    for the originals that downloaded; the caller still runs the usual quality checks.
    """
    seen: set[str] = set()
    pages: list[Candidate] = []
    per_host: dict[str, int] = {}
    pace = download.DomainThrottle(delay)
    for cand in thumbnails:
        host = blocklist.host_of(cand.page_url)
        allowed = max(1, int(HOST_SECONDS // max(pace._delay_for(host), 0.001))) if host else 1000
        if per_host.get(host, 0) >= allowed:
            continue  # a slow site (long Crawl-delay) gets only the pages that fit its share of the time
        if any(blocklist.domain_matches(host, d) for d in learned.NOT_SOURCES):
            continue  # platforms (VK, Facebook, YouTube ...) need a login to show the real picture: never fetched
        if cand.page_url and cand.page_url not in seen:
            seen.add(cand.page_url)
            per_host[host] = per_host.get(host, 0) + 1
            pages.append(cand)
        if len(pages) >= limit:
            break
    if not pages:
        return []
    url_lists = asyncio.run(_collect(pages, delay, transport))
    originals: list[Candidate] = []
    known = {c.image_url for c in thumbnails}
    for cand, urls in zip(pages, url_lists):
        for url in urls[:2]:  # the page's first two advertised pictures at most
            if url not in known:
                known.add(url)
                # credit the source page's domain: site ranking is about where it came from
                originals.append(Candidate(url, cand.page_url, cand.domain, None, None, "page"))
    results = download.fetch_all(originals, cache_dir, delay=delay, transport=transport)
    return download.to_records(results)
