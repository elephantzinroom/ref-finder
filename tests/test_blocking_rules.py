"""Tests of what is blocked or filtered: banned words, listing pages, games, the picture filters.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from wrf import (ar_style, attachments, blocklist, checks, config, documents, filters, gather, games, gun_type, magazines, origin, patents, plan_view, precheck, pur,
                 relevance, rivals, search_name, sorter, subject_clip)
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import asyncio
import re
import httpx
from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
from wrf.models import Candidate
from wrf.providers import builtin
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import blocklist, funnel, gather, rivals, site_misses
from wrf.regions import Query
from wrf import blocklist, listings, reference_match, rivals, search_name
from wrf import blocklist, config, gather, rank_bonus, sorter, title_card

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def rec_b13(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_a_helicopter_or_a_camera_is_never_exempt_from_the_gate_even_with_the_attachments_name_in_its_text():
    heli = rec_b13("Vortex UH-1 helicopter", never_max=0.99, attach="optic", unrelated=0.0)
    scope = rec_b13("Vortex UH-1 sight", never_max=0.1, attach="optic")
    sword = rec_b13("Vortex UH-1 sword", unrelated_max=0.99, attach="optic")
    keep, gone = relevance.split([heli, scope, sword])
    assert gone == [heli] and keep == [scope, sword]  # (the old exemption of tagged pictures stays for the loose gate)


def test_clip_art_png_sites_are_blocked_like_stock_photos():
    for domain in ("seekpng.com", "pngwing.com", "pngtree.com", "kindpng.com", "pngitem.com", "cleanpng.com", "pngegg.com", "freepng.com", "pngfind.com"):
        c = Candidate(f"https://{domain}/a.png", f"https://www.{domain}/p", domain, None, None, "t", title="AK-47")
        assert blocklist.check(c) == blocklist.STOCK, domain


def test_the_new_text_rules():
    def c(title):
        return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title)

    blocked = ["РПГ-7 - макет из бумаги и дерева", "Макет АК-74", "King Arms M4", "Cyma AK", "Classic Army M15", "Tokyo Marui Glock", "Jing Gong MP5", "6mm BB pistol", "Miniature model Mosin",
               "Souvenir AK-47", "Резиновый автомат", "Papercraft AK", "Cardboard rifle", "Модель своими руками", "3D print Glock", "страйкбол АК", "Girls with guns bikini", "Sexy pin-up with rifle",
               "NSFW AK", "Midjourney AK-47", "AI generated rifle", "Killing Floor 2 AK", "World of Guns Mosin", "Rising Storm Garand", "GTA V pistol", "Warface M4", "Enlisted game MP40",
               "Walther P99 CO2 Umarex", "E&L T-191", "電 動 ガ ン"]
    for t in blocked:
        assert blocklist.check(c(t)) is not None, t
    ok = ["Макет АК-74 ММГ", "ММГ АК-74 деактивированный", "Accuracy International AXMC rifle", "Accuracy International AWM", "Accuracy International AT308", "Umarex Walther P99", "Mosin rifle enlisted men 1942"]
    for t in ok:
        assert blocklist.check(c(t)) is None, t
    for d in ("gta5-mods.com", "enlisted.net", "liquipedia.net", "pixai.art", "shedevrum.ai", "civitai.com", "midjourney.com", "nightcafe.studio", "lexica.art", "openart.ai", "tensor.art", "seaart.ai"):
        assert blocklist.check(Candidate(f"https://{d}/a.jpg", f"https://{d}/p", d, None, None, "t", title="x")) == blocklist.GAME_DOMAIN, d


def test_render_limits_by_source():
    thumb = rec_b13("AK-74 review", image="https://i.ytimg.com/vi/x/maxresdefault.jpg", domain="youtube.com", game=0.6)
    plain = rec_b13("AK-74", game=0.6)
    gamey = rec_b13("AK-74 in game", game=0.6)
    trusted = rec_b13("Rifle", image="https://cdn.rockislandauction.com/a.jpg", page="https://www.rockislandauction.com/lot/1", domain="rockislandauction.com", game=0.99)
    assert games.is_game(thumb) and not games.is_game(plain) and games.is_game(gamey) and not games.is_game(trusted)
    assert games.limit_for(plain) == config.GAME_MAX and games.limit_for(thumb) == config.GAME_THUMB_MAX


def test_people_suggestive_and_illustration_pictures_are_dropped_but_technical_drawings_are_not():
    person = rec_b13("portrait", person=0.95)
    gun_in_hand = rec_b13("soldier with rifle", person=0.2)
    glamour = rec_b13("model", suggestive=0.9, person=0.1)
    anime = rec_b13("anime girl", illustration=0.95)
    drawing = rec_b13("exploded view", illustration=0.95, drawing=0.9)
    kept, gone = subject_clip.split([person, gun_in_hand, glamour, anime, drawing])
    assert kept == [gun_in_hand, drawing] and set(gone) == {"person", "suggestive", "illustration"}
    assert gone["suggestive"] == [glamour] and gone["person"] == [person]


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


def test_the_graphic_wording_is_the_short_one():
    assert ui_text.FILTER_HELP["graphic"] == "Hides images that may contain graphic material."
    assert notices.GRAPHIC_NOTE == "⚠ Results may include graphic content." and "discretion" not in filters.off_line(["graphic"])


# ---- moved, unchanged, from the former tests/test_batch16.py ------------------------------------------------------------


def cand_b16(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def test_a_category_page_that_names_no_gun_is_dropped_and_a_product_page_is_not():
    cs = [cand_b16("ММГ оружие Детское", "https://pifpafgun.ru/catalog/mmg-oruzhie/"),
          cand_b16("ППШ-41 ММГ", "https://pifpafgun.ru/catalog/mmg-oruzhie/ppsh-41/"),
          cand_b16("Модель", "https://s.example/catalog/item/12/", "https://x.example/ppsh-41-front.jpg"),
          cand_b16("PPSh-41 on a stand", "https://s.example/shop"),
          cand_b16("Weapons", "https://s.example/category/pistols/")]
    kept, n = listings.drop_listing_pages(cs, "ppsh-41")
    assert n == 2 and [c.page_url for c in kept] == ["https://pifpafgun.ru/catalog/mmg-oruzhie/ppsh-41/", "https://s.example/catalog/item/12/", "https://s.example/shop"]
    assert listings.drop_listing_pages(cs, "gun") == (cs, 0)


def test_a_model_or_toy_word_in_a_marketplace_title_is_a_toy():
    def ozon(t):
        return cand_b16(t, "https://www.ozon.kz/product/x-1/", "https://cdn1.ozone.ru/a.jpg", "ozon.kz")

    assert blocklist.check(ozon("Модель автомата ППШ 41")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(ozon("ППШ в пакете")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(ozon("Охолощенный ППШ-41 СХП")) is None
    assert blocklist.check(cand_b16("Модель ППШ 41 музей", "https://museum.example/ppsh", domain="museum.example")) is None  # only the big shops


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


ROOT = Path(__file__).resolve().parents[1]


def cand_h0206(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def rec_h0206(title="", fake=0.0, game=0.0, **kw):
    r = ImageRecord(cand_h0206(title, **kw), width=1600, height=1000)
    r.scores.fake, r.scores.game = fake, game
    return r


def test_no_video_frames_feature_is_left_in_the_repository():
    words = ("video" + ".frame", "scene" + "detect", "ff" + "mpeg", "yt" + ".dlp")
    out = subprocess.run(["git", "grep", "-n", "-i", "-E", "|".join(words), "--", ".", ":!docs/archive/DECISIONS.md", ":!docs/WRF_Handoff_Plan.xlsx", ":!tests/test_blocking_rules.py"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == "", out[:500]
    for name in ("video", "video_step", "video_archive", "video_sampling", "video_youtube"):
        assert not (ROOT / "src" / "wrf" / f"{name}.py").exists()
    from wrf import filters, settings

    assert "video" not in filters.FILTERS and not hasattr(settings.Settings(), "video_files")
    assert settings.Settings(allow=["video", "blurry"]).clamp().allow == ["blurry"]  # an old settings file cannot bring the option back


def test_the_trusted_sites_are_one_data_file_and_cover_the_named_kinds():
    assert (ROOT / "src" / "wrf" / "data" / "trusted_sites.toml").is_file() and not hasattr(config, "TRUSTED_PHOTO_DOMAINS")
    for host in ("sigsauer.com", "api.rockislandauction.com", "icollector.com", "ar15.com", "sturmgewehr.com", "forum.guns.ru", "ww1.ru", "ww2.ru", "kalashnikov.ru", "athlonoutdoors.com",
                 "thearmorylife.com", "smallarmsreview.com", "zib-militaria.de", "ima-usa.com", "chasemilitaria.com", "militarnyi.com", "tacretailer.com", "zonwar.ru"):
        assert trusted.host_trusted(host), host
    assert not trusted.host_trusted("airsoftmegastore.com") and not trusted.host_trusted("youtube.com")


def test_the_render_check_follows_the_same_rule_except_for_youtube_thumbnails_and_game_pages():
    photo = rec_h0206("Colt Commercial M16", game=0.93)
    sure = rec_h0206("M16", game=0.98)
    thumb = rec_h0206("M16 review", game=0.6, domain="youtube.com", page="https://youtube.com/watch?v=1", image="https://i.ytimg.com/vi/1/hq.jpg")
    gamepage = rec_h0206("M16 skin in game", game=0.6)
    code_file = rec_h0206("File:BO6 PPSh-41.jpg - Internet Movie Firearms Database", game=0.6, domain="imfdb.org", page="https://www.imfdb.org/wiki/File:BO6_PPSh-41.jpg", image="https://www.imfdb.org/images/x.jpg")
    trusted_photo = rec_h0206("M16A1", game=0.95, domain="zib-militaria.de", page="https://zib-militaria.de/p", image="https://zib-militaria.de/a.jpg")
    keep, dropped = games.split_games([photo, sure, thumb, gamepage, code_file, trusted_photo])
    assert keep == [photo, trusted_photo] and dropped == [sure, thumb, gamepage, code_file] and photo.scores.look_soft == 0.93


def test_a_picture_whose_page_names_the_gun_is_not_unrelated_by_looks_alone():
    keys = rivals.naming_keys("SIG Sauer SIG516")
    review = rec_h0206("Reviewed: Sig Sauer SIG516 G3 | Tactical Retailer")
    review.scores.unrelated, review.scores.unrelated_max = 0.9, 1.0
    stranger = rec_h0206("Juq 500 - Telegraph")
    stranger.scores.unrelated, stranger.scores.unrelated_max = 0.9, 1.0
    kept, gone = relevance.split([review, stranger], keys)
    assert kept == [review] and gone == [stranger]
    heli = rec_h0206("SIG516 helicopter")
    heli.scores.never_max = 0.99
    assert relevance.split([heli], keys)[1] == [heli]  # a helicopter is never the gun


def test_a_holographic_sight_is_not_a_camera_on_the_board_of_an_optic():
    assert relevance.CAMERA_CASE == ("a camera or a camera lens on its own", "a hard case or a suitcase") and "optic" in relevance.OPTICAL and "suppressor" not in relevance.OPTICAL


@pytest.mark.parametrize("title,domain", [
    ("Автомат ППШ орбиз гелебой", "x.example"), ("Gel blaster PPSh", "x.example"), ("Spielzeugwaffe PPSh-41", "x.example"), ("Schuss-Spielzeugwaffen", "x.example"),
    ("Anscheinswaffe PPSh", "x.example"), ("Softair PPSh", "x.example"), ("PPSh AEG review", "x.example"), ("PPSh GBB", "x.example"), ("Cybergun PPSh", "x.example"),
    ("VFC PPSh", "x.example"), ("PPSh Airsoftology", "x.example"), ("PPSh S&T airsoft", "x.example"), ("PPSh WE Tech", "x.example"),
    ("Denix ППШ ММГ", "x.example"), ("Макет автомата ММГ артикул DE-130 Denix", "x.example"), ("ППШ артикул DE-1305 охолощенный", "x.example"), ("MGC PPSh", "x.example"),
    ("Model Gun Corporation PPSh", "x.example"), ("PPSh plug-fire", "x.example"), ("Модель автомата ППШ 41", "x.example"), ("ППШ миниатюра 1:4", "x.example"),
    ("PPSh", "ver-team.ru"), ("PPSh", "collectorairsoft.com"), ("PPSh", "customgbb.blogspot.com"), ("PPSh", "makety-oruzhiya.ru"), ("m16", "favpng.com"), ("m16", "pngaaa.com"),
    ("m16", "pngkey.com"), ("m16", "pngmart.com"), ("m16", "pngimg.com"), ("m16", "pngkit.com"), ("m16", "purepng.com"), ("PPSh", "3dmodels.org"), ("PPSh", "mgs5.ru"),
    ("File:BO6 PPSh-41.jpg - IMFDB", "imfdb.org"), ("PPS041 PATRON Гидравлический насос", "x.example"), ("Parkside Plasma Cutter PPS 40 B3", "x.example"),
])
def test_the_new_word_and_site_lists_block(title, domain):
    page = "https://www.imfdb.org/wiki/File:BO6_PPSh-41.jpg" if domain == "imfdb.org" else f"https://{domain}/p"
    assert blocklist.check(cand_h0206(title, domain=domain, page=page, image=f"https://{domain}/a.jpg")) is not None


def test_real_pictures_still_pass_the_lists():
    for title in ("PPSh-41 submachine gun museum photo", "Kolibri 2.7 mm miniature pistol", "S&T Motiv K2 rifle", "Colt AR-15 deactivated ММГ", "Mosin 1:7 twist barrel"):
        assert blocklist.check(cand_h0206(title)) is None, title


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def cand_h0211(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


@pytest.mark.parametrize("title,img", [("Сигнальный пистолет Kuzey 1911 gold", "https://x.example/a.jpg"), ("Schreckschuss Pistole 1911", "https://x.example/a.jpg"),
                                       ("Little Armory 1/12 Howa Type 89", "https://x.example/a.jpg"), ("Howa 89 1/12 kit", "https://x.example/a.jpg"),
                                       ("Howa", "https://x.example/howa_type_89_assault_rifle_by_fisherchanx86-d9abc12.png"), ("Howa", "https://www.deviantart.com/a.jpg")])
def test_signal_copies_figures_and_art_are_dropped(title, img):
    assert blocklist.check(cand_h0211(title, img=img))


def test_real_conversions_and_manual_figures_stay():
    assert blocklist.check(cand_h0211("Colt 1911 СХП охолощенный")) is None and blocklist.check(cand_h0211("Colt M1911 field strip Figure 2")) is None


def test_a_transliterated_orbeez_toy_is_dropped():
    assert blocklist.check(cand_h0211("x", page="https://ozon.kz/product/avtomat-ak74-s-orbizami-s-avtomaticheskim-rezhimom-1219140057/"))


def test_airsoft_inside_a_joined_domain_name_and_the_other_junk_of_the_panel_review_are_dropped():
    assert blocklist.check(cand_h0211("Amoeba M4", img="https://eshop-aresairsoft.com/a.jpg", page="https://eshop-aresairsoft.com/p"))
    assert blocklist.check(cand_h0211("slides", img="https://ppt-online.org/a.jpg", page="https://ppt-online.org/759244"))
    assert blocklist.check(cand_h0211("детский автомат"))


# ---- moved, unchanged, from the former tests/test_hotfix_r18c.py ------------------------------------------------------------


def cand_hr18c(title, page, image="https://cdn.example.net/a.jpg"):
    return Candidate(image_url=image, page_url=page, domain=image.split("/")[2], width=None, height=None, source="t", title=title)


def c(title):
    return cand_hr18c(title, "https://shop.example/item")


def test_spaced_out_japanese_titles_match_the_airsoft_words():
    assert blocklist.tidy("ガ ス ブ ロ-バ ッ ク") == "ガスブローバック" and blocklist.tidy("エ ア ガ ン") == "エアガン"
    assert blocklist.tidy("QBZ-191 CO2 rifle") == "QBZ-191 CO2 rifle"  # Latin text is not touched
    assert blocklist.check(c("QBZ-191 CO2 ガ ス ブ ロ-バ ッ ク … エ ア ガ ン")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(c("エ ア ガ ン QBZ-191")) == blocklist.AIRSOFT_TEXT


def test_the_e_and_l_airsoft_brand_is_blocked():
    assert blocklist.check(c("E&L T-191 電動ガン")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(c("E&L T-191")) == blocklist.AIRSOFT_TEXT


def test_umarex_alone_is_a_real_walther_but_with_an_air_word_it_is_airsoft():
    assert blocklist.check(c("Umarex Walther P99")) is None and blocklist.check(c("Walther P99 review")) is None
    for word in ("CO2", "BB", "4.5 mm", ".177", "airgun", "airsoft"):
        assert blocklist.check(c(f"Umarex Walther P99 {word}")) == blocklist.AIRSOFT_TEXT, word


# ---- moved, unchanged, from the former tests/test_addons_vz.py ------------------------------------------------------------


def cand_vz(title="", page="https://x.example/p/1", image="https://x.example/i.jpg", host="x.example"):
    return Candidate(image, page, host, None, None, "t", title=title)


def test_game_asset_stores_and_cut_out_asset_sites_and_the_new_airsoft_words_are_blocked():
    bl = blocklist.load()
    for host in ("assetstore.unity.com", "www.fab.com", "www.unrealengine.com"):
        assert blocklist.check(cand_vz("Realistic Shotgun KS-23 3D", f"https://{host}/packages/x", "https://img.example/a.jpg", host), bl), host
    for host in ("officialpsds.com", "www.stickpng.com"):
        assert blocklist.check(cand_vz("Degtyarov RPD USSR PSD", f"https://{host}/x", "https://img.example/a.jpg", host), bl), host
    assert blocklist.check(cand_vz("NOVRITSCH SSX-23 green gas 6mm"), bl)


def test_a_search_page_a_category_page_and_a_pin_are_unspecific():
    keys = rivals.naming_keys("RShG-2")
    assert listings.unspecific_page(cand_vz("Поиск по запросу РШГ СтрайкАрт", "https://air-wars.ru/search/?q=ршг"), keys)
    assert listings.unspecific_page(cand_vz("Pinterest", "https://www.pinterest.com/pin/123/", host="pinterest.com"), keys)
    assert listings.unspecific_page(cand_vz("купля-продажа - ружья", "https://forum.guns.ru/catalog/ruzhya/"), keys)
    assert not listings.unspecific_page(cand_vz("РШГ-2 граната", "https://forum.guns.ru/forummessage/1.html"), keys)  # names the gun
    assert not listings.unspecific_page(cand_vz("Реактивная граната", "https://forum.guns.ru/forummessage/1.html"), keys)  # a plain thread page: judged as before


def test_the_filter_is_called_small_pictures_and_action_shots():
    from wrf import filters, ui_text

    assert "action shots" in filters.LABELS["small"] and ui_text.FILTER_TEXT["small"] == "Hide small pictures and action shots" if hasattr(ui_text, "FILTER_TEXT") else True


def test_forum_category_titles_and_pin_titles_are_unspecific():
    keys = rivals.naming_keys("Benelli M3")
    for title in ("купля-продажа - ружья", "Pin on Shotguns", "Pinterest", "other", "Перейти на страницу с картинкой"):
        assert listings.unspecific_page(cand_vz(title, "https://forum.guns.ru/forummessage/1.html"), keys), title
    assert not listings.unspecific_page(cand_vz("Benelli M3 Super 90 купля-продажа", "https://forum.guns.ru/forummessage/1.html"), keys)


# ---- moved, unchanged, from the former tests/test_r7b.py ------------------------------------------------------------


def test_cold_war_the_pistol_is_not_the_game():
    def c(t):
        return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=t)

    assert blocklist.check(c("CZ 75 Cold War Commemorative Close-Up Look")) is None and blocklist.check(c("Cold War CZ-75 Pre B Overview")) is None
    assert blocklist.check(c("Call of Duty Cold War M16")) is not None and blocklist.check(c("Black Ops Cold War AK-47")) is not None
