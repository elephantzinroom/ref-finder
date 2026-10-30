"""Global seed sites (museums, forums, auctions): which ones a gun searches, on their own search page or through an engine (regions.py re-exports them)."""

from __future__ import annotations

from wrf import config
from wrf.origin import Origin, normalise


MAX_GLOBAL_SEEDS = 2  # museum seeds searched per run: the first one always, the others rotate with the gun


def pick_global(gun: str, seeds: list[dict], count: int = MAX_GLOBAL_SEEDS) -> list[dict]:
    """The first global seed plus the next ones in a rotation that depends on the gun name, so every
    museum gets its turn across guns while one run spends at most `count` queries on them."""
    if len(seeds) <= count:
        return seeds
    first, rest = seeds[0], seeds[1:]
    start = sum(ord(c) for c in gun.lower()) % len(rest)
    rotated = rest[start:] + rest[:start]
    return [first] + rotated[: count - 1]


def seed_applies(seed: dict, gun: str, origin: Origin | None, old: bool) -> bool:
    """A global seed is searched for this gun: `only_old` seeds (antique-arms auctions, aggregators) only for guns before config.ERA_YEAR; `only_for`
    seeds (a model forum) only when the typed name, its other names or its local names contain one of the words."""
    if seed.get("only_old") and not old:
        return False
    terms = seed.get("only_for")
    if not terms:
        return True
    text = " ".join(normalise(x) for x in [gun, *(origin.variants if origin else []), *((origin.labels or {}).values() if origin else [])])
    return any(normalise(t) in text for t in terms)


DEEP_QUERIES = 24  # seeds that only an engine can reach (no search page of their own) cost queries and gave no pictures at 12: only from this budget


def direct_seeds(gun: str, origin: Origin | None, regions: dict, old: bool) -> dict[str, str]:
    """{domain: the site's own search page} of the seeds searched on their OWN search page for this gun (robots.txt and delays honoured by the page
    fetcher): the engines do not return these sites' pictures. Model forums for their model; the others only for guns before config.ERA_YEAR."""
    picks = [g for g in regions.get("global_seeds", []) if g.get("verified") and g.get("direct") and seed_applies(g, gun, origin, old) and (old or g.get("only_for"))]
    picks.sort(key=lambda g: bool(g.get("low")))  # low-priority seeds (Cody) are read last
    from wrf import extra_sites

    return {**{g["domain"]: g["direct"] for g in picks}, **extra_sites.pages(gun, origin)}  # maker / enthusiast / range / country sites (R23, R26)


def direct_limits(regions: dict) -> dict[str, int]:
    """{domain: item pages to read} for the seeds that ask for fewer than the usual number (low priority)."""
    from wrf import extra_sites

    return {**{g["domain"]: int(g["direct_items"]) for g in regions.get("global_seeds", []) if g.get("direct_items")}, **extra_sites.limits()}


def global_picks(gun: str, origin: Origin | None, seeds: list[dict], old: bool, count: int, *, historical: bool = False, skip: set[str] = frozenset(),
                 deep: bool = True) -> list[dict]:
    """The global seeds searched by an ENGINE query: the model forum of this gun first (Luger), then the old-gun auctions, then the rotation of the general
    museums. Seeds with a search page of their own (`direct`) are read there instead; engine-only auctions and forums only in a deep search."""
    ok = [g for g in seeds if g.get("verified") and g["domain"] not in skip and not g.get("direct") and (g.get("historical") or not historical)
          and seed_applies(g, gun, origin, old) and (deep or not (g.get("only_old") or g.get("only_for")))]
    specific = [g for g in ok if g.get("only_for")]
    olds = [g for g in ok if g.get("only_old")]  # the antique-arms auctions / aggregators: two of them per old gun, a different pair for different guns
    start = sum(ord(c) for c in gun.lower())
    olds = [olds[(start + i) % len(olds)] for i in range(min(2, len(olds)))] if olds else []
    general = [g for g in ok if not g.get("only_for") and not g.get("only_old")]
    return specific + olds + pick_global(gun, general, max(1, count - len(specific) - len(olds)))


def is_old(origin: Origin | None) -> bool:
    """A gun designed before config.ERA_YEAR (Wikidata year known): the historical sources get a larger share (G3)."""
    return bool(origin and getattr(origin, "year", None) and origin.year < config.ERA_YEAR)
