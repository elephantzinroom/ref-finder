"""Pipeline stages that run more than once: the image-layer filters and the page-expansion pass."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from wrf import blocklist, checks, dedupe, download, expand, fakes, games, guard, layout, museums, safety
from wrf.config import SiteList
from wrf.models import ImageRecord
from wrf.sites import candidate_is_mainstream


def image_filters(scored: list[ImageRecord], report, off: frozenset[str]) -> list[ImageRecord]:
    """Graphic content, collages, game/render look, airsoft look. Counters add up across calls."""
    scored, flagged = safety.split_unsafe(scored)
    if "graphic" in off:  # user's choice: keep them (and their files)
        report.graphic_kept += len(flagged)
        scored = scored + flagged
    else:
        safety.discard_files(flagged)  # never keep flagged images on disk
        report.unsafe += len(flagged)
    scored, collages = layout.split_collages(scored)
    report.collages += len(collages)
    scored, games_ = games.split_games(scored)
    report.game_image += len(games_)
    scored, fakes_ = fakes.split_fakes(scored)
    report.fake_image += len(fakes_)
    return scored


def expand_pass(
    scored: list[ImageRecord],
    board: dict[str, list[ImageRecord]],
    *,
    gun: str,
    sites: SiteList,
    bl: blocklist.Blocklist,
    off: frozenset[str],
    report,
    images_dir: Path,
    score_fn: Callable[[list[ImageRecord], str], list[ImageRecord]],
    fetch: guard.Fetch,
    known_urls: set[str],
    download_kwargs: dict | None = None,
    progress: Callable[[str], None] = lambda msg: None,
) -> list[ImageRecord]:
    """Dig into the source pages of the best images; return `scored` plus what they added.

    New pictures are filtered, downloaded, checked, de-duplicated against everything already
    scored, scored, and put through the same image filters. Counters on `report` add up.
    """
    pages = expand.choose_pages(board, sites, bl)
    if not pages:
        return scored
    progress(f"expanding {len(pages)} source pages")
    report.expanded_pages, found = expand.collect(pages, fetch, bl)
    cands = [c for c in blocklist.filter_candidates(museums.full_size(found), bl)[0]  # museum photos: full size
             if c.image_url not in known_urls]
    if not cands:
        return scored
    progress(f"downloading {len(cands)} images from expanded pages")
    kwargs = download_kwargs or {}
    results = download.fetch_all(cands, images_dir, **kwargs)
    polite = {k: v for k, v in kwargs.items() if k in ("delay", "transport")}
    records = download.to_records(results) + expand.repair(results, images_dir, **polite)
    kept, _ = checks.basic(records, keep_blurry="blurry" in off)
    report.expanded_added = len(kept)
    if not kept:
        return scored
    unique, dup_map = dedupe.collapse(
        scored + kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, sites),
        is_open=lambda r: museums.is_open(r.candidate),
    )
    report.duplicates += len(dup_map)
    winners = {id(r) for r in unique}
    fresh = [r for r in kept if id(r) in winners]
    older = [r for r in scored if id(r) in winners]
    return older + image_filters(score_fn(fresh, gun) if fresh else [], report, off)
