"""One running copy of the program (window or command line) at a time.

A lock file in the data folder (`instance.lock`) is held while the program runs: the operating system releases it when the program ends,
however it ends (crash, kill), so there is never a stale lock to clear. As a second safety (0.25.1) the holder writes its process number into the file:
if the lock still looks held (a leftover child process kept the file open) but that process is gone, the lock is stale and the new copy simply starts.
No accounts, no network: it is a local file only.
The window also listens on a local named pipe so that a second launch can bring the running window to the front (ui_single.py).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from wrf import config

MESSAGE = "Weapon Reference Finder is already running"
PIPE_NAME = "WeaponReferenceFinder-window"


def lock_path() -> Path:
    return config.DATA_DIR / "instance.lock"


PID_AT = 16  # the process number is written after the locked first byte (a locked byte cannot be read by another process on Windows)


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.GetLastError() == 5  # access denied: it exists
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def holder_pid(path: Path) -> int:
    """Process number the current holder wrote into the lock file; 0 when unknown."""
    try:
        with open(path, "rb") as fh:
            fh.seek(PID_AT)
            return int(fh.read(16).split(b"\x00")[0].strip() or 0)
    except (OSError, ValueError):
        return 0


class InstanceLock:
    def __init__(self, path: Path | None = None):
        self.path = path or lock_path()
        self._fh = None

    def acquire(self) -> bool:
        """True when this process now holds the lock; False when another copy of the program holds it."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            open(self.path, "ab").close()
            fh = open(self.path, "r+b")  # (not append mode: the process number is written at a fixed place)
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
            pid = holder_pid(self.path)
            if pid and pid != os.getpid() and not pid_alive(pid):
                self._fh = fh  # stale: the holder is gone, only a leftover child keeps the file open. Start normally.
                self._write_pid()
                return True
            fh.close()
            return False
        self._fh = fh
        self._write_pid()
        return True

    def _write_pid(self) -> None:
        try:
            self._fh.seek(PID_AT)
            self._fh.write(str(os.getpid()).encode().ljust(16, b"\x00"))
            self._fh.flush()
        except OSError:
            pass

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
