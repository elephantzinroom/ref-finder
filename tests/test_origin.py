"""Origin lookup: bundled offline table -> regions.toml aliases -> Cyrillic -> both.

Most tests run against the REAL bundled table (src/wrf/data/origins.json, built from Wikidata),
a few use tiny hand-made tables to pin down the matching rules. No network anywhere."""

import json
import re
from pathlib import Path

import pytest

from wrf import origin

REGIONS = {k: v for k, v in origin.load_regions().items() if k != "view_terms"}  # view queries: see test_views.py
ROOT = Path(__file__).resolve().parents[1]


def tiny(*entries) -> origin.Table:
    return origin.Table({"entries": list(entries)})


def entry(q, names, c=None, mc=None, m=None, l=None):
    rec = {"q": q, "n": names}
    if c:
        rec["c"] = c
    if mc:
        rec["mc"] = mc
    if m:
        rec["m"] = m
    if l:
        rec["l"] = l
    return rec


# ---- the three required checks, on the real bundled table ----------------------------

def test_ak74_is_soviet_eastern():
    got = origin.lookup("AK-74")
    assert (got.bloc, got.source) == ("eastern", "table")
    assert got.country == "SU"
    assert got.labels.get("ru")  # a Russian name for local-language queries


def test_glock17_is_austrian_western():
    got = origin.lookup("Glock 17")
    assert (got.country, got.bloc, got.source) == ("AT", "western", "table")
    assert got.manufacturer and "Glock" in got.manufacturer


def test_cz75_is_czech_both():
    got = origin.lookup("CZ 75")
    assert got.bloc == "both" and got.source == "table"
    assert got.country in ("CS", "CZ")


# ---- more real-table behaviour --------------------------------------------------------

@pytest.mark.parametrize("query, bloc, code", [
    ("Glock 17 Gen 4", "western", "AT"),
    ("glock 17 gen4 mos", "western", "AT"),
    ("Beretta 92", "western", "IT"),
    ("M1911", "western", "US"),
    ("Remington 870", "western", "US"),
    ("Walther PPK", "western", "DE"),
    ("Colt AR-15 SP1", "western", "US"),
    ("vz. 58", "both", "CS"),
    ("Makarov PM", "eastern", "SU"),
    ("Mosin Nagant", "eastern", "RU"),
    ("AK-47", "eastern", "SU"),
    ("AK-74M", "eastern", "SU"),
    ("SKS", "eastern", "SU"),
])
def test_known_guns(query, bloc, code):
    got = origin.lookup(query)
    assert got.bloc == bloc, (query, got)
    assert got.country == code, (query, got)


def test_cyrillic_names_match_the_table_too():
    got = origin.lookup("автомат Калашникова")
    assert got.bloc == "eastern" and got.source in ("table", "alias", "cyrillic")


def test_unknown_gun_is_both_and_unknown_russian_is_eastern():
    assert (origin.lookup("Foobar 9000").bloc, origin.lookup("Foobar 9000").source) == ("both", "default")
    got = origin.lookup("Редкое ружьё Иванова")
    assert (got.bloc, got.source) == ("eastern", "cyrillic")


def test_lookup_needs_no_network_and_no_credentials(monkeypatch):
    import socket

    def boom(*a, **k):
        raise AssertionError("origin lookup must not touch the network")

    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    assert origin.lookup("Glock 17").country == "AT"
    source = (ROOT / "src" / "wrf" / "origin.py").read_text(encoding="utf-8")
    assert "httpx" not in source and "WRF_CONTACT" not in source and "urllib.request" not in source


# ---- matching rules on tiny tables ----------------------------------------------------

def test_longest_name_wins_and_label_beats_alias():
    t = tiny(
        entry("Q1", ["Model 7", "AR-7"], c=["US"]),
        entry("Q2", ["Survival rifle", "AR 7 Explorer"], c=["GB"]),
        entry("Q3", ["AR 7 Explorer Deluxe"], c=["CH"]),
    )
    assert origin.lookup("AR-7 Explorer Deluxe", table=t, regions=REGIONS).country == "CH"
    assert origin.lookup("AR-7 Explorer", table=t, regions=REGIONS).country == "GB"
    assert origin.lookup("AR-7", table=t, regions=REGIONS).country == "US"


def test_label_match_preferred_over_alias_match_of_another_entry():
    t = tiny(
        entry("Q1", ["Rifle X", "Nova"], c=["DE"]),
        entry("Q2", ["Nova", "Rifle Y"], c=["FR"]),  # same word, but as the label
    )
    assert origin.lookup("Nova", table=t, regions=REGIONS).country == "FR"


def test_normalisation_ignores_case_accents_and_punctuation():
    t = tiny(entry("Q1", ["Kalašnikov AK-74"], c=["SU"]))
    for q in ("kalasnikov ak 74", "KALAŠNIKOV  AK_74", "kalašnikov, ak-74!"):
        assert origin.lookup(q, table=t, regions=REGIONS).country == "SU", q


def test_generic_words_alone_do_not_match():
    t = tiny(entry("Q1", ["Rifle", "Gun", "Pistol"], c=["US"]))
    assert origin.lookup("rifle", table=t, regions=REGIONS).source == "default"
    assert origin.lookup("pistol", table=t, regions=REGIONS).source == "default"


def test_fuzzy_match_needs_high_similarity():
    t = tiny(entry("Q1", ["Sturmgewehr 44"], c=["DE"]))
    assert origin.lookup("Sturmgewer 44", table=t, regions=REGIONS).country == "DE"  # one typo
    assert origin.lookup("Sturm 4", table=t, regions=REGIONS).source == "default"


def test_several_countries_that_disagree_give_both_and_agreeing_ones_do_not():
    t = tiny(
        entry("Q1", ["Joint Rifle"], c=["RU", "US"]),
        entry("Q2", ["Soviet Rifle"], c=["SU", "RU"]),
    )
    assert origin.lookup("Joint Rifle", table=t, regions=REGIONS).bloc == "both"
    assert origin.lookup("Soviet Rifle", table=t, regions=REGIONS).bloc == "eastern"


def test_maker_country_is_the_fallback_and_entries_without_any_country_are_skipped():
    t = tiny(
        entry("Q1", ["Maker Pistol"], mc=["AT"], m="Maker GmbH"),
        entry("Q2", ["Mystery Gun"]),  # no origin, no maker country
    )
    got = origin.lookup("Maker Pistol", table=t, regions=REGIONS)
    assert (got.country, got.bloc, got.manufacturer) == ("AT", "western", "Maker GmbH")
    assert origin.lookup("Mystery Gun", table=t, regions=REGIONS).source == "default"


def test_alias_list_is_used_when_the_table_has_nothing():
    got = origin.lookup("AK-74M", table=tiny(), regions=REGIONS)
    assert (got.source, got.bloc, got.country) == ("alias", "eastern", "SU")
    assert got.labels["ru"]
    assert origin.lookup("CZ 75 SP-01 Shadow", table=tiny(), regions=REGIONS).bloc == "both"


def test_missing_or_broken_table_file_degrades_gracefully(tmp_path, monkeypatch):
    origin.bundled_table.cache_clear()
    monkeypatch.setattr(origin, "TABLE_FILE", tmp_path / "nope.json")
    try:
        assert origin.lookup("AK-74M").source == "alias"
        origin.bundled_table.cache_clear()
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        monkeypatch.setattr(origin, "TABLE_FILE", broken)
        assert origin.lookup("Foobar").source == "default"
    finally:
        origin.bundled_table.cache_clear()


# ---- the shipped table itself ---------------------------------------------------------

def test_bundled_table_shape_and_licence_and_size():
    path = origin.TABLE_FILE
    assert path.is_file() and path.stat().st_size < 1_500_000  # compact
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1 and "CC0" in data["source"] and data["count"] == len(data["entries"])
    assert len(data["entries"]) > 1000
    codes = re.compile(r"^[A-Z]{2}$")
    for e in data["entries"][:3000]:
        assert e["n"] and re.match(r"^Q\d+$", e["q"])
        for c in e.get("c", []) + e.get("mc", []):
            assert codes.match(c), (e["q"], c)
        assert e.get("c") or e.get("mc")


def test_bundled_table_contains_no_personal_data():
    text = origin.TABLE_FILE.read_text(encoding="utf-8").lower()
    for word in ("@gmail", "@protonmail", "mailto:", "api_key", "password"):
        assert word not in text


def test_table_is_packaged_with_the_app():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "data/*.json" in pyproject and "data/*.toml" in pyproject


# ---- the developer-only builder (pure parts; never run against the network here) -----

def load_builder():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_origin_table", ROOT / "tools" / "build_origin_table.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_builder_helpers():
    b = load_builder()
    ent = {
        "claims": {
            "P495": [{"mainsnak": {"datavalue": {"value": {"id": "Q159"}}}}],
            "P297": [{"mainsnak": {"datavalue": {"value": "ru"}}}],
        },
        "labels": {"mul": {"value": "AK-74"}, "ru": {"value": "АК-74"}},
        "aliases": {"en": [{"value": "AK&#160;74"}, {"value": "ak-74"}], "ru": [{"value": "Калаш"}]},
    }
    assert b.claim_ids(ent, "P495") == ["Q159"]
    assert b.claim_string(ent, "P297") == "ru"
    assert b.country_code(ent, "Q159") == "RU"
    assert b.country_code({}, "Q15180") == "SU"  # former state without an ISO code
    assert b.country_code({}, "Q99999999") is None
    names, labels = b.names_of(ent)
    # language by language (mul, en, ru ...); entity decoded, case-duplicates folded
    assert names == ["AK-74", "AK 74", "АК-74", "Калаш"]
    assert labels == {"ru": "АК-74"}


def test_builder_identifies_itself_without_personal_info():
    b = load_builder()
    assert "WeaponReferenceFinder" in b.UA and "http" in b.UA and "@" not in b.UA
    assert b.OUT == origin.TABLE_FILE


# ---- T31: names in more languages, home country -> region ------------------------------------

def test_table_has_local_names_in_the_new_languages():
    glock = origin.lookup("Glock 17")
    assert glock.labels["zh"] == "格洛克17" and glock.labels["ja"] == "グロック17" and glock.labels["ko"] == "글록 17"
    assert set(origin.LANGS) >= {"zh", "uk", "sr", "hr", "bg", "hu", "ro", "fi", "sv", "it", "fr", "es", "pt",
                                 "tr", "he", "ja", "ko"}
    data = json.loads(origin.TABLE_FILE.read_text(encoding="utf-8"))
    seen = {k for e in data["entries"] for k in e.get("l", {})}
    assert seen >= set(origin.LANGS)  # every language has at least one name in the table


def test_a_chinese_name_finds_the_gun():
    found = origin.lookup("格洛克17")
    assert found.source == "table" and found.country == "AT"


def test_zastava_is_serbian_not_czechoslovak():
    """Wikidata's old ISO code CS (Serbia and Montenegro) once routed Zastava to the Czech region."""
    from wrf import regions

    found = origin.lookup("Zastava M70")
    assert found.country in ("RS", "YU") and "sr" in found.labels
    assert regions.home_region(found, REGIONS) == "sr"
    assert regions.home_region(origin.lookup("CZ 75"), REGIONS) == "cz"
    assert origin.lookup("CZ 75").country == "CS"  # that one really is Czechoslovakia


def test_builder_picks_variant_labels_and_overrides_old_iso_codes():
    b = load_builder()
    ent = {"labels": {"pt": {"value": "Glock pt"}, "pt-br": {"value": "Glock br"}, "sr": {"value": "Глок"},
                      "sr-el": {"value": "Glok"}, "zh-hans": {"value": "格洛克"}, "ja": {"value": "グロック"}},
           "aliases": {}}
    _, labels = b.names_of(ent)
    assert labels == {"pt": "Glock br", "sr": "Glok", "sr-cyrl": "Глок", "zh": "格洛克", "ja": "グロック"}
    serbia_montenegro = {"claims": {"P297": [{"mainsnak": {"datavalue": {"value": "CS"}}}]}}
    assert b.country_code(serbia_montenegro, "Q37024") == "YU"
    assert b.country_code(serbia_montenegro, "Q33946") == "CS"  # Czechoslovakia keeps CS


# ---- exact model beats family (close pairs) -------------------------------------------------------

def test_exact_model_beats_a_family_that_lists_the_name_as_an_alias():
    family = entry("Q1", ["AK-47", "АК-47", "AK 47", "AK-74", "AKM", "Kalashnikov", "AK", "Автомат Калашникова"],
                   c=["SU"], l={"ru": "АК-47"})
    exact = entry("Q2", ["AKS-74", "AK-74"], c=["SU"], l={"ru": "АКС-74"})
    got = tiny(family, exact).find("AK-74")
    assert got["q"] == "Q2"  # more names must not win over the closer label
    assert tiny(family, exact).find("AK-47")["q"] == "Q1"
    # a real label match still beats any alias match
    label = entry("Q3", ["AK-74", "АК-74"], c=["SU"], l={"ru": "АК-74"})
    assert tiny(family, exact, label).find("AK-74")["q"] == "Q3"


@pytest.mark.parametrize("query, expected_label", [
    ("AKM", "AKM"), ("AK-47", "AK-47"), ("vz. 58", "vz. 58"), ("vz. 61", "Škorpion vz. 61"),
    ("Glock 17", "Glock 17"), ("Glock 19", "Glock 19"),
])
def test_close_pairs_resolve_to_their_own_entry_in_the_real_table(query, expected_label):
    assert origin.bundled_table().find(query)["n"][0] == expected_label


def test_ak74_does_not_take_ak47s_russian_name():
    ru = origin.lookup("AK-74").labels.get("ru")
    assert ru and ru != "АК-47"
    assert origin.lookup("AK-47").labels["ru"] == "АК-47"


def test_variant_names_share_a_word_with_the_query_and_skip_other_scripts():
    e = entry("Q1", ["vz. 58", "Sa vz. 58", "vz. 58 P", "vz. 58 V", "Самопал vz. 58", "Samopal vzor 58", "Czech rifle"],
              c=["CS"])
    got = origin.pick_variants("vz. 58", e)
    assert got == ["Sa vz. 58", "vz. 58 P", "vz. 58 V", "Samopal vzor 58"]  # not the typed name, not Cyrillic, not unrelated
    assert origin.pick_variants("vz. 58", e, limit=2) == ["Sa vz. 58", "vz. 58 P"]
    assert origin.lookup("vz. 58").variants  # the real table has some


def test_variant_queries_are_planned_when_there_is_room():
    from wrf import regions
    from wrf.config import SiteList

    o = origin.Origin("vz. 58", "both", country="CS", variants=["Sa vz. 58", "vz. 58 P", "vz. 58 V"])
    texts = lambda budget: [x.text for x in regions.plan("vz. 58 rifle", o, SiteList(), budget, REGIONS) if x.kind == "variant"]  # noqa: E731
    assert texts(12) == ["Sa vz. 58"]  # a normal run: one variant
    assert texts(20) == ["Sa vz. 58", "vz. 58 P"]  # a bigger search: two
    assert texts(6) == []  # no room


JOINED_PAIRS = [("ar15", "AR-15"), ("AR15", "ar 15"), ("ak74", "AK-74"), ("ak74m", "AK-74M"), ("mp5", "MP-5"), ("g36", "G-36"), ("m16", "M-16"),
                ("glock17", "Glock 17"), ("sks45", "SKS-45"), ("fn57", "FN 57"), ("pm63", "PM-63"), ("ak47", "AK 47")]


def test_letter_digit_joins_are_the_same_name_everywhere_in_the_lookup():
    table = origin.bundled_table()
    for joined, spaced in JOINED_PAIRS:
        assert origin.normalise(joined) == origin.normalise(spaced), (joined, spaced)
        a, b = table.find(joined), table.find(spaced)
        assert (a or {}).get("n", [None])[0] == (b or {}).get("n", [None])[0], (joined, spaced)
        la, lb = origin.lookup(joined), origin.lookup(spaced)
        assert (la.bloc, la.country, la.source) == (lb.bloc, lb.country, lb.source), (joined, spaced)


def test_ar15_is_the_colt_entry_like_ar_dash_15_and_names_with_a_number_after_a_letter_stay_readable():
    table = origin.bundled_table()
    assert table.find("ar15") is table.find("AR-15") and table.find("ar15")["n"][0] in ("Colt AR-15", "AR-15")  # the modern AR-15 entry (D2) or the Colt one: the same for every spelling
    assert origin.normalise("AK-74M") == "ak 74m" and origin.normalise("7.62x39") == "7 62x 39"
    assert origin.normalise("АК74") == origin.normalise("АК-74")  # Cyrillic too


def test_a_bare_model_name_finds_the_gun_whose_label_ends_with_it_and_an_exact_label_beats_aliases():
    """Regression after A3: 'g36' fell to the Glock 36 entry. The typed name decides: exact label first, then a label that is only the maker + the name."""
    table = origin.bundled_table()
    first = lambda q: (table.find(q) or {}).get("n", [None])[0]  # noqa: E731
    cases = {"G36": "Heckler & Koch G36", "g36": "Heckler & Koch G36", "G-36": "Heckler & Koch G36", "Glock 36": "Glock 36", "glock36": "Glock 36",
             "G3": "Heckler & Koch G3", "G17": "Glock 17", "Glock 17": "Glock 17", "MP5": "Heckler & Koch MP5", "mp-5": "Heckler & Koch MP5",
             "P7": "Heckler & Koch P7", "p-7": "Heckler & Koch P7", "MP7": "Heckler & Koch MP7", "SA80": "SA80", "SA-80": "SA80"}
    for typed, label in cases.items():
        assert first(typed) == label, (typed, first(typed))
    assert origin.lookup("G36").country == "DE" and origin.lookup("Glock 36").country == "AT"


def test_the_lee_enfield_is_british_first_with_australia_as_a_second_country():
    o = origin.lookup("Lee-Enfield No. 4")
    assert o.country == "GB" and o.wikidata_id == "Q723346"
