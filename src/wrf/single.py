"""One running copy of the program (window or command line) at a time.

A lock file in the data folder (`instance.lock`) is held while the program runs: the operating system releases it when the program ends,
however it ends (crash, kill), so there is never a stale lock to clear. No accounts, no network: it is a local file only.
The window also listens on a local named pipe so that a second launch can bring the running window to the front (ui_single.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

from wrf import config

MESSAGE = "Weapon Reference Finder is already running"
PIPE_NAME = "WeaponReferenceFinder-window"


def lock_path() -> Path:
    return config.DATA_DIR / "instance.lock"


class InstanceLock:
    def __init__(self, path: Path | None = None):
        self.path = path or lock_path()
        self._fh = None

    def acquire(self) -> bool:
        """True when this process now holds the lock; False when another copy of the program holds it."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(self.path, "a+b")
        except OSError:
            return True  # a read-only data folder must never stop the program from starting
        try:
            fh.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            self._fh.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._fh.close()
        self._fh = None

    def __enter__(self) -> "InstanceLock":
        self.held = self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()
