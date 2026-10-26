"""The planned searches of one gun as a numbered list (R18a): `wrf --plan-only "<gun>"` prints it without searching, and a debug run writes the same list at the
top of debug_log.txt. Pure and offline."""

from __future__ import annotations

from wrf import effort, origin as origin_lookup, regions, search_name
from wrf.config import SiteList, load_sites


def resolve(gun: str, sites: SiteList | None = None, board_size: int | None = None, deep: bool = False):
    """(origin, searched name, search name, queries) for a typed name, the way a run resolves it offline (no pre-check search)."""
    where = origin_lookup.lookup(gun)
    name = where.corrected or gun
    regions_data = origin_lookup.load_regions()
    queries = regions.plan(name, where, sites if sites is not None else load_sites(), effort.for_count(board_size, deep).queries, regions_data)
    return where, name, search_name.for_origin(name, where) if not where.attachment else "", queries


def listing(typed: str, where, name: str, search: str, queries) -> list[str]:
    """The lines: what was resolved, then one numbered line per query (kind, language, region, site)."""
    lines = [f"typed: {typed!r}" + (f" (typo repaired: {name!r})" if name != typed else ""),
             f"resolved: source={where.source} maker={where.manufacturer or '-'} country={where.country or '-'} bloc={where.bloc}"
             + (f" attachment={where.attachment['n'][0]!r}" if where.attachment else ""),
             f"search name: {search or name!r}", f"{len(queries)} queries:"]
    for n, q in enumerate(queries, 1):
        lines.append(f"{n:3d}. {q.kind:10} {q.language or '-':6} {q.region or '-':8} {q.site or '-':28} {q.text}")
    return lines


def text(typed: str, board_size: int | None = None, deep: bool = False) -> str:
    where, name, search, queries = resolve(typed, board_size=board_size, deep=deep)
    return "\n".join(listing(typed, where, name, search, queries))
