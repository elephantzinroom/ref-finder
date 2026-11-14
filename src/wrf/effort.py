"""How hard a run searches, as a function of the picture count the user asked for (NEXT_TASKS section 13).

More pictures need more searching: more queries, more result pages per query, more source pages dug into.
Quality filters are never lowered to reach a number. `count` 0 = "Max" (everything that passes the filters),
which searches as hard as the ceiling. Delays between requests stay as they are.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from wrf import config

DEFAULT_COUNT = config.EFFORT_DEFAULT_COUNT
CEILING_COUNT = config.EFFORT_CEILING_COUNT
MAX_QUERIES_CEILING = config.EFFORT_MAX_QUERIES_CEILING
DEEP_QUERIES_CEILING = config.EFFORT_DEEP_QUERIES_CEILING


@dataclass(frozen=True)
class Effort:
    queries: int  # planned search queries
    per_query: int  # results taken from one query (several result pages)
    pages: int  # result pages asked per query
    expand_pages: int  # source pages dug into (page expansion)
    max_new: int  # pictures taken from those pages
    upgrades: int  # source pages followed to find full-size originals
    per_domain: int = 2  # source pages dug into per site
    thread_pages: int = 3  # forum thread pages followed
    budget: float = 90.0  # seconds spent reading source pages
    deep: bool = False  # the Deeper search: also sites that ask for a long Crawl-delay


def for_count(count: int | None, deep: bool = False) -> Effort:
    """Effort for a requested count; None = the default run, 0 = Max. `deep` = the Deeper search option."""
    n = DEFAULT_COUNT if count is None else (CEILING_COUNT if count <= 0 else min(count, CEILING_COUNT))
    extra = max(0, n - DEFAULT_COUNT)
    queries = min(MAX_QUERIES_CEILING, config.MAX_QUERIES + extra // 40)
    per_query = 50 if n <= 100 else 100 if n <= 300 else 150
    base = Effort(
        queries=queries,
        per_query=per_query,
        pages=min(8, max(3, math.ceil(per_query / 20))),
        expand_pages=min(40, 12 + extra // 20),
        max_new=min(600, 150 + extra // 2),
        upgrades=min(60, config.MAX_UPGRADES + extra // 25),
    )
    if not deep:
        return base
    return Effort(  # about three times the searching, up to 40 pages (4 per site), threads of 8 pages
        queries=min(DEEP_QUERIES_CEILING, base.queries * 3),
        per_query=min(300, base.per_query * 3),
        pages=min(12, base.pages * 3),
        expand_pages=40,
        max_new=min(900, base.max_new * 2),
        upgrades=min(80, base.upgrades * 2),
        per_domain=4,
        thread_pages=8,
        budget=600.0,
        deep=True,
    )


def estimate_minutes(count: int | None, deep: bool = False) -> int:
    """A rough time for the whole run in whole minutes (searching is polite and slow)."""
    e = for_count(count, deep)
    n = DEFAULT_COUNT if count is None else (CEILING_COUNT if count <= 0 else count)
    # (0.21.2: a Max board is about 450 pictures at most in real runs: 17.7 min measured where this said 24)
    seconds = 90 + 14 * e.queries + 0.8 * min(n, 450) + 2 * e.expand_pages
    if deep:  # long threads and slow sites: every extra page costs its Crawl-delay
        seconds += 6 * e.expand_pages * e.thread_pages
    return max(1, round(seconds / 60))


def extra_minutes(count: int | None) -> int:
    """How many minutes longer the Deeper search takes than a normal run of the same count."""
    return max(1, estimate_minutes(count, True) - estimate_minutes(count, False))


def count_line(board_size: int | None, placed: int, extra: int) -> str:
    """Plain sentence: how many of the asked-for pictures were found ('143 of 200 found')."""
    if not board_size:
        return f"{placed} pictures (Max: everything that passed the filters)."
    if placed < board_size:
        return (f"{placed} of {board_size} found - that is everything that passed the filters "
                f"(the filters were not lowered).")
    more = f" {extra} more good ones are in the extra folder." if extra else ""
    return f"{placed} of {board_size}.{more}"
