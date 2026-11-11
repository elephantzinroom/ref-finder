"""Being a polite guest at Wikimedia (0.28, items 7 and 12): its servers answer 429 ("slow down") to a program that asks for many pictures in a row, and the limit is per
connection, ACROSS runs. So:
  * every Commons / Wikipedia picture is asked for as a THUMBNAIL of a standard width (the API gives the address; an original's address is turned into one), one request at a time;
  * a 429 is honoured once (Retry-After, up to 30 s); a second one, or a longer Retry-After, stops Wikimedia for the rest of the run AND for BACKOFF_HOURS hours after it, remembered on disk;
  * a budget of HOUR_CAP requests to Wikimedia per hour, counted across runs;
  * the finish block says it: "Wikimedia asked us to slow down; its pictures were skipped this time."
State: one tiny JSON file in the data folder. Nothing leaves the PC. A read-only folder or a broken file never stops a run."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from wrf import config

BACKOFF_HOURS = 3
HOUR_CAP = 240  # requests to *.wikimedia.org in a rolling hour, all runs together
MAX_RETRY_AFTER = 30.0  # a Retry-After longer than this is not waited for: Wikimedia is left alone instead
THUMB_WIDTH = 1920  # one of the widths Wikimedia lists (fullsize.WIKI_WIDTHS)
NOTE = "Wikimedia asked us to slow down; its pictures were skipped this time."
SKIPPED = "skipped: wikimedia asked us to slow down"
_ORIGINAL = re.compile(r"^(https?://upload\.wikimedia\.org/wikipedia/[a-z]+)/([0-9a-f]/[0-9a-f]{2})/([^/?#]+)$", re.IGNORECASE)


def _file() -> Path:
    return config.DATA_DIR / "wikimedia_state.json"


def _load(now: float) -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return {"blocked_until": float(data.get("blocked_until", 0.0)), "hits": [float(t) for t in data.get("hits", []) if now - float(t) < 3600]}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"blocked_until": 0.0, "hits": []}


def _save(state: dict) -> None:
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        _file().write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def is_wikimedia(host: str) -> bool:
    host = (host or "").lower()
    return host == "wikimedia.org" or host.endswith(".wikimedia.org") or host.endswith(".wikipedia.org")


def allowed(now: float | None = None) -> bool:
    """True when Wikimedia may be asked now: not backing off after a 429 and under the hourly budget."""
    now = time.time() if now is None else now
    state = _load(now)
    return now >= state["blocked_until"] and len(state["hits"]) < HOUR_CAP


def count_request(now: float | None = None) -> None:
    now = time.time() if now is None else now
    state = _load(now)
    state["hits"].append(now)
    _save(state)


def note_429(retry_after: float = 0.0, now: float | None = None) -> None:
    """Wikimedia said "slow down" and a retry did not help: leave it alone for BACKOFF_HOURS hours (or its Retry-After when that is longer), in every run."""
    from wrf import runctl

    now = time.time() if now is None else now
    state = _load(now)
    state["blocked_until"] = now + max(BACKOFF_HOURS * 3600.0, retry_after)
    _save(state)
    runctl.current().wikimedia_slowed = True


def thumbnail(url: str, width: int = THUMB_WIDTH) -> str:
    """upload.wikimedia.org/wikipedia/commons/a/ab/File.jpg -> .../commons/thumb/a/ab/File.jpg/1920px-File.jpg (never for an SVG; any other address stays as it is)."""
    m = _ORIGINAL.match(url or "")
    if not m or m.group(3).lower().endswith((".svg", ".gif")):
        return url
    return f"{m.group(1)}/thumb/{m.group(2)}/{m.group(3)}/{width}px-{m.group(3)}"
