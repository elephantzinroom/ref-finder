"""Open the finished board in whatever app owns .pur files (PureRef), and the failed-downloads list in Notepad.

Other programs are started with a CLEAN environment. The installed program is a frozen Python / Qt application: its start-up sets QT_PLUGIN_PATH,
QT_QPA_PLATFORM_PLUGIN_PATH, PYTHON* variables and puts its own folders on PATH. A program started from it inherits all of that, and PureRef (also a
Qt program) then loads OUR Qt plugins and fails with "no Qt platform plugin could be initialized". `clean_env` removes those variables and the PATH
entries inside the install folder.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

DUPLICATE_SECONDS = 60.0  # the same board is never opened twice within this time (one launch per run)
_PREFIXES = ("QT_", "QML", "PYSIDE", "SHIBOKEN", "PYTHON", "PYI", "_PYI", "_MEIPASS")
_last: dict[str, float] = {}


def _our_folders() -> list[str]:
    folders = []
    for p in (getattr(sys, "_MEIPASS", None), Path(sys.executable).parent if getattr(sys, "frozen", False) else None):
        if p:
            folders.append(os.path.normcase(os.path.abspath(str(p))))
    return folders


def clean_env(env: dict[str, str] | None = None, folders: list[str] | None = None) -> dict[str, str]:
    """A copy of the environment without our Qt / Python variables and without PATH entries inside our install folder."""
    src = dict(os.environ if env is None else env)
    ours = _our_folders() if folders is None else [os.path.normcase(os.path.abspath(f)) for f in folders]
    out = {k: v for k, v in src.items() if not k.upper().startswith(_PREFIXES)}
    for key in list(out):
        if key.upper() == "PATH":
            kept = []
            for entry in out[key].split(os.pathsep):
                norm = os.path.normcase(os.path.abspath(entry)) if entry else ""
                if entry and any(norm == f or norm.startswith(f + os.sep) for f in ours):
                    continue
                kept.append(entry)
            out[key] = os.pathsep.join(kept)
    return out


def _popen(cmd: list[str]) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(cmd, env=clean_env(), creationflags=flags, close_fds=True)  # noqa: S603 - our own fixed command lines


def has_app_for(path: Path) -> bool:
    """Does Windows know an app for this file type? (`start` would otherwise show an 'open with' dialog instead of failing.)"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, Path(path).suffix))
        return True
    except OSError:
        return False


def open_board(path: Path) -> bool:
    """Ask Windows to open `path` in the app that owns it. Returns False (never raises) if nothing could open it. WRF_NO_OPEN=1 (developer tools and the tests) opens nothing."""
    if os.environ.get("WRF_NO_OPEN"):
        return True
    if not Path(path).is_file() or not has_app_for(path):
        return False
    key = os.path.normcase(os.path.abspath(str(path)))
    now = time.monotonic()
    if now - _last.get(key, -1e9) < DUPLICATE_SECONDS:
        return True  # already opened a moment ago: one launch per run
    try:
        if sys.platform == "win32":
            _popen(["cmd.exe", "/c", "start", "", str(path)])  # `start` hands the file to the shell, which launches its app with THIS clean environment
            _last[key] = now
            return True
    except OSError:
        return False
    return False


def open_file(path: Path) -> bool:
    """Open any file in its default app (manuals.html in the browser) with the clean environment. Never raises."""
    if not Path(path).is_file() or sys.platform != "win32":
        return False
    try:
        _popen(["cmd.exe", "/c", "start", "", str(path)])
        return True
    except OSError:
        return False


def open_folder(path: Path) -> bool:
    """Show a folder in Windows Explorer (the Preferences button "Open folder"). Never raises."""
    if not Path(path).is_dir() or sys.platform != "win32":
        return False
    try:
        _popen(["explorer.exe", str(path)])
        return True
    except OSError:
        return False


def open_in_notepad(path: Path) -> bool:
    """Open a text file (failed_downloads.txt) in Notepad. Returns False (never raises) if it could not be opened."""
    if not Path(path).is_file():
        return False
    try:
        if sys.platform == "win32":
            _popen(["notepad.exe", str(path)])  # the user's own list, shown in the standard text editor
            return True
    except OSError:
        return False
    return False


def open_url(url: str) -> bool:
    """Open a web address in the default browser (the About window's links). Only http(s) addresses; never raises."""
    if not url.lower().startswith(("https://", "http://")) or sys.platform != "win32":
        return False
    try:
        _popen(["cmd.exe", "/c", "start", "", url.replace("&", "^&")])
        return True
    except OSError:
        return False
