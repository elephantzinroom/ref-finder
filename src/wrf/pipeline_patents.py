"""'Patents only' (R21): no web search at all, only the drawing sheets of the gun's tagged patents, on a board of their own. Nothing tagged for the gun: the run
stops at once with NoPatents and the window says so."""

from __future__ import annotations

from wrf import paths, patents, pipeline_end, precheck
from wrf.sorter import sort_records

NO_PATENTS = "The app's list has no patents for {gun} yet. Choose \"Photos + patents\" to search the web."


def only(report, *, gun, typed, searched, where, sites, out_dir, cache_dir, download_kwargs, board_size, progress, lap, seeds, store, store_path, page_fetch, provider=None):
    """The finished RunReport of a patents-only run: no image search, no photo board, only the drawing sheets of the patents in the app's list.
    Raises precheck.NoPatents when the app's list has none and the provider is the offline one (or missing). With a real search provider the run goes on and finishes with
    an empty board and the note "Patents: none for this gun in the app's list.": that is what 0.28.8 did while the live patent search was switched off, and deleting
    that search (docs/RULES.md section 10) did not change it."""
    names = (searched, *where.names)
    web = provider is not None and getattr(provider, "name", "") != "fixtures"
    if not web and not patents.candidates(gun, getattr(where, "manufacturer", "") or "", names=names):
        raise precheck.NoPatents(typed)
    report.patents_only = True
    images_dir = cache_dir or paths.cache_dir() / "images"
    scored = patents.drawing_records(gun, getattr(where, "manufacturer", "") or "", images_dir, report, download_kwargs, progress, names)
    lap("patents")
    progress("sorting")
    board = sort_records(scored, sites)
    return pipeline_end.finish(report, board, scored, gun=gun, asked=(), board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites, seeds=seeds,
                               store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap, att_board=False, left_hand=False, read_sides=False)
