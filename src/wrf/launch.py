"""Open the finished board in whatever app owns .pur files (PureRef)."""

from __future__ import annotations

import os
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
