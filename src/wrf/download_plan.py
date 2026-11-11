"""Which pictures of a slow site to fetch: the ones that fit its share of the run's time (largest first, views varied)."""

from __future__ import annotations

from urllib.parse import urlparse

from wrf import config, runctl
from wrf.models import Candidate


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


def skip_long_waits(candidates: list[Candidate], throttle) -> None:
    """A site whose polite delay x its number of pictures would use more than its share of the run's time is skipped for this run."""
    ctl = runctl.current()
    from wrf.gather import site_key  # (0.28) i3.guns.ru and forum.guns.ru are ONE site: one budget for the waiting of both

    counts: dict[str, int] = {}
    for c in candidates:
        if urlparse(c.image_url).scheme.lower() in ("http", "https"):
            h = site_key(urlparse(c.image_url).hostname or "")
            counts[h] = counts.get(h, 0) + 1
    for host, n in counts.items():
        wait = throttle.total_wait(host, n)
        allowance = ctl.site_budget()
        if throttle.too_slow(host):  # a long Crawl-delay: a normal run takes a few pictures, the Deeper search more
            allowance = min(allowance, config.LONG_SITE_SECONDS)
        if wait <= allowance:
            continue
        fits = int(allowance // throttle._delay_for(host))
        if fits < 1:  # not even one picture fits
            throttle.dead.update(h for h in {urlparse(c.image_url).hostname or "" for c in candidates} if site_key(h) == host)
            ctl.skip_site(host, f"long wait ({wait / 60:.0f} min of polite delays for {n} pictures)")
            continue
        mine = [c for c in candidates if site_key(urlparse(c.image_url).hostname or "") == host]
        keep = {c.image_url for c in best_first(mine, fits)}
        throttle.dropped |= {c.image_url for c in mine} - keep
        ctl.skip_site(host, f"partial: the {fits} best of {n} pictures ({wait / 60:.0f} min of polite delays would be too long for this run)")
