"""Source sites by country (data/source_sites.toml, 2026-11-16): collector dealers, auction houses, model forums, reference sites, gun magazines, museums, shops.

Two lists. `main`: sites a program can read; the sites of a region join that region's seed queries. `searxng`: sites that answer "blocked" to programs, and
the social platforms (Instagram, X); they are asked only through the buyer's own SearXNG, as extra queries on top of the plan. The app never opens a
social platform's own pages (learned.NOT_SOURCES). Everything here is pure and offline.
"""

from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

from wrf.regions_base import Query
from wrf.regions_seeds import seed_applies

DATA_FILE = Path(__file__).parent / "data" / "source_sites.toml"
# the `engines` value of a query that only the buyer's SearXNG answers (providers/combined.py)
SEARXNG_ONLY = "@searxng"
MODERN_YEAR = 1992
# which kinds of site come first: a new gun is in magazines and shops, an old one at dealers, auctions and museums
KINDS_MODERN = ("magazine", "retailer", "maker", "forum", "reference", "dealer", "auction", "gunsmith", "museum", "range")
KINDS_OLD = ("reference", "dealer", "auction", "museum", "forum", "magazine", "gunsmith", "maker", "retailer", "range")  # (2026-12-16) shooting ranges last
ENGLISH = ("US", "GB", "CA", "AU", "NZ")
SOCIAL = ("instagram.com", "x.com")


@lru_cache(maxsize=1)
def load() -> dict[str, list[dict]]:
    try:
        data = tomllib.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"main": [], "searxng": []}
    return {name: list(data.get(name, {}).get("sites", [])) for name in ("main", "searxng")}


def domains(which: str = "main") -> list[str]:
    return [s["domain"] for s in load()[which]]


def photo_domains() -> list[str]:
    """Every listed site whose pictures are photographs of real guns (all but the social platforms): they count as trusted photo sites."""
    return [s["domain"] for sites in load().values() for s in sites if s.get("kind") != "social"]


def is_modern(origin) -> bool:
    """A gun from MODERN_YEAR on (year known): museums, antique dealers and VK have little on it."""
    return bool(origin and getattr(origin, "year", None) and origin.year >= MODERN_YEAR)


def region_of(site: dict, regions: dict) -> str | None:
    code = (site.get("country") or "").upper()
    for name, codes in regions.get("country_region", {}).items():
        if code in codes and name in regions.get("regions", {}):
            return name
    return None


def _ordered(sites: list[dict], gun: str, origin) -> list[dict]:
    """One site of each kind in turn, the kinds in the order that fits the gun's age; inside a kind the start depends on the gun's name, so every site
    gets its turn across guns."""
    year = getattr(origin, "year", None) if origin else None
    kinds = KINDS_MODERN if (year is None or year >= MODERN_YEAR) else KINDS_OLD
    start = sum(ord(c) for c in gun.lower())
    groups = []
    for kind in kinds:
        group = [s for s in sites if s.get("kind") == kind]
        if group:
            k = start % len(group)
            groups.append(group[k:] + group[:k])
    groups.append([s for s in sites if s.get("kind") not in kinds])
    out = []
    for i in range(max((len(g) for g in groups), default=0)):
        out += [g[i] for g in groups if i < len(g)]
    return out


def _fits(which: str, gun: str, origin, skip) -> list[dict]:
    return [s for s in load()[which] if s["domain"] not in skip and seed_applies(s, gun, origin, False)]


def _special(site: dict) -> bool:
    return bool(site.get("only_for") or site.get("for_makers"))


def region_seeds(gun: str, origin, regions: dict, region: str, home: str | None, count: int, skip=frozenset()) -> tuple[list[str], list[str]]:
    """Domains of the main list that join `region`'s seed queries for this gun, as (first, more): the model forums and maker sites that fit the gun
    (in the home region, whatever their country; asked before the region's own seeds), then that region's own sites."""
    ok = _fits("main", gun, origin, skip)
    special = [s["domain"] for s in ok if _special(s)][:3] if region == home else []
    own = [s for s in ok if not _special(s) and region_of(s, regions) == region]
    return special, [s["domain"] for s in _ordered(own, gun, origin)[: max(0, count - len(special))]]


def searxng_count(budget: int) -> int:
    """Extra SearXNG-only site queries of a plan: 6, 12 in a Max search, 24 in a Max search with Deeper search."""
    return 6 if budget < 24 else 12 if budget < 48 else 24


def searxng_queries(gun: str, origin, regions: dict, home: str | None, budget: int, skip=frozenset()) -> list[Query]:
    """The extra queries only the buyer's SearXNG answers: the social platforms, the model forums and maker sites that fit the gun, the home country's
    sites, then the English-language ones (the largest gun web)."""
    ok = _fits("searxng", gun, origin, skip)
    social = [s for s in ok if s.get("kind") == "social"]
    rest = [s for s in ok if s.get("kind") != "social"]
    special = [s for s in rest if _special(s)]
    general = [s for s in rest if not _special(s)]
    own = [s for s in general if home and region_of(s, regions) == home]
    english = [s for s in general if s not in own and (s.get("country") or "").upper() in ENGLISH]
    picked = (social + special + _ordered(own, gun, origin) + _ordered(english, gun, origin))[: searxng_count(budget)]
    return [Query(gun, site=s["domain"], engines=SEARXNG_ONLY, kind="sxsite") for s in picked]


def historical_seeds(regions: dict) -> set[str]:
    """The museum and archive seeds (`historical = true`), regional and global: not asked for a modern gun."""
    out = {s["domain"] for r in regions.get("regions", {}).values() for s in r.get("seeds", []) if s.get("historical")}
    return out | {g["domain"] for g in regions.get("global_seeds", []) if g.get("historical")}


def one_vk(candidates: list[Query]) -> list[Query]:
    """A region's candidates with only the first VK query (a western gun: VK has little on it; the FDP-9 run spent 6 queries there)."""
    seen = False
    out = []
    for q in candidates:
        if q.kind == "vk":
            if seen:
                continue
            seen = True
        out.append(q)
    return out
