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

from wrf import config, cooldown, download_plan, imagesafe, paths, runctl, wikimedia
from wrf.download_throttle import DomainThrottle  # noqa: F401  (re-exported)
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


class TooSmall(ValueError):
    """The picture's own header says it is under the size floor: the download was stopped after the first bytes (size peek)."""


@dataclass
class FetchResult:
    candidate: Candidate
    path: Path | None = None
    error: str | None = None
    small: bool = False  # stopped by the size peek: smaller than the floor (its page may still have the original)
    enough: bool = False  # not fetched: enough good pictures had arrived already (early stop)

    @property
    def ok(self) -> bool:
        return self.path is not None


def _unanswered(exc: BaseException) -> bool:
    """The site did not answer at all (connect failed / timed out), as opposed to answering with an error."""
    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.PoolTimeout, asyncio.TimeoutError))


PEEK_AT = (4096, 16384, 65536, 262144)  # bytes received when the picture's header is looked at for its size


def peeked_size(head: bytes) -> tuple[int, int] | None:
    """(width, height) read from the first bytes of an image file, None while the header is not complete (or not an image Pillow reads)."""
    from PIL import ImageFile

    try:
        parser = ImageFile.Parser()
        parser.feed(head)
        return parser.image.size if parser.image is not None else None
    except Exception:
        return None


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
    client: httpx.AsyncClient, url: str, cache_dir: Path, max_bytes: int, floor: int | None = None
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
        head = bytearray()
        peeks = list(PEEK_AT) if floor else []
        try:
            with open(part, "wb") as fh:
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError("file too large")
                    fh.write(chunk)
                    if peeks:  # size peek: the header says how big the picture is; under the floor = stop now, the rest would be thrown away anyway
                        head.extend(chunk)
                        if len(head) >= peeks[0]:
                            while peeks and len(head) >= peeks[0]:
                                peeks.pop(0)
                            dims = peeked_size(bytes(head))
                            if dims:
                                peeks = []
                                if max(dims) < floor:
                                    raise TooSmall(f"{dims[0]}x{dims[1]}")
        except BaseException:
            part.unlink(missing_ok=True)
            raise
    if imagesafe.kind_of(part) is None:  # R27: the file's own first bytes must say JPEG, PNG, WebP or GIF (SVG, HTML, ZIP, EXE never pass, whatever the name)
        part.unlink(missing_ok=True)
        raise ValueError("not a real picture (file type)")
    dest = cache_dir / (cache_key(url) + guess_ext(url, ctype))
    part.replace(dest)
    return dest


async def _get_polite(client, url, cache_dir, max_bytes, throttle, floor=None) -> Path:
    """One download; on HTTP 429 / 503 wait as long as the site says (max 30 s) and try once more; a second "slow down" leaves the site alone for 24 hours (R25)."""
    wiki = wikimedia.is_wikimedia(urlparse(url).hostname or "")
    if wiki:  # (0.28) Wikimedia: the budget and the back-off are checked first, every request is counted, and only one is open at a time
        if not wikimedia.allowed():
            raise ValueError(wikimedia.SKIPPED)
        wikimedia.count_request()
    try:
        return await _fetch_http(client, url, cache_dir, max_bytes, floor)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in cooldown.SLOW_DOWN:
            raise
        if wiki:  # Retry-After is honoured ONCE (up to 30 s); a second 429, or a longer wait, leaves Wikimedia alone for hours, in every run
            retry = float(exc.response.headers.get("retry-after", "") or 0) or 10.0
            if retry > wikimedia.MAX_RETRY_AFTER or (throttle.delay and not await runctl.current().asleep(retry, "Wikimedia (rate limit)")):
                wikimedia.note_429(retry)
                raise
            try:
                wikimedia.count_request()
                return await _fetch_http(client, url, cache_dir, max_bytes, floor)
            except httpx.HTTPStatusError as again:
                if again.response.status_code in cooldown.SLOW_DOWN:
                    wikimedia.note_429(float(again.response.headers.get("retry-after", "") or 0))
                raise
        wait = min(30.0, float(exc.response.headers.get("retry-after", "") or 0) or 5.0)
        if throttle.delay and not await runctl.current().asleep(wait, "the site's rate limit"):
            raise asyncio.CancelledError("stopped")
        try:
            return await _fetch_http(client, url, cache_dir, max_bytes, floor)
        except httpx.HTTPStatusError as again:
            if again.response.status_code in cooldown.SLOW_DOWN and throttle.delay:
                host = urlparse(url).hostname or ""
                throttle.dead.add(host)
                cooldown.remember(host)
                runctl.current().skip_site(host, cooldown.WHY)
            raise


class Gate:
    """Early stop: `on_result(FetchResult) -> bool` is told about every finished picture; once it says "enough", pictures not started yet are skipped.
    (2026-11-16) Never one that `always(candidate)` accepts: a picture whose text names the gun is fetched whatever arrived before it (the live
    Kahles ZF69 run skipped 18 of its 38 named pictures after 120 sharp pictures of other things, and the board had 9)."""

    def __init__(self, on_result=None, always=None):
        self.on_result, self.enough, self.always = on_result, False, always

    def skips(self, cand) -> bool:
        return self.enough and not (self.always is not None and self.always(cand))

    def done(self, res: FetchResult) -> None:
        if self.on_result is not None and not self.enough and res.ok and self.on_result(res):
            self.enough = True


async def _fetch_one(
    client: httpx.AsyncClient,
    cand: Candidate,
    cache_dir: Path,
    throttle: DomainThrottle,
    sem: asyncio.Semaphore,
    max_bytes: int,
    floor: int | None = None,
    gate: Gate | None = None,
) -> FetchResult:
    res = await _fetch_one_inner(client, cand, cache_dir, throttle, sem, max_bytes, floor, gate)
    if (res.error or "").startswith(("ConnectError", "ConnectTimeout")):  # (0.28) a run whose every request fails to connect is offline, not blocked
        runctl.current().net_fail()
    elif res.ok or res.small or (res.error or "").startswith("HTTPStatusError"):
        runctl.current().net_ok()
    if gate is not None:
        gate.done(res)
    return res


async def _fetch_one_inner(client, cand, cache_dir, throttle, sem, max_bytes, floor, gate) -> FetchResult:
    url = cand.image_url
    hit = cached_path(url, cache_dir)
    if hit:
        return FetchResult(cand, path=hit)
    if gate is not None and gate.skips(cand):
        return FetchResult(cand, error="skipped: enough good pictures had arrived already", enough=True)
    scheme = urlparse(url).scheme.lower()
    host = urlparse(url).hostname or ""
    try:
        if runctl.current().stop_requested("download"):
            raise ValueError("stopped: the run was stopped before this picture was fetched")
        if url in throttle.dropped:
            raise ValueError("skipped: long wait - only the best pictures of this site fit the run's time")
        if host in throttle.dead:
            why = runctl.current().skipped_sites.get(host) or (cooldown.WHY if host in cooldown.active() else "did not answer")
            raise ValueError(f"skipped: {why} - nothing more was asked from this site in this run")
        if scheme == "file":
            return FetchResult(cand, path=_copy_local(url, cache_dir, max_bytes))
        if scheme not in ("http", "https"):
            raise ValueError(f"unsupported URL scheme {scheme!r}")
        wiki_lock = throttle.__dict__.setdefault("_wiki_lock", asyncio.Lock()) if wikimedia.is_wikimedia(host) else None  # (0.28) one Wikimedia picture at a time, however many sites are downloaded from at once
        if wiki_lock is not None:
            await wiki_lock.acquire()
        try:
            await throttle.wait(host, sem)
        except BaseException:
            if wiki_lock is not None:
                wiki_lock.release()
            raise
        try:
            # waited for its turn, and meanwhile enough pictures arrived: do not ask the site
            if gate is not None and gate.skips(cand):
                return FetchResult(cand, error="skipped: enough good pictures had arrived already", enough=True)
            try:
                path = await asyncio.wait_for(_get_polite(client, url, cache_dir, max_bytes, throttle, floor), config.FILE_DEADLINE)
                throttle.answered(host)
                return FetchResult(cand, path=path)
            except TooSmall as small:
                throttle.answered(host)
                return FetchResult(cand, error=f"skipped: too small ({small}), stopped after the first bytes", small=True)
            except Exception as first:
                if _unanswered(first) and throttle.no_answer(host):
                    runctl.current().skip_site(host, "did not answer")
                if not cand.fallback_url or host in throttle.dead:
                    raise
                # a rewritten (bigger) URL that fails: fall back to the original URL
                path = await asyncio.wait_for(_get_polite(client, cand.fallback_url, cache_dir, max_bytes, throttle, floor), config.FILE_DEADLINE)
                if "web.archive.org" in cand.fallback_url:  # recorded in sources.csv: image_url = the live address, via = archive
                    cand.original_url, cand.via = cand.original_url or cand.image_url, "archive"
                cand.image_url, cand.fallback_url = cand.fallback_url, ""
                return FetchResult(cand, path=path)
        finally:
            throttle.finished(host)
            sem.release()
            if wiki_lock is not None:
                wiki_lock.release()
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
    floor: int | None = None,  # size peek: stop a download whose header says the long side is below this
    on_result=None,  # early stop: callable(FetchResult) -> bool, True = enough good pictures (see Gate)
    always=None,  # ... callable(Candidate) -> bool, True = fetched even after the early stop (it names the gun)
) -> list[FetchResult]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    throttle = DomainThrottle(delay, skip_over)
    download_plan.skip_long_waits(candidates, throttle)
    sem = asyncio.Semaphore(concurrency)
    gate = Gate(on_result, always)
    async with httpx.AsyncClient(
        headers={"User-Agent": config.USER_AGENT},
        timeout=httpx.Timeout(config.REQUEST_TIMEOUT, connect=config.CONNECT_TIMEOUT),
        follow_redirects=True,
        transport=transport,
    ) as client:
        return await asyncio.gather(
            *(_fetch_one(client, c, cache_dir, throttle, sem, max_bytes, floor, gate) for c in candidates)
        )


def fetch_all(candidates: list[Candidate], cache_dir: Path | None = None, **kwargs) -> list[FetchResult]:
    """Download (or cache-hit) every candidate. Results keep the input order. A picture that took an earlier run down (breadcrumb.py) is not fetched again."""
    from wrf import breadcrumb

    candidates = [c for c in candidates if not breadcrumb.is_poisoned(c.image_url)]
    return asyncio.run(
        fetch_all_async(candidates, cache_dir or paths.cache_dir() / "images", **kwargs)
    )


def to_records(results: list[FetchResult]) -> list[ImageRecord]:
    """Keep only the successful downloads, as ImageRecords for the next stage."""
    return [ImageRecord(candidate=r.candidate, path=r.path) for r in results if r.ok]
