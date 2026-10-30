"""DEVELOPER-ONLY: index the picture and PDF files the Web Archive saved for a gated site (swisswaffen.com ...).

    python tools/build_archive_index.py swisswaffen.com

The site's pages sit behind a JavaScript access check that the app never works around, but its image FILES download
directly. The Web Archive's CDX index (public, no key) lists which files exist and where; this script writes a compact
index, src/wrf/data/archive_index.json, that ships with releases (like origins.json). At run time the app only matches the
gun's names against it and downloads the files (live first, the archive copy as fallback) - no CDX call.
Politeness: one request, descriptive User-Agent with a project URL placeholder, no personal information.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "wrf" / "data" / "archive_index.json"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-archive-index/0.21", "developer script")
SKIP_FOLDERS = ("thumbs", "qrcodes", "icons", "css", "js")


def build(domain: str) -> list[list[str]]:
    r = httpx.get(
        "https://web.archive.org/cdx/search/cdx", timeout=300, headers={"User-Agent": UA}, follow_redirects=True,
        params={"url": domain, "matchType": "domain", "output": "json", "fl": "timestamp,original,mimetype",
                "filter": ["statuscode:200", "mimetype:(image/.*|application/pdf)"], "collapse": "urlkey", "limit": "100000"},
    )
    r.raise_for_status()
    rows = []
    seen = set()
    for ts, original, mime in r.json()[1:]:
        path = re.sub(r"^https?://[^/]+/", "", original).split("?")[0]
        if not path or path.split("/")[0] in SKIP_FOLDERS or "thumbs" in path.split("/") or path in seen:
            continue
        seen.add(path)
        rows.append([ts, path])
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    domain = sys.argv[1].lower()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"version": 1, "sites": {}}
    rows = build(domain)
    data["sites"][domain] = {"built": date.today().isoformat(), "rows": rows}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{domain}: {len(rows)} files indexed -> {OUT} ({OUT.stat().st_size // 1024} KB)")
