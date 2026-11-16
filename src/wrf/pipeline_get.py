"""Download the candidates, check size and sharpness, and look for full-size originals of the thumbnails (moved out of pipeline.py, no change of behaviour)."""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

from wrf import blocklist, cache, checks, config, download, imagesafe, paths, failures, originals, poster, recover, runctl, stages, trace
from wrf.models import Candidate, ImageRecord


def good_counter(target: int, floor: int):
    """The early-stop test: counts the downloaded pictures that pass the size and sharpness checks; True once there are `target` of them."""
    seen = [0]

    def on_result(res) -> bool:
        try:
            gray, w, h = checks.load_gray(Path(res.path))
        except Exception:
            return False
        if checks.is_big_enough(w, h, floor) and checks.is_sharp(checks.laplacian_variance(gray)):
            seen[0] += 1
        return seen[0] >= target

    return on_result


def download_and_check(candidates, filtered, thumbnails: list[Candidate], provider, off, floor, bl, eff, report, progress, lap, *, cache_dir, download_kwargs,
                       expand_pages, upgrade_originals, board_size=None, deep=False, named=None):
    """(images_dir, candidates, kept, yandex, expand_pages): the pictures that passed the size and sharpness checks (plus the originals found for thumbnails)."""
    tr = trace.current()
    images_dir = cache_dir or paths.cache_dir() / "images"
    # rejected in an earlier run, for a reason that still applies
    candidates, report.skipped_known = cache.skip_known(candidates, images_dir, off)
    wanted = {c.image_url for c in candidates}
    tr.drop([c for lst in filtered for c in lst if c.image_url not in wanted], "cut", "over the run's picture limit / per-site cap, or rejected in an earlier run")
    progress(f"downloading {len(candidates)} images")
    extra = {"floor": floor}  # size peek: a picture whose header says it is under the floor is dropped after its first bytes
    if board_size and not deep and "blurry" not in off:  # early stop (not for Max, the Deeper search or kept blurry pictures)
        extra["on_result"] = good_counter(math.ceil(board_size * (1 + config.EARLY_MARGIN)), floor)
        extra["always"] = named  # a picture that names the gun is never skipped by the early stop
    try:
        results = download.fetch_all(candidates, images_dir, **{**extra, **(download_kwargs or {})})
    # (0.28) Stop ends the helper processes: a download step that fails because of that hands back nothing, the run still writes its board
    except Exception:
        if not runctl.current().cancelled:
            raise
        results = []
    records = download.to_records(results)
    report.downloaded = len(records)
    report.peek_small = sum(1 for r in results if r.small)
    report.early_skipped = sum(1 for r in results if r.enough)
    # (0.28) Stop / Wikimedia's slow-down: not fetched, not failed
    report.not_fetched = sum(1 for r in results if not r.ok and not r.small and not r.enough and ("stopped" in (r.error or "").lower() or "wikimedia asked" in (r.error or "").lower()))
    report.download_failed = len(results) - len(records) - report.peek_small - report.early_skipped - report.not_fetched
    thumbnails += [r.candidate for r in results if r.small]  # the page may have the original
    stages.remember(report, [(ImageRecord(r.candidate), "small") for r in results if r.small])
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
    try:
        # R27: type, size and pixel limits in a worker process; the clean re-save
        records, refused, used = imagesafe.vet_records(records, clean="clean" not in off)
    # (0.28) Stop ended the check processes: pictures not checked yet are NOT used (an unchecked file is never opened here), the ones
    # checked before stay
    except Exception:
        if not runctl.current().cancelled:
            raise
        records, refused, used = [], [], False
    report.unsafe_files, report.worker_used = len(refused), used
    tr.drop_each([(r, f"file check: {why}") for r, why in refused], "size")
    # 0.21.1: a C&Rsenal poster becomes its separate views, each judged like any other picture
    records, report.posters_cut = poster.cut_records(records)
    kept, dropped = checks.basic(records, floor, keep_blurry="blurry" in off)
    report.dropped = dict(Counter(d.reason for d in dropped))
    if refused:
        # (a refused or unreadable file is a broken picture in the funnel)
        report.dropped["broken"] = report.dropped.get("broken", 0) + len(refused)
    if report.peek_small:
        report.dropped["small"] = report.dropped.get("small", 0) + report.peek_small  # stopped after their first bytes
    stages.remember(report, [(d.record, d.reason) for d in dropped if d.reason in ("small", "blurry", "broken")])
    tr.drop_each([(d.record, d.reason) for d in dropped if d.reason == "blurry"], "blur")
    tr.drop_each([(d.record, d.reason) for d in dropped if d.reason != "blurry"], "size")
    lap("checks")

    # Thumbnails (reported small, or small once downloaded): follow the source page for
    # the full-size original, then judge the originals like any other image.
    thumbnails += [
        d.record.candidate for d in dropped
        if d.reason == "small"
    ]
    if upgrade_originals is None:  # offline fixtures have made-up page URLs: never fetch them
        upgrade_originals = getattr(provider, "name", "") != "fixtures"
    if thumbnails and upgrade_originals and not stop():
        progress(f"looking for full-size originals ({min(len(thumbnails), eff.upgrades)} pages)")
        originals_ = originals.upgrade(thumbnails, images_dir, limit=eff.upgrades, **polite)
        report.upgrade_tried = len(originals_)
        from wrf import picture_checks

        allowed = {c.image_url for c in picture_checks.run("originals", [r.candidate for r in originals_], picture_checks.context_for("originals", gun="", bl=bl, report=report))}
        originals_ = [r for r in originals_ if r.candidate.image_url in allowed]  # no stock CDNs
        better, _ = checks.basic(originals_, floor, keep_blurry="blurry" in off)
        report.upgraded = len(better)
        kept += better

    lap("originals")
    return images_dir, candidates, kept, yandex, expand_pages
