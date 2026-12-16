r"""DEVELOPER-ONLY (0.22, note K): the smallest search budget with the best yield.

    python tools\query_budget.py run   [--only "CZ 75,Sako TRG"]   # step 1: every test gun with the full Deeper pool of queries (60), into tests\panel\query_budget\pool\<gun>\
    python tools\query_budget.py plan                              # steps 2-3: per query pattern its unique board pictures and seconds; greedy cover; writes docs\QUERY_BUDGET.md
                                                                   #            and src\wrf\data\query_plan.json ("cut": the patterns a normal / Max run leaves out)
    python tools\query_budget.py max-old / max-new [--only ...]    # step 4: the same guns at Max with the plan before / after (tests\panel\query_budget\max_old | max_new)
    python tools\query_budget.py report                            # the table: board size, full-size share, sections, time: pool vs old Max vs new Max -> docs\QUERY_BUDGET.md

A pattern is the kind of a query without the gun's name (regions_base.query_pattern). A board picture counts as COVERED by a pattern when that pattern found it first or also returned
it (debug.csv columns query_pattern and also_found_by); its UNIQUE pictures are the ones nothing else found. The greedy cover picks patterns by unique-and-new pictures per second until
COVER (92 %) of the pool's board is covered; the plain query is always in. Everything else is cut from the normal and Max plan; the Deeper search keeps the whole pool.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

GUNS = ["CZ 75", "Zastava M70", "Sako TRG", "Beretta 92", "Howa Type 20", "Vektor R4", "FAMAS", "Steyr AUG", "Glock 17", "M16"]
BASE = ROOT / "tests" / "panel" / "query_budget"
COVER = 0.975  # of the board pictures the CURRENT Max plan's query groups cover in the pool (0.92 would cut two thirds of the Max queries)
PLAN_FILE = ROOT / "src" / "wrf" / "data" / "query_plan.json"
REPORT = ROOT / "build" / "QUERY_BUDGET.md"
MODES = {"pool": ["--deep"], "max_old": [], "max_api": [], "max_new": []}
FLAGS = {"max_api": "commons_categories,met_api"}  # the on / off comparison of the API sources: same plan as max_old, the two flags on


def read_run(folder: Path) -> tuple[list[dict], list[tuple[str, int, float]]]:
    """(the debug.csv rows, [(pattern, results, seconds)] of every query of the run)."""
    csvs = sorted(folder.glob("*_debug.csv"))
    logs = sorted(folder.glob("*_debug-log.txt"))
    rows = list(csv.DictReader(open(csvs[-1], encoding="utf-8-sig", newline=""))) if csvs else []
    times = []
    if logs:
        for line in open(logs[-1], encoding="utf-8-sig", errors="replace"):
            m = re.search(r"query-time\t(.*?)\t(\d+)\t([\d.]+)\s*$", line)
            if m:
                times.append((m.group(1), int(m.group(2)), float(m.group(3))))
    return rows, times


def analyse(pool: Path) -> dict:
    """Per pattern: {"first": pictures it found first, "board_first", "unique": board pictures only it found, "covers": set of (gun, url) board pictures, "seconds", "queries"}."""
    stats: dict[str, dict] = defaultdict(lambda: {"first": 0, "board_first": 0, "unique": 0, "covers": set(), "seconds": 0.0, "queries": 0})
    board_items: set[tuple[str, str]] = set()
    for gun_dir in sorted(p for p in pool.iterdir() if p.is_dir()):
        rows, times = read_run(gun_dir)
        for pattern, _n, sec in times:
            stats[pattern]["seconds"] += sec
            stats[pattern]["queries"] += 1
        for r in rows:
            pat = r.get("query_pattern") or ""
            if not pat:
                continue
            others = [x.strip() for x in (r.get("also_found_by") or "").split(";") if x.strip()]
            stats[pat]["first"] += 1
            if r.get("kept") == "board":
                item = (gun_dir.name, r["image_url"])
                board_items.add(item)
                stats[pat]["board_first"] += 1
                stats[pat]["covers"].add(item)
                for o in others:
                    stats[o]["covers"].add(item)
                if not others:
                    stats[pat]["unique"] += 1
    return {"stats": stats, "board": board_items}


def greedy(stats: dict, board: set, cover: float = COVER) -> list[str]:
    """The patterns picked, in order: the plain query first, then the most newly covered board pictures per second, until `cover` of the board is covered."""
    chosen = [p for p in stats if p.startswith("plain|")]
    covered = set().union(*(stats[p]["covers"] for p in chosen)) if chosen else set()
    left = {p for p in stats if p not in chosen}
    need = cover * len(board)
    while len(covered) < need and left:
        best = max(left, key=lambda p: (len(stats[p]["covers"] - covered) / max(stats[p]["seconds"], 1.0), len(stats[p]["covers"])))
        if not stats[best]["covers"] - covered:
            break
        chosen.append(best)
        covered |= stats[best]["covers"]
        left.discard(best)
    return chosen


def groups(stats: dict) -> dict:
    """The pool's patterns merged into the plan's groups (regions_base.coarse_pattern): their pictures, seconds and queries."""
    from wrf.regions_base import coarse_pattern

    merged: dict = {}
    for p, s in stats.items():
        m = merged.setdefault(coarse_pattern(p), {"first": 0, "board_first": 0, "unique": 0, "covers": set(), "seconds": 0.0, "queries": 0})
        m["first"] += s["first"]
        m["board_first"] += s["board_first"]
        m["unique"] += s["unique"]
        m["covers"] |= s["covers"]
        m["seconds"] += s["seconds"]
        m["queries"] += s["queries"]
    return merged


def max_plan_groups() -> set:
    """The groups the CURRENT Max plan asks (from the old-Max runs' query-time lines); the cut list only ever names these."""
    from wrf.regions_base import coarse_pattern

    out = set()
    for g in (BASE / "max_old").iterdir() if (BASE / "max_old").is_dir() else []:
        if g.is_dir():
            out |= {coarse_pattern(p) for p, _n, _s in read_run(g)[1]}
    return out


def write_plan() -> str:
    got = analyse(BASE / "pool")
    stats = groups(got["stats"])
    asked = max_plan_groups() or set(stats)
    stats = {p: s for p, s in stats.items() if p in asked}
    board = set().union(*(s["covers"] for s in stats.values())) if stats else set()
    chosen = greedy(stats, board)
    cut = sorted(p for p in stats if p not in chosen and stats[p]["queries"])
    PLAN_FILE.write_text(json.dumps({"_about": "tools/query_budget.py: the patterns a normal / Max run leaves out (the Deeper search keeps them)", "cover": COVER, "cut": cut}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = ["# Query budget (0.22, note K)", "", f"Test guns: {', '.join(sorted(p.name for p in (BASE / 'pool').iterdir() if p.is_dir()))}. Pool: the Deeper plan (60 queries) per gun; board pictures in all: {len(board)}.", "",
             f"Greedy cover to {COVER:.0%}: {len(chosen)} of {len(stats)} patterns kept.", "", "| pattern | queries | seconds | first | board (first) | unique on board | covers | kept |", "|---|---|---|---|---|---|---|---|"]
    for p, s in sorted(stats.items(), key=lambda kv: -len(kv[1]["covers"])):
        lines.append(f"| `{p}` | {s['queries']} | {s['seconds']:.0f} | {s['first']} | {s['board_first']} | {s['unique']} | {len(s['covers'])} | {'yes' if p in chosen else 'CUT'} |")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"{len(chosen)} kept, {len(cut)} cut, covering {len(set().union(*(stats[p]['covers'] for p in chosen)))} of {len(board)} board pictures"


def summarise(folder: Path) -> dict:
    rows, times = read_run(folder)
    board = [r for r in rows if r.get("kept") == "board"]
    full = sum(1 for r in board if int(float(r.get("s_width") or 0)) >= 1200 or int(float(r.get("s_height") or 0)) >= 1200)
    summary = next(iter(sorted(folder.glob("*_summary.txt"))), None)
    total = re.search(r"\(total (\d+) s\)", summary.read_text(encoding="utf-8", errors="replace")) if summary else None
    sections: dict[str, int] = defaultdict(int)
    for r in board:
        sections[r["final_section"]] += 1
    return {"board": len(board), "full": full, "queries": len(times), "seconds": int(total.group(1)) if total else None, "sections": dict(sections)}


def write_comparison() -> str:
    lines = ["", "## Step 4: the same guns with the full pool, the old Max and the new Max", "", "| gun | mode | queries | board | full-size (>= 1200 px) | seconds | sections |", "|---|---|---|---|---|---|---|"]
    for gun in GUNS:
        slug = re.sub(r"[^a-z0-9]+", "-", gun.lower()).strip("-")
        for mode in ("pool", "max_old", "max_api", "max_new"):
            d = BASE / mode / slug
            if d.is_dir():
                s = summarise(d)
                lines.append(f"| {gun} | {mode} | {s['queries']} | {s['board']} | {s['full']} | {s['seconds']} | {', '.join(f'{k} {v}' for k, v in sorted(s['sections'].items()))} |")
    text = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    text = text.split("\n## Step 4")[0].rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    return str(REPORT)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["run", "plan", "max-old", "max-api", "max-new", "report"])
    ap.add_argument("--only", default="")
    ap.add_argument("--minutes", type=float, default=60.0)
    args = ap.parse_args(argv)
    chosen = [g for g in GUNS if not args.only or g.lower() in {x.strip().lower() for x in args.only.split(",")}]
    if args.step == "plan":
        print(write_plan())
        return 0
    if args.step == "report":
        print(write_comparison())
        return 0
    import panel

    mode = {"run": "pool", "max-old": "max_old", "max-api": "max_api", "max-new": "max_new"}[args.step]
    if mode in FLAGS:
        import os

        os.environ["WRF_FLAGS"] = FLAGS[mode]
    snap = panel.make_snapshot()
    for gun in chosen:
        print("==", mode, gun, flush=True)
        stats = panel.run_one(gun, BASE / mode / panel.slug(gun), sys.executable, args.minutes, snap=snap, extra_args=MODES[mode])
        print("  ", stats, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
