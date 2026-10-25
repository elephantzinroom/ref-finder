"""The few things the user can change, remembered in a local file (settings.json, gitignored).

Deliberate exceptions to "no options" (DECISIONS 2026-10-16): the board-size slider and, later,
the three switchable filters (filters.py). Nothing here is a credential or personal information.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from wrf import config, filters

DEFAULT_BOARD_SIZE = 60
MIN_BOARD_SIZE = 10
MAX_BOARD_SIZE = 1000  # 0 = Max (everything that passes the filters)


@dataclass
class Settings:
    board_size: int = DEFAULT_BOARD_SIZE  # images on the board; the rest go to the "extra" folder
    allow: list[str] = field(default_factory=list)  # filters switched OFF (filters.FILTERS); all on by default
    deep: bool = False  # Deeper search (effort.py): about 3x the searching, slower sites allowed; off by default
    debug: bool = True  # also write debug.csv and debug_log.txt next to the board (trace.py); on during testing
    video_files: list[str] = field(default_factory=list)  # the user's own video files added in this window session (never saved)

    def clamp(self) -> "Settings":
        size = int(self.board_size)
        self.board_size = 0 if size <= 0 else max(MIN_BOARD_SIZE, min(MAX_BOARD_SIZE, size))
        self.deep = bool(self.deep)
        self.debug = bool(self.debug)
        self.allow = [f for f in filters.FILTERS if f in set(self.allow or ())]
        return self


def load(path: Path | None = None) -> Settings:
    """Read settings.json; a missing or damaged file gives the defaults, unknown keys are ignored."""
    try:
        data = json.loads((path or config.SETTINGS_FILE).read_text(encoding="utf-8"))
        allow = data.get("allow", [])
        allow = [str(a) for a in allow] if isinstance(allow, list) else []
        return Settings(board_size=int(data.get("board_size", DEFAULT_BOARD_SIZE)), allow=allow, deep=bool(data.get("deep", False)),
                        debug=bool(data.get("debug", True))).clamp()
    except (OSError, ValueError, TypeError, AttributeError):
        return Settings()


def save(settings: Settings, path: Path | None = None) -> None:
    target = path or config.SETTINGS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(settings.clamp())
    data.pop("video_files", None)  # files the user added belong to this session only
    target.write_text(json.dumps(data, indent=1), encoding="utf-8")
