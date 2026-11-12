"""The whole run, stage by stage. Each stage is a plain function from earlier modules."""

from __future__ import annotations

import time
from functools import partial
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

from wrf import (
    launchers,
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
    seedcheck,
    attachments,
    config,
    reference_match,
    listings,
    archive_docs,
    documents,
    source_flags,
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
    runfiles,
    patents,
    pipeline_end,
    pipeline_get,
    pipeline_patents,
    pipeline_pre,
    paths,
    ar_style,
    breadcrumb,
    variants,
    query_yield,
    magazines,
    rank_bonus,
    title_card,
    plan_view,
    regions,
    rivals,
    search_name,
    site_misses,
    stages,
    wear_clip,
)
from wrf import origin as origin_lookup
from wrf import connectivity, name_gate, precheck
from wrf import saved_pages as saved_pages_mod
from wrf.config import SiteList
from wrf.gather import _accepts, _accepts_hints, cap_per_host, gather, host_cap_for, interleave, low_value  # noqa: F401  (re-exported)
from wrf.models import Candidate, ImageRecord
from wrf import regions_base
from wrf.regions_base import query_pattern
from wrf.providers.base import Provider
from wrf.report import RunReport  # noqa: F401  (re-exported: other modules import it from here)
from wrf.sites import candidate_is_mainstream
from wrf.pipeline_end import size_summary  # noqa: F401  (re-exported)
from wrf.gather import cap_per_domain, cap_per_page, page_text as gather_page_text
from wrf.sorter import SECTIONS, right_gun_min_for, sort_records


from wrf.pipeline_pre import BLOCK_STAGE  # noqa: F401  (re-exported)


PLAIN_FAILURE = "Some pictures could not be processed. Please try the search again."


class RunFailed(RuntimeError):
    """A stage failed in a way the run could not work around; the message is a plain sentence for the window."""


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
    learned_path: Path | None = None,  # None: cache/learned_sites.json (not for offline fixtures)
    board_size: int | None = None,  # None/0: no limit; extra images go to <out>/extra/
    expand_pages: bool | None = None,  # None = on, except for the offline fixtures
    deep: bool = False,  # Deeper search: about 3x the searching, slow (long Crawl-delay) sites allowed
    saved_pages: list | None = None,  # files saved from the user's browser (--page); saved_pages/ is read too
    allow: Iterable[str] = (),  # filters switched off (filters.FILTERS): graphic, stock, blurry, small, accessories
    page_fetch=None,  # guard.Fetch for vetting learned domains (None: a polite real fetcher)
    patents_only: bool = False,  # R21 "Patents only": no web search, only the drawings of the gun's tagged patents
    progress: Callable[[str], None] = lambda msg: None,
) -> RunReport:
    sites = sites if sites is not None else config.load_sites()
    breadcrumb.start(None if getattr(provider, "name", "") == "fixtures" else (cache_dir or paths.cache_dir()))  # (0.21.2: pictures that were in flight at two confirmed native crashes are never decoded again)
    trace.current().log(breadcrumb.describe())  # (the poison list is part of every debug log)
    real_scorer = score_fn is None  # the real CLIP scorer (not a test double)
    if real_scorer:
        from wrf import classify  # heavy import: only when really scoring

        score_fn = classify.score
    typed = gun  # what the user typed ("AR-15 oil"): names the folder and the board
    gun = variants.strip_general(gun)  # "CZ 75 (all models)" (the autocomplete's general entry) searches "CZ 75"
    if real_scorer and precheck.is_junk(typed):  # (0.28) numbers only, one character, a keyboard run: nothing is searched
        raise precheck.NotAGun(typed, pipeline_pre.close_names(typed))
    if blocklist.unlawful_text(typed):  # safety rule (D4): solvent traps, DIY / homemade suppressors, ghost guns ...: nothing is searched
        raise precheck.BlockedName(typed)
    parsed = condition.parse(gun)
    asked = parsed.conditions  # wear conditions in the query; empty = a normal run, nothing below changes
    if asked:
        gun = condition.gun_label(parsed)  # "AR-15", or "gun" when only a condition was typed
        if real_scorer:
            score_fn = partial(classify.score, extra=wear_clip.condition_scores)
    out_dir = (output_root or paths.output_dir()) / export.slugify(typed)
    report = RunReport(gun=typed, out_dir=out_dir)
    report.stem = runfiles.new_stem(out_dir, export.slugify(typed))  # R16: <gun>_<date> names the run's files
    report.conditions = asked
    report.real_scorer = real_scorer
    last = [time.monotonic()]

    def lap(stage: str) -> None:  # seconds since the previous lap, kept per stage in the report (summary line "Time: ...")
        now = time.monotonic()
        report.timings[stage] = report.timings.get(stage, 0.0) + now - last[0]
        last[0] = now
        breadcrumb.clear()  # (a stage ended: nothing is being decoded)

    inside = [time.monotonic()]

    def part(name: str) -> None:  # seconds since the previous part, kept inside its stage (summary: "Inside: ...")
        now = time.monotonic()
        report.timing_detail[name] = report.timing_detail.get(name, 0.0) + now - inside[0]
        inside[0] = now

    where, gun, regions_data = pipeline_pre.resolve_origin(gun, typed, asked, provider, real_scorer, progress, report)
    regions_base.set_name_words([typed, gun, *(where.names or [])])  # (0.28) query-learning keys never keep a form of the gun's name
    searched = search_name.for_origin(gun, where)  # R18b: the sites' own search pages get the full name too, not the typed text (the local indexes and saved pages keep the typed one)
    att_board = where.attachment  # the typed name is an attachment (D4): its own sections, only pictures that name it
    att_entries = [att_board] if att_board else (attachments.typical(gun, 3) if gun != "gun" and not asked and "attachments" in allow else [])  # a gun board: its typical attachments
    store_path = learned_path
    if store_path is None and getattr(provider, "name", "") != "fixtures":
        store_path = (cache_dir or paths.cache_dir()) / "learned_sites.json"
    store = learned.load(store_path) if store_path else learned.Store()
    # domains the guard blocked in earlier runs are treated like airsoft shops from now on
    seeds = learned.all_seeds(regions_data)
    if patents_only and gun != "gun":
        return pipeline_patents.only(report, gun=gun, typed=typed, searched=searched, where=where, sites=sites, out_dir=out_dir, cache_dir=cache_dir, download_kwargs=download_kwargs, provider=provider, attachment=bool(att_board),
                                     board_size=board_size, progress=progress, lap=lap, seeds=seeds, store=store, store_path=store_path, page_fetch=page_fetch)
    bl = blocklist.load().with_blocked(d for d, why in store.blocked.items() if not learned.is_seed(d, seeds) and not str(why).startswith("hijacked"))
    bl = bl.with_hijacked(d for d, why in store.blocked.items() if str(why).startswith("hijacked"))  # a hijacked domain is blocked even when it is a seed
    user_off = frozenset(allow or ())  # filters the user switched off
    auto_small = "small" not in user_off and getattr(provider, "name", "") != "fixtures"  # (the offline fixtures keep the plain rules)
    off = user_off | {"small"} if auto_small else user_off  # (0.26.1) every run looks down to 800 px; with the filter on, the small ones are cut again at the end unless few full-size pictures passed
    floor = checks.floor_for(off)  # 1200 px, or 800 px with the small-pictures filter off
    report.filters_off = filters.off_names(user_off)
    report.pdf_link_only = "pdf_link" in off
    if "stock" in off:
        bl = bl.without_stock()
    if att_board:
        bl = bl.for_attachments()
    misses_path = None if getattr(provider, "name", "") == "fixtures" else (cache_dir or paths.cache_dir()) / "site_misses.json"
    misses = site_misses.load(misses_path)  # site queries that only brought other sites' results in earlier runs (left out of this plan)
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
            learned=learned.suggestions(store, sites, seeds), muted=site_misses.muted(misses), with_attachments="attachments" in allow,
        )
    yield_path = None if getattr(provider, "name", "") == "fixtures" else (cache_dir or paths.cache_dir()) / "query_yield.json"
    if not asked:
        queries, report.yield_notes = query_yield.apply(queries, yield_path, deep)  # 0.22 (note J): kinds of query that brought nothing in earlier runs are left out
    report.planned_patterns = Counter(query_pattern(q, queries[0].text) for q in queries) if queries else Counter()
    report.yield_path = yield_path
    queries, seed_pages, bl = pipeline_pre.vet_seeds(searched, where, asked, provider, real_scorer, queries, regions_data, bl, report, cache_dir, page_fetch, sites)
    report.learned_queries = sum(1 for q in queries if q.kind == "learned")
    report.queries = len(queries)
    report.bloc, report.origin_source = where.bloc, where.source
    home = regions.home_region(where, regions_data)
    report.home = (where.country or "", [s["domain"] for s in regions_data.get("regions", {}).get(home or "", {}).get("seeds", [])])  # for the native share (native.py)
    if where.source == "maker":
        report.origin_note = f"from maker {where.manufacturer} ({where.country})"
    report.queries_by_region = regions.summary(queries)
    progress(f"searching ({len(queries)} queries)")
    tr = trace.current()
    for line in site_misses.note(misses, seed_pages):
        tr.log(line)
    tr.log("planned queries:\n" + "\n".join(plan_view.listing(typed, where, gun, searched, queries)))

    gun_keys = attachments.keys(att_board) if att_board else (rivals.naming_keys(parsed.gun if asked else gun) if (gun != "gun" and (not asked or parsed.gun)) else set())
    per_query = pipeline_pre.search(provider, queries, eff, gun_keys, report, misses, misses_path, gun=searched, where=where, cache_dir=cache_dir or paths.cache_dir())
    if hasattr(provider, "health"):
        report.engine_health = provider.health()
        for note in notices.engine_notices(report.engine_health):  # the status line says it as soon as it is known
            progress(note)
    bl, seed_pages = pipeline_pre.finish_vet(report, bl, seed_pages)  # (0.28) the hijack check that ran beside the search
    pipeline_pre.own_pages(per_query, searched, where, provider, bl, report, seed_pages, regions_data, page_fetch, progress)
    pre_pdfs: list = []  # Internet Archive documents already downloaded (add-on AA)
    saved_pdfs = pipeline_pre.saved_and_archived(per_query, gun, where, provider, saved_pages, report)
    if not att_board and gun != "gun" and real_scorer and getattr(provider, "name", "") != "fixtures" and source_flags.enabled("archive_docs"):  # Add-on AA (0.26.1): Internet Archive drawings and manuals
        try:
            found_docs = archive_docs.find(gun, where)
        except Exception:  # a source never stops a run
            found_docs = []
        for d in found_docs:
            documents.VIA[d.url] = archive_docs.TAG
        if found_docs:  # (0.27) read at once, before the long steps: the time limit can no longer cut them off
            pre_pdfs = documents.download_pdfs([d.url for d in found_docs], out_dir, limit=documents.MAX_SAVED_PDFS, **{k: v for k, v in (download_kwargs or {}).items() if k in ("delay", "transport")})
            documents.VIA.update({u: archive_docs.TAG for u, _ in pre_pdfs})
        report.archive_docs = [(d.title, d.url, d.rights) for d in found_docs]
    report.found = sum(len(lst) for lst in per_query) + report.site_other + report.site_unnamed
    for lst in per_query:
        tr.found(lst)
    lap("search")
    if runctl.current().offline and not runctl.current().net_seen:
        raise connectivity.NoInternet()  # (0.28) nothing was ever answered: this is no search result, there is no connection

    # Hard text/domain filters, before anything is downloaded: stock photo sites and
    # watermark markers; airsoft/replica/toy/prop words in title, URLs or domain.
    per_query = pipeline_pre.hard_filters(per_query, gun, bl, report)
    per_query = pipeline_pre.ambiguity_gate(per_query, gun, where, report)  # (0.28.8) a name that is also used for something else needs a weapon word, a maker or the local name
    per_query = source_gate(per_query, gun, gun_keys, att_board, real_scorer, tr, report)  # (0.28.6) Commons results and repost pages are judged like engine results
    gate = name_gate.for_gun(parsed.gun if asked else gun, where, report.name_known, gun_keys) if real_scorer else None  # (0.28) unknown / ordinary-word / short-numbered names: the title must hold the name
    per_query, report.name_gated = name_gate.apply(per_query, gate, on_drop=lambda c, mode: tr.drop([c], "name_rival", f"title / address does not hold the name ({mode} name rule)"))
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
    everything = [c for lst in filtered for c in lst]
    candidates = interleave(filtered, max_images)
    candidates, report.host_capped = cap_per_host(candidates, host_cap_for(board_size), only=lambda c: low_value(c, sites))
    kept_urls = {c.image_url for c in candidates}
    tr.drop([c for c in everything if c.image_url not in kept_urls], "cut", "not downloaded: over the search limit or the per-site cap (a site's pictures are capped so one site cannot decide the run)")  # (0.21.2: no row ends as "not reached")
    report.candidates = len(candidates)

    images_dir, candidates, kept, yandex, expand_pages = pipeline_get.download_and_check(
        candidates, filtered, thumbnails, provider, off, floor, bl, eff, report, progress, lap, cache_dir=cache_dir, download_kwargs=download_kwargs,
        expand_pages=expand_pages, upgrade_originals=upgrade_originals, board_size=board_size, deep=deep)
    ctx = variants.resolve(gun)  # (0.28.7) before the try: the finish step needs it even when a stage failed
    unique, scored, board, tube = list(kept), [], {name: [] for name in SECTIONS}, False  # (what a failed stage leaves us to build a board from)
    try:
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
        ar_style.score(scored, gun)  # R10: modern / vintage AR-15 look (AR-15 searches only)
        launcher = launchers.find(gun, list(getattr(where, "names", None) or []))  # (0.24.1, note W.4) a launcher's "magazines" are its rockets, grenades and rounds
        magazines.set_kind(gun, where)  # (0.28.5) box magazine / revolver cylinders and speedloaders / none (break-action)
        magazines.score(scored, launcher=launcher is not None)  # R39: a magazine is the subject
        title_card.score(scored)  # R7b: big coloured titles on YouTube thumbnails (ranked lower, never removed)
        tr.scores(scored)
        part("clip: picture scores")

        own_type = rivals.gun_type(parsed.gun if asked else gun) if (gun != "gun" and not att_board and (not asked or parsed.gun)) else None
        scored = stages.image_filters(scored, report, off, own_type, gun, gun_keys, att_board.get("type") if att_board else None)
        part("clip: filters")
        scored = stages.consensus(scored, report, gun, gun_keys)
        _, over_page = cap_per_page(scored)  # R7: about 8 pictures of one page; the rest is ranked last, not removed
        report.page_capped += len(over_page) + len(cap_per_domain(scored, board_size))  # (and the surplus of a site: R7b)
        part("clip: consensus")
        lap("clip")
        if "patents" in off and gun != "gun":  # E3: drawing sheets of the maker's patents (their own section; no photo scores); (0.28) attachments too, and the patent pages the engines name
            scored = scored + patents.drawing_records(gun, getattr(where, "manufacturer", "") or "", images_dir, report, download_kwargs, progress, (searched, *where.names),
                                                      provider=provider, fetch=page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None), attachment=bool(att_board), live_name=searched)
            lap("patents")

        progress("sorting")
        fetch_pages = page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None if deep else config.LONG_CRAWL_DELAY)
        if expand_pages:  # priority photographers' Commons files: read the credit on the file page
            report.priority_credits = credits.mark(scored, fetch_pages)
        reject_added = lambda r: bool(rivals.names_other_gun(rivals.candidate_text(r.candidate), gun) or rivals.names_other_gun(rivals.file_text(r.candidate), gun, glued=True)  # noqa: E731 (0.26, A6)
                                       or blocklist.check(r.candidate, bl)
                                       or (gun_keys and (listings.unspecific_page(r.candidate, gun_keys) or (any(h in (r.candidate.domain or "") for h in listings._GENERIC_PAGE_HOSTS) and not rivals.names_ours(rivals.candidate_text(r.candidate), gun_keys)))))
        named_only = rivals.evidence_filter(scored, gun, report) if (gun != "gun" and real_scorer and not att_board) else None  # a gun the web has few NAMED pictures of: only named pictures
        evidence = reference_match.extend(named_only, scored, report, reject=reject_added) if named_only else None  # ... and the pictures that look like them
        bonus = None
        ctx = variants.resolve(gun)
        if ctx is not None and ctx.variant:  # a version of a family was typed (CZ 75 Compact, 0.24): pictures naming exactly that version rank above ones that name only the family
            bonus = None  # (0.28.7) no rank bonus: the board is filled in tiers (select_board_tiered)
        elif where.variant:  # a variant was typed (SR-3M): pictures naming exactly that variant rank above ones that name only the base gun
            vkeys = {origin_lookup.normalise(gun)} | {origin_lookup.normalise(t) for t in where.labels.values()}
            bonus = lambda r: config.VARIANT_BONUS if rivals.names_ours(rivals.candidate_text(r.candidate), vkeys) else 0.0  # noqa: E731
        named = (lambda r: rivals.names_ours(gather_page_text(r.candidate), gun_keys)) if gun_keys and not att_board else None  # R7: Accessories and Wear pictures need the gun's name in the page's own title
        passing = sum(1 for r in scored if r.scores.right_gun >= config.RIGHT_GUN_MIN)
        sorter_min = right_gun_min_for(min(board_size, passing) if board_size else max(1, passing))  # R7: stricter as MORE pictures pass the base check (0.21.2: by the pictures there are, not by the board size asked: a gun with 60 of them keeps the base 0.30 even at Max)
        report.right_gun_min = sorter_min
        style = ar_style.want(gun)
        tube = rivals.is_tube_weapon(gun)
        bonus = rank_bonus.make(bonus, style, typed)  # R10 / R7b: what ranks a picture DOWN (other AR-15 style, page and site surplus, big thumbnail titles, movie props)
        ammo = launchers.ammo_keys(gun, list(getattr(where, "names", None) or []))
        ammo_named = (lambda r: launchers.ammo_named(gun, list(getattr(where, "names", None) or []), gather_page_text(r.candidate))) if ammo else None  # the launcher's ammunition names count for the Magazines section only
        board = _sort(scored, sites, asked=asked, left_hand=orientation.asked_left_hand(typed), name_evidence=evidence, name_bonus=bonus, attachments_board=bool(att_board), named=named, right_gun_min=sorter_min, tube=tube, ammo_named=ammo_named, ammo_strict=bool(ammo))
        stop = runctl.current().stop_requested
        ctl = runctl.current()
        docs_only = ctl.phase_over("expand")  # (0.27) late: no more page reading, only the documents already downloaded
        if pre_pdfs and stop() and ctl.grace(archive_docs.GRACE):  # the documents are always read, even when the time limit came first (then only they)
            docs_only = True
        if docs_only:
            pre_pdfs = pre_pdfs[:archive_docs.GRACE_DOCS]
        if (expand_pages or pre_pdfs) and not stop() and (pre_pdfs or not docs_only):
            scored = stages.expand_pass(
                scored, board, gun=gun, sites=sites, bl=bl, off=off, report=report, images_dir=images_dir,
                score_fn=score_fn, fetch=fetch_pages,
                keys=gun_keys, att_type=att_board.get("type") if att_board else None,
                effort=eff, yandex=yandex, extra_pdfs=saved_pdfs, pre_pdfs=pre_pdfs, docs_only=docs_only, known_urls={c.image_url for c in candidates} | {c.image_url for c in thumbnails}, out_dir=out_dir, download_kwargs=download_kwargs, progress=progress,
            )
            if gun_keys and not att_board:  # (0.28) a page about SEVERAL guns ("Soviet pistols: Tokarev, Makarov, Stechkin") or another product page (a 1911 on a CZ 75 Compact board): its pictures must name OUR gun
                def _leak(r) -> bool:
                    text = rivals.candidate_text(r.candidate) + " " + (getattr(r.candidate, "alt", "") or "")
                    return not rivals.names_ours(text, gun_keys) and bool((ctx is not None and ctx.variant) or rivals.names_other_gun(text, gun) or rivals.listed_rival(text, gun, both=True))
                scored = [r for r in scored if r.candidate.source != "expand" or not _leak(r)]
            scored = stages.consensus(scored, report, gun, gun_keys)
            evidence = reference_match.extend(named_only, scored, report, reject=reject_added) if named_only else None
            report.page_capped = len(cap_per_page(scored)[1]) + len(cap_per_domain(scored, board_size))  # (the expanded pages' pictures too; counted again over all)
            ar_style.score(scored, gun)  # (the pictures of the expanded pages too)
            board = _sort(scored, sites, asked=asked, left_hand=orientation.asked_left_hand(typed), name_evidence=evidence, name_bonus=bonus, attachments_board=bool(att_board), named=named, right_gun_min=sorter_min, tube=tube, ammo_named=ammo_named, ammo_strict=bool(ammo))
        lap("expansion")
    except (precheck.NotAGun, precheck.NoPatents, connectivity.NoInternet):
        raise
    except Exception:  # 0.21.2: a stage failed: the board is built from what was done so far (the traceback is in the debug log)
        import traceback

        trace.current().log("a stage failed, the board is built from what exists: " + traceback.format_exc())
        report.partial = True
        progress("some pictures could not be processed: building the board from the rest")
        salvage = scored or unique
        try:
            board = sort_records(salvage, sites, asked=asked, left_hand=orientation.asked_left_hand(typed), attachments_board=bool(att_board), right_gun_min=0.0, tube=tube) if salvage else board
        except Exception:
            board, scored = {}, salvage
        scored = scored or salvage
        lap("expansion")
    if auto_small:
        board = pipeline_end.trim_small(board, report)
    return pipeline_end.finish(
        report, board, scored, gun=gun, asked=asked, board_size=board_size, out_dir=out_dir, images_dir=images_dir, sites=sites,
        seeds=seeds, store=store, store_path=store_path, page_fetch=page_fetch, progress=progress, lap=lap,
        att_board=bool(att_board), left_hand=orientation.asked_left_hand(typed), read_sides=real_scorer, variant_keys=set(ctx.own_keys) if (ctx is not None and ctx.variant) else None,
    )


def _sort(*args, **kwargs):
    """sort_records, and (0.28.7) for a revolver: fewer than MIN_REVOLVER_PICTURES pictures of cylinders, speedloaders, moon clips or loading gates means NO Magazines section: the board is sorted
    again without it and those pictures go to their normal sections."""
    board = sort_records(*args, **kwargs)
    if magazines.KIND == "revolver" and 0 < len(board.get("magazines", [])) < magazines.MIN_REVOLVER_PICTURES:
        magazines.SUPPRESS = True
        try:
            board = sort_records(*args, **kwargs)
        finally:
            magazines.SUPPRESS = False
    return board


def source_gate(per_query, gun, gun_keys, att_board, real_scorer, tr, report):
    """(0.28.6) Pictures from the Commons API must name our gun in their title / file name (a "CZ Standard division handgun" names no 75); a repost page (mavink, wiki2) that names ANOTHER model
    needs the picture's own address to name ours. Everything else is as before."""
    if not (gun_keys and real_scorer) or att_board or gun == "gun":
        return per_query
    out = []
    for lst in per_query:
        kept = []
        for c in lst:
            text = rivals.candidate_text(c) + " " + (getattr(c, "alt", "") or "")
            why = None
            if c.source == "commons-api" and not rivals.names_ours(text, gun_keys):
                why = "a Commons picture whose title and file name do not name the gun"
            elif rivals.is_aggregator(c) and rivals.names_other_gun(f"{c.title or ''} {c.page_url or ''}", gun) and not rivals.names_ours(text, gun_keys):
                why = "a repost page that names another model, and the picture's own address does not name ours"
            if why is None:
                kept.append(c)
            else:
                report.other_gun += 1
                tr.drop([c], "name_rival", why)
        out.append(kept)
    return out


def run(gun: str, provider: Provider, *, debug: bool = False, **kwargs) -> RunReport:
    """One search run (see _run for the options). Wrapped in a RunControl: Stop, the time budget and the status line's waits.
    `debug`: also write debug.csv and debug_log.txt (trace.py) next to the board."""
    budget = runctl.budget_for(bool(kwargs.get("deep")))
    progress = kwargs.get("progress") or (lambda msg: None)
    with trace.tracing(debug) as tr:
        if tr is not None:
            tr.log(f"run: {gun!r} provider={getattr(provider, 'name', '?')} options={ {k: v for k, v in kwargs.items() if k in ('board_size', 'max_images', 'deep', 'allow')} }")
            kwargs["progress"] = lambda msg: (tr.log(msg), progress(msg))
        pacing_path = kwargs.pop("pacing_path", None)
        with runctl.running(kwargs.get("progress") or progress, budget):
            if getattr(provider, "name", "") in ("builtin", "searxng") and not kwargs.get("patents_only"):  # a real search: more than 10 an hour makes the next one wait (the budget does not count the wait)
                runctl.current().budget += pacing.pace(bool(kwargs.get("deep")), kwargs.get("progress") or progress, pacing_path)
                connectivity.check_start()  # (0.28) Windows says offline and no name resolves: the run does not start, "No internet connection"
            try:
                report = _run(gun, provider, **kwargs)
                breadcrumb.finish()
            except (precheck.NotAGun, precheck.NoPatents, connectivity.NoInternet, KeyboardInterrupt):
                breadcrumb.finish()
                raise
            except Exception as exc:  # the whole-run safety net: the traceback goes to the debug log, the window gets one plain sentence (never a library error)
                import traceback

                trace.current().log("run failed: " + traceback.format_exc())
                breadcrumb.finish()  # (an exception is not a native crash)
                raise RunFailed(PLAIN_FAILURE) from exc
        if tr is not None:
            pipeline_end.write_debug(tr, report)
    return report
