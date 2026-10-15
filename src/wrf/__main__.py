"""Command line entry: wrf "<gun>" [--provider fixtures|serpapi] [--max N]."""

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wrf",
        description="Find the best reference photos of an exact gun and sort them into a board.",
    )
    parser.add_argument("gun", help='gun name, e.g. "Glock 17 Gen 4"')
    parser.add_argument(
        "--provider",
        choices=["fixtures", "serpapi"],
        default="serpapi",
        help="where candidate images come from (fixtures = offline, no API cost)",
    )
    parser.add_argument("--max", type=int, default=None, help="cap on images to process")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(f"wrf: pipeline not built yet (gun={args.gun!r}, provider={args.provider})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
