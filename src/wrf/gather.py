"""Running the planned searches and picking what to download: gather, per-site cap, interleave (used by pipeline.run)."""

from __future__ import annotations

import inspect
import time
from collections.abc import Callable

from wrf import blocklist, config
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


def gather(
    provider: Provider,
    queries: list[Query],
    sleep: Callable[[float], None] = time.sleep,
    *,
    per_query_limit: int | None = None,
    pages: int | None = None,
) -> list[list[Candidate]]:
    """Run every planned query; one result list per query, in query order.

    An image URL appears only in the first query that returned it, so lists never overlap.
    Providers may set `query_delay` (seconds) to pause between queries.
    """
    delay = getattr(provider, "query_delay", 0.0)
    hints = _accepts_hints(provider)
    seen: set[str] = set()
    per_query: list[list[Candidate]] = []
    for n, q in enumerate(queries):
        if n and delay > 0:
            sleep(delay)
        kwargs = {"engines": q.engines, "language": q.language} if hints else {}
        if per_query_limit and _accepts(provider, "limit"):
            kwargs["limit"] = per_query_limit
        if pages and hints and _accepts(provider, "pages"):
            kwargs["pages"] = pages
        fresh: list[Candidate] = []
        for cand in provider.search(q.text, site=q.site, **kwargs):
            if cand.image_url not in seen:
                seen.add(cand.image_url)
                cand.region = q.region  # remembered for learning (T15)
                cand.query = q.text + (f" site:{q.site}" if q.site else "")
                fresh.append(cand)
        per_query.append(fresh)
    return per_query


def cap_per_host(candidates: list[Candidate], cap: int) -> tuple[list[Candidate], int]:
    """At most `cap` pictures per image host, in the order given (so the best-ranked of each host stay). One host is downloaded from
    one file per second, so a host with 60 thumbnails would otherwise decide how long the whole stage takes. Returns (kept, dropped)."""
    seen: dict[str, int] = {}
    kept: list[Candidate] = []
    for c in candidates:
        host = blocklist.host_of(c.image_url)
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
