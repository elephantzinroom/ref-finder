"""DEVELOPER-ONLY: write src/wrf/data/years.json: the design / introduction year of the guns in origins.json, from Wikidata (CC0).

    python tools/build_years.py            # ~19 requests, one per 2 s
    python tools/build_years.py --limit 40 # smoke test: first 40 ids, prints, writes nothing

For every Wikidata id of origins.json: the earliest of inception (P571), service entry (P729) and publication date (P577), as a year. Era routing
(wrf/regions.py) reads it: guns from before 1950 give the historical sources a larger share of the query budget. Not shipped as a tool and never run
by the app; descriptive User-Agent with a project URL placeholder, no personal information.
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
CHUNK = 150


def main() -> int:
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    ids = [e["q"] for e in json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"] if re.fullmatch(r"Q\d+", e.get("q", ""))]
    ids = ids[:limit] if limit else ids
    years: dict[str, int] = {}
    client = httpx.Client(headers={"User-Agent": UA, "Accept": "application/sparql-results+json"}, timeout=90)
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start:start + CHUNK]
        query = ("SELECT ?i (MIN(?d) AS ?first) WHERE { VALUES ?i { " + " ".join(f"wd:{q}" for q in chunk) + " } "
                 "?i (wdt:P571|wdt:P729|wdt:P577) ?d . } GROUP BY ?i")
        r = client.get("https://query.wikidata.org/sparql", params={"query": query})
        if r.status_code != 200:
            print("Wikidata refused:", r.status_code, r.text[:200])
            return 1
        for row in r.json()["results"]["bindings"]:
            m = re.match(r"-?\d{1,4}", row["first"]["value"].lstrip("+"))
            if m and 1300 <= int(m.group(0)) <= date.today().year:
                years[row["i"]["value"].rsplit("/", 1)[1]] = int(m.group(0))
        time.sleep(2.0)
    print(len(years), "years for", len(ids), "ids")
    if limit:
        print(dict(list(years.items())[:10]))
        return 0
    out = {"version": 1, "source": "Wikidata (CC0): earliest of P571 inception, P729 service entry, P577 publication", "built": date.today().isoformat(), "years": years}
    (DATA / "years.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
