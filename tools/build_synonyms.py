"""DEVELOPER-ONLY (0.26, A1): write src/wrf/data/synonyms.json: the other names of every gun of origins.json, from keyless sources.

    python tools/build_synonyms.py                 # all guns (about 10 minutes, one request per second)
    python tools/build_synonyms.py --limit 60      # smoke test: first 60 ids, prints, writes nothing

Sources (all free, no key): the Wikidata labels and aliases of the gun, the titles of the English Wikipedia REDIRECTS to its article ("AA-12", "AA12" for
"Atchisson Assault Shotgun") and the titles of the article in other languages. A synonym is dropped when it is another table entry's name (a clash), a generic word,
a calibre, or has no letter. The result is read by wrf.synonyms; the app itself never calls these sites. Descriptive User-Agent with a project URL placeholder.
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
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ua  # noqa: E402
from wrf import origin, rivals  # noqa: E402

DATA = ROOT / "src" / "wrf" / "data"
UA = _ua.ua("WeaponReferenceFinder-dev/0.26", "developer script")
DELAY = 1.0
CHUNK = 50
SKIP_TITLE = re.compile(r"^(list of|\d{4})|:|\(disambiguation\)|\bnotable\b", re.I)


def get(client: httpx.Client, url: str, params: dict) -> dict:
    for attempt in range(4):
        time.sleep(DELAY)
        r = client.get(url, params=params)
        if r.status_code == 200:
            return r.json()
        time.sleep(5 * (attempt + 1))
    return {}


def english_titles(client: httpx.Client, ids: list[str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Wikidata: {q: enwiki title}, {q: labels and aliases of all languages}."""
    titles: dict[str, str] = {}
    names: dict[str, list[str]] = {}
    for i in range(0, len(ids), CHUNK):
        data = get(client, "https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "format": "json", "ids": "|".join(ids[i:i + CHUNK]), "props": "sitelinks|aliases|labels"})
        for q, e in (data.get("entities") or {}).items():
            if t := (e.get("sitelinks") or {}).get("enwiki", {}).get("title"):
                titles[q] = t
            got = [v["value"] for v in (e.get("labels") or {}).values()]
            for lst in (e.get("aliases") or {}).values():
                got += [v["value"] for v in lst]
            names[q] = got
    return titles, names


def wikipedia(client: httpx.Client, titles: list[str]) -> dict[str, list[str]]:
    """English Wikipedia: {article title: [redirect titles + titles in other languages]}."""
    out: dict[str, list[str]] = {t: [] for t in titles}
    for i in range(0, len(titles), CHUNK):
        batch = titles[i:i + CHUNK]
        for prop, key, limit in (("redirects", "redirects", "rdlimit"), ("langlinks", "langlinks", "lllimit")):
            cont: dict = {}
            while True:
                params = {"action": "query", "format": "json", "titles": "|".join(batch), "prop": prop, limit: "max", **cont}
                data = get(client, "https://en.wikipedia.org/w/api.php", params)
                for page in (data.get("query", {}).get("pages") or {}).values():
                    for item in page.get(key, []):
                        out.setdefault(page["title"], []).append(item.get("title") or item.get("*", ""))
                if "continue" not in data:
                    break
                cont = data["continue"]
    return out


def good(name: str) -> bool:
    key = origin.normalise(name)
    return bool(key) and len(name) <= 60 and not SKIP_TITLE.search(name) and any(c.isalpha() for c in key) and key not in origin.GENERIC and not rivals.is_calibre(name) \
        and (len(key) >= 3 or any(c.isdigit() for c in key)) and not re.fullmatch(r"[\W\d_]+", key)


def short_name(label: str, names: list[str]) -> str:
    """The most common short name: the shortest Latin name with a model number that is not the label itself (AA-12 for Atchisson Assault Shotgun)."""
    cands = [n for n in names if n.isascii() and any(c.isdigit() for c in n) and len(n) <= 14 and origin.normalise(n) != origin.normalise(label)]
    return min(cands, key=lambda n: (len(n.split()), len(n), n)) if cands else ""


def main() -> int:
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    entries = [e for e in json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"] if re.fullmatch(r"Q\d+", e.get("q", ""))]
    entries = entries[:limit] if limit else entries
    owners: dict[str, set[str]] = {}
    for e in json.loads((DATA / "origins.json").read_text(encoding="utf-8"))["entries"]:
        for n in e.get("n", [])[:40]:
            owners.setdefault(origin.normalise(n), set()).add(e["q"])
    client = httpx.Client(headers={"User-Agent": UA}, timeout=60)
    ids = [e["q"] for e in entries]
    titles, wd_names = english_titles(client, ids)
    wiki = wikipedia(client, sorted(set(titles.values())))
    result: dict[str, list[str]] = {}
    short: dict[str, str] = {}
    clashes: list[tuple[str, str]] = []
    none: list[str] = []
    for e in entries:
        q = e["q"]
        own = {origin.normalise(n) for n in e.get("n", [])[:40]}
        found: list[str] = []
        for name in wiki.get(titles.get(q, ""), []) + ([titles[q]] if q in titles else []) + wd_names.get(q, []):
            key = origin.normalise(name)
            if not good(name) or key in own or any(key == origin.normalise(f) for f in found):
                continue
            if owners.get(key, set()) - {q}:
                clashes.append((q, name))
                continue
            found.append(name)
        if found:
            result[q] = found
            if s := short_name(e["n"][0], e.get("n", [])[:40] + found):
                short[q] = s
        else:
            none.append(e["n"][0] if e.get("n") else q)
    print(f"{len(entries)} guns; {len(result)} with new synonyms ({sum(map(len, result.values()))} names); {len(clashes)} clashes skipped; {len(none)} guns with none found")
    for q, name in clashes[:15]:
        print("  clash:", q, name)
    if limit:
        for q in list(result)[:8]:
            print(q, result[q][:8])
        return 0
    (DATA / "synonyms.json").write_text(json.dumps({"version": 1, "built": date.today().isoformat(), "source": "Wikidata labels and aliases, English Wikipedia redirects and language links (CC0 / CC BY-SA titles only)",
                                                    "synonyms": result, "short": short}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "synonyms_report.txt").write_text(f"clashes skipped:\n" + "\n".join(f"{q} {n}" for q, n in clashes) + "\n\nguns with none found:\n" + "\n".join(none), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
