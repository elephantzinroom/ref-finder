"""The whole run, stage by stage. Each stage is a plain function from earlier modules."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from wrf import checks, config, dedupe, download, export, pur, safety
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.providers.base import Provider
from wrf.sorter import SECTIONS, sort_records

_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class RunReport:
    gun: str
    out_dir: Path
    queries: int = 0
    found: int = 0  # unique candidates the search returned
    skipped_small: int = 0  # reported too small, never downloaded
    candidates: int = 0  # sent to download
    downloaded: int = 0
    download_failed: int = 0
    dropped: dict[str, int] = field(default_factory=dict)  # checks reason -> count
    duplicates: int = 0
    wrong_gun: int = 0
    unsafe: int = 0  # removed by the content filter (blood, gore, injury, nudity)
    sections: dict[str, int] = field(default_factory=dict)
    pur_path: Path | None = None  # PureRef board, if it could be written
    pur_error: str | None = None  # why not (folders + CSV are still there)

    @property
    def placed(self) -> int:
        return sum(self.sections.values())


def build_queries(gun: str, sites: SiteList, max_queries: int) -> list[tuple[str, str | None]]:
    """The gun name plain, then one site-restricted query per listed site (high first)."""
    queries: list[tuple[str, str | None]] = [(gun, None)]
    ordered = sorted(sites.sites, key=lambda s: _PRIORITY_ORDER[s.priority])
    queries += [(gun, s.domain) for s in ordered]
    return queries[: max(1, max_queries)]


def gather(
    provider: Provider, queries: list[tuple[str, str | None]]
) -> list[list[Candidate]]:
    """Run every query; one result list per query, in query order.

    An image URL appears only in the first query that returned it, so lists never overlap.
    """
    seen: set[str] = set()
    per_query: list[list[Candidate]] = []
    for query, site in queries:
        fresh: list[Candidate] = []
        for cand in provider.search(query, site=site):
            if cand.image_url not in seen:
                seen.add(cand.image_url)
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
    progress: Callable[[str], None] = lambda msg: None,
) -> RunReport:
    sites = sites if sites is not None else config.load_sites()
    if score_fn is None:
        from wrf import classify  # heavy import (torch): only when really scoring

        score_fn = classify.score
    out_dir = (output_root or config.OUTPUT_DIR) / export.slugify(gun)
    report = RunReport(gun=gun, out_dir=out_dir)

    queries = build_queries(gun, sites, config.MAX_QUERIES)
    report.queries = len(queries)
    progress(f"searching ({len(queries)} queries)")
    per_query = gather(provider, queries)
    report.found = sum(len(lst) for lst in per_query)
    filtered = []
    for lst in per_query:
        kept_q, skipped = checks.prefilter_reported_size(lst)
        filtered.append(kept_q)
        report.skipped_small += skipped
    # cap after the prefilter, split evenly across queries, so --max counts images worth
    # downloading and the plain query cannot crowd out the site-restricted ones
    candidates = interleave(filtered, max_images)
    report.candidates = len(candidates)

    progress(f"downloading {len(candidates)} images")
    results = download.fetch_all(
        candidates, cache_dir or config.CACHE_DIR / "images", **(download_kwargs or {})
    )
    records = download.to_records(results)
    report.downloaded = len(records)
    report.download_failed = len(results) - len(records)

    progress("checking quality")
    kept, dropped = checks.basic(records)
    report.dropped = dict(Counter(d.reason for d in dropped))

    progress("removing duplicates")
    unique, dup_map = dedupe.collapse(kept)
    report.duplicates = len(dup_map)

    progress(f"classifying {len(unique)} images")
    scored = score_fn(unique, gun)

    scored, flagged = safety.split_unsafe(scored)
    safety.discard_files(flagged)  # never keep flagged images on disk
    report.unsafe = len(flagged)

    progress("sorting")
    board = sort_records(scored, sites)
    report.sections = {name: len(board[name]) for name in SECTIONS}
    report.wrong_gun = len(scored) - report.placed

    export.export_all(board, out_dir)

    progress("writing PureRef board")
    pur_file = out_dir / f"{export.slugify(gun)}.pur"
    try:
        pur.write_board(board, pur_file)
        report.pur_path = pur_file
    except Exception as exc:  # the folders are the fallback, never fail the run
        pur_file.unlink(missing_ok=True)
        report.pur_error = f"{type(exc).__name__}: {exc}"
    return report
