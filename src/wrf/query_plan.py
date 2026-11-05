"""The smallest search budget with the best yield (0.22, note K): which kinds of query a normal or Max run leaves out.

tools/query_budget.py runs test guns with the full Deeper pool of queries, counts for every query PATTERN (regions_base.query_pattern: its kind, region, language and the words it
adds to the gun's name) the board pictures only that pattern found and the seconds it cost, and picks patterns greedily - most unique pictures per second first - until about
92 % of the full board is covered. The patterns that are NOT needed are written to data/query_plan.json ("cut"). A normal or Max run leaves those queries out; the Deeper
search keeps the whole pool; the plain query is never cut. Yield learning (query_yield.py) then moves what is left from dead patterns to strong ones.
Without the file (or with "cut": []) nothing changes.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from wrf.regions_base import Query, coarse_pattern, query_pattern

PLAN_FILE = Path(__file__).parent / "data" / "query_plan.json"


@lru_cache(maxsize=1)
def cut_patterns() -> frozenset[str]:
    try:
        return frozenset(json.loads(PLAN_FILE.read_text(encoding="utf-8")).get("cut", []))
    except (OSError, ValueError):
        return frozenset()


def generic_key(pattern: str) -> str:
    """'kind|region|language|words' without the language of a local query: the words a pattern adds are the same in every gun's plan ('detail|-|-|close up')."""
    return pattern


def trim(queries: list[Query], deep: bool = False) -> list[Query]:
    """The queries of a normal / Max run without the patterns the budget test found useless. The first (plain) query is always kept; Deeper keeps everything."""
    cut = cut_patterns()
    if deep or not cut or not queries:
        return queries
    base = queries[0].text
    return [q for i, q in enumerate(queries) if i == 0 or coarse_pattern(query_pattern(q, base)) not in cut]
