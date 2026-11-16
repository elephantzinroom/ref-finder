"""Running the planned searches and picking what to download: gather, per-site cap, interleave (used by pipeline.run)."""

from __future__ import annotations

import inspect
import time
from urllib.parse import urlparse
from collections.abc import Callable

from wrf import blocklist, config, rivals, runctl, trace
from wrf.models import Candidate
from wrf.providers.base import Provider
from wrf.regions import Query
from wrf.regions_base import query_pattern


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


NAMED_KINDS = ("site", "seed", "learned", "sxsite")  # the "<name> site:domain" queries: their results must NAME the gun (R18c)


def page_text(c: Candidate) -> str:
    """The words of a result's page: its title and the page address (not the image's file name)."""
    from urllib.parse import unquote

    from wrf import rivals

    if rivals.is_aggregator(c):  # (0.28) a repost page: its title and address only repeat the search words
        return ""
    u = urlparse(c.page_url or "")
    return f"{c.title or ''} {unquote(u.path)} {unquote(u.query)}"


def gather(
    provider: Provider,
    queries: list[Query],
    sleep: Callable[[float], None] = time.sleep,
    *,
    per_query_limit: int | None = None,
    pages: int | None = None,
    on_other_site: Callable[[Candidate, Query], None] | None = None,
    names: set[str] | None = None,
    on_unnamed: Callable[[Candidate, Query], None] | None = None,
    suffix: tuple[str, str] | None = None,
    after_first: Callable[[list[Candidate]], tuple[str, str] | None] | None = None,
) -> list[list[Candidate]]:
    """Run every planned query; one result list per query, in query order.

    An image URL appears only in the first query that returned it, so lists never overlap.
    Providers may set `query_delay` (seconds) to pause between queries.
    The engines ignore "site:" and take the domain as a keyword, so the result of a site query is judged by its page (R18c): with the gun's `names`
    it is kept only when the page's title (or address) names the gun, on the asked site or on another one (a review of the gun on a forum is
    good, a Colt Lightning lot on the auction's page is not); the rest is handed to `on_other_site` (page on another site) or `on_unnamed`
    (page on the site). Without `names`: a page on another site is dropped, one on the site is kept (the R18a rule).
    """
    delay = getattr(provider, "query_delay", 0.0)
    hints = _accepts_hints(provider)
    seen: dict[str, Candidate] = {}  # image address -> the candidate of the first query that returned it
    base = queries[0].text if queries else ""
    per_query: list[list[Candidate]] = []
    for n, q in enumerate(queries):
        if runctl.current().stop_requested("search"):
            break  # Stop (or the time budget, or the search's share of it): keep the queries already answered
        if n and delay > 0:
            sleep(delay)
        if suffix is not None and not q.site and q.kind not in ("seed", "site"):  # (0.28.8) a name that is also used for something else: the gun type goes into every query
            from dataclasses import replace

            from wrf import ambiguity

            q = replace(q, text=ambiguity.with_type(q.text, q.language, *suffix))
        kwargs = {"engines": q.engines, "language": q.language} if hints else {}
        if per_query_limit and _accepts(provider, "limit"):
            kwargs["limit"] = per_query_limit
        if pages and hints and _accepts(provider, "pages"):
            kwargs["pages"] = pages
        fresh: list[Candidate] = []
        t0 = time.monotonic()
        results = list(provider.search(q.text, site=q.site, **kwargs))
        trace.current().log(f"query-time	{query_pattern(q, base)}	{len(results)}	{time.monotonic() - t0:.1f}")  # (0.22: what each kind of query costs: tools/query_budget.py)
        for cand in results:
            if cand.image_url in seen:
                seen[cand.image_url].also_found.append(query_pattern(q, base))  # (0.22: who ELSE found it is kept, for the query-budget test)
                continue  # already found by an earlier query: neither kept again nor counted as dropped
            if q.site:
                here = on_site(cand.page_url, q.site)
                named = rivals.names_ours(page_text(cand), names) if (names and q.kind in NAMED_KINDS) else here
                if not named:
                    callback = on_unnamed if here else on_other_site
                    if callback is not None:
                        callback(cand, q)
                    continue
            seen[cand.image_url] = cand
            cand.pattern = query_pattern(q, base)
            cand.region = q.region  # remembered for learning (T15)
            cand.query = q.text + (f" site:{q.site}" if q.site else "")
            fresh.append(cand)
        per_query.append(fresh)
        if n == 0 and after_first is not None and suffix is None:  # the ambiguity test: the titles of the first plain query
            suffix = after_first(results)
    return per_query


THUMBNAIL_HOSTS = ("ytimg.com", "youtube.com", "ggpht.com")  # video thumbnails: dozens per search, each costs the 1 s per-site delay
OPEN_LICENCE_HOSTS = ("wikimedia.org",)  # in the mainstream group for ranking, but a source of open-licence photos


def low_value(c: Candidate, sites) -> bool:
    """Hosts whose pictures are many and cheap: YouTube thumbnails and the mainstream image hosts (Pinterest, Reddit, Imgur, wallpaper sites).
    Never the Web Archive file index, verified seeds, museums, forums, shops or any other site."""
    from wrf.sites import candidate_is_mainstream

    hosts = [blocklist.host_of(c.image_url), c.domain or ""]
    if any(h == t or h.endswith("." + t) for h in hosts for t in THUMBNAIL_HOSTS):
        return False  # R7: YouTube thumbnails are NOT capped (the user likes them; the CDN is fetched 3 at a time); the sorter places them after other sites' photos when they would be most of the board
    if any(h == t or h.endswith("." + t) for h in hosts for t in OPEN_LICENCE_HOSTS):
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


def cap_per_page(records: list, cap: int = config.MAX_PER_PAGE) -> tuple[list, list]:
    """(first, surplus): after the first `cap` pictures of one page (its address, the best "right gun" scores first) the rest of that page is SURPLUS: it is not removed
    but marked (`scores.page_surplus`) so the sorter ranks it after every other picture: a gunszip.org listing can no longer fill a board, yet its good pictures still
    fill a thin one (13 good SPAS-12 pictures of one review page were lost by the first, hard cap). Manual pages, patent sheets and pictures without a page address are
    not counted. Both lists are in input order."""
    best: dict[str, list] = {}
    for r in records:
        page = r.candidate.page_url
        if page and r.candidate.source not in ("pdf-diagram", "pdf-photo", "patent"):
            best.setdefault(page, []).append(r)
    drop: set[int] = set()
    for recs in best.values():
        if len(recs) > cap:
            drop |= {id(r) for r in sorted(recs, key=lambda r: -r.scores.right_gun)[cap:]}
    for r in records:
        r.scores.page_surplus = id(r) in drop
    return [r for r in records if id(r) not in drop], [r for r in records if id(r) in drop]


def site_key(domain: str) -> str:
    """The site a domain belongs to for the per-site cap (0.28): i3.guns.ru and forum.guns.ru are one site (guns.ru: 59 % of a TOZ-34 board came from the two)."""
    d = (domain or "").lower().removeprefix("www.")
    return "guns.ru" if d == "guns.ru" or d.endswith(".guns.ru") else d


def cap_per_domain(records: list, board_size: int | None, share: float = config.MAX_DOMAIN_SHARE) -> list:
    """Per-site cap for EVERY domain (R7b: icollector.com style single sites): after `share` of the board (at least 12 pictures; Max: 100), the rest of a site's pictures
    is SURPLUS (`scores.site_surplus`): ranked after all others, not removed. Video thumbnails (the user wants them uncapped), manual pages, patent sheets, the Web
    The Archive index is not counted. Returns the surplus."""
    cap = 100 if board_size is not None and board_size <= 0 else max(12, round(share * (board_size or 60)))
    by_site: dict[str, list] = {}
    for r in records:
        c = r.candidate
        if (c.domain and c.source not in ("pdf-diagram", "pdf-photo", "patent", "archive", "hijack-archive")
                and not any(c.domain == t or c.domain.endswith("." + t) for t in THUMBNAIL_HOSTS)):
            by_site.setdefault(site_key(c.domain), []).append(r)
    drop: set[int] = set()
    for recs in by_site.values():
        if len(recs) > cap:
            drop |= {id(r) for r in sorted(recs, key=lambda r: -r.scores.right_gun)[cap:]}
    for r in records:
        r.scores.site_surplus = id(r) in drop
    return [r for r in records if id(r) in drop]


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
