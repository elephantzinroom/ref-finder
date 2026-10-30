"""DEVELOPER-ONLY (R29): the fixed real-run test panel, run after every batch. Paced real searches (the app's own pacing: 10 a day-hour, nothing is bypassed),
one after the other; every run keeps its debug files (<gun>_<date>_debug.csv, _debug-log.txt, _summary.txt) for the planner to look at.

    python tools/test_panel.py --out C:\\path\\panel_0.18.0            # all 19 runs (about 2-3 hours with the pacing; PL-15 first: the R40 check)
    python tools/test_panel.py --out ... --only "AR-15,Glock 17"       # some of them
    python tools/test_panel.py --out ... --python build\\venv\\Scripts\\python   # another interpreter

Writes <out>/panel_summary.md: per run the pictures placed, the seconds, the sections and the funnel's biggest losses (or the error).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUNS = ["PL-15", "AR-15", "AK-74", "Glock 17", "MP5", "HK G3", "FN FAL", "Mosin", "Kar98k", "SPAS-12", "Kolibri", "M60E4", "RPG-7", "SVD", "CZ 75", "Ak 5", "Walther P99",
        "Vortex UH-1", "PSO-1", "Carl Gustaf", "F2000", "m7", "SIG Sauer SIG516", "m16", "EOTech EXPS3", "ppsh-41",
        "Taurus PT92", "INSAS", "Daewoo K2", "Howa Type 89", "Lithgow F88", "FEG PA-63", "Pindad SS2", "Canik TP9", "IWI Tavor", "Zastava M70", "Beretta 92", "Sako TRG", "Vektor R4", "Colt 1911", "Tikka T3x", "FN SCAR", "Savage 110"]  # (the Batch 16 / 17 country guns at the end)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def run_one(name: str, out: Path, python: str, minutes: float, extra: list[str] | None = None) -> dict:
    folder = out / slug(name)
    folder.mkdir(parents=True, exist_ok=True)
    cmd = [python, "-m", "wrf", name, "--pick", "1", "--debug", "--output", str(folder), "--cache", str(out / "cache"), *(extra or [])]
    start = time.monotonic()
    try:
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=minutes * 60)
        text, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as exc:
        text, code = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""), -1
    (folder / "console.txt").write_text(text, encoding="utf-8")
    placed = re.search(r"(\d+) images placed", text)
    sections = re.search(r"sections: (.*)", text)
    losses = re.search(r"Biggest losses: (.*)", text)
    return {"name": name, "seconds": round(time.monotonic() - start), "code": code, "placed": int(placed.group(1)) if placed else None,
            "sections": sections.group(1).strip() if sections else "", "losses": losses.group(1).strip() if losses else "",
            "error": "" if placed else text.strip().splitlines()[-1][:200] if text.strip() else "no output"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--minutes", type=float, default=25.0, help="time limit of one run")
    ap.add_argument("--run-args", default="", help='extra options for every run, e.g. "--board 0 --allow graphic,small,accessories,clean" (the Max board of the usual window setting)')
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chosen = [g for g in GUNS if not args.only or g.lower() in {x.strip().lower() for x in args.only.split(",")}]
    rows = []
    for name in chosen:
        print(f"== {name}", flush=True)
        row = run_one(name, out, args.python, args.minutes, args.run_args.split())
        rows.append(row)
        print(f"   placed {row['placed']} in {row['seconds']} s {row['error']}", flush=True)
        lines = ["# Test panel", "", "| run | placed | seconds | sections | biggest losses |", "|---|---|---|---|---|"]
        lines += [f"| {r['name']} | {r['placed'] if r['placed'] is not None else 'ERROR: ' + r['error']} | {r['seconds']} | {r['sections']} | {r['losses']} |" for r in rows]
        (out / "panel_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all(r["placed"] is not None for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
