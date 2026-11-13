"""A site that answers "slow down" (HTTP 429 or 503) twice is left alone for the rest of the run and for 24 hours after it (R25).

One tiny JSON file in the data folder ({host: time it may be asked again}); nothing leaves the PC. A read-only folder or a broken file never stops a run.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from wrf import config

HOURS = config.COOLDOWN_HOURS
SLOW_DOWN = (429, 503)  # the answers that mean "too many requests / come back later"
WHY = "asked us to slow down twice (HTTP 429 / 503): left alone for 24 hours"


def _path() -> Path:
    return config.DATA_DIR / "site_cooldown.json"


def _load(now: float) -> dict[str, float]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return {str(h): float(t) for h, t in data.items() if float(t) > now}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def active(now: float | None = None) -> set[str]:
    """The hosts that must not be asked now."""
    return set(_load(time.time() if now is None else now))


def remember(host: str, now: float | None = None) -> None:
    """Leave `host` alone for HOURS hours."""
    now = time.time() if now is None else now
    data = _load(now)
    data[host.lower()] = now + HOURS * 3600
    try:
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
