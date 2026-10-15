"""Keyless image search through a local SearXNG instance (see docker/compose.yml)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from wrf import config
from wrf.models import Candidate

log = logging.getLogger(__name__)

DEFAULT_URL = "http://localhost:8888"
_RES = re.compile(r"(\d+)\s*[x×]\s*(\d+)")


class SearXNGUnavailable(RuntimeError):
    """The local SearXNG service cannot be reached or refused the request."""


@dataclass
class VideoHit:
    url: str  # watch page, e.g. https://www.youtube.com/watch?v=...
    title: str
    engine: str


def parse_resolution(text: str | None) -> tuple[int | None, int | None]:
    """'1920 x 1080' -> (1920, 1080); anything else -> (None, None)."""
    m = _RES.search(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse_results(data: dict, source: str = "searxng") -> list[Candidate]:
    """Turn one SearXNG JSON page into Candidates, skipping entries without an image URL."""
    out: list[Candidate] = []
    for item in data.get("results", []):
        img = item.get("img_src")
        if not img or not img.startswith(("http://", "https://")):
            continue
        page = item.get("url") or None
        domain = urlparse(page or img).hostname or ""
        if domain.startswith("www."):
            domain = domain[4:]
        w, h = parse_resolution(item.get("resolution"))
        out.append(
            Candidate(img, page, domain.lower(), w, h, source, title=str(item.get("title") or ""))
        )
    return out


class SearXNGProvider:
    name = "searxng"
    query_delay = config.QUERY_DELAY  # pipeline.gather pauses this long between queries

    def __init__(
        self,
        base_url: str | None = None,
        engines: str | None = None,
        language: str | None = None,
        max_pages: int = 3,
        transport: httpx.BaseTransport | None = None,
    ):
        if base_url is None:
            base_url = config.load_env().get("SEARXNG_URL", DEFAULT_URL)
        self.base_url = base_url.rstrip("/")
        self.engines = engines  # e.g. "yandex images,google images"
        self.language = language  # e.g. "ru"
        self.max_pages = max_pages
        self._client = httpx.Client(
            headers={"User-Agent": config.USER_AGENT},
            timeout=httpx.Timeout(config.REQUEST_TIMEOUT),
            transport=transport,
        )

    def _page(self, q: str, pageno: int) -> dict:
        params = {"q": q, "categories": "images", "format": "json", "pageno": pageno}
        if self.engines:
            params["engines"] = self.engines
        if self.language:
            params["language"] = self.language
        try:
            resp = self._client.get(f"{self.base_url}/search", params=params)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            hint = " (is `format=json` enabled in settings.yml?)" if code == 403 else ""
            raise SearXNGUnavailable(f"SearXNG returned HTTP {code}{hint}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise SearXNGUnavailable(
                f"cannot reach SearXNG at {self.base_url}; start it with "
                f"`docker compose -f docker/compose.yml up -d` ({type(exc).__name__})"
            ) from exc

    def search(self, query: str, site: str | None = None, limit: int = 50) -> list[Candidate]:
        q = f"site:{site} {query}" if site else query
        seen: set[str] = set()
        out: list[Candidate] = []
        for pageno in range(1, self.max_pages + 1):
            data = self._page(q, pageno)
            for engine, reason in data.get("unresponsive_engines", []):
                log.warning("SearXNG engine %s did not answer: %s", engine, reason)
            fresh = [c for c in parse_results(data, self.name) if c.image_url not in seen]
            if not fresh:
                break
            for c in fresh:
                seen.add(c.image_url)
                out.append(c)
            if len(out) >= limit:
                break
        return out[:limit]

    def search_videos(
        self, query: str, limit: int = 10, engines: str | None = None
    ) -> list[VideoHit]:
        """Video results (SearXNG `videos` category): watch-page URLs, not image files."""
        params = {"q": query, "categories": "videos", "format": "json", "pageno": 1}
        if engines:
            params["engines"] = engines
        try:
            resp = self._client.get(f"{self.base_url}/search", params=params)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SearXNGUnavailable(f"video search failed: {type(exc).__name__}") from exc
        for engine, reason in data.get("unresponsive_engines", []):
            log.warning("SearXNG engine %s did not answer: %s", engine, reason)
        hits: list[VideoHit] = []
        seen: set[str] = set()
        for item in data.get("results", []):
            url = item.get("url") or ""
            if url.startswith(("http://", "https://")) and url not in seen:
                seen.add(url)
                hits.append(VideoHit(url, item.get("title") or "", item.get("engine") or ""))
        return hits[:limit]

    def close(self) -> None:
        self._client.close()
