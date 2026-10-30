"""DEVELOPER-ONLY (R23 step 1): add each maker's official website (Wikidata P856) to src/wrf/data/makers.json as "site".

    python tools/build_maker_sites.py [--limit N]        # the makers with the most guns in origins.json first

For every maker (kind firearms, not ambiguous): one Wikidata `wbsearchentities` call by the maker's name, the first hit whose description is about arms / weapons /
guns / manufacturing, then one batched `wbgetentities` call for the P856 claims. 1 s between calls, the developer User-Agent (tools/_ua.py), no key. The result is only
DATA (a "site" field); nothing is read from these sites by this tool. The app reads a maker's site only where extra_sites.toml has a block for it (checked by
tools/survey_extra.py); makers.json keeps the rest for later. Also writes scratchpad-style candidate lists with --candidates FILE: [{"domain", "gun", "kind": "maker"}].
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ua  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "wrf" / "data"
API = "https://www.wikidata.org/w/api.php"
UA = _ua.ua("WeaponReferenceFinder-dev/0.21", "developer script")
ARMS = re.compile(r"firearm|weapon|arms|gun|rifle|pistol|manufactur|defen[cs]e|ordnance|arsenal|armoury|armory", re.I)


def get(client: httpx.Client, **params) -> dict:
    time.sleep(1.0)
    r = client.get(API, params={"format": "json", **params}, timeout=30)
    r.raise_for_status()
    return r.json()


def main() -> int:
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 10_000
    cand_file = sys.argv[sys.argv.index("--candidates") + 1] if "--candidates" in sys.argv else None
    makers_path = DATA / "makers.json"
    data = json.loads(makers_path.read_text(encoding="utf-8"))
    origins = json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"]
    guns = Counter(e.get("m") for e in origins if e.get("m"))
    first_gun: dict[str, str] = {}
    for e in origins:
        if e.get("m") and e.get("m") not in first_gun and e.get("n"):
            first_gun[e["m"]] = e["n"][0]
    todo = [m for m in data["makers"] if m.get("kind", "firearms") == "firearms" and not m.get("ambiguous") and "site" not in m]
    todo.sort(key=lambda m: -guns.get(m["name"], 0))
    found: dict[str, str] = {}
    with httpx.Client(headers={"User-Agent": UA}) as client:
        for m in todo[:limit]:
            try:
                hits = get(client, action="wbsearchentities", search=m["name"], language="en", limit=5, type="item").get("search", [])
                pick = next((h for h in hits if ARMS.search(h.get("description") or "")), None)
                if not pick:
                    continue
                ent = get(client, action="wbgetentities", ids=pick["id"], props="claims").get("entities", {}).get(pick["id"], {})
                sites = [c["mainsnak"]["datavalue"]["value"] for c in ent.get("claims", {}).get("P856", []) if c.get("mainsnak", {}).get("datavalue")]
                if sites:
                    found[m["name"]] = sites[0]
                    m["site"] = sites[0]
                    print(m["name"], "->", sites[0], flush=True)
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                print("skipped", m["name"], type(exc).__name__, flush=True)
    makers_path.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    if cand_file:
        out = [{"domain": urlparse(u).hostname.removeprefix("www."), "host": urlparse(u).hostname, "gun": first_gun.get(n) or n, "kind": "maker"} for n, u in found.items()]
        Path(cand_file).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(found), "websites added to makers.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
