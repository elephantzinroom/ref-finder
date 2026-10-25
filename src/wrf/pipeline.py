"""The whole run, stage by stage. Each stage is a plain function from earlier modules."""

from __future__ import annotations

import time
from functools import partial
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

from wrf import (
    orientation,
    trace,
    archive_index,
    blocklist,
    cache,
    checks,
    condition,
    credits,
    direct,
    disassembled,
    effort,
    attach_clip,
    notices,
    pacing,
    video_step,
    seedcheck,
    attachments,
    config,
    reference_match,
    runctl,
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
    pipeline_end,
    regions,
    rivals,
    stages,
    wear_clip,
)
from wrf import origin as origin_lookup
from wrf import precheck
from wrf import saved_pages as saved_pages_mod
from wrf.config import SiteList
from wrf.gather import _accepts, _accepts_hints, cap_per_host, gather, host_cap_for, interleave, low_value  # noqa: F401  (re-exported)
from wrf.models import Candidate, ImageRecord
from wrf.providers.base import Provider
from wrf.report import RunReport  # noqa: F401  (re-exported: other modules import it from here)
from wrf.sites import candidate_is_mainstream
from wrf.pipeline_end import size_summary  # noqa: F401  (re-exported)
from wrf.sorter import sort_records


BLOCK_STAGE = {blocklist.STOCK: "stock", blocklist.WATERMARK: "stock", blocklist.AIRSOFT_DOMAIN: "airsoft", blocklist.AIRSOFT_TEXT: "airsoft",
               blocklist.GAME_DOMAIN: "game", blocklist.GAME_TEXT: "game", blocklist.UNLAWFUL: "safety", blocklist.NOT_GUN: "gate", blocklist.HIJACKED: "safety"}


def _run(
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
    video_files: Iterable[str] = (),  # the user's own video files (frames are taken like from the free archives)
    learned_path: Path | None = None,  # None: cache/learned_sites.json (not for offline fixtures)
    board_size: int | None = None,  # None/0: no limit; extra images go to <out>/extra/
    expand_pages: bool | None = None,  # None = on, except for the offline fixtures
    deep: bool = False,  # Deeper search: about 3x the searching, slow (long Crawl-delay) sites allowed
    saved_pages: list | None = None,  # files saved from the user's browser (--page); saved_pages/ is read too
    allow: Iterable[str] = (),  # filters switched off (filters.FILTERS): graphic, stock, blurry, small, accessories
    page_fetch=None,  # guard.Fetch for vetting learned domains (None: a polite real fetcher)
    progress: Callable[[str], None] = lambda msg: None,
) -> RunReport:
    sites = sites if sites is not None else config.load_sites()
    real_scorer = score_fn is None  # the real CLIP scorer (not a test double)
    if real_scorer:
        from wrf import classify  # heavy import: only when really scoring

        score_fn = classify.score
    typed = gun  # what the user typed ("AR-15 oil"): names the folder and the board
    if blocklist.unlawful_text(typed):  # safety rule (D4): solvent traps, DIY / homemade suppressors, ghost guns ...: nothing is searched
        raise precheck.BlockedName(typed)
    parsed = condition.parse(gun)
    asked = parsed.conditions  # wear conditions in the query; empty = a normal run, nothing below changes
    if asked:
        gun = condition.gun_label(parsed)  # "AR-15", or "gun" when only a condition was typed
        if real_scorer:
            score_fn = partial(classify.score, extra=wear_clip.condition_scores)
    out_dir = (output_root or config.OUTPUT_DIR) / export.slugify(typed)
    report = RunReport(gun=typed, out_dir=out_dir)
    report.conditions = asked
    report.real_scorer = real_scorer
    last = [time.monotonic()]

    def lap(stage: str) -> None:  # seconds since the previous lap, kept per stage in the report (summary line "Time: ...")
        now = time.monotonic()
        report.timings[stage] = report.timings.get(stage, 0.0) + now - last[0]
        last[0] = now

    inside = [time.monotonic()]

    def part(name: str) -> None:  # seconds since the previous part, kept inside its stage (summary: "Inside: ...")
        now = time.monotonic()
        report.timing_detail[name] = report.timing_detail.get(name, 0.0) + now - inside[0]
        inside[0] = now

    where = origin_lookup.lookup(gun)  # offline: bundled table -> aliases -> Cyrillic -> both
    if where.corrected and not asked:  # a typo was repaired (kolibro -> kolibri): search for the repaired name, the folder keeps what was typed
        report.corrected_name, gun = where.corrected, where.corrected
    report.name_known = where.source in ("table", "alias", "attachment")
    regions_data = origin_lookup.load_regions()
    if where.source == "default" and real_scorer and gun != "gun" and not asked and getattr(provider, "name", "") != "fixtures":
        progress("checking the name")  # a name the table does not know: one search says whether it is a gun at all, and where it is from
        pre = precheck.run(gun, provider)
        if pre.verdict == "not_gun":
            raise precheck.NotAGun(typed, precheck.suggestions(gun))
        if pre.verdict == "attachment":  # (D5) not in the tables and not a gun, but its pictures are sights / suppressors / lights: an unknown ATTACHMENT
            entry = {"n": [gun], "type": pre.kind, "m": "", "c": [pre.country] if pre.country else [], "fits": [], "v": "from the pre-check: not in the attachments table"}
            where = origin_lookup.Origin(gun, origin_lookup.bloc_for_country(pre.country, regions_data) if pre.country else "both", pre.country, None, {}, "precheck", attachment=entry)
            report.origin_note = f"from a quick search of the name (it looks like a {pre.kind}" + (f", {pre.country})" if pre.country else ")")
        elif pre.country:
            where = origin_lookup.Origin(gun, origin_lookup.bloc_for_country(pre.country, regions_data), pre.country, None, {}, "precheck")
            report.origin_note = f"from a quick search of the name ({pre.country})"
    att_board = where.attachment  # the typed name is an attachment (D4): its own sections, only pictures that name it
    att_entries = [att_board] if att_board else (attachments.typical(gun, 3) if gun != "gun" and not asked else [])  # a gun board: its typical attachments
    store_path = learned_path
    if store_path is None and getattr(provider, "name", "") != "fixtures":
        store_path = (cache_dir or config.CACHE_DIR) / "learned_sites.json"
    store = learned.load(store_path) if store_path else learned.Store()
    # domains the guard blocked in earlier runs are treated like airsoft shops from now on
    seeds = learned.all_seeds(regions_data)
    bl = blocklist.load().with_blocked(d for d, why in store.blocked.items() if not learned.is_seed(d, seeds) and not str(why).startswith("hijacked"))
    bl = bl.with_hijacked(d for d, why in store.blocked.items() if str(why).startswith("hijacked"))  # a hijacked domain is blocked even when it is a seed
    off = frozenset(allow or ())  # filters the user switched off
    floor = checks.floor_for(off)  # 1200 px, or 800 px with the small-pictures filter off
    report.filters_off = filters.off_names(off)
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
    seed_pages = regions.direct_seeds(gun, where, regions_data, regions.is_old(where)) if (real_scorer and getattr(provider, "name", "") != "fixtures" and not asked and gun != "gun") else {}
    if real_scorer and getattr(provider, "name", "") != "fixtures":  # the hijacked-domain check, once per release: no seed or learned domain that now serves spam is ever queried
        in_use = [q.site for q in queries if q.site and q.kind in ("seed", "learned")] + list(seed_pages)
        report.hijacked = seedcheck.vet(in_use, regions_data, (cache_dir or config.CACHE_DIR) / "seed_check.json", fetch=page_fetch) if in_use else {}
        if report.hijacked:
            bl = bl.with_hijacked(report.hijacked)
            queries = [q for q in queries if not (q.site and q.site in report.hijacked)]
            seed_pages = {d: t for d, t in seed_pages.items() if d not in report.hijacked}
    report.learned_queries = sum(1 for q in queries if q.kind == "learned")
    report.queries = len(queries)
    report.bloc, report.origin_source = where.bloc, where.source
    if where.source == "maker":
        report.origin_note = f"from maker {where.manufacturer} ({where.country})"
    report.queries_by_region = regions.summary(queries)
    progress(f"searching ({len(queries)} queries)")
    per_query = gather(provider, queries, per_query_limit=eff.per_query, pages=eff.pages)
    if hasattr(provider, "health"):
        report.engine_health = provider.health()
        for note in notices.engine_notices(report.engine_health):  # the status line says it as soon as it is known
            progress(note)
    if hasattr(provider, "usable") and not provider.usable():
        # every search engine is blocked this run: still search the verified sites on their own search pages
        report.engines_unavailable = True
        direct_cands, report.direct_sites = direct.run(
            gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl)
        if direct_cands:
            per_query.append(direct_cands)
    if seed_pages:  # batch 4 picks (Europeana, Hermann Historica, Cody ...): the sites' own search pages, robots.txt and delays honoured
        progress("reading museum and forum search pages")
        seed_cands, report.direct_seeds = direct.run(gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl, sites=seed_pages, limits=regions.direct_limits(regions_data))
        if seed_cands:
            per_query.append(seed_cands)
    if "video" in off or video_files:
        lap("search")  # the search so far; the video step is timed on its own  # V1: its own step and its own time in the summary
        if "video" in off:
            progress(notices.VIDEO_ON)
        step = video_step.run(gun, use_archives="video" in off and getattr(provider, "name", "") != "fixtures", files=video_files,
                              work_dir=config.CACHE_DIR / "video", progress=progress, fetcher=page_fetch)
        report.video_note = step.note()
        extra_candidates = list(extra_candidates or []) + step.candidates
        lap("video")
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
    tr = trace.current()
    for lst in per_query:
        tr.found(lst)
    lap("search")

    # Hard text/domain filters, before anything is downloaded: stock photo sites and
    # watermark markers; airsoft/replica/toy/prop words in title, URLs or domain.
    per_query = [fullsize.upgrade(museums.full_size(lst)) for lst in per_query]  # known bigger versions first
    for n, lst in enumerate(per_query):
        per_query[n], counts = blocklist.filter_candidates(lst, bl, on_drop=lambda c, why: tr.drop([c], BLOCK_STAGE.get(why, "airsoft"), why))
        report.blocked_stock += counts.get(blocklist.STOCK, 0) + counts.get(blocklist.WATERMARK, 0)
        report.blocked_text += counts.get(blocklist.AIRSOFT_DOMAIN, 0) + counts.get(
            blocklist.AIRSOFT_TEXT, 0
        )
        report.blocked_games += counts.get(blocklist.GAME_DOMAIN, 0) + counts.get(blocklist.GAME_TEXT, 0)
        report.blocked_text += counts.get(blocklist.UNLAWFUL, 0) + counts.get(blocklist.HIJACKED, 0)  # counted with the other text blocks
        report.not_gun += counts.get(blocklist.NOT_GUN, 0)
        per_query[n], other = rivals.drop_other_gun(per_query[n], gun, on_drop=lambda c, o: tr.drop([c], "name_rival", f"title / address names another gun: {o}"))  # not ours
        report.other_gun += other
    filtered = []
    thumbnails: list[Candidate] = []  # reported too small: the page may have the original
    for lst in per_query:
        kept_q, small_q = checks.split_reported_size(lst, floor)
        tr.drop(small_q, "size_reported", "reported too small (the page's original is tried)")
        filtered.append(kept_q)
        thumbnails += small_q
    report.skipped_small = len(thumbnails)
    # cap after the prefilter, split evenly across queries, so --max counts images worth
    # downloading and the plain query cannot crowd out the site-restricted ones
    candidates = interleave(filtered, max_images)
    candidates, report.host_capped = cap_per_host(candidates, host_cap_for(board_size), only=lambda c: low_value(c, sites))
    report.candidates = len(candidates)

    images_dir = cache_dir or config.CACHE_DIR / "images"
    candidates, report.skipped_known = cache.skip_known(candidates, images_dir, off)  # rejected in an earlier run, for a reason that still applies
    wanted = {c.image_url for c in candidates}
    tr.drop([c for lst in filtered for c in lst if c.image_url not in wanted], "cut", "over the run's picture limit / per-site cap, or rejected in an earlier run")
    progress(f"downloading {len(candidates)} images")
    results = download.fetch_all(candidates, images_dir, **(download_kwargs or {}))
    records = download.to_records(results)
    report.downloaded = len(records)
    report.download_failed = len(results) - len(records)
    report.failed = failures.from_results(results)  # listed in failed_downloads.txt unless a copy is found below
    tr.drop_each([(r.candidate, r.error or "failed") for r in results if not r.ok], "download")
    if expand_pages is None:  # offline fixtures have made-up page URLs: never fetch them
        expand_pages = getattr(provider, "name", "") != "fixtures"
    polite = {k: v for k, v in (download_kwargs or {}).items() if k in ("delay", "transport")}
    yandex = None
    stop = runctl.current().stop_requested
    if expand_pages and not stop():  # dead image links: one try at the Web Archive copy
        yandex = recover.YandexCopies()  # one budget of Yandex lookups for the whole run
        repaired = recover.recover(results, images_dir, yandex, **polite)
        report.wayback = sum(1 for r in repaired if r.candidate.via == "archive")
        report.yandex_copies = sum(1 for r in repaired if r.candidate.via == "yandex")
        records += repaired
        report.failed = failures.drop_recovered(report.failed, repaired)

    lap("download")
    progress("checking quality")
    kept, dropped = checks.basic(records, floor, keep_blurry="blurry" in off)
    report.dropped = dict(Counter(d.reason for d in dropped))
    stages.remember(report, [(d.record, d.reason) for d in dropped if d.reason in ("small", "blurry", "broken")])
    tr.drop_each([(d.record, d.reason) for d in dropped if d.reason == "blurry"], "blur")
    tr.drop_each([(d.record, d.reason) for d in dropped if d.reason != "blurry"], "size")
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
    if thumbnails and upgrade_originals and not stop():
        progress(f"looking for full-size originals ({min(len(thumbnails), eff.upgrades)} pages)")
        originals_ = originals.upgrade(thumbnails, images_dir, limit=eff.upgrades, **polite)
        report.upgrade_tried = len(originals_)
        allowed = {c.image_url for c in blocklist.filter_candidates([r.candidate for r in originals_], bl)[0]}
        originals_ = [r for r in originals_ if r.candidate.image_url in allowed]  # no stock CDNs
        better, _ = checks.basic(originals_, floor, keep_blurry="blurry" in off)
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
    by_url = {r.candidate.image_url: r for r in kept}
    tr.drop_each([(by_url[u], f"duplicate of {w}") for u, w in dup_map.items() if u in by_url], "dedupe")

    lap("dedupe")
    progress(f"classifying {len(unique)} images")
    inside[0] = time.monotonic()
    scored = score_fn(unique, gun)
    if att_entries:
        attach_clip.score(scored, gun)
        report.attach_tagged = attachments.tag(scored, att_entries)
    disassembled.apply_text(scored)
    tr.scores(scored)
    part("clip: picture scores")

    own_type = rivals.gun_type(parsed.gun if asked else gun) if (gun != "gun" and not att_board and (not asked or parsed.gun)) else None
    scored = stages.image_filters(scored, report, off, own_type, gun)
    part("clip: filters")
    gun_keys = attachments.keys(att_board) if att_board else (rivals.naming_keys(parsed.gun if asked else gun) if (gun != "gun" and (not asked or parsed.gun)) else set())
    scored = stages.consensus(scored, report, gun, gun_keys)
    part("clip: consensus")
    lap("clip")

    progress("sorting")
    fetch_pages = page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None if deep else config.LONG_CRAWL_DELAY)
    if expand_pages:  # priority photographers' Commons files: read the credit on the file page
        report.priority_credits = credits.mark(scored, fetch_pages)
    named_only = rivals.evidence_filter(scored, gun, report) if (gun != "gun" and real_scorer and not att_board) else None  # a gun the web has few NAMED pictures of: only named pictures
    evidence = reference_match.extend(named_only, scored, report) if named_only else None  # ... and the pictures that look like them
    bonus = None
    if where.variant:  # a variant was typed (SR-3M): pictures naming exactly that variant rank above ones that name only the base gun
        vkeys = {origin_lookup.normalise(gun)} | {origin_lookup.normalise(t) for t in where.labels.values()}
        bonus = lambda r: config.VARIANT_BONUS if rivals.names_ours(rivals.candidate_text(r.candidate), vkeys) else 0.0  # noqa: E731
    board = sort_records(scored, sites, asked=asked, left_hand=orientation.asked_left_hand(typed), name_evidence=evidence, name_bonus=bonus, attachments_board=bool(att_board))
    if expand_pages and not stop():
        scored = stages.expand_pass(
            scored, board, gun=gun, sites=sites, bl=bl, off=off, report=report, images_dir=images_dir,
            score_fn=score_fn, fetch=fetch_pages,
            effort=eff, yandex=yandex, extra_pdfs=saved_pdfs, known_urls={c.image_url for c in candidates} | {c.image_url for c in thumbnails}, out_dir=out_dir, download_kwargs=download_kwargs, progress=progress,
        )
        scored = stages.consensus(scored, report, gun, gun_keys)
        evidence = reference_match.extend(named_only, scored, report) if named_only else None
        board = sort_records(scored, sites, asked=asked, left_hand=orientation.asked_left_hand(typed), name_evidence=evidence, name_bonus=bonus, attachments_board=bool(att_board))
    lap("expansion")
    return pipeline_end.finish(
        report, board, scored, gun=gun, asked=asked, board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites,
        seeds=seeds, store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap,
    )


def run(gun: str, provider: Provider, *, debug: bool = False, **kwargs) -> RunReport:
    """One search run (see _run for the options). Wrapped in a RunControl: Stop, the time budget and the status line's waits.
    `debug`: also write debug.csv and debug_log.txt (trace.py) next to the board."""
    budget = runctl.LONG_BUDGET if (kwargs.get("deep") or not kwargs.get("board_size")) else runctl.NORMAL_BUDGET
    progress = kwargs.get("progress") or (lambda msg: None)
    with trace.tracing(debug) as tr:
        if tr is not None:
            tr.log(f"run: {gun!r} provider={getattr(provider, 'name', '?')} options={ {k: v for k, v in kwargs.items() if k in ('board_size', 'max_images', 'deep', 'allow')} }")
            kwargs["progress"] = lambda msg: (tr.log(msg), progress(msg))
        pacing_path = kwargs.pop("pacing_path", None)
        with runctl.running(kwargs.get("progress") or progress, budget):
            if getattr(provider, "name", "") in ("builtin", "searxng"):  # a real search: more than 10 an hour makes the next one wait (the budget does not count the wait)
                runctl.current().budget += pacing.pace(bool(kwargs.get("deep")), kwargs.get("progress") or progress, pacing_path)
            report = _run(gun, provider, **kwargs)
        if tr is not None:
            pipeline_end.write_debug(tr, report)
    return report
