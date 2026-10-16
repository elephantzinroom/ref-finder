"""Developer tool: quick polite check of named domains (T36+ surveys).

    python tools/check_domains.py spartanat.com gunsweek.com ...

Per domain: robots.txt (allowed? Crawl-delay), the home page (title, gun words, game/airsoft words, licence words,
images) and what the search index reports for pictures of that domain (SearXNG images, "<domain> <term>"):
count, median long side, share >= 1200 px. Same politeness as tools/discover_sources.py. Output goes to
cache/discovery/more/checked.json and a one-line summary per domain on screen.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover_more as dm  # noqa: E402
import discover_sources as ds  # noqa: E402

TERMS = ("rifle pistol", "gun photo")


def index_sizes(client: httpx.Client, domain: str) -> dict:
    sizes: list[int] = []
    pages: set[str] = set()
    for term in TERMS:
        for item in dm.searx(client, f"{domain} {term}", "images", "en"):
            if domain in (item.get("url") or "") + (item.get("img_src") or ""):
                m = re.match(r"(\d+)\s*[x×]\s*(\d+)", str(item.get("resolution")))
                if m:
                    sizes.append(max(int(m.group(1)), int(m.group(2))))
                pages.add(item.get("url") or "")
        time.sleep(2.0)
    if not sizes:
        return {"n": 0}
    return {"n": len(sizes), "median": int(statistics.median(sizes)), "max": max(sizes),
            "share_1200": round(sum(s >= 1200 for s in sizes) / len(sizes), 2), "pages": sorted(pages)[:3]}


def check(client: httpx.Client, domain: str) -> dict:
    rec = {"urls": [f"https://{domain}/"], "langs": [], "hits": 0, "titles": []}
    out = ds.verify_domain(domain, rec)
    out["more"] = dm.signals(domain, rec)
    out["index"] = index_sizes(client, domain)
    return out


if __name__ == "__main__":
    domains = sys.argv[1:]
    if not domains:
        print(__doc__)
        sys.exit(0)
    client = httpx.Client(timeout=40, headers={"User-Agent": ds.UA})
    results = []
    for d in domains:
        r = check(client, d)
        results.append(r)
        m, ix = r.get("more", {}), r.get("index", {})
        print(f"{d:30} acc={str(r.get('accessible'))[:1]} robots={str(r.get('robots'))[:12]:12} cd={m.get('crawl_delay')} "
              f"gun={m.get('guns')} game={m.get('game_words')} airsoft={m.get('airsoft_words')} lic={','.join(m.get('licence', []))[:20]} "
              f"idx={ix.get('n')}/{ix.get('median')}/{ix.get('share_1200')} imgs={r.get('content_images_on_page')} "
              f"title={(r.get('title') or '')[:45]!r}", flush=True)
    out = ds.ROOT / "cache" / "discovery" / "more" / "checked.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
