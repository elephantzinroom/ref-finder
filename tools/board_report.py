r"""DEVELOPER-ONLY (0.24.2): what is on the board of one panel run, from its debug.csv: counts per section, the funnel line from the summary, and the board pictures whose own text names
NOT our gun (the ones to look at), with title, host, section and the rule that placed them. Also, for pictures NOT placed although right_gun passed, the deciding text.

    python tools/board_report.py <version> "<gun>" [--unnamed N]
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wrf import rivals  # noqa: E402
from wrf.models import Candidate  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    version, gun = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[sys.argv.index("--unnamed") + 1]) if "--unnamed" in sys.argv else 40
    folder = ROOT / "tests" / "panel" / version / re.sub(r"[^a-z0-9]+", "-", gun.lower()).strip("-")
    keys = rivals.naming_keys(gun)
    board, unplaced_high, unnamed = Counter(), [], []
    with open(sorted(folder.glob("*_debug.csv"))[-1], encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            c = Candidate(r["image_url"], r.get("page_url") or None, r.get("domain") or "", None, None, r.get("provider") or "", title=r.get("title") or "")
            if r.get("kept") == "board":
                board[r["final_section"]] += 1
                if not rivals.names_ours(rivals.candidate_text(c), keys):
                    unnamed.append((r["final_section"], c.title[:60], c.domain, r.get("provider"), (r.get("deciding_rule") or "")[:70]))
            elif r.get("kept") == "no" and r.get("s_right_gun"):
                try:
                    if float(r["s_right_gun"]) >= 0.3:
                        unplaced_high.append((r["s_right_gun"], c.title[:50], c.domain, (r.get("deciding_rule") or "")[:140]))
                except ValueError:
                    pass
    print(f"{gun}: board {sum(board.values())}  {dict(board)}")
    summary = next(iter(sorted(folder.glob("*_summary.txt"))[-1:]), None)
    if summary:
        for line in summary.read_text(encoding="utf-8", errors="replace").splitlines():
            if "on the board" in line or line.startswith("Time:"):
                print("  summary:", line[:200])
    print(f"unnamed pictures on the board: {len(unnamed)}")
    for row in unnamed[:limit]:
        print("  ", row)
    print(f"not placed although right_gun >= 0.3: {len(unplaced_high)} (first 15)")
    for row in sorted(unplaced_high, reverse=True)[:15]:
        print("  ", row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
