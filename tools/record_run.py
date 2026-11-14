r"""DEVELOPER-ONLY: record one real run, replay it offline, and prove that a code change altered no decision (docs/CLEANUP_PLAN.md steps B1 / B2).

    python tools\record_run.py record "SPAS-12"            one LIVE search (ask the user first); everything it receives is saved
    python tools\record_run.py baseline "SPAS-12"          replay it offline and keep the decisions as the baseline
    python tools\record_run.py check "SPAS-12"             replay it offline and compare with the baseline (exit code 1 when anything differs)
    python tools\record_run.py check                       ... every recorded gun, one after the other
    python tools\record_run.py list

Recordings live OUTSIDE git, in the folder named by --dir or WRF_RECORDINGS (default: <home>\wrf-recordings), one folder per gun:
tape\ (the network answers), run.json (the gun, the options, the app version) and baseline.json (the decisions of the first replay).

What is compared: for every picture the 13 verdict columns of the debug table, its final section, kept yes / no, the deciding rule, every score, and the board's sections and ranks.
The baseline is a REPLAY, not the live run: a replay is always fed the same answers at once, so two replays of unchanged code must agree exactly.

A recording run keeps the app's manners: the 10-searches-an-hour counter is the real one, and the site cool-downs and Wikimedia's slow-down state are taken from and
written back to the real data folder. Everything else starts empty (learned sites, cache), in a temporary folder, so every run plans the same queries.
A replay never touches the network: waits are skipped, the time limit is lifted, and a request that is not on the tape fails like a site that does not answer.
CLIP and the text reader run for real on the recorded pictures, so the name gate, the reference match and every picture filter work as in a real run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARRIED = ("site_cooldown.json", "wikimedia_state.json")  # the manners a recording run must not forget


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "gun"


def home(args) -> Path:
    return Path(args.dir or os.environ.get("WRF_RECORDINGS") or Path.home() / "wrf-recordings")


def run_once(gun: str, mode: str, folder: Path, board: int, allow: list[str], deep: bool) -> tuple[dict, list[str], str]:
    """One run in this process, in a fresh data folder. Returns (its decisions, the requests replay could not answer, the name it searched for)."""
    work = Path(tempfile.mkdtemp(prefix=f"wrf_{mode}_"))
    data = work / "data"
    data.mkdir()
    if mode == "record":
        for name in CARRIED:
            if (ROOT / name).is_file():
                shutil.copy2(ROOT / name, data / name)
    os.environ.update({"WRF_DATA_DIR": str(data), "WRF_IN_PROCESS": "1", "WRF_NO_OPEN": "1", "PYTHONIOENCODING": "utf-8"})
    if mode == "replay":
        os.environ["WRF_NO_PACING"] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import replay_tape

    tape = replay_tape.Tape(folder / "tape")
    replay_tape.install(mode, tape)
    try:
        from wrf import connectivity, origin_pick, paths, runctl
        from wrf.run_setup import make_provider
        from wrf.pipeline import run

        if mode == "replay":
            _no_waiting(runctl, connectivity)
        picked = origin_pick.choices(gun)
        searched = picked[0].run_as if picked else gun  # a name that is several guns: the first choice, every time
        paths.override(str(work / "out"), str(work / "cache"))
        provider, _ = make_provider("builtin")
        options = dict(board_size=board, allow=list(allow), deep=deep, debug=True)
        if mode == "record":
            options["pacing_path"] = ROOT / "searches.json"  # the real counter of the 10-an-hour rule
        run(searched, provider, progress=lambda m: print(f"... {m}", flush=True), **options)
        debug = sorted((work / "out").rglob("*_debug.csv"))
        sources = sorted((work / "out").rglob("*_sources.csv"))
        if not debug:
            raise SystemExit("the run wrote no debug table: nothing to compare")
        result = replay_tape.decisions(debug[-1], sources[-1] if sources else None)
        return result, list(tape.misses), searched
    finally:
        replay_tape.uninstall()
        if mode == "record":
            for name in CARRIED:
                if (data / name).is_file():
                    shutil.copy2(data / name, ROOT / name)
        shutil.rmtree(work, ignore_errors=True)


def _no_waiting(runctl, connectivity) -> None:
    """Replay: nothing to be polite to, nothing to wait for, no clock that could end the run early, and the PC's own connection does not matter."""
    import asyncio
    import time

    def sleep(self, seconds: float, what: str = "") -> bool:
        return not self._cancel.is_set()

    async def asleep(self, seconds: float, what: str = "") -> bool:
        await asyncio.sleep(0)
        return not self._cancel.is_set()

    runctl.RunControl.sleep, runctl.RunControl.asleep = sleep, asleep
    runctl.budget_for = lambda deep: 10 ** 7
    time.sleep = lambda seconds: None
    connectivity.check_start = lambda: None
    connectivity.offline_now = lambda: False


def cmd_record(args) -> int:
    folder = home(args) / slug(args.gun)
    if (folder / "tape" / "tape.jsonl").is_file() and not args.again:
        print(f"{args.gun} is already recorded in {folder}. Use --again to record it anew (the old tape and baseline are deleted).")
        return 2
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    _, _, searched = run_once(args.gun, "record", folder, args.board, args.allow, args.deep)
    from wrf import version

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    (folder / "run.json").write_text(json.dumps({"gun": args.gun, "searched": searched, "board": args.board, "allow": args.allow, "deep": args.deep,
                                                 "version": version.version(), "commit": commit}, indent=1), encoding="utf-8")
    print(f"recorded {args.gun} into {folder}. Next: python tools\\record_run.py baseline \"{args.gun}\"")
    return 0


def _replay(folder: Path) -> tuple[dict, list[str]]:
    meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    result, misses, _ = run_once(meta["gun"], "replay", folder, meta["board"], meta["allow"], meta["deep"])
    return result, misses


def cmd_baseline(args) -> int:
    folder = home(args) / slug(args.gun)
    result, misses = _replay(folder)
    (folder / "baseline.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    kept = sum(1 for p in result["pictures"].values() if p["final"]["kept"] not in ("", "no"))  # "board" or "extra (over the board size)"
    print(f"baseline of {args.gun}: {len(result['pictures'])} pictures seen, {kept} kept, {len(result['board'])} listed in sources.csv; {len(misses)} requests were not on the tape")
    return 0


def cmd_check(args) -> int:
    if not args.gun:  # every recorded gun, each in its own process (a run leaves state behind in the process)
        bad = 0
        for folder in sorted(p for p in home(args).iterdir() if (p / "baseline.json").is_file()):
            gun = json.loads((folder / "run.json").read_text(encoding="utf-8"))["gun"]
            code = subprocess.run([sys.executable, __file__, "check", gun, "--dir", str(home(args))], cwd=ROOT).returncode
            bad += code != 0
        print("every recorded gun is unchanged" if not bad else f"{bad} recorded guns changed")
        return 1 if bad else 0
    folder = home(args) / slug(args.gun)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import replay_tape

    old = json.loads((folder / "baseline.json").read_text(encoding="utf-8"))
    new, _ = _replay(folder)
    diff = replay_tape.compare(old, new)
    if not diff:
        print(f"UNCHANGED {args.gun}: {len(new['pictures'])} pictures, every decision, score and board place as in the baseline")
        return 0
    print(f"CHANGED {args.gun}: {len(diff)} differences")
    for line in diff[:args.show]:
        print("  " + line)
    if len(diff) > args.show:
        print(f"  ... and {len(diff) - args.show} more (--show N)")
    return 1


def cmd_list(args) -> int:
    root = home(args)
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if (folder / "run.json").is_file():
            meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
            print(f"{meta['gun']:28s} version {meta.get('version', '?'):8s} board {meta['board']:4d}  baseline: {'yes' if (folder / 'baseline.json').is_file() else 'NO'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("record", "baseline", "check", "list"))
    ap.add_argument("gun", nargs="?", default="")
    ap.add_argument("--dir", default="", help="the recordings folder (default: WRF_RECORDINGS, else <home>\\wrf-recordings)")
    ap.add_argument("--board", type=int, default=60)
    ap.add_argument("--allow", nargs="*", default=[], help="filters switched off for the recorded run")
    ap.add_argument("--deep", action="store_true")
    ap.add_argument("--again", action="store_true", help="record: replace an existing recording")
    ap.add_argument("--show", type=int, default=40, help="check: how many differences to print")
    args = ap.parse_args(argv)
    if args.command in ("record", "baseline") and not args.gun:
        ap.error(f"{args.command} needs a gun name")
    return {"record": cmd_record, "baseline": cmd_baseline, "check": cmd_check, "list": cmd_list}[args.command](args)


if __name__ == "__main__":
    # Python orders a set of words differently in every process unless the hash seed is fixed. The app has rules that take "the first
    # other gun named" from such a set, so the NAME in a drop reason could differ between two replays (the decision never did). Every
    # run of this tool therefore starts itself again with a fixed seed.
    if os.environ.get("PYTHONHASHSEED") != "0":
        raise SystemExit(subprocess.run([sys.executable, *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}).returncode)
    raise SystemExit(main())
