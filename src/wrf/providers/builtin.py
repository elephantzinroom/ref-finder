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

from wrf import config, recover
from wrf.models import Candidate
from wrf.origin import normalise

log = logging.getLogger(__name__)

ENGINE_DELAY = 2.0  # seconds between two requests to the same engine
RETRY_PAUSE = 20.0  # seconds before the one retry of a dropped connection
MIN_RELEVANT = 0.2  # share of the first results that must mention a query word, else the engine is called unusable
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


def relevant(items: list[Candidate], query: str, top: int = 10) -> bool:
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


ENGINES = {
    "yandex": ("yandex images", "https://yandex.ru/images/search", lambda q, p, lang: {"text": q, "p": p - 1}, parse_yandex, yandex_blocked),
    "bing": ("bing images", "https://www.bing.com/images/search", lambda q, p, lang: {"q": q, "first": 1 + 35 * (p - 1), "count": 35}, parse_bing, bing_blocked),
}


class BuiltinProvider:
    name = "builtin"
    query_delay = 1.0  # pipeline.gather pauses this long between planned queries

    def __init__(self, transport: httpx.BaseTransport | None = None, delay: float = ENGINE_DELAY, max_pages: int = 3,
                 engines: tuple[str, ...] = ("yandex", "bing")):
        self.delay, self.max_pages, self.enabled = delay, max_pages, engines
        self._client = httpx.Client(headers={"User-Agent": config.USER_AGENT, "Accept-Language": "en,ru;q=0.8"},
                                    timeout=httpx.Timeout(config.REQUEST_TIMEOUT), follow_redirects=True, transport=transport)
        self._last: dict[str, float] = {}
        self._health: dict[str, dict] = {k: {"status": "ok", "requests": 0, "results": 0} for k in engines}

    # -- helpers --------------------------------------------------------------------------------
    def _selected(self, hint: str | None) -> list[str]:
        """Which of our engines a SearXNG-style hint ("yandex images,google images") asks for; all of ours otherwise."""
        names = [n for n in self.enabled if hint and n in hint.lower()]
        return names or list(self.enabled)

    def _wait(self, engine: str) -> None:
        gap = self._last.get(engine, 0.0) + self.delay - time.monotonic()
        if gap > 0 and self.delay:
            time.sleep(gap)
        self._last[engine] = time.monotonic()

    def _fetch(self, engine: str, query: str, page: int, language: str | None, check_query: str = "") -> list[Candidate]:
        check_query = check_query or query
        label, url, params, parse, blocked = ENGINES[engine]
        self._wait(engine)
        r = None
        for attempt in (1, 2):  # a dropped connection is tried once more after a pause (rate limiting often looks like this)
            try:
                r = self._client.get(url, params=params(query, page, language))
                break
            except httpx.HTTPError as exc:
                if attempt == 2:
                    raise Blocked(f"unreachable ({type(exc).__name__})") from exc
                if self.delay:
                    time.sleep(RETRY_PAUSE)
                self._last[engine] = time.monotonic()
        self._health[engine]["requests"] += 1
        if blocked(r):
            raise Blocked(f"captcha or block (HTTP {r.status_code})")
        items = parse(r.text)
        if page == 1 and items and not relevant(items, check_query):
            raise Blocked("answered with results unrelated to the search (quiet block)")
        return items

    # -- the provider interface ---------------------------------------------------------------------
    def search(self, query: str, site: str | None = None, limit: int = 50, *, engines: str | None = None,
               language: str | None = None, pages: int | None = None) -> list[Candidate]:
        q = f"{query} {site}" if site else query
        per_engine: list[list[Candidate]] = []
        for engine in self._selected(engines):
            health = self._health[engine]
            if health["status"] != "ok":
                continue  # skipped for the rest of the run
            got: list[Candidate] = []
            try:
                for page in range(1, (pages or self.max_pages) + 1):
                    items = self._fetch(engine, q, page, language, check_query=query)  # relevance without the site word
                    fresh = [c for c in items if c.image_url not in {g.image_url for g in got}]
                    if not fresh:
                        break
                    got += fresh
                    if len(got) >= limit:
                        break
            except Blocked as exc:
                health["status"] = f"skipped for this run: {exc}"
                log.warning("builtin engine %s %s", engine, health["status"])
            health["results"] += len(got)
            per_engine.append(got)
        out: list[Candidate] = []
        seen: set[str] = set()
        for i in range(max((len(g) for g in per_engine), default=0)):  # round-robin between engines
            for g in per_engine:
                if i < len(g) and g[i].image_url not in seen:
                    seen.add(g[i].image_url)
                    out.append(g[i])
        return out[:limit]

    def health(self) -> dict[str, str]:
        """Plain text per engine: 'ok (3 requests, 87 results)' or 'skipped for this run: ...'."""
        return {
            name: (f"ok ({h['requests']} requests, {h['results']} results)" if h["status"] == "ok" else h["status"])
            for name, h in self._health.items()
        }

    def close(self) -> None:
        self._client.close()
