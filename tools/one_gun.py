r"""DEVELOPER-ONLY: one panel-style run of one gun (Max board, fresh data folder, the stack dumps of a slow run kept).

    python tools\one_gun.py "Zastava M70" [--minutes 40] [--out tests\panel\diag]

Same settings as tools/panel.py, into <out>\<gun>\ (debug files, console.txt and, when the run took long, stacks.txt: where every thread was every 10 minutes)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gun")
    ap.add_argument("--minutes", type=float, default=40.0)
    ap.add_argument("--out", default=str(panel.ROOT / "tests" / "panel" / "diag"))
    args = ap.parse_args()
    snap = panel.make_snapshot()
    try:
        print(panel.run_one(args.gun, Path(args.out) / panel.slug(args.gun), sys.executable, args.minutes, snap=snap))
    finally:
        import os
        import shutil

        try:
            os.rmdir(snap / "models")
        except OSError:
            pass
        shutil.rmtree(snap, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
