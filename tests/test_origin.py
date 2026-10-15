"""Origin lookup tests. No network: a small stand-in for the Wikidata API serves responses in
the documented Wikibase JSON shape (wbsearchentities / wbgetentities). Country QIDs are real
(Q159 Russia, Q15180 Soviet Union, Q40 Austria, Q33946 Czechoslovakia, Q30 USA); the gun items
use made-up ids (Q9xxxxx). Replace with a captured real response once WRF_CONTACT is set."""

import json

import httpx
import pytest

from wrf import origin

REGIONS = origin.load_regions()


def label(text):
    return {"language": "x", "value": text}


def ent(qid, en, desc="", labels=None, **claims):
    def claim(prop, value):
        if isinstance(value, str) and value.startswith("Q"):
            dv = {"value": {"entity-type": "item", "id": value}, "type": "wikibase-entityid"}
        else:
            dv = {"value": value, "type": "string"}
        return {"mainsnak": {"snaktype": "value", "property": prop, "datavalue": dv}, "rank": "normal"}

    out_claims = {}
    for prop, values in claims.items():
        out_claims[prop.upper()] = [claim(prop.upper(), v) for v in (values if isinstance(values, list) else [values])]
    lab = {"en": label(en)}
    lab.update({k: label(v) for k, v in (labels or {}).items()})
    return {"type": "item", "id": qid, "labels": lab, "descriptions": {"en": label(desc)}, "claims": out_claims}


DB = {e["id"]: e for e in [
    ent("Q159", "Russia", "country", P297="RU"),
    ent("Q15180", "Soviet Union", "former country"),  # no ISO code: HISTORIC_CODES covers it
    ent("Q40", "Austria", "country", P297="AT"),
    ent("Q33946", "Czechoslovakia", "former country"),
    ent("Q30", "United States", "country", P297="US"),
    ent("Q900101", "Glock Ges.m.b.H.", "firearms manufacturer", P17="Q40"),
    ent("Q900001", "AK-74", "assault rifle", labels={"ru": "АК-74", "de": "AK-74"}, P495="Q15180"),
    ent("Q900002", "AK-74", "village in Poland"),  # same name, not a gun, no origin
    ent("Q900003", "Glock 17", "pistol", labels={"de": "Glock 17", "cs": "Glock 17"}, P176="Q900101"),
    ent("Q900004", "CZ 75", "semi-automatic pistol", labels={"cs": "CZ 75", "ru": "ЧЗ 75"}, P495="Q33946"),
    ent("Q900005", "Joint Rifle", "rifle", P495=["Q159", "Q30"]),
    ent("Q900006", "Mystery Gun", "firearm"),  # no origin and no maker
]}
SEARCH_ORDER = {  # label -> ids, decoys first so the description ranking matters
    "ak-74": ["Q900002", "Q900001"],
    "glock 17": ["Q900003"],
    "cz 75": ["Q900004"],
    "joint rifle": ["Q900005"],
    "mystery gun": ["Q900006"],
}


class FakeWikidata:
    def __init__(self, status=200):
        self.calls = []
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(dict(request.url.params))
        self.ua = request.headers.get("user-agent", "")
        if self.status != 200:
            return httpx.Response(self.status, text="Please respect our robot policy")
        p = request.url.params
        if p["action"] == "wbsearchentities":
            ids = SEARCH_ORDER.get(p["search"].casefold(), [])
            hits = [{"id": i, "label": DB[i]["labels"]["en"]["value"],
                     "description": DB[i]["descriptions"]["en"]["value"]} for i in ids]
            return httpx.Response(200, json={"search": hits, "success": 1})
        if p["action"] == "wbgetentities":
            ids = p["ids"].split("|")
            return httpx.Response(200, json={"entities": {i: DB[i] for i in ids if i in DB}, "success": 1})
        return httpx.Response(400)


def run(query, tmp_path, fake=None, contact="test@example.invalid", **kw):
    fake = fake or FakeWikidata()
    got = origin.lookup(query, contact=contact, transport=httpx.MockTransport(fake),
                        cache_path=tmp_path / "origin.json", regions=REGIONS, **kw)
    return got, fake


# ---- the three required checks ------------------------------------------------------

def test_ak74_is_soviet_eastern(tmp_path):
    got, fake = run("AK-74", tmp_path)
    assert (got.country, got.bloc, got.source) == ("SU", "eastern", "wikidata")
    assert got.wikidata_id == "Q900001"  # the gun, not the same-named village listed first
    assert got.labels["ru"] == "АК-74"
    assert "test@example.invalid" in fake.ua  # Wikimedia robot policy: contact in the UA


def test_glock17_is_austrian_western_via_the_maker(tmp_path):
    got, _ = run("Glock 17", tmp_path)
    assert (got.country, got.bloc, got.source) == ("AT", "western", "wikidata")
    assert got.manufacturer == "Glock Ges.m.b.H."
    assert got.labels["de"] == "Glock 17" and got.labels["cs"] == "Glock 17"


def test_cz75_is_czechoslovak_both(tmp_path):
    got, _ = run("CZ 75", tmp_path)
    assert (got.country, got.bloc, got.source) == ("CS", "both", "wikidata")
    assert got.labels["cs"] == "CZ 75" and got.labels["ru"] == "ЧЗ 75"


# ---- search behaviour -----------------------------------------------------------------

def test_longer_query_falls_back_to_shorter_prefix(tmp_path):
    got, fake = run("Glock 17 Gen 4", tmp_path)
    assert got.country == "AT" and got.source == "wikidata"
    searches = [c["search"] for c in fake.calls if c["action"] == "wbsearchentities"]
    assert searches == ["Glock 17 Gen 4", "Glock 17 Gen", "Glock 17"]


def test_several_countries_of_origin_that_disagree_give_both(tmp_path):
    got, _ = run("Joint Rifle", tmp_path)
    assert got.bloc == "both" and got.source == "wikidata"


def test_item_without_origin_falls_through_to_defaults(tmp_path):
    got, _ = run("Mystery Gun", tmp_path)
    assert got.source == "default" and got.bloc == "both"


# ---- fallbacks ------------------------------------------------------------------------

def test_without_contact_no_request_is_made_and_alias_is_used(tmp_path):
    def boom(request):
        raise AssertionError("no network allowed without WRF_CONTACT")

    got = origin.lookup("AK-74M", contact="", transport=httpx.MockTransport(boom),
                        cache_path=tmp_path / "o.json", regions=REGIONS)
    assert (got.source, got.bloc, got.country) == ("alias", "eastern", "SU")
    assert got.labels["ru"] == "АК-74"


def test_blocked_or_offline_falls_back_and_is_not_cached(tmp_path):
    got, _ = run("CZ 75", tmp_path, fake=FakeWikidata(status=403))
    assert (got.source, got.bloc, got.country) == ("alias", "both", "CS")
    assert not (tmp_path / "origin.json").exists()

    def offline(request):
        raise httpx.ConnectError("no network")

    got = origin.lookup("Glock 17", contact="x@example.invalid", transport=httpx.MockTransport(offline),
                        cache_path=tmp_path / "origin.json", regions=REGIONS)
    assert got.source == "alias" and got.country == "AT" and got.bloc == "western"


def test_cyrillic_query_without_any_other_hint_is_eastern(tmp_path):
    got = origin.lookup("Автомат Калашникова", contact="", cache_path=tmp_path / "o.json", regions=REGIONS)
    assert (got.bloc, got.source) == ("eastern", "cyrillic")


def test_unknown_gun_is_both(tmp_path):
    got = origin.lookup("Foobar 9000", contact="", cache_path=tmp_path / "o.json", regions=REGIONS)
    assert (got.bloc, got.source, got.country) == ("both", "default", None)


# ---- cache ----------------------------------------------------------------------------

def test_second_lookup_comes_from_the_cache(tmp_path):
    first, fake = run("AK-74", tmp_path)
    assert fake.calls
    stored = json.loads((tmp_path / "origin.json").read_text(encoding="utf-8"))
    assert "ak-74" in stored and stored["ak-74"]["country"] == "SU"

    def boom(request):
        raise AssertionError("cache should answer")

    again = origin.lookup("  ak-74 ", contact="x@example.invalid", transport=httpx.MockTransport(boom),
                          cache_path=tmp_path / "origin.json", regions=REGIONS)
    assert (again.country, again.bloc, again.labels) == (first.country, first.bloc, first.labels)


# ---- pure helpers + real regions.toml --------------------------------------------------

def test_bloc_mapping_uses_regions_toml():
    assert origin.bloc_for_country("RU", REGIONS) == "eastern"
    assert origin.bloc_for_country("su", REGIONS) == "eastern"
    assert origin.bloc_for_country("CZ", REGIONS) == "both"
    assert origin.bloc_for_country("PL", REGIONS) == "both"
    assert origin.bloc_for_country("AT", REGIONS) == "western"
    assert origin.bloc_for_country(None, REGIONS) == "western"


def test_combine_blocs_and_variants_and_cyrillic():
    assert origin.combine_blocs(["eastern", "eastern"]) == "eastern"
    assert origin.combine_blocs(["eastern", "western"]) == "both"
    assert origin.query_variants("Glock 17 Gen 4") == ["Glock 17 Gen 4", "Glock 17 Gen", "Glock 17", "Glock"]
    assert origin.has_cyrillic("АК-74") and not origin.has_cyrillic("AK-74")


def test_alias_matches_longest_fragment_inside_a_longer_name():
    got = origin.from_alias("Glock 17 Gen 4 MOS", REGIONS)
    assert got and got.country == "AT" and got.source == "alias"
    assert origin.from_alias("Totally unknown", REGIONS) is None
    assert origin.from_alias("CZ 75 SP-01 Shadow", REGIONS).bloc == "both"


@pytest.mark.parametrize("status", [403, 429, 500])
def test_http_errors_never_raise(tmp_path, status):
    got, _ = run("AK-74", tmp_path, fake=FakeWikidata(status=status))
    assert got.source == "alias"
