"""DEVELOPER-ONLY: test many candidate sites the way the app would read them (R23 / R26: maker sites, enthusiast sites, range menus, country sites).

    python tools/survey_extra.py <list.json> <out.json> [--threads 6]

list.json: [{"domain": "sigsauer.com", "gun": "P320", "kind": "maker", "country": "US", "templates": ["https://www.sigsauer.com/search?q={q}"]}, ...]
(`templates` is optional: without it the usual search-page forms are tried, one after the other, until one yields item pages that name the gun).

Per site, with the app's own page reader (robots.txt, 1 s per host or the site's Crawl-delay, size cap, User-Agent from config): robots answer for the front page,
hijack check, a login / script wall, the first search page that works, the item pages and pictures it gives, the share of those the app's blocklist would drop
(airsoft / replica / game words), and the pixel sizes of up to 6 pictures (first 300 KB each). Nothing here is part of the app; nothing is written but the result.
"""

from __future__ import annotations

import io
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote_plus

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import blocklist, config, direct, expand, guard, origin, spam  # noqa: E402

AUTO = ["/?s={q}", "/search?q={q}", "/search?query={q}", "/search/?q={q}", "/search?search={q}", "/?search={q}", "/catalogsearch/result/?q={q}", "/search?type=product&q={q}",
        "/search/{q}", "/?q={q}", "/index.php?s={q}", "/szukaj?q={q}", "/hledani?q={q}", "/suche?q={q}", "/recherche?q={q}", "/zoeken?q={q}", "/ara?q={q}", "/search.php?q={q}"]
WALL = re.compile(r"(captcha|are you a robot|access denied|enable javascript|checking your browser|cf-browser-verification|just a moment|attention required)", re.I)
BLOCKED_KINDS = {"airsoft": 0}


def sizes(urls: list[str], n: int = 6) -> list[tuple[int, int]]:
    from PIL import Image

    out = []
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=20, follow_redirects=True) as c:
        for u in urls[:n]:
            try:
                with c.stream("GET", u) as r:
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > 300_000:
                            break
                out.append(Image.open(io.BytesIO(data)).size)
            except Exception:
                out.append((0, 0))
            time.sleep(1.0)
    return out


def one(entry: dict) -> dict:
    domain, gun = entry["domain"], entry["gun"]
    host = entry.get("host") or domain
    res: dict = {**entry, "robots_front": None, "hijack": None, "wall": None, "template": None, "pages": [], "pictures": 0, "blocked_by_words": 0, "sizes": [], "median_long_side": None, "share_1200": None}
    fetch = guard.PageFetcher(max_bytes=expand.PAGE_BYTES)
    try:
        front = fetch(f"https://{host}/")
        res["robots_front"] = "disallowed" if front is guard.DISALLOWED else ("unreadable" if not isinstance(front, str) else "ok")
        if isinstance(front, str):
            res["hijack"] = spam.hijack_reason(front, None, domain)
            res["wall"] = bool(WALL.search(front[:6000])) and len(front) < 20000
            res["front_bytes"] = len(front)
        if res["robots_front"] != "ok" or res["hijack"]:
            return res
        bl = blocklist.load()
        o = origin.lookup(gun)
        for t in entry.get("templates") or [f"https://{host}{p}" for p in AUTO]:
            if not fetch.allowed(t.format(q=quote_plus(gun))):
                res.setdefault("search_disallowed", []).append(t)
                continue
            cands, _ = direct.run(gun, o, fetch, bl, sites={domain: t}, max_items=4)
            if cands:
                res["template"] = t
                res["pages"] = sorted({c.page_url for c in cands})[:6]
                res["pictures"] = len(cands)
                res["blocked_by_words"] = sum(1 for c in cands if blocklist.check(c, bl))
                imgs = [c.image_url for c in cands if not blocklist.check(c, bl)]
                sz = sizes(list(dict.fromkeys(imgs)), 6)
                res["sizes"] = sz
                longs = [max(w, h) for w, h in sz if w]
                if longs:
                    res["median_long_side"] = int(statistics.median(longs))
                    res["share_1200"] = round(sum(1 for x in longs if x >= 1200) / len(longs), 2)
                break
    except Exception as exc:  # a site that breaks the reader is a finding
        res["error"] = f"{type(exc).__name__}: {exc}"
    return res


def main() -> int:
    items = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2])
    threads = int(sys.argv[sys.argv.index("--threads") + 1]) if "--threads" in sys.argv else 6
    results = []
    with ThreadPoolExecutor(threads) as ex:
        for r in ex.map(one, items):
            results.append(r)
            out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{r['domain']:<34} front={r['robots_front']} hijack={bool(r['hijack'])} wall={r['wall']} tmpl={r['template']} pics={r['pictures']} words={r['blocked_by_words']} med={r['median_long_side']} >=1200:{r['share_1200']} {r.get('error','')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
