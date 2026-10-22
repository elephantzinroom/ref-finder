"""Polite image downloader: cache by sha1(url), size cap, per-domain delay.

http(s) URLs go through httpx; file:// URLs (used by the fixtures provider) are copied
straight from disk into the same cache so the rest of the pipeline treats them alike.
"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import httpx

from wrf import config, runctl
from wrf.models import Candidate, ImageRecord

_CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tif",
}
_URL_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


@dataclass
class FetchResult:
    candidate: Candidate
    path: Path | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.path is not None


def _unanswered(exc: BaseException) -> bool:
    """The site did not answer at all (connect failed / timed out), as opposed to answering with an error."""
    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.PoolTimeout, asyncio.TimeoutError))


def cache_key(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()


def guess_ext(url: str, content_type: str | None = None) -> str:
    """Pick a file extension from Content-Type, else the URL, else .jpg."""
    if content_type:
        ext = _CONTENT_TYPE_EXT.get(content_type.split(";")[0].strip().lower())
        if ext:
            return ext
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in _URL_EXTS:
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def cached_path(url: str, cache_dir: Path) -> Path | None:
    """Return the cached file for `url` if a finished download exists."""
    for p in cache_dir.glob(cache_key(url) + ".*"):
        if p.suffix != ".part":
            return p
    return None


class DomainThrottle:
    """Make sure requests to one host are at least `delay` seconds apart."""

    def __init__(self, delay: float, skip_over: float | None = None):
        self.delay = delay
        self.skip_over = skip_over  # hosts that need a longer delay than this are not downloaded from
        self._overrides: dict[str, float] | None = None
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}
        self.failures: dict[str, int] = {}  # consecutive "did not answer" per host
        self.dead: set[str] = set()  # hosts that stopped answering in this run: nothing more is asked from them
        self.dropped: set[str] = set()  # picture addresses left out because their site's polite delays would not fit the run (best_first keeps the rest)

    def answered(self, host: str) -> None:
        self.failures[host] = 0

    def no_answer(self, host: str) -> bool:
        """Note one connect failure / timeout; True when the host is now given up for this run (DEAD_AFTER in a row)."""
        self.failures[host] = self.failures.get(host, 0) + 1
        if self.failures[host] >= config.DEAD_AFTER:
            self.dead.add(host)
        return host in self.dead

    def _delay_for(self, host: str) -> float:
        """The run's delay, or a site's own Crawl-delay from regions.toml [host_delays] (when delays are on at all)."""
        if not self.delay:
            return 0.0
        if self._overrides is None:
            from wrf.origin import load_regions

            self._overrides = {k.lower(): float(v) for k, v in load_regions().get("host_delays", {}).items()}
        h = host.lower()
        extra = max((v for k, v in self._overrides.items() if h == k or h.endswith("." + k)), default=0.0)
        return max(self.delay, extra)

    def too_slow(self, host: str) -> bool:
        return self.skip_over is not None and self._delay_for(host) > self.skip_over

    def total_wait(self, host: str, files: int) -> float:
        return self._delay_for(host) * files

    async def wait(self, host: str, sem: asyncio.Semaphore | None = None) -> None:
        """Wait for this site's turn (its delay since the last request). With `sem`, the transfer slot is taken AFTER the delay has
        passed and while still holding the site's turn, so a site that must be waited for never occupies a slot that another
        site could use; the caller releases `sem` when its request is done."""
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            gap = self._last.get(host, float("-inf")) + self._delay_for(host) - time.monotonic()
            if gap > 0 and not await runctl.current().asleep(gap, f"site {host}"):
                raise asyncio.CancelledError("stopped")
            if sem is not None:
                await sem.acquire()
            self._last[host] = time.monotonic()


def _copy_local(url: str, cache_dir: Path, max_bytes: int) -> Path:
    src = Path(url2pathname(urlparse(url).path))
    if not src.is_file():
        raise FileNotFoundError(f"local file not found: {src}")
    if src.stat().st_size > max_bytes:
        raise ValueError("file too large")
    dest = cache_dir / (cache_key(url) + guess_ext(url))
    shutil.copyfile(src, dest)
    return dest


async def _fetch_http(
    client: httpx.AsyncClient, url: str, cache_dir: Path, max_bytes: int
) -> Path:
    async with client.stream("GET", url) as resp:
        resp.raise_for_status()
        ctype = resp.headers.get("content-type", "")
        if ctype.lower().startswith("text/"):
            raise ValueError(f"not an image ({ctype})")
        length = resp.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_bytes:
            raise ValueError("file too large")
        part = cache_dir / (cache_key(url) + ".part")
        size = 0
        try:
            with open(part, "wb") as fh:
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError("file too large")
                    fh.write(chunk)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
    dest = cache_dir / (cache_key(url) + guess_ext(url, ctype))
    part.replace(dest)
    return dest


async def _get_polite(client, url, cache_dir, max_bytes, throttle) -> Path:
    """One download; on HTTP 429 wait as long as the site says (max 30 s) and try once more."""
    try:
        return await _fetch_http(client, url, cache_dir, max_bytes)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 429:
            raise
        wait = min(30.0, float(exc.response.headers.get("retry-after", "") or 0) or 5.0)
        if throttle.delay and not await runctl.current().asleep(wait, "the site's rate limit"):
            raise asyncio.CancelledError("stopped")
        return await _fetch_http(client, url, cache_dir, max_bytes)


async def _fetch_one(
    client: httpx.AsyncClient,
    cand: Candidate,
    cache_dir: Path,
    throttle: DomainThrottle,
    sem: asyncio.Semaphore,
    max_bytes: int,
) -> FetchResult:
    url = cand.image_url
    hit = cached_path(url, cache_dir)
    if hit:
        return FetchResult(cand, path=hit)
    scheme = urlparse(url).scheme.lower()
    host = urlparse(url).hostname or ""
    try:
        if runctl.current().stop_requested():
            raise ValueError("stopped: the run was stopped before this picture was fetched")
        if url in throttle.dropped:
            raise ValueError("skipped: long wait - only the best pictures of this site fit the run's time")
        if host in throttle.dead:
            why = runctl.current().skipped_sites.get(host, "did not answer")
            raise ValueError(f"skipped: {why} - nothing more was asked from this site in this run")
        if scheme == "file":
            return FetchResult(cand, path=_copy_local(url, cache_dir, max_bytes))
        if scheme not in ("http", "https"):
            raise ValueError(f"unsupported URL scheme {scheme!r}")
        if throttle.too_slow(urlparse(url).hostname or ""):
            raise ValueError("skipped: the site asks for a long Crawl-delay (only the Deeper search waits that long)")
        await throttle.wait(host, sem)
        try:
            try:
                path = await asyncio.wait_for(_get_polite(client, url, cache_dir, max_bytes, throttle), config.FILE_DEADLINE)
                throttle.answered(host)
                return FetchResult(cand, path=path)
            except Exception as first:
                if _unanswered(first) and throttle.no_answer(host):
                    runctl.current().skip_site(host, "did not answer")
                if not cand.fallback_url or host in throttle.dead:
                    raise
                # a rewritten (bigger) URL that fails: fall back to the original URL
                path = await asyncio.wait_for(_get_polite(client, cand.fallback_url, cache_dir, max_bytes, throttle), config.FILE_DEADLINE)
                if "web.archive.org" in cand.fallback_url:  # recorded in sources.csv: image_url = the live address, via = archive
                    cand.original_url, cand.via = cand.original_url or cand.image_url, "archive"
                cand.image_url, cand.fallback_url = cand.fallback_url, ""
                return FetchResult(cand, path=path)
        finally:
            sem.release()
    except asyncio.CancelledError as exc:  # raised by our own interrupted wait; a real task cancel is re-raised by asyncio itself
        return FetchResult(cand, error=f"ValueError: stopped: {exc}")
    except Exception as exc:  # one bad image must never stop the run
        return FetchResult(cand, error=f"{type(exc).__name__}: {exc}")


async def fetch_all_async(
    candidates: list[Candidate],
    cache_dir: Path,
    *,
    delay: float = config.DOMAIN_DELAY,
    max_bytes: int = config.MAX_BYTES,
    concurrency: int = 16,  # sites downloaded from at the same time; each site still one request at a time with its delay
    transport: httpx.AsyncBaseTransport | None = None,
    skip_over: float | None = config.LONG_CRAWL_DELAY,
) -> list[FetchResult]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    throttle = DomainThrottle(delay, skip_over)
    _skip_long_waits(candidates, throttle)
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(
        headers={"User-Agent": config.USER_AGENT},
        timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT),
        follow_redirects=True,
        transport=transport,
    ) as client:
        return await asyncio.gather(
            *(_fetch_one(client, c, cache_dir, throttle, sem, max_bytes) for c in candidates)
        )


def best_first(cands: list[Candidate], n: int) -> list[Candidate]:
    """The `n` pictures worth fetching first: the largest ones, taken in turn from each page so the views stay varied."""
    groups: dict[str, list[Candidate]] = {}
    for c in sorted(cands, key=lambda c: -((c.width or 0) * (c.height or 0))):
        groups.setdefault(c.page_url or c.image_url, []).append(c)
    ranked = sorted(groups.values(), key=lambda g: -((g[0].width or 0) * (g[0].height or 0)))
    out: list[Candidate] = []
    for rnd in range(max(len(g) for g in ranked) if ranked else 0):
        out += [g[rnd] for g in ranked if rnd < len(g)]
        if len(out) >= n:
            break
    return out[:n]


def _skip_long_waits(candidates: list[Candidate], throttle: DomainThrottle) -> None:
    """A site whose polite delay x its number of pictures would use more than its share of the run's time is skipped for this run."""
    ctl = runctl.current()
    counts: dict[str, int] = {}
    for c in candidates:
        if urlparse(c.image_url).scheme.lower() in ("http", "https"):
            h = urlparse(c.image_url).hostname or ""
            counts[h] = counts.get(h, 0) + 1
    for host, n in counts.items():
        wait = throttle.total_wait(host, n)
        if wait <= ctl.site_budget():
            continue
        fits = int(ctl.site_budget() // throttle._delay_for(host))
        if fits < 1:  # not even one picture fits
            throttle.dead.add(host)
            ctl.skip_site(host, f"long wait ({wait / 60:.0f} min of polite delays for {n} pictures)")
            continue
        mine = [c for c in candidates if (urlparse(c.image_url).hostname or "") == host]
        keep = {c.image_url for c in best_first(mine, fits)}
        throttle.dropped |= {c.image_url for c in mine} - keep
        ctl.skip_site(host, f"partial: the {fits} best of {n} pictures ({wait / 60:.0f} min of polite delays would be too long for this run)")


def fetch_all(candidates: list[Candidate], cache_dir: Path | None = None, **kwargs) -> list[FetchResult]:
    """Download (or cache-hit) every candidate. Results keep the input order."""
    return asyncio.run(
        fetch_all_async(candidates, cache_dir or config.CACHE_DIR / "images", **kwargs)
    )


def to_records(results: list[FetchResult]) -> list[ImageRecord]:
    """Keep only the successful downloads, as ImageRecords for the next stage."""
    return [ImageRecord(candidate=r.candidate, path=r.path) for r in results if r.ok]
