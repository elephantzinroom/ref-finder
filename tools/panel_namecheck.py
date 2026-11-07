r"""DEVELOPER-ONLY (0.24.2): the quality side of a panel comparison - per gun, for the pictures that ARE ON the board (debug.csv rows with kept = board):

  board size, share whose own text (title, page address, file name) names the gun, pictures whose text names ANOTHER gun (rival), pictures the blocklist would call airsoft / game /
  toy ... today, pictures with no name at all from a mainstream-looking host.

    python tools/panel_namecheck.py <old version> <new version> [--gun "Colt 1911,..."]

Writes nothing; prints a table, with a mark where the new run has MORE rival / airsoft / no-name pictures than the old one."""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wrf import blocklist, rivals  # noqa: E402
from wrf.models import Candidate  # noqa: E402


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def stats(folder: Path, gun: str) -> dict | None:
    files = sorted(folder.glob("*_debug.csv"))
    if not files:
        return None
    keys = rivals.naming_keys(gun)
    bl = blocklist.load()
    n = named = rival = fake = nameless = 0
    with open(files[-1], encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("kept") != "board":
                continue
            n += 1
            c = Candidate(r["image_url"], r.get("page_url") or None, r.get("domain") or "", None, None, r.get("provider") or "", title=r.get("title") or "")
            text = rivals.candidate_text(c)
            is_named = rivals.names_ours(text, keys)
            named += is_named
            if not is_named and rivals.names_other_gun(text, gun):
                rival += 1
            if blocklist.check(c, bl):
                fake += 1
            if not is_named and not (c.title or "").strip():
                nameless += 1
    return {"board": n, "named": named, "rival": rival, "airsoft_game_toy": fake, "no title": nameless}


def main() -> int:
    args = sys.argv[1:]
    only = set()
    if "--gun" in args:
        i = args.index("--gun")
        only = {g.strip().lower() for g in args[i + 1].split(",")}
        del args[i:i + 2]
    old, new = args[0], args[1]
    import panel  # tools/panel.py: the GUN lists

    guns = [g for g in dict.fromkeys(panel.GUNS + panel.FINAL) if not only or g.lower() in only]
    print(f"| gun | board old -> new | named old -> new | rival old -> new | airsoft/game/toy old -> new | no title old -> new |")
    print("|---|---|---|---|---|---|")
    for g in guns:
        a, b = stats(ROOT / "tests" / "panel" / old / slug(g), g), stats(ROOT / "tests" / "panel" / new / slug(g), g)
        if not b:
            continue
        cell = lambda k: f"{a[k] if a else '-'} -> {b[k]}"  # noqa: E731
        worse = "" if not a else " **!**" if (b["rival"] > a["rival"] + 1 or b["airsoft_game_toy"] > a["airsoft_game_toy"] + 1 or b["no title"] > a["no title"] + 3 or b["board"] < 0.85 * a["board"]) else ""
        print(f"| {g} | {cell('board')}{worse} | {cell('named')} | {cell('rival')} | {cell('airsoft_game_toy')} | {cell('no title')} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
