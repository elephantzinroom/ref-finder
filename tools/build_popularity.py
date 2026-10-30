"""DEVELOPER-ONLY (R28): write src/wrf/data/popularity.json: how well known each gun is = the number of Wikipedia language articles about it (Wikidata sitelinks, CC0).

    python tools/build_popularity.py            # ~75 requests, one per 1.5 s
    python tools/build_popularity.py --limit 100 # smoke test: first 100 ids, prints, writes nothing

The lookup uses the number as a tie-break after an exact name match, and the autocomplete (R19) as its order: "g3" offers the HK G3 before the HK32.
Not shipped as a tool and never run by the app; descriptive User-Agent with a project URL placeholder, no personal information.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "wrf" / "data"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-dev/0.21", "developer script")
CHUNK = 50


def wikipedias(sitelinks: dict) -> int:
    """Language editions of Wikipedia only (not Commons, Wikiquote, Wikisource ...)."""
    return sum(1 for key in sitelinks if re.fullmatch(r"[a-z_]+wiki", key) and key not in ("commonswiki", "specieswiki", "metawiki", "mediawikiwiki", "wikidatawiki"))


def main() -> int:
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    entries = json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"]
    extra = json.loads((DATA / "origins_extra.json").read_text(encoding="utf-8"))
    ids = [e["q"] for e in entries if re.fullmatch(r"Q\d+", e.get("q", ""))]
    ids += [a for e in extra.get("entries", []) for a in e.get("q_alias", []) if re.fullmatch(r"Q\d+", a)]
    ids += [a for p in extra.get("patch", {}).values() for a in p.get("q_alias", []) if re.fullmatch(r"Q\d+", a)]
    ids = list(dict.fromkeys(ids))
    ids = ids[:limit] if limit else ids
    counts: dict[str, int] = {}
    client = httpx.Client(headers={"User-Agent": UA}, timeout=60)
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start:start + CHUNK]
        r = client.get("https://www.wikidata.org/w/api.php", params={"action": "wbgetentities", "ids": "|".join(chunk), "props": "sitelinks", "format": "json"})
        if r.status_code != 200:
            print("Wikidata refused:", r.status_code, r.text[:200])
            return 1
        for q, ent in r.json().get("entities", {}).items():
            counts[q] = wikipedias(ent.get("sitelinks", {}))
        time.sleep(1.5)
    print(len(counts), "counts for", len(ids), "ids; most known:", sorted(counts.items(), key=lambda kv: -kv[1])[:5])
    if limit:
        return 0
    out = {"version": 1, "source": "Wikidata (CC0): number of Wikipedia language editions with an article (sitelinks)", "built": date.today().isoformat(), "popularity": counts}
    (DATA / "popularity.json").write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
