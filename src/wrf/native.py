"""The "native share" (0.23, note Q): how many board pictures come from sites of the gun's HOME country (its country-code domain, or a seed of its home region). Yandex leans to Russian
sites: the Howa Type 20 board had 16 pictures from .ru / .kz / dzen of 79 and almost no Japanese site. The number is shown in Details and the panel report, so the effect of the
direct national sources can be measured. Pure."""

from __future__ import annotations

from urllib.parse import urlparse

TLDS = {
    "JP": ("jp",), "CZ": ("cz",), "CS": ("cz", "sk"), "SK": ("sk",), "RS": ("rs",), "YU": ("rs", "hr", "ba", "si", "mk", "me"), "FI": ("fi",), "IT": ("it",), "ZA": ("za",),
    "FR": ("fr",), "AT": ("at",), "DE": ("de",), "CH": ("ch",), "RU": ("ru", "su"), "SU": ("ru", "su"), "PL": ("pl",), "IL": ("il",), "BE": ("be",), "SE": ("se",), "NO": ("no",),
    "ES": ("es",), "BR": ("br",), "TR": ("tr",), "KR": ("kr",), "CN": ("cn",), "HU": ("hu",), "RO": ("ro",), "BG": ("bg",), "UA": ("ua",), "GB": ("uk",), "US": ("us", "gov", "mil", "edu"),
    "AU": ("au",), "CA": ("ca",), "NZ": ("nz",), "IE": ("ie",),
}
ENGLISH = {"US", "GB", "AU", "CA", "NZ", "IE"}  # (0.26) home countries whose sites mostly sit on .com / .net / .org: those count when the app knows the site as a gun site
MIXED = {"com", "net", "org", "info", "eu"}


def host_of(c) -> str:
    return (urlparse(c.page_url or c.image_url or "").hostname or c.domain or "").lower()


def is_native(c, countries, seed_domains=()) -> bool:
    host = host_of(c)
    tld = host.rsplit(".", 1)[-1]
    tlds = {t for code in countries for t in TLDS.get(code.upper(), ())}
    if tld in tlds or any(host == d or host.endswith("." + d) for d in seed_domains):
        return True
    if tld in MIXED and any(code.upper() in ENGLISH for code in countries):
        from wrf import sites

        return sites.is_known_gun_site(host)  # 762precision.com, gundigest.com ...: American sites with no country code
    return False


def share(board: dict, countries, seed_domains=()) -> tuple[int, int]:
    """(pictures from home-country sites, all pictures) of a board {section: [records]}."""
    recs = [r for sec in board.values() for r in sec]
    return sum(1 for r in recs if is_native(r.candidate, countries, seed_domains)), len(recs)
