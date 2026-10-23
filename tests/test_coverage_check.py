"""B5: docs/COVERAGE_CHECK.md as a test: every gun of the checklist's two tables is found and is the right gun (country, maker word in the label).

`AMBIGUOUS` names have two real guns behind them; the lookup returns one of the allowed countries now and the "Did you mean?" picker (test_picker.py)
offers both."""

import pytest

from wrf import origin

# typed -> (words the matched label must contain (lower case, any one), countries allowed)
NOT_FOUND = {
    "ASh-12": ("ash 12", {"RU"}), "ash-12": ("ash 12", {"RU"}), "ash12": ("ash 12", {"RU"}), "Uzi": ("uzi", {"IL"}), "APB": ("apb", {"SU", "RU"}),
    "M45A1": ("m 45a 1", {"US"}), "SR-1MP Gyurza": ("sr 1mp", {"RU"}), "PL-15": ("pl 15", {"RU"}), "PP-9 Klin": ("klin", {"RU"}), "STM-9": ("stm 9", {"RU"}),
    "AKMN": ("akmn", {"SU", "RU"}), "VPO-209": ("vpo 209", {"RU"}), "VPO-215 Gornostay": ("vpo 215", {"RU"}), "RD-704": ("rd 704", {"US"}),
    "HK 416A5": ("hk 416", {"DE"}), "ADAR 2-15": ("adar", {"RU"}), "Lone Star TX-15": ("tx 15", {"US"}), "RSASS": ("rsass", {"US"}), "DVL-10": ("dvl 10", {"RU"}),
    "FN40GL": ("fn 40gl", {"BE"}), "Milkor M32A1": ("milkor", {"ZA"}), "CMMG Mk47 Mutant": ("mk 47", {"US"}), "Mk 18 Mjolnir": ("mjolnir", {"US"}),
}
WRONG = {
    "HK G28": ("g 28", {"DE"}), "Beretta M9A3": ("m 9a 3", {"IT"}), "VPO-136 Vepr-KM": ("vpo 136", {"RU"}), "VPO-101 Vepr Hunter": ("vpo 101", {"RU"}),
    "Mossberg 590A1": ("mossberg 590", {"US"}), "AK-74M": ("ak 74m", {"SU", "RU"}), "AKS-74UB": ("aks 74ub", {"SU", "RU"}), "PPSh-41": ("ppsh 41", {"SU"}),
    "Saiga-9": ("saiga 9", {"RU"}),
}
# B6 / B7: Ukrainian guns (own bloc), Korean short names, Glock models the table lacked
UKRAINE_KOREA = {
    "Fort-12": ("fort 12", {"UA"}), "Fort-14": ("fort 14", {"UA"}), "Fort-221": ("fort 221", {"UA"}), "Fort-224": ("fort 224", {"UA"}), "Fort-227": ("fort 227", {"UA"}),
    "Fort-228": ("fort 228", {"UA"}), "Z-15": ("z 15", {"UA"}), "Z-008": ("z 008", {"UA"}), "UAR-15": ("uar 15", {"UA"}), "Malyuk": ("malyuk", {"UA"}),
    "Малюк": ("malyuk", {"UA"}), "KM-7.62": ("km 7 62", {"UA"}),
    "K1": ("k 1", {"KR"}), "K1A": ("k 1", {"KR"}), "K5": ("k 5", {"KR"}), "K7": ("k 7", {"KR"}), "K14": ("k 14", {"KR"}), "K2": ("k 2", {"KR"}), "K2C1": ("k 2c", {"KR"}),
    "Glock 43X": ("glock 43x", {"AT"}), "Glock 48": ("glock 48", {"AT"}),
}
AMBIGUOUS = {"SA-58": {"US", "CS", "CZ"}, "MP-43": {"RU", "DE", "IT"}, "MP-18": {"RU", "DE"}, "PMM": {"RU", "SU", "PL"}}


@pytest.mark.parametrize("typed,expect", list(NOT_FOUND.items()) + list(WRONG.items()) + list(UKRAINE_KOREA.items()))
def test_every_gun_of_the_checklist_is_found_and_right(typed, expect):
    words, countries = expect
    table = origin.bundled_table()
    entry = table.find(typed)
    assert entry is not None, typed
    assert words in origin.normalise(" ".join(entry["n"][:3])), (typed, entry["n"][:3])
    got = origin.lookup(typed)
    assert got.source == "table" and got.country in countries, (typed, got.country)


@pytest.mark.parametrize("typed,countries", list(AMBIGUOUS.items()))
def test_ambiguous_short_codes_find_a_gun_of_an_allowed_country(typed, countries):
    assert origin.lookup(typed).country in countries


def test_the_maker_in_the_query_must_agree_with_the_entry():
    assert origin.bundled_table().find("HK G28")["n"][0] == "Heckler & Koch G28"  # not Glock 28
    assert origin.bundled_table().find("Glock 28")["n"][0] == "Glock 28"
    assert "vepr" in origin.normalise(origin.bundled_table().find("Molot VPO-136")["n"][0]) and origin.lookup("VPO-136 Vepr-KM").country == "RU"  # not the Ukrainian Vepr


def test_every_hand_added_gun_says_where_it_was_checked_and_has_a_country():
    import json

    extra = json.load(open(origin.origin_rules.EXTRA_FILE, encoding="utf-8"))
    for e in extra["entries"]:
        assert e["v"] and e["c"] and e["n"] and e["q"].startswith("X"), e["n"][:1]
