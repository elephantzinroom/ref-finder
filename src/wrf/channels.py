"""Trusted YouTube channels (0.23, note T): the Serbian gun channel DumDum (https://www.youtube.com/@DumDum_channel, channel ID UCMZEuTMCBpxBf2cxFUA0GIQ) popularises firearms,
reviews pistols, rifles and Kalashnikovs. Only its THUMBNAILS count: when one turns up in the results of the "<gun> DumDum" query (or any query) it
is marked with the channel as its credit, which ranks it above ordinary results (credits.is_priority). The thumbnail keeps every normal check. The name "DumDum" alone clashes
with other things, so (0.24.1) the NAME never counts: a result is the channel's only when a YouTube address or the result's text carries the channel ID or the handle @DumDum_channel."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx

from wrf import config, rivals, runctl, source_flags
from wrf.models import Candidate

CHANNEL_ID = "UCMZEuTMCBpxBf2cxFUA0GIQ"
CREDIT = "DumDum (YouTube channel)"
_YOUTUBE = ("youtube.com", "youtu.be", "ytimg.com")


def is_dumdum(c: Candidate) -> bool:
    hosts = " ".join(filter(None, [c.domain or "", c.page_url or "", c.image_url or ""])).lower()
    if not any(h in hosts for h in _YOUTUBE):
        return False
    text = hosts + " " + (c.title or "").lower()
    return CHANNEL_ID.lower() in text or "@dumdum_channel" in text


def mark(cands: list[Candidate]) -> int:
    """Credit the DumDum thumbnails in a list of candidates; returns how many."""
    n = 0
    for c in cands:
        if not c.credit and is_dumdum(c):
            c.credit = CREDIT
            n += 1
    return n


OEMBED = "https://www.youtube.com/oembed"  # youtube.com/robots.txt (checked 2026-11-06) has no rule against /oembed; it answers with the channel's address and needs no key
MAX_LOOKUPS = config.CHANNELS_MAX_LOOKUPS
_VIDEO = re.compile(r"(?:[?&]v=|youtu\.be/|/vi/|/embed/)([\w-]{11})")


def video_id(c: Candidate) -> str:
    for text in (c.page_url, c.image_url):
        m = _VIDEO.search(text or "")
        if m:
            return m.group(1)
    return ""


def resolve(cands: list[Candidate], keys: set[str], cache_path: Path | None, transport: httpx.BaseTransport | None = None, gap: float = 1.0) -> int:
    """Flag `dumdum_oembed` (data/sources.json): a YouTube thumbnail whose title already NAMES our gun is credited when YouTube's oEmbed answer names the DumDum channel as its
    author. One request a second, at most MAX_LOOKUPS a run, answers kept on disk (a video's channel never changes), any failure is silent. Returns how many were credited."""
    if cache_path is None or not source_flags.enabled("dumdum_oembed"):
        return 0
    try:
        cache = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    todo = [(c, vid) for c in cands if not c.credit and (vid := video_id(c)) and rivals.names_ours((c.title or "").lower(), keys)]
    if not todo:
        return 0
    credited, lookups, last, client = 0, 0, 0.0, None
    try:
        for c, vid in todo:
            author = cache.get(vid)
            if author is None:
                if lookups >= MAX_LOOKUPS or runctl.current().stop_requested():
                    continue
                if client is None:
                    client = httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=5, transport=transport)
                time.sleep(max(0.0, gap - (time.monotonic() - last)))
                last, lookups = time.monotonic(), lookups + 1
                try:
                    r = client.get(OEMBED, params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
                    author = (r.json().get("author_url") or "").lower() if r.status_code == 200 else ""
                except (httpx.HTTPError, ValueError, AttributeError):
                    continue  # (not cached: asked again another run)
                cache[vid] = author
            if "@dumdum_channel" in author or CHANNEL_ID.lower() in author:
                c.credit = CREDIT
                credited += 1
    finally:
        if client is not None:
            client.close()
        try:
            Path(cache_path).write_text(json.dumps(cache), encoding="utf-8")
        except OSError:
            pass
    return credited
