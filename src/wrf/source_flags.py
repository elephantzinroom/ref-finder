"""The internal source switches (data/sources.json, note M): one place says which new sources and query styles are on. With a flag off the program behaves as before.

`enabled("commons_categories")`. WRF_FLAGS=a,b (on) or WRF_FLAGS=-a (off) overrides the file for one run: for the on / off panel comparisons, never a user setting."""

from __future__ import annotations

import json
import os
from pathlib import Path

FILE = Path(__file__).parent / "data" / "sources.json"


def _file() -> dict:
    try:
        return {k: bool(v) for k, v in json.loads(FILE.read_text(encoding="utf-8")).get("flags", {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def enabled(name: str) -> bool:
    flags = _file()
    for part in (os.environ.get("WRF_FLAGS") or "").split(","):
        part = part.strip()
        if part.startswith("-"):
            flags[part[1:]] = False
        elif part:
            flags[part] = True
    return bool(flags.get(name, False))
