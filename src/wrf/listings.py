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
        if is_listing(c, keys):
            if on_drop is not None:
                on_drop(c, "a category / listing page: its title names no gun")
        else:
            kept.append(c)
    return kept, len(candidates) - len(kept)
