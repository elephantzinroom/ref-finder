r"""DEVELOPER-ONLY (0.21.1, item 29): the test panel, run unattended with ONE command.

    python tools\panel.py                      # every gun of the panel, one after another (about 10-13 minutes each), into tests\panel\<version>\<gun>\
    python tools\panel.py --only "Colt 1911,Zastava M70"
    python tools\panel.py --compare-only       # only write the comparison from what is there

Every run uses the same settings as the user's own runs (the Max board; graphic, small, accessories and clean allowed) and a FRESH, EMPTY data folder (WRF_DATA_DIR and
LOCALAPPDATA point to a temporary folder): rejects remembered from earlier runs, the learned sites, the search counter and the slow-down list cannot change the result.
The search pacing of the program stays on. After the runs tests\panel\compare_<old>_vs_<new>.md is written (tools\panel_compare.py).
"""

from __future__ import annotations

import argparse
import ctypes
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

V26 = ["AA-12", "Atchisson Assault Shotgun", "B+T MP 9", "SIG Bravo4", "Vortex UH-1", "steiner cqt", "Mossberg 500", "RPG-7", "M1 Garand", "PPSh-41", "Vortex Zzz-9"]  # (0.26, part D)
V27 = ["Colt 1911", "M1 Garand", "Kar98k", "Mosin", "AK-47", "Mauser C96", "Gatling M1874"]  # (0.27: the Internet Archive add-on on / off)
V27DET = ["M1 Garand", "PPSh-41", "Mossberg 500", "RPG-7", "AK-47"]  # (0.27: the gun-size detector off / on)
V28 = ["TOZ-34", "VSS Vintorez", "EOTech XPS3", "glok 19", "Vortex Zzz-9", "CZ 75 Compact", "CZ 75 (all models)", "FAMAS (all models)", "2 mm Kolibri"]  # (0.28: the fix round after the 0.27 torture test)
V261 = ["AA-12", "SIG Bravo4", "M1 Garand", "AK-47", "Colt 1911"]  # (0.26.1: the reruns and the add-on AA on / off)
GUNS = ["Colt 1911", "SIG MCX Spear", "Zastava M70", "Milkor MGL", "Howa Type 20",  # (the four main fixes first)
        "m7", "SIG Sauer SIG516", "m16", "EOTech EXPS3", "PPSh-41", "SPAS-12", "Glock 17", "AK-74",
        "Taurus PT92", "INSAS", "Daewoo K2", "Howa Type 89", "Lithgow F88", "FEG PA-63", "Pindad SS2", "Canik TP9", "IWI Tavor", "Beretta 92", "Sako TRG", "Vektor R4",
        "Mosin", "Tikka T3x", "Savage 110", "FN SCAR",
        "KS-23", "RShG-2", "Degtyarov RPD", "Saiga-12", "Benelli M3", "Valday PS-320", "RPG-7", "M72 LAW"]  # (0.24.1: the add-on guns V-Y; the 32-entry final list is in FINAL below)
FINAL = ["Glock 19 Gen 5", "SIG MCX Spear", "HK416 A5", "CZ Bren 2", "CZ 75 Compact", "CZ 75 (all models)", "Zastava M19", "Howa Type 20", "IWI Tavor X95", "AK-12", "FN SCAR-H", "Beretta APX",
         "EOTech EXPS3", "Aimpoint CompM4", "Trijicon ACOG TA31", "PSO-1", "SilencerCo Omega 36M", "AKM", "M16A1", "FN FAL", "Vz. 58", "Makarov PM", "Zastava M70",
         "Karabiner 98k", "M1 Garand", "PPSh-41", "MP 40", "Arisaka Type 99", "Lee-Enfield No. 4", "Colt Single Action Army", "Gatling gun (Model 1874)", "Mauser C96"]  # the 32-entry final list (0.25)
RUN_ARGS = ["--board", "0", "--allow", "graphic,small,accessories,clean"]
KEEP = ("_summary.txt", "_debug-log.txt", "_debug.csv", "_sources.csv", "_failed-sites.txt")
TIMEOUT_MINUTES = 90.0


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def peak_mb(handle) -> float:
    """The peak working set (MB) of a finished child process, from its handle (Windows); 0 when it cannot be read."""
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    try:
        c = Counters()
        c.cb = ctypes.sizeof(c)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(handle)), ctypes.byref(c), c.cb)
        return round(c.PeakWorkingSetSize / 1048576, 1) if ok else 0.0
    except Exception:
        return 0.0


def tree_mb(pid: int) -> float:
    """The working set (MB) of a process and all its children together (the run and its picture-check workers), read with PowerShell; 0 when it cannot be read."""
    cmd = (f"$ids=@({pid}); $all=Get-CimInstance Win32_Process; do {{ $n=$all | Where-Object {{ $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId }}; $ids+=$n.ProcessId }} while ($n); "
           "(Get-Process -Id $ids -ErrorAction SilentlyContinue | Measure-Object WorkingSet64 -Sum).Sum / 1MB")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=25).stdout.strip()
        return round(float(out), 1)
    except Exception:
        return 0.0


def make_snapshot() -> Path:
    """A copy of the program as it is NOW (src, config, pyproject.toml; the CLIP models by a folder junction), in a temporary folder: the panel runs from it, so the developer can go on
    editing the working tree for hours without changing the code of the guns that have not run yet."""
    snap = Path(tempfile.mkdtemp(prefix="wrf_snapshot_"))
    shutil.copytree(ROOT / "src", snap / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "config", snap / "config")
    shutil.copy2(ROOT / "pyproject.toml", snap / "pyproject.toml")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(snap / "models"), str(ROOT / "models")], check=True, capture_output=True)
    return snap


def cap_memory(proc, gb: float) -> bool:
    """Put a started process into a Windows job object with a memory cap (JOB_OBJECT_LIMIT_JOB_MEMORY): a run that needs more than `gb` GB in all gets memory errors, so
    "does a Max board fit on a PC with this much RAM" can be answered on any PC. Its children (the picture-check workers) are in the job too. True when it is in place."""
    import ctypes.wintypes as wt

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    try:
        kernel = ctypes.windll.kernel32
        job = kernel.CreateJobObjectW(None, None)
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x200  # JOB_OBJECT_LIMIT_JOB_MEMORY
        info.JobMemoryLimit = int(gb * 1024 ** 3)
        ok = kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # JobObjectExtendedLimitInformation
        ok = ok and kernel.AssignProcessToJobObject(job, ctypes.c_void_p(int(proc._handle)))
        cap_memory.job = job  # (kept alive for the run)
        return bool(ok)
    except Exception:
        return False


def run_one(name: str, dest: Path, python: str, minutes: float, keep_board: bool = False, cap_gb: float = 0.0, snap: Path | None = None, extra_args: list | None = None) -> dict:
    """One real run in a fresh data folder; its debug files are copied to `dest`. Returns {"seconds", "code", "peak_mb", "pur_mb", "note"}."""
    with tempfile.TemporaryDirectory(prefix="wrf_panel_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        env = {**__import__("os").environ, "WRF_DATA_DIR": str(tmp / "data"), "LOCALAPPDATA": str(tmp / "local"), "PYTHONIOENCODING": "utf-8", "WRF_NO_OPEN": "1", "WRF_STACKS_FILE": str(tmp / "stacks.txt"), "WRF_STACKS": "600", **({"PYTHONPATH": str(snap / "src")} if snap else {})}
        (tmp / "data").mkdir()
        out = tmp / "out"
        cmd = [python, "-m", "wrf", name, "--pick", "1", "--debug", "--output", str(out), "--cache", str(tmp / "cache"), *RUN_ARGS, *(extra_args or [])]
        start = time.monotonic()
        log_file = tmp / "console.txt"  # (a FILE, not a pipe: worker processes that outlive a killed run hold a pipe open and used to wedge the panel for hours)
        with open(log_file, "w", encoding="utf-8", errors="replace") as log:
            proc = subprocess.Popen(cmd, cwd=snap or ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            note = ""
            if cap_gb and not cap_memory(proc, cap_gb):
                note = f"(the {cap_gb} GB memory cap could not be set) "
            peak = 0.0
            deadline = time.monotonic() + minutes * 60
            while True:
                try:
                    proc.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    peak = max(peak, tree_mb(proc.pid))
                    if time.monotonic() > deadline:
                        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)  # the run AND its worker processes
                        proc.wait(timeout=30)
                        note = f"stopped after {minutes:.0f} minutes"
                        break
        text = log_file.read_text(encoding="utf-8", errors="replace")
        seconds = round(time.monotonic() - start)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "console.txt").write_text(text or "", encoding="utf-8")
        if (tmp / "stacks.txt").is_file() and (tmp / "stacks.txt").stat().st_size:
            shutil.copy2(tmp / "stacks.txt", dest / "stacks.txt")  # where every thread was, when a run took long (tests/panel is git-ignored)
        pur = 0.0
        for f in out.rglob("*"):
            if f.is_file() and f.name.endswith(KEEP):
                shutil.copy2(f, dest / f.name)
            elif f.suffix == ".pur":
                pur = max(pur, f.stat().st_size / 1048576)
                shutil.copy2(f, dest / f.name)  # (0.26: the board itself is always kept next to the debug files, to open in PureRef; tests/panel is git-ignored)
        return {"seconds": seconds, "code": proc.returncode, "peak_mb": peak, "pur_mb": round(pur, 1), "note": note}


def main(argv=None) -> int:
    from wrf import version

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--list", default="panel", choices=("panel", "final", "v26", "v261", "v27", "v27det", "v28"), help="final = the 32-entry final list of 0.25; v26 = the ten runs of the 0.26 fix round")
    ap.add_argument("--tag", default="", help="a suffix for the output folder (an on / off comparison: --tag off)")
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--minutes", type=float, default=TIMEOUT_MINUTES)
    ap.add_argument("--old", default="0.21.0", help="the version whose files in tests/panel/baseline-<old> are the 'before'")
    ap.add_argument("--compare-only", action="store_true")
    ap.add_argument("--keep-boards", default="", help="guns whose finished board (.pur) is also copied into the panel folder, e.g. \"Colt 1911,SIG MCX Spear\"")
    ap.add_argument("--cap-gb", type=float, default=0.0, help="run every gun inside a Windows job object limited to this many GB of memory (the 6 GB test of a Max board)")
    ap.add_argument("--resume", action="store_true", help="skip the guns that already have a result in run_stats.json")
    args = ap.parse_args(argv)
    new = version.version()
    base = ROOT / "tests" / "panel" / (new + ("-" + args.tag if args.tag else ""))
    chosen = [g for g in (FINAL if args.list == "final" else V26 if args.list == "v26" else V261 if args.list == "v261" else V27 if args.list == "v27" else V27DET if args.list == "v27det" else V28 if args.list == "v28" else GUNS) if not args.only or g.lower() in {x.strip().lower() for x in args.only.split(",")}]
    stats = {}
    if not args.compare_only:
        import json

        done = json.loads((base / "run_stats.json").read_text()) if (base / "run_stats.json").exists() else {}
        snap = make_snapshot()
        keep = {x.strip().lower() for x in args.keep_boards.split(",") if x.strip()}
        for name in chosen:
            if args.resume and name in done:
                continue
            print(f"== {name}", flush=True)
            stats[name] = run_one(name, base / slug(name), args.python, args.minutes, name.lower() in keep, args.cap_gb, snap)
            print("  ", stats[name], flush=True)
            import json

            (base / "run_stats.json").write_text(json.dumps({**(json.loads((base / "run_stats.json").read_text()) if (base / "run_stats.json").exists() else {}), **stats}, indent=1), encoding="utf-8")
    import panel_compare

    print(panel_compare.write(ROOT / "tests" / "panel", args.old, new))
    if not args.compare_only:
        try:
            import os

            os.rmdir(snap / "models")  # (the junction only, never the models themselves)
        except OSError:
            pass
        shutil.rmtree(snap, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
