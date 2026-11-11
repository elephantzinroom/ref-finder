"""Learning guard (T25): vet a domain before it can earn queries of its own.

A learned domain that reaches the use threshold is first checked: the titles/URLs of its kept
images and a small sample of its pages (the pages its images came from, plus its home page) are
read once, politely (robots.txt, 1 s per host, size cap, timeout) and run through the same text
filters as everything else (airsoft / replica / toy / prop words, later video-game words). If it
trips, the domain is blocked instead of learned: never queried, and its images are dropped in
later runs. A domain that passes is marked `checked`; only checked domains are ever queried.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from wrf import blocklist, config, cooldown, learned, runctl, spam
from wrf.config import SiteList
from wrf.models import Candidate
from wrf.origin import load_regions

PAGE_BYTES = 400 * 1024  # default cap per page
GAME_HITS = 2  # game / render words in the title, description and headings (one stray "3D models" is fine)
BODY_HITS = 3  # airsoft words in the page body (outside title/description/headings) that trip it
MAX_CRAWL_DELAY = 30.0  # seconds; longer Crawl-delay values are shortened to this (Royal Armouries asks 20)
PAGES_PER_SITE = 20  # pages a run may read from one site: a Crawl-delay x this must fit the site's share of the time budget
DISALLOWED = object()  # fetch result: robots.txt forbids the page (we then trust the image text only)

Fetch = Callable[[str], "str | object | None"]


class _Text(HTMLParser):
    """Title, meta description, headings and visible body text of one page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.headings: list[str] = []
        self.body: list[str] = []
        self._tag = ""
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        self._tag = tag
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in ("description", "og:description"):
            self.description += " " + a.get("content", "")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        self._tag = ""

    def handle_data(self, data):
        if self._skip or not data.strip():
            return
        if self._tag == "title":
            self.title += data
        elif self._tag in ("h1", "h2", "h3"):
            self.headings.append(data)
        elif len(self.body) < 2000:
            self.body.append(data)


def page_trips(html: str, bl: blocklist.Blocklist | None = None) -> str | None:
    """Why this page looks like an airsoft/replica/toy (or game) page, or None.

    One hit in the title, description or a heading is enough; in the body it takes BODY_HITS
    (a footer link to an airsoft category must not condemn a real gun shop). A deactivated/
    training word anywhere in the title/description/headings clears the text rule (allow-list).
    """
    parser = _Text()
    try:
        parser.feed(html)
    except Exception:
        pass
    head = " ".join([parser.title, parser.description, " ".join(parser.headings)])
    if blocklist.unlawful_text(head, bl):
        return "unlawful trade or homemade-gun words in the page title or headings"
    if blocklist.text_blocked(head, bl):
        return "airsoft/replica words in the page title or headings"
    if blocklist.game_text_reason(head, bl, min_hits=GAME_HITS):
        return "video game / 3D render words in the page title or headings"
    hits, allowed = blocklist.term_hits(" ".join(parser.body), bl)
    if hits >= BODY_HITS and allowed == 0:
        return f"{hits} airsoft/replica words in the page text"
    return None


def images_trip(urls_and_titles: list[tuple[str, str, str]], bl: blocklist.Blocklist | None = None) -> str | None:
    """Run the kept images' titles and URLs through the candidate filter again."""
    for image_url, page_url, title in urls_and_titles:
        probe = Candidate(image_url, page_url, urlparse(page_url or image_url).hostname or "", None, None, "guard",
                          title=title)
        reason = blocklist.check(probe, bl)
        if reason in (blocklist.AIRSOFT_TEXT, blocklist.AIRSOFT_DOMAIN, blocklist.GAME_TEXT, blocklist.GAME_DOMAIN,
                      blocklist.UNLAWFUL):
            return f"image {reason}"
    return None


class PageFetcher:
    """Polite one-page-at-a-time fetcher: robots.txt, per-host delay, size cap, timeout."""

    def __init__(self, delay: float = config.DOMAIN_DELAY, transport: httpx.BaseTransport | None = None,
                 max_bytes: int = PAGE_BYTES, skip_over: float | None = config.LONG_CRAWL_DELAY):
        self.delay, self.max_bytes, self.skip_over = delay, max_bytes, skip_over
        self._too_slow: set[str] = set()  # hosts asking for more than `skip_over` seconds between requests
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._slowed: set[str] = set()  # hosts that answered 429 once (we waited and retried)
        self._cooling: set[str] = set(cooldown.active())  # hosts that answered 429 / 503 twice (this run, or in the last 24 hours): no requests
        self._crawl: dict[str, float] = {}  # host -> Crawl-delay from its robots.txt (seconds)
        self._quota: dict[str, int] = {}  # host -> pages it may still be asked for (a long Crawl-delay limits a site, it does not exclude it)
        self._misses: dict[str, int] = {}  # consecutive "did not answer" per host
        self._client = httpx.Client(
            headers={"User-Agent": config.USER_AGENT},
            timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT),
            follow_redirects=True,
            transport=transport,
        )

    def _wait(self, host: str) -> bool:
        """Wait for this host's turn (interruptible, announced in the status line). False when the run was stopped meanwhile."""
        delay = max(self.delay, self._crawl.get(host, 0.0))
        gap = self._last.get(host, 0.0) + delay - time.monotonic()
        if gap > 0 and delay and not runctl.current().sleep(gap, f"site {host}"):
            return False
        self._last[host] = time.monotonic()
        return True

    def _missed(self, host: str) -> None:
        """One connect failure / timeout. DEAD_AFTER in a row and the host is given up for this run."""
        self._misses[host] = self._misses.get(host, 0) + 1
        if self._misses[host] >= config.DEAD_AFTER:
            self._cooling.add(host)
            runctl.current().skip_site(host, "did not answer")

    def _allowed(self, url: str) -> bool:
        host = urlparse(url).netloc
        if host not in self._robots:
            parser = RobotFileParser()
            try:
                if host in self._cooling or not self._wait(host):
                    return False
                r = self._client.get(f"{urlparse(url).scheme}://{host}/robots.txt")
                parser.parse(r.text.splitlines() if r.status_code == 200 else [])
                self._robots[host] = parser
                asked = parser.crawl_delay(config.USER_AGENT)  # honoured, capped so one site cannot stall a run
                if asked and self.delay:
                    self._crawl[host] = min(float(asked), MAX_CRAWL_DELAY)
                    allowance = runctl.current().site_budget()
                    if self.skip_over is not None and float(asked) > self.skip_over:
                        allowance = min(allowance, config.LONG_SITE_SECONDS)  # a normal run reads a few pages of a slow site; the Deeper search more
                    pages = int(allowance // self._crawl[host])
                    if pages < 1:
                        self._too_slow.add(host)  # not even one page fits
                        runctl.current().skip_site(host, f"long wait (Crawl-delay {float(asked):.0f} s)")
                    elif pages < PAGES_PER_SITE:
                        self._quota[host] = pages
                        runctl.current().skip_site(host, f"partial: {pages} pages (Crawl-delay {float(asked):.0f} s)")
                self._misses[host] = 0
            except httpx.HTTPError:
                self._robots[host] = None  # unreachable: the page fetch will fail the same way
                self._missed(host)
        parser = self._robots[host]
        return True if parser is None else parser.can_fetch(config.USER_AGENT, url)

    def allowed(self, url: str) -> bool:
        """robots.txt says this address may be fetched."""
        return self._allowed(url)

    def wait(self, host: str) -> bool:
        """Wait for this host's turn; False when the run was stopped meanwhile."""
        return self._wait(host)

    def __call__(self, url: str, kinds: tuple[str, ...] = ("html",)):
        """The page's text, or None. `kinds`: content types accepted (("html",) pages; ("json",) for a site's own search answer)."""
        if urlparse(url).scheme not in ("http", "https"):
            return None
        if not self._allowed(url):
            return DISALLOWED
        host = urlparse(url).netloc
        if host in self._cooling or host in self._too_slow or runctl.current().stop_requested():
            return None  # this host already told us to slow down twice in this run (or the run was stopped)
        if host in self._quota:
            if self._quota[host] <= 0:
                return None
            self._quota[host] -= 1
        deadline = time.monotonic() + config.PAGE_DEADLINE
        try:
            if not self._wait(host):
                return None
            with self._client.stream("GET", url) as r:
                runctl.current().net_ok()
                if r.status_code in cooldown.SLOW_DOWN:  # asked to slow down (429 / 503): wait (Retry-After, max 30 s), retry once, then stop for 24 hours (R25)
                    wait = min(MAX_CRAWL_DELAY, float(r.headers.get("retry-after", "") or 0) or 10.0)
                    r.close()
                    if host in self._slowed or not self.delay:
                        self._cooling.add(host)
                        cooldown.remember(host)
                        runctl.current().skip_site(host, cooldown.WHY)
                        return None
                    self._slowed.add(host)
                    if not runctl.current().sleep(wait, f"site {host} (rate limit)"):
                        return None
                    self._crawl[host] = max(self._crawl.get(host, 0.0), wait)
                    return self(url, kinds)
                if r.status_code >= 400 or not any(k in r.headers.get("content-type", "html").lower() for k in kinds):
                    return None
                body = bytearray()
                for chunk in r.iter_bytes():
                    body.extend(chunk)
                    if len(body) >= self.max_bytes or time.monotonic() > deadline or runctl.current().cancelled:
                        break
            self._misses[host] = 0
            return bytes(body[: self.max_bytes]).decode(r.encoding or "utf-8", errors="replace")
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                runctl.current().net_fail()
            self._missed(host)
            return None
        except httpx.HTTPError:
            return None


def vet(
    store: learned.Store,
    sites: SiteList,
    seeds: set[str],
    fetch: Fetch | None = None,
    placed=None,
    max_domains: int = 6,
) -> tuple[learned.Store, dict[str, str]]:
    """Vet domains that reached the use threshold. Returns (store, {domain: reason it was blocked}).

    Per domain: image titles/URLs (from `placed`, this run's board records), then the sample pages and
    the home page. A page that cannot be fetched (network) leaves the domain unchecked to retry next run;
    pages forbidden by robots.txt are not read and the image text alone decides.
    """
    fetch = fetch or PageFetcher()
    by_domain: dict[str, list[tuple[str, str, str]]] = {}
    for rec in placed or []:
        c = rec.candidate
        by_domain.setdefault(c.domain.lower(), []).append((c.image_url, c.page_url or "", c.title))
    newly_blocked: dict[str, str] = {}
    todo = learned.pending(store, sites, seeds)[:max_domains]

    def check(item) -> tuple[str | None, bool]:
        region, domain, entry = item
        region_langs = list(load_regions().get("regions", {}).get(region, {}).get("langs") or []) or None
        reason = images_trip(by_domain.get(domain, []))
        failed = False
        if reason is None:
            urls = list(dict.fromkeys(entry.get("pages", []) + [f"https://{domain}/"]))[: learned.MAX_PAGES + 1]
            for url in urls:
                html = fetch(url)
                if html is DISALLOWED:
                    continue
                if html is None:
                    failed = True
                    continue
                reason = page_trips(html) or spam.hijack_reason(html, region_langs, domain)  # also: has the domain changed hands (casino, betting, a fashion shop ...)?
                if reason:
                    break
        return reason, failed

    if len(todo) > 1:  # different domains are different sites: check them at the same time (each is still read one page at a time)
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            verdicts = list(pool.map(check, todo))
    else:
        verdicts = [check(item) for item in todo]
    for (region, domain, entry), (reason, failed) in zip(todo, verdicts):
        if reason:
            learned.block(store, domain, reason)
            newly_blocked[domain] = reason
        elif not failed:
            entry["checked"] = True
    return store, newly_blocked

