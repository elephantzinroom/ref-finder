"""The Advanced page's questions about a SearXNG the user has already set up (0.27): is Docker or Podman there, is there a SearXNG container, does the address answer, does it speak JSON.

Nothing is shipped, downloaded or installed here. The only things this module ever does: look for the `docker` / `podman` program, ask it to LIST containers, start an
EXISTING stopped SearXNG container (`start`, never `run` / `pull` / `create`), and send one search to the address the user gave (a SearXNG on their own computer).
Every call has a short time limit and every failure is an answer, never an exception.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from wrf import config

DEFAULT_URL = "http://localhost:8888"
TOOL_TIMEOUT = config.SEARXNG_CHECK_TOOL_TIMEOUT
PROBE_TIMEOUT = config.SEARXNG_CHECK_PROBE_TIMEOUT
JSON_LINE = "formats: [html, json]"  # what settings.yml needs under `search:` (the line the page lets the user copy)

# connection answers
OK, NOT_RUNNING, NO_JSON, BAD_ADDRESS = "ok", "not running", "no json", "bad address"


@dataclass
class Container:
    name: str
    running: bool


@dataclass
class Status:
    tool: str = ""  # "docker" / "podman" / "" (neither found)
    containers: list[Container] = field(default_factory=list)  # SearXNG containers (any state)
    connection: str = NOT_RUNNING  # OK | NOT_RUNNING | NO_JSON | BAD_ADDRESS
    url: str = DEFAULT_URL

    @property
    def stopped(self) -> list[Container]:
        return [c for c in self.containers if not c.running]


def find_tool(which=shutil.which) -> str:
    """"docker" or "podman" when the program is on this computer, else "" (docker first)."""
    for name in ("docker", "podman"):
        if which(name):
            return name
    return ""


def _run(args: list[str]) -> str | None:
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=TOOL_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def list_containers(tool: str, run=_run) -> list[Container]:
    """The containers (any state) whose image or name says SearXNG. Only `ps` is asked."""
    out = run([tool, "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.State}}"]) if tool else None
    found = []
    for line in (out or "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and "searxng" in f"{parts[0]} {parts[1]}".lower():
            found.append(Container(parts[0], parts[2].strip().lower() == "running"))
    return found


def start_container(tool: str, name: str, run=_run) -> bool:
    """Start an EXISTING container by name (`<tool> start <name>`). Nothing is created, pulled or installed."""
    if not tool or not name or name.startswith("-"):
        return False
    return run([tool, "start", name]) is not None


def clean_url(text: str) -> str | None:
    """The address as http(s)://host[:port] without a trailing slash, or None when it is not an address."""
    text = (text or "").strip().rstrip("/")
    if "://" not in text:
        text = "http://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return text


def probe(url: str, transport: httpx.BaseTransport | None = None) -> str:
    """OK when `<url>/search?format=json` answers JSON with a results list; NO_JSON when something answers but not with JSON (403, an HTML page); NOT_RUNNING when nothing answers;
    BAD_ADDRESS when `url` is not an address."""
    base = clean_url(url)
    if base is None:
        return BAD_ADDRESS
    try:
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=httpx.Timeout(PROBE_TIMEOUT, connect=3.0), transport=transport) as client:
            resp = client.get(f"{base}/search", params={"q": "glock", "format": "json", "categories": "images"})
    except httpx.HTTPError:
        return NOT_RUNNING
    if resp.status_code >= 400:
        return NO_JSON
    try:
        return OK if isinstance(resp.json().get("results"), list) else NO_JSON
    except (ValueError, AttributeError):
        return NO_JSON


def check(url: str = DEFAULT_URL, *, which=shutil.which, run=_run, transport: httpx.BaseTransport | None = None) -> Status:
    """Everything the page shows, in one go."""
    tool = find_tool(which)
    return Status(tool, list_containers(tool, run), probe(url, transport), url)


def summary(s: Status) -> list[tuple[str, str]]:
    """The status lines of the page: [(label, text)]."""
    if s.containers:
        c = s.containers[0]
        box = f"found ({c.name}, {'running' if c.running else 'stopped'})"
    else:
        box = "not found" if s.tool else "-"
    link = {OK: "connected", NOT_RUNNING: f"nothing answers at {s.url}", NO_JSON: f"answers at {s.url}, but JSON output is off", BAD_ADDRESS: "this is not an address"}[s.connection]
    return [("Docker / Podman", s.tool.title() + " found" if s.tool else "not found"), ("SearXNG container", box), ("Connection", link)]
