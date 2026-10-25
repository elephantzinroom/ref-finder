"""Free video archives that allow downloading: the shipped source of the "Include video frames" filter (V1).

Only the Internet Archive is built. Its search answer (advancedsearch.php, JSON, no key) and its item files are allowed by archive.org/robots.txt;
the same polite fetcher as every other site is used (robots.txt, 1 s between requests). Only items that carry an open licence of their own
(a Creative Commons or public-domain licence URL in the item's metadata) are used, and the licence goes to sources.csv with the video's title and page.
Copies of platform videos (identifiers `youtube-...`, `twitch-...`) are skipped: their real licence is unknown.
Not built, with the reason (docs/DECISIONS.md V1): DVIDS answers automated requests with a bot check (x-amzn-waf-action: challenge), Wikimedia Commons
answers 403 unless the User-Agent carries contact details (this app never sends any). Neither is worked around.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

import httpx

from wrf import config, runctl

SEARCH_URL = "https://archive.org/advancedsearch.php"
META_URL = "https://archive.org/metadata/"
DETAILS_URL = "https://archive.org/details/"
DOWNLOAD_URL = "https://archive.org/download/"
MIRROR_PREFIXES = ("youtube-", "twitch-", "vimeo-", "tiktok-", "facebook-", "twitter-", "instagram-", "reddit-", "dailymotion-")  # copies of platform videos
VIDEO_FORMATS = ("h.264", "mpeg4", "512kb mpeg4", "webm", "ogg video")  # item file formats we can read frames from
SEARCH_ROWS = 10


@dataclass
class Hit:
    url: str  # the item page (page_url in sources.csv)
    title: str
    site: str  # archive.org
    licence: str  # "CC BY 4.0", "Public Domain Mark 1.0" ...
    download: str = ""  # the video file address (filled by `resolve`)
    author: str = ""


def licence_text(url: str) -> str:
    """The licence URL of an item as a short text, or "" when it is not an open licence (then the item is not used)."""
    path = urlparse(url or "").path.lower().strip("/")
    m = re.match(r"licenses/([a-z\-]+)/([\d.]+)", path)
    if m:
        return f"CC {m.group(1).upper()} {m.group(2)}"
    if path.startswith("publicdomain/zero/"):
        return "CC0 1.0"
    if path.startswith("publicdomain/mark/"):
        return "Public Domain Mark 1.0"
    return ""


def archive_query(gun: str) -> str:
    term = gun.replace('"', " ").strip()
    return f'(title:("{term}") OR subject:("{term}")) AND mediatype:(movies) AND licenseurl:(*)'


def parse_search(text: str) -> list[Hit]:
    """Hits of an advancedsearch answer that have an open licence and are not copies of platform videos."""
    try:
        docs = json.loads(text)["response"]["docs"]
    except (ValueError, KeyError, TypeError):
        return []
    out = []
    for d in docs:
        ident = str(d.get("identifier") or "")
        licence = licence_text(str(d.get("licenseurl") or ""))
        if not ident or not licence or ident.lower().startswith(MIRROR_PREFIXES):
            continue
        creator = d.get("creator")
        author = ", ".join(creator) if isinstance(creator, list) else str(creator or "")
        out.append(Hit(DETAILS_URL + quote(ident), str(d.get("title") or ident), "archive.org", licence, author=author))
    return out


def pick_file(meta_text: str) -> tuple[str, int] | None:
    """(file name, bytes) of the video file to download from an item's metadata: the biggest one under the size cap, formats we can read; None if
    the video is too long or nothing fits."""
    try:
        files = json.loads(meta_text)["files"]
    except (ValueError, KeyError, TypeError):
        return None
    best: tuple[str, int] | None = None
    for f in files:
        if str(f.get("format") or "").lower() not in VIDEO_FORMATS:
            continue
        try:
            size, length = int(f.get("size") or 0), float(f.get("length") or 0)
        except ValueError:
            continue
        if not size or size > config.VIDEO_MAX_BYTES or length > config.VIDEO_MAX_SECONDS:
            continue
        if best is None or size > best[1]:  # the biggest: more pixels for the frames
            best = (str(f["name"]), size)
    return best


def search(gun: str, fetch, limit: int = config.VIDEO_MAX_VIDEOS * 2) -> list[Hit]:
    """Open-licence videos of the Internet Archive about `gun`. `fetch(url, kinds)` is a guard.PageFetcher (robots.txt, delay)."""
    url = SEARCH_URL + "?" + urlencode([("q", archive_query(gun)), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "licenseurl"), ("fl[]", "creator"),
                                        ("rows", SEARCH_ROWS), ("output", "json"), ("sort[]", "downloads desc")])
    text = fetch(url, ("json",))
    return parse_search(text)[:limit] if isinstance(text, str) else []


def resolve(hit: Hit, fetch) -> Hit | None:
    """The hit with its download address, or None when the item has no usable video file."""
    ident = hit.url.rsplit("/", 1)[-1]
    text = fetch(META_URL + ident, ("json",))
    picked = pick_file(text) if isinstance(text, str) else None
    if not picked:
        return None
    hit.download = f"{DOWNLOAD_URL}{ident}/{quote(picked[0])}"
    return hit


def download(hit: Hit, dest_dir: Path, fetcher) -> Path:
    """Download the video file politely (robots.txt, per-host delay, size cap, deadline, Stop). Raises on any failure."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w.\-]+", "_", hit.download.rsplit("/", 1)[-1])
    dest = dest_dir / name
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    if not fetcher.allowed(hit.download):
        raise PermissionError("robots.txt does not allow this download")
    host = urlparse(hit.download).netloc
    if not fetcher.wait(host):
        raise RuntimeError("stopped: the run was stopped")
    deadline = time.monotonic() + config.VIDEO_DEADLINE
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        with httpx.stream("GET", hit.download, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True,
                          timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT)) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code}")
            size = 0
            with open(part, "wb") as fh:
                for chunk in r.iter_bytes(1 << 20):
                    size += len(chunk)
                    if size > config.VIDEO_MAX_BYTES:
                        raise ValueError("video too big")
                    if runctl.current().stop_requested():
                        raise RuntimeError("stopped: the run was stopped")
                    if time.monotonic() > deadline:
                        raise TimeoutError("timed out: the video took too long")
                    fh.write(chunk)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return dest
