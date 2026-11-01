"""DEVELOPER-ONLY: build src/wrf/data/site_indexes.json, the offline name indexes of single sites (site_index.py).

    python tools/build_site_index.py                    # every site below
    python tools/build_site_index.py candrsenal.com     # one site

Polite, like the app: robots.txt is read first (wrf.guard.PageFetcher), one request per second or the site's Crawl-delay, an honest User-Agent, no login, no workaround.
Only pages and files the sites' own gallery page / sitemap list are used; the sites' search pages are never used here.

  candrsenal.com  the Arms Gallery page (https://candrsenal.com/arms-gallery/): one poster PNG per gun, the file names carry year, country, type, maker and model.
  pragueranger.cz the sitemap's /guns/<slug>/ pages (English versions): one page per range gun; its photos are read when that gun is searched.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import expand, guard  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "src" / "wrf" / "data" / "site_indexes.json"
THUMB = re.compile(r"-\d+x\d+\.(?:png|jpe?g)$|cropped|/300\.png$", re.I)


def candrsenal(fetch) -> dict:
    page = fetch("https://candrsenal.com/arms-gallery/")
    if not isinstance(page, str):
        raise SystemExit("candrsenal.com: the Arms Gallery page could not be read (robots.txt or the site)")
    urls = [u for u in dict.fromkeys(re.findall(r'(?:src|href)=["\']([^"\']+/uploads/\d{4}/\d\d/[^"\']+\.png)', page, re.I)) if not THUMB.search(u)]
    rows = []
    for u in urls:
        stem = Path(unquote(urlparse(u).path)).stem
        words = re.sub(r"[-_]+", " ", stem).strip()
        if not re.match(r"^\d{4}", words):  # the gallery's posters start with the year; the rest (logos, banners) is not a gun
            continue
        rows.append({"t": words, "p": "https://candrsenal.com/arms-gallery/", "i": [u]})
    return {"built": time.strftime("%Y-%m-%d"), "kind": "images", "poster": True, "credit": "C&Rsenal (candrsenal.com)", "note": "Arms Gallery posters: 3-4 photos of one gun each, a title banner and a faint watermark", "rows": rows}


def pragueranger(fetch) -> dict:
    sm = fetch("https://www.pragueranger.cz/sitemap.xml", kinds=("xml", "html", "text"))
    if not isinstance(sm, str):
        raise SystemExit("pragueranger.cz: the sitemap could not be read")
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sm)
    subs = [u for u in locs if u.endswith(".xml")]
    for sub in subs:
        t = fetch(sub, kinds=("xml", "html", "text"))
        if isinstance(t, str):
            locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", t)
    rows = []
    for u in dict.fromkeys(locs):
        path = urlparse(u).path
        m = re.fullmatch(r"/guns/([a-z0-9][a-z0-9-]*)/?", path)  # English pages only (/cz/guns/... are the same guns in another language); never /guns/category/...
        if not m or m.group(1) in {"category", "page"}:
            continue
        rows.append({"t": m.group(1).replace("-", " "), "p": u})
    return {"built": time.strftime("%Y-%m-%d"), "kind": "pages", "credit": "Prague Ranger (pragueranger.cz)", "image_path": "/upload/", "note": "range gun pages from the sitemap", "rows": rows}


def spas12(fetch) -> dict:
    """spas-12.com is a Wix site whose own search finds nothing: a hand-made list of its pages about the gun itself (R23 step 2). robots.txt blocks only ?lightbox= and gallery-script paths."""
    pages = ["https://www.spas-12.com/development-of-the-spas-12", "https://www.spas-12.com/single-post/2014/03/02/determining-your-spas-12-receiver-style",
             "https://www.spas-12.com/single-post/2015/03/28/the-formidable-spas-12-shotgun", "https://www.spas-12.com/single-post/2016/10/21/new-article-with-very-early-spas-12",
             "https://www.spas-12.com/single-post/2016/04/12/the-spas-12-still-in-service"]
    rows = [{"t": "spas 12", "p": u} for u in pages if isinstance(fetch(u), str)]  # a page robots.txt or the site refuses is left out
    return {"built": time.strftime("%Y-%m-%d"), "kind": "pages", "credit": "The SPAS 12 Project (spas-12.com)", "note": "hand-made list of the project's pages about the gun", "rows": rows}


AIR_SLUG = re.compile(r"airsoft|airgun|air-gun|softair|vzduch|co2|gbb|gas-|plyn|bb-|replika|replica|kuliov|kulicov|6mm|4-5mm|diabolo|hracka|sachtov|expansion", re.I)


def zbranepresov(fetch) -> dict:
    """zbranepresov.sk (BLACKMARKET, Slovak gun shop; note O.2): the product pages of its sitemap, matched by the readable product name; its "Kategorie D" (airsoft, air, gas) products are
    left out by words in the address (the run's own airsoft rules drop what slips through). robots.txt allows product pages and /image/ (search is disallowed: never used), Crawl-delay 5."""
    sm = fetch("https://www.zbranepresov.sk/sitemap.xml", kinds=("xml", "html", "text"))
    if not isinstance(sm, str):
        raise SystemExit("zbranepresov.sk: the sitemap could not be read")
    maps = [u for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sm) if "products" in u]
    rows, seen = [], set()
    for m in maps:
        t = fetch(m, kinds=("xml", "html", "text"))
        for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", t) if isinstance(t, str) else []:
            slug = urlparse(u).path.strip("/").rsplit("/", 1)[-1]
            if u in seen or len(slug) < 5 or AIR_SLUG.search(slug):
                continue
            seen.add(u)
            rows.append({"t": slug.replace("-", " "), "p": u})
    return {"built": time.strftime("%Y-%m-%d"), "kind": "pages", "credit": "BLACKMARKET (zbranepresov.sk)", "image_path": "/image/", "note": "product pages from the sitemap, airsoft / air / gas products left out", "rows": rows}


BUILDERS = {"zbranepresov.sk": zbranepresov, "candrsenal.com": candrsenal, "pragueranger.cz": pragueranger, "spas-12.com": spas12}


def main() -> int:
    want = sys.argv[1:] or list(BUILDERS)
    data = {"version": 1, "sites": {}}
    if OUT.exists():
        data = json.loads(OUT.read_text(encoding="utf-8"))
    fetch = guard.PageFetcher(max_bytes=8_000_000)
    for d in want:
        data["sites"][d] = BUILDERS[d](fetch)
        print(d, len(data["sites"][d]["rows"]), "rows")
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
