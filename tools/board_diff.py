r"""DEVELOPER-ONLY (0.24.3): which pictures of the OLD board are not on the NEW board of the same gun, and why (the new run's drop reason, or "not found again in this run").

    python tools/board_diff.py <old version> <new version> "<gun>" [--limit 40]
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")


def rows(version: str, gun: str) -> list[dict]:
    folder = ROOT / "tests" / "panel" / version / re.sub(r"[^a-z0-9]+", "-", gun.lower()).strip("-")
    with open(sorted(folder.glob("*_debug.csv"))[-1], encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    old, new, gun = sys.argv[1], sys.argv[2], sys.argv[3]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 40
    a, b = rows(old, gun), rows(new, gun)
    now = {r["image_url"]: r for r in b}
    on_new = {u for u, r in now.items() if r["kept"] == "board"}
    lost = [r for r in a if r["kept"] == "board" and r["image_url"] not in on_new]
    why = Counter()
    shown = []
    for r in lost:
        n = now.get(r["image_url"])
        reason = "not found again in this run" if n is None else next((n[k] for k in ("v_stock", "v_airsoft", "v_game", "v_safety", "v_name_rival", "v_gate", "v_type", "v_accessory", "v_blur", "v_size", "v_dedupe", "v_cut") if n.get(k, "").startswith("DROP")), (n.get("deciding_rule") or "not placed")[:80])
        why[reason[:70]] += 1
        shown.append((reason[:80], r["title"][:55], r["domain"]))
    print(f"{gun}: {len(lost)} pictures of the {old} board are not on the {new} board; why:")
    for reason, n in why.most_common(12):
        print(f"  {n:4} {reason}")
    for row in shown[:limit]:
        print("   ", row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
