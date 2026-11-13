"""Hotfix 0.20.6: the video feature is gone, how a picture looks never drops it alone (trusted sites), maker + model search names, rivals by file name, word and site lists,
EXPS3 gate / clones / siblings, the Ctrl+Shift+O tip, the PPSh-41 rules, no build date, one notices file."""

import subprocess
from pathlib import Path

import pytest

from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
from wrf.models import Candidate, ImageRecord

ROOT = Path(__file__).resolve().parents[1]


def cand(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def rec(title="", fake=0.0, game=0.0, **kw):
    r = ImageRecord(cand(title, **kw), width=1600, height=1000)
    r.scores.fake, r.scores.game = fake, game
    return r


# ---- A: the video feature is gone -------------------------------------------------------------------------------------------

def test_no_video_frames_feature_is_left_in_the_repository():
    words = ("video" + ".frame", "scene" + "detect", "ff" + "mpeg", "yt" + ".dlp")
    out = subprocess.run(["git", "grep", "-n", "-i", "-E", "|".join(words), "--", ".", ":!docs/archive/DECISIONS.md", ":!docs/WRF_Handoff_Plan.xlsx", ":!tests/test_hotfix_0206.py"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == "", out[:500]
    for name in ("video", "video_step", "video_archive", "video_sampling", "video_youtube"):
        assert not (ROOT / "src" / "wrf" / f"{name}.py").exists()
    from wrf import filters, settings

    assert "video" not in filters.FILTERS and not hasattr(settings.Settings(), "video_files")
    assert settings.Settings(allow=["video", "blurry"]).clamp().allow == ["blurry"]  # an old settings file cannot bring the option back


def test_the_command_line_has_no_video_options():
    from wrf.__main__ import build_parser

    helps = build_parser().format_help()
    assert "--video" not in helps and "video-file" not in helps


# ---- B: how a picture looks never drops it on its own ------------------------------------------------------------------------

def test_the_trusted_sites_are_one_data_file_and_cover_the_named_kinds():
    assert (ROOT / "src" / "wrf" / "data" / "trusted_sites.toml").is_file() and not hasattr(config, "TRUSTED_PHOTO_DOMAINS")
    for host in ("sigsauer.com", "api.rockislandauction.com", "icollector.com", "ar15.com", "sturmgewehr.com", "forum.guns.ru", "ww1.ru", "ww2.ru", "kalashnikov.ru", "athlonoutdoors.com",
                 "thearmorylife.com", "smallarmsreview.com", "zib-militaria.de", "ima-usa.com", "chasemilitaria.com", "militarnyi.com", "tacretailer.com", "zonwar.ru"):
        assert trusted.host_trusted(host), host
    assert not trusted.host_trusted("airsoftmegastore.com") and not trusted.host_trusted("youtube.com")


def test_a_trusted_site_skips_the_toy_look_check_and_others_need_a_sure_score_or_the_page_text():
    sig = rec("SIG516 Patrol", fake=0.9, domain="sigsauer.com", page="https://sigsauer.com/p", image="https://sigsauer.com/a.jpg")
    other = rec("SIG516 review", fake=0.9)
    sure = rec("SIG516", fake=0.98)
    toy = rec("SIG516 airsoft replica", fake=0.86)
    real, dropped = fakes.split_fakes([sig, other, sure, toy])
    assert real == [sig, other] and dropped == [sure, toy]
    assert sig.scores.look_soft == 0.0 and other.scores.look_soft == 0.9  # kept: the look is marked, the picture ranks lower
    assert rank_bonus.make(None, None, "SIG516")(other) == -config.LOOK_PENALTY and rank_bonus.make(None, None, "SIG516")(sig) == 0.0


def test_the_render_check_follows_the_same_rule_except_for_youtube_thumbnails_and_game_pages():
    photo = rec("Colt Commercial M16", game=0.93)
    sure = rec("M16", game=0.98)
    thumb = rec("M16 review", game=0.6, domain="youtube.com", page="https://youtube.com/watch?v=1", image="https://i.ytimg.com/vi/1/hq.jpg")
    gamepage = rec("M16 skin in game", game=0.6)
    code_file = rec("File:BO6 PPSh-41.jpg - Internet Movie Firearms Database", game=0.6, domain="imfdb.org", page="https://www.imfdb.org/wiki/File:BO6_PPSh-41.jpg", image="https://www.imfdb.org/images/x.jpg")
    trusted_photo = rec("M16A1", game=0.95, domain="zib-militaria.de", page="https://zib-militaria.de/p", image="https://zib-militaria.de/a.jpg")
    keep, dropped = games.split_games([photo, sure, thumb, gamepage, code_file, trusted_photo])
    assert keep == [photo, trusted_photo] and dropped == [sure, thumb, gamepage, code_file] and photo.scores.look_soft == 0.93


def test_a_picture_whose_page_names_the_gun_is_not_unrelated_by_looks_alone():
    keys = rivals.naming_keys("SIG Sauer SIG516")
    review = rec("Reviewed: Sig Sauer SIG516 G3 | Tactical Retailer")
    review.scores.unrelated, review.scores.unrelated_max = 0.9, 1.0
    stranger = rec("Juq 500 - Telegraph")
    stranger.scores.unrelated, stranger.scores.unrelated_max = 0.9, 1.0
    kept, gone = relevance.split([review, stranger], keys)
    assert kept == [review] and gone == [stranger]
    heli = rec("SIG516 helicopter")
    heli.scores.never_max = 0.99
    assert relevance.split([heli], keys)[1] == [heli]  # a helicopter is never the gun


# ---- F: EXPS3 ----------------------------------------------------------------------------------------------------------------------------

def test_a_holographic_sight_is_not_a_camera_on_the_board_of_an_optic():
    assert relevance.CAMERA_CASE == ("a camera or a camera lens on its own", "a hard case or a suitcase") and "optic" in relevance.OPTICAL and "suppressor" not in relevance.OPTICAL


def test_clones_siblings_stickers_magnifiers_and_mounts_on_an_exps3_board():
    for title, domain in (("Evolution Gear EXPS3 holographic sight", "x.example"), ("Holy Warrior EXPS3 HWS", "x.example"), ("558 holographic sight like EXPS3", "x.example"),
                          ("EXPS3 replica", "x.example"), ("EXPS3 clone", "x.example"), ("EOTech EXPS3", "specprecision.com")):
        assert blocklist.check(cand(title, domain=domain, page=f"https://{domain}/p", image=f"https://{domain}/a.jpg")) is not None, title
    assert blocklist.check(cand("EOTech EXPS3 holographic weapon sight", domain="eotechinc.com", page="https://eotechinc.com/p", image="https://eotechinc.com/a.jpg")) is None
    keys = attachments.keys(origin.lookup("EOTech EXPS3").attachment)
    assert rivals.sibling_named("EOTech EXPS2-0 holographic", keys) == "exps 2" and rivals.sibling_named("EOTech EXPS3-0", keys) is None and rivals.sibling_named("EXPS3 and EXPS2 compared", keys) is None
    kept, dropped = rivals.drop_other_gun([cand("EOTech EXPS2-0"), cand("EOTech EXPS3-0"), cand("EOTech G23 magnifier"), cand("EOTech EXPS3 + G33 magnifier")], "EOTech EXPS3")
    assert [c.title for c in kept] == ["EOTech EXPS3-0", "EOTech EXPS3 + G33 magnifier"] and dropped == 2
    sticker = rec("EOTech EXPS3 Ranger Wrap sticker")
    sticker.scores.attach = "optic"
    accessories.split([sticker])
    assert sticker.scores.accessory_forced and accessories.is_accessory(sticker)
    mount = rec("SPECPRECISION LEAP12 EXPS Hybrid Mount")
    accessories.split([mount])
    assert mount.scores.mount_named and attachments.assign_section(mount.scores)[0] == "mounts"


# ---- C: maker + model --------------------------------------------------------------------------------------------------------------

def name_of(typed):
    return search_name.for_origin(typed, origin.lookup(typed))


def test_a_short_label_is_never_searched_alone_and_the_brand_is_never_repeated():
    assert name_of("m7") == "SIG Sauer M7" and name_of("xm7") == "SIG Sauer M7" and origin.lookup("m7").country == "US"
    assert name_of("m60") == "General Dynamics M60" and name_of("k2") == "Daewoo K2" and name_of("m4") == "Colt M4" and name_of("m16") == "Colt M16"
    assert name_of("Colt M16") == "Colt M16" and "colt colt" not in name_of("Colt M16").lower()  # never repeated
    assert name_of("mosin") == "Mosin-Nagant M91/30" and name_of("pl-15") == "Lebedev PL-15" and name_of("ak-74") == "ak-74" and name_of("glock 17") == "glock 17"  # exceptions and own designations
    assert search_name.is_bare("PPSh") and search_name.is_bare("M7") and not search_name.is_bare("PPSh-41 Shpagin") and not search_name.is_bare("Mosin Nagant")
    assert "kalashnikov" in search_name.CATALOGUE_MAKERS and name_of("pm") == "PM Makarov"


def test_no_query_of_a_plan_is_a_bare_label_and_a_local_label_keeps_its_maker():
    from wrf import plan_view

    for typed in ("m7", "m60", "k2", "pm", "ppsh-41"):
        queries = plan_view.resolve(typed, sites=config.load_sites())[3]
        for q in queries:
            if q.kind in ("plain", "site", "view", "detail", "seed") and not q.region:
                assert not search_name.is_bare(q.text), (typed, q.text)
    ko = [q.text for q in plan_view.resolve("k2", sites=config.load_sites())[3] if q.language == "ko"]
    assert ko and all(t.startswith("Daewoo K2 ") for t in ko)
    assert not any(search_name.is_bare(q.text) for q in plan_view.resolve("ppsh-41", sites=config.load_sites())[3] if q.kind == "variant")


def test_the_user_agent_is_a_name_with_the_version_and_a_placeholder_never_an_email():
    ua = config.USER_AGENT
    assert ua.startswith(f"WeaponReferenceFinder/{version.version()} (+") and "@" not in ua and "WeaponRefFinder/0.1" not in ua


def test_the_czech_and_other_view_queries_say_what_is_seen():
    from wrf import regions

    assert regions.with_gun_word("PPŠ-41", "cs", "ppsh-41") == "PPŠ-41 samopal" and regions.with_gun_word("Glock 17", "cs", "Glock 17") == "Glock 17 zbraň"
    assert regions.with_gun_word("PPSz", "pl", "ppsh-41") == "PPSz pistolet maszynowy" and regions.with_gun_word("пистолет-пулемёт Шпагина", "ru", "ppsh-41") == "пистолет-пулемёт Шпагина"
    assert regions.with_gun_word("PPŠ-41", "xx", "ppsh-41") == "PPŠ-41"


# ---- D: rivals and family members -----------------------------------------------------------------------------------------------------

def test_a_rival_named_by_the_file_name_goes_even_when_the_page_names_our_model():
    page = "https://x.example/review-sig516"
    items = [Candidate(f"https://x.example/img/{n}.jpg", page, "x.example", None, None, "t", title="SIG516 G3 review") for n in ("SIG-MCX-Spear-front", "sig516-g3-left", "IMG_2231", "sg-550-sniper")]
    kept, dropped = rivals.drop_other_gun(items, "SIG Sauer SIG516")
    assert [c.image_url.rsplit("/", 1)[1] for c in kept] == ["sig516-g3-left.jpg", "IMG_2231.jpg"] and dropped == 2


def test_the_m4_family_and_the_m1_carbine_are_not_on_an_m16_board_and_22_lookalikes_go():
    for text in ("Colt M4A1 carbine", "M4 commando", "M1 carbine"):
        assert rivals.names_other_gun(text, "M16"), text
    assert rivals.names_other_gun("Colt M16A1 rifle", "M16") is None
    for title in ("Colt/Walther .22LR M16 SPR Rifle", "Pietta PPS41/22 submachine gun", "EMF 50RD DRUM FOR PPS/50 .22LR", "Umarex Colt M16 .22 LR"):
        assert blocklist.check(cand(title)) is not None, title


def test_bayonets_knives_holsters_and_slings_are_accessories_and_parts_named_in_the_title_are_not_side_views():
    for title in ("Mosin Nagant M91/30 bayonet", "Штык-нож АК-74", "Bajonett K98", "Cold Steel knife", "Glock 17 holster", "PPSh-41 leather sling"):
        r = rec(title)
        accessories.split([r])
        assert r.scores.accessory_forced, title
    with_bayonet = rec("Mosin rifle with bayonet")
    accessories.split([with_bayonet])
    assert not with_bayonet.scores.accessory_forced  # the rifle is the subject
    holster = rec("Glock 17 holster")
    accessories.split([holster])
    holster.scores.disassembled = 0.99
    assert sorter.decide(holster.scores)[0] == "accessories"  # never Disassembled
    part = rec("AR-15 handguard M-LOK")
    accessories.split([part])
    part.scores.angle = {"side": 0.9}
    part.scores.oblique = 0.1
    assert part.scores.part_named and sorter.decide(part.scores)[0] == "closeups"
    whole = rec("AR-15 rifle with drum magazine")
    accessories.split([whole])
    assert not whole.scores.part_named


def test_page_expansion_takes_the_article_body_only():
    from wrf.expand_page import parse_page

    html = ('<html><title>Review</title><div class="sidebar"><img src="/ad-canik.jpg"></div><div class="ad-box"><img src="/ad2.jpg"></div>'
            '<article><img src="/body1.jpg"><img src="/body2.jpg"></article><footer><img src="/f.jpg"></footer></html>')
    urls, _, _ = parse_page(html, "https://x.example/p")
    assert [u.rsplit("/", 1)[1] for u in urls] == ["body1.jpg", "body2.jpg"]
    plain, _, _ = parse_page('<html><img src="/a.jpg"><img src="/b.jpg"></html>', "https://x.example/p")
    assert len(plain) == 2  # a page without an article is read as before


# ---- E: word and site lists --------------------------------------------------------------------------------------------------------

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
    assert blocklist.check(cand(title, domain=domain, page=page, image=f"https://{domain}/a.jpg")) is not None


def test_real_pictures_still_pass_the_lists():
    for title in ("PPSh-41 submachine gun museum photo", "Kolibri 2.7 mm miniature pistol", "S&T Motiv K2 rifle", "Colt AR-15 deactivated ММГ", "Mosin 1:7 twist barrel"):
        assert blocklist.check(cand(title)) is None, title


# ---- H: PPSh-41 --------------------------------------------------------------------------------------------------------------------

def test_the_name_matches_as_a_whole_token_and_pps_alone_is_never_ours():
    keys = rivals.naming_keys("ppsh-41")
    for text in ("PPSh 41", "ППШ-41", "ППШ", "PPŠ 41", "PPSz wz.41", "PPSch-41", "Shpagin submachine gun", "Шпагина ПП"):
        assert rivals.names_ours(text, keys), text
    for text in ("PPS-43 submachine gun", "PPS-41 polymer posts", "PPS 35 drying cabinet", "PPS rifle"):
        assert not rivals.names_ours(text, keys), text
    assert rivals.names_other_gun("PPS-43 submachine gun", "ppsh-41") == "pps 43"


def test_a_whole_gun_with_its_drum_is_not_a_magazine_and_a_named_magazine_page_passes_the_gate():
    keys = rivals.naming_keys("ppsh-41")
    drum = rec("Магазин дисковый для ППШ (оригинал)")
    drum.scores.unrelated_max = 0.98
    assert relevance.split([drum], keys)[0] == [drum]
    gun = rec("PPSh-41 with a drum")
    gun.scores.magazine, gun.scores.right_gun, gun.scores.whole_gun, gun.scores.angle = 0.95, 0.9, 0.9, {"side": 0.9}
    magazine = rec("PPSh-41 drum magazine")
    magazine.scores.magazine, magazine.scores.right_gun, magazine.scores.whole_gun = 0.95, 0.2, 0.1
    board = sorter.sort_records([gun, magazine], config.SiteList(sites=[]), named=lambda r: True)
    assert magazine in board["magazines"] and gun not in board["magazines"]


# ---- G: the tip ----------------------------------------------------------------------------------------------------------------------------

def test_the_pureref_tip_is_in_the_finish_message_the_summary_and_at_the_top_of_the_board(tmp_path):
    from PIL import Image

    from wrf import pur, ui_text
    from wrf.models import Placement
    from wrf.report import RunReport

    assert notices.PUREREF_TIP == "Tip: in PureRef, select any picture and press Ctrl+Shift+O to open the page it came from."
    done = RunReport(gun="Glock 17", out_dir=tmp_path, sections={"side": 1})
    done.pur_path = tmp_path / "x.pur"
    assert ui_text.summary(done).endswith(notices.PUREREF_TIP)
    f = tmp_path / "a.png"
    Image.new("RGB", (60, 40), "white").save(f)
    r = ImageRecord(Candidate("u", "https://p.example/page", "p.example", None, None, "t"), width=60, height=40, path=f)
    r.placement = Placement("side", 1, 0.5)
    out = tmp_path / "b.pur"
    pur.write_board({"side": [r]}, out)
    data = out.read_bytes()
    assert notices.BOARD_TIP.encode("utf-16-be") in data and "in PureRef" not in notices.BOARD_TIP  # (on the board itself: already inside PureRef)
    assert pur.source_of(r) == "https://p.example/page"  # the picture stores the page it came from: what Ctrl+Shift+O opens


# ---- I: no build date, one notices file --------------------------------------------------------------------------------------------------

def test_the_build_date_is_gone_everywhere():
    assert version.line() == version.title() and not hasattr(version, "built")
    assert "built" not in about.about_html().lower().replace("rebuilt", "")
    out = subprocess.run(["git", "grep", "-n", "-i", "-E", r"\(built |built \{|build date", "--", "src", "tools", "packaging", ":!src/wrf/data/*.json", ":!tools/side_labels"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == "", out[:400]
    assert "time.strftime" not in (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")


def test_the_licences_are_one_notices_file_behind_one_link():
    assert about.NOTICES_NAME == "THIRD_PARTY_NOTICES.txt"
    assert "Open-source licences" not in about.about_html()  # (0.28) the notices open from a button of the About window
    text = (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")
    assert "THIRD_PARTY_NOTICES" in (ROOT / "tools" / "build_licenses.py").read_text(encoding="utf-8") and 'DIST / "licenses"' not in text
