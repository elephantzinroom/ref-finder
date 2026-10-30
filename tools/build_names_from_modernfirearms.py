"""DEVELOPER-ONLY: collect gun names, countries and variants from modernfirearms.net (NEXT_TASKS_2 section 22).

    python tools/build_names_from_modernfirearms.py sitemap          # URL list from the site's sitemaps (a few requests)
    python tools/build_names_from_modernfirearms.py pages 20         # read up to 20 more gun pages (resumable)
    python tools/build_names_from_modernfirearms.py merge            # merge the facts into src/wrf/data/origins.json

Only NAMES and FACTS are stored (model name, variant names, country, type, page URL); never the article text or
photos (the encyclopedia is (c) Maxim Popenker, credited here and in docs/DECISIONS.md). Politeness: its robots.txt
asks Crawl-delay 20 s, which this script keeps (cap 30 s); descriptive User-Agent with a project URL placeholder, no
personal information. Progress is kept in cache/discovery/modernfirearms.json so a long run can be stopped and resumed.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "cache" / "discovery" / "modernfirearms.json"
ORIGINS = ROOT / "src" / "wrf" / "data" / "origins.json"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-names-builder/0.21", "developer script")
BASE = "https://modernfirearms.net"
DELAY = 20.0

# folder words in the URL ("bulgaria-assault-rifles") -> ISO code used by origins.json
COUNTRIES = {
    "russia": "RU", "ussr": "SU", "u-s-a": "US", "usa": "US", "germany": "DE", "austria": "AT", "switzerland": "CH",
    "czech-republic": "CZ", "czechoslovakia": "CS", "slovakia": "SK", "poland": "PL", "ukraine": "UA", "belarus": "BY",
    "bulgaria": "BG", "romania": "RO", "hungary": "HU", "serbia": "RS", "yugoslavia": "YU", "croatia": "HR",
    "finland": "FI", "sweden": "SE", "norway": "NO", "denmark": "DK", "belgium": "BE", "france": "FR", "italy": "IT",
    "spain": "ES", "portugal": "PT", "united-kingdom": "GB", "great-britain": "GB", "israel": "IL", "turkey": "TR",
    "iran": "IR", "china": "CN", "japan": "JP", "south-korea": "KR", "north-korea": "KP", "india": "IN",
    "pakistan": "PK", "brazil": "BR", "argentina": "AR", "south-africa": "ZA", "canada": "CA", "australia": "AU",
    "georgia": "GE", "armenia": "AM", "azerbaijan": "AZ", "kazakhstan": "KZ", "singapore": "SG", "taiwan": "TW",
    "greece": "GR", "netherlands": "NL", "slovenia": "SI", "estonia": "EE", "lithuania": "LT", "latvia": "LV",
}
TYPES = ("assault-rifles", "civilian-rifles", "grenade-launchers", "handguns", "machineguns", "machine-guns",
         "military-rifles", "shotguns", "sniper-rifles", "submachine-guns", "anti-tank-rifles", "combat-shotguns")


def wait(last: list[float]) -> None:
    gap = last[0] + DELAY - time.monotonic()
    if gap > 0:
        time.sleep(gap)
    last[0] = time.monotonic()


def load() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"urls": [], "guns": {}}


def save(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def parse_url(url: str) -> dict | None:
    """/en/<type>/<country>-<type>/<slug>/ -> {type, country, slug}; None for non-gun pages."""
    parts = [p for p in unquote(urlparse(url).path).split("/") if p]
    if len(parts) < 4 or parts[0] != "en":
        return None
    kind, folder, slug = parts[1], parts[2], parts[-1]
    country = next((code for word, code in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[0]))
                    if folder.startswith(word + "-")), None)
    name = re.sub(r"-\d+$", "", slug).replace("-", " ").strip()  # the site appends -2 to repeated slugs
    return {"type": kind, "country": country, "slug": slug, "name_from_url": name, "url": url}


def sitemap_urls(client: httpx.Client, last: list[float]) -> list[str]:
    wait(last)
    idx = client.get(f"{BASE}/sitemap.xml").text
    urls: list[str] = []
    for sm in re.findall(r"<loc>([^<]+sitemap[^<]*\.xml)</loc>", idx):
        wait(last)
        urls += re.findall(r"<loc>([^<]+)</loc>", client.get(sm).text)
    return [u for u in dict.fromkeys(urls) if parse_url(u)]


def read_page(client: httpx.Client, url: str) -> dict:
    """Names and facts of one gun page: the H1/title and the 'also known as' style variant line. Text is not kept."""
    html = client.get(url).text
    title = re.sub(r"\s+", " ", (re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S) or [""])[0])
    title = re.sub(r"<[^>]+>", "", title).strip()
    # the page has no reliable 'also known as' line (a sidebar lists other guns), so only the H1 is read
    return {"title": title[:120], "variants": []}


def merge(state: dict) -> tuple[int, int]:
    from wrf.origin import normalise  # noqa: PLC0415

    sys.path.insert(0, str(ROOT / "src"))
    data = json.loads(ORIGINS.read_text(encoding="utf-8"))
    by_name = {normalise(n): e for e in data["entries"] for n in e["n"]}
    added = enriched = 0
    for g in state["guns"].values():
        if not g.get("title"):
            continue  # only guns whose page was read: URL slugs alone are too rough to become search names
        names = [n for n in [g.get("title"), g.get("name_from_url"), *g.get("variants", [])] if n]
        hit = next((by_name[normalise(n)] for n in names if normalise(n) in by_name), None)
        if hit:
            new = [n for n in names if normalise(n) not in {normalise(x) for x in hit["n"]}]
            if new:
                hit["n"] += new
                enriched += 1
        elif g.get("country"):
            data["entries"].append({"q": "MF:" + g["slug"], "n": list(dict.fromkeys(names)), "c": [g["country"]]})
            added += 1
    data["count"] = len(data["entries"])
    data["source"] = data["source"].split(" + ")[0] + " + names/facts from modernfirearms.net (c) Maxim Popenker"
    ORIGINS.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return added, enriched


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    state = load()
    client = httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True)
    last = [0.0]
    if cmd == "sitemap":
        state["urls"] = sitemap_urls(client, last)
        for u in state["urls"]:
            info = parse_url(u)
            state["guns"].setdefault(info["slug"], info)
        save(state)
        print(len(state["urls"]), "gun pages listed;", sum(1 for g in state["guns"].values() if g["country"]), "with a country")
    elif cmd == "pages":
        todo = [g for g in state["guns"].values() if "title" not in g][: int(sys.argv[2]) if len(sys.argv) > 2 else 20]
        for g in todo:
            wait(last)
            try:
                g.update(read_page(client, g["url"]))
            except httpx.HTTPError as exc:
                print("skip", g["url"], type(exc).__name__)
                continue
            save(state)
            print(g["slug"], "->", g["title"], g["variants"][:3], flush=True)
    elif cmd == "merge":
        print("added %d new guns, enriched %d existing ones" % merge(state))
    else:
        print(__doc__)
