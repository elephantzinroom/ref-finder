"""'Patents only' (R21): no web search at all, only the drawing sheets of the gun's tagged patents, on a board of their own. Nothing tagged for the gun: the run
stops at once with NoPatents and the window says so."""

from __future__ import annotations

from wrf import paths, patents, pipeline_end, precheck
from wrf.sorter import sort_records

NO_PATENTS = "The app's list has no patents for {gun} yet. Choose \"Photos + patents\" to search the web."


def only(report, *, gun, typed, searched, where, sites, out_dir, cache_dir, download_kwargs, board_size, progress, lap, seeds, store, store_path, page_fetch):
    """The finished RunReport of a patents-only run (raises precheck.NoPatents when the gun has none)."""
    names = (searched, *where.names)
    if not patents.candidates(gun, getattr(where, "manufacturer", "") or "", names=names):
        raise precheck.NoPatents(typed)
    images_dir = cache_dir or paths.cache_dir() / "images"
    scored = patents.drawing_records(gun, getattr(where, "manufacturer", "") or "", images_dir, report, download_kwargs, progress, names)
    lap("patents")
    progress("sorting")
    board = sort_records(scored, sites)
    return pipeline_end.finish(report, board, scored, gun=gun, asked=(), board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites, seeds=seeds,
                               store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap, att_board=False, left_hand=False, read_sides=False)
