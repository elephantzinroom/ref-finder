"""The one version number (V0): it lives in pyproject.toml and is read from there by everything else.

A source checkout reads pyproject.toml itself. The installed app has no pyproject.toml: tools/build_installer.py copies the number and the build
date into data/version.json before PyInstaller runs, and the app reads that. 0.x.0 is raised at each batch end, the last number is for fixes in
between; 1.0.0 is reserved for the first release.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

NAME = "Weapon Reference Finder"
DATA_FILE = Path(__file__).parent / "data" / "version.json"
PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _from_pyproject() -> str | None:
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', PYPROJECT.read_text(encoding="utf-8"), re.MULTILINE)
    except OSError:
        return None
    return m.group(1) if m else None


def _bundled() -> dict:
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def version() -> str:
    """"0.8.0": pyproject.toml in a checkout, the file written at build time in the installed app."""
    return _from_pyproject() or _bundled().get("version") or "0.0.0"


def built() -> str:
    """The build date of the installed app ("2026-10-24"); "development" in a checkout that was never built."""
    return _bundled().get("built") or "development"


def title() -> str:
    return f"{NAME} {version()}"


def line() -> str:
    """One line for Details and the run summary."""
    return f"{NAME} {version()} (built {built()})"
