"""The whole run, stage by stage. Each stage is a plain function from earlier modules."""

from __future__ import annotations

import inspect
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from wrf import (
    blocklist,
    checks,
    config,
    dedupe,
    download,
    export,
    fakes,
    filters,
    funnel,
    games,
    guard,
    layout,
    originals,
    pur,
    learned,
    regions,
    safety,
)
from wrf import origin as origin_lookup
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.providers.base import Provider
from wrf.regions import Query
from wrf.sites import candidate_is_mainstream
from wrf.sorter import SECTIONS, select_board, sort_records


@dataclass
class RunReport:
    gun: str
    out_dir: Path
    queries: int = 0
    bloc: str = ""  # eastern | western | both (internal routing)
    origin_source: str = ""  # table | alias | cyrillic | default
    queries_by_region: dict[str, int] = field(default_factory=dict)
    found: int = 0  # unique candidates the search returned (including extras)
    extra: int = 0  # candidates supplied by an optional module (video frames)
    skipped_small: int = 0  # reported too small, never downloaded
    candidates: int = 0  # sent to download
    downloaded: int = 0
    download_failed: int = 0
    dropped: dict[str, int] = field(default_factory=dict)  # checks reason -> count
    upgrade_tried: int = 0  # originals fetched from source pages
    upgraded: int = 0  # of those, big enough and sharp enough to use
    duplicates: int = 0
    wrong_gun: int = 0
    filters_off: list = field(default_factory=list)  # filters the user switched off for this run
    graphic_kept: int = 0  # graphic images kept on purpose (graphic filter off)
    blurry_kept: int = 0  # blurry images kept on purpose (blurry filter off), ranked last
    unsafe: int = 0  # removed by the content filter (blood, gore, injury, nudity)
    collages: int = 0  # dropped: collages, infographics, multi-gun comparisons, text-heavy
    blocked_stock: int = 0  # stock photo sites and watermark/preview URLs (never downloaded)
    blocked_games: int = 0  # video game / 3D render sites and words (never downloaded)
    blocked_text: int = 0  # airsoft/replica/toy/prop by title, URL or domain (never downloaded)
    game_image: int = 0  # video game / 3D render look, dropped by the image layer
    fake_image: int = 0  # airsoft/toy look, dropped by the image layer
    learned_queries: int = 0  # queries aimed at domains learned from earlier runs (T15)
    board_size: int | None = None  # images allowed on the board (None = no limit)
    board_cut: int = 0  # good images beyond the board size, saved in the extra folder
    funnel: list = field(default_factory=list)  # funnel.Step list, found -> on the board
    learned_domains: int = 0  # domains remembered after this run
    learned_blocked: dict = field(default_factory=dict)  # domain -> why the guard blocked it this run
    sections: dict[str, int] = field(default_factory=dict)
    section_sizes: dict[str, tuple[int, int, int]] = field(default_factory=dict)  # min, median, max long side
    pur_path: Path | None = None  # PureRef board, if it could be written
    pur_error: str | None = None  # why not (folders + CSV are still there)

    @property
    def placed(self) -> int:
        return sum(self.sections.values())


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


def gather(
    provider: Provider,
    queries: list[Query],
    sleep: Callable[[float], None] = time.sleep,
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
        fresh: list[Candidate] = []
        for cand in provider.search(q.text, site=q.site, **kwargs):
            if cand.image_url not in seen:
                seen.add(cand.image_url)
                cand.region = q.region  # remembered for learning (T15)
                fresh.append(cand)
        per_query.append(fresh)
    return per_query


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
    allow: Iterable[str] = (),  # filters switched off (filters.FILTERS): graphic, stock, blurry
    page_fetch=None,  # guard.Fetch for vetting learned domains (None: a polite real fetcher)
    progress: Callable[[str], None] = lambda msg: None,
) -> RunReport:
    sites = sites if sites is not None else config.load_sites()
    if score_fn is None:
        from wrf import classify  # heavy import (torch): only when really scoring

        score_fn = classify.score
    out_dir = (output_root or config.OUTPUT_DIR) / export.slugify(gun)
    report = RunReport(gun=gun, out_dir=out_dir)

    where = origin_lookup.lookup(gun)  # offline: bundled table -> aliases -> Cyrillic -> both
    regions_data = origin_lookup.load_regions()
    store_path = learned_path
    if store_path is None and getattr(provider, "name", "") != "fixtures":
        store_path = (cache_dir or config.CACHE_DIR) / "learned_sites.json"
    store = learned.load(store_path) if store_path else learned.Store()
    # domains the guard blocked in earlier runs are treated like airsoft shops from now on
    bl = blocklist.load().with_blocked(store.blocked)
    allowed = frozenset(allow or ())
    report.filters_off = [f for f in filters.FILTERS if f in allowed]
    if "stock" in allowed:
        bl = bl.without_stock()
    seeds = learned.all_seeds(regions_data)
    queries = regions.plan(
        gun, where, sites, config.MAX_QUERIES, regions_data,
        learned=learned.suggestions(store, sites, seeds),
    )
    report.learned_queries = sum(1 for q in queries if q.kind == "learned")
    report.queries = len(queries)
    report.bloc, report.origin_source = where.bloc, where.source
    report.queries_by_region = regions.summary(queries)
    progress(f"searching ({len(queries)} queries)")
    per_query = gather(provider, queries)
    if extra_candidates:  # joins as one more "query" so the cap stays evenly split
        per_query.append(list(extra_candidates))
        report.extra = len(extra_candidates)
    report.found = sum(len(lst) for lst in per_query)

    # Hard text/domain filters, before anything is downloaded: stock photo sites and
    # watermark markers; airsoft/replica/toy/prop words in title, URLs or domain.
    for n, lst in enumerate(per_query):
        per_query[n], counts = blocklist.filter_candidates(lst, bl)
        report.blocked_stock += counts.get(blocklist.STOCK, 0) + counts.get(blocklist.WATERMARK, 0)
        report.blocked_text += counts.get(blocklist.AIRSOFT_DOMAIN, 0) + counts.get(
            blocklist.AIRSOFT_TEXT, 0
        )
        report.blocked_games += counts.get(blocklist.GAME_DOMAIN, 0) + counts.get(blocklist.GAME_TEXT, 0)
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
    report.candidates = len(candidates)

    images_dir = cache_dir or config.CACHE_DIR / "images"
    progress(f"downloading {len(candidates)} images")
    results = download.fetch_all(candidates, images_dir, **(download_kwargs or {}))
    records = download.to_records(results)
    report.downloaded = len(records)
    report.download_failed = len(results) - len(records)

    progress("checking quality")
    kept, dropped = checks.basic(records, keep_blurry="blurry" in allowed)
    report.dropped = dict(Counter(d.reason for d in dropped))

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
        progress(f"looking for full-size originals ({min(len(thumbnails), config.MAX_UPGRADES)} pages)")
        polite = {k: v for k, v in (download_kwargs or {}).items() if k in ("delay", "transport")}
        originals_ = originals.upgrade(thumbnails, images_dir, **polite)
        report.upgrade_tried = len(originals_)
        allowed = {c.image_url for c in blocklist.filter_candidates([r.candidate for r in originals_], bl)[0]}
        originals_ = [r for r in originals_ if r.candidate.image_url in allowed]  # no stock CDNs
        better, _ = checks.basic(originals_, keep_blurry="blurry" in allowed)
        report.upgraded = len(better)
        kept += better

    progress("removing duplicates")
    # a mainstream copy (Pinterest ...) always loses against the same picture from another site
    unique, dup_map = dedupe.collapse(
        kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, sites)
    )
    report.duplicates = len(dup_map)

    progress(f"classifying {len(unique)} images")
    scored = score_fn(unique, gun)

    scored, flagged = safety.split_unsafe(scored)
    if "graphic" in allowed:  # user's choice: keep them (and their files)
        report.graphic_kept = len(flagged)
        scored += flagged
    else:
        safety.discard_files(flagged)  # never keep flagged images on disk
        report.unsafe = len(flagged)

    scored, collages = layout.split_collages(scored)
    report.collages = len(collages)

    scored, games_ = games.split_games(scored)
    report.game_image = len(games_)

    scored, fakes_ = fakes.split_fakes(scored)  # image layer of the airsoft/replica filter
    report.fake_image = len(fakes_)

    progress("sorting")
    board = sort_records(scored, sites)
    report.wrong_gun = len(scored) - sum(len(v) for v in board.values())
    report.board_size = board_size or None
    board, extras = select_board(board, board_size)
    report.board_cut = sum(len(v) for v in extras.values())
    report.sections = {name: len(board[name]) for name in SECTIONS}
    report.section_sizes = {
        name: size_summary([max(r.width, r.height) for r in board[name]])
        for name in SECTIONS
        if board[name]
    }

    export.export_all(board, out_dir, extras)
    report.blurry_kept = sum(1 for sec in board.values() for r in sec if r.scores.blurry)
    report.funnel = funnel.build(report)
    notes = [n for n in (filters.off_line(report.filters_off),) if n]
    export.write_summary(funnel.format_lines(report.funnel) + [funnel.explain(report.funnel)] + notes, out_dir)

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

    progress("writing PureRef board")
    pur_file = out_dir / f"{export.slugify(gun)}.pur"
    try:
        pur.write_board(board, pur_file)
        report.pur_path = pur_file
    except Exception as exc:  # the folders are the fallback, never fail the run
        pur_file.unlink(missing_ok=True)
        report.pur_error = f"{type(exc).__name__}: {exc}"
    return report
