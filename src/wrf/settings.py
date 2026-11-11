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
PATENT_MODES = ("both", "photos", "only")
MIN_CACHE_MB = 100
MAX_CACHE_MB = 102_400  # 100 GB (1 GB = 1024 MB)
MAX_BOARD_SIZE = 1000  # 0 = Max (everything that passes the filters)


@dataclass
class Settings:
    board_size: int = DEFAULT_BOARD_SIZE  # images on the board; the rest go to the "extra" folder
    allow: list[str] = field(default_factory=list)  # filters switched OFF (filters.FILTERS); all on by default
    deep: bool = False  # Deeper search (effort.py): about 3x the searching, slower sites allowed; off by default
    debug: bool = True  # also write debug.csv and debug_log.txt next to the board (trace.py); on during testing
    output_dir: str = ""  # Preferences (F1): where boards go ("" = the default, Documents\WeaponReferenceFinder\output)
    cache_dir: str = ""  # ... and the picture cache ("" = the default, in the app's data folder)
    cache_limit_mb: int = 2048  # the cache is trimmed to this size at the end of a run, on top of the usual clean-up (R34: stored in MB)
    cache_unit: str = "GB"  # the unit the user chose for the limit and every size shown (MB or GB)
    layout: str = "vertical"  # board layout direction (F3): vertical = sections top to bottom, horizontal = left to right
    intro_seen: bool = False  # the one-time first-launch note (where boards go, how big they get) has been shown
    per_row: int = 8  # board layout (R38): pictures per row in every section, both directions
    history: list = field(default_factory=list)  # R31: the time of the last finished runs (eta.py), for "about 8-12 min left"
    pdf: str = "save"  # R27 "PDF manuals": "save" = save PDFs and link them, "link" = link only, do not save
    check_updates: bool = True  # ask for a newer version at start (updates.py); the checkbox in Preferences
    last_update_check: str = ""  # the day (YYYY-MM-DD) of the last automatic update check: at most one a day
    skipped_version: str = ""  # "Skip this version": the version the user does not want to hear about again
    searxng_on: bool = False  # (0.27, Advanced) use a SearXNG the user has set up as an extra engine next to the built-in search
    searxng_url: str = "http://localhost:8888"  # ... and where it answers (an address on the user's own computer by default)
    advanced_warned: bool = False  # the warning before the Advanced page has been confirmed once
    patents: str = "both"  # R21 search mode: "both" = Photos + patents, "photos" = Photos only, "only" = Patents only

    def clamp(self) -> "Settings":
        size = int(self.board_size)
        self.board_size = 0 if size <= 0 else max(MIN_BOARD_SIZE, min(MAX_BOARD_SIZE, size))
        self.deep = bool(self.deep)
        self.debug = bool(self.debug)
        self.output_dir, self.cache_dir = str(self.output_dir or ""), str(self.cache_dir or "")
        try:
            self.cache_limit_mb = max(MIN_CACHE_MB, min(MAX_CACHE_MB, int(round(float(self.cache_limit_mb)))))
        except (TypeError, ValueError):
            self.cache_limit_mb = 2048
        self.cache_unit = self.cache_unit if self.cache_unit in ("MB", "GB") else "GB"
        self.layout = self.layout if self.layout in ("vertical", "horizontal") else "vertical"
        try:
            self.per_row = max(2, min(30, int(self.per_row)))
        except (TypeError, ValueError):
            self.per_row = 8
        self.intro_seen = bool(self.intro_seen)
        self.check_updates = bool(self.check_updates)
        self.skipped_version = str(self.skipped_version or "")
        self.last_update_check = str(self.last_update_check or "")[:10]
        self.history = [h for h in (self.history if isinstance(self.history, list) else []) if isinstance(h, dict)][-12:]
        self.pdf = self.pdf if self.pdf in ("save", "link") else "save"
        self.patents = self.patents if self.patents in PATENT_MODES else "both"
        self.searxng_on, self.advanced_warned = bool(self.searxng_on), bool(self.advanced_warned)
        self.searxng_url = str(self.searxng_url or "").strip()[:200] or "http://localhost:8888"
        self.allow = [f for f in filters.FILTERS if f in set(self.allow or ())]
        return self


def _limit_mb(data: dict):
    """The cache limit in MB; settings of 0.19 and older keep it in GB (`cache_limit_gb`). Anything unreadable gives the default (clamp does the range)."""
    try:
        return data["cache_limit_mb"] if "cache_limit_mb" in data else float(data.get("cache_limit_gb", 2.0)) * 1024
    except (TypeError, ValueError):
        return 2048


def load(path: Path | None = None) -> Settings:
    """Read settings.json; a missing or damaged file gives the defaults, unknown keys are ignored."""
    try:
        data = json.loads((path or config.SETTINGS_FILE).read_text(encoding="utf-8"))
        allow = data.get("allow", [])
        allow = [str(a) for a in allow] if isinstance(allow, list) else []
        return Settings(board_size=int(data.get("board_size", DEFAULT_BOARD_SIZE)), allow=allow, deep=bool(data.get("deep", False)),
                        debug=bool(data.get("debug", True)), output_dir=str(data.get("output_dir", "")), cache_dir=str(data.get("cache_dir", "")),
                        cache_limit_mb=_limit_mb(data),
                        cache_unit=str(data.get("cache_unit", "GB")), layout=str(data.get("layout", "vertical")), per_row=data.get("per_row", 8), intro_seen=bool(data.get("intro_seen", False)), patents=str(data.get("patents", "both")), check_updates=bool(data.get("check_updates", True)), skipped_version=str(data.get("skipped_version", "")), last_update_check=str(data.get("last_update_check", "")), history=data.get("history", []), pdf=str(data.get("pdf", "save")),
                        searxng_on=bool(data.get("searxng_on", False)), searxng_url=str(data.get("searxng_url", "")), advanced_warned=bool(data.get("advanced_warned", False))).clamp()  # (0.28) these three were saved but never read back: SearXNG was never used and the warning came every time
    except (OSError, ValueError, TypeError, AttributeError):
        return Settings()


def save(settings: Settings, path: Path | None = None) -> None:
    target = path or config.SETTINGS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(settings.clamp())
    target.write_text(json.dumps(data, indent=1), encoding="utf-8")
