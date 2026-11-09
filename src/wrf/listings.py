"""Category and listing pages whose title names no gun are dropped before anything is downloaded (0.21.0).

pifpafgun.ru/catalog/mmg-oruzhie/ ("ММГ оружие ... Детское ...") lists dozens of guns, so a picture from it says nothing about OURS. A page counts as a listing
when its address has a catalogue / category word as a folder AND neither the title, the last part of the address nor the picture's file name names our gun.
The page of one product (a title with the gun's name) and a search result titled with the name are never touched. Pure.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

from wrf import config, rivals

LISTING_FOLDERS = {
    "catalog", "catalogue", "katalog", "category", "categories", "kategoriya", "kategorie", "kategorien", "product-category", "product_category", "collections",
    "collection", "tag", "tags", "brand", "brands", "razdel", "section", "rubrika", "shop", "store", "market", "offers", "listing", "listings", "browse",
    "firearms", "handguns", "rifles", "shotguns", "pistols", "guns", "weapons", "oruzhie", "orujie", "assortiment", "cennik", "price", "prices", "pricing", "prays", "preise", "ceny",  # (0.26, A6: shop category and price pages)
}


def folders(url: str | None) -> list[str]:
    return [p.lower() for p in unquote(urlparse(url or "").path).split("/") if p]


def is_listing(c, keys: set[str]) -> bool:
    """A catalogue / category page that names no gun of ours (title, last folder, file name)."""
    parts = folders(c.page_url)
    if len(parts) < 2 or not any(p in LISTING_FOLDERS for p in parts[:-1]) or not parts[-1]:
        return False  # the folder word must lead somewhere: "/catalog/mmg-oruzhie/", not the single page "/shop"
    last = re.sub(r"[-_]+", " ", parts[-1])
    texts = (c.title or "", last, rivals.file_text(c))
    return not any(rivals.names_ours(t, keys) for t in texts)


def drop_listing_pages(candidates: list, gun: str, on_drop=None) -> tuple[list, int]:
    """(kept, dropped). Nothing is dropped for the placeholder gun or when the rules are off."""
    if gun == "gun" or not config.GUN_RULES:
        return candidates, 0
    keys = rivals.naming_keys(gun)
    if not keys:
        return candidates, 0
    kept = []
    for c in candidates:
        if unspecific_page(c, keys):  # (0.24.2: also a search page, a Pinterest pin or a category page of a forum that names no gun of ours)
            if on_drop is not None:
                on_drop(c, "a category / listing / search page or pin: its title names no gun")
        else:
            kept.append(c)
    return kept, len(candidates) - len(kept)


_SEARCHY = re.compile(r"(?i)(?:/search|/poisk|/suche|[?&](?:q|s|query|text|search|keyword|k)=|поиск)")
_GENERIC_TITLE = re.compile(r"(?i)^(?:купля[- ]продажа|pin on|pinterest\s*$|other\s*$|log in|перейти на страницу)")  # forum category pages, pins and button texts used as titles
_GENERIC_PAGE_HOSTS = ("pinterest.", "pinimg.com")
# (0.26, A6) a list of guns, not a page about one: "50 Most Popular Guns", "Top 10 ...", "Топ-35 ...", "The best 12 ..."
_LISTICLE = re.compile(r"(?i)(?:\b\d{1,3}\s+(?:most|best|greatest|top|popular|famous|coolest)\b|\b(?:top|best)[\s-]*\d{1,3}\b|топ[\s-]*\d{1,3}|\b\d{1,3}\s+(?:лучших|самых))")


def unspecific_page(c, keys: set[str]) -> bool:
    """0.24.1 (notes V.6 / W.5 / Y.5): a picture found on a page that says nothing about OUR gun and is a shop's search page, a category page or a Pinterest pin: the title, the page
    address and the file name name no gun of ours, and the address is a search / listing / pin page. Used for pictures found by page expansion and by the reference match."""
    texts = (c.title or "", rivals.file_text(c), " ".join(folders(c.page_url)[-1:]).replace("-", " "))
    if any(rivals.names_ours(t, keys) for t in texts):
        return False
    url = unquote(c.page_url or "")
    host = (urlparse(url).hostname or "")
    return bool(_GENERIC_TITLE.search((c.title or "").strip()) or _SEARCHY.search(url) or _SEARCHY.search(c.title or "") or is_listing(c, keys)
                or _LISTICLE.search(c.title or "")
                or (bool((c.title or "").strip()) and any(h in (host or c.domain or "") for h in _GENERIC_PAGE_HOSTS)))  # (0.26, A6) a Pinterest board / pin with a title that names no gun of ours ("Tactical gear", "Guns")
