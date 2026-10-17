"""Open the finished board in whatever app owns .pur files (PureRef)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_board(path: Path) -> bool:
    """Ask Windows to open `path`. Returns False (never raises) if nothing could open it."""
    if not Path(path).is_file():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606 - opens the user's own file in its default app
            return True
    except OSError:
        return False
    return False


def open_in_notepad(path: Path) -> bool:
    """Open a text file (failed_downloads.txt) in Notepad. Returns False (never raises) if it could not be opened."""
    if not Path(path).is_file():
        return False
    try:
        if sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(path)])  # noqa: S603, S607 - the user's own list, shown in the standard text editor
            return True
    except OSError:
        return False
    return False
