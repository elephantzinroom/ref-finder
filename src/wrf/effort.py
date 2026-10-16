"""How hard a run searches, as a function of the picture count the user asked for (NEXT_TASKS section 13).

More pictures need more searching: more queries, more result pages per query, more source pages dug into.
Quality filters are never lowered to reach a number. `count` 0 = "Max" (everything that passes the filters),
which searches as hard as the ceiling. Delays between requests stay as they are.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from wrf import config

DEFAULT_COUNT = 60  # the effort of the normal run (12 queries)
CEILING_COUNT = 1000  # counts above this (and Max) search as hard as it
MAX_QUERIES_CEILING = 36


@dataclass(frozen=True)
class Effort:
    queries: int  # planned search queries
    per_query: int  # results taken from one query (several result pages)
    pages: int  # result pages asked per query
    expand_pages: int  # source pages dug into (page expansion)
    max_new: int  # pictures taken from those pages
    upgrades: int  # source pages followed to find full-size originals


def for_count(count: int | None) -> Effort:
    """Effort for a requested count; None = the default run, 0 = Max."""
    n = DEFAULT_COUNT if count is None else (CEILING_COUNT if count <= 0 else min(count, CEILING_COUNT))
    extra = max(0, n - DEFAULT_COUNT)
    queries = min(MAX_QUERIES_CEILING, config.MAX_QUERIES + extra // 40)
    per_query = 50 if n <= 100 else 100 if n <= 300 else 150
    return Effort(
        queries=queries,
        per_query=per_query,
        pages=min(8, max(3, math.ceil(per_query / 20))),
        expand_pages=min(40, 12 + extra // 20),
        max_new=min(600, 150 + extra // 2),
        upgrades=min(60, config.MAX_UPGRADES + extra // 25),
    )


def estimate_minutes(count: int | None) -> int:
    """A rough time for the whole run in whole minutes (searching is polite and slow)."""
    e = for_count(count)
    n = DEFAULT_COUNT if count is None else (CEILING_COUNT if count <= 0 else count)
    seconds = 90 + 14 * e.queries + 0.8 * n + 2 * e.expand_pages
    return max(1, round(seconds / 60))


def count_line(board_size: int | None, placed: int, extra: int) -> str:
    """Plain sentence: how many of the asked-for pictures were found ('143 of 200 found')."""
    if not board_size:
        return f"{placed} pictures (Max: everything that passed the filters)."
    if placed < board_size:
        return (f"{placed} of {board_size} found - that is everything that passed the filters "
                f"(the filters were not lowered).")
    more = f" {extra} more good ones are in the extra folder." if extra else ""
    return f"{placed} of {board_size}.{more}"
