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
from wrf import connectivity, name_gate, picture_checks, precheck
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


class RunState:
    """Everything one run carries from stage to stage (cleanup step B6). A stage reads what earlier stages left here and writes what it found.
    The options of `_run` are here under their own names; the rest is named where a stage first sets it."""

    def __init__(self, **options) -> None:
        self.__dict__.update(options)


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
    """One run, stage by stage. The stages, in order: the name (_stage_name), the plan (_stage_plan), the search (_stage_search), the text checks and the pick of
    what to download (_stage_pick), download and file checks (pipeline_get), then inside the "a stage failed: build the board from the rest" net: duplicates
    (_stage_dedupe), scores (_stage_score), picture filters (_stage_filters), the first sort (_stage_sort), page expansion (_stage_expand); and the end (_stage_finish)."""
    s = RunState(gun=gun, provider=provider, sites=sites, max_images=max_images, cache_dir=cache_dir, output_root=output_root, score_fn=score_fn, download_kwargs=download_kwargs,
                 upgrade_originals=upgrade_originals, learned_path=learned_path, board_size=board_size, expand_pages=expand_pages, deep=deep, saved_pages=saved_pages, allow=allow,
                 page_fetch=page_fetch, patents_only=patents_only, progress=progress)
    _stage_name(s)
    done = _stage_plan(s)
    if done is not None:  # "Patents only": no web search
        return done
    _stage_search(s)
    _stage_pick(s)
    s.images_dir, s.candidates, s.kept, s.yandex, s.expand_pages = pipeline_get.download_and_check(
        s.candidates, s.filtered, s.thumbnails, s.provider, s.off, s.floor, s.bl, s.eff, s.report, s.progress, s.lap, cache_dir=s.cache_dir, download_kwargs=s.download_kwargs,
        expand_pages=s.expand_pages, upgrade_originals=s.upgrade_originals, board_size=s.board_size, deep=s.deep,
        named=(lambda c: rivals.names_ours(rivals.candidate_text(c), s.gun_keys)) if getattr(s, "gun_keys", None) else None)
    s.ctx = variants.resolve(s.gun)  # (0.28.7) before the try: the finish step needs it even when a stage failed
    # (what a failed stage leaves us to build a board from)
    s.unique, s.scored, s.board, s.tube = list(s.kept), [], {name: [] for name in SECTIONS}, False
    try:
        _stage_dedupe(s)
        _stage_score(s)
        _stage_filters(s)
        _stage_sort(s)
        _stage_expand(s)
        s.lap("expansion")
    except (precheck.NotAGun, precheck.NoPatents, connectivity.NoInternet):
        raise
    except Exception:  # 0.21.2: a stage failed: the board is built from what was done so far (the traceback is in the debug log)
        import traceback

        trace.current().log("a stage failed, the board is built from what exists: " + traceback.format_exc())
        s.report.partial = True
        s.progress("some pictures could not be processed: building the board from the rest")
        salvage = s.scored or s.unique
        try:
            s.board = sort_records(salvage, s.sites, asked=s.asked, left_hand=orientation.asked_left_hand(s.typed), attachments_board=bool(s.att_board), right_gun_min=0.0, tube=s.tube) if salvage else s.board
        except Exception:
            s.board, s.scored = {}, salvage
        s.scored = s.scored or salvage
        s.lap("expansion")
    return _stage_finish(s)


def _stage_name(s: RunState) -> None:
    """The typed name: refused names, wear conditions, the output folder, the report and its clocks."""
    s.sites = s.sites if s.sites is not None else config.load_sites()
    # (0.21.2: pictures that were in flight at two confirmed native crashes are never decoded again)
    breadcrumb.start(None if getattr(s.provider, "name", "") == "fixtures" else (s.cache_dir or paths.cache_dir()))
    trace.current().log(breadcrumb.describe())  # (the poison list is part of every debug log)
    s.real_scorer = s.score_fn is None  # the real CLIP scorer (not a test double)
    if s.real_scorer:
        from wrf import classify  # heavy import: only when really scoring

        s.score_fn = classify.score
    s.typed = s.gun  # what the user typed ("AR-15 oil"): names the folder and the board
    s.gun = variants.strip_general(s.gun)  # "CZ 75 (all models)" (the autocomplete's general entry) searches "CZ 75"
    if s.real_scorer and precheck.is_junk(s.typed):  # (0.28) numbers only, one character, a keyboard run: nothing is searched
        raise precheck.NotAGun(s.typed, pipeline_pre.close_names(s.typed))
    if blocklist.unlawful_text(s.typed):  # safety rule (D4): solvent traps, DIY / homemade suppressors, ghost guns ...: nothing is searched
        raise precheck.BlockedName(s.typed)
    s.parsed = condition.parse(s.gun)
    s.asked = s.parsed.conditions  # wear conditions in the query; empty = a normal run, nothing below changes
    if s.asked:
        s.gun = condition.gun_label(s.parsed)  # "AR-15", or "gun" when only a condition was typed
        if s.real_scorer:
            s.score_fn = partial(classify.score, extra=wear_clip.condition_scores)
    s.out_dir = (s.output_root or paths.output_dir()) / export.slugify(s.typed)
    report = s.report = RunReport(gun=s.typed, out_dir=s.out_dir)
    report.stem = runfiles.new_stem(s.out_dir, export.slugify(s.typed))  # R16: <gun>_<date> names the run's files
    report.conditions = s.asked
    report.real_scorer = s.real_scorer
    last = [time.monotonic()]

    def lap(stage: str) -> None:  # seconds since the previous lap, kept per stage in the report (summary line "Time: ...")
        now = time.monotonic()
        report.timings[stage] = report.timings.get(stage, 0.0) + now - last[0]
        last[0] = now
        breadcrumb.clear()  # (a stage ended: nothing is being decoded)

    s.inside = [time.monotonic()]

    def part(name: str) -> None:  # seconds since the previous part, kept inside its stage (summary: "Inside: ...")
        now = time.monotonic()
        report.timing_detail[name] = report.timing_detail.get(name, 0.0) + now - s.inside[0]
        s.inside[0] = now

    s.lap, s.part = lap, part


def _stage_plan(s: RunState):
    """Where the gun is from, the learned sites, the filters that are off, and the planned queries. Returns the finished report of a "Patents only" run, else None."""
    report = s.report
    if s.patents_only and s.gun != "gun":
        # (0.28.8) "Patents only" and none in the app's list: said at once, before any search (also the unknown-name check)
        pipeline_patents.require_listed(s.gun, s.typed)
    s.where, s.gun, s.regions_data = pipeline_pre.resolve_origin(s.gun, s.typed, s.asked, s.provider, s.real_scorer, s.progress, report)
    where = s.where
    regions_base.set_name_words([s.typed, s.gun, *(where.names or [])])  # (0.28) query-learning keys never keep a form of the gun's name
    # R18b: the sites' own search pages get the full name too, not the typed text (the local indexes and saved pages keep the typed one)
    s.searched = search_name.for_origin(s.gun, where)
    s.att_board = where.attachment  # the typed name is an attachment (D4): its own sections, only pictures that name it
    # a gun board: its typical attachments
    s.att_entries = [s.att_board] if s.att_board else (attachments.typical(s.gun, 3) if s.gun != "gun" and not s.asked and "attachments" in s.allow else [])
    s.store_path = s.learned_path
    if s.store_path is None and getattr(s.provider, "name", "") != "fixtures":
        s.store_path = (s.cache_dir or paths.cache_dir()) / "learned_sites.json"
    s.store = learned.load(s.store_path) if s.store_path else learned.Store()
    # domains the guard blocked in earlier runs are treated like airsoft shops from now on
    s.seeds = learned.all_seeds(s.regions_data)
    if s.patents_only and s.gun != "gun":
        return pipeline_patents.only(report, gun=s.gun, typed=s.typed, searched=s.searched, where=where, sites=s.sites, out_dir=s.out_dir, cache_dir=s.cache_dir, download_kwargs=s.download_kwargs,
                                     board_size=s.board_size, progress=s.progress, lap=s.lap, seeds=s.seeds, store=s.store, store_path=s.store_path, page_fetch=s.page_fetch)
    bl = blocklist.load().with_blocked(d for d, why in s.store.blocked.items() if not learned.is_seed(d, s.seeds) and not str(why).startswith("hijacked"))
    # a hijacked domain is blocked even when it is a seed
    bl = bl.with_hijacked(d for d, why in s.store.blocked.items() if str(why).startswith("hijacked"))
    user_off = frozenset(s.allow or ())  # filters the user switched off
    s.auto_small = "small" not in user_off and getattr(s.provider, "name", "") != "fixtures"  # (the offline fixtures keep the plain rules)
    # (0.26.1) every run looks down to 800 px; with the filter on, the small ones are cut again at the end unless few full-size pictures
    # passed
    s.off = user_off | {"small"} if s.auto_small else user_off
    s.floor = checks.floor_for(s.off)  # 1200 px, or 800 px with the small-pictures filter off
    report.filters_off = filters.off_names(user_off)
    report.pdf_link_only = "pdf_link" in s.off
    if "stock" in s.off:
        bl = bl.without_stock()
    if s.att_board:
        bl = bl.for_attachments()
    s.misses_path = None if getattr(s.provider, "name", "") == "fixtures" else (s.cache_dir or paths.cache_dir()) / "site_misses.json"
    # site queries that only brought other sites' results in earlier runs (left out of this plan)
    s.misses = site_misses.load(s.misses_path)
    s.eff = effort.for_count(s.board_size, s.deep)
    report.deep = s.deep
    report.board_size = s.board_size or None
    if s.deep:  # also download from sites that ask for a long Crawl-delay
        s.download_kwargs = {**(s.download_kwargs or {}), "skip_over": None}  # more pictures asked = more searching (never lower filters)
    if s.asked:
        queries = condition.plan(s.parsed.gun, where, s.sites, s.eff.queries, s.regions_data, s.asked)
    else:
        queries = regions.plan(
            s.gun, where, s.sites, s.eff.queries, s.regions_data,
            learned=learned.suggestions(s.store, s.sites, s.seeds), muted=site_misses.muted(s.misses), with_attachments="attachments" in s.allow,
            searxng=bool(getattr(s.provider, "has_searxng", False)),
        )
    yield_path = None if getattr(s.provider, "name", "") == "fixtures" else (s.cache_dir or paths.cache_dir()) / "query_yield.json"
    if not s.asked:
        # 0.22 (note J): kinds of query that brought nothing in earlier runs are left out
        queries, report.yield_notes = query_yield.apply(queries, yield_path, s.deep)
    report.planned_patterns = Counter(query_pattern(q, queries[0].text) for q in queries) if queries else Counter()
    report.yield_path = yield_path
    queries, s.seed_pages, bl = pipeline_pre.vet_seeds(s.searched, where, s.asked, s.provider, s.real_scorer, queries, s.regions_data, bl, report, s.cache_dir, s.page_fetch, s.sites)
    report.learned_queries = sum(1 for q in queries if q.kind == "learned")
    report.queries = len(queries)
    report.bloc, report.origin_source = where.bloc, where.source
    home = regions.home_region(where, s.regions_data)
    # for the native share (native.py)
    report.home = (where.country or "", [x["domain"] for x in s.regions_data.get("regions", {}).get(home or "", {}).get("seeds", [])])
    if where.source == "maker":
        report.origin_note = f"from maker {where.manufacturer} ({where.country})"
    report.queries_by_region = regions.summary(queries)
    s.queries, s.bl = queries, bl
    return None


def _stage_search(s: RunState) -> None:
    """Runs the queries, then adds what joins the results: the sites' own pages, the keyless APIs, the site indexes, saved pages, the archive galleries; and the Internet Archive documents."""
    report, where, gun = s.report, s.where, s.gun
    s.progress(f"searching ({len(s.queries)} queries)")
    tr = s.tr = trace.current()
    for line in site_misses.note(s.misses, s.seed_pages):
        tr.log(line)
    tr.log("planned queries:\n" + "\n".join(plan_view.listing(s.typed, where, gun, s.searched, s.queries)))

    s.gun_keys = attachments.keys(s.att_board) if s.att_board else (rivals.naming_keys(s.parsed.gun if s.asked else gun) if (gun != "gun" and (not s.asked or s.parsed.gun)) else set())
    per_query = pipeline_pre.search(s.provider, s.queries, s.eff, s.gun_keys, report, s.misses, s.misses_path, gun=s.searched, where=where, cache_dir=s.cache_dir or paths.cache_dir())
    if hasattr(s.provider, "health"):
        report.engine_health = s.provider.health()
        for note in notices.engine_notices(report.engine_health):  # the status line says it as soon as it is known
            s.progress(note)
    s.bl, s.seed_pages = pipeline_pre.finish_vet(report, s.bl, s.seed_pages)  # (0.28) the hijack check that ran beside the search
    pipeline_pre.own_pages(per_query, s.searched, where, s.provider, s.bl, report, s.seed_pages, s.regions_data, s.page_fetch, s.progress)
    s.pre_pdfs = []  # Internet Archive documents already downloaded (add-on AA)
    s.saved_pdfs = pipeline_pre.saved_and_archived(per_query, gun, where, s.provider, s.saved_pages, report)
    # Add-on AA (0.26.1): Internet Archive drawings and manuals
    if not s.att_board and gun != "gun" and s.real_scorer and getattr(s.provider, "name", "") != "fixtures" and source_flags.enabled("archive_docs"):
        try:
            found_docs = archive_docs.find(gun, where)
        except Exception:  # a source never stops a run
            found_docs = []
        for d in found_docs:
            documents.VIA[d.url] = archive_docs.TAG
        if found_docs:  # (0.27) read at once, before the long steps: the time limit can no longer cut them off
            s.pre_pdfs = documents.download_pdfs([d.url for d in found_docs], s.out_dir, limit=documents.MAX_SAVED_PDFS, **{k: v for k, v in (s.download_kwargs or {}).items() if k in ("delay", "transport")})
            documents.VIA.update({u: archive_docs.TAG for u, _ in s.pre_pdfs})
        report.archive_docs = [(d.title, d.url, d.rights) for d in found_docs]
    report.found = sum(len(lst) for lst in per_query) + report.site_other + report.site_unnamed
    for lst in per_query:
        tr.found(lst)
    s.lap("search")
    if runctl.current().offline and not runctl.current().net_seen:
        raise connectivity.NoInternet()  # (0.28) nothing was ever answered: this is no search result, there is no connection
    s.per_query = per_query


def _stage_pick(s: RunState) -> None:
    """The text checks of the main search (picture_checks.py), the reported-size split, and the pick of what is downloaded (an even share per query, the per-site cap)."""
    report, gun, tr = s.report, s.gun, s.tr
    # Hard text/domain filters, before anything is downloaded: stock photo sites and
    # watermark markers; airsoft/replica/toy/prop words in title, URLs or domain.
    # (0.28) unknown / ordinary-word / short-numbered names: the title must hold the name
    gate = name_gate.for_gun(s.parsed.gun if s.asked else gun, s.where, report.name_known, s.gun_keys) if s.real_scorer else None
    # what the name checks need to know about the run: the main search here, page expansion later (stages.expand_pass)
    s.check_values = dict(gun_keys=s.gun_keys, where=s.where, att_board=s.att_board, real_scorer=s.real_scorer, gate=gate)
    checks_ctx = picture_checks.context_for("search", gun=gun, bl=s.bl, report=report, **s.check_values)
    # every check of the main search, in the order of picture_checks.SOURCES["search"]
    per_query = picture_checks.run_lists("search", s.per_query, checks_ctx)
    filtered = []
    thumbnails: list[Candidate] = []  # reported too small: the page may have the original
    for lst in per_query:
        kept_q, small_q = checks.split_reported_size(lst, s.floor)
        tr.drop(small_q, "size_reported", "reported too small (the page's original is tried)")
        filtered.append(kept_q)
        thumbnails += small_q
    report.skipped_small = len(thumbnails)
    # cap after the prefilter, split evenly across queries, so --max counts images worth
    # downloading and the plain query cannot crowd out the site-restricted ones
    everything = [c for lst in filtered for c in lst]
    candidates = interleave(filtered, s.max_images)
    candidates, report.host_capped = cap_per_host(candidates, host_cap_for(s.board_size), only=lambda c: low_value(c, s.sites))
    kept_urls = {c.image_url for c in candidates}
    # (0.21.2: no row ends as "not reached")
    tr.drop([c for c in everything if c.image_url not in kept_urls], "cut", "not downloaded: over the search limit or the per-site cap (a site's pictures are capped so one site cannot decide the run)")
    report.candidates = len(candidates)
    s.per_query, s.filtered, s.thumbnails, s.candidates = per_query, filtered, thumbnails, candidates


def _stage_dedupe(s: RunState) -> None:
    s.progress("removing duplicates")
    # a mainstream copy (Pinterest ...) always loses against the same picture from another site
    s.unique, dup_map = dedupe.collapse(
        s.kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, s.sites),
        is_open=lambda r: museums.is_open(r.candidate),
    )
    s.report.duplicates = len(dup_map)
    by_url = {r.candidate.image_url: r for r in s.kept}
    s.tr.drop_each([(by_url[u], f"duplicate of {w}") for u, w in dup_map.items() if u in by_url], "dedupe")
    s.lap("dedupe")


def _stage_score(s: RunState) -> None:
    """CLIP scores of every picture, and the scores other modules add (attachments, taken-apart words, AR-15 style, magazines, thumbnail titles)."""
    gun, where = s.gun, s.where
    s.progress(f"classifying {len(s.unique)} images")
    s.inside[0] = time.monotonic()
    s.scored = s.score_fn(s.unique, gun)
    scored = s.scored
    if s.att_entries:
        attach_clip.score(scored, gun)
        s.report.attach_tagged = attachments.tag(scored, s.att_entries)
    disassembled.apply_text(scored)
    ar_style.score(scored, gun)  # R10: modern / vintage AR-15 look (AR-15 searches only)
    # (0.24.1, note W.4) a launcher's "magazines" are its rockets, grenades and rounds
    launcher = launchers.find(gun, list(getattr(where, "names", None) or []))
    magazines.set_kind(gun, where)  # (0.28.5) box magazine / revolver cylinders and speedloaders / none (break-action)
    magazines.score(scored, launcher=launcher is not None)  # R39: a magazine is the subject
    title_card.score(scored)  # R7b: big coloured titles on YouTube thumbnails (ranked lower, never removed)
    s.tr.scores(scored)
    s.part("clip: picture scores")


def _stage_filters(s: RunState) -> None:
    """The picture filters (stages.image_filters), the wrong-gun check of expansion pictures (stages.consensus), the per-page and per-site surplus marks, and the patent drawings."""
    gun, report, att_board = s.gun, s.report, s.att_board
    own_type = rivals.gun_type(s.parsed.gun if s.asked else gun) if (gun != "gun" and not att_board and (not s.asked or s.parsed.gun)) else None
    s.scored = stages.image_filters(s.scored, report, s.off, own_type, gun, s.gun_keys, att_board.get("type") if att_board else None)
    s.part("clip: filters")
    s.scored = stages.consensus(s.scored, report, gun, s.gun_keys)
    _, over_page = cap_per_page(s.scored)  # R7: about 8 pictures of one page; the rest is ranked last, not removed
    report.page_capped += len(over_page) + len(cap_per_domain(s.scored, s.board_size))  # (and the surplus of a site: R7b)
    s.part("clip: consensus")
    s.lap("clip")
    # E3: drawing sheets of the maker's patents (their own section; no photo scores); (0.28) attachments too
    if "patents" in s.off and gun != "gun":
        s.scored = s.scored + patents.drawing_records(gun, getattr(s.where, "manufacturer", "") or "", s.images_dir, report, s.download_kwargs, s.progress, (s.searched, *s.where.names))
        s.lap("patents")


def _sorted_board(s: RunState):
    """The board of s.scored with the run's sorting choices (also used again after page expansion)."""
    return _sort(s.scored, s.sites, asked=s.asked, left_hand=orientation.asked_left_hand(s.typed), name_evidence=s.evidence, name_bonus=s.bonus, attachments_board=bool(s.att_board), named=s.named,
                 right_gun_min=s.sorter_min, tube=s.tube, ammo_named=s.ammo_named, ammo_strict=bool(s.ammo))


def _stage_sort(s: RunState) -> None:
    """The first sort: credits, the named-pictures-only rule for rare guns and its reference match, the rank bonus, the strictness of the right-gun score."""
    gun, report, where, att_board, gun_keys = s.gun, s.report, s.where, s.att_board, s.gun_keys
    s.progress("sorting")
    s.fetch_pages = s.page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES, skip_over=None if s.deep else config.LONG_CRAWL_DELAY)
    if s.expand_pages:  # priority photographers' Commons files: read the credit on the file page
        report.priority_credits = credits.mark(s.scored, s.fetch_pages)
    # (0.26, A6) the text checks of a picture that only LOOKS like the named ones
    s.reject_added = picture_checks.reference_reject(gun, s.bl, gun_keys)
    # a gun the web has few NAMED pictures of: only named pictures
    s.named_only = rivals.evidence_filter(s.scored, gun, report) if (gun != "gun" and s.real_scorer and not att_board) else None
    # ... and the pictures that look like them
    s.evidence = reference_match.extend(s.named_only, s.scored, report, reject=s.reject_added) if s.named_only else None
    # (0.28.7) a version of a family (CZ 75 Compact, 0.24) gets no rank bonus: the board is filled in tiers (select_board_tiered)
    bonus = None
    s.ctx = variants.resolve(gun)
    # another kind of variant was typed (SR-3M): pictures naming exactly that variant rank above ones that name only the base gun
    if not (s.ctx is not None and s.ctx.variant) and where.variant:
        vkeys = {origin_lookup.normalise(gun)} | {origin_lookup.normalise(t) for t in where.labels.values()}
        bonus = lambda r: config.VARIANT_BONUS if rivals.names_ours(rivals.candidate_text(r.candidate), vkeys) else 0.0  # noqa: E731
    # R7: Accessories and Wear pictures need the gun's name in the page's own title
    s.named = (lambda r: rivals.names_ours(gather_page_text(r.candidate), gun_keys)) if gun_keys and not att_board else None
    passing = sum(1 for r in s.scored if r.scores.right_gun >= config.RIGHT_GUN_MIN)
    # R7: stricter as MORE pictures pass the base check (0.21.2: by the pictures there are, not by the board size asked: a gun with 60 of
    # them keeps the base 0.30 even at Max)
    s.sorter_min = right_gun_min_for(min(s.board_size, passing) if s.board_size else max(1, passing))
    report.right_gun_min = s.sorter_min
    style = ar_style.want(gun)
    s.tube = rivals.is_tube_weapon(gun)
    # R10 / R7b: what ranks a picture DOWN (other AR-15 style, page and site surplus, big thumbnail titles, movie props)
    s.bonus = rank_bonus.make(bonus, style, s.typed)
    s.ammo = launchers.ammo_keys(gun, list(getattr(where, "names", None) or []))
    # the launcher's ammunition names count for the Magazines section only
    s.ammo_named = (lambda r: launchers.ammo_named(gun, list(getattr(where, "names", None) or []), gather_page_text(r.candidate))) if s.ammo else None
    s.board = _sorted_board(s)


def _stage_expand(s: RunState) -> None:
    """Page expansion and the documents (stages.expand_pass), the "must name our gun" rule for its pictures, and the second sort."""
    gun, report, att_board, gun_keys = s.gun, s.report, s.att_board, s.gun_keys
    stop = runctl.current().stop_requested
    ctl = runctl.current()
    docs_only = ctl.phase_over("expand")  # (0.27) late: no more page reading, only the documents already downloaded
    # the documents are always read, even when the time limit came first (then only they)
    if s.pre_pdfs and stop() and ctl.grace(archive_docs.GRACE):
        docs_only = True
    if docs_only:
        s.pre_pdfs = s.pre_pdfs[:archive_docs.GRACE_DOCS]
    if (s.expand_pages or s.pre_pdfs) and not stop() and (s.pre_pdfs or not docs_only):
        s.scored = stages.expand_pass(
            s.scored, s.board, gun=gun, sites=s.sites, bl=s.bl, off=s.off, report=report, images_dir=s.images_dir,
            score_fn=s.score_fn, fetch=s.fetch_pages,
            keys=gun_keys, att_type=att_board.get("type") if att_board else None, check_values=getattr(s, "check_values", None),
            effort=s.eff, yandex=s.yandex, extra_pdfs=s.saved_pdfs, pre_pdfs=s.pre_pdfs, docs_only=docs_only, known_urls={c.image_url for c in s.candidates} | {c.image_url for c in s.thumbnails}, out_dir=s.out_dir, download_kwargs=s.download_kwargs, progress=s.progress,
        )
        # (0.28) a page about SEVERAL guns ("Soviet pistols: Tokarev, Makarov, Stechkin") or another product page (a 1911 on a CZ 75 Compact
        # board): its pictures must name OUR gun
        if gun_keys and not att_board:
            ctx = s.ctx

            def _leak(r) -> bool:
                text = rivals.candidate_text(r.candidate) + " " + (getattr(r.candidate, "alt", "") or "")
                return not rivals.names_ours(text, gun_keys) and bool((ctx is not None and ctx.variant) or rivals.names_other_gun(text, gun) or rivals.listed_rival(text, gun, both=True))
            s.scored = [r for r in s.scored if r.candidate.source != "expand" or not _leak(r)]
        s.scored = stages.consensus(s.scored, report, gun, gun_keys)
        s.evidence = reference_match.extend(s.named_only, s.scored, report, reject=s.reject_added) if s.named_only else None
        # (the expanded pages' pictures too; counted again over all)
        report.page_capped = len(cap_per_page(s.scored)[1]) + len(cap_per_domain(s.scored, s.board_size))
        ar_style.score(s.scored, gun)  # (the pictures of the expanded pages too)
        s.board = _sorted_board(s)


def _stage_finish(s: RunState) -> RunReport:
    """The small-pictures cut, the board-size cut, the folders, sources.csv, the PureRef board, learning (pipeline_end.finish)."""
    if s.auto_small:
        s.board = pipeline_end.trim_small(s.board, s.report)
    ctx = s.ctx
    return pipeline_end.finish(
        s.report, s.board, s.scored, gun=s.gun, asked=s.asked, board_size=s.board_size, out_dir=s.out_dir, images_dir=s.images_dir, sites=s.sites,
        seeds=s.seeds, store=s.store, store_path=s.store_path, page_fetch=s.page_fetch, progress=s.progress, lap=s.lap,
        att_board=bool(s.att_board), left_hand=orientation.asked_left_hand(s.typed), read_sides=s.real_scorer, variant_keys=set(ctx.own_keys) if (ctx is not None and ctx.variant) else None,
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
    ctx = picture_checks.Context(gun=gun, bl=None, report=report, gun_keys=gun_keys, att_board=att_board, real_scorer=real_scorer, tr=tr)
    return [picture_checks.CHECKS["source_gate"](lst, ctx) for lst in per_query]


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
            # a real search: more than 10 an hour makes the next one wait (the budget does not count the wait)
            if getattr(provider, "name", "") in ("builtin", "searxng") and not kwargs.get("patents_only"):
                runctl.current().budget += pacing.pace(bool(kwargs.get("deep")), kwargs.get("progress") or progress, pacing_path)
                # (0.28) Windows says offline and no name resolves: the run does not start, "No internet connection"
                connectivity.check_start()
            try:
                report = _run(gun, provider, **kwargs)
                breadcrumb.finish()
            except (precheck.NotAGun, precheck.NoPatents, connectivity.NoInternet, KeyboardInterrupt):
                breadcrumb.finish()
                raise
            # the whole-run safety net: the traceback goes to the debug log, the window gets one plain sentence (never a library error)
            except Exception as exc:
                import traceback

                trace.current().log("run failed: " + traceback.format_exc())
                breadcrumb.finish()  # (an exception is not a native crash)
                raise RunFailed(PLAIN_FAILURE) from exc
        if tr is not None:
            pipeline_end.write_debug(tr, report)
    return report
