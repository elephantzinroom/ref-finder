"""The update notifier (0.21.1). Never forced, never silent about nothing: at start the app asks ONE small public file (version.json) whether a newer version exists.

A plain GET with the normal User-Agent, a short timeout, no account, key, ID or personal data. Offline, a timeout or any error: nothing is said and the app carries on.
Nothing is downloaded or installed by itself: the answer is a prompt, and only a click on Install downloads the installer (2026-12-16).
The file: {"version": "0.22.0", "date": "2026-11-02", "whats_new": "one line", "url": "https://...", "installer": "https://github.com/.../X.exe",
"sha256": "...", "signature": "..."}. Install is offered only when the file is signed with the owner's key (Ed25519, like KeePass signs its version
file), the installer link points into the project's GitHub repository, and the downloaded file has exactly the SHA-256 the signed file names.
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
    installer: str = ""  # (2026-12-16) the installer's link, only from a signed file ("" = no Install button)
    sha256: str = ""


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
    installer, sha = installer_of(data)
    return Update(ver.strip().lstrip("v"), str(data.get("date") or "")[:20], " ".join(str(data.get("whats_new") or "").split())[:200], url, installer, sha)


# (2026-12-16) the public half of the owner's update key; the private half is on the owner's PC only (tools/sign_update.py)
PUBLIC_KEY = "4936806fa7a3a0bfbf154cfd41eabf5d13f7de04948b316910a95d1067096c17"


def signed_bytes(data: dict) -> bytes:
    """What the signature covers: every field but the signature, as compact JSON with sorted keys."""
    rest = {k: v for k, v in data.items() if k != "signature"}
    return json.dumps(rest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signed(data: dict, public_key: str | None = None) -> bool:
    from wrf import ed25519

    try:
        sig = bytes.fromhex(str(data.get("signature") or ""))
        key = bytes.fromhex(public_key or PUBLIC_KEY)
    except ValueError:
        return False
    return ed25519.verify(key, signed_bytes(data), sig)


def installer_of(data: dict, public_key: str | None = None) -> tuple[str, str]:
    """(installer link, sha256), or ("", "") unless the file is signed with the owner's key, the link is a .exe in the project's GitHub
    repository and the sha256 is 64 hex digits."""
    url = str(data.get("installer") or "").strip()
    sha = str(data.get("sha256") or "").strip().lower()
    if not (trusted_link(url) and urlparse(url).path.lower().endswith(".exe") and re.fullmatch(r"[0-9a-f]{64}", sha) and signed(data, public_key)):
        return "", ""
    return url, sha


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
    installer: str = ""  # (2026-12-16) see installer_of
    sha256: str = ""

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

    installer, sha = installer_of(data)
    return Check(tuple(rows), link("url", config.DOWNLOAD_URL), link("changelog_url", config.CHANGELOG_URL), " ".join(str(data.get("whats_new") or "").split())[:200], True,
                 installer=installer, sha256=sha)


def check_now(transport: httpx.BaseTransport | None = None, installed: dict[str, str] | None = None, url: str | None = None) -> Check:
    """One GET of version.json (honest User-Agent, TIMEOUT seconds, nothing sent but the request itself) and the table for it. Never raises."""
    text, cause, detail = fetch_detailed(url=url, transport=transport)
    return compare(text, installed, cause, detail)


def due_today(last: str, today: str) -> bool:
    """(Until 2026-12-16 the automatic check ran at most once a day; it now runs at every start, like KeePass.)"""
    return str(last or "")[:10] != str(today)[:10]


# ---- Install (2026-12-16): download the installer, check it, start it --------------------------------------------------------------------------------------------

DOWNLOAD_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")  # GitHub's release downloads redirect to these
INSTALLER_MAX_BYTES = 1_500_000_000  # the installer is about 400 MB; anything over this is not downloaded


class InstallFailed(Exception):
    """Its text is the plain sentence the window shows."""


class Cancelled(Exception):
    pass


def can_install(executable: str | None = None, frozen: bool | None = None) -> bool:
    """True for an installed copy: the packaged app with the installer's uninstaller beside it. The portable zip and a copy run from the
    source code have nothing to install over, so they keep the download page."""
    import sys

    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        return False
    folder = Path(executable or sys.executable).parent
    return any(folder.glob("unins*.exe"))


def download_installer(url: str, sha256: str, folder: Path, progress=None, cancelled=None, transport: httpx.BaseTransport | None = None) -> Path:
    """The installer saved in `folder` once its SHA-256 matches; anything else raises InstallFailed (nothing is left behind) or Cancelled.
    progress(done_bytes, total_bytes or 0) is called while it downloads; cancelled() -> True stops it."""
    import hashlib

    if not trusted_link(url) or not re.fullmatch(r"[0-9a-f]{64}", sha256 or ""):
        raise InstallFailed("The update notice has no usable installer link.")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(urlparse(url).path).name) or "update.exe"
    folder.mkdir(parents=True, exist_ok=True)
    target, part = folder / name, folder / (name + ".part")
    digest, done = hashlib.sha256(), 0
    try:
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True, transport=transport) as client:
            with client.stream("GET", url) as resp:
                if (resp.url.host or "") not in DOWNLOAD_HOSTS:
                    raise InstallFailed("The installer link went to an unexpected site, so nothing was downloaded.")
                if resp.status_code != 200:
                    raise InstallFailed(f"Couldn't download the update: the server answered with an error (HTTP {resp.status_code}).")
                total = int(resp.headers.get("content-length") or 0)
                if total > INSTALLER_MAX_BYTES:
                    raise InstallFailed("The update is larger than expected, so it was not downloaded.")
                with open(part, "wb") as out:
                    for chunk in resp.iter_bytes(1 << 20):
                        if cancelled is not None and cancelled():
                            raise Cancelled()
                        done += len(chunk)
                        if done > INSTALLER_MAX_BYTES:
                            raise InstallFailed("The update is larger than expected, so it was not downloaded.")
                        digest.update(chunk)
                        out.write(chunk)
                        if progress is not None:
                            progress(done, total)
        if digest.hexdigest() != sha256:
            raise InstallFailed("The downloaded update did not match the published file, so it was deleted and not installed.")
        target.unlink(missing_ok=True)
        part.replace(target)
        return target
    except httpx.TimeoutException:
        raise InstallFailed("Couldn't download the update: the server took too long to answer.") from None
    except httpx.TransportError:
        raise InstallFailed("Couldn't download the update: no internet connection.") from None
    finally:
        part.unlink(missing_ok=True)


def installer_command(installer: Path) -> list[str]:
    """Inno Setup without questions but with its progress window; /FROMAPP=1 makes the installer start the new version when it is done."""
    return [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/FROMAPP=1"]


def start_installer(installer: Path) -> None:
    """Start the installer on its own: it outlives this program, which closes right after."""
    import subprocess

    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(installer_command(installer), close_fds=True, creationflags=flags)
