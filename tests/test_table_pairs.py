"""R29 follow-up: the 23 same-search-name pairs of the gun table, checked one by one (tools/apply_table_pairs.py)."""

import sys
from pathlib import Path

import pytest

from wrf import origin, origin_pick, search_name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402

CLASHES = {  # typed name -> what the picker offers
    "Zastava M70": {"Zastava M70 rifle", "Zastava M70 pistol"},
    "M70": {"Zastava M70 rifle", "Zastava M70 pistol", "Winchester Model 70"},
    "Zastava M84": {"Zastava M84 Skorpion", "Zastava M84 machine gun"},
    "Type 56": {"Type 56 assault rifle", "Type 56 carbine"},
    "Vepr": {"Vepr Ukrainian rifle", "Molot Vepr rifle"},
    "Gepard": {"Gepard anti-materiel rifle", "Gepard submachine gun"},
    "Type 80": {"Type 80 pistol", "Type 80 GPMG"},
    "Type 92": {"Type 92 heavy machine gun", "Type 92 aircraft machine gun"},
    "Kalashnikov submachine gun": {"Kalashnikov submachine gun 1942", "Kalashnikov submachine gun 1948"},
    "PMM": {"Lucznik PMM", "Makarov PMM"},
}


@pytest.mark.parametrize("typed", sorted(CLASHES))
def test_real_clashes_stay_separate_and_the_picker_asks(typed):
    got = origin_pick.choices(typed)
    assert {c.run_as for c in got} == CLASHES[typed]
    for c in got:  # each choice, searched by its own name, is clear
        assert origin_pick.choices(c.run_as) == [], c.run_as
        assert origin.lookup(c.run_as).source == "table"


def test_no_two_entries_share_a_search_name_any_more():
    assert audit_table.audit()["samename"] == []


def test_merged_entries_are_one_gun_with_the_other_wikidata_id_kept():
    table = origin.bundled_table()
    for typed in ("OTs-14 Groza", "Korovin assault rifle", "SIG MCX", "Glock 19X", "Remington R11 RSASS", "S&T Motiv K14", "Milkor MGL", "Husqvarna M40", "LWRC Six8-UCIW"):
        hits = {i for i, _, _ in table.hits(origin.normalise(typed).split())}
        assert len(hits) == 1, typed
    by_q = {e["q"]: e for e in table.entries}
    assert "Q56807989" in by_q["X070"]["q_alias"] and "Q110271008" in by_q["Q142928"]["q_alias"] and "Q4549288" in by_q["X067"]["q_alias"]
    assert by_q["X067"]["y"] == 2012 and by_q["Q4127959"]["c"] == ["SE"]  # the year of the better-documented item, the maker's country
    assert not any(n.lower().endswith(" eng") for e in table.entries for n in e["n"])


def test_crew_served_guns_are_gone_and_the_machine_gun_and_the_rifle_stay():
    table = origin.bundled_table()
    names = {n for e in table.entries for n in e["n"]}
    assert not {"M60 recoilless gun", "M40 recoilless rifle", "TM-1-180", "25 mm APX modèle 1937"} & names
    assert origin.lookup("M60").manufacturer == "General Dynamics" and origin.lookup("M40").manufacturer == "United States Marine Corps"


def test_the_cz_75_tactical_sports_is_its_own_entry():
    assert origin_pick.choices("CZ 75") == []
    assert origin.lookup("CZ 75").names[0] == "CZ 75" and origin.lookup("CZ 75 Tactical Sports").names[0] == "CZ 75 Tactical Sports"


def test_fn_browning_150_is_split_from_the_buck_mark():
    fn = origin.lookup("fn 150")
    assert fn.names[0] == "FN Browning 150" and fn.country == "BE" and fn.manufacturer == "FN Herstal"
    assert search_name.for_origin("fn 150", fn) == "FN Browning 150"
    buck = origin.lookup("Browning Buck Mark")
    assert buck.names[0] == "Browning Buck Mark" and not {"FN 150", "FN Browning 150"} & set(buck.names) and buck.country == "US"
