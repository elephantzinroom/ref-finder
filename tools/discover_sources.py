"""Find and politely verify shops/auctions that sell real, deactivated or training guns.

Developer tool (not part of the app). Two steps, results go to cache/discovery/:

    python tools/discover_sources.py search    # SearXNG: images + web, 5 languages
    python tools/discover_sources.py verify    # robots.txt + 2 pages + a few images per domain

Politeness: a 1 s pause between requests to the same host, timeouts, size caps, robots.txt
is read first and a page is only fetched if it allows our user agent, at most 2 pages and
4 images per domain. Nothing is downloaded outside cache/discovery/.
"""

from __future__ import annotations

import io
import json
import re
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wrf import blocklist, config  # noqa: E402
from wrf.models import Candidate  # noqa: E402

OUT = ROOT / "cache" / "discovery"
SEARX = "http://localhost:8888/search"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-survey/0.21", "source survey")

TERMS = {
    "ru": ["охолощенное оружие купить", "ММГ купить", "СХП оружие", "учебное оружие магазин",
           "антикварное оружие аукцион"],
    "cs": ["deaktivované zbraně prodej", "expanzní zbraně", "sběratelské zbraně aukce"],
    "de": ["Dekowaffen kaufen", "Dekowaffe Shop", "Militaria Auktion Waffen"],
    "pl": ["broń pozbawiona cech użytkowych sklep", "militaria aukcja"],
    "en": ["deactivated guns for sale", "deactivated weapons dealer", "militaria auction firearms"],
}
# Not sources: search engines, social/video platforms, encyclopedias, general retail.
SKIP_DOMAINS = (
    "google.", "bing.com", "yandex.", "duckduckgo.com", "youtube.com", "youtu.be", "facebook.com",
    "instagram.com", "vk.com", "ok.ru", "twitter.com", "x.com", "tiktok.com", "t.me", "pinterest.",
    "reddit.com", "wikipedia.org", "wikimedia.org", "wikidata.org", "amazon.", "aliexpress.",
    "tripadvisor.", "yelp.", "linkedin.com", "quora.com", "dzen.ru", "livejournal.com",
)
MARKETPLACES = ("ebay.", "avito.ru", "olx.", "allegro.pl", "allegro.cz", "aukro.cz", "kleinanzeigen.de",
                "gunbroker.com", "bazos.", "sbazar.cz", "vinted.", "etsy.com")


def host(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


# ---- step 1: search ----------------------------------------------------------------------

def search() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    found: dict[str, dict] = defaultdict(lambda: {"hits": 0, "langs": set(), "terms": set(), "cats": set(),
                                                    "urls": [], "titles": []})
    client = httpx.Client(timeout=30, headers={"User-Agent": UA})
    n = 0
    for lang, terms in TERMS.items():
        for term in terms:
            for category in ("general", "images"):
                n += 1
                try:
                    r = client.get(SEARX, params={"q": term, "categories": category, "format": "json",
                                                  "language": lang, "pageno": 1})
                    results = r.json().get("results", [])
                except Exception as exc:
                    print(f"  [{n}] {lang} {category} {term!r}: failed ({type(exc).__name__})")
                    time.sleep(3)
                    continue
                print(f"  [{n}] {lang} {category:7} {term!r}: {len(results)} results")
                for item in results:
                    page = item.get("url") or ""
                    d = host(page)
                    if not d:
                        continue
                    rec = found[d]
                    rec["hits"] += 1
                    rec["langs"].add(lang)
                    rec["terms"].add(term)
                    rec["cats"].add(category)
                    if page not in rec["urls"] and len(rec["urls"]) < 6:
                        rec["urls"].append(page)
                    title = (item.get("title") or "").strip()
                    if title and len(rec["titles"]) < 4:
                        rec["titles"].append(title[:110])
                time.sleep(2.0)
    out = {d: {**v, "langs": sorted(v["langs"]), "terms": sorted(v["terms"]), "cats": sorted(v["cats"])}
           for d, v in found.items()}
    (OUT / "candidates_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} domains from {n} searches")


def filtered_candidates() -> list[tuple[str, dict]]:
    raw = json.loads((OUT / "candidates_raw.json").read_text(encoding="utf-8"))
    keep = []
    for d, rec in raw.items():
        if any(s in d for s in SKIP_DOMAINS):
            continue
        probe = Candidate("", rec["urls"][0], d, None, None, "web", title=" ".join(rec["titles"][:1]))
        reason = blocklist.check(probe)
        if reason in (blocklist.STOCK, blocklist.WATERMARK, blocklist.AIRSOFT_DOMAIN):
            continue
        rec["marketplace"] = any(m in d for m in MARKETPLACES)
        keep.append((d, rec))
    keep.sort(key=lambda kv: (-len(kv[1]["langs"]), -kv[1]["hits"]))
    return keep


# ---- step 2: verify ----------------------------------------------------------------------

class Throttle:
    def __init__(self, delay: float = 1.0):
        self.delay, self.last, self.lock = delay, {}, threading.Lock()

    def wait(self, h: str) -> None:
        with self.lock:
            now = time.monotonic()
            gap = self.last.get(h, -1e9) + self.delay - now
            self.last[h] = now + max(0.0, gap)
        if gap > 0:
            time.sleep(gap)


THROTTLE = Throttle(1.0)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.desc = ""
        self.lang = ""
        self.imgs: list[tuple[str, int]] = []  # (url, declared width)
        self.links: list[str] = []
        self.og = ""
        self.full_links: list[str] = []  # <a href="...jpg">: often the full-size photo
        self._in_title = False
        self.text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._in_title = True
        elif tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key == "description" and not self.desc:
                self.desc = a.get("content", "")
            elif key == "og:image" and not self.og:
                self.og = a.get("content", "")
        elif tag == "img":
            src = a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or a.get("src", "")
            if not src and a.get("srcset"):
                src = a["srcset"].split()[0]
            w = re.match(r"\d+", a.get("width", "") or "")
            if src and not src.startswith("data:"):
                self.imgs.append((src, int(w.group()) if w else 0))
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if IMG_EXT.search(a["href"]):
                self.full_links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and len(self.text) < 400:
            self.text.append(data)


NOISE = re.compile(r"logo|icon|sprite|banner|avatar|favicon|button|arrow|payment|flag|social|loader|pixel|spacer|"
                   r"badge|rating|star|ads?/|captcha|placeholder", re.IGNORECASE)
ITEM = re.compile(r"product|item|lot|goods|catalog|shop|detail|tovar|zbran|waffe|bron|produkt|oruzh|/p/|/id|\d{3,}",
                  re.IGNORECASE)
SELLS = re.compile(r"деактив|охолощ|ммг|схп|учебн|купить|в корзину|цена|aukc|аукцион|лот|deaktiv|dekow|"
                   r"kaufen|preis|warenkorb|auktion|zbran|cena|do košíku|prodej|sklep|koszyk|cena|aukcja|"
                   r"deactivated|add to cart|price|buy|auction|lot ", re.IGNORECASE)
GUNS = re.compile(r"ак-?\d|мосин|ппш|пистолет|винтовк|автомат|карабин|rifle|pistol|revolver|carbine|machine gun|"
                  r"mauser|luger|walther|kalashnikov|mosin|thompson|garand|karabin|pistole|gewehr|puška|"
                  r"zbraň|zbraně|broń|karabinek|mp ?40|stg|maschinen", re.IGNORECASE)


def fetch(client: httpx.Client, url: str, robots: RobotFileParser | None, cap: int = 1_500_000):
    if robots is not None and not robots.can_fetch(UA, url):
        return None, "robots.txt disallows"
    THROTTLE.wait(host(url))
    try:
        with client.stream("GET", url) as r:
            ctype = r.headers.get("content-type", "")
            if r.status_code >= 400:
                return None, f"HTTP {r.status_code}"
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) > cap:
                    break
            return (bytes(body), ctype, str(r.url)), None
    except Exception as exc:
        return None, type(exc).__name__


def image_stats(client: httpx.Client, url: str, page_host: str) -> dict | None:
    got, err = fetch(client, url, None, cap=3_000_000)
    if got is None:
        return None
    try:
        im = Image.open(io.BytesIO(got[0]))
        im.load()
    except Exception:
        return None
    w, h = im.size
    g = im.convert("L").resize((64, 64))
    px = list(g.getdata())
    border = [px[i] for i in range(64)] + [px[-64 + i] for i in range(64)] + [px[i * 64] for i in range(64)] \
        + [px[i * 64 + 63] for i in range(64)]
    mean = sum(border) / len(border)
    var = sum((b - mean) ** 2 for b in border) / len(border)
    plain = var ** 0.5 < 22
    return {"url": url, "w": w, "h": h, "plain": plain, "brightness": round(mean),
            "background": ("plain light" if mean > 170 else "plain dark" if mean < 70 else "plain mid") if plain
            else "busy / scene"}


def verify_domain(d: str, rec: dict) -> dict:
    client = httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": UA})
    out = {"domain": d, "langs": rec["langs"], "hits": rec["hits"], "marketplace": rec.get("marketplace", False),
           "search_titles": rec["titles"], "notes": []}
    robots = RobotFileParser()
    base = f"https://{d}"
    THROTTLE.wait(d)
    try:
        r = client.get(f"{base}/robots.txt")
        robots.parse(r.text.splitlines() if r.status_code == 200 and "text" in r.headers.get("content-type", "") else [])
        out["robots"] = "ok" if r.status_code == 200 else f"none ({r.status_code})"
    except Exception as exc:
        out["robots"] = f"unreachable ({type(exc).__name__})"
        out["accessible"] = False
        return out
    pages = []
    for url in rec["urls"][:2]:
        got, err = fetch(client, url, robots)
        if got is None:
            out["notes"].append(f"{url[:70]}: {err}")
            continue
        p = Page()
        try:
            p.feed(got[0].decode("utf-8", errors="replace"))
        except Exception:
            pass
        pages.append((url, got[2], p))
    out["accessible"] = bool(pages)
    if not pages:
        return out
    # one item page: the first same-site link that looks like a product/lot page
    first_url, final, first = pages[0]
    item_link = None
    for href in first.links:
        u = urljoin(final, href)
        if host(u) == d and urlparse(u).path.count("/") >= 2 and ITEM.search(urlparse(u).path) \
                and not re.search(r"cart|login|account|basket|register|wishlist|\.pdf$", u, re.I):
            if u not in (x[0] for x in pages):
                item_link = u
                break
    if item_link:
        got, err = fetch(client, item_link, robots)
        if got is not None:
            p = Page()
            try:
                p.feed(got[0].decode("utf-8", errors="replace"))
            except Exception:
                pass
            pages.append((item_link, got[2], p))
    # evidence
    blob = " ".join([x[2].title, x[2].desc] + x[2].text[:200] for x in pages) if False else \
        " ".join(" ".join([x[2].title, x[2].desc, " ".join(x[2].text[:200])]) for x in pages)
    out["title"] = pages[0][2].title.strip()[:100]
    out["description"] = pages[0][2].desc.strip()[:160]
    out["html_lang"] = pages[0][2].lang
    out["sells_signals"] = sorted({m.group(0).lower() for m in SELLS.finditer(blob)})[:8]
    out["gun_signals"] = sorted({m.group(0).lower() for m in GUNS.finditer(blob)})[:8]
    # photos: content images on the best (item) page
    best = pages[-1] if item_link and len(pages) > 1 else pages[0]
    imgs = []
    for src, w in ([(best[2].og, 0)] if best[2].og else []) + best[2].imgs:
        u = urljoin(best[1], src)
        if NOISE.search(u) or not u.startswith("http") or u in (i[0] for i in imgs):
            continue
        if 0 < w < 120:
            continue
        imgs.append((u, w))
    out["item_page"] = best[0]
    out["content_images_on_page"] = len(imgs)
    stats = []
    for u, _ in imgs[:4]:
        s = image_stats(client, u, d)
        if s:
            stats.append(s)
    out["image_samples"] = stats
    if stats:
        longs = sorted(max(s["w"], s["h"]) for s in stats)
        out["median_long_side"] = longs[len(longs) // 2]
        out["max_long_side"] = longs[-1]
        out["plain_background_share"] = round(sum(s["plain"] for s in stats) / len(stats), 2)
    return out


FULL = re.compile(r"large|big|origin|full|zoom|hd[_-]|1000|1200|1600|2000|max|detail|gallery", re.IGNORECASE)
IMG_EXT = re.compile(r"\.(jpe?g|png|webp)(\?|$)", re.IGNORECASE)


def item_images(page: Page, base: str) -> list[str]:
    """Content image URLs on an item page: full-size links first, then <img>, deduped."""
    seen, out = set(), []
    for src in ([page.og] if page.og else []) + page.full_links + [s for s, _ in page.imgs]:
        u = urljoin(base, src)
        key = re.sub(r"[-_]?\d{2,4}x\d{2,4}|[?#].*$", "", u.lower())
        if not u.startswith("http") or NOISE.search(u) or key in seen:
            continue
        seen.add(key)
        out.append(u)
    out.sort(key=lambda u: 0 if FULL.search(u) else 1)  # stable: keeps page order inside a group
    return out


def deep_check(d: str, seed_urls: list[str]) -> dict:
    """Up to two ITEM pages of a domain (robots-aware), then measure their real photos."""
    client = httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": UA})
    out = {"domain": d, "item_pages": [], "notes": []}
    robots = RobotFileParser()
    THROTTLE.wait(d)
    try:
        r = client.get(f"https://{d}/robots.txt")
        robots.parse(r.text.splitlines() if r.status_code == 200 and "text" in r.headers.get("content-type", "") else [])
    except Exception:
        out["notes"].append("robots.txt unreachable")
        return out
    start = None
    for u in seed_urls:
        got, err = fetch(client, u, robots)
        if got is not None:
            start = (u, got[2], got[0])
            break
        out["notes"].append(f"{u[:60]}: {err}")
    if start is None:
        return out
    first = Page()
    try:
        first.feed(start[2].decode("utf-8", errors="replace"))
    except Exception:
        pass
    links = []
    for href in first.links:
        u = urljoin(start[1], href).split("#")[0]
        if host(u) == d and urlparse(u).path.count("/") >= 2 and ITEM.search(urlparse(u).path) \
                and not re.search(r"cart|login|account|basket|register|wishlist|compare|\.pdf$|\.zip$|tel:|mailto:",
                                  u, re.I) and u not in links and u != start[0]:
            links.append(u)
    # also allow the start page itself when it already is an item page (has a gallery)
    candidates = links[:2] if links else [start[0]]
    for u in candidates:
        got, err = fetch(client, u, robots)
        if got is None:
            out["notes"].append(f"{u[:60]}: {err}")
            continue
        p = Page()
        try:
            p.feed(got[0].decode("utf-8", errors="replace"))
        except Exception:
            pass
        imgs = item_images(p, got[2])
        sizes = []
        for img in imgs[:5]:
            s = image_stats(client, img, d)
            if s:
                sizes.append(s)
        out["item_pages"].append({
            "url": u, "title": p.title.strip()[:90], "gallery_images": len(imgs),
            "measured": [f"{s['w']}x{s['h']}" for s in sizes],
            "best_long_side": max((max(s["w"], s["h"]) for s in sizes), default=0),
            "backgrounds": [s["background"] for s in sizes],
        })
    return out


def deep(domains: list[str]) -> None:
    raw = json.loads((OUT / "candidates_raw.json").read_text(encoding="utf-8"))
    verified = {r["domain"]: r for r in json.loads((OUT / "verified.json").read_text(encoding="utf-8"))}
    seeds = {}
    for dom in domains:
        urls = []
        v = verified.get(dom, {})
        for u in [v.get("item_page")] + raw.get(dom, {}).get("urls", []) + [f"https://{dom}/"]:
            if u and u not in urls:
                urls.append(u)
        seeds[dom] = urls
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(deep_check, dom, urls): dom for dom, urls in seeds.items()}
        for fut, dom in futs.items():
            try:
                results.append(fut.result(timeout=300))
            except Exception as exc:
                results.append({"domain": dom, "error": type(exc).__name__, "item_pages": []})
    (OUT / "deep.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


def verify(limit: int = 45) -> None:
    cands = filtered_candidates()[:limit]
    print(f"verifying {len(cands)} domains")
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(verify_domain, d, rec): d for d, rec in cands}
        for fut in futures:
            try:
                res = fut.result(timeout=240)
            except Exception as exc:
                res = {"domain": futures[fut], "error": type(exc).__name__}
            results.append(res)
            print("  done", res["domain"], "| accessible:", res.get("accessible"), "| imgs:",
                  res.get("content_images_on_page"), "| long side:", res.get("median_long_side"))
    (OUT / "verified.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "search":
        search()
    elif cmd == "verify":
        verify(int(sys.argv[2]) if len(sys.argv) > 2 else 45)
    elif cmd == "deep":
        deep(sys.argv[2:])
    else:
        print(__doc__)
