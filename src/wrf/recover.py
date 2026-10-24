"""Images that will not download directly (NEXT_TASKS section 14): try Yandex's copy, then the Web Archive.

A shop or forum may block us, be geo-restricted or answer with an empty page while the picture itself is
still reachable. Order of attempts, recorded in sources.csv column `fetched_via`:
  original  the image URL from the search result (the normal download)
  yandex    Yandex's cached full-size copy of that same picture (avatars.mds.yandex.net), found on one
            Yandex Images results page (3 s between requests, at most MAX_LOOKUPS per run; stops for the run
            at the first captcha / block, never works around it)
  archive   the Wayback copy (expand.repair)
A page that fails to load is never a reason to call a source bad when its image downloads.
"""

from __future__ import annotations

import html as htmllib
import json
import re
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from wrf import config, download, expand, runctl
from wrf.models import Candidate, ImageRecord

MAX_LOOKUPS = 8  # Yandex pages per run
YANDEX_DELAY = 3.0
SEARCH = "https://yandex.ru/images/search"


def normalise(url: str) -> str:
    u = urlparse(url or "")
    return f"{(u.hostname or '').lower().removeprefix('www.')}{u.path}".rstrip("/")


def parse_entities(page: str) -> list[dict]:
    """The result entities (image items with their viewer data) of a Yandex Images page."""
    text = htmllib.unescape(page or "")
    m = re.search(r'"entities"\s*:\s*(?=\{)', text)
    if not m:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(text[m.end():])
    except ValueError:
        return []
    return [e for e in data.values() if isinstance(e, dict)]


def copy_for(page: str, image_url: str) -> str:
    """Yandex's own full-size copy of `image_url` on that results page ("" if it is not there)."""
    want = normalise(image_url)
    best, best_px = "", 0
    for e in parse_entities(page):
        viewer = e.get("viewerData") or {}
        options = (viewer.get("preview") or []) + (viewer.get("dups") or [])
        own = normalise(e.get("origUrl", "")) == want
        for o in options:
            same = normalise((o.get("origin") or {}).get("url", "")) == want
            if not (same or own and o in (viewer.get("preview") or [])):
                continue
            px = int(o.get("w") or 0) * int(o.get("h") or 0)
            url = o.get("url") or ""
            if url and px > best_px:
                best, best_px = ("https:" + url if url.startswith("//") else url), px
    return best


VK_HOSTS = ("vk.com", "vk.ru", "vk.me", "userapi.com", "vkuser.net", "vk-cdn.net", "vkontakte.ru")
MAX_BIGGER = 10  # VK pictures per run that get a bigger copy from the results page
BIGGER_MIN_SIDE = 1200  # the copy must be at least this big on its long side (the floor of the board) ...
BIGGER_RATIO = 1.5  # ... and at least this many times the pixels of the VK picture


def is_vk(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in VK_HOSTS)


def bigger_dup(entity: dict, width: int, height: int) -> tuple[str, int, int, str] | None:
    """(Yandex copy url, w, h, the other site's picture url) of the biggest copy of this picture ON ANOTHER SITE that Yandex lists next to the result
    ("other sizes / the same picture elsewhere": `viewerData.dups`), or None when none is clearly bigger than w x h and the board's floor."""
    best = None
    for o in (entity.get("viewerData") or {}).get("dups") or []:
        w, h, url, origin = int(o.get("w") or 0), int(o.get("h") or 0), o.get("url") or "", (o.get("origin") or {}).get("url", "")
        if not url or not origin or is_vk(origin) or max(w, h) < BIGGER_MIN_SIDE or w * h < BIGGER_RATIO * max(1, width * height):
            continue
        if best is None or w * h > best[1] * best[2]:
            best = ("https:" + url if url.startswith("//") else url, w, h, origin)
    return best


def use_bigger_copies(items: list[Candidate], page: str, left: int) -> tuple[list[Candidate], int]:
    """VK pictures of one Yandex results page (at most `left`) are replaced by a bigger copy of the same picture from another site, when the page lists
    one: the copy is downloaded (via "yandex other size ...", the other site's address is recorded), the VK address stays as `original_url`, the VK
    page stays the source page, so sources.csv names both. No extra request is made: the data is on the page that found the picture. Returns
    (items, how many were replaced)."""
    if left <= 0 or not any(is_vk(c.image_url) for c in items):
        return items, 0
    entities = {normalise(e.get("origUrl", "")): e for e in parse_entities(page)}
    out, used = [], 0
    for c in items:
        e = entities.get(normalise(c.image_url)) if used < left and is_vk(c.image_url) else None
        big = bigger_dup(e, int(c.width or e.get("origWidth") or 0), int(c.height or e.get("origHeight") or 0)) if e else None
        if big:
            url, w, h, origin = big
            c = replace(c, image_url=url, width=w, height=h, original_url=c.original_url or c.image_url, via=f"yandex other size ({origin})", fallback_url=c.image_url)
            used += 1
        out.append(c)
    return out, used


class YandexCopies:
    """Polite, stop-at-captcha lookups of Yandex's copy of a picture."""

    def __init__(self, transport: httpx.BaseTransport | None = None, delay: float = YANDEX_DELAY,
                 limit: int = MAX_LOOKUPS):
        self.delay, self.limit, self.used, self.blocked, self._last = delay, limit, 0, False, 0.0
        self._client = httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=httpx.Timeout(20.0, connect=config.CONNECT_TIMEOUT),
                                    follow_redirects=True, transport=transport)

    def find(self, cand: Candidate) -> str:
        if self.blocked or self.used >= self.limit:
            return ""
        self.used += 1
        name = Path(urlparse(cand.image_url).path).stem
        text = f"{urlparse(cand.image_url).hostname or ''} {name}"
        gap = self._last + self.delay - time.monotonic()
        if gap > 0 and self.delay:
            runctl.current().sleep(gap, "the archive")
        self._last = time.monotonic()
        try:
            r = self._client.get(SEARCH, params={"text": text})
        except httpx.HTTPError:
            return ""
        flat = (str(r.url) + r.text[:20000]).lower()
        if r.status_code in (403, 429) or "captcha" in flat:
            self.blocked = True  # a robot check: stop for this run, never work around it
            return ""
        return copy_for(r.text, cand.image_url)


def recover(results: list[download.FetchResult], cache_dir: Path, yandex: YandexCopies | None = None,
            **kwargs) -> list[ImageRecord]:
    """Records for pictures that failed directly but came from Yandex's copy or the Web Archive."""
    failed = [r for r in results if not r.ok and urlparse(r.candidate.image_url).scheme in ("http", "https")
              and "skipped:" not in (r.error or "")]  # a skipped slow site is not a dead link
    out: list[ImageRecord] = []
    tries: list[Candidate] = []
    mapping: dict[str, Candidate] = {}
    yandex = yandex if yandex is not None else YandexCopies()
    for r in failed:
        c = r.candidate
        if "web.archive.org" in c.image_url or "avatars.mds.yandex.net" in c.image_url:
            continue
        mirror = yandex.find(c)
        if mirror:
            copy = replace(c, image_url=mirror, original_url=c.original_url or c.image_url, via="yandex",
                           width=None, height=None, fallback_url="")
            tries.append(copy)
            mapping[mirror] = c
    if tries:
        for rec in download.to_records(download.fetch_all(tries, cache_dir, **kwargs)):
            out.append(rec)
    got = {r.candidate.original_url for r in out}
    rest = [r for r in failed if r.candidate.image_url not in got]
    out += expand.repair(rest, cache_dir, **kwargs)
    return out
