"""0.24.4: Russian case endings in names, and the Stevens 320 clash on the Benelli M3 board."""

from wrf import rivals


def test_case_forms_only_for_cyrillic_feminine_names():
    assert "сайги 12" in rivals.case_forms("сайга 12")
    assert rivals.case_forms("saiga 12") == []
    assert rivals.case_forms("сайга") == []  # a bare word is never widened
    assert rivals.case_forms("ак 74") == []  # too short


def test_declined_name_counts_as_ours():
    keys = rivals.naming_keys("Saiga-12")
    assert rivals.names_ours("Приклад для Сайги 12 К", keys)
    assert rivals.names_ours("Сайгу 12 купить", keys)
    assert not rivals.names_ours("Сайги 20 купить", keys)


def test_stevens_320_is_a_rival_of_the_benelli_m3():
    assert rivals.names_other_gun("Sold at Auction: 2 STEVENS MODEL 320 SHOTGUNS.", "Benelli M3")
