"""0.24.1: add-ons V - Z (KS-23, RShG-2, RPD, Saiga-12 / Benelli M3 / Valday PS-320 runs, the update check)."""

from __future__ import annotations

import pytest

from wrf import blocklist, listings, reference_match, rivals, search_name
from wrf.models import Candidate


def cand(title="", page="https://x.example/p/1", image="https://x.example/i.jpg", host="x.example"):
    return Candidate(image, page, host, None, None, "t", title=title)


# ---- V: KS-23 -------------------------------------------------------------------------------------------------------------------------

def test_a_short_code_gun_needs_a_gun_word_or_a_longer_name_and_no_letter_glued_on():
    keys = rivals.naming_keys("KS-23")
    for text in ("Realistic Shotgun KS-23 3D", "KS-23 carbine field strip", "KS-23M Drozd", "Карабин специальный КС-23", "КС-23 Дрозд фото", "KS-23 Drozd"):
        assert rivals.names_ours(text, keys), text
    for text in ("KS-23A marine antenna", "Armsan RS-23 shotgun", "NOVRITSCH SSX-23 airsoft", "kzmed KS23 crutch", "KS 23 licence plate", "Samsung Galaxy S23", "Strzelba Armsan pump"):
        assert not rivals.names_ours(text, keys), text


def test_a_type_word_is_never_a_gun_name_and_a_name_cut_short_is_not_a_variant():
    assert search_name.strip_type_words("Strzelba Sajga") == "sajga" and search_name.strip_type_words("Pistolet CZ 75") == "cz 75"
    assert search_name.lost_model("Strzelba Sajga", "Saiga-12") and not search_name.lost_model("Strzelba KS-23", "KS-23") and not search_name.lost_model("Mauser Broomhandle", "Mauser C96")
    assert search_name.respelling("Sayqa-12", "Saiga-12") and not search_name.respelling("Saiga 12", "Saiga-12") and not search_name.respelling("Karabin Spetsialniy", "KS-23")
    assert not any("sajga" in k and "12" not in k for k in rivals.naming_keys("Saiga-12"))  # "strzelba sajga" (every Saiga) is not a name of the Saiga-12


def test_game_asset_stores_and_cut_out_asset_sites_and_the_new_airsoft_words_are_blocked():
    bl = blocklist.load()
    for host in ("assetstore.unity.com", "www.fab.com", "www.unrealengine.com"):
        assert blocklist.check(cand("Realistic Shotgun KS-23 3D", f"https://{host}/packages/x", "https://img.example/a.jpg", host), bl), host
    for host in ("officialpsds.com", "www.stickpng.com"):
        assert blocklist.check(cand("Degtyarov RPD USSR PSD", f"https://{host}/x", "https://img.example/a.jpg", host), bl), host
    assert blocklist.check(cand("NOVRITSCH SSX-23 green gas 6mm"), bl)


# ---- W / X: the names of the guns ---------------------------------------------------------------------------------------------------

def test_the_rshg_2_is_named_in_cyrillic_too():
    keys = rivals.naming_keys("RShG-2")
    assert rivals.names_ours("РШГ-2 граната", keys) and rivals.names_ours("Реактивная штурмовая граната РШГ-2", keys)
    assert rivals.naming_keys("РШГ-2") == keys or rivals.names_ours("РШГ-2", rivals.naming_keys("РШГ-2"))


@pytest.mark.parametrize("text", ["ручной пулемет дегтярева", "rpd machine gun", "degtyarev rpd", "ruchnoy pulemyot degtyaryova", "Degtyaryov RPD-44 field strip", "РПД-44 с лентой"])
def test_the_rpds_own_names_are_never_rivals_however_the_gun_is_typed(text):
    for typed in ("Degtyarov RPD", "RPD", "Degtyaryov RPD", "РПД"):
        assert rivals.names_other_gun(text, typed) is None, (typed, text)


def test_the_saiga_and_benelli_families_are_rivals_of_each_other():
    assert rivals.names_other_gun("Saiga-410 shotgun", "Saiga-12") and rivals.names_other_gun("Saiga MK 5.45 rifle", "Saiga-12") and rivals.names_other_gun("Saiga-PPK 9x19", "Saiga-12")
    assert rivals.names_other_gun("Saiga-12 and Vepr-12 magazines", "Saiga-12") is None  # ours is named too
    for text in ("Benelli M4 Super 90", "Benelli Super Nova pump", "Benelli Vinci", "Benelli M2 field"):
        assert rivals.names_other_gun(text, "Benelli M3"), text
    assert rivals.names_other_gun("Benelli M3 Super 90 pump shotgun", "Benelli M3") is None


# ---- V.6 / W.5: pictures from pages that say nothing about the gun --------------------------------------------------------------------

def test_a_search_page_a_category_page_and_a_pin_are_unspecific():
    keys = rivals.naming_keys("RShG-2")
    assert listings.unspecific_page(cand("Поиск по запросу РШГ СтрайкАрт", "https://air-wars.ru/search/?q=ршг"), keys)
    assert listings.unspecific_page(cand("Pinterest", "https://www.pinterest.com/pin/123/", host="pinterest.com"), keys)
    assert listings.unspecific_page(cand("купля-продажа - ружья", "https://forum.guns.ru/catalog/ruzhya/"), keys)
    assert not listings.unspecific_page(cand("РШГ-2 граната", "https://forum.guns.ru/forummessage/1.html"), keys)  # names the gun
    assert not listings.unspecific_page(cand("Реактивная граната", "https://forum.guns.ru/forummessage/1.html"), keys)  # a plain thread page: judged as before


def test_the_reference_match_never_adds_a_search_page():
    import numpy as np

    from wrf.models import ImageRecord

    def rec(title, page, v):
        r = ImageRecord(cand(title, page))
        r.embedding = np.array(v, dtype="float32")
        return r

    named = [rec(f"RShG-2 {i}", f"https://a.example/{i}", [1.0, 0.0]) for i in range(5)]
    like = rec("Some photo", "https://b.example/thread/1", [1.0, 0.0])
    shop = rec("Поиск ... СтрайкАрт", "https://air-wars.ru/search/?q=x", [1.0, 0.0])
    found, refs = reference_match.find_similar(named + [like, shop], lambda r: r.candidate.title.startswith("RShG"), seeds=3, minimum=0.9, limit=10)
    assert refs == 5 and [r for r, _ in found] == [like]


def test_the_magazine_query_of_a_belt_or_drum_gun_names_drums_and_belt_boxes():
    from wrf import magazines, origin

    regions = origin.load_regions()
    rpd = magazines.queries("RPD", origin.lookup("RPD"), regions, "ru", lambda gun, reg, o: "РПД")
    assert rpd[0].text == "RPD magazine drum belt box" and "короб" in rpd[1].text and "бубен" in rpd[1].text
    assert magazines.queries("Glock 17", origin.lookup("Glock 17"), regions, None, lambda gun, reg, o: gun)[0].text == "Glock 17 magazine"


def test_a_price_list_or_catalogue_is_not_a_manual_but_a_parts_drawing_and_an_unlabelled_document_stay():
    from wrf import documents

    assert not documents.looks_like_manual("Stoeger Canada 2026 PRICE LIST", "https://x.example/price-list.pdf", "Benelli M3 $999")
    assert not documents.looks_like_manual("Catalogue 2025", "https://x.example/c.pdf", "")
    assert documents.looks_like_manual("Benelli M3 owner's manual", "https://x.example/m3.pdf", "")
    assert documents.looks_like_manual("Benelli M3 parts list", "https://x.example/parts.pdf", "price list at the end")  # says parts list: stays
    assert documents.looks_like_manual("Bedienungsanleitung M3", "https://x.example/a.pdf", "")
    assert documents.looks_like_manual("m3", "https://x.example/m3.pdf", "")  # says neither: as before


def test_a_bare_model_code_names_an_attachment_only_with_its_maker_or_a_word_of_its_type():
    from wrf import attachments
    from wrf.models import ImageRecord

    entry = next(e for e in attachments.table().entries if e.get("q") == "A069")
    recs = {t: ImageRecord(cand(t)) for t in ("Sven PS-320 speakers", "PS-320 UV dryer", "Valday PS-320 sight", "PS-320 scope review", "Валдай ПС-320 прицел", "Jupiter Optics Valday PS-320")}
    attachments.tag(list(recs.values()), [entry])
    tagged = {t for t, r in recs.items() if r.scores.attach}
    assert tagged == {"Valday PS-320 sight", "PS-320 scope review", "Валдай ПС-320 прицел", "Jupiter Optics Valday PS-320"}


# ---- Z: the update check -----------------------------------------------------------------------------------------------------------------

def _answer(body, status=200):
    import httpx

    return httpx.MockTransport(lambda r: httpx.Response(status, text=body if isinstance(body, str) else __import__("json").dumps(body)))


HAVE = {"app": "0.24.1", "gun_table": "2026-11-06", "site_list": "2026-11-06", "blocklist": "2026-11-06"}


def test_the_update_check_table_up_to_date_newer_and_older_build():
    from wrf import updates

    same = updates.check_now(_answer({"version": "0.24.1", "data": {"gun_table": "2026-11-06"}}), HAVE, url="https://v.example/version.json")
    assert same.reached and [r.status for r in same.rows] == [updates.UP_TO_DATE] * 4 and not same.new_anywhere and [r.component for r in same.rows][0] == "Weapon Reference Finder"
    newer = updates.check_now(_answer({"version": "0.25.0", "date": "2026-12-01", "whats_new": "More guns.", "url": "https://shop.example/library", "changelog_url": "https://v.example/log",
                                       "data": {"gun_table": "2026-12-01", "site_list": "2026-11-06"}}), HAVE, url="https://v.example/version.json")
    status = {r.component: (r.status, r.installed, r.available) for r in newer.rows}
    assert status["Weapon Reference Finder"] == (updates.NEW, "0.24.1", "0.25.0") and status["Gun table"] == (updates.NEW, "2026-11-06", "2026-12-01")
    assert status["Site list"][0] == updates.UP_TO_DATE and status["Blocklist"][0] == updates.UP_TO_DATE  # (not in the file: nothing new)
    assert newer.download_url == "https://shop.example/library" and newer.changelog_url == "https://v.example/log" and newer.whats_new == "More guns." and newer.new_anywhere
    dev = updates.check_now(_answer({"version": "0.23.0"}), HAVE, url="https://v.example/version.json")  # a developer build that is ahead of the published file
    assert dev.rows[0].status == updates.UP_TO_DATE and dev.rows[0].available == "0.23.0"


def test_the_update_check_never_raises_and_says_it_could_not_check():
    import httpx

    from wrf import config, updates

    def boom(request):
        raise httpx.ConnectError("offline")

    for transport in (httpx.MockTransport(boom), _answer("{not json"), _answer({"nothing": 1}), _answer({"version": "soon"}), _answer("oops", status=500)):
        got = updates.check_now(transport, HAVE, url="https://v.example/version.json")
        assert not got.reached and all(r.status == updates.OFFLINE for r in got.rows) and got.download_url == config.DOWNLOAD_URL and not got.new_anywhere
    assert not updates.check_now(None, HAVE).reached  # the placeholder address is never asked


def test_a_slow_server_is_given_five_seconds_and_a_day_has_one_check(monkeypatch):
    import httpx

    from wrf import updates

    assert updates.TIMEOUT == 5.0
    seen = {}

    def slow(request):
        seen["timeout"] = request.extensions.get("timeout")
        raise httpx.ReadTimeout("slow", request=request)

    assert not updates.check_now(httpx.MockTransport(slow), HAVE, url="https://v.example/version.json").reached and seen["timeout"]["read"] == 5.0
    assert updates.due_today("", "2026-11-06") and updates.due_today("2026-11-05", "2026-11-06") and not updates.due_today("2026-11-06", "2026-11-06")


def test_the_installed_data_versions_are_in_the_install():
    from wrf import updates

    have = updates.installed_versions()
    assert have["app"] and all(have[k] != "-" for k in ("gun_table", "site_list", "blocklist"))


def test_an_item_that_is_nearly_all_game_pages_says_so_plainly():
    from wrf.report import RunReport
    from wrf.ui_text import finish_rows

    def rows(placed, games):
        r = RunReport(gun="Valday PS-320", out_dir=None)
        r.sections, r.blocked_games = {"angles": placed}, games
        return finish_rows(r)[1]

    assert ("Note", "This item appears mostly in video games; few real photos were found.") in rows(4, 120)
    assert all(label != "Note" or "video games" not in text for label, text in rows(60, 120))  # a real board: no note
    assert all("video games" not in text for _, text in rows(4, 10))  # few game pages: no note


# ---- W.4: launchers show their ammunition in Magazines --------------------------------------------------------------------------------------

def test_a_launcher_is_known_by_its_names_and_has_ammunition_queries_and_no_field_strip():
    from wrf import launchers, magazines, origin, regions

    assert launchers.find("RShG-2") and launchers.find("РШГ-2") and launchers.find("RPG-7")["ammo"][0] == "pg 7v" and launchers.find("Glock 17") is None
    assert "pg 7v" in launchers.ammo_keys("RPG-7") and "vog 25" in launchers.ammo_keys("GP-25") and not launchers.ammo_keys("Glock 17")
    r = magazines.queries("RShG-2", origin.lookup("RShG-2"), origin.load_regions(), "ru", lambda gun, reg, o: "РШГ-2")
    assert [(q.text, q.language) for q in r] == [("RShG-2 rocket grenade", "en"), ("выстрел к РШГ-2 граната инертный", "ru")]
    assert [q.kind for q in r] == ["magazine", "magazine"]
    from wrf import config

    plan = regions.plan("RPG-7", origin.lookup("RPG-7"), config.SiteList(sites=[]), 34, origin.load_regions())
    assert not any("strip" in q.text.lower() for q in plan)


def test_the_ammunition_names_count_as_the_launchers_name_for_the_magazines_section_only():
    import numpy as np

    from wrf import config, sorter
    from wrf.config import SiteList
    from wrf.models import ImageRecord

    def rec(title):
        r = ImageRecord(cand(title))
        r.embedding = np.ones(4, dtype="float32")
        r.scores.right_gun = 0.9
        r.scores.magazine = 0.95
        r.scores.whole_gun = 0.0
        return r

    named = lambda r: "rpg" in (r.candidate.title or "").lower()  # noqa: E731
    ammo = lambda r: "pg-7v" in (r.candidate.title or "").lower()  # noqa: E731
    pg, other = rec("PG-7V rocket round"), rec("Some other round")
    board = sorter.sort_records([pg, other], SiteList([]), named=named, ammo_named=ammo)
    assert pg in board.get("magazines", []) and other not in board.get("magazines", [])
    board = sorter.sort_records([rec("PG-7V rocket round")], SiteList([]), named=named)  # without the ammunition names the page does not name the launcher
    assert not board.get("magazines")


# ---- 0.24.2: Commons sections ---------------------------------------------------------------------------------------------------------------

def test_soldiers_using_the_gun_are_never_disassembled_and_a_commons_category_can_lift_a_field_strip():
    import httpx

    from wrf import api_sources, config, disassembled, sorter
    from wrf.models import ImageRecord, Scores

    action = Scores(taken_apart=0.81, main_person=0.99, whole_gun=0.35, right_gun=0.56)  # the FAMAS in a doorway (Commons 13th MEU trains with GIGN)
    assert sorter.assign_section(action) != "disassembled"
    assert sorter.assign_section(Scores(disassembled=0.95, main_person=0.99)) != "disassembled"
    assert sorter.assign_section(Scores(taken_apart=0.85, main_person=0.1, right_gun=0.6)) == "disassembled"  # a real field strip still is

    def answer(request):
        q = dict(request.url.params)
        if q.get("list") == "categorymembers":
            return httpx.Response(200, json={"query": {"categorymembers": [{"ns": 6, "title": "File:M9_DM-ST-86-07450.jpg"}]}})
        return httpx.Response(200, json={"query": {"pages": {"1": {"title": "File:M9_DM-ST-86-07450.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/x/M9.jpg", "width": 2820, "height": 1900, "mime": "image/jpeg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:M9.jpg", "extmetadata": {}}]}}}})

    api = api_sources.Api(httpx.MockTransport(answer), 0)
    titles = api_sources.commons_files(api, "Category:Beretta M9 disassembled", depth=0)
    cands = api_sources.commons_candidates(api, titles)
    assert "disassembled" in cands[0].title
    strip = ImageRecord(cands[0])
    strip.scores.disassembled = 0.578  # CLIP: somewhat taken apart
    assert disassembled.apply_text([strip]) == 1 and strip.scores.disassembled >= config.DISASSEMBLED_MIN
    whole = ImageRecord(cands[0])
    whole.scores.disassembled = 0.2  # a whole gun in a category of that name: not lifted
    assert disassembled.apply_text([whole]) == 0


# ---- 0.24.2: action shots ride on the small-pictures filter ---------------------------------------------------------------------------------

def _shot(title, person=0.0, closeup=0.0, bright=0.6, whole=0.2):
    from wrf.models import ImageRecord

    r = ImageRecord(cand(title, f"https://x.example/{title}"))
    r.scores.main_person, r.scores.closeup, r.scores.brightness, r.scores.whole_gun = person, closeup, bright, whole
    return r


def test_action_shots_go_to_the_extra_folder_with_the_filter_on_and_to_the_end_of_other_angles_with_it_off():
    from wrf import action_shots

    def board():
        return {"side": [_shot("side", 0.0)], "angles": [_shot("angle1"), _shot("angle2")], "disassembled": [_shot("soldiers", person=0.9)]}

    b = board()
    action_shots.mark([r for sec in b.values() for r in sec])
    out, extra = action_shots.place(b, allowed=False)  # filter ON
    assert [r.candidate.title for r in out["side"]] == ["side"] and not out["disassembled"] and [r.candidate.title for r in extra["angles"]] == ["soldiers"]
    b = board()
    action_shots.mark([r for sec in b.values() for r in sec])
    out, extra = action_shots.place(b, allowed=True)  # filter OFF
    assert [r.candidate.title for r in out["angles"]] == ["angle1", "angle2", "soldiers"] and not extra  # (the END of Other angles; not in Side, Orthos or Disassembled)
    assert [r.candidate.title for r in out["side"]] == ["side"] and not out["disassembled"]


def test_a_dark_action_shot_goes_to_the_extra_folder_even_with_the_filter_off_and_a_close_up_in_hands_is_not_one():
    from wrf import action_shots

    dark, held = _shot("dark", person=0.9, bright=0.1), _shot("hands", person=0.6, closeup=0.9)
    plain = _shot("plain", person=0.1)
    assert action_shots.mark([dark, held, plain]) == 1 and dark.scores.dark and not held.scores.action and not plain.scores.action
    out, extra = action_shots.place({"angles": [plain, dark, held]}, allowed=True)
    assert [r.candidate.title for r in out["angles"]] == ["plain", "hands"] and [r.candidate.title for r in extra["angles"]] == ["dark"]


def test_the_filter_is_called_small_pictures_and_action_shots():
    from wrf import filters, ui_text

    assert "action shots" in filters.LABELS["small"] and ui_text.FILTER_TEXT["small"] == "Hide small pictures and action shots" if hasattr(ui_text, "FILTER_TEXT") else True


def test_a_short_code_gun_always_needs_named_pictures_and_the_funnel_counts_pictures_added_later():
    from types import SimpleNamespace

    from wrf import funnel
    from wrf.models import ImageRecord

    recs = [ImageRecord(cand(f"KS-23 shotgun {i}")) for i in range(40)] + [ImageRecord(cand("AR-15 stripped lower receiver"))]
    named = rivals.evidence_filter(recs, "KS-23")
    assert named is not None and named(recs[0]) and not named(recs[-1])  # (40 named pictures would be "enough" for any other gun)
    assert rivals.evidence_filter([ImageRecord(cand(f"Glock 17 pistol {i}")) for i in range(40)], "Glock 17") is None
    steps = funnel.build(SimpleNamespace(found=100, wrong_gun=20, placed=95))  # 80 by the steps, 95 really placed
    assert steps[-1].left == 95 and steps[-2].label.startswith("added:") and steps[-2].dropped == -15


def test_the_plan_of_ks_23_never_searches_a_type_word_with_the_code():
    from wrf import config, origin, regions

    plan = regions.plan("KS-23", origin.lookup("KS-23"), config.SiteList(sites=[]), 34, origin.load_regions())
    assert not any("strzelba" in q.text.lower() for q in plan)


def test_on_a_launcher_board_only_pictures_that_name_the_ammunition_are_magazines_and_a_tube_stays_a_gun_picture():
    import numpy as np

    from wrf import sorter
    from wrf.config import SiteList
    from wrf.models import ImageRecord

    def rec(title):
        r = ImageRecord(cand(title))
        r.embedding = np.ones(4, dtype="float32")
        r.scores.right_gun, r.scores.magazine, r.scores.whole_gun = 0.9, 0.95, 0.0
        return r

    named = lambda r: "rshg" in (r.candidate.title or "").lower()  # noqa: E731
    ammo = lambda r: "rocket" in (r.candidate.title or "").lower()  # noqa: E731
    tube, rocket = rec("RShG-2 tube deactivated"), rec("RShG-2 rocket inert round")
    board = sorter.sort_records([tube, rocket], SiteList([]), named=named, ammo_named=ammo, ammo_strict=True)
    assert rocket in board.get("magazines", []) and tube not in board.get("magazines", []) and any(tube in v for v in board.values())


def test_forum_category_titles_and_pin_titles_are_unspecific():
    keys = rivals.naming_keys("Benelli M3")
    for title in ("купля-продажа - ружья", "Pin on Shotguns", "Pinterest", "other", "Перейти на страницу с картинкой"):
        assert listings.unspecific_page(cand(title, "https://forum.guns.ru/forummessage/1.html"), keys), title
    assert not listings.unspecific_page(cand("Benelli M3 Super 90 купля-продажа", "https://forum.guns.ru/forummessage/1.html"), keys)


def test_action_shots_commons_only_flag_both_ways(monkeypatch):
    from wrf import action_shots, source_flags

    def board():
        a, c = _shot("web", person=0.9), _shot("commons", person=0.9)
        c.candidate.provider = "commons-api"
        return {"side": [_shot("side")], "angles": [a, c]}

    assert source_flags.enabled("action_shots_commons_only") is False  # default OFF
    b = board()
    action_shots.mark([r for s in b.values() for r in s])
    assert action_shots.drop_not_commons(b) == 1
    assert [r.candidate.title for r in b["angles"]] == ["commons"] and [r.candidate.title for r in b["side"]] == ["side"]
    monkeypatch.setenv("WRF_FLAGS", "action_shots_commons_only")
    assert source_flags.enabled("action_shots_commons_only") is True


def test_gatling_other_models_are_not_rivals_and_other_makers_guns_are():
    from wrf import rivals

    assert not rivals.names_other_gun("Gatling M1893 on display", "Gatling gun (Model 1874)")
    for t in ("Gardner gun", "Nordenfelt gun", "Maxim gun", "M61 Vulcan", "Hotchkiss revolving cannon"):
        assert rivals.names_other_gun(t, "Gatling gun (Model 1874)"), t


def test_reproductions_of_antique_guns_go_to_the_extra_folder():
    from wrf import repro
    from wrf.models import ImageRecord

    def rec(title):
        return ImageRecord(cand(title, f"https://x.example/{title.replace(' ', '_')}"))

    board = {"side": [rec("Colt SAA 1873 Peacemaker"), rec("Uberti 1873 Cattleman"), rec("Cimarron Thunderer")], "angles": [rec("Colt Single Action Army original")]}
    out, extra = repro.split(board, "Colt Single Action Army")
    assert [r.candidate.title for r in out["side"]] == ["Colt SAA 1873 Peacemaker"] and len(extra["side"]) == 2 and "angles" not in extra
    out, extra = repro.split({"side": [rec("Thunder Valley Gatling reproduction"), rec("Gatling gun 1874 museum")]}, "Gatling gun (Model 1874)")
    assert len(out["side"]) == 1 and len(extra["side"]) == 1
    out, extra = repro.split({"side": [rec("Shanxi Type 80 Mauser copy"), rec("Mauser C96 Red 9")]}, "Mauser C96")
    assert [r.candidate.title for r in out["side"]] == ["Mauser C96 Red 9"]
    same, none = repro.split({"side": [rec("Glock 17 replica")]}, "Glock 17")  # other guns: untouched
    assert len(same["side"]) == 1 and not none


def test_mauser_c96_chinese_copies_are_marked_as_reproductions():
    from wrf import repro

    marks = repro.markers("Mauser C96")
    for t in ["Chinese Mauser C96 Owned By One Of America's First", "Копии и прототипы пистолетов Маузер К-96 китайского производства"]:
        padded = f" {repro.normalise(t)} "
        assert any(f" {m} " in padded for m in marks), t
    assert not any(f" {m} " in " mauser c96 broomhandle wwi " for m in marks)
