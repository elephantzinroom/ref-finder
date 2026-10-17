"""The whole run, stage by stage. Each stage is a plain function from earlier modules."""

from __future__ import annotations

import inspect
import time
from functools import partial
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from wrf import (
    archive_index,
    blocklist,
    cache,
    checks,
    condition,
    credits,
    direct,
    disassembled,
    effort,
    config,
    dedupe,
    download,
    failures,
    export,
    expand,
    filters,
    fullsize,
    funnel,
    guard,
    learned,
    museums,
    originals,
    pur,
    recover,
    regions,
    rivals,
    stages,
    wear_clip,
)
from wrf import origin as origin_lookup
from wrf import saved_pages as saved_pages_mod
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.providers.base import Provider
from wrf.regions import Query
from wrf.report import RunReport  # noqa: F401  (re-exported: other modules import it from here)
from wrf.sites import candidate_is_mainstream
from wrf.sorter import SECTIONS, select_board, sort_records


def size_summary(long_sides: list[int]) -> tuple[int, int, int]:
    """(min, median, max) of long-side pixel sizes; (0, 0, 0) for an empty list."""
    if not long_sides:
        return (0, 0, 0)
    ordered = sorted(long_sides)
    return (ordered[0], ordered[len(ordered) // 2], ordered[-1])


def _accepts_hints(provider: Provider) -> bool:
    """True if provider.search takes the planner's per-query `engines` / `language` hints."""
    try:
        params = inspect.signature(provider.search).parameters
    except (TypeError, ValueError):
        return False
    return "engines" in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def _accepts(provider: Provider, name: str) -> bool:
    try:
        params = inspect.signature(provider.search).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def gather(
    provider: Provider,
    queries: list[Query],
    sleep: Callable[[float], None] = time.sleep,
    *,
    per_query_limit: int | None = None,
    pages: int | None = None,
) -> list[list[Candidate]]:
    """Run every planned query; one result list per query, in query order.

    An image URL appears only in the first query that returned it, so lists never overlap.
    Providers may set `query_delay` (seconds) to pause between queries.
    """
    delay = getattr(provider, "query_delay", 0.0)
    hints = _accepts_hints(provider)
    seen: set[str] = set()
    per_query: list[list[Candidate]] = []
    for n, q in enumerate(queries):
        if n and delay > 0:
            sleep(delay)
        kwargs = {"engines": q.engines, "language": q.language} if hints else {}
        if per_query_limit and _accepts(provider, "limit"):
            kwargs["limit"] = per_query_limit
        if pages and hints and _accepts(provider, "pages"):
            kwargs["pages"] = pages
        fresh: list[Candidate] = []
        for cand in provider.search(q.text, site=q.site, **kwargs):
            if cand.image_url not in seen:
                seen.add(cand.image_url)
                cand.region = q.region  # remembered for learning (T15)
                cand.query = q.text + (f" site:{q.site}" if q.site else "")
                fresh.append(cand)
        per_query.append(fresh)
    return per_query


def cap_per_host(candidates: list[Candidate], cap: int) -> tuple[list[Candidate], int]:
    """At most `cap` pictures per image host, in the order given (so the best-ranked of each host stay). One host is downloaded from
    one file per second, so a host with 60 thumbnails would otherwise decide how long the whole stage takes. Returns (kept, dropped)."""
    seen: dict[str, int] = {}
    kept: list[Candidate] = []
    for c in candidates:
        host = blocklist.host_of(c.image_url)
        seen[host] = seen.get(host, 0) + 1
        if not host or seen[host] <= cap:
            kept.append(c)
    return kept, len(candidates) - len(kept)


def host_cap_for(board_size: int | None) -> int:
    """MAX_PER_HOST for a 60-picture board, more for bigger boards (40% of the board), x3 for 'Max'."""
    return max(config.MAX_PER_HOST, int(0.4 * board_size)) if board_size else 3 * config.MAX_PER_HOST


def interleave(per_query: list[list[Candidate]], cap: int | None = None) -> list[Candidate]:
    """Round-robin across queries so each gets an even share of the cap.

    Takes the best-ranked unused result of each query in turn; a query that runs dry
    simply hands its share to the others. With no cap this is just a fair ordering.
    """
    out: list[Candidate] = []
    depth = max((len(lst) for lst in per_query), default=0)
    for i in range(depth):
        for lst in per_query:
            if i < len(lst):
                out.append(lst[i])
                if cap and len(out) >= cap:
                    return out
    return out


def run(
    gun: str,
    provider: Provider,
    *,
    sites: SiteList | None = None,
    max_images: int | None = None,
    cache_dir: Path | None = None,
    output_root: Path | None = None,
    score_fn: Callable[[list[ImageRecord], str], list[ImageRecord]] | None = None,
    download_kwargs: dict | None = None,
    upgrade_originals: bool | None = None,  # None = on, except for the offline fixtures
    extra_candidates: list[Candidate] | None = None,  # e.g. video frames (optional module)
    learned_path: Path | None = None,  # None: cache/learned_sites.json (not for offline fixtures)
    board_size: int | None = None,  # None/0: no limit; extra images go to <out>/extra/
    expand_pages: bool | None = None,  # None = on, except for the offline fixtures
    deep: bool = False,  # Deeper search: about 3x the searching, slow (long Crawl-delay) sites allowed
    saved_pages: list | None = None,  # files saved from the user's browser (--page); saved_pages/ is read too
    allow: Iterable[str] = (),  # filters switched off (filters.FILTERS): graphic, stock, blurry
    page_fetch=None,  # guard.Fetch for vetting learned domains (None: a polite real fetcher)
    progress: Callable[[str], None] = lambda msg: None,
) -> RunReport:
    sites = sites if sites is not None else config.load_sites()
    real_scorer = score_fn is None  # the real CLIP scorer (not a test double)
    if real_scorer:
        from wrf import classify  # heavy import: only when really scoring

        score_fn = classify.score
    typed = gun  # what the user typed ("AR-15 oil"): names the folder and the board
    parsed = condition.parse(gun)
    asked = parsed.conditions  # wear conditions in the query; empty = a normal run, nothing below changes
    if asked:
        gun = condition.gun_label(parsed)  # "AR-15", or "gun" when only a condition was typed
        if real_scorer:
            score_fn = partial(classify.score, extra=wear_clip.condition_scores)
    out_dir = (output_root or config.OUTPUT_DIR) / export.slugify(typed)
    report = RunReport(gun=typed, out_dir=out_dir)
    report.conditions = asked
    last = [time.monotonic()]

    def lap(stage: str) -> None:  # seconds since the previous lap, kept per stage in the report (summary line "Time: ...")
        now = time.monotonic()
        report.timings[stage] = report.timings.get(stage, 0.0) + now - last[0]
        last[0] = now


    where = origin_lookup.lookup(gun)  # offline: bundled table -> aliases -> Cyrillic -> both
    regions_data = origin_lookup.load_regions()
    store_path = learned_path
    if store_path is None and getattr(provider, "name", "") != "fixtures":
        store_path = (cache_dir or config.CACHE_DIR) / "learned_sites.json"
    store = learned.load(store_path) if store_path else learned.Store()
    # domains the guard blocked in earlier runs are treated like airsoft shops from now on
    seeds = learned.all_seeds(regions_data)
    bl = blocklist.load().with_blocked(d for d in store.blocked if not learned.is_seed(d, seeds))
    off = frozenset(allow or ())  # filters the user switched off
    report.filters_off = [f for f in filters.FILTERS if f in off]
    if "stock" in off:
        bl = bl.without_stock()
    eff = effort.for_count(board_size, deep)
    report.deep = deep
    report.board_size = board_size or None
    if deep:  # also download from sites that ask for a long Crawl-delay
        download_kwargs = {**(download_kwargs or {}), "skip_over": None}  # more pictures asked = more searching (never lower filters)
    if asked:
        queries = condition.plan(parsed.gun, where, sites, eff.queries, regions_data, asked)
    else:
        queries = regions.plan(
            gun, where, sites, eff.queries, regions_data,
            learned=learned.suggestions(store, sites, seeds),
        )
    report.learned_queries = sum(1 for q in queries if q.kind == "learned")
    report.queries = len(queries)
    report.bloc, report.origin_source = where.bloc, where.source
    report.queries_by_region = regions.summary(queries)
    progress(f"searching ({len(queries)} queries)")
    per_query = gather(provider, queries, per_query_limit=eff.per_query, pages=eff.pages)
    if hasattr(provider, "health"):
        report.engine_health = provider.health()
    if hasattr(provider, "usable") and not provider.usable():
        # every search engine is blocked this run: still search the verified sites on their own search pages
        report.engines_unavailable = True
        direct_cands, report.direct_sites = direct.run(
            gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl)
        if direct_cands:
            per_query.append(direct_cands)
    if extra_candidates:  # joins as one more "query" so the cap stays evenly split
        per_query.append(list(extra_candidates))
        report.extra = len(extra_candidates)
    saved = saved_pages_mod.load(gun, where, explicit=saved_pages) if getattr(provider, "name", "") != "fixtures" or saved_pages else []
    if saved:
        per_query.append(saved_pages_mod.candidates(saved))
        report.saved_pages = len(saved)
    saved_pdfs = [u for p in saved for u in p.pdfs]
    archived, archived_pdfs = archive_index.gallery(gun, where) if getattr(provider, "name", "") != "fixtures" else ([], [])
    if archived:  # files of gated sites, listed by the Web Archive index shipped with the app
        per_query.append(archived)
        report.archive_gallery = len(archived)
        saved_pdfs += archived_pdfs
    report.found = sum(len(lst) for lst in per_query)
    lap("search")

    # Hard text/domain filters, before anything is downloaded: stock photo sites and
    # watermark markers; airsoft/replica/toy/prop words in title, URLs or domain.
    per_query = [fullsize.upgrade(museums.full_size(lst)) for lst in per_query]  # known bigger versions first
    for n, lst in enumerate(per_query):
        per_query[n], counts = blocklist.filter_candidates(lst, bl)
        report.blocked_stock += counts.get(blocklist.STOCK, 0) + counts.get(blocklist.WATERMARK, 0)
        report.blocked_text += counts.get(blocklist.AIRSOFT_DOMAIN, 0) + counts.get(
            blocklist.AIRSOFT_TEXT, 0
        )
        report.blocked_games += counts.get(blocklist.GAME_DOMAIN, 0) + counts.get(blocklist.GAME_TEXT, 0)
        report.blocked_text += counts.get(blocklist.UNLAWFUL, 0)  # counted with the other text blocks
        per_query[n], other = rivals.drop_other_gun(per_query[n], gun)  # title / address names a different gun, not ours
        report.other_gun += other
    filtered = []
    thumbnails: list[Candidate] = []  # reported too small: the page may have the original
    for lst in per_query:
        kept_q, small_q = checks.split_reported_size(lst)
        filtered.append(kept_q)
        thumbnails += small_q
    report.skipped_small = len(thumbnails)
    # cap after the prefilter, split evenly across queries, so --max counts images worth
    # downloading and the plain query cannot crowd out the site-restricted ones
    candidates = interleave(filtered, max_images)
    candidates, report.host_capped = cap_per_host(candidates, host_cap_for(board_size))
    report.candidates = len(candidates)

    images_dir = cache_dir or config.CACHE_DIR / "images"
    candidates, report.skipped_known = cache.skip_known(candidates, images_dir, off)  # rejected in an earlier run, for a reason that still applies
    progress(f"downloading {len(candidates)} images")
    results = download.fetch_all(candidates, images_dir, **(download_kwargs or {}))
    records = download.to_records(results)
    report.downloaded = len(records)
    report.download_failed = len(results) - len(records)
    report.failed = failures.from_results(results)  # listed in failed_downloads.txt unless a copy is found below
    if expand_pages is None:  # offline fixtures have made-up page URLs: never fetch them
        expand_pages = getattr(provider, "name", "") != "fixtures"
    polite = {k: v for k, v in (download_kwargs or {}).items() if k in ("delay", "transport")}
    yandex = None
    if expand_pages:  # dead image links: one try at the Web Archive copy
        yandex = recover.YandexCopies()  # one budget of Yandex lookups for the whole run
        repaired = recover.recover(results, images_dir, yandex, **polite)
        report.wayback = sum(1 for r in repaired if r.candidate.via == "archive")
        report.yandex_copies = sum(1 for r in repaired if r.candidate.via == "yandex")
        records += repaired
        report.failed = failures.drop_recovered(report.failed, repaired)

    lap("download")
    progress("checking quality")
    kept, dropped = checks.basic(records, keep_blurry="blurry" in off)
    report.dropped = dict(Counter(d.reason for d in dropped))
    stages.remember(report, [(d.record, d.reason) for d in dropped if d.reason in ("small", "blurry", "broken")])
    lap("checks")

    # Thumbnails (reported small, or small once downloaded): follow the source page for
    # the full-size original, then judge the originals like any other image.
    # (video frames have no "original": their source page is a watch page, not a photo page)
    thumbnails += [
        d.record.candidate for d in dropped
        if d.reason == "small" and d.record.candidate.timestamp is None
    ]
    if upgrade_originals is None:  # offline fixtures have made-up page URLs: never fetch them
        upgrade_originals = getattr(provider, "name", "") != "fixtures"
    if thumbnails and upgrade_originals:
        progress(f"looking for full-size originals ({min(len(thumbnails), eff.upgrades)} pages)")
        originals_ = originals.upgrade(thumbnails, images_dir, limit=eff.upgrades, **polite)
        report.upgrade_tried = len(originals_)
        allowed = {c.image_url for c in blocklist.filter_candidates([r.candidate for r in originals_], bl)[0]}
        originals_ = [r for r in originals_ if r.candidate.image_url in allowed]  # no stock CDNs
        better, _ = checks.basic(originals_, keep_blurry="blurry" in off)
        report.upgraded = len(better)
        kept += better

    lap("originals")
    progress("removing duplicates")
    # a mainstream copy (Pinterest ...) always loses against the same picture from another site
    unique, dup_map = dedupe.collapse(
        kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, sites),
        is_open=lambda r: museums.is_open(r.candidate),
    )
    report.duplicates = len(dup_map)

    lap("dedupe")
    progress(f"classifying {len(unique)} images")
    scored = score_fn(unique, gun)
    disassembled.apply_text(scored)

    scored = stages.image_filters(scored, report, off)
    gun_keys = rivals.naming_keys(parsed.gun if asked else gun) if (gun != "gun" and (not asked or parsed.gun)) else set()
    scored = stages.consensus(scored, report, gun, gun_keys)
    lap("clip")

    progress("sorting")
    fetch_pages = page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None if deep else config.LONG_CRAWL_DELAY)
    if expand_pages:  # priority photographers' Commons files: read the credit on the file page
        report.priority_credits = credits.mark(scored, fetch_pages)
    board = sort_records(scored, sites, asked=asked)
    if expand_pages:
        scored = stages.expand_pass(
            scored, board, gun=gun, sites=sites, bl=bl, off=off, report=report, images_dir=images_dir,
            score_fn=score_fn, fetch=fetch_pages,
            effort=eff, yandex=yandex, extra_pdfs=saved_pdfs, known_urls={c.image_url for c in candidates} | {c.image_url for c in thumbnails}, out_dir=out_dir, download_kwargs=download_kwargs, progress=progress,
        )
        scored = stages.consensus(scored, report, gun, gun_keys)
        board = sort_records(scored, sites, asked=asked)
    lap("expansion")
    report.wrong_gun = len(scored) - sum(len(v) for v in board.values())
    report.board_size = board_size or None
    board, extras = select_board(board, board_size)
    report.board_cut = sum(len(v) for v in extras.values())
    report.sections = {name: len(board[name]) for name in SECTIONS}
    if asked:
        report.wear_labels = dict(Counter(r.placement.label for r in board["wear"] if r.placement))
    report.section_sizes = {
        name: size_summary([max(r.width, r.height) for r in board[name]])
        for name in SECTIONS
        if board[name]
    }

    export.export_all(board, out_dir, extras)
    report.failed_path = failures.write(report.failed, out_dir)
    all_on_board = [r for sec in board.values() for r in sec]
    report.board_originals = sum(1 for r in all_on_board if fullsize.is_original(r.candidate))
    report.expanded_kept = sum(
        1 for sec in (*board.values(), *extras.values()) for r in sec if r.candidate.source == "expand"
    )
    report.blurry_kept = sum(1 for sec in board.values() for r in sec if r.scores.blurry)
    report.funnel = funnel.build(report)
    notes = [n for n in (filters.off_line(report.filters_off), funnel.expansion_line(report), funnel.originals_line(report), funnel.engine_line(report), funnel.timing_line(report), funnel.condition_line(report)) if n]
    export.write_summary(funnel.format_lines(report.funnel) + [funnel.explain(report.funnel)] + notes, out_dir)

    lap("export")
    if store_path is not None:  # learn from this run: which domains gave good images
        try:
            on_board = [r for sec in board.values() for r in sec]
            store = learned.observe(store, on_board, sites, seeds)
            if learned.pending(store, sites, seeds):
                progress("checking new learned sites")
                store, report.learned_blocked = guard.vet(
                    store, sites, seeds, page_fetch or guard.PageFetcher(), placed=on_board
                )
            learned.save(store, store_path)
            report.learned_domains = sum(len(d) for d in store.values())
        except OSError:
            pass  # a read-only cache must never break a run

    lap("learn")
    progress("writing PureRef board")
    pur_file = out_dir / f"{export.slugify(gun)}.pur"
    try:
        pur.write_board(board, pur_file)
        report.pur_path = pur_file
    except Exception as exc:  # the folders are the fallback, never fail the run
        pur_file.unlink(missing_ok=True)
        report.pur_error = f"{type(exc).__name__}: {exc}"
    try:  # clean the picture cache: unused pictures go, remembered rejections stay in a small index (cache.py); never fails the run
        report.cache_cleanup = cache.finish_run(images_dir, board, extras, report.rejected)
        report.cache_mb = cache.size_mb(images_dir.parent if images_dir.name == "images" else images_dir)
        with open(out_dir / "run_summary.txt", "a", encoding="utf-8") as fh:
            fh.write(chr(10) + funnel.cache_line(report) + chr(10))
    except OSError:
        pass
    lap("board file")
    return report
