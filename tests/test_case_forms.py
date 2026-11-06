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


def test_launcher_magazines_need_launcher_name_and_an_ammo_word():
    from wrf import launchers

    for gun, ok, no in [("RShG-2", "Выстрел РШГ-2 учебный", "РШГ-2 тубус в руках"),
                        ("RPG-7", "RPG-7 inert training round on display", "RPG-7 launcher photo"),
                        ("M72 LAW", "M72 LAW rocket cutaway", "M72 LAW soldier")]:
        assert launchers.ammo_named(gun, None, ok), gun
        assert not launchers.ammo_named(gun, None, no), gun
    assert launchers.ammo_named("RShG-2", None, "RShG 2 rocket")
    assert not launchers.ammo_named("Glock 17", None, "Glock 17 round")


def test_inert_rocket_launcher_is_the_whole_tube_not_ammo():
    from wrf import launchers

    assert not launchers.ammo_named("M72 LAW", None, "INERT US M72 LAW ROCKET LAUNCHER")
    assert launchers.ammo_named("M72 LAW", None, "M72 LAW rocket")
    assert launchers.ammo_named("M72 LAW", None, "M72 LAW rocket launcher cutaway")


def test_another_launchers_ammo_does_not_count_unless_ours_is_named_too():
    from wrf import launchers

    assert not launchers.ammo_named("RShG-2", None, "Инертный выстрел РПГ-26")
    assert launchers.ammo_named("RShG-2", None, "Инертный выстрел РПГ-26 и РШГ-2")
    assert launchers.ammo_named("RPG-7", None, "PG-7VM round")  # the ammunition alone names it


def test_rpg7_gets_ammunition_queries_by_name_in_both_languages():
    from wrf import launchers

    q = launchers.queries("RPG-7", None, True)
    texts = [t for t, _ in q]
    assert "PG-7V round" in texts and "TBG-7V" in texts and "ПГ-7В выстрел" in texts and len(q) == 5
