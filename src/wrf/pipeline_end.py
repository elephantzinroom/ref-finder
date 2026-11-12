"""The end of a run: choose the board, write folders / summary / failed list, learn from the run, write the PureRef board, clean the cache."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from wrf import rivals, magazines, patents, attachments, notices, paths, version, cache, config, documents, export, failures, filters, fullsize, funnel, guard, learned, pur, runctl, runfiles, sorter, trace, wikimedia
from wrf.report import RunReport
from wrf.sorter import SECTIONS, select_board, select_board_tiered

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
        if report.pdf_link_only:  # R27 "Link only, don't save": the page lists the links, no PDF is copied (the board's drawing pages are pictures the app made)
            saved = [m for m in report.manuals if m.path is not None and m.relevant and (placed is None or m.pdf_url in placed)]
        else:
            saved = documents.save_manuals(report.manuals, out_dir / export.MANUALS_DIR, placed, item=report.gun)
        report.manuals_html = documents.write_manuals_html(saved, out_dir, export.MANUALS_DIR, report.stem)
        report.manuals_saved = len(saved)  # (0.28.6) the ONE number: files really saved and listed in documents.html
    except OSError:
        report.manuals_html = None
    shutil.rmtree(out_dir / "documents", ignore_errors=True)


def _percent_of(message: str) -> int | None:
    """How far the run was (0-100) when its last status line was said."""
    from wrf import ui_text

    return ui_text.stage_percent(message or "")


def ctl_stopped() -> bool:
    """A run the user stopped (or that hit the time limit) saw only part of its queries: it teaches nothing."""
    return not runctl.current().teaches()


def mark_final(board: dict, extras: dict, scored: list, asked: tuple, minimum: float = 0.0) -> None:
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
            used = minimum or config.RIGHT_GUN_MIN
            if rec.scores.right_gun >= used:  # 0.24.1 (note W.1): a high score is not the reason - the picture passed the right-gun check and was left out later
                tr.final(rec, "", "no", f"not placed although right_gun {rec.scores.right_gun:.2f} passes the minimum {used:.2f}: its own text does not name the gun (the sections that need the name left it out) or no section took it")
            else:
                tr.final(rec, "", "no", f"not placed: right_gun {rec.scores.right_gun:.2f} is below the minimum used in this run ({used:.2f})")


def write_debug(tr, report) -> None:
    """Debug report files: the picture table and the run's full log (progress, library log lines, summary, counters, drop log)."""
    out = report.out_dir
    tr.log("== run summary ==")
    try:
        for line in (out / runfiles.name(report.stem, "summary")).read_text(encoding="utf-8").splitlines():
            tr.log(line)
    except OSError:
        pass
    for key in ("engine_health", "skipped_sites", "timings", "timing_detail", "stopped_early", "filters_off", "queries_by_region"):
        tr.log(f"{key}: {getattr(report, key, None)!r}")
    for rule, path, title, page, rival in report.drop_log:
        tr.log(f"drop[{rule}] {title!r} {page} rival={rival}")
    try:
        tr.write(out, report.stem)
    except OSError as exc:
        tr.log(f"debug report not written: {exc}")


def orient_board(board: dict, asked: tuple, left_hand: bool, progress: Callable[[str], None] = lambda m: None) -> int:
    """R6: the side rows (Right side / Left side / No side) of the Side views, Other angles, Close-ups, Disassembled and Wear sections of a GUN board.
    Only the pictures that stay on the board are read (one CLIP pass); a section in which no side is decided gets no rows (the pictures stay as they were); Wear in a
    condition search keeps its condition rows. Within a section the rows come in the order right, left, no side, left-hand models; the rank order stays inside a row.
    Returns how many pictures got a side."""
    from wrf import orientation

    names = [n for n in orientation.SECTIONS if board.get(n) and not (n == "wear" and asked)]
    recs = [r for n in names for r in board[n]]
    if not recs:
        return 0
    progress("reading which way the guns point")
    orientation.apply(recs, left_hand)
    decided = 0
    for n in names:
        section = board[n]
        if not any(r.scores.orient in ("left", "right") for r in section):
            for r in section:
                r.scores.orient = ""
            continue
        for r in section:
            if r.placement is not None:
                r.placement.label = "side:" + r.scores.orient
        board[n] = sorted(section, key=lambda r: orientation.LABELS.index(r.scores.orient))  # (stable: the rank order stays inside a row)
        for rank, r in enumerate(board[n], start=1):
            if r.placement is not None:
                r.placement.rank = rank
        decided += sum(1 for r in section if r.scores.orient in ("left", "right"))
    return decided


FEW_FULL_SIZE = 30  # (0.26.1) fewer full-size pictures than this on the board: the sharp 800-1199 px ones stay (ranked below), and the finish block says so


def trim_small(board: dict, report: RunReport) -> dict:
    """The small-pictures filter is ON (the default) but every run looked down to 800 px: with FEW_FULL_SIZE or more full-size pictures the small ones are cut again; with fewer they stay."""
    full = sum(1 for sec in board.values() for r in sec if not r.scores.small)
    small = sum(1 for sec in board.values() for r in sec if r.scores.small)
    if not small:
        return board
    if full < FEW_FULL_SIZE:
        report.small_auto = small
        return board
    out = {}
    for name, sec in board.items():
        out[name] = [r for r in sec if not r.scores.small]
        for rank, r in enumerate(out[name], start=1):
            if r.placement is not None:
                r.placement.rank = rank
    return out


def finish(report: RunReport, board: dict, scored: list, *, gun: str, asked: tuple, board_size: int | None, out_dir: Path, images_dir: Path,
           sites, seeds, store, store_path, page_fetch, progress: Callable[[str], None], lap: Callable[[str], None], att_board: bool = False, left_hand: bool = False, read_sides: bool = True, variant_keys=None) -> RunReport:
    report.wrong_gun = len(scored) - sum(len(v) for v in board.values())
    report.board_size = board_size or None
    from wrf import action_shots, source_flags

    action_shots.mark([r for sec in board.values() for r in sec])
    if source_flags.enabled("action_shots_commons_only"):
        report.action_dropped = action_shots.drop_not_commons(board)
    from wrf import repro

    if not att_board and board.get("magazines") and not magazines.has_magazine(gun):
        board["angles"] = list(board.get("angles", [])) + board.pop("magazines")  # (0.28) a gun without a magazine has no Magazines section: its pictures go to Other angles
        board["magazines"] = []
    board, repro_extra = repro.split(board, gun)  # (0.24.4) reproductions of an antique gun: the extra folder
    report.repro_extra = sum(len(v) for v in repro_extra.values())
    board, action_extra = action_shots.place(board, "small" in set(getattr(report, "filters_off", ()) or ()))  # (0.24.2) action shots: the end of Other angles, or the extra folder
    if variant_keys:  # (0.28.7) a version was typed: its own pictures first, parent-only ones for the slots left
        from wrf import rivals as _r

        first = lambda r: _r.names_ours(_r.candidate_text(r.candidate), set(variant_keys))  # noqa: E731
        total_named = sum(1 for recs in board.values() for r in recs if first(r))
        board, extras = select_board_tiered(board, board_size, first)
        report.variant_named = (total_named, sum(1 for recs in board.values() for r in recs if first(r)))
    else:
        board, extras = select_board(board, board_size)
    for name, recs in action_extra.items():
        extras.setdefault(name, []).extend(recs)
    for name, recs in repro_extra.items():
        extras.setdefault(name, []).extend(recs)
    report.action_extra = sum(len(v) for v in action_extra.values())
    report.board_cut = sum(len(v) for v in extras.values())
    if not att_board and read_sides:  # (a test double of the scorer has no real pictures to read)
        report.sides_read = orient_board(board, asked, left_hand, progress)
        trace.current().scores([r for sec in board.values() for r in sec])  # (the debug report shows the side scores too)
    from wrf import native

    country, seeds_home = getattr(report, "home", ("", []))
    if country and not att_board:
        n_native, n_all = native.share(board, [country], seeds_home)
        report.native_share = (n_native, n_all, country)
    report.sections = {name: len(board[name]) for name in SECTIONS if board[name] or name in GUN_SECTIONS}  # the attachment sections (D4) show only when a picture is in them
    if asked:
        report.wear_labels = dict(Counter(r.placement.label for r in board["wear"] if r.placement))
    report.section_sizes = {
        name: size_summary([max(r.width, r.height) for r in board[name]])
        for name in SECTIONS
        if board[name]
    }

    export.export_all(board, out_dir, extras, report.stem)
    mark_final(board, extras, scored, asked, getattr(report, "right_gun_min", 0.0))
    if getattr(report, "yield_path", None) is not None and not ctl_stopped():
        from collections import Counter

        from wrf import query_yield

        query_yield.record(report.yield_path, dict(report.planned_patterns), dict(Counter(r.candidate.pattern for sec in board.values() for r in sec if r.candidate.pattern)))
    save_manuals(report, out_dir, board)
    report.patents_html = patents.write_log(board, out_dir, report.stem)
    ctl = runctl.current()
    report.stopped_early, report.skipped_sites = ctl.reason if ctl.cancelled else "", dict(ctl.skipped_sites)
    for r in scored:  # (0.28.6) a repost page (mavink, wiki2) shows a picture of another site: credit and link THAT site, so Ctrl+Shift+O opens the real source
        c = r.candidate
        if rivals.is_aggregator(c) and c.image_url and urlparse(c.image_url).hostname and urlparse(c.image_url).hostname != urlparse(c.page_url or "").hostname:
            c.original_url = c.original_url or c.page_url or ""
            c.page_url, c.domain = c.image_url, urlparse(c.image_url).hostname or c.domain
    report.wikimedia_slowed = ctl.wikimedia_slowed or not wikimedia.allowed() and report.not_fetched > 0
    if ctl.offline:  # (0.28) the connection was lost: said as such, no site is blamed
        report.offline = True
        report.offline_percent = _percent_of(ctl.last_message)
        report.skipped_sites = {}
    if not report.stopped_early and ctl.time_left() <= 0:
        report.stopped_early = "time budget used up"  # (0.26) the time limit is always said in the finish block, even when the stop was not noted on the control
    report.slow_sites = ctl.slowest()
    report.failed = failures.only_named(report.failed, gun, att_board)  # (0.28.6) only pictures that really passed the name check; no icons, vectors or share buttons
    report.failed_path = failures.write([] if ctl.offline else report.failed, out_dir, report.skipped_sites, report.stem)  # (0.28) a lost connection makes no site look dead
    all_on_board = [r for sec in board.values() for r in sec]
    report.board_originals = sum(1 for r in all_on_board if fullsize.is_original(r.candidate) or max(r.width or 0, r.height or 0) >= config.MIN_LONG_SIDE)  # (0.28) "full-size" counts the pictures that ARE full size (1200 px and up), not only the ones an upgrade step found: the line said 0 % on boards of 256 full-size pictures
    report.expanded_kept = sum(
        1 for sec in (*board.values(), *extras.values()) for r in sec if r.candidate.source == "expand"
    )
    report.blurry_kept = sum(1 for sec in board.values() for r in sec if r.scores.blurry)
    report.small_kept = sum(1 for sec in board.values() for r in sec if r.scores.small)
    report.funnel = funnel.build(report)
    notes = [n for n in (notices.PARTIAL if getattr(report, "partial", False) else "", version.line(), funnel.stopped_line(report), funnel.origin_line(report), funnel.variant_line(report), funnel.ambiguity_note(report), funnel.manuals_line(report), funnel.archive_line(report), filters.off_line(report.filters_off), filters.small_line(report), report.patent_note, (f"Web Archive copies of a taken-over site: {report.hijack_copies} pictures were looked at (credited \"Web Archive copy of <domain>\" in sources.csv)." if report.hijack_copies else ""), funnel.expansion_line(report), funnel.originals_line(report), funnel.engine_line(report), funnel.native_line(report), funnel.yield_line(report), " ".join(notices.engine_notices(report.engine_health)), funnel.timing_line(report), funnel.condition_line(report)) if n]
    export.write_summary(funnel.format_lines(report.funnel) + [funnel.explain(report.funnel)] + notes, out_dir, report.stem)

    lap("export")
    if store_path is not None:  # learn from this run: which domains gave good images
        try:
            on_board = [r for sec in board.values() for r in sec]
            if not ctl_stopped():  # (0.28) a stopped, timed-out or offline run saw only part of the web: no learned sites
                store = learned.observe(store, on_board, sites, seeds)
            if not ctl_stopped() and learned.pending(store, sites, seeds):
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
    pur_file = out_dir / (runfiles.name(report.stem, "board") if report.stem else f"{export.slugify(gun)}.pur")
    try:
        pur.write_board(board, pur_file, paths.layout_direction(), paths.per_row())
        report.pur_path = pur_file
    except Exception as exc:  # the folders are the fallback, never fail the run
        pur_file.unlink(missing_ok=True)
        report.pur_error = f"{type(exc).__name__}: {exc}"
    try:  # clean the picture cache: unused pictures go, remembered rejections stay in a small index (cache.py); never fails the run
        report.cache_cleanup = cache.finish_run(images_dir, board, extras, {} if ctl_stopped() else report.rejected)  # (0.28) a stopped run remembers no rejected pictures
        cache.enforce_limit(images_dir.parent, paths.cache_limit_bytes())  # the size limit of Preferences, on top of the usual clean-up
        report.cache_mb = cache.size_mb(images_dir.parent if images_dir.name == "images" else images_dir)
        with open(out_dir / runfiles.name(report.stem, "summary"), "a", encoding="utf-8") as fh:
            fh.write(chr(10) + funnel.cache_line(report) + chr(10) + (notices.PUREREF_TIP + chr(10) if report.pur_path else ""))
    except OSError:
        pass
    lap("board file")
    return report
