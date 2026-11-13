"""Search pacing (W2): more than 10 searches in an hour make the next one wait, so the search engines do not block the connection.

Every search that starts is written to searches.json in the data folder with its weight (a normal search 1, a Deeper search 3). Before a search starts,
the weight of the searches of the last hour plus its own must be 10 or less; if not, the search waits until enough of the old ones are an hour old, says
so in plain words ("the next search will start in N minutes") and can be stopped with Stop while it waits. Nothing is sent to anyone: the file only
lives on this computer. WRF_NO_PACING=1 switches it off for developer test runs.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from wrf import config, notices, runctl

LIMIT = config.PACING_LIMIT
WINDOW = config.PACING_WINDOW
DEEP_WEIGHT = config.PACING_DEEP_WEIGHT


def weight(deep: bool) -> int:
    return DEEP_WEIGHT if deep else 1


def _load(path: Path, now: float) -> list[list[float]]:
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        return [[float(t), float(w)] for t, w in rows if now - float(t) < WINDOW]
    except (OSError, ValueError, TypeError):
        return []


def wait_seconds(entries: list[list[float]], new_weight: float, now: float) -> float:
    """How long until `new_weight` fits into the hour (0 = now)."""
    total = sum(w for _, w in entries)
    if total + new_weight <= LIMIT:
        return 0.0
    for t, w in sorted(entries):  # the oldest ones age out first
        total -= w
        if total + new_weight <= LIMIT:
            return max(1.0, t + WINDOW - now)
    return 0.0


def pace(deep: bool, progress: Callable[[str], None] | None = None, path: Path | None = None, now: Callable[[], float] = time.time) -> float:
    """Wait if needed (and say so), then record this search. Returns the seconds waited."""
    if os.environ.get("WRF_NO_PACING"):
        return 0.0
    path = path or config.DATA_DIR / "searches.json"
    w = weight(deep)
    entries = _load(path, now())
    wait = wait_seconds(entries, w, now())
    left = wait
    while left > 0:  # the notice says how long is left and is repeated every few seconds (the window's status line); Stop ends the wait
        if progress:
            progress(notices.pacing_message(left))
        if not runctl.current().sleep(min(5.0, left)):
            return wait - left  # stopped while waiting: nothing is recorded, no search is made
        left -= 5.0
    t = now()
    entries = _load(path, t) + [[t, float(w)]]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(entries), encoding="utf-8")
    except OSError:
        pass  # a read-only folder never stops a search
    return wait
