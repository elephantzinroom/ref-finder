"""Developer helper: install a built installer silently into a folder, with a log, a time limit and a clear verdict.

    python tools/install_silent.py dist/installer/WeaponReferenceFinder-Setup-0.17.2.exe --dir C:\\some\\folder [--log setup.log] [--minutes 10]

Why it exists: from Git Bash `/VERYSILENT` is rewritten to `C:/Program Files/Git/VERYSILENT` (a path), the installer then does not see the flag, opens its
wizard and waits for a click forever (the "hang" of the 0.17.2 test install). This script passes the flags without any shell in between. A running copy in the
target folder is closed by the installer itself (CloseApplications=force in packaging/wrf.iss).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("installer")
    ap.add_argument("--dir", required=True, help="install into this folder")
    ap.add_argument("--log", default=None, help="Inno Setup log file (default: next to the folder)")
    ap.add_argument("--minutes", type=float, default=10.0, help="give up after this long (the installer is ended)")
    args = ap.parse_args(argv)
    log = Path(args.log) if args.log else Path(args.dir).with_name(Path(args.dir).name + "-setup.log")
    cmd = [str(Path(args.installer).resolve()), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={Path(args.dir).resolve()}", f"/LOG={log.resolve()}"]
    start = time.monotonic()
    try:
        code = subprocess.run(cmd, timeout=args.minutes * 60).returncode
    except subprocess.TimeoutExpired:
        print(f"the installer did not finish in {args.minutes:g} minutes (log: {log})", file=sys.stderr)
        return 2
    print(f"installer exit code {code} after {time.monotonic() - start:.0f} s (log: {log})")
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
