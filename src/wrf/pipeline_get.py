"""Download the candidates, check size and sharpness, and look for full-size originals of the thumbnails (moved out of pipeline.py, no change of behaviour)."""

from __future__ import annotations

from collections import Counter

from wrf import blocklist, cache, checks, download, paths, failures, originals, recover, runctl, stages, trace
from wrf.models import Candidate


def download_and_check(candidates, filtered, thumbnails: list[Candidate], provider, off, floor, bl, eff, report, progress, lap, *, cache_dir, download_kwargs,
                       expand_pages, upgrade_originals):
    """(images_dir, candidates, kept, yandex, expand_pages): the pictures that passed the size and sharpness checks (plus the originals found for thumbnails)."""
    tr = trace.current()
    images_dir = cache_dir or paths.cache_dir() / "images"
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
    return images_dir, candidates, kept, yandex, expand_pages
