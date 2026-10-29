"""Command line entry: wrf "<gun>" [--provider builtin|fixtures|searxng] [--max N]."""

import argparse
import os
import signal
import sys

from wrf import precheck, effort, filters, funnel, launch, notices, paths, runctl, single, settings as settings_mod
from wrf.pipeline import RunReport, run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wrf",
        description="Find the best reference photos of an exact gun and sort them into a board.",
    )
    parser.add_argument("gun", help='gun name, e.g. "Glock 17 Gen 4"')
    parser.add_argument(
        "--provider",
        choices=["searxng", "builtin", "fixtures"],
        default="builtin",
        help="where candidate images come from (builtin = the app's own web search, the default, nothing to install; "
        "searxng = local SearXNG in Docker, a developer option; fixtures = offline test images, no network)",
    )
    parser.add_argument("--plan-only", action="store_true", help="print the resolved gun, the name searched with and the numbered list of planned queries, then exit without searching")
    parser.add_argument("--max", type=int, default=None, help="cap on images to process")
    parser.add_argument("--pick", type=int, default=None, help="when the name could be several guns (\"Did you mean?\"), the number of the one you mean (the list is printed when you leave it out)")
    parser.add_argument("--debug", action="store_true", help="write debug.csv and debug_log.txt next to the board (one row per candidate picture, every verdict and score)")
    parser.add_argument("--no-debug", action="store_true", help="do not write the debug report (it is on by default during testing)")
    parser.add_argument(
        "--board", type=int, default=None, metavar="N",
        help="images on the board (default: the saved window setting, 60); 0 = no limit. "
        "Good images beyond N are saved in the extra folder, not on the board.",
    )
    parser.add_argument(
        "--allow", default=None, metavar="LIST", type=filters.parse,
        help="switch filters OFF for this run: any of graphic,stock,blurry,small,accessories (comma separated; none = all on). "
        "Default: the choice saved in the window. Blurry images stay but rank last.",
    )
    parser.add_argument(
        "--deep", action=argparse.BooleanOptionalAction, default=None,
        help="Deeper search: about 3x the queries and result pages, up to 40 source pages (4 per site), forum threads of "
        "8 pages, and slow sites (long Crawl-delay) allowed. Takes several minutes longer. Default: the saved window choice (off).",
    )
    parser.add_argument(
        "--page", action="append", default=None, metavar="FILE",
        help="a web page saved from your own browser (Ctrl+S, HTML only); its pictures and PDFs are used. "
        "Pages in the saved_pages folder that name the gun are used automatically.",
    )
    parser.add_argument(
        "--video", action="store_true",
        help="include video frames from free video archives that allow downloading (same as --allow video). Makes the search considerably slower.",
    )
    parser.add_argument(
        "--video-file", action="append", default=None, metavar="PATH",
        help="a video file of your own: frames are taken from it like from the archive videos (repeat for more files)",
    )
    parser.add_argument("--output", default=None, metavar="DIR", help="put the board in this folder for this run (the folder chosen in Preferences stays as it is)")
    parser.add_argument("--cache", default=None, metavar="DIR", help="use this picture cache folder for this run")
    parser.add_argument("--patents-only", action="store_true", help="no web search: only the drawing sheets of the gun's patents from the app's list (the window's \"Patents only\")")
    parser.add_argument("--per-row", type=int, default=None, metavar="N", help="pictures per row in every section of the board (2-30; default: the saved Preferences choice, 8)")
    parser.add_argument("--layout", choices=("vertical", "horizontal"), default=None, help="board layout: sections top to bottom (vertical) or left to right (horizontal). Default: the saved Preferences choice.")
    parser.add_argument("--video-source", choices=("archives", "youtube"), default="archives", help=argparse.SUPPRESS)  # developer-only: never in the installer
    return parser


def make_provider(name: str):
    """Return (provider, score_fn). score_fn None means the real CLIP classifier."""
    if name == "fixtures":
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        return FixturesProvider(), fixture_scorer()
    if name == "builtin":
        from wrf.providers.builtin import BuiltinProvider

        return BuiltinProvider(), None
    if name == "searxng":
        from wrf.providers.searxng import SearXNGProvider

        return SearXNGProvider(), None
    raise ValueError(f"unknown provider {name!r}")


def board_size_for_space(args, prefs) -> int:
    return args.board if args.board is not None else prefs.board_size


def collect_video_frames(gun: str, provider, progress):
    """DEVELOPER-ONLY `--video-source youtube`: YouTube frames (video_youtube.py, not in the installer). Returns (frame candidates, one-line note).
    Raises with a plain message if the optional pieces are missing."""
    from wrf import config, video

    try:
        from wrf import video_youtube
    except ImportError:
        raise RuntimeError("--video-source youtube is a developer option and is not part of this build") from None
    if not hasattr(provider, "search_videos"):
        raise RuntimeError("--video-source youtube needs a provider with video search (not the offline fixtures)")
    problem = video_youtube.check_extras()
    if problem:
        raise RuntimeError(problem)
    if not video.ffmpeg_available():
        progress("ffmpeg not found; using OpenCV for frame extraction (install ffmpeg for more formats)")
    result = video_youtube.collect(gun, provider, paths.cache_dir() / "video", progress=progress)
    note = f"{result.found} found, {result.downloaded} downloaded, {result.frames} frames kept"
    if result.errors:
        note += f" ({len(result.errors)} failed: {result.errors[0]})"
    return result.candidates, note


def print_report(r: RunReport) -> None:
    print(f"\n{r.gun}: {r.placed} images placed -> {r.out_dir}")
    if funnel.stopped_line(r):
        print("  " + funnel.stopped_line(r).replace("\n", "\n  "))
    if r.bloc:
        where = ", ".join(f"{k} {v}" for k, v in r.queries_by_region.items())
        print(f"  origin: {r.bloc} ({r.origin_source}) | queries by region: {where}")
    print(f"  queries {r.queries} | found {r.found} (skipped small {r.skipped_small})"
          f" | downloaded {r.downloaded} of {r.candidates} (failed {r.download_failed})")
    drops = ", ".join(f"{k} {v}" for k, v in sorted(r.dropped.items())) or "none"
    print(f"  dropped by checks: {drops} | duplicates: {r.duplicates} | wrong gun: {r.wrong_gun}"
          f" | removed by content filter: {r.unsafe} | collages/text: {r.collages}")
    print(f"  blocked: stock/watermark {r.blocked_stock} | airsoft/replica by text {r.blocked_text},"
          f" by image {r.fake_image} | video game/render by text {r.blocked_games},"
          f" by image {r.game_image}")
    if r.expanded_pages or r.wayback:
        print(f"  page expansion: {funnel.expansion_line(r) or 'no page could be read.'}"
              f" {r.expanded_added} new pictures passed the checks; {r.wayback} dead links recovered from the Web Archive")
    if r.video_note:
        print("  " + r.video_note)
    if r.patent_note:
        print("  " + r.patent_note)
    if r.deep:
        print("  Deeper search: about 3x the queries and result pages, 4 source pages per site, slow sites allowed.")
    if r.filters_off:
        print("  " + filters.off_line(r.filters_off)
              + f" (kept: {r.graphic_kept} graphic, {r.blurry_kept} blurry, {r.small_kept} small on the board)")
    if r.learned_queries or r.learned_domains:
        print(f"  learned sites: {r.learned_queries} queried this run, {r.learned_domains} remembered")
    for domain, why in r.learned_blocked.items():
        print(f"  learned-site guard blocked {domain}: {why}")
    print("  " + effort.count_line(r.board_size, r.placed, r.board_cut))
    for note in notices.engine_notices(r.engine_health):
        print("  " + note)
    if funnel.engine_line(r):
        print("  " + funnel.engine_line(r))
    if funnel.originals_line(r):
        print("  " + funnel.originals_line(r))
    if r.upgrade_tried:
        print(f"  full-size originals from source pages: {r.upgraded} of {r.upgrade_tried} usable")
    print("  sections: " + ", ".join(f"{k} {v}" for k, v in r.sections.items()))
    if r.board_cut:
        print(f"  board size {r.board_size}: {r.board_cut} more good images saved in {r.out_dir / 'extra'}")
    for name, (low, mid, high) in r.section_sizes.items():
        print(f"    {name:9} long side px: min {low}, median {mid}, max {high}")
    if r.funnel:
        print("  funnel (images left after each step):")
        paint = "ansi" if sys.stdout.isatty() and not os.environ.get("NO_COLOR") else ""  # colours only on a console that shows them
        for line in funnel.format_lines(r.funnel, paint):
            print("    " + line)
        print("  " + funnel.explain(r.funnel))
    if r.failed:
        print(f"  {len(r.failed)} pictures could not be downloaded: list in {r.failed_path}")
    print("  " + funnel.cache_line(r))
    if r.pur_path:
        print(f"  board: {r.pur_path}")
    elif r.pur_error:
        print(f"  board not written ({r.pur_error}); use the folders in {r.out_dir}")


def _on_ctrl_c(control) -> None:
    """First Ctrl+C asks the run to stop (it writes the board from what it has); a second one ends the program at once."""
    if control.cancelled:
        raise KeyboardInterrupt
    print("  Stopping: finishing what was already found (press Ctrl+C again to quit at once)", flush=True)
    control.cancel("stopped by the user")


def main(argv: list[str] | None = None) -> int:
    from wrf import config

    config.add_bundled_tools_to_path()
    for stream in (sys.stdout, sys.stderr):  # a Windows console (cp1252) must not crash on a Cyrillic or Chinese video title
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    if args.plan_only:  # nothing is searched or written: no instance lock needed
        from wrf import plan_view

        prefs = settings_mod.load()
        print(plan_view.text(args.gun, board_size=args.board if args.board is not None else prefs.board_size, deep=args.deep if args.deep is not None else prefs.deep))
        return 0
    lock = single.InstanceLock()
    if not lock.acquire():  # one copy at a time (window or command line)
        print(single.MESSAGE)
        return 1
    try:
        return _run_cli(args)
    finally:
        lock.release()


def _run_cli(args) -> int:
    from wrf import origin_pick

    choices = origin_pick.choices(args.gun)
    if choices:  # the name is several guns: pick one with --pick N, or the list is shown and nothing runs
        if args.pick is None or not 1 <= args.pick <= len(choices):
            print(f'"{args.gun}" could be more than one gun. Did you mean:')
            for n, c in enumerate(choices, 1):
                print(f"  {n}. {c.text()}")
            print(f'Run again with --pick N, for example: wrf "{args.gun}" --pick 1')
            return 2
        args.gun = choices[args.pick - 1].run_as
        print(f"  searching for: {args.gun}")
    def progress(msg: str) -> None:
        print(f"... {msg}", flush=True)

    try:
        provider, score_fn = make_provider(args.provider)
        prefs = settings_mod.load()
        paths.configure(prefs)  # the folders chosen in Preferences ...
        paths.override(args.output, args.cache, args.layout, args.per_row)  # ... unless this run says otherwise
        low = paths.low_space(paths.output_dir(), board_size_for_space(args, prefs))
        if low:
            print(f"Warning: only {paths.size_text(low[0])} free on the drive of {paths.output_dir()}; this board needs about {paths.size_text(low[1])}. Use --output to pick another folder.", flush=True)
        board_size = args.board if args.board is not None else prefs.board_size
        allow = list(args.allow if args.allow is not None else prefs.allow)
        if args.patents_only and "patents" not in allow:
            allow.append("patents")
        if args.video and "video" not in allow:
            allow.append("video")
        youtube = args.video_source == "youtube"  # developer-only source: its frames come in as extra candidates, the archive step is skipped
        if youtube:
            allow = [a for a in allow if a != "video"]
        deep = args.deep if args.deep is not None else prefs.deep
        for line in notices.warnings(deep, board_size, "video" in allow or youtube):  # the same warnings as the window, once, before the search starts
            print(line, flush=True)
        if deep:
            print(f"  Deeper search is on: about {effort.extra_minutes(board_size)} more minutes", flush=True)
        frames, video_note = [], None
        budget = runctl.LONG_BUDGET if (deep or not board_size) else runctl.NORMAL_BUDGET
        with runctl.running(progress, budget) as control:
            try:
                previous = signal.signal(signal.SIGINT, lambda *_: _on_ctrl_c(control))  # first Ctrl+C: stop cleanly and write what was found
            except ValueError:  # not the main thread (tests): no handler
                previous = None
            try:
                if youtube:
                    frames, video_note = collect_video_frames(args.gun, provider, progress)
                report = run(
                    args.gun,
                    provider,
                    max_images=args.max,
                    board_size=board_size,
                    allow=allow,
                    deep=deep,
                    debug=(args.debug or prefs.debug) and not args.no_debug,
                    saved_pages=args.page,
                    score_fn=score_fn,
                    extra_candidates=frames,
                    video_files=args.video_file or (),
                    patents_only=args.patents_only,
                    progress=progress,
                )
            finally:
                if previous is not None:
                    signal.signal(signal.SIGINT, previous)
    except precheck.NoPatents as exc:  # "Patents only" and the app has none for this gun
        from wrf import pipeline_patents

        print("wrf: " + pipeline_patents.NO_PATENTS.format(gun=exc.name), file=sys.stderr)
        return 4
    except precheck.NotAGun as exc:  # not a gun: say so and offer the close names
        print(f"wrf: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # show a plain message instead of a traceback
        print(f"wrf: {exc}", file=sys.stderr)
        return 1
    print_report(report)
    if video_note:
        print(f"  video: {video_note}")
    if report.pur_path and not launch.open_board(report.pur_path):
        print("  (could not open the board automatically; open the .pur file yourself)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
