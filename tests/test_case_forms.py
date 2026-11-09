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


def test_three_letter_own_name_counts_akm():
    keys = rivals.naming_keys("AKM")
    assert rivals.names_ours("Тюнинг АКМ автомат", keys) and rivals.names_ours("AKM rifle", keys) and rivals.names_ours("AKMS photo", keys)
    assert rivals.names_ours("ММГ АКМ", keys) and rivals.names_ours("АКМ", keys)  # a Cyrillic 3-letter name is the gun's usual name; ММГ is a gun word
    assert not rivals.names_ours("AKM", keys) and rivals.names_ours("AKM rifle", keys)  # a Latin short code needs a gun word (the KS-23 rule)
    assert not rivals.names_ours("AK-74 rifle", keys)


def test_short_names_did_not_come_back():
    for gun, bad in [("Degtyarov RPD", ["Rapid7 RPD scan", "RPD police department"]), ("Makarov PM", ["PM pistol", "PM"]), ("FN FAL", ["FAL"])]:
        keys = rivals.naming_keys(gun)
        assert not any(rivals.names_ours(t, keys) for t in bad), gun
    assert rivals.names_ours("RPD light machine gun", rivals.naming_keys("Degtyarov RPD")) and rivals.names_ours("FN FAL", rivals.naming_keys("FN FAL"))


def test_zastava_m19_bare_name_counts_and_the_other_zastavas_are_rivals():
    keys = rivals.naming_keys("Zastava M19")
    assert rivals.names_ours("M19 modular assault rifle", keys) and not rivals.names_ours("Zastava M70AB2 rifle", keys)
    for t in ("Zastava M70AB2 rifle", "Zastava ZPAP M85 pistol", "Zastava M92 SBR"):
        assert rivals.names_other_gun(t, "Zastava M19"), t


def test_listed_rivals_are_judged_as_written_not_as_name_plus_suffix():
    assert rivals.names_other_gun("Springfield M1A rifle", "M1 Garand")
    assert not rivals.names_other_gun("M1 Garand vs M1A", "M1 Garand")  # ours is named too
    assert rivals.names_other_gun("Tavor SAR rifle", "IWI Tavor X95") and rivals.names_other_gun("Arisaka Type 38", "Arisaka Type 99")


def test_rpg7_gets_russian_ammunition_queries_even_when_its_home_region_is_not_ru():
    from wrf import magazines, origin

    q = magazines.queries("RPG-7", origin.lookup("RPG-7"), origin.load_regions(), "us", lambda gun, reg, o: gun)
    assert any(x.language == "ru" and "ПГ-7В" in x.text for x in q) and len(q) == 5


def test_cyrillic_short_names_count_and_latin_ones_do_not_without_a_gun_word():
    rpd, pm = rivals.naming_keys("Degtyarov RPD"), rivals.naming_keys("Makarov PM")
    assert rivals.names_ours("РПД", rpd) and rivals.names_ours("СХП ПМ", pm) and rivals.names_ours("охолощенный ПМ", pm)
    assert not rivals.names_ours("ПМ", pm) and not rivals.names_ours("RPD police department", rpd) and not rivals.names_ours("PM", pm)
    assert rivals.names_ours("РПК", rivals.naming_keys("RPK")) and rivals.names_ours("СВД", rivals.naming_keys("SVD"))


def test_omega_36m_listed_rivals_win_on_the_accessory_path():
    g = "SilencerCo Omega 36M"
    assert rivals.listed_rival("SilencerCo Omega 9K Review", g) == "silencerco omega 9k"
    assert rivals.listed_rival("Omega 300 Silencer Online", g) == "omega 300"
    assert rivals.listed_rival("Часы Omega 300M Автоподзавод", g)
    assert rivals.listed_rival("SilencerCo Omega 36M suppressor", g) is None
    assert rivals.listed_rival("SilencerCo Omega 36M vs Omega 9K", g) is None


def test_zastava_m19_other_zastava_models_are_rivals():
    g = "Zastava M19"
    for t in ["Zastava M70B1 ak akm 7,62x39", "Zastava M66 Images", "Zastava Z-10 10mm pistol", "File:M09 zastava.jpg", "Застава M64 M70 M77 M92", "Файл:M70AB2.jpg - Википедия", "PAPM77 Furniture Set"]:
        assert rivals.names_other_gun(t, g), t
    for t in ["Zastava M19 MCS rifle", "M19 vs Zastava M70", "Zastava Developing New Modular Assault Rifle"]:
        assert rivals.names_other_gun(t, g) is None, t


def test_gatling_1874_modern_miniguns_are_rivals_but_the_camel_gun_stays():
    g = "Gatling gun (Model 1874)"
    assert rivals.names_other_gun("Monstrously Powerful Machine Gun, M134 GAU-17 Gatling Gun", g)
    assert rivals.names_other_gun("Colt Model 1874 Camel Gatling Gun", g) is None


def test_a_minigun_glued_to_a_prefix_is_a_rival_of_the_gatling_gun():
    assert rivals.names_other_gun("File:DGTAMinigun.jpg", "Gatling gun")
    assert not rivals.names_other_gun("Colt Model 1877 Bulldog Gatling gun", "Gatling gun")


def test_hyphen_space_none_and_cyrillic_lookalikes_are_one_model_code():
    from wrf.origin import normalise

    assert normalise("AA-12") == normalise("AA 12") == normalise("AA12") == normalise("АА-12")  # Cyrillic А А
    assert normalise("B&T MP9") == normalise("B+T MP 9") == normalise("BT MP9")
    assert normalise("АК-74") == normalise("AK-74")  # the same code, the script only matters for local-language queries (fold=False)
    assert normalise("АК-74", False) != normalise("AK-74", False)
    assert normalise("сайга01") != normalise("caira01")  # a real word keeps its Cyrillic letters


def test_type_words_are_never_part_of_a_name_in_any_language():
    keys = rivals.naming_keys("Mossberg 500")
    assert not any("strzelba" in k for k in keys)
    assert rivals.names_ours("Strzelba Mossberg 500", keys) and not rivals.names_ours("Strzelba pump action", keys)
    pps = rivals.naming_keys("PPSh-41")
    assert rivals.names_ours("PPSh-41 samopal", pps) and not rivals.names_ours("samopal vz. 24", pps)


def test_the_aa12_is_found_under_every_one_of_its_names():
    keys = rivals.naming_keys("Atchisson Assault Shotgun")
    for title in ("AA-12 full auto", "AA12 drum", "АА-12 дробовик", "Atchisson AA-12"):
        assert rivals.names_ours(title, keys), title


def test_a_percent_encoded_again_and_again_address_is_decoded_back_once():
    from wrf.models import Candidate

    c = Candidate("https://gun.rodeo/a/%252525252525e4/x.jpg", "https://gun.rodeo/p/%2525", "gun.rodeo", None, None, "t")
    assert "%2525" not in c.image_url and c.page_url.endswith("%25")
    assert Candidate("https://a.com/b%20c.jpg", None, "a.com", None, None, "t").image_url == "https://a.com/b%20c.jpg"


def test_a_link_with_one_slash_after_the_scheme_is_the_sites_own_path():
    from wrf.expand_page import join_url

    assert join_url("https://gunszip.org/gallery/p.html", "http:/images/a.jpg") == "https://gunszip.org/images/a.jpg"
    assert join_url("gunszip.org/p", "/images/a.jpg") == "https://gunszip.org/images/a.jpg"


def test_the_mp9_family_and_the_mossberg_family_are_rivals_but_pages_naming_both_stay():
    assert rivals.names_other_gun("B&T APC9 PRO sub machine gun", "B&T MP9")
    assert rivals.names_other_gun("tmp7052.jpg", "B&T MP9", glued=True)
    assert not rivals.names_other_gun("B&T MP9 and TP9", "B&T MP9")
    assert rivals.names_other_gun("Mossberg 590A1 shotgun", "Mossberg 500") and rivals.names_other_gun("Maverick 88", "Mossberg 500")
    assert not rivals.names_other_gun("Mossberg 500/590 pump", "Mossberg 500")
    assert rivals.names_other_gun("RPG-29 Vampir", "RPG-7") and rivals.names_other_gun("РПГ-26 Аглен", "RPG-7")


def test_a_page_naming_two_guns_needs_the_picture_itself_to_name_ours():
    from wrf.models import Candidate

    page = Candidate("https://forum.guns.ru/img/a123.jpg", "https://forum.guns.ru/t/1", "forum.guns.ru", None, None, "t", title="ППД, ППШ, ППС : разновидности")
    named = Candidate("https://forum.guns.ru/img/ppsh41-left.jpg", "https://forum.guns.ru/t/1", "forum.guns.ru", None, None, "t", title=page.title)
    kept, dropped = rivals.drop_other_gun([page, named], "PPSh-41")
    assert kept == [named] and dropped == 1
    ppsh = Candidate("https://x.cz/a.jpg", "https://x.cz/p", "x.cz", None, None, "t", title="PPŠ-41 samopal")
    assert rivals.drop_other_gun([ppsh], "PPSh-41")[1] == 0  # the Czech PPŠ-41 is ours (the plain "pps" is not a listed rival)


def test_an_unlisted_name_says_so_in_the_finish_block_with_the_closest_names():
    from wrf import pipeline_pre, ui_text
    from wrf.report import RunReport

    report = RunReport(gun="Vortex Zzz-9", out_dir=None)
    where, gun, _ = pipeline_pre.resolve_origin("Vortex Zzz-9", "Vortex Zzz-9", False, None, False, lambda m: None, report)
    assert where.attachment and where.attachment["unlisted"] and where.attachment["m"] == "Vortex"
    assert report.not_listed.startswith("This name isn't in the app's list, so results may be less accurate.")
    head, rows = ui_text.finish_rows(report)
    assert ("Name", report.not_listed) in rows
    known = RunReport(gun="Glock 17", out_dir=None)
    pipeline_pre.resolve_origin("Glock 17", "Glock 17", False, None, False, lambda m: None, known)
    assert known.not_listed == ""


def test_the_video_game_note_is_not_shown_when_many_real_pictures_were_only_dropped_as_small_or_not_the_right_gun():
    from wrf import ui_text
    from wrf.report import RunReport

    r = RunReport(gun="AA-12", out_dir=None)
    r.sections = {"side": 6}
    r.board_size, r.blocked_games = 60, 120
    assert any("video games" in text for _, text in ui_text.finish_rows(r)[1])  # nothing else was found: the note is right
    r.wrong_gun, r.skipped_small = 44, 30
    assert not any("video games" in text for _, text in ui_text.finish_rows(r)[1])


def test_few_full_size_pictures_keep_the_small_sharp_ones_and_say_so_many_cut_them_again():
    from wrf import pipeline_end, ui_text
    from wrf.models import Candidate, ImageRecord, Placement
    from wrf.report import RunReport

    def rec(n, small):
        r = ImageRecord(Candidate(f"u/{n}", "p", "d", None, None, "t"))
        r.scores.small = small
        r.placement = Placement("side", n, 0.5)
        return r

    few = {"side": [rec(i, False) for i in range(5)] + [rec(9, True), rec(10, True)]}
    report = RunReport(gun="AA-12", out_dir=None)
    assert len(pipeline_end.trim_small(few, report)["side"]) == 7 and report.small_auto == 2
    assert ("Small pictures", "Few full-size pictures were found, so smaller sharp ones were added.") in ui_text.finish_rows(report)[1]
    many = {"side": [rec(i, False) for i in range(40)] + [rec(99, True)]}
    report2 = RunReport(gun="Glock 17", out_dir=None)
    assert len(pipeline_end.trim_small(many, report2)["side"]) == 40 and report2.small_auto == 0
