"""Command line entry: wrf "<gun>" [--provider fixtures|searxng] [--max N]."""

import argparse
import sys

from wrf import launch
from wrf.pipeline import RunReport, run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wrf",
        description="Find the best reference photos of an exact gun and sort them into a board.",
    )
    parser.add_argument("gun", help='gun name, e.g. "Glock 17 Gen 4"')
    parser.add_argument(
        "--provider",
        choices=["searxng", "fixtures"],
        default="searxng",
        help="where candidate images come from (fixtures = offline test images, no network)",
    )
    parser.add_argument("--max", type=int, default=None, help="cap on images to process")
    return parser


def make_provider(name: str):
    """Return (provider, score_fn). score_fn None means the real CLIP classifier."""
    if name == "fixtures":
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        return FixturesProvider(), fixture_scorer()
    from wrf.providers.searxng import SearXNGProvider

    return SearXNGProvider(), None


def print_report(r: RunReport) -> None:
    print(f"\n{r.gun}: {r.placed} images placed -> {r.out_dir}")
    print(f"  queries {r.queries} | found {r.found} (skipped small {r.skipped_small})"
          f" | downloaded {r.downloaded} of {r.candidates} (failed {r.download_failed})")
    drops = ", ".join(f"{k} {v}" for k, v in sorted(r.dropped.items())) or "none"
    print(f"  dropped by checks: {drops} | duplicates: {r.duplicates} | wrong gun: {r.wrong_gun}"
          f" | removed by content filter: {r.unsafe} | collages/text: {r.collages}")
    if r.upgrade_tried:
        print(f"  full-size originals from source pages: {r.upgraded} of {r.upgrade_tried} usable")
    print("  sections: " + ", ".join(f"{k} {v}" for k, v in r.sections.items()))
    for name, (low, mid, high) in r.section_sizes.items():
        print(f"    {name:9} long side px: min {low}, median {mid}, max {high}")
    if r.pur_path:
        print(f"  board: {r.pur_path}")
    elif r.pur_error:
        print(f"  board not written ({r.pur_error}); use the folders in {r.out_dir}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        provider, score_fn = make_provider(args.provider)
        report = run(
            args.gun,
            provider,
            max_images=args.max,
            score_fn=score_fn,
            progress=lambda msg: print(f"... {msg}", flush=True),
        )
    except Exception as exc:  # show a plain message instead of a traceback
        print(f"wrf: {exc}", file=sys.stderr)
        return 1
    print_report(report)
    if report.pur_path and not launch.open_board(report.pur_path):
        print("  (could not open the board automatically; open the .pur file yourself)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
