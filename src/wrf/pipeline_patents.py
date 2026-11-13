"""'Patents only' (R21): no web search at all, only the drawing sheets of the gun's tagged patents, on a board of their own. Nothing tagged for the gun: the run
stops at once with NoPatents and the window says so."""

from __future__ import annotations

from wrf import paths, patents, pipeline_end, precheck
from wrf.sorter import sort_records

NO_PATENTS = "No patents for this gun in the app's list."


def require_listed(gun: str, typed: str) -> None:
    """(user decision 2026-11-13) "Patents only" for a gun the app's list has no patents for: precheck.NoPatents is raised at once, before anything is searched, also
    before the one search that checks a name the gun table does not know. Offline: the gun table and the patent index only."""
    from wrf import origin, search_name

    where = origin.lookup(gun)
    name = where.corrected or gun  # a repaired typo (kolibro -> kolibri), as the run itself would search it
    names = (search_name.for_origin(name, where), *(where.names or []))
    if not patents.candidates(name, getattr(where, "manufacturer", "") or "", names=names):
        raise precheck.NoPatents(typed)


def only(report, *, gun, typed, searched, where, sites, out_dir, cache_dir, download_kwargs, board_size, progress, lap, seeds, store, store_path, page_fetch):
    """The finished RunReport of a patents-only run: no image search, no photo board, only the drawing sheets of the patents in the app's list.
    Raises precheck.NoPatents when the app's list has none, whatever the search provider (user decision 2026-11-13; until then a run with a real provider went on
    and finished with an empty board)."""
    names = (searched, *where.names)
    if not patents.candidates(gun, getattr(where, "manufacturer", "") or "", names=names):
        raise precheck.NoPatents(typed)
    report.patents_only = True
    images_dir = cache_dir or paths.cache_dir() / "images"
    scored = patents.drawing_records(gun, getattr(where, "manufacturer", "") or "", images_dir, report, download_kwargs, progress, names)
    lap("patents")
    progress("sorting")
    board = sort_records(scored, sites)
    return pipeline_end.finish(report, board, scored, gun=gun, asked=(), board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites, seeds=seeds,
                               store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap, att_board=False, left_hand=False, read_sides=False)
