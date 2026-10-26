"""Sites that have a search page of their own are read there, not through an engine "<name> site:domain" query (R18b): the engines ignore site: and mostly
return other sites (97 of 205 results of one run). Pure; `regions.toml [direct_search]` holds the pages."""

from __future__ import annotations

from wrf.origin import Origin


def match(domain: str, pages: dict[str, str]) -> str | None:
    """The key of `pages` that is this domain (or a host of the same site: global.museum-digital.org for museum-digital.org); None when there is none."""
    d = (domain or "").lower().removeprefix("www.")
    return next((k for k in pages if d and (k == d or k.endswith("." + d) or d.endswith("." + k))), None)


def covered(domains: list[str], regions: dict) -> set[str]:
    """The domains among `domains` that have a search page of their own."""
    pages = regions.get("direct_search", {})
    return {d for d in domains if match(d, pages)}


def seed_domains(regions: dict, origin: Origin | None) -> list[str]:
    """The verified seed domains (global ones with their `also` hosts, and those of the regions the gun's bloc searches) a plan could query through an engine."""
    out = [d for g in regions.get("global_seeds", []) if g.get("verified") for d in [g["domain"], *g.get("also", [])]]
    names = {r for r, _ in regions.get("routing", {}).get(origin.bloc if origin else "both", [])}
    names |= {r for r, codes in regions.get("country_region", {}).items() if origin and (origin.country or "").upper() in codes}
    for r in names:
        out += [s["domain"] for s in regions.get("regions", {}).get(r, {}).get("seeds", []) if s.get("verified")]
    return out


def replacements(sites_domains: list[str], regions: dict, origin: Origin | None) -> dict[str, str]:
    """{page key: search page} of the covered domains among the user's sites and the seeds: these are read on their own search pages in place of the engine query."""
    pages = regions.get("direct_search", {})
    out = {}
    for d in [*sites_domains, *seed_domains(regions, origin)]:
        k = match(d, pages)
        if k:
            out[k] = pages[k]
    return out
