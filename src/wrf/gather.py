"""Running the planned searches and picking what to download: gather, per-site cap, interleave (used by pipeline.run)."""

from __future__ import annotations

import inspect
import time
from urllib.parse import urlparse
from collections.abc import Callable

from wrf import blocklist, config, runctl
from wrf.models import Candidate
from wrf.providers.base import Provider
from wrf.regions import Query


def _accepts_hints(provider: Provider) -> bool:
    """True if provider.search takes the planner's per-query `engines` / `language` hints."""
    try:
        params = inspect.signature(provider.search).parameters
    except (TypeError, ValueError):
        return False
    return "engines" in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def _accepts(provider: Provider, name: str) -> bool:
    try:
        params = inspect.signature(provider.search).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def on_site(page_url: str | None, site: str) -> bool:
    """The PAGE of a result is on `site` (the site itself or a subdomain of it: cdn.example.com for example.com). The image's own host does not
    count: a forum thread that embeds a picture from the auction's CDN is not the auction (R18a). A result without a page address is not judged."""
    if not page_url:
        return True
    host = (urlparse(page_url).hostname or "").lower().removeprefix("www.")
    want = site.lower().removeprefix("www.")
    return host == want or host.endswith("." + want)


def gather(
    provider: Provider,
    queries: list[Query],
    sleep: Callable[[float], None] = time.sleep,
    *,
    per_query_limit: int | None = None,
    pages: int | None = None,
    on_other_site: Callable[[Candidate, Query], None] | None = None,
) -> list[list[Candidate]]:
    """Run every planned query; one result list per query, in query order.

    An image URL appears only in the first query that returned it, so lists never overlap.
    Providers may set `query_delay` (seconds) to pause between queries.
    The engines ignore "site:" and take the domain as a keyword, so a result of a site query whose page is on another site is dropped
    (and handed to `on_other_site`).
    """
    delay = getattr(provider, "query_delay", 0.0)
    hints = _accepts_hints(provider)
    seen: set[str] = set()
    per_query: list[list[Candidate]] = []
    for n, q in enumerate(queries):
        if runctl.current().stop_requested():
            break  # Stop (or the time budget): keep the queries already answered
        if n and delay > 0:
            sleep(delay)
        kwargs = {"engines": q.engines, "language": q.language} if hints else {}
        if per_query_limit and _accepts(provider, "limit"):
            kwargs["limit"] = per_query_limit
        if pages and hints and _accepts(provider, "pages"):
            kwargs["pages"] = pages
        fresh: list[Candidate] = []
        for cand in provider.search(q.text, site=q.site, **kwargs):
            if q.site and not on_site(cand.page_url, q.site):
                if on_other_site is not None:
                    on_other_site(cand, q)
                continue
            if cand.image_url not in seen:
                seen.add(cand.image_url)
                cand.region = q.region  # remembered for learning (T15)
                cand.query = q.text + (f" site:{q.site}" if q.site else "")
                fresh.append(cand)
        per_query.append(fresh)
    return per_query


THUMBNAIL_HOSTS = ("ytimg.com", "youtube.com", "ggpht.com")  # video thumbnails: dozens per search, each costs the 1 s per-site delay
UNCAPPED_MAINSTREAM = ("wikimedia.org",)  # in the mainstream group for ranking, but a source of open-licence photos


def low_value(c: Candidate, sites) -> bool:
    """Hosts whose pictures are many and cheap: YouTube thumbnails and the mainstream image hosts (Pinterest, Reddit, Imgur, wallpaper sites).
    Never the Web Archive file index, verified seeds, museums, forums, shops or any other site."""
    from wrf.sites import candidate_is_mainstream

    hosts = [blocklist.host_of(c.image_url), c.domain or ""]
    if any(h == t or h.endswith("." + t) for h in hosts for t in THUMBNAIL_HOSTS):
        return True
    if any(h == t or h.endswith("." + t) for h in hosts for t in UNCAPPED_MAINSTREAM):
        return False
    return candidate_is_mainstream(c, sites)


def cap_per_host(candidates: list[Candidate], cap: int, only=None) -> tuple[list[Candidate], int]:
    """At most `cap` pictures per image host, in the order given (so the best-ranked of each host stay). One host is downloaded from one
    file per second, so 60 thumbnails from one host would decide how long the whole stage takes. With `only` (a function of a candidate),
    only the candidates it accepts are capped: low-value hosts, see `low_value`. Returns (kept, dropped)."""
    seen: dict[str, int] = {}
    kept: list[Candidate] = []
    for c in candidates:
        host = blocklist.host_of(c.image_url)
        if only is not None and not only(c):
            kept.append(c)
            continue
        seen[host] = seen.get(host, 0) + 1
        if not host or seen[host] <= cap:
            kept.append(c)
    return kept, len(candidates) - len(kept)


def host_cap_for(board_size: int | None) -> int:
    """MAX_PER_HOST for a 60-picture board, more for bigger boards (40% of the board), x3 for 'Max'."""
    return max(config.MAX_PER_HOST, int(0.4 * board_size)) if board_size else 3 * config.MAX_PER_HOST


def interleave(per_query: list[list[Candidate]], cap: int | None = None) -> list[Candidate]:
    """Round-robin across queries so each gets an even share of the cap.

    Takes the best-ranked unused result of each query in turn; a query that runs dry
    simply hands its share to the others. With no cap this is just a fair ordering.
    """
    out: list[Candidate] = []
    depth = max((len(lst) for lst in per_query), default=0)
    for i in range(depth):
        for lst in per_query:
            if i < len(lst):
                out.append(lst[i])
                if cap and len(out) >= cap:
                    return out
    return out
