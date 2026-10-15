"""Where does this gun come from? Wikidata -> country -> bloc (eastern | western | both).

Order (SOURCES "Layer 4"): cache -> Wikidata (country of origin P495, else the maker's
country via P176 -> P17) -> alias list in regions.toml -> Cyrillic text -> "both".
Also returns the gun's names in ru/cs/de/pl, used later to build local-language queries.

Wikimedia's robot policy requires contact information in the User-Agent, so Wikidata is only
queried when `WRF_CONTACT` is set in `.env` (an email or URL). Without it the alias list,
Cyrillic detection and the "both" default still work. Nothing here is user-facing.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx

from wrf import config

API = "https://www.wikidata.org/w/api.php"
LANGS = ("ru", "cs", "de", "pl")
REGIONS_FILE = Path(__file__).parent / "data" / "regions.toml"

# Well-known former states, for entities whose ISO code is missing in Wikidata.
HISTORIC_CODES = {"Q15180": "SU", "Q33946": "CS", "Q16957": "DD", "Q36704": "YU"}
_GUNISH = re.compile(
    r"pistol|rifle|firearm|gun|carbine|revolver|shotgun|submachine|machine gun|handgun|"
    r"assault|sniper|weapon|пистолет|винтовк|автомат|puška|pistole|karabin|strzelb|pistolet",
    re.IGNORECASE,
)
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")


@dataclass
class Origin:
    query: str
    bloc: str  # eastern | western | both
    country: str | None = None  # ISO-like code, e.g. SU, AT, CS
    manufacturer: str | None = None
    labels: dict[str, str] = field(default_factory=dict)  # lang -> local name (ru/cs/de/pl)
    source: str = "default"  # wikidata | alias | cyrillic | default
    wikidata_id: str | None = None


# -- pure helpers --------------------------------------------------------------------

def has_cyrillic(text: str) -> bool:
    return bool(_CYRILLIC.search(text))


def load_regions(path: Path | None = None) -> dict:
    with open(path or REGIONS_FILE, "rb") as fh:
        return tomllib.load(fh)


def bloc_for_country(code: str | None, regions: dict) -> str:
    """origin_to_bloc from regions.toml; anything not listed is western."""
    mapping = regions.get("origin_to_bloc", {})
    if code:
        for bloc in ("eastern", "both"):
            if code.upper() in mapping.get(bloc, []):
                return bloc
    return "western"


def combine_blocs(blocs: list[str]) -> str:
    """Several countries of origin: one bloc if they agree, otherwise both."""
    unique = set(blocs)
    return unique.pop() if len(unique) == 1 else "both"


def normalise_query(query: str) -> str:
    return " ".join(query.casefold().split())


def query_variants(query: str) -> list[str]:
    """The query, then shorter prefixes: 'Glock 17 Gen 4' -> '... Gen' -> 'Glock 17' -> 'Glock'."""
    words = query.split()
    return [" ".join(words[:n]) for n in range(len(words), 0, -1)]


def from_alias(query: str, regions: dict) -> Origin | None:
    """Longest alias key contained in the query (case-insensitive)."""
    q = normalise_query(query)
    best: tuple[str, dict] | None = None
    for key, value in regions.get("aliases", {}).items():
        if key in q and (best is None or len(key) > len(best[0])):
            best = (key, value)
    if best is None:
        return None
    value = best[1]
    code = value.get("origin")
    labels = {lang: value[lang] for lang in LANGS if lang in value}
    return Origin(query, bloc_for_country(code, regions), code, None, labels, "alias")


# -- Wikidata ------------------------------------------------------------------------

def _entity_ids(claims: dict, prop: str) -> list[str]:
    out = []
    for claim in claims.get(prop, []):
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, dict) and "id" in value:
            out.append(value["id"])
    return out


def _string_value(claims: dict, prop: str) -> str | None:
    for claim in claims.get(prop, []):
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, str):
            return value
    return None


class _Wikidata:
    def __init__(self, contact: str, transport: httpx.BaseTransport | None = None):
        self.client = httpx.Client(
            headers={"User-Agent": f"{config.USER_AGENT} ({contact})"},
            timeout=httpx.Timeout(config.REQUEST_TIMEOUT),
            transport=transport,
        )

    def get(self, **params) -> dict:
        params["format"] = "json"
        resp = self.client.get(API, params=params)
        resp.raise_for_status()
        return resp.json()

    def search(self, text: str) -> list[dict]:
        data = self.get(action="wbsearchentities", search=text, language="en", type="item", limit=5)
        return data.get("search", [])

    def entities(self, ids: list[str], props: str = "claims|labels") -> dict[str, dict]:
        ids = [i for i in dict.fromkeys(ids) if i]
        if not ids:
            return {}
        data = self.get(action="wbgetentities", ids="|".join(ids), props=props,
                        languages="|".join(("en",) + LANGS))
        return data.get("entities", {})

    def country_codes(self, country_ids: list[str]) -> dict[str, str]:
        found = self.entities(country_ids, props="claims")
        out: dict[str, str] = {}
        for qid in country_ids:
            code = _string_value(found.get(qid, {}).get("claims", {}), "P297")
            code = code or HISTORIC_CODES.get(qid)
            if code:
                out[qid] = code.upper()
        return out


def _labels(entity: dict) -> dict[str, str]:
    labels = entity.get("labels", {})
    return {lang: labels[lang]["value"] for lang in LANGS if lang in labels}


def lookup_wikidata(query: str, regions: dict, wd: _Wikidata) -> Origin | None:
    """Best matching gun item with a country of origin (or a maker with a country), else None."""
    for variant in query_variants(query):
        hits = wd.search(variant)
        if not hits:
            continue
        gunish = [h for h in hits if _GUNISH.search(h.get("description") or "")]
        ordered = (gunish + [h for h in hits if h not in gunish])[:3]
        items = wd.entities([h["id"] for h in ordered])
        for hit in ordered:
            item = items.get(hit["id"])
            if not item:
                continue
            claims = item.get("claims", {})
            origin_ids = _entity_ids(claims, "P495")
            makers = _entity_ids(claims, "P176")
            maker_name = None
            if not origin_ids and makers:
                maker = wd.entities(makers[:1]).get(makers[0], {})
                maker_name = maker.get("labels", {}).get("en", {}).get("value")
                origin_ids = _entity_ids(maker.get("claims", {}), "P17")
            if not origin_ids:
                continue
            codes = wd.country_codes(origin_ids)
            if not codes:
                continue
            code_list = [codes[i] for i in origin_ids if i in codes]
            bloc = combine_blocs([bloc_for_country(c, regions) for c in code_list])
            if makers and maker_name is None:
                maker_name = wd.entities(makers[:1]).get(makers[0], {}).get("labels", {}).get(
                    "en", {}).get("value")
            return Origin(query, bloc, code_list[0], maker_name, _labels(item), "wikidata", hit["id"])
    return None


# -- cache + entry point -------------------------------------------------------------

def _load_cache(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def lookup(
    query: str,
    *,
    contact: str | None = None,
    transport: httpx.BaseTransport | None = None,
    cache_path: Path | None = None,
    regions: dict | None = None,
) -> Origin:
    """Decide the bloc for `query`. Never raises: any failure falls through to the next rule."""
    regions = regions if regions is not None else load_regions()
    cache_path = cache_path or config.CACHE_DIR / "origin.json"
    key = normalise_query(query)
    cache = _load_cache(cache_path)
    if key in cache:
        data = cache[key]
        return Origin(**{**data, "query": query})

    contact = contact if contact is not None else config.load_env().get("WRF_CONTACT")
    if contact:
        try:
            wd = _Wikidata(contact, transport)
            try:
                found = lookup_wikidata(query, regions, wd)
            finally:
                wd.client.close()
        except (httpx.HTTPError, ValueError, KeyError):
            found = None  # offline or blocked: use the fallbacks, and do not cache that
        if found:
            cache[key] = asdict(found)
            try:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass
            return found

    alias = from_alias(query, regions)
    if alias:
        return alias
    if has_cyrillic(query):
        return Origin(query, "eastern", None, None, {}, "cyrillic")
    return Origin(query, "both", None, None, {}, "default")
