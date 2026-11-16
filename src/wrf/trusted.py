"""Trusted photo sites (0.20.6): the list is ONE data file, data/trusted_sites.toml (maker sites, auction houses, collector forums, gun magazines, deactivated / blank-gun
dealers). A picture from such a site is a real photograph of a real gun: it skips the toy / replica look check and the render look check completely."""

from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "trusted_sites.toml"


@lru_cache(maxsize=1)
def domains() -> tuple[str, ...]:
    try:
        data = tomllib.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    from wrf import source_sites  # (2026-11-16) the source sites are photo sites too: dealers, auctions, forums, magazines, museums, shops

    listed = [d for group in data.values() for d in group.get("domains", [])] + source_sites.photo_domains()
    return tuple(dict.fromkeys(d.lower() for d in listed))


def host_trusted(host: str) -> bool:
    host = (host or "").lower().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in domains())


def is_trusted(candidate) -> bool:
    """The picture's own address, its page or its domain is on a trusted photo site."""
    from wrf import blocklist

    hosts = {blocklist.host_of(candidate.image_url), blocklist.host_of(candidate.page_url), (candidate.domain or "").lower()} - {""}
    return any(host_trusted(h) for h in hosts)
