"""Site queries that only ever bring results of other sites (R18b): the engines take "site:domain" as a keyword, and for some domains every result is
somebody else's page. After MUTE_AFTER runs in a row with results but none from the site, the next plans leave that site query out (its slot goes to a normal
query) for MUTE_DAYS; then it is tried again. A tiny JSON file in the cache folder; nothing leaves the PC."""

from __future__ import annotations

from wrf import config

import json
import time
from pathlib import Path

MUTE_AFTER = config.SITE_MISSES_MUTE_AFTER
MUTE_DAYS = config.SITE_MISSES_MUTE_DAYS


def load(path: Path | None) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def muted(misses: dict[str, dict], now: float | None = None) -> frozenset[str]:
    """The domains whose site query is left out now."""
    now = time.time() if now is None else now
    return frozenset(d for d, v in misses.items() if isinstance(v, dict) and v.get("n", 0) >= MUTE_AFTER and now - v.get("t", 0) < MUTE_DAYS * 86400)


def record(misses: dict[str, dict], kept: dict[str, int], other: dict[str, int], now: float | None = None) -> dict[str, dict]:
    """Update the counters after a run: `kept` / `other` = results per domain whose page was on the site / on another site. A domain with results but none of
    its own counts one more run; one with a result of its own starts again; a query without any result changes nothing (no information)."""
    now = time.time() if now is None else now
    out = {d: dict(v) for d, v in misses.items() if isinstance(v, dict)}
    for d in set(kept) | set(other):
        if kept.get(d, 0) > 0:
            out.pop(d, None)
        elif other.get(d, 0) > 0:
            out[d] = {"n": out.get(d, {}).get("n", 0) + 1, "t": now}
    return out


def save(path: Path | None, misses: dict[str, dict]) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(misses, indent=1), encoding="utf-8")
    except OSError:
        pass


def after_run(path: Path | None, misses: dict[str, dict], queries, per_query, other: dict[str, int]) -> None:
    """Count this run's site queries (`queries` and their result lists, `other` = off-site results dropped per domain) and save the counters."""
    if path is None:
        return
    own: dict[str, int] = {}
    # (2026-11-16) the queries only the buyer's SearXNG answers are not counted: when its engines are suspended they bring nothing of the site,
    # and two such runs would mute Instagram, X and the model forums for 14 days for every gun
    extra = {q.site for q in queries if q.kind == "sxsite"}
    for q, lst in zip(queries, per_query):
        if q.site and q.site not in extra:
            own[q.site] = own.get(q.site, 0) + len(lst)
    save(path, record(misses, own, {d: n for d, n in other.items() if d not in extra}))


def note(misses: dict[str, dict], direct_pages) -> list[str]:
    """Lines for debug_log.txt: the site queries left out of this plan and the sites read on their own search pages instead."""
    out = []
    if muted(misses):
        out.append(f"site queries left out (only results of other sites in {MUTE_AFTER} runs in a row; tried again after {MUTE_DAYS} days): {sorted(muted(misses))}")
    if direct_pages:
        out.append(f"sites read on their own search pages instead of an engine site: query: {sorted(direct_pages)}")
    return out
