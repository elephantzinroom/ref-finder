"""The planned searches of one gun as a numbered list (R18a): `wrf --plan-only "<gun>"` prints it without searching, and a debug run writes the same list at the
top of debug_log.txt. Pure and offline."""

from __future__ import annotations

from wrf import effort, origin as origin_lookup, paths, regions, search_name, site_misses
from wrf.config import SiteList, load_sites


def resolve(gun: str, sites: SiteList | None = None, board_size: int | None = None, deep: bool = False):
    """(origin, searched name, search name, queries) for a typed name, the way a run resolves it offline (no pre-check search)."""
    where = origin_lookup.lookup(gun)
    name = where.corrected or gun
    regions_data = origin_lookup.load_regions()
    muted = muted_sites()
    queries = regions.plan(name, where, sites if sites is not None else load_sites(), effort.for_count(board_size, deep).queries, regions_data, muted=muted)
    return where, name, search_name.for_origin(name, where), queries


def muted_sites() -> frozenset[str]:
    """The sites a real run on this PC would leave out right now: their site: queries only brought other sites' results in earlier runs (14-day mutes, site_misses.py)."""
    try:
        return site_misses.muted(site_misses.load(paths.cache_dir() / "site_misses.json"))
    except Exception:
        return frozenset()


def listing(typed: str, where, name: str, search: str, queries) -> list[str]:
    """The lines: what was resolved, then one numbered line per query (kind, language, region, site)."""
    from wrf import variants

    note = (f" (all models: searching the family name {name!r})" if variants.GENERAL.search(typed or "") else f" (typo repaired: {name!r})") if name != typed else ""  # (0.28)
    lines = [f"typed: {typed!r}" + note,
             f"resolved: source={where.source} maker={where.manufacturer or '-'} country={where.country or '-'} bloc={where.bloc}"
             + (f" attachment={where.attachment['n'][0]!r}" if where.attachment else ""),
             f"search name: {search or name!r}", f"{len(queries)} queries:"]
    for n, q in enumerate(queries, 1):
        lines.append(f"{n:3d}. {q.kind:10} {q.language or '-':6} {q.region or '-':8} {q.site or '-':28} {q.text}")
    return lines


def own_pages(where, sites: SiteList | None = None) -> dict[str, str]:
    """The sites that are read on their own search pages instead of an engine "site:" query (R18b / R29)."""
    from wrf import regions_direct

    sites = sites if sites is not None else load_sites()
    return regions_direct.replacements([s.domain for s in sites.sites], origin_lookup.load_regions(), where)


def text(typed: str, board_size: int | None = None, deep: bool = False) -> str:
    where, name, search, queries = resolve(typed, board_size=board_size, deep=deep)
    lines = listing(typed, where, name, search, queries)
    pages = own_pages(where)
    muted = muted_sites()
    lines.append("muted for now (a real run on this PC leaves their site: queries out; the plan above already does): " + (", ".join(sorted(muted)) if muted else "none"))
    lines.append("read on their own search pages (no engine site: query): " + (", ".join(pages) if pages else "-"))
    return "\n".join(lines)
