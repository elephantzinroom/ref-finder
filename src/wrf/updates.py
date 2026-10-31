"""The update notifier (0.21.1). Never forced, never silent about nothing: at start the app asks ONE small public file (version.json) whether a newer version exists.

A plain GET with the normal User-Agent, a short timeout, no account, key, ID or personal data. Offline, a timeout or any error: nothing is said and the app carries on.
Nothing is downloaded or installed by itself: the answer is only a message and a button that opens the download page in the browser.
The file: {"version": "0.22.0", "date": "2026-11-02", "whats_new": "one line", "url": "https://..."}. Where it lives (VERSION_URL in config.py) is decided before the release.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from wrf import config, version

TIMEOUT = 4.0
MAX_BYTES = 8192


@dataclass(frozen=True)
class Update:
    version: str
    date: str
    whats_new: str
    url: str


def as_tuple(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"\s*v?(\d+)\.(\d+)\.(\d+)\s*", str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def parse(raw: str) -> Update | None:
    """The Update in the file's text, or None when it is not a well-formed version.json."""
    try:
        data = json.loads(raw)
        ver = str(data["version"])
    except (ValueError, KeyError, TypeError):
        return None
    if as_tuple(ver) is None:
        return None
    url = str(data.get("url") or "")
    if urlparse(url).scheme not in ("http", "https"):
        url = ""
    return Update(ver.strip().lstrip("v"), str(data.get("date") or "")[:20], " ".join(str(data.get("whats_new") or "").split())[:200], url)


def fetch(url: str | None = None, transport: httpx.BaseTransport | None = None) -> str | None:
    """The file's text, or None for anything that goes wrong (no network, a slow answer, an error page, a big file)."""
    target = url if url is not None else config.VERSION_URL
    if urlparse(target).scheme not in ("http", "https") or ".invalid" in target:
        return None  # (no address set yet: nothing is asked)
    try:
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=TIMEOUT, follow_redirects=True, transport=transport) as client:
            resp = client.get(target)
            resp.raise_for_status()
            return resp.content[:MAX_BYTES].decode("utf-8", errors="replace")
    except Exception:
        return None


def newer(skipped: str = "", current: str | None = None, raw: str | None = None) -> Update | None:
    """The Update when it is newer than this program and the user did not choose to skip it; else None."""
    text = fetch() if raw is None else raw
    update = parse(text) if text else None
    have = as_tuple(current or version.version())
    if update is None or have is None or as_tuple(update.version) <= have or update.version == skipped:
        return None
    return update


def message(update: Update) -> str:
    return f"Version {update.version} is available: {update.whats_new}." if update.whats_new else f"Version {update.version} is available."
