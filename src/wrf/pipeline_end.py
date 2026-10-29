"""The end of a run: choose the board, write folders / summary / failed list, learn from the run, write the PureRef board, clean the cache."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path

from wrf import attachments, notices, paths, version, cache, config, documents, export, failures, filters, fullsize, funnel, guard, learned, pur, runctl, sorter, trace
from wrf.report import RunReport
from wrf.sorter import SECTIONS, select_board

GUN_SECTIONS = ("side", "orthos", "angles", "closeups", "wear", "disassembled", "magazines", "diagrams", "accessories")  # always listed in the run's section counts


def size_summary(long_sides: list[int]) -> tuple[int, int, int]:
    """(min, median, max) of long-side pixel sizes; (0, 0, 0) for an empty list."""
    if not long_sides:
        return (0, 0, 0)
    ordered = sorted(long_sides)
    return (ordered[0], ordered[len(ordered) // 2], ordered[-1])


def save_manuals(report: RunReport, out_dir: Path, board: dict | None = None) -> None:
    """The source PDFs of which a drawing page is on the board go into "Diagrams & manuals" next to the page images (R5); manuals.html lists them (the one place
    with the full links); the work folder is removed. Never fails the run."""
    import shutil

    placed = {r.candidate.page_url for sec in board.values() for r in sec if r.candidate.source == "pdf-diagram"} if board is not None else None
    try:
        saved = documents.save_manuals(report.manuals, out_dir / export.MANUALS_DIR, placed)
        report.manuals_html = documents.write_manuals_html(saved, out_dir, export.MANUALS_DIR)
    except OSError:
        report.manuals_html = None
    shutil.rmtree(out_dir / "documents", ignore_errors=True)


def mark_final(board: dict, extras: dict, scored: list, asked: tuple) -> None:
    """Debug report: where every judged picture ended up and which rule decided it."""
    tr = trace.current()
    placed = set()
    for kept, group in (("board", board), ("extra (over the board size)", extras)):
        for section, recs in group.items():
            for rec in recs:
                placed.add(id(rec))
                rule = "manual diagram page (no photo scores)" if rec.candidate.source == "pdf-diagram" else (f"attachment: {rec.scores.attach_name} ({rec.scores.attach}); " if rec.scores.attach else "") + (f"on its own (gun in the picture {rec.scores.attach_mounted:.2f} < {config.ATTACH_MOUNTED_MIN})" if section == "attachments" else attachments.assign_section(rec.scores)[1] if section in attachments.SECTION_LABELS else sorter.decide(rec.scores, asked)[1])
                if rec.scores.orient:
                    rule += f"; orientation {rec.scores.orient}: {rec.scores.orient_why}"
                tr.final(rec, section, kept, rule)
    for rec in scored:
        if id(rec) not in placed:
            tr.final(rec, "", "no", f"wrong gun: right_gun {rec.scores.right_gun:.2f} < {config.RIGHT_GUN_MIN}")


def write_debug(tr, report) -> None:
    """Debug report files: the picture table and the run's full log (progress, library log lines, summary, counters, drop log)."""
    out = report.out_dir
    tr.log("== run summary (run_summary.txt) ==")
    try:
        for line in (out / "run_summary.txt").read_text(encoding="utf-8").splitlines():
            tr.log(line)
    except OSError:
        pass
    for key in ("engine_health", "skipped_sites", "timings", "timing_detail", "stopped_early", "filters_off", "queries_by_region"):
        tr.log(f"{key}: {getattr(report, key, None)!r}")
    for rule, path, title, page, rival in report.drop_log:
        tr.log(f"drop[{rule}] {title!r} {page} rival={rival}")
    try:
        tr.write(out)
    except OSError as exc:
        tr.log(f"debug report not written: {exc}")


def finish(report: RunReport, board: dict, scored: list, *, gun: str, asked: tuple, board_size: int | None, out_dir: Path, images_dir: Path,
           sites, seeds, store, store_path, page_fetch, progress: Callable[[str], None], lap: Callable[[str], None]) -> RunReport:
    report.wrong_gun = len(scored) - sum(len(v) for v in board.values())
    report.board_size = board_size or None
    board, extras = select_board(board, board_size)
    report.board_cut = sum(len(v) for v in extras.values())
    report.sections = {name: len(board[name]) for name in SECTIONS if board[name] or name in GUN_SECTIONS}  # the attachment sections (D4) show only when a picture is in them
    if asked:
        report.wear_labels = dict(Counter(r.placement.label for r in board["wear"] if r.placement))
    report.section_sizes = {
        name: size_summary([max(r.width, r.height) for r in board[name]])
        for name in SECTIONS
        if board[name]
    }

    export.export_all(board, out_dir, extras)
    mark_final(board, extras, scored, asked)
    save_manuals(report, out_dir, board)
    ctl = runctl.current()
    report.stopped_early, report.skipped_sites = ctl.reason if ctl.cancelled else "", dict(ctl.skipped_sites)
    report.failed_path = failures.write(report.failed, out_dir, report.skipped_sites)
    all_on_board = [r for sec in board.values() for r in sec]
    report.board_originals = sum(1 for r in all_on_board if fullsize.is_original(r.candidate))
    report.expanded_kept = sum(
        1 for sec in (*board.values(), *extras.values()) for r in sec if r.candidate.source == "expand"
    )
    report.blurry_kept = sum(1 for sec in board.values() for r in sec if r.scores.blurry)
    report.small_kept = sum(1 for sec in board.values() for r in sec if r.scores.small)
    report.funnel = funnel.build(report)
    notes = [n for n in (version.line(), funnel.stopped_line(report), funnel.origin_line(report), funnel.manuals_line(report), filters.off_line(report.filters_off), filters.small_line(report), report.video_note, report.patent_note, (f"Web Archive copies of a taken-over site: {report.hijack_copies} pictures were looked at (credited \"Web Archive copy of <domain>\" in sources.csv)." if report.hijack_copies else ""), funnel.expansion_line(report), funnel.originals_line(report), funnel.engine_line(report), " ".join(notices.engine_notices(report.engine_health)), funnel.timing_line(report), funnel.condition_line(report)) if n]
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
        pur.write_board(board, pur_file, paths.layout_direction())
        report.pur_path = pur_file
    except Exception as exc:  # the folders are the fallback, never fail the run
        pur_file.unlink(missing_ok=True)
        report.pur_error = f"{type(exc).__name__}: {exc}"
    try:  # clean the picture cache: unused pictures go, remembered rejections stay in a small index (cache.py); never fails the run
        report.cache_cleanup = cache.finish_run(images_dir, board, extras, report.rejected)
        cache.enforce_limit(images_dir.parent, paths.cache_limit_bytes())  # the size limit of Preferences, on top of the usual clean-up
        report.cache_mb = cache.size_mb(images_dir.parent if images_dir.name == "images" else images_dir)
        with open(out_dir / "run_summary.txt", "a", encoding="utf-8") as fh:
            fh.write(chr(10) + funnel.cache_line(report) + chr(10))
    except OSError:
        pass
    lap("board file")
    return report
