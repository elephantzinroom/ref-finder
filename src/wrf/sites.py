"""Domain scoring: listed sites rank up, mainstream sites rank down, nothing is blocked."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from wrf.config import SiteList

PRIORITY_SCORE = {"high": 1.0, "medium": 0.75, "low": 0.55}
UNLISTED = 0.5
KNOWN = 0.6  # a site the user's runs learned and the checks of tools/promote_learned.py passed (data/known_sites.json): ranked a little above an unknown site, below the sites of the user's own list
MAINSTREAM = 0.15


def normalise(domain: str) -> str:
    d = domain.strip().lower()
    return d[4:] if d.startswith("www.") else d


def _matches(domain: str, listed: str) -> bool:
    """True for the domain itself or any subdomain of it (cdn.example.com ~ example.com).

    "name.*" matches `name` as a whole label under any country domain (pinterest.* ~
    pinterest.de, www.pinterest.co.uk) without matching "notpinterest.com".
    """
    if listed.endswith(".*"):
        return listed[:-2] in domain.split(".")[:-1]
    return domain == listed or domain.endswith("." + listed)


def is_mainstream(domain: str, sites: SiteList) -> bool:
    """In the mainstream group (Pinterest, Wikimedia, Reddit, Imgur, wallpaper sites ...).

    A site the user listed in sites.toml is never mainstream: that is an explicit choice.
    """
    d = normalise(domain)
    if any(_matches(d, s.domain) for s in sites.sites):
        return False
    return any(_matches(d, m) for m in sites.mainstream)


MARKETPLACES = ("wildberries.ru", "wildberries.by", "wildberries.kz", "aliexpress.com", "aliexpress.ru", "ozon.ru", "ozon.by", "temu.com")  # attachment boards: shop listings (often clones) rank below everything else


def is_marketplace(domain: str) -> bool:
    d = normalise(domain)
    return any(_matches(d, m) for m in MARKETPLACES)


def candidate_is_mainstream(candidate, sites: SiteList) -> bool:
    """True if the page's domain or the image's own host is mainstream (i.pinimg.com ...)."""
    if candidate.source in ("commons-api", "met-api"):
        return False  # the original files of Commons and the Met are not a low-ranked mainstream copy (0.23)
    hosts = {candidate.domain, (urlparse(candidate.image_url or "").hostname or "")}
    return any(h and is_mainstream(h, sites) for h in hosts)


@lru_cache(maxsize=1)
def known_sites() -> tuple[str, ...]:
    """The promoted learned sites (engine results only: they get no queries of their own, only this ranking boost)."""
    try:
        return tuple(json.loads((Path(__file__).parent / "data" / "known_sites.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return ()


def is_known_gun_site(domain: str) -> bool:
    """(0.26, A4) A site the app knows as a gun / optics site: the promoted learned sites or a site of the bundled list (config/sites.toml, maker and shop lists)."""
    from wrf import config

    d = normalise(domain or "")
    if not d:
        return False
    if any(_matches(d, k) for k in known_sites()):
        return True
    try:
        return any(_matches(d, s.domain) for s in config.load_sites().sites)
    except Exception:  # noqa: BLE001 - a missing list must never stop a run
        return False


OPTICS_SITES = ("opticsplanet.com", "midwayusa.com", "sigsauer.com", "teplovizory.su", "for-gun.ru", "srmarston.com", "armsvault.com", "gearexpert.com", "brownells.com", "optics-trade.eu", "gunwatcher.com",
                "vortexoptics.com", "eotechinc.com", "aimpoint.com", "trijicon.com", "leupold.com", "thefirearmblog.com", "defensereview.com", "thearmorylife.com", "line-f.ru")


def is_optics_site(domain: str) -> bool:
    """(0.26.1) Shops and reviews of optics that the app knows by name: an attachment picture found there needs the model plus the maker OR a type word."""
    d = normalise(domain or "")
    return bool(d) and any(_matches(d, s) for s in OPTICS_SITES)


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
    if any(_matches(d, normalise(k)) for k in known_sites()):
        return KNOWN
    if learned:
        for name, value in learned.items():
            if _matches(d, normalise(name)):
                return min(1.0, max(0.0, value))
    return UNLISTED
