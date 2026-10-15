"""Domain scoring: listed sites rank up, mainstream sites rank down, nothing is blocked."""

from __future__ import annotations

from wrf.config import SiteList

PRIORITY_SCORE = {"high": 1.0, "medium": 0.75, "low": 0.55}
UNLISTED = 0.5
MAINSTREAM = 0.15


def normalise(domain: str) -> str:
    d = domain.strip().lower()
    return d[4:] if d.startswith("www.") else d


def _matches(domain: str, listed: str) -> bool:
    """True for the domain itself or any subdomain of it (cdn.example.com ~ example.com)."""
    return domain == listed or domain.endswith("." + listed)


def domain_score(
    domain: str, sites: SiteList, learned: dict[str, float] | None = None
) -> float:
    """Score in [0, 1]. Order of precedence: listed site, mainstream, learned, unlisted.

    `learned` (per-domain scores from past runs, T15) only affects unlisted domains, so a
    user-listed site always keeps its rank and mainstream sites stay down.
    """
    d = normalise(domain)
    for site in sites.sites:
        if _matches(d, site.domain):
            return PRIORITY_SCORE[site.priority]
    if any(_matches(d, m) for m in sites.mainstream):
        return MAINSTREAM
    if learned:
        for name, value in learned.items():
            if _matches(d, normalise(name)):
                return min(1.0, max(0.0, value))
    return UNLISTED
