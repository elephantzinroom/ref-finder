r"""DEVELOPER-ONLY (0.23, note R): promote the user's LEARNED sites to built-in known sites, through a pick table. The learned file itself is never shipped.

    python tools\promote_learned.py [cache\learned_sites.json] [--min-runs 2] [--min-score 0.2]

For every domain the user's runs learned that is good enough (seen in at least --min-runs runs, score at least --min-score, not mainstream, not already known, not blocked):
robots.txt (guard.PageFetcher: the app's own reader, 1 s per host, Crawl-delay), the hijack check, the airsoft / replica / game word sample of the stored sample pages, and the
picture size of up to 4 pictures of those pages. A domain that passes goes to src/wrf/data/known_sites.json with its region and ACCESS METHOD "engine results only" (these sites
have no search page the app reads; they get NO queries of their own, only a ranking boost when they turn up) and its COVERS tags (none = everything). The table of every decision
(promoted and rejected, with the reason) is build/LEARNED_PROMOTION.md.

The user's learned BLOCK list is merged into the blocklist the same way (data/regions.toml [blocked.learned]): only the entries with a real reason (airsoft / replica / game words,
spam words). The ones that say "hijacked: title says nothing about firearms ... page language is not one of ..." are the old language guard, which also caught real gun sites
(memo-randum.net, gunszip.org): they are NOT shipped as blocks and are listed in the table for the user to look at.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wrf import blocklist, config, expand, guard, learned, sites, spam  # noqa: E402

OUT = ROOT / "src" / "wrf" / "data" / "known_sites.json"
TABLE = ROOT / "build" / "LEARNED_PROMOTION.md"
SHIP_BLOCKS = {"krakatoa.gg", "popadiv10.ru", "gunsbroker.ru"}  # chosen by hand from the user's learned block list: airsoft / game / spam sites. NOT shipped: the "title says nothing about firearms" ones (old language guard; memo-randum.net, gunszip.org are real gun sites) and dsarms.com / magnumresearch.com (real makers whose pages the word check tripped on)
BLOCKS_OUT = ROOT / "src" / "wrf" / "data" / "learned_blocks.json"


def sizes(urls: list[str], n: int = 4) -> list[int]:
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
                out.append(max(Image.open(io.BytesIO(data)).size))
            except Exception:
                out.append(0)
            time.sleep(1.0)
    return out


def check(domain: str, pages: list[str], bl) -> tuple[bool, str]:
    fetch = guard.PageFetcher(max_bytes=expand.PAGE_BYTES)
    front = fetch(f"https://{domain}/")
    if front is guard.DISALLOWED:
        return False, "robots.txt disallows"
    if not isinstance(front, str):
        return False, "front page unreadable"
    why = spam.hijack_reason(front, None, domain)
    if why:
        return False, f"hijack check: {why}"
    images: list[str] = []
    for url in pages[:2]:
        html = fetch(url)
        if html is guard.DISALLOWED or not isinstance(html, str):
            continue
        trip = guard.page_trips(html, bl)
        if trip:
            return False, f"page words: {trip}"
        got, _, _ = expand.parse_page(html, url)
        images += got
    if not images:
        return False, "no pictures on the stored sample pages"
    long_sides = [s for s in sizes(images) if s]
    if not long_sides:
        return False, "pictures could not be measured"
    med = int(statistics.median(long_sides))
    return (med >= 800), f"median picture {med} px of {len(long_sides)} measured"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", nargs="?", default=str(ROOT / "cache" / "learned_sites.json"))
    ap.add_argument("--min-runs", type=int, default=2)
    ap.add_argument("--min-score", type=float, default=0.2)
    args = ap.parse_args(argv)
    path = Path(args.file)
    if not path.is_file():
        print("no learned_sites.json at", path, ": promotion skipped")
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    sl = config.load_sites()
    bl = blocklist.load()
    known = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    rows, cands = [], {}
    for region, entries in data.get("regions", {}).items():
        for dom, e in entries.items():
            c = cands.setdefault(dom, {"runs": 0, "score": 0.0, "regions": [], "pages": []})
            c["runs"] += e.get("runs", 0)
            c["score"] = max(c["score"], e.get("score", 0.0))
            c["regions"].append(region)
            c["pages"] += e.get("pages", [])
    for dom, c in sorted(cands.items(), key=lambda kv: -kv[1]["score"]):
        if c["runs"] < args.min_runs or c["score"] < args.min_score:
            continue
        if sites.is_mainstream(dom, sl) or any(blocklist.domain_matches(dom, d) for d in learned.NOT_SOURCES):
            rows.append((dom, "no", "mainstream or a platform: never a source"))
        elif any(blocklist.domain_matches(dom, d) for d in bl.airsoft_domains) or dom in known:
            rows.append((dom, "no", "already blocked as airsoft" if dom not in known else "already known"))
        else:
            ok, why = check(dom, c["pages"], bl)
            rows.append((dom, "YES" if ok else "no", why))
            if ok:
                known[dom] = {"region": c["regions"][0], "access": "engine results only", "covers": [], "score": round(c["score"], 3), "runs": c["runs"]}
    OUT.write_text(json.dumps(known, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Learned sites -> built-in known sites (tools/promote_learned.py)", "", f"From {path.name}: {len(cands)} learned domains; {sum(1 for r in rows if r[1] == 'YES')} promoted, {sum(1 for r in rows if r[1] == 'no')} rejected.", "",
             "| domain | promoted | reason |", "|---|---|---|", *[f"| {d} | {p} | {w} |" for d, p, w in rows], "", "## Learned block list", "", "| domain | reason | shipped |", "|---|---|---|"]
    for dom, why in data.get("blocked", {}).items():
        lines.append(f"| {dom} | {str(why)[:110].replace('|', '/')} | {'yes (learned_blocks.json)' if dom in SHIP_BLOCKS else 'NO: looks like a real gun site or maker (the old guard may have been wrong); the user decides'} |")
    BLOCKS_OUT.write_text(json.dumps(sorted(d for d in data.get("blocked", {}) if d in SHIP_BLOCKS), indent=1) + chr(10), encoding="utf-8")
    TABLE.parent.mkdir(parents=True, exist_ok=True)
    TABLE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(TABLE, "-", len(known), "known sites")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
