"""Sites added in Batches 16 / 17 (R23, R26): maker sites, single-gun enthusiast sites, shooting-range gun menus and the country sites, read on their OWN search page.

`data/extra_sites.toml` holds one [[site]] per site. Every site added without the user's review carries `added_without_review = true`: the user removes one by deleting
its block. A site is read only for the guns it is about: `only_for` (words of the typed / other names), `makers` (words of the gun's maker) or `countries` (the gun's
home country); a site without any of the three is read for every gun. The pages are read by direct.run (robots.txt, delays and the hijack check honoured like for
every other seed). The domains join the once-per-release hijack check (seedcheck.all_seed_domains). Pure apart from reading the data file.
"""

from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

from wrf.origin import Origin, normalise

DATA = Path(__file__).parent / "data" / "extra_sites.toml"
MAX_PER_RUN = 8  # extra sites read in one run (each costs a search page and a few item pages at one request per second)
KIND_ORDER = {"country": 0, "maker": 1, "enthusiast": 2, "range": 3, "other": 4}  # the sites closest to the gun are read first


@lru_cache(maxsize=1)
def load() -> tuple[dict, ...]:
    try:
        with open(DATA, "rb") as fh:
            return tuple(tomllib.load(fh).get("site", []))
    except (OSError, ValueError):
        return ()


def domains() -> list[str]:
    return [s["domain"] for s in load()]


def _text(gun: str, origin: Origin | None, *, maker_only: bool = False) -> str:
    parts = [origin.manufacturer or ""] if maker_only and origin else [gun, *(origin.variants if origin else []), *((origin.labels or {}).values() if origin else [])]
    if origin and not maker_only:
        parts.append(origin.manufacturer or "")
    return f" {' '.join(normalise(p) for p in parts if p)} "


def applies(site: dict, gun: str, origin: Origin | None) -> bool:
    """The site is about this gun: one of its words in the gun's names, its maker in the gun's maker (or names), or the gun's home country."""
    if not site.get("verified", True):
        return False
    from wrf.regions_seeds import covers_gun

    if not covers_gun(site.get("covers"), gun, origin):
        return False  # (0.23, note R: a collectors' auction for old guns is not asked for a modern one)
    words, makers, countries = site.get("only_for") or [], site.get("makers") or [], site.get("countries") or []
    if not (words or makers or countries):
        return True
    text = _text(gun, origin)
    if any(f" {normalise(w)} " in text or normalise(w) in text.split() or (len(normalise(w)) >= 4 and normalise(w) in text) for w in words):
        return True
    if any(f" {normalise(m)} " in text for m in makers):
        return True
    return bool(countries and origin and (origin.country or "").upper() in {c.upper() for c in countries})


def picks(gun: str, origin: Origin | None) -> list[dict]:
    """The sites with a search page of their own that this gun reads, nearest first, at most MAX_PER_RUN."""
    ok = [s for s in load() if s.get("direct") and applies(s, gun, origin)]
    ok.sort(key=lambda s: KIND_ORDER.get(s.get("kind", "other"), 4))
    return ok[:MAX_PER_RUN]


def pages(gun: str, origin: Origin | None) -> dict[str, str]:
    """{domain: search page} for direct.run."""
    return {s["domain"]: s["direct"] for s in picks(gun, origin)}


def limits() -> dict[str, int]:
    """{domain: item pages to follow} for the sites that ask for a number other than the usual."""
    return {s["domain"]: int(s["items"]) for s in load() if s.get("items")}
