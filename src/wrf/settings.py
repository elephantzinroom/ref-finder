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
    output_dir: str = ""  # Preferences (F1): where boards go ("" = the default, Documents\WeaponReferenceFinder\output)
    cache_dir: str = ""  # ... and the picture cache ("" = the default, in the app's data folder)
    cache_limit_gb: float = 2.0  # the cache is trimmed to this size at the end of a run, on top of the usual clean-up
    layout: str = "vertical"  # board layout direction (F3): vertical = sections top to bottom, horizontal = left to right
    intro_seen: bool = False  # the one-time first-launch note (where boards go, how big they get) has been shown
    per_row: int = 8  # board layout (R38): pictures per row in every section, both directions

    def clamp(self) -> "Settings":
        size = int(self.board_size)
        self.board_size = 0 if size <= 0 else max(MIN_BOARD_SIZE, min(MAX_BOARD_SIZE, size))
        self.deep = bool(self.deep)
        self.debug = bool(self.debug)
        self.output_dir, self.cache_dir = str(self.output_dir or ""), str(self.cache_dir or "")
        try:
            self.cache_limit_gb = max(0.5, min(100.0, float(self.cache_limit_gb)))
        except (TypeError, ValueError):
            self.cache_limit_gb = 2.0
        self.layout = self.layout if self.layout in ("vertical", "horizontal") else "vertical"
        try:
            self.per_row = max(3, min(20, int(self.per_row)))
        except (TypeError, ValueError):
            self.per_row = 8
        self.intro_seen = bool(self.intro_seen)
        self.allow = [f for f in filters.FILTERS if f in set(self.allow or ())]
        return self


def load(path: Path | None = None) -> Settings:
    """Read settings.json; a missing or damaged file gives the defaults, unknown keys are ignored."""
    try:
        data = json.loads((path or config.SETTINGS_FILE).read_text(encoding="utf-8"))
        allow = data.get("allow", [])
        allow = [str(a) for a in allow] if isinstance(allow, list) else []
        return Settings(board_size=int(data.get("board_size", DEFAULT_BOARD_SIZE)), allow=allow, deep=bool(data.get("deep", False)),
                        debug=bool(data.get("debug", True)), output_dir=str(data.get("output_dir", "")), cache_dir=str(data.get("cache_dir", "")),
                        cache_limit_gb=data.get("cache_limit_gb", 2.0), layout=str(data.get("layout", "vertical")), per_row=data.get("per_row", 8), intro_seen=bool(data.get("intro_seen", False))).clamp()
    except (OSError, ValueError, TypeError, AttributeError):
        return Settings()


def save(settings: Settings, path: Path | None = None) -> None:
    target = path or config.SETTINGS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(settings.clamp())
    data.pop("video_files", None)  # files the user added belong to this session only
    target.write_text(json.dumps(data, indent=1), encoding="utf-8")
