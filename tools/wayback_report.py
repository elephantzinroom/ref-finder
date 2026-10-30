"""Developer tool: list what the Web Archive saved for a dead site (T34), without downloading any image.

    python tools/wayback_report.py thanez.net            # list via the Wayback CDX API, write the report

Uses only the CDX index (one small JSON request per page of results, >= 1 s apart, descriptive
User-Agent, no personal info). Result: cache/discovery/archived/<domain>.json plus a summary on screen
(captures per subdomain and folder, file types, name samples, how many look like game skins/textures).
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cache" / "discovery" / "archived"
CDX = "https://web.archive.org/cdx/search/cdx"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-archive-report/0.21", "developer script")
DELAY = 1.2
PAGE = 5000  # rows per request
GAMEISH = re.compile(r"skin|texture|tex_|_tex|diffuse|normal|specular|spec_|bump|uv|wip|render|model|mdl|vtf|"
                     r"sprite|hud|icon|wallpaper|screenshot|css|cs_|csgo|cod|bf[34]|tarkov|warface|ps2|map", re.I)


def list_captures(domain: str) -> list[dict]:
    rows: list[dict] = []
    client = httpx.Client(timeout=120, headers={"User-Agent": UA})
    resume = None
    while True:
        params = {"url": domain, "matchType": "domain", "output": "json", "fl": "timestamp,original,mimetype,statuscode,length",
                  "filter": ["mimetype:image/.*", "statuscode:200"], "collapse": "urlkey", "limit": PAGE,
                  "showResumeKey": "true"}
        if resume:
            params["resumeKey"] = resume
        time.sleep(DELAY)
        r = client.get(CDX, params=params)
        if r.status_code in (403, 429):
            print(f"STOPPED: the archive answered HTTP {r.status_code}; not retrying.")
            break
        r.raise_for_status()
        data = r.json() if r.text.strip() else []
        if not data:
            break
        head, body = data[0], data[1:]
        resume = None
        if len(body) >= 2 and body[-2] == [] and len(body[-1]) == 1:  # resume key row
            resume = body[-1][0]
            body = body[:-2]
        rows += [dict(zip(head, row)) for row in body if row]
        print(f"  {len(rows)} captures so far", flush=True)
        if not resume:
            break
    return rows


def summarise(rows: list[dict]) -> dict:
    by_host, by_folder, ext = Counter(), defaultdict(Counter), Counter()
    gameish = Counter()
    sizes = []
    for r in rows:
        u = urlparse(r["original"])
        host = (u.hostname or "").lower()
        parts = [p for p in unquote(u.path).split("/") if p]
        folder = "/".join(parts[:-1][:2]) or "(root)"
        by_host[host] += 1
        by_folder[host][folder] += 1
        ext[Path(parts[-1]).suffix.lower() if parts else ""] += 1
        if GAMEISH.search(unquote(u.path + "?" + (u.query or ""))):
            gameish[host] += 1
        if r.get("length", "").isdigit():
            sizes.append(int(r["length"]))
    sizes.sort()
    return {
        "captures": len(rows), "hosts": by_host.most_common(),
        "folders": {h: c.most_common(25) for h, c in by_folder.items() if by_host[h] >= 5},
        "extensions": ext.most_common(), "gameish_by_host": gameish.most_common(),
        "median_bytes": sizes[len(sizes) // 2] if sizes else None,
    }


if __name__ == "__main__":
    dom = sys.argv[1] if len(sys.argv) > 1 else ""
    if not dom:
        print(__doc__)
        sys.exit(0)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list_captures(dom)
    (OUT / f"{dom}.json").write_text(json.dumps({"domain": dom, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    summary = summarise(rows)
    (OUT / f"{dom}_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "folders"}, ensure_ascii=False, indent=1)[:3000])
