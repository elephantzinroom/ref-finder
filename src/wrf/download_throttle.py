"""The polite-download rules of one run (moved out of download.py): a delay between requests to one host, a site's own Crawl-delay, known image CDNs
(a few at a time, a short gap), hosts that stopped answering."""

from __future__ import annotations

import asyncio
import time

from wrf import config, cooldown, runctl


class DomainThrottle:
    """Make sure requests to one host are at least `delay` seconds apart."""

    def __init__(self, delay: float, skip_over: float | None = None):
        self.delay = delay
        self.skip_over = skip_over  # hosts that need a longer delay than this are not downloaded from
        self._overrides: dict[str, float] | None = None
        self._locks: dict[str, asyncio.Lock] = {}
        self._cdns: tuple[str, ...] = ()
        self._inflight: dict[str, asyncio.Semaphore] = {}  # CDN hosts: how many requests may be open at once
        self._last: dict[str, float] = {}
        self.failures: dict[str, int] = {}  # consecutive "did not answer" per host
        self.dead: set[str] = set(cooldown.active()) if delay else set()  # hosts that stopped answering in this run or asked us to slow down twice in the last 24 hours: nothing more is asked from them
        self.dropped: set[str] = set()  # picture addresses left out because their site's polite delays would not fit the run (best_first keeps the rest)

    def answered(self, host: str) -> None:
        self.failures[host] = 0

    def no_answer(self, host: str) -> bool:
        """Note one connect failure / timeout; True when the host is now given up for this run (DEAD_AFTER in a row)."""
        self.failures[host] = self.failures.get(host, 0) + 1
        if self.failures[host] >= config.DEAD_AFTER:
            self.dead.add(host)
        return host in self.dead

    def _load(self) -> None:
        if self._overrides is None:
            from wrf.origin import load_regions

            data = load_regions()
            self._overrides = {k.lower(): float(v) for k, v in data.get("host_delays", {}).items()}
            self._cdns = tuple(d.lower() for d in data.get("download", {}).get("cdn_hosts", []))

    def is_cdn(self, host: str) -> bool:
        """A known image CDN (regions.toml [download] cdn_hosts): it serves files for thousands of sites, so a few at a time with a short gap is normal."""
        self._load()
        h = host.lower()
        return any(h == d or h.endswith("." + d) for d in self._cdns)

    def _delay_for(self, host: str) -> float:
        """The run's delay, or a site's own Crawl-delay from regions.toml [host_delays] (when delays are on at all); CDN_DELAY for a known image CDN."""
        if not self.delay:
            return 0.0
        self._load()
        h = host.lower()
        extra = max((v for k, v in self._overrides.items() if h == k or h.endswith("." + k)), default=0.0)
        if extra == 0.0 and self.is_cdn(h):
            return min(self.delay, config.CDN_DELAY)
        return max(self.delay, extra)

    def too_slow(self, host: str) -> bool:
        return self.skip_over is not None and self._delay_for(host) > self.skip_over

    def total_wait(self, host: str, files: int) -> float:
        return self._delay_for(host) * files

    async def wait(self, host: str, sem: asyncio.Semaphore | None = None) -> None:
        """Wait for this site's turn (its delay since the last request). With `sem`, the transfer slot is taken AFTER the delay has
        passed and while still holding the site's turn, so a site that must be waited for never occupies a slot that another
        site could use; the caller releases `sem` when its request is done."""
        from wrf.gather import site_key

        key = site_key(host)  # (0.28) hosts of one site (i3.guns.ru, forum.guns.ru) take turns: one delay, one lock
        lock = self._locks.setdefault(key, asyncio.Lock())
        if self.delay and self.is_cdn(host):  # up to CDN_PARALLEL open requests at once on a known image CDN
            await self._inflight.setdefault(host, asyncio.Semaphore(config.CDN_PARALLEL)).acquire()
        async with lock:
            gap = self._last.get(key, float("-inf")) + self._delay_for(host) - time.monotonic()
            if gap > 0 and not await runctl.current().asleep(gap, f"site {host}"):
                raise asyncio.CancelledError("stopped")
            if sem is not None:
                await sem.acquire()
            self._last[key] = time.monotonic()


    def finished(self, host: str) -> None:
        """The request to `host` is over (frees one of a CDN's open-request places)."""
        slots = self._inflight.get(host)
        if slots is not None:
            slots.release()
