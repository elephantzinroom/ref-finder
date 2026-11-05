"""DEVELOPER-ONLY (0.21.2): after a run ends in every way it can end, no python / WRF process of that run may be left.

    python tools/leftover_check.py [normal] [stop] [crash] [closed]       (no argument: all four)
    python tools/leftover_check.py ... --exe "C:\\Path\\WeaponReferenceFinder.exe"    the INSTALLED program (its --selftest) instead of the source

Each scenario starts the run as its own process, samples the whole process tree under it while it runs, ends it the way the scenario says and then lists the sampled processes that are
still alive after 15 seconds (Get-Process by id + start time). Other python processes on the PC (a repro run, the user's app) are never looked at or touched.
  normal  the run ends by itself       stop  Stop pressed / cancelled 4 s in       crash  the worker dies like a native crash 3 s in (restarted)
  closed  the run's program is killed (taskkill /F: what closing the window or a crash of the app looks like) about 3 s in"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = """
import sys, json, time, threading
from pathlib import Path
from wrf import supervised, runctl
if __name__ == "__main__":
    scen, out = sys.argv[1], Path(sys.argv[2])
    ctl = runctl.RunControl(3600) if hasattr(runctl, "RunControl") else None
    if scen == "stop":
        threading.Timer(4, lambda: ctl.cancel("stopped by the user")).start()
    opts = {"board_size": 10, "output_root": out / "o", "cache_dir": out / "c"}
    try:
        r = supervised.run("Glock 17", "fixtures", opts, lambda m: print(m, flush=True), control=ctl)
        print("RESULT ok", getattr(r, "partial", None), getattr(r, "restart_seconds", None), flush=True)
    except Exception as e:
        print("RESULT raised", type(e).__name__, e, flush=True)
"""


def tree(pid: int) -> dict[int, str]:
    """{pid: creation time} of a process and all its descendants."""
    cmd = (f"$ids=@({pid}); $all=Get-CimInstance Win32_Process; do {{ $n=$all | Where-Object {{ $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId }}; $ids+=$n.ProcessId }} while ($n); "
           "$all | Where-Object { $ids -contains $_.ProcessId } | ForEach-Object { \"$($_.ProcessId)|$($_.CreationDate.ToString('o'))|$($_.Name)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return {}
    res = {}
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 3 and parts[0].isdigit():
            res[int(parts[0])] = parts[1] + "|" + parts[2]
    return res


def alive(procs: dict[int, str]) -> list[str]:
    """The sampled processes that still exist (same id AND same start time)."""
    ids = ",".join(str(p) for p in procs) or "0"
    cmd = f"Get-CimInstance Win32_Process -Filter \"{' OR '.join(f'ProcessId={p}' for p in procs) or 'ProcessId=0'}\" | ForEach-Object {{ \"$($_.ProcessId)|$($_.CreationDate.ToString('o'))|$($_.Name)\" }}"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30).stdout
    left = []
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 3 and parts[0].isdigit() and procs.get(int(parts[0])) == parts[1] + "|" + parts[2]:
            left.append(f"{parts[0]} {parts[2]}")
    return left


def scenario(name: str, exe: str | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="wrf_left_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        env = {**os.environ, "WRF_NO_OPEN": "1", "WRF_NO_PACING": "1", "WRF_DATA_DIR": str(tmp / "data"), "LOCALAPPDATA": str(tmp / "local"), "PYTHONIOENCODING": "utf-8"}
        env.pop("WRF_IN_PROCESS", None)
        if name == "crash":
            env.update(WRF_TEST_CRASH="1", WRF_TEST_CRASH_AFTER="3")
        if exe:
            cmd = [exe, "--selftest", "Glock 17", "--out", str(tmp / "result.json")]
            if name == "stop":
                cmd += ["--selftest-stop", "4"]
        else:
            (tmp / "scn.py").write_text(SCRIPT, encoding="utf-8")
            cmd = [sys.executable, str(tmp / "scn.py"), name, str(tmp)]
            env["PYTHONPATH"] = str(ROOT / "src")
        log = open(tmp / "console.txt", "w", encoding="utf-8")
        started = time.monotonic()
        proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, cwd=tmp)
        seen: dict[int, str] = {}
        killed = False
        while proc.poll() is None and time.monotonic() - started < 600:
            seen.update(tree(proc.pid))
            if name == "closed" and not killed and time.monotonic() - started > 2.5 and len(seen) >= 4:
                subprocess.run(["taskkill", "/F", "/PID", str(proc.pid)], capture_output=True)  # (the program only, NOT its children: they must go because the program went)
                killed = True
            time.sleep(1)
        ended = round(time.monotonic() - started, 1)
        if proc.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        time.sleep(15)
        log.close()
        left = alive(seen)
        text = (tmp / "console.txt").read_text(encoding="utf-8", errors="replace")
        result = (tmp / "result.json").read_text(encoding="utf-8") if (tmp / "result.json").is_file() else ""
        for line in left:
            pid = int(line.split()[0])
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)  # (only processes this scenario started)
        return {"scenario": name, "seconds": ended, "processes_seen": len(seen), "left_running": left, "last_lines": [l for l in text.splitlines() if l.strip()][-3:], "result": result[:300]}


def main() -> int:
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        i = args.index("--exe")
        exe = args[i + 1]
        del args[i:i + 2]
    names = args or ["normal", "stop", "crash", "closed"]
    bad = 0
    for n in names:
        r = scenario(n, exe)
        print(json.dumps(r, indent=1), flush=True)
        bad += bool(r["left_running"])
    print("LEFTOVERS" if bad else "NO PROCESS LEFT", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
