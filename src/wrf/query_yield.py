"""Query yield learning (0.22, note J): which KINDS of query bring board pictures on this PC, remembered between runs.

After every real run the board pictures are counted per query pattern (regions_base.query_pattern: the kind, region, language and the words a query adds to the gun's name,
free of the gun) and added to cache/query_yield.json with a decay (older runs count less). A pattern that was planned in at least MIN_RUNS runs and brought almost nothing
(less than DEAD_BELOW board pictures per query) is LEFT OUT of the next normal / Max plans - except in every EXPLORE_EVERY-th run, which asks it again, so a pattern is never
dropped for good - and a pattern that brings a lot is named as strong in the summary. The plain query, the Deeper search and sites' own searches are never touched.
Nothing here is a setting; the file is local, small and can be deleted.
"""

from __future__ import annotations

import json
from pathlib import Path

from wrf.regions_base import Query, query_pattern

DECAY = 0.85  # what an earlier run still counts per new run
MIN_RUNS = 3  # planned in at least this many (decayed) runs before a pattern may be judged
DEAD_BELOW = 0.2  # board pictures per query
STRONG_ABOVE = 2.0
EXPLORE_EVERY = 4  # every 4th run asks the left-out patterns again
PROTECTED_KINDS = ("plain",)


def load(path: Path | None) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def record(path: Path | None, planned: dict[str, int], board: dict[str, int]) -> None:
    """Add one run: `planned` {pattern: how many queries of it were run}, `board` {pattern: board pictures it found first}. Older numbers decay."""
    if path is None or not planned:
        return
    data = load(path)
    stats = data.get("patterns", {})
    for p, s in stats.items():
        s["queries"], s["board"] = s.get("queries", 0.0) * DECAY, s.get("board", 0.0) * DECAY
    for p, n in planned.items():
        s = stats.setdefault(p, {"queries": 0.0, "board": 0.0})
        s["queries"] += n
        s["board"] += board.get(p, 0)
    data["patterns"], data["runs"] = stats, int(data.get("runs", 0)) + 1
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def verdicts(data: dict) -> tuple[set[str], set[str]]:
    """(dead patterns, strong patterns) from what was learned."""
    dead, strong = set(), set()
    for p, s in (data.get("patterns") or {}).items():
        q = s.get("queries", 0.0)
        if q >= MIN_RUNS and not p.startswith(PROTECTED_KINDS):
            per = s.get("board", 0.0) / q
            if per < DEAD_BELOW:
                dead.add(p)
            elif per >= STRONG_ABOVE:
                strong.add(p)
    return dead, strong


def apply(queries: list[Query], path: Path | None, deep: bool = False) -> tuple[list[Query], dict[str, list[str]]]:
    """(the queries without the dead patterns, {"left_out": [...], "strong": [...]} for the summary). Deeper, a plan without learned data and every EXPLORE_EVERY-th run change nothing."""
    data = load(path)
    note: dict[str, list[str]] = {"left_out": [], "strong": []}
    if deep or not queries or not data:
        return queries, note
    dead, strong = verdicts(data)
    base = queries[0].text
    note["strong"] = sorted({query_pattern(q, base) for q in queries[1:]} & strong)
    if (int(data.get("runs", 0)) + 1) % EXPLORE_EVERY == 0:
        return queries, note  # an exploring run: everything is asked again
    keep = [q for i, q in enumerate(queries) if i == 0 or q.kind in PROTECTED_KINDS or query_pattern(q, base) not in dead]
    note["left_out"] = sorted({query_pattern(q, base) for q in queries[1:]} & dead)
    return keep, note
