"""Yandex Video result page -> watch-page links (for --video without SearXNG). Clean-room parser.

Each result is a block `VideoSnippet-Content` with the title in a `VideoSnippet-Title` link, the video's own address in the
`VideoHostExtended-Host` link (YouTube, Rutube ...) and the channel in `VideoHostExtended-SecondPart`. Only hosts the downloader knows
are kept; links back into Yandex are ignored. Same politeness and block rules as the image engines (see builtin.py).
"""

from __future__ import annotations

import html as htmllib
import json
import re
from urllib.parse import urlparse

from wrf.providers.searxng import VideoHit

VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "rutube.ru", "dailymotion.com")
_BLOCK = re.compile(r'class="VideoSnippet-Content"(.*?)(?=class="VideoSnippet-Content"|$)', re.S)
_TITLE = re.compile(r'<a title="([^"]*)"[^>]*class="[^"]*VideoSnippet-Title')
_HOST = re.compile(r'<a[^>]*class="[^"]*VideoHostExtended-Host[^"]*"[^>]*href="([^"]+)"')
_HOST2 = re.compile(r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*VideoHostExtended-Host')
# The page also carries every result (not only the first few rendered ones) as JSON state.
_STR = r'(?:[^"\\]|\\.)*'
_ITEM = re.compile(r'"cleanTitle":"(' + _STR + r')","host":\{[^{}]*?"href":"(https?://[^"]+)"')
_ITEM_CHANNEL = re.compile(r'"secondPart":\{[^{}]*?"name":"(' + _STR + r')"')
_CHANNEL = re.compile(r'<a[^>]*class="[^"]*VideoHostExtended-SecondPart[^"]*"[^>]*title="([^"]*)"')


def _host_ok(url: str) -> bool:
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS)


def _unjson(text: str) -> str:
    try:
        return htmllib.unescape(json.loads(f'"{text}"'))
    except ValueError:
        return text


def parse(page: str) -> list[VideoHit]:
    """The JSON results first (all of them), then any rendered block the JSON did not have."""
    out: list[VideoHit] = []
    seen: set[str] = set()
    for m in _ITEM.finditer(page):
        url = m.group(2).replace("\u0026", "&").replace("&amp;", "&")
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        if not _host_ok(url) or url in seen:
            continue
        seen.add(url)
        ch = _ITEM_CHANNEL.search(page, m.end(), m.end() + 2500)
        out.append(VideoHit(url, _unjson(m.group(1)), "builtin:yandex video", _unjson(ch.group(1)) if ch else ""))
    for hit in _parse_blocks(page):
        if hit.url not in seen:
            seen.add(hit.url)
            out.append(hit)
    return out


def _parse_blocks(page: str) -> list[VideoHit]:
    out: list[VideoHit] = []
    seen: set[str] = set()
    for block in _BLOCK.findall(page):
        m = _HOST.search(block) or _HOST2.search(block)
        if not m:
            continue
        url = htmllib.unescape(m.group(1))
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        if not _host_ok(url) or url in seen:
            continue
        seen.add(url)
        title = _TITLE.search(block)
        channel = _CHANNEL.search(block)
        out.append(VideoHit(url, htmllib.unescape(title.group(1)) if title else "", "builtin:yandex video",
                            htmllib.unescape(channel.group(1)) if channel else ""))
    return out
