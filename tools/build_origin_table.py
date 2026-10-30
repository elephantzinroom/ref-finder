"""DEVELOPER-ONLY: build src/wrf/data/origins.json from Wikidata (CC0).

Not shipped with the app and never run by it: the app only reads the JSON that this script
writes, and it is refreshed with app releases. Run from the repo root:

    python tools/build_origin_table.py            # full build, ~100 requests, a few minutes
    python tools/build_origin_table.py --limit 40 # quick smoke test, prints, writes nothing

What goes in: firearm models/families (classes "firearm model", "firearm family", and "weapon
model" items whose English description sounds like a gun) that have a country of origin (P495)
or a manufacturer (P176). Per item: names (label + aliases in 22 languages, see LANGS), origin country
codes, manufacturer name and its country, and the local-language labels.

Politeness: one request per second, descriptive User-Agent with a project URL placeholder and
no personal information. If Wikidata refuses, the script stops and says so.
"""

from __future__ import annotations

import html
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "wrf" / "data" / "origins.json"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-origin-table-builder/0.21", "developer build script")
SPARQL = "https://query.wikidata.org/sparql"
API = "https://www.wikidata.org/w/api.php"
LANGS = ("en", "ru", "cs", "de", "pl", "zh", "uk", "sr", "hr", "bg", "hu", "ro", "fi", "sv", "it", "fr", "es",
         "pt", "tr", "he", "ja", "ko", "ka", "hy", "az")
# Wikidata codes that carry a language's name besides its plain code, best first (stored under the key).
VARIANTS = {"pt": ("pt-br", "pt"), "zh": ("zh", "zh-hans", "zh-cn"), "sr": ("sr-el", "sr")}
# Wikidata keeps names that are the same in every language under "mul"; fetch them too.
FETCH_LANGS = ("mul",) + tuple(dict.fromkeys(c for l in LANGS for c in VARIANTS.get(l, (l,))))
DELAY = 1.0

GUNWORDS = ("pistol|rifle|revolver|carbine|shotgun|firearm|submachine|machine gun|handgun|musket|"
            "assault|sniper|arquebus|flintlock|derringer|blunderbuss|gun")
NOT_REAL = "fictional|video game|in the game|film|airsoft|replica|toy|paintball|anime|manga"

ITEM_QUERY = f"""
SELECT DISTINCT ?item WHERE {{
  {{ ?item wdt:P31/wdt:P279* wd:Q22704163 . }}
  UNION {{ ?item wdt:P31/wdt:P279* wd:Q124054676 . }}
  UNION {{ ?item wdt:P31/wdt:P279* wd:Q15142894 .
          ?item schema:description ?d . FILTER(LANG(?d) = "en" && REGEX(?d, "{GUNWORDS}", "i")) }}
  FILTER(EXISTS {{ ?item wdt:P495 [] }} || EXISTS {{ ?item wdt:P176 [] }})
  FILTER NOT EXISTS {{ ?item schema:description ?nd .
                      FILTER(LANG(?nd) = "en" && REGEX(?nd, "{NOT_REAL}", "i")) }}
}}"""

# Former states that have no ISO 3166-1 alpha-2 code in Wikidata -> a code for routing.
HISTORIC = {
    "Q15180": "SU", "Q33946": "CS", "Q16957": "DD", "Q36704": "YU", "Q7318": "DE", "Q43287": "DE",
    "Q37024": "YU", "Q838261": "YU",  # Serbia and Montenegro / FR Yugoslavia: ISO "CS" is NOT Czechoslovakia
    "Q28513": "AT", "Q34266": "RU", "Q172579": "IT", "Q188712": "JP", "Q12560": "TR",
}


class Refused(RuntimeError):
    pass


class Client:
    def __init__(self) -> None:
        self.http = httpx.Client(headers={"User-Agent": UA}, timeout=120)
        self.last = 0.0

    def _wait(self) -> None:
        gap = self.last + DELAY - time.monotonic()
        if gap > 0:
            time.sleep(gap)
        self.last = time.monotonic()

    def _check(self, r: httpx.Response) -> None:
        if r.status_code in (401, 403, 429):
            raise Refused(f"Wikidata answered HTTP {r.status_code}: {r.text[:160]!r}")
        r.raise_for_status()

    def sparql(self, query: str) -> list[dict]:
        self._wait()
        r = self.http.post(SPARQL, data={"query": query, "format": "json"},
                           headers={"Accept": "application/sparql-results+json"})
        self._check(r)
        return r.json()["results"]["bindings"]

    def entities(self, ids: list[str], props: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for i in range(0, len(ids), 50):
            self._wait()
            r = self.http.get(API, params={
                "action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": props,
                "languages": "|".join(FETCH_LANGS), "format": "json"})
            self._check(r)
            out.update(r.json().get("entities", {}))
        return out


def claim_ids(entity: dict, prop: str) -> list[str]:
    out = []
    for c in entity.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, dict) and "id" in v:
            out.append(v["id"])
    return out


def claim_string(entity: dict, prop: str) -> str | None:
    for c in entity.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, str):
            return v
    return None


def country_code(entity: dict | None, qid: str) -> str | None:
    code = claim_string(entity or {}, "P297")
    return (HISTORIC.get(qid) or code or "").upper() or None  # our override wins over Wikidata's old code


def names_of(entity: dict) -> tuple[list[str], dict[str, str]]:
    """All names (labels + aliases, five languages) and the ru/cs/de/pl labels."""
    names: list[str] = []
    labels: dict[str, str] = {}
    for lang in FETCH_LANGS:
        lab = entity.get("labels", {}).get(lang, {}).get("value")
        if lab:
            names.append(lab)
        names += [a["value"] for a in entity.get("aliases", {}).get(lang, [])]
    for lang in LANGS:
        if lang == "en":
            continue
        for code in VARIANTS.get(lang, (lang,)):
            lab = entity.get("labels", {}).get(code, {}).get("value")
            if lab:
                labels[lang] = lab
                break
    # Serbian in both scripts: "sr" = Latin when Wikidata has it (sr-el), "sr-cyrl" = the Cyrillic label
    cyr = entity.get("labels", {}).get("sr", {}).get("value")
    if cyr and labels.get("sr") and labels["sr"] != cyr:
        labels["sr-cyrl"] = cyr
    seen: set[str] = set()
    unique = []
    for n in (html.unescape(n).replace("\xa0", " ").strip() for n in names):
        key = n.casefold()
        if not key:
            continue
        if key not in seen:
            seen.add(key)
            unique.append(n)
    return unique, labels


def build(limit: int | None = None) -> dict:
    cl = Client()
    print("1/4 item list (SPARQL) ...", flush=True)
    ids = [b["item"]["value"].rsplit("/", 1)[1] for b in cl.sparql(ITEM_QUERY)]
    ids = sorted(set(ids), key=lambda q: int(q[1:]))
    if limit:
        ids = ids[:limit]
    print(f"    {len(ids)} items", flush=True)

    print("2/4 names, origins, makers ...", flush=True)
    items = cl.entities(ids, "labels|aliases|claims")
    maker_ids = sorted({m for e in items.values() for m in claim_ids(e, "P176")})
    country_ids = {c for e in items.values() for c in claim_ids(e, "P495")}

    print(f"3/4 {len(maker_ids)} manufacturers ...", flush=True)
    makers = cl.entities(maker_ids, "labels|claims")
    for e in makers.values():
        country_ids |= set(claim_ids(e, "P17"))

    print(f"4/4 {len(country_ids)} countries ...", flush=True)
    countries = cl.entities(sorted(country_ids), "claims")
    codes = {q: country_code(countries.get(q), q) for q in country_ids}

    entries = []
    for qid in ids:
        e = items.get(qid)
        if not e or "missing" in e:
            continue
        names, labels = names_of(e)
        if not names:
            continue
        origin = sorted({codes[c] for c in claim_ids(e, "P495") if codes.get(c)})
        maker_names, maker_codes = [], set()
        for m in claim_ids(e, "P176"):
            me = makers.get(m, {})
            labs = me.get("labels", {})
            label = (labs.get("en") or labs.get("mul") or {}).get("value")
            if label:
                maker_names.append(label)
            maker_codes |= {codes[c] for c in claim_ids(me, "P17") if codes.get(c)}
        if not origin and not maker_codes:
            continue  # nothing to route on
        rec: dict = {"q": qid, "n": names}
        if origin:
            rec["c"] = origin
        if maker_codes:
            rec["mc"] = sorted(maker_codes)
        if maker_names:
            rec["m"] = maker_names[0]
        if labels:
            rec["l"] = labels
        entries.append(rec)
    return {
        "version": 1,
        "built": date.today().isoformat(),
        "source": "Wikidata (CC0), firearm models/families with P495 or P176",
        "count": len(entries),
        "entries": entries,
    }


def main(argv: list[str]) -> int:
    limit = None
    if "--limit" in argv:
        limit = int(argv[argv.index("--limit") + 1])
    try:
        table = build(limit)
    except Refused as exc:
        print(f"STOPPED: {exc}\nNot adding contact details to get around this; tell the project owner.")
        return 2
    print(f"{table['count']} entries")
    if limit:
        for rec in table["entries"][:8]:
            print("   ", rec)
        print("(smoke test: nothing written)")
        return 0
    OUT.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8",
                   newline="\n")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
