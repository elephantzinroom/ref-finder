"""Where boards and the cache live (F1): ONE place that says which folder is used, so every module asks here instead of config.

Order of choice: a command-line override for this run (--output / --cache), then the folder chosen in Preferences (settings.json), then the default
(config.OUTPUT_DIR, config.CACHE_DIR). Nothing is read from disk here: the window and the command line call `configure(prefs)` once, a plain library
call (tests, tools) gets the defaults.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from wrf import config

MB = 1024 * 1024  # 1 MB (and 1 GB = 1024 MB everywhere in the app: the unit box of Preferences converts with 1024)
DEFAULT_LIMIT_MB = 2048
MB_PER_PICTURE = 2.9  # a 60-picture board is about 170 MB (copies in the section folders, the extra folder and the .pur file)
_chosen = {"output": "", "cache": "", "limit_mb": DEFAULT_LIMIT_MB, "unit": "GB", "layout": "vertical", "per_row": 8}
_override = {"output": "", "cache": "", "layout": "", "per_row": 0}


def configure(prefs) -> None:
    """Use the folders and the cache limit of the user's settings (settings.Settings)."""
    _chosen["output"], _chosen["cache"] = str(getattr(prefs, "output_dir", "") or ""), str(getattr(prefs, "cache_dir", "") or "")
    _chosen["limit_mb"] = float(getattr(prefs, "cache_limit_mb", DEFAULT_LIMIT_MB) or DEFAULT_LIMIT_MB)
    _chosen["unit"] = getattr(prefs, "cache_unit", "GB") if getattr(prefs, "cache_unit", "GB") in ("MB", "GB") else "GB"
    _chosen["layout"] = getattr(prefs, "layout", "vertical") or "vertical"
    _chosen["per_row"] = int(getattr(prefs, "per_row", 8) or 8)


def override(output: str | None = None, cache: str | None = None, layout: str | None = None, per_row: int | None = None) -> None:
    """For this run only (--output, --cache, --layout, --per-row); nothing is saved."""
    _override["output"], _override["cache"], _override["layout"] = str(output or ""), str(cache or ""), str(layout or "")
    _override["per_row"] = int(per_row or 0)


def reset() -> None:
    """Back to the defaults (tests)."""
    configure(None)
    override()


def output_dir() -> Path:
    return Path(_override["output"] or _chosen["output"] or config.OUTPUT_DIR)


def cache_dir() -> Path:
    return Path(_override["cache"] or _chosen["cache"] or config.CACHE_DIR)


def layout_direction() -> str:
    """"vertical" (sections top to bottom, the default) or "horizontal" (sections as columns, left to right)."""
    return _override["layout"] or _chosen["layout"]


def per_row() -> int:
    """Pictures per row in every section of the board (R38; 3..20)."""
    return max(2, min(30, _override["per_row"] or _chosen["per_row"]))


def cache_limit_bytes() -> int:
    return int(_chosen["limit_mb"] * MB)


def unit() -> str:
    """The unit the user chose for sizes (R34): "MB" or "GB"."""
    return _chosen["unit"]


def size_text(mb: float, in_unit: str | None = None) -> str:
    """"1.5 GB" or "1500 MB": every size the app shows uses the unit chosen in Preferences."""
    return f"{mb / 1024:.1f} GB" if (in_unit or unit()) == "GB" else f"{mb:.0f} MB"


def board_count(folder: Path) -> int:
    """How many boards (one folder per gun) the output folder holds."""
    try:
        return sum(1 for f in Path(folder).iterdir() if f.is_dir() and any(f.iterdir()))
    except OSError:
        return 0


def writable(folder: Path) -> bool:
    """The folder can be created and written to."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder):
            pass
        return True
    except OSError:
        return False


def free_mb(folder: Path) -> float | None:
    """Free space (MB) on the drive of `folder` (a folder that does not exist yet: its nearest existing parent), or None when it cannot be read."""
    probe = Path(folder)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free / MB
    except OSError:
        return None


def board_estimate_mb(count: int) -> float:
    """About how big a board of `count` pictures gets on disk (0 = Max: counted as 300)."""
    return (count or 300) * MB_PER_PICTURE


def low_space(folder: Path, count: int) -> tuple[float, float] | None:
    """(free MB, needed MB) when the drive of `folder` has less free than the board needs (with a 20% margin), else None."""
    probe = folder
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free / MB
    except OSError:
        return None
    need = board_estimate_mb(count) * 1.2
    return (free, need) if free < need else None


def folder_size_mb(folder: Path) -> float:
    total = 0
    for dirpath, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total / MB


def move_contents(old: Path, new: Path) -> int:
    """Move everything inside `old` into `new` (existing names are kept, not overwritten); returns how many items moved."""
    moved = 0
    if not old.is_dir() or old.resolve() == new.resolve():
        return 0
    new.mkdir(parents=True, exist_ok=True)
    for item in old.iterdir():
        target = new / item.name
        if target.exists():
            continue
        try:
            shutil.move(str(item), str(target))
            moved += 1
        except OSError:
            pass
    return moved
