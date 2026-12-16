"""(0.28) Rival / variant families: EOTech XPS2 vs XPS3, Glock models, CZ 75 versions, TOZ family, Molot Vintorez; blank-firer makers."""

import pytest

from wrf import blocklist, rivals
from wrf.models import Candidate


def c(title):
    return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title)


@pytest.mark.parametrize("gun,title", [
    ("EOTech XPS3", "EOTech XPS2-300 holographic"), ("EOTech XPS3", "EXPS2-0 EOTech"), ("EOTech XPS3", "EOTech 512 sight"),
    ("Glock 19", "Glock 48 slim"), ("Glock 19", "Glock 43X"), ("TOZ-34", "Запчасти от ТОЗ-БМ"), ("TOZ-34", "ТОЗ-106 карабин"),
    ("VSS Vintorez", "Molot Armz Vintorez 9x39"), ("VSS Vintorez", "Винторез СХ"),
    ("CZ 75 Compact", "CZ 75 Champion"), ("CZ 75 Compact", "CZ 75 Tactical Sports"), ("CZ 75 Compact", "Bedienungsanleitung CZ 75 P-07"),
])
def test_another_member_of_the_family_is_dropped(gun, title):
    assert not rivals.drop_other_gun([c(title)], gun)[0]


@pytest.mark.parametrize("gun,title", [("EOTech XPS3", "EOTech XPS3-0 holographic"), ("Glock 19", "Glock 19 Gen 5"), ("Glock 19", "Glock 19X"), ("TOZ-34", "ТОЗ-34 охотничье"),
                                       ("VSS Vintorez", "VSS Vintorez Tula"), ("CZ 75 Compact", "CZ 75 Compact Tactical"), ("CZ 75", "CZ 75 Champion")])
def test_our_own_names_and_the_whole_family_stay(gun, title):
    assert rivals.drop_other_gun([c(title)], gun)[0]


@pytest.mark.parametrize("title", ["Retay G19C Glock 19", "Blow TR 92 pistol", "Stalker M906 blank", "Kuzey 1911 blank", "Zoraki 925"])
def test_blank_firer_makers_are_blocked(title):
    assert blocklist.check(c(title)) is not None


@pytest.mark.parametrize("title", ["Mossberg 500 Stalker", "Retay Gordion 12 gauge", "Mosin Nagant СХП охолощенный"])
def test_real_guns_with_similar_words_stay(title):
    assert blocklist.check(c(title)) is None


def test_hosts_of_one_site_share_the_cap_and_the_waiting_budget():
    from wrf import gather

    assert gather.site_key("i3.guns.ru") == gather.site_key("forum.guns.ru") == "guns.ru" and gather.site_key("www.example.com") == "example.com"


def test_a_base_href_decides_where_relative_pictures_are():
    from wrf import expand_page

    html = '<html><head><base href="/"><title>t</title></head><body><article><img src="public/images/a.jpg"></article></body></html>'
    images, _, _ = expand_page.parse_page(html, "https://for-gun.ru/catalog/otkrytogo-tipa/p1")
    assert images == ["https://for-gun.ru/public/images/a.jpg"]
    plain, _, _ = expand_page.parse_page(html.replace('<base href="/">', ""), "https://for-gun.ru/catalog/otkrytogo-tipa/p1")
    assert plain == ["https://for-gun.ru/catalog/otkrytogo-tipa/public/images/a.jpg"]


def test_a_gun_makers_media_kit_is_not_a_seed_for_an_optic():
    from wrf import origin, regions_seeds

    seed = {"domain": "iwi.us", "verified": True, "for_makers": ["iwi", "tavor", "galil"]}
    assert not regions_seeds.seed_applies(seed, "Vortex Zzz-9", origin.lookup("Vortex Zzz-9"), False)
    assert regions_seeds.seed_applies(seed, "IWI Tavor X95", origin.lookup("IWI Tavor X95"), False)
    assert blocklist.check(c("Index of /wp-content/uploads/2020")) is not None and blocklist.check(c("Glock wallpaper HD")) is not None


# ---- 0.28.4 -------------------------------------------------------------------------------------------------------------------------------

def test_a_bare_cyrillic_code_gets_the_kind_of_gun_in_front():
    from wrf import regions_cands

    assert regions_cands.short_code_with_type("ТТ", "Tokarev TT-33") == "пистолет ТТ" and regions_cands.short_code_with_type("ПМ", "Makarov PM") == "пистолет ПМ"
    assert regions_cands.short_code_with_type("Пистолет Макарова", "x") == "Пистолет Макарова" and regions_cands.short_code_with_type("TT-33", "x") == "TT-33"


@pytest.mark.parametrize("domain", ["gamedevmarket.net", "sketchfab.com", "turbosquid.com", "cgtrader.com", "fab.com"])
def test_3d_asset_stores_are_game_sites(domain):
    assert blocklist.check(Candidate(f"https://{domain}/a.jpg", f"https://{domain}/p", domain, None, None, "t", title="Tokarev TT-33 pistol")) is not None


def test_a_listing_titled_magazine_is_a_magazine():
    from wrf import magazines

    assert magazines.title_hit(c("Магазин для ТТ 8 патронов")) and magazines.title_hit(c("TT-33 magazine")) and not magazines.title_hit(c("Магазин ТТ купить в магазине"))


def test_a_site_over_its_share_goes_to_the_extra_folder_on_every_board_size():
    from wrf import sorter
    from wrf.models import Candidate, ImageRecord, Placement

    def rec(i, over):
        r = ImageRecord(Candidate(f"u{i}", None, "d", None, None, "t"))
        r.scores.site_surplus = over
        r.placement = Placement(section="side", rank=i, score=1.0)
        return r

    board = {name: [] for name in sorter.SECTIONS}
    board["side"] = [rec(1, False), rec(2, True), rec(3, False), rec(4, True)]
    for size in (0, 60):
        kept, extra = sorter.select_board(dict(board), size)
        assert [r.candidate.image_url for r in kept["side"]] == ["u1", "u3"] and [r.candidate.image_url for r in extra["side"]] == ["u2", "u4"]


def test_the_stopped_only_funnel_line_is_hidden_at_zero():
    from types import SimpleNamespace

    from wrf import funnel

    steps = funnel.build(SimpleNamespace(found=10, not_fetched=0, placed=10))
    assert not any("run was stopped" in s.label for s in steps)
    steps = funnel.build(SimpleNamespace(found=10, not_fetched=3, placed=7))
    assert any("run was stopped" in s.label for s in steps)


# ---- 0.28.5: magazines, revolvers, long variant names --------------------------------------------------------------------------------------

@pytest.mark.parametrize("title,domain,hit", [
    ("Handloader Magazine - Colt SAA", "x.example", False), ("On Target Magazine EOTech", "x.example", False), ("Russian TT-33 with a Matching Magazine", "x.example", False),
    ("TT-33 with 2 magazines", "x.example", False), ("Tokarev TT-33 1936 - YouTube", "youtube.com", False), ("Glock 19 magazine 15 rd", "youtube.com", True),
    ("TOKAREV TT33 7.62x25 MAGAZINE in Firearm accessories", "x.example", True), ("TT33 magazine 8 rd", "x.example", True), ("Магазин для ТТ", "x.example", True),
    ("Tokarev TT30 / TT33 magazin, new production", "x.example", True), ("zásobník Colt 1911", "x.example", True), ("Glock 19 magazine for sale", "x.example", True),
])
def test_only_a_title_about_a_magazine_counts(title, domain, hit):
    from wrf import magazines

    magazines.KIND = "box"
    assert magazines.title_hit(Candidate("u", None, domain, None, None, "t", title=title)) is hit


def test_a_revolvers_section_is_cylinders_speedloaders_and_moon_clips():
    from wrf import magazines

    for g in ("Colt Single Action Army", "Colt Python", "Nagant M1895", "Smith & Wesson Model 29"):
        assert magazines.feed_kind(g) == "revolver"
    assert magazines.feed_kind("Glock 19") == "box" and magazines.feed_kind("TOZ-34") == "none"
    magazines.KIND = "revolver"
    try:
        assert magazines.title_hit(c("Colt SAA speedloader")) and magazines.title_hit(c("moon clip .45 Colt")) and not magazines.title_hit(c("Colt Single Action Army 1st Generation Cavalry"))
        assert not magazines.title_hit(c("Colt SAA Handloader Magazine"))
    finally:
        magazines.KIND = "box"


@pytest.mark.parametrize("title", ["CZ 75 no. 1,000,001", "CZ 75 Phantom", "CZ 75 Compact Shadow Line", "CZ 75 Shadow 2"])
def test_long_and_overlapping_version_names_are_other_versions_of_the_compact(title):
    assert not rivals.drop_other_gun([c(title)], "CZ 75 Compact")[0]


@pytest.mark.parametrize("title", ["CZ 75 Compact Tactical", "CZ 75 D Compact", "CZ 75 P-01"])
def test_the_compacts_own_names_stay(title):
    assert rivals.drop_other_gun([c(title)], "CZ 75 Compact")[0]


# ---- 0.28.6 ---------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("title", ["AK-12 Anime armies, Cute anime soldier", "AK-12 by Maridjan on DeviantArt An94 bo2", "AK-12 fan art", "gun girl AK12", "アニメ AK-12"])
def test_the_banned_words_drop_a_picture_whatever_its_scores(title):
    assert blocklist.check(c(title)) == blocklist.BANNED


def test_a_real_name_with_a_banned_word_is_let_through_and_the_hit_is_named():
    assert blocklist.check(c("Magpul MOE handguard on an AK")) is None
    assert blocklist.banned_hit("AK-12 Anime armies") == "anime"


def test_a_document_needs_a_firearm_word_and_is_read_once():
    from wrf import documents

    assert not documents.has_firearm_word("TM 5-1050 Batching Plant, Aggregate (Blaw-Knox)", "concrete mixer") and documents.has_firearm_word("M203 grenade launcher manual")
    text = "Tokarev TT-33 pistol safety service manual " * 40
    assert documents.text_fingerprint(text) and documents.text_fingerprint(text) == documents.text_fingerprint(text.upper())


def test_a_calibre_with_the_makers_name_and_an_o_in_a_code_are_cleaned():
    assert "anaconda" in rivals.clean_codes("Anaconda .45 Colt revolver").lower() and "45" not in rivals.clean_codes("Anaconda .45 Colt revolver")
    assert "SP-01" in rivals.clean_codes("CZ SP-O1 Shadow Line")
    assert not rivals.drop_other_gun([c("Colt Anaconda 45 Colt revolver")], "Colt Single Action Army")[0]
    assert not rivals.drop_other_gun([c("U.S. Colt 1911 .45 magazine")], "Colt Single Action Army")[0]
    assert not rivals.drop_other_gun([c("CZ SP-O1 Shadow Line pistol")], "CZ 75 Compact")[0] and not rivals.drop_other_gun([c("CZ 75 SEMICOMPACT")], "CZ 75 Compact")[0]
    assert not rivals.drop_other_gun([c("Model 629 Stealth Hunter")], "Smith & Wesson Model 29")[0] and rivals.drop_other_gun([c("Smith & Wesson Model 29-2 .44 Magnum")], "Smith & Wesson Model 29")[0]


def test_commons_pictures_that_do_not_name_the_gun_are_dropped_and_ammo_codes_have_words():
    from wrf import pipeline, trace

    cz = [Candidate("https://x/a.jpg", "https://commons.wikimedia.org/wiki/File:CZ_Standard_division_handgun_with_magwell.jpg", "commons.wikimedia.org", None, None, "commons-api", title="CZ Standard division handgun with magwell"),
          Candidate("https://x/b.jpg", "https://commons.wikimedia.org/wiki/File:CZ_75_Compact.jpg", "commons.wikimedia.org", None, None, "commons-api", title="CZ 75 Compact")]
    from types import SimpleNamespace

    out = pipeline.source_gate([cz], "CZ 75 Compact", rivals.naming_keys("CZ 75 Compact"), None, True, trace.current(), SimpleNamespace(other_gun=0))
    assert [x.title for x in out[0]] == ["CZ 75 Compact"]
    from wrf import launchers

    assert not any(q[0].strip() in ("M406", "M433") for q in launchers.queries("M203"))


# ---- 0.28.7 ---------------------------------------------------------------------------------------------------------------------------------------

def test_a_typed_version_fills_the_board_in_tiers_parent_only_pictures_take_the_slots_left():
    from wrf import sorter
    from wrf.models import ImageRecord, Placement

    def rec(i, name):
        r = ImageRecord(Candidate(f"u{i}", None, "d", None, None, "t", title=name))
        r.placement = Placement(section="side", rank=i, score=1.0 - i / 100)
        return r

    board = {n: [] for n in sorter.SECTIONS}
    board["side"] = [rec(1, "CZ 75"), rec(2, "CZ 75 Compact"), rec(3, "CZ 75"), rec(4, "CZ 75 Compact"), rec(5, "CZ 75 Compact")]
    first = lambda r: "compact" in r.candidate.title.lower()  # noqa: E731
    kept, extra = sorter.select_board_tiered(board, 4, first)
    assert [r.candidate.image_url for r in kept["side"]] == ["u2", "u4", "u5", "u1"] and [r.candidate.image_url for r in extra["side"]] == ["u3"]


def test_a_file_name_that_names_another_gun_is_a_rival_drop_even_when_the_page_names_ours():
    pic = Candidate("https://alternathistory.example/img/browning_m1919_machine_gun.jpg", "https://alternathistory.example/m249-saw-article", "alternathistory.example", None, None, "t", title="M249 SAW: the squad automatic weapon")
    assert not rivals.drop_other_gun([pic], "M249 SAW")[0]


# ---- (2026-12-16) the Galil and Galil ACE split (the user's Galil ACE run) and the guns that come in generations ------------------------


@pytest.mark.parametrize("gun,title", [
    ("Galil ACE", "Galil wooden stock, deactivated assault rifle"), ("Galil ACE", "IMI Galil ARM 5.56"), ("Galil ACE", "Автомат Галиль"),
    ("Galil ACE Gen 2", "IWI Galil ACE Gen 1 rifle"), ("Galil ACE Gen 1", "Galil ACE Gen II 7.62x39"), ("Galil ACE Gen 1", "IWI GAR37"), ("Galil ACE Gen 1", "iwi-galil-ace-g2-7-62"), ("Galil ACE Gen 2", "iwi-gen-1-galil-ace-pistol-545x39"), ("Galil ACE Gen 1", "iwi-galil-aceg2-sbr-762x39"), ("Galil ACE Gen 1", "karabinek-iwi-galil-ace-sbr-gen-2-30nb"), ("Galil ACE Gen 1", "galil-ace-5-56-gen-2"), ("Galil ACE Gen 2", "Galil ACE 7.62 Gen 1 pistol"), ("Galil", "File:ACE_GAP55613RNLSB.jpg"), ("Galil", "IWI GAP39 pistol"),
    ("Galil", "IWI Galil ACE 32"), ("Galil", "Галиль АСЕ 32"), ("Galil SAR", "Micro Galil MAR"),
    ("Glock 17 Gen 4", "Glock 17 Gen5 MOS"), ("Desert Eagle Mark XIX", "Desert Eagle Mark VII .44"), ("Steyr AUG A3", "Steyr AUG A1 rifle"),
    ("MP5A5", "HK MP5A3 retractable stock"), ("M&P Shield", "M&P Shield Plus 9mm"), ("Tavor X95", "IWI TAR-21 IDF"), ("FN Five-seveN MK3", "Five-seveN MK2"),
])
def test_another_generation_or_the_other_galil_is_dropped(gun, title):
    assert not rivals.drop_other_gun([c(title)], gun)[0]


@pytest.mark.parametrize("gun,title", [
    ("Galil ACE", "IWI Galil ACE Gen 2 rifle"), ("Galil ACE", "Галиль АСЕ 32"), ("Galil ACE Gen 2", "IWI GAR37 7.62x39"), ("Galil ACE Gen 2", "Galil ACE review"),
    ("Galil", "Galil rifle"), ("Glock 17 Gen 4", "Glock 17 pistol"), ("MP5A5", "MP5 A5"), ("M&P Shield", "Smith & Wesson M&P Shield"),
])
def test_the_own_generation_and_the_family_name_stay(gun, title):
    assert rivals.drop_other_gun([c(title)], gun)[0]


def test_every_version_of_a_family_finds_its_guns_entry():
    from wrf import origin, variants

    table = origin.bundled_table()
    assert [v["name"] for f in variants.families() for v in f["variants"] if table.find(v["name"]) is None] == []
    assert origin.lookup("M&P Shield Plus").country == "US" and origin.lookup("Tavor SAR").country == "IL"
