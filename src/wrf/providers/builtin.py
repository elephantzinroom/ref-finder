"""Built-in metasearch (PLAN_NO_DOCKER option 4, stage 1): Yandex Images and Bing Images without SearXNG or Docker.

Clean-room code written against the engines' public result pages (no SearXNG code is used). The provider speaks like the
SearXNG one (`search(query, site, limit, engines=, language=, pages=)`), so the whole pipeline works unchanged.

Politeness and rules: honest User-Agent, 2 s between requests to one engine, no cookies kept across runs, no proxies. An
engine is SKIPPED for the rest of the run when it answers with a captcha / block (HTTP 403/429, a captcha page) or
with results that have nothing to do with the query (a quiet block); nothing is done to get around that. `health()` says
what happened, and the run summary prints it. SearXNG stays the default provider.
"""

from __future__ import annotations

import html as htmllib
import json
import logging
import re
import time
from urllib.parse import urlparse

import httpx

from wrf import config, recover, runctl
from wrf.models import Candidate
from wrf.origin import normalise

log = logging.getLogger(__name__)

ENGINE_DELAY = config.BUILTIN_ENGINE_DELAY
RETRY_PAUSE = config.BUILTIN_RETRY_PAUSE
MIN_RELEVANT = config.BUILTIN_MIN_RELEVANT
EMPTY_AFTER = config.BUILTIN_EMPTY_AFTER
QUIET_PAGES = 2  # result pages in a row without a result naming the gun, after which a query is not paged further
UNRELATED_LIMIT = config.BUILTIN_UNRELATED_LIMIT
_BING_ITEM = re.compile(r'class="iusc"[^>]*\sm="([^"]+)"')
_BING_SIZE = re.compile(r'class="img_info[^"]*"><span class="nowrap">(\d+)(?:&#215;|x|×)(\d+)</span>')


class Blocked(Exception):
    """The engine showed a captcha / refused us / answered with unrelated results."""


def squash(text: str) -> str:
    """Letters and digits only, lower-case: 'АК-74' and 'ak 74' compare equal to 'ак74' / 'ak74'."""
    return re.sub(r"[\W_]+", "", text.casefold())


def query_words(query: str) -> set[str]:
    """Words to look for in results: every word of 3+ letters, plus short model names joined with their number
    (the tokens 'ak' '74' become 'ak74'), so a gun name is always among them."""
    tokens = normalise(query).split()
    words = {squash(t) for t in tokens if len(squash(t)) >= 3 and not t.isdigit()}
    for a_, b_ in zip(tokens, tokens[1:]):
        if (len(a_) < 3 or a_.isdigit() or len(b_) < 3 or b_.isdigit()) and len(squash(a_ + b_)) >= 3:
            words.add(squash(a_ + b_))
    return words


def relevant(items: list[Candidate], query: str, top: int = 30) -> bool:
    """True when enough of the first results mention a word of the query (no words to check = True)."""
    words = query_words(query)
    head = items[:top]
    if not words or not head:
        return True
    hits = sum(1 for c in head if any(w in squash(f"{c.title} {c.page_url or ''} {c.image_url}") for w in words))
    return hits / len(head) >= MIN_RELEVANT


def host_of(url: str | None) -> str:
    return (urlparse(url or "").hostname or "").removeprefix("www.")


# ---- Yandex Images --------------------------------------------------------------------------------------

def parse_yandex(page: str) -> list[Candidate]:
    out: list[Candidate] = []
    for e in recover.parse_entities(page):
        url = e.get("origUrl") or ""
        if not url.startswith(("http://", "https://")):
            continue
        snippet = e.get("snippet") or {}
        out.append(Candidate(url, snippet.get("url"), host_of(snippet.get("url") or url), e.get("origWidth") or None,
                             e.get("origHeight") or None, "builtin:yandex", title=e.get("alt") or snippet.get("title") or ""))
    return out


def yandex_blocked(response: httpx.Response) -> bool:
    flat = (str(response.url) + response.text[:20000]).lower()
    return response.status_code in (403, 429) or "showcaptcha" in flat or "smartcaptcha" in flat or "captcha" in str(response.url).lower()


# ---- Bing Images ------------------------------------------------------------------------------------------

def parse_bing(page: str) -> list[Candidate]:
    sizes = [(int(w), int(h)) for w, h in _BING_SIZE.findall(page)]
    out: list[Candidate] = []
    for i, raw in enumerate(_BING_ITEM.findall(page)):
        try:
            m = json.loads(htmllib.unescape(raw))
        except ValueError:
            continue
        url = m.get("murl") or ""
        if not url.startswith(("http://", "https://")):
            continue
        w, h = sizes[i] if i < len(sizes) else (None, None)
        out.append(Candidate(url, m.get("purl"), host_of(m.get("purl") or url), w, h, "builtin:bing", title=m.get("t") or ""))
    return out


def bing_blocked(response: httpx.Response) -> bool:
    return response.status_code in (403, 429) or "captcha" in str(response.url).lower()


# ---- Startpage Images and Brave Images --------------------------------------------------------------------
# Written from the structure of their public result pages (a JSON blob with rawImageUrl / clickUrl on Startpage, a script
# data array with properties.url on Brave). NOT verified against a live answer: from the project's network both answered a
# plain program with a block (Startpage "captcha-block" page, Brave HTTP 429), which the provider detects and respects.

_SP_ITEM = re.compile(r'\{[^{}]*"rawImageUrl"[^{}]*\}')
_BRAVE_ITEM = re.compile(
    r'title:"((?:[^"\\]|\\.)*)",url:"(https?://[^"]+)".{0,400}?properties:\{url:"(https?://[^"]+)"(?:,placeholder:"[^"]*")?'
    r'(?:,width:(\d+),height:(\d+))?', re.S)


def parse_startpage(page: str) -> list[Candidate]:
    out: list[Candidate] = []
    for raw in _SP_ITEM.findall(page):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        url = d.get("rawImageUrl") or ""
        if url.startswith(("http://", "https://")):
            out.append(Candidate(url, d.get("clickUrl"), host_of(d.get("clickUrl") or url), d.get("width") or None,
                                 d.get("height") or None, "builtin:startpage", title=d.get("title") or ""))
    return out


def startpage_blocked(response: httpx.Response) -> bool:
    flat = (str(response.url) + response.text[:3000]).lower()
    return response.status_code in (403, 429) or "captcha-block" in flat or "startpage blocked" in flat


def parse_brave(page: str) -> list[Candidate]:
    out: list[Candidate] = []
    for title, link, img, w, h in _BRAVE_ITEM.findall(page):
        out.append(Candidate(img, link, host_of(link), int(w) if w else None, int(h) if h else None, "builtin:brave",
                             title=title.encode().decode("unicode_escape", errors="ignore") if "\\" in title else title))
    return out


def brave_blocked(response: httpx.Response) -> bool:
    return response.status_code in (403, 429) or "captcha" in str(response.url).lower()


ENGINES = {
    "yandex": ("yandex images", "https://yandex.ru/images/search", lambda q, p, lang: {"text": q, "p": p - 1}, parse_yandex, yandex_blocked),
    "startpage": ("startpage images", "https://www.startpage.com/sp/search",
                  lambda q, p, lang: {"query": q, "cat": "pics", "page": p}, parse_startpage, startpage_blocked),
    "brave": ("brave images", "https://search.brave.com/images", lambda q, p, lang: {"q": q, "source": "web", "offset": p - 1},
              parse_brave, brave_blocked),
    "bing": ("bing images", "https://www.bing.com/images/search", lambda q, p, lang: {"q": q, "first": 1 + 35 * (p - 1), "count": 35}, parse_bing, bing_blocked),
}


class BuiltinProvider:
    name = "builtin"
    query_delay = 1.0  # pipeline.gather pauses this long between planned queries

    def __init__(self, transport: httpx.BaseTransport | None = None, delay: float = ENGINE_DELAY, max_pages: int = 3,
                 engines: tuple[str, ...] = ("yandex", "startpage", "brave", "bing")):
        self.delay, self.max_pages, self.enabled = delay, max_pages, engines
        self._client = httpx.Client(headers={"User-Agent": config.USER_AGENT, "Accept-Language": "en,ru;q=0.8"},
                                    timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT), follow_redirects=True, transport=transport)
        self._last: dict[str, float] = {}
        self._health: dict[str, dict] = {k: {"status": "ok", "requests": 0, "results": 0, "asked": 0} for k in engines}
        self.bigger_left = recover.MAX_BIGGER  # VK pictures of this run that may still get a bigger copy (recover.use_bigger_copies)
        self.bigger_used = 0
        self._names = None  # tells whether a result names the run's gun (set_name_check)
        self.pages_saved = 0

    def set_name_check(self, names) -> None:
        """(2026-11-16) With it, an engine is not asked for more result pages of a query once QUIET_PAGES pages in a row brought no result that
        names the gun (the FDP-9 run: 533 Yandex requests, 2 % of the results named it; the later pages were other Magpul products)."""
        self._names = names

    # -- helpers --------------------------------------------------------------------------------
    def _selected(self, hint: str | None) -> list[str]:
        """Which of our engines a SearXNG-style hint ("yandex images,google images") asks for; all of ours otherwise."""
        live = [n for n in self.enabled if self._health[n]["status"] == "ok"]
        names = [n for n in live if hint and n in hint.lower()]
        return names or live  # a hint that names only skipped engines falls back to the engines that still work

    def _wait(self, engine: str) -> None:
        gap = self._last.get(engine, 0.0) + self.delay - time.monotonic()
        if gap > 0 and self.delay:
            runctl.current().sleep(gap, f"search engine {engine}")
        self._last[engine] = time.monotonic()

    def _fetch(self, engine: str, query: str, page: int, language: str | None, check_query: str = "", judge: bool = True) -> list[Candidate]:
        check_query = check_query or query
        label, url, params, parse, blocked = ENGINES[engine]
        if runctl.current().stop_requested():
            raise Blocked("stopped")
        self._wait(engine)
        r = None
        for attempt in (1, 2):  # a dropped connection is tried once more after a pause (rate limiting often looks like this)
            try:
                r = self._client.get(url, params=params(query, page, language))
                runctl.current().net_ok()
                break
            except httpx.HTTPError as exc:
                if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                    runctl.current().net_fail()
                if attempt == 2:
                    raise Blocked(f"unreachable ({type(exc).__name__})") from exc
                if self.delay:
                    runctl.current().sleep(RETRY_PAUSE, f"search engine {engine} (retry)")
                self._last[engine] = time.monotonic()
        self._health[engine]["requests"] += 1
        if blocked(r):
            raise Blocked(f"captcha or block (HTTP {r.status_code})")
        items = parse(r.text)
        if engine == "yandex":
            items, n = recover.use_bigger_copies(items, r.text, self.bigger_left)
            self.bigger_left, self.bigger_used = self.bigger_left - n, self.bigger_used + n
        if page == 1 and items:
            if relevant(items, check_query):
                if judge:
                    self._health[engine]["unrelated"] = 0
            else:
                # a site: query that finds junk is not a block (the site just has nothing on the name; found with "SVD" on SmugMug): its
                # answer is
                # not used, but it does not count towards the quiet-block limit
                if judge:
                    self._health[engine]["unrelated"] = self._health[engine].get("unrelated", 0) + 1
                    if self._health[engine]["unrelated"] >= UNRELATED_LIMIT:
                        raise Blocked("answered with results unrelated to the search (quiet block)")
                return []  # this one answer is not used; the next one decides
        return items

    # -- the provider interface ---------------------------------------------------------------------
    def search(self, query: str, site: str | None = None, limit: int = 50, *, engines: str | None = None,
               language: str | None = None, pages: int | None = None) -> list[Candidate]:
        q = f"{query} {site}" if site else query
        chosen = self._selected(engines)
        out = self._ask(chosen, q, query, limit, language, pages, judge=site is None)
        if not out and engines:  # the hinted engines gave nothing (blocked): ask the other working engines instead
            out = self._ask([n for n in self._selected(None) if n not in chosen], q, query, limit, language, pages, judge=site is None)
        # (0.26) a plain query that returned nothing is logged with the reason and asked once more
        if not out and site is None and chosen and not any(self._health[n].get("unrelated", 0) for n in chosen):
            states = {n: self._health[n]["status"] for n in chosen}
            log.info("query %r returned 0 results (engines: %s); asking once more", query, states)
            time.sleep(1.5)
            out = self._ask(chosen, q, query, limit, language, pages, judge=True)
            if not out:
                log.info("query %r returned 0 results again", query)
        return out

    def _ask(self, names: list[str], q: str, query: str, limit: int, language: str | None, pages: int | None, judge: bool = True) -> list[Candidate]:
        per_engine: list[list[Candidate]] = []
        for engine in names:
            health = self._health[engine]
            if health["status"] != "ok":
                continue  # skipped for the rest of the run
            got: list[Candidate] = []
            quiet, last = 0, pages or self.max_pages
            try:
                for page in range(1, last + 1):
                    items = self._fetch(engine, q, page, language, check_query=query, judge=judge)  # relevance without the site word
                    fresh = [c for c in items if c.image_url not in {g.image_url for g in got}]
                    if not fresh:
                        break
                    got += fresh
                    if len(got) >= limit:
                        break
                    quiet = 0 if (self._names is None or any(self._names(c) for c in fresh)) else quiet + 1
                    if quiet >= QUIET_PAGES:
                        self.pages_saved += last - page
                        break
            except Blocked as exc:
                health["status"] = f"skipped for this run: {exc}"
                log.warning("builtin engine %s %s", engine, health["status"])
            health["results"] += len(got)
            if judge:  # (a site: query that finds nothing only means the site has nothing on the gun)
                health["asked"] = health.get("asked", 0) + 1
            if health["status"] == "ok" and health["results"] == 0 and health["asked"] >= EMPTY_AFTER:
                # its slots go to the engines that work
                health["status"] = f"skipped for this run: no results for its first {EMPTY_AFTER} queries"
                log.warning("builtin engine %s %s", engine, health["status"])
            per_engine.append(got)
        out: list[Candidate] = []
        seen: set[str] = set()
        for i in range(max((len(g) for g in per_engine), default=0)):  # round-robin between engines
            for g in per_engine:
                if i < len(g) and g[i].image_url not in seen:
                    seen.add(g[i].image_url)
                    out.append(g[i])
        return out[:limit]

    def usable(self) -> bool:
        """True while at least one engine is not skipped and has given results (or has not been asked yet)."""
        return any(h["status"] == "ok" and (h["results"] > 0 or h["requests"] == 0) for h in self._health.values())

    def health(self) -> dict[str, str]:
        """Plain text per engine: 'ok (3 requests, 87 results)' or 'skipped for this run: ...'."""
        return {
            name: (f"ok ({h['requests']} requests, {h['results']} results)" if h["status"] == "ok" else h["status"])
            for name, h in self._health.items()
        }

    def close(self) -> None:
        self._client.close()
