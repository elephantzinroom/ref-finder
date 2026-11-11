"""'Patents only' (R21): no web search at all, only the drawing sheets of the gun's tagged patents, on a board of their own. Nothing tagged for the gun: the run
stops at once with NoPatents and the window says so."""

from __future__ import annotations

from wrf import paths, patents, pipeline_end, precheck
from wrf.sorter import sort_records

NO_PATENTS = "The app's list has no patents for {gun} yet. Choose \"Photos + patents\" to search the web."


def only(report, *, gun, typed, searched, where, sites, out_dir, cache_dir, download_kwargs, board_size, progress, lap, seeds, store, store_path, page_fetch, provider=None, attachment=False):
    """The finished RunReport of a patents-only run: no image search, no photo board, only the patents' drawing sheets (the app's list and, with a web search, the patent pages
    the engines name). Raises precheck.NoPatents only when nothing can be searched (no web search) and the app's list has none."""
    names = (searched, *where.names)
    live = provider is not None and getattr(provider, "name", "") != "fixtures"
    if not live and not patents.candidates(gun, getattr(where, "manufacturer", "") or "", names=names):
        raise precheck.NoPatents(typed)
    report.patents_only = True
    from wrf import expand, guard

    images_dir = cache_dir or paths.cache_dir() / "images"
    fetch = page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None)
    scored = patents.drawing_records(gun, getattr(where, "manufacturer", "") or "", images_dir, report, download_kwargs, progress, names,
                                     provider=provider if live else None, fetch=fetch, attachment=attachment, live_name=searched)
    lap("patents")
    progress("sorting")
    board = sort_records(scored, sites)
    return pipeline_end.finish(report, board, scored, gun=gun, asked=(), board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites, seeds=seeds,
                               store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap, att_board=False, left_hand=False, read_sides=False)
