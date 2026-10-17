"""Pipeline stages that run more than once: the image-layer filters and the page-expansion pass."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from wrf import (blocklist, checks, dedupe, disassembled, documents, download, expand, fakes, fullsize, games, guard, layout,
                 museums, safety)
from wrf import recover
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
    out_dir: Path | None = None,
    effort=None,
    yandex=None,
    extra_pdfs: list[str] | None = None,
    download_kwargs: dict | None = None,
    progress: Callable[[str], None] = lambda msg: None,
) -> list[ImageRecord]:
    """Dig into the source pages of the best images; return `scored` plus what they added.

    New pictures are filtered, downloaded, checked, de-duplicated against everything already
    scored, scored, and put through the same image filters. Counters on `report` add up.
    """
    pages = expand.choose_pages(board, sites, bl, **({"limit": effort.expand_pages, "per_domain": effort.per_domain} if effort else {}))
    if not pages and not extra_pdfs:
        return scored
    t0 = time.monotonic()

    def detail(name: str) -> None:  # seconds spent inside this pass, shown after the stage times in the summary
        nonlocal t0
        now = time.monotonic()
        report.timing_detail[name] = report.timing_detail.get(name, 0.0) + now - t0
        t0 = now

    progress(f"expanding {len(pages)} source pages")
    pdf_urls: list[str] = list(extra_pdfs or [])  # PDFs linked from saved pages come first
    report.expanded_pages, found = expand.collect(pages, fetch, bl, pdfs=pdf_urls, **({"max_new": effort.max_new, "thread_pages": effort.thread_pages, "budget": effort.budget} if effort else {})) if pages else (0, [])
    detail("expansion: read pages")
    cands = [c for c in blocklist.filter_candidates(fullsize.upgrade(museums.full_size(found)), bl)[0]
             if c.image_url not in known_urls]  # known bigger versions first (museums, full-size rules)
    from wrf import pipeline as _pipeline  # the same per-site cap as the first download (imported here: pipeline imports this module)

    cands, _ = _pipeline.cap_per_host(cands, _pipeline.host_cap_for(report.board_size))
    kwargs = download_kwargs or {}
    polite = {k: v for k, v in kwargs.items() if k in ("delay", "transport")}
    kept: list[ImageRecord] = []
    if cands:
        progress(f"downloading {len(cands)} images from expanded pages")
        results = download.fetch_all(cands, images_dir, **kwargs)
        records = download.to_records(results) + recover.recover(results, images_dir, yandex, **polite)
        kept, _ = checks.basic(records, keep_blurry="blurry" in off)
    detail("expansion: download + checks")
    diagrams: list[ImageRecord] = []
    if pdf_urls and out_dir is not None:
        progress(f"reading {min(len(pdf_urls), documents.MAX_PDFS)} PDF documents")
        pdfs = documents.download_pdfs(pdf_urls, out_dir, limit=documents.MAX_SAVED_PDFS if extra_pdfs else documents.MAX_PDFS, **polite)
        report.pdfs = len(pdfs)
        for cand, path in documents.candidates_from(pdfs, images_dir):
            rec = ImageRecord(candidate=cand, path=path)
            (diagrams if cand.source == "pdf-diagram" else kept).append(rec)
        photos = [r for r in kept if r.candidate.source == "pdf-photo"]
        checked, _ = checks.basic(photos, keep_blurry="blurry" in off)
        kept = [r for r in kept if r.candidate.source != "pdf-photo"] + checked
        diagrams, _ = checks.basic(diagrams, keep_blurry=True)
        report.diagram_pages = len(diagrams)
    detail("expansion: PDFs")
    report.expanded_added = len(kept)
    older = scored
    fresh: list[ImageRecord] = []
    if kept:
        unique, dup_map = dedupe.collapse(
            scored + kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, sites),
            is_open=lambda r: museums.is_open(r.candidate),
        )
        report.duplicates += len(dup_map)
        winners = {id(r) for r in unique}
        fresh = [r for r in kept if id(r) in winners]
        older = [r for r in scored if id(r) in winners]
    detail("expansion: dedupe")
    scored_new = score_fn(fresh, gun) if fresh else []
    disassembled.apply_text(scored_new)
    new = image_filters(scored_new, report, off)
    detail("expansion: CLIP")
    return older + new + diagrams
