"""The update notifier (0.21.1). Never forced, never silent about nothing: at start the app asks ONE small public file (version.json) whether a newer version exists.

A plain GET with the normal User-Agent, a short timeout, no account, key, ID or personal data. Offline, a timeout or any error: nothing is said and the app carries on.
Nothing is downloaded or installed by itself: the answer is only a message and a button that opens the download page in the browser.
The file: {"version": "0.22.0", "date": "2026-11-02", "whats_new": "one line", "url": "https://..."}. Where it lives (VERSION_URL in config.py) is decided before the release.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from wrf import config, version

TIMEOUT = config.UPDATES_TIMEOUT
MAX_BYTES = config.UPDATES_MAX_BYTES


@dataclass(frozen=True)
class Update:
    version: str
    date: str
    whats_new: str
    url: str


def as_tuple(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"\s*v?(\d+)\.(\d+)\.(\d+)\s*", str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def trusted_link(url: str) -> bool:
    """(2026-12-16) A download or changelog link from version.json is only used when it points into the project's own GitHub
    repository (https, github.com, no user name or port): a tampered version.json cannot send users to another site."""
    try:
        parts = urlparse(str(url or "").strip())
        port = parts.port
    except ValueError:
        return False
    repo = urlparse(config.SOURCE_URL).path.rstrip("/").lower()
    path = parts.path.lower()
    return (parts.scheme == "https" and (parts.hostname or "") == "github.com" and port is None and parts.username is None
            and "\\" not in parts.netloc and (path == repo or path.startswith(repo + "/")))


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
    if not trusted_link(url):
        url = ""
    return Update(ver.strip().lstrip("v"), str(data.get("date") or "")[:20], " ".join(str(data.get("whats_new") or "").split())[:200], url)


NOT_SET, OFFLINE_CAUSE, NOT_FOUND, TIMED_OUT, SERVER_ERROR, BAD_ANSWER = "not_set", "offline", "not_found", "timed_out", "server_error", "bad_answer"
CAUSE_TEXT = {  # (0.28) what the update check says when it could not read version.json: the real cause, in plain words
    NOT_SET: "Update check isn't set up in this build.",
    OFFLINE_CAUSE: "Couldn't check for updates: no internet connection.",
    NOT_FOUND: "Couldn't check for updates: the update file was not found on the server (404).",
    TIMED_OUT: "Couldn't check for updates: the server took too long to answer.",
    SERVER_ERROR: "Couldn't check for updates: the server answered with an error.",
    BAD_ANSWER: "Couldn't check for updates: the server's answer was not understood.",
}


def fetch_detailed(url: str | None = None, transport: httpx.BaseTransport | None = None) -> tuple[str | None, str, str]:
    """(the file's text or None, cause, detail): the cause is one of the names above ("" when the text was read), the detail the actual error for the Details line."""
    target = url if url is not None else config.version_url()
    if urlparse(target).scheme not in ("http", "https") or ".invalid" in target:
        return None, NOT_SET, f"no address set ({target})"  # (nothing is asked)
    try:
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=TIMEOUT, follow_redirects=True, transport=transport) as client:
            resp = client.get(target)
            if resp.status_code == 404:
                return None, NOT_FOUND, f"HTTP 404 from {target}"
            resp.raise_for_status()
            return resp.content[:MAX_BYTES].decode("utf-8", errors="replace"), "", ""
    except httpx.TimeoutException as exc:
        return None, TIMED_OUT, f"{type(exc).__name__}: {exc}"
    except httpx.HTTPStatusError as exc:
        return None, SERVER_ERROR, f"HTTP {exc.response.status_code} from {target}"
    except httpx.TransportError as exc:  # no connection, a name that does not resolve ...
        return None, OFFLINE_CAUSE, f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        return None, SERVER_ERROR, f"{type(exc).__name__}: {exc}"


def fetch(url: str | None = None, transport: httpx.BaseTransport | None = None) -> str | None:
    """The file's text, or None for anything that goes wrong (no network, a slow answer, an error page, a big file)."""
    return fetch_detailed(url, transport)[0]


def newer(skipped: str = "", current: str | None = None, raw: str | None = None) -> Update | None:
    """The Update when it is newer than this program and the user did not choose to skip it; else None."""
    text = fetch_detailed()[0] if raw is None else raw
    update = parse(text) if text else None
    have = as_tuple(current or version.version())
    if update is None or have is None or as_tuple(update.version) <= have or update.version == skipped:
        return None
    return update


def message(update: Update) -> str:
    # (2026-11-14) a note that already ends in a full stop ("... its own icon.") does not get a second one
    return f"Version {update.version} is available: {update.whats_new.rstrip('.')}." if update.whats_new else f"Version {update.version} is available."


# ---- the update check window (0.24.1, note Z) ----------------------------------------------------------------------------------------------------------------

DATA_FILE = Path(__file__).parent / "data" / "data_versions.json"
COMPONENTS = (("gun_table", "Gun table"), ("site_list", "Site list"), ("blocklist", "Blocklist"))
UP_TO_DATE, NEW, OFFLINE = "Up to date", "New version available!", "Couldn't check (no connection)"


@dataclass(frozen=True)
class Row:
    component: str
    status: str
    installed: str
    available: str


@dataclass(frozen=True)
class Check:
    rows: tuple
    download_url: str
    changelog_url: str
    whats_new: str
    reached: bool  # False: nothing could be read (offline, a bad file, a slow server)
    cause: str = ""  # why not (the names above; "" when it was read)
    detail: str = ""  # the actual error, for the Details line

    @property
    def problem(self) -> str:
        """The plain sentence for a check that could not read version.json."""
        return CAUSE_TEXT.get(self.cause, "Couldn't check for updates.")

    @property
    def new_anywhere(self) -> bool:
        return any(r.status == NEW for r in self.rows)


def installed_versions() -> dict[str, str]:
    """{"app": "0.24.1", "gun_table": "2026-11-06", ...} of this installation."""
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"app": version.version(), **{key: str(data.get(key, "-")) for key, _ in COMPONENTS}}


def _newer(available: str, installed: str) -> bool:
    a, i = as_tuple(available), as_tuple(installed)
    if a is not None and i is not None:
        return a > i
    return bool(available) and available != "-" and available > installed  # (the data files: dates, YYYY-MM-DD, compare as text)


def compare(raw: str | None, installed: dict[str, str] | None = None, cause: str = "", detail: str = "") -> Check:
    """The window's table from the text of version.json (None / not JSON / no version: every row says it could not check). An older or equal version is "Up to date" (a developer build
    that is ahead of the published file too); a missing data entry in the file means nothing new for that file."""
    have = installed or installed_versions()
    try:
        data = json.loads(raw) if raw else None
        published = str(data["version"]).strip().lstrip("v")
        if as_tuple(published) is None:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        rows = [Row("Weapon Reference Finder", OFFLINE, have["app"], "-")] + [Row(label, OFFLINE, have[key], "-") for key, label in COMPONENTS]
        why = cause or (BAD_ANSWER if raw else OFFLINE_CAUSE)
        return Check(tuple(rows), config.DOWNLOAD_URL, config.CHANGELOG_URL, "", False, why, detail or ("the file is not a version.json" if raw else ""))
    rows = [Row("Weapon Reference Finder", NEW if _newer(published, have["app"]) else UP_TO_DATE, have["app"], published)]
    published_data = data.get("data") if isinstance(data.get("data"), dict) else {}
    for key, label in COMPONENTS:
        avail = str(published_data.get(key) or have[key])
        rows.append(Row(label, NEW if _newer(avail, have[key]) else UP_TO_DATE, have[key], avail))

    def link(name: str, fallback: str) -> str:
        url = str(data.get(name) or "")
        return url if trusted_link(url) else fallback

    return Check(tuple(rows), link("url", config.DOWNLOAD_URL), link("changelog_url", config.CHANGELOG_URL), " ".join(str(data.get("whats_new") or "").split())[:200], True)


def check_now(transport: httpx.BaseTransport | None = None, installed: dict[str, str] | None = None, url: str | None = None) -> Check:
    """One GET of version.json (honest User-Agent, TIMEOUT seconds, nothing sent but the request itself) and the table for it. Never raises."""
    text, cause, detail = fetch_detailed(url=url, transport=transport)
    return compare(text, installed, cause, detail)


def due_today(last: str, today: str) -> bool:
    """The automatic check runs at most once a day."""
    return str(last or "")[:10] != str(today)[:10]
