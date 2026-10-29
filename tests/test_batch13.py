"""Batch 13 (0.18.0): R7 junk filters, R2 attachment boards, R9 clip-art, R8 attachments option, R5 manuals, R15 patents by gun, R10 AR-15 style, R29 table audit,
R37 small-arms scope, R39 magazines, R40 PL-15."""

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


def rec(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


# ---- R40 PL-15 / R37 scope ---------------------------------------------------------------------------------------------------

def test_pl_15_is_searched_as_the_lebedev_pistol_never_as_a_kalashnikov_product():
    where, _, search, queries = plan_view.resolve("pl-15", sites=config.load_sites())
    assert search == "Lebedev PL-15" and queries[0].text == "Lebedev PL-15"
    assert not any(q.text.startswith("Kalashnikov") for q in queries)
    assert plan_view.resolve("pl-15k", sites=config.load_sites())[2] == "Lebedev PL-15K"  # the variant letter stays
    assert search_name.for_origin("ak-74", origin.lookup("ak-74")) == "ak-74"  # no "<maker> <model>" guess any more ("Kalashnikov pl-15" found every Kalashnikov product)


def fake_pre(verdict):
    class P:
        name = "builtin"

    return P(), lambda *a, **k: precheck.Result(verdict)


@pytest.mark.parametrize("name", ["m1 abrams", "t-72", "tiger tank", "leopard 2", "uniform", "multicam uniform"])
def test_vehicles_and_kit_stop_with_the_calm_sentence(name, monkeypatch):
    from wrf import pipeline_pre

    provider, run = fake_pre("not_gun")
    monkeypatch.setattr(precheck, "run", run)
    assert precheck.kit_words(name) or origin.lookup(name).source == "default"
    with pytest.raises(precheck.BlockedName) as err:
        pipeline_pre.resolve_origin(name, name, (), provider, True, lambda m: None, RunReport(gun=name, out_dir=Path(".")))
    assert str(err.value) == "This search isn't supported."


def test_everything_that_is_not_a_gun_gets_the_calm_sentence_and_real_guns_are_not_checked(monkeypatch):
    from wrf import pipeline_pre

    provider, run = fake_pre("not_gun")
    monkeypatch.setattr(precheck, "run", lambda *a, **k: pytest.fail("a known small arm must not be pre-checked"))
    for gun in ("rpg-7", "carl gustaf m4", "m60e4", "m2 browning", "m1 garand"):
        assert precheck.kit_words(gun) == [] and origin.lookup(gun).source in ("table", "alias")
        pipeline_pre.resolve_origin(gun, gun, (), provider, True, lambda m: None, RunReport(gun=gun, out_dir=Path(".")))
    monkeypatch.setattr(precheck, "run", run)
    with pytest.raises(precheck.BlockedName) as err:  # "banana" too: no spelling suggestions, autocomplete (R19) will help with typos later
        pipeline_pre.resolve_origin("banana", "banana", (), provider, True, lambda m: None, RunReport(gun="banana", out_dir=Path(".")))
    assert str(err.value) == "This search isn't supported." and err.value.suggestions == []


def test_a_gun_with_a_vehicle_word_is_pre_checked_and_runs_when_the_pictures_are_guns(monkeypatch):
    from wrf import pipeline_pre

    provider, run = fake_pre("gun")
    monkeypatch.setattr(precheck, "run", run)
    where, gun, _ = pipeline_pre.resolve_origin("m1 abrams", "m1 abrams", (), provider, True, lambda m: None, RunReport(gun="x", out_dir=Path(".")))
    assert where.source in ("table", "default")  # (the name is searched when the pictures say it is a gun)


def test_the_pre_check_prompts_are_about_small_arms_only():
    weapon = " ".join(precheck.WEAPON)
    assert "cannon" not in weapon and "artillery" not in weapon and "aircraft" not in weapon and "a close photo of a rifle held by a person" in precheck.WEAPON
    for word in ("a tank", "an armored vehicle", "a military truck", "a warship", "a fighter jet or a helicopter", "artillery or a cannon", "a military uniform", "soldiers in uniform marching or posing"):
        assert word in precheck.OTHER


def test_the_table_has_no_artillery_and_no_slug_names_any_more():
    res = audit_table.audit()
    assert res["artillery"] == [] and res["junk"] == [] and res["country"] == []
    assert not any("eng" == n.split()[-1].lower() for e in origin.bundled_table().entries for n in e["n"][1:] if n.split())
    assert search_name.for_origin("fn 150", origin.lookup("fn 150")) == "FN Browning 150"  # the typed text is a short form of the gun's own longer name


# ---- R2 attachment boards ---------------------------------------------------------------------------------------------------

def test_a_helicopter_or_a_camera_is_never_exempt_from_the_gate_even_with_the_attachments_name_in_its_text():
    heli = rec("Vortex UH-1 helicopter", never_max=0.99, attach="optic", unrelated=0.0)
    scope = rec("Vortex UH-1 sight", never_max=0.1, attach="optic")
    sword = rec("Vortex UH-1 sword", unrelated_max=0.99, attach="optic")
    keep, gone = relevance.split([heli, scope, sword])
    assert gone == [heli] and keep == [scope, sword]  # (the old exemption of tagged pictures stays for the loose gate)


def test_on_an_attachment_board_a_manual_page_needs_the_attachments_name_too():
    named = rec("PSO-1 manual", source="pdf-diagram", attach="optic", attach_name="PSO-1")
    other = rec("Окоп для стрельбы лежа", source="pdf-diagram")
    board = sorter.sort_records([named, other], config.SiteList(sites=[]), attachments_board=True)
    assert board["diagrams"] == [named] and other.placement is None
    plain = sorter.sort_records([rec("Окоп", source="pdf-diagram")], config.SiteList(sites=[]))
    assert len(plain["diagrams"]) == 1  # a gun board still takes manual pages as before


def test_page_judge_has_a_class_for_drawings_that_are_not_about_a_gun():
    from wrf import documents_clip

    assert any("trench" in p for p in documents_clip.NOT_A_GUN_DRAWING)


# ---- R9 clip-art -------------------------------------------------------------------------------------------------------------

def test_clip_art_png_sites_are_blocked_like_stock_photos():
    for domain in ("seekpng.com", "pngwing.com", "pngtree.com", "kindpng.com", "pngitem.com", "cleanpng.com", "pngegg.com", "freepng.com", "pngfind.com"):
        c = Candidate(f"https://{domain}/a.png", f"https://www.{domain}/p", domain, None, None, "t", title="AK-47")
        assert blocklist.check(c) == blocklist.STOCK, domain


def test_a_baked_in_checkerboard_picture_is_dropped_by_the_basic_checks(tmp_path):
    yy, xx = np.indices((700, 1300))
    img = np.where(((yy // 12) + (xx // 12)) % 2 == 0, 255, 204).astype(np.uint8)
    img[250:450, 200:1100] = 40
    path = tmp_path / "cut_out.png"
    Image.fromarray(img).save(path)
    photo = tmp_path / "photo.jpg"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (700, 1300, 3), dtype=np.uint8)).save(photo)
    records = [ImageRecord(Candidate("u1", "p", "d", None, None, "t"), path=path), ImageRecord(Candidate("u2", "p", "d", None, None, "t"), path=photo)]
    kept, dropped = checks.basic(records, 800, keep_blurry=True)
    assert [d.reason for d in dropped] == ["checkerboard"] and kept == [records[1]]


# ---- R8 attachments option and links ----------------------------------------------------------------------------------------

def test_include_attachments_is_an_opt_in_and_off_by_default():
    assert "attachments" in filters.OPT_IN and filters.off_names(["attachments", "small"]) == ["small"]
    from wrf import regions

    data, where = origin.load_regions(), origin.lookup("SVD")
    off = regions.plan("SVD", where, config.SiteList(sites=[]), 24, data)
    on = regions.plan("SVD", where, config.SiteList(sites=[]), 24, data, with_attachments=True)
    assert not any(q.kind == "attachment" for q in off) and any(q.kind == "attachment" for q in on)


def test_the_attachments_section_of_a_gun_board_is_capped():
    recs = [rec(f"PSO-1 {i}", attach="optic", attach_name="PSO-1", right_gun=0.0) for i in range(30)]
    board = sorter.sort_records(recs, config.SiteList(sites=[]))
    assert len(board["attachments"]) == config.ATTACH_CAP == 10


def test_every_gun_to_attachment_link_names_a_gun_family_the_attachment_belongs_to():
    table, guns = attachments.table(), origin.bundled_table()
    for e in table.entries:
        assert all(guns.find(f) for f in e.get("fits", [])), e["n"][0]  # every listed gun is a gun of the table
        fits = " ".join(e.get("fits", [])).casefold()
        if "mosin" in fits:
            pytest.fail(f"{e['n'][0]} is linked to the Mosin-Nagant")
        ak_part = any(w in " ".join(e["n"]).casefold() for w in ("ak handguard", "zhukov", "zenitco", "klesch", "perst", "kobra", "rk-"))
        if ak_part:
            assert any(f.startswith("AK") for f in e["fits"]), e["n"][0]
    ultimak = next(e for e in table.entries if e["n"][0] == "Ultimak M1-B")
    assert "AK-74" in ultimak["fits"] and "Mosin-Nagant" not in ultimak["fits"]
    for e in table.entries:  # an AR handguard / stock fits AR-pattern rifles, not the SCAR or the HK416
        if e.get("type") in ("stock", "mount") and "AR-15" in e["fits"] and "AK-74" not in e["fits"] and not e["n"][0].startswith(("Picatinny", "Hera")):
            assert "SCAR" not in e["fits"], e["n"][0]


# ---- R5 manuals --------------------------------------------------------------------------------------------------------------

def test_a_document_must_name_the_gun_or_be_about_firearms():
    keys = rivals.naming_keys("HK MP5")
    assert documents.text_names_gun("Operator's manual HK MP5 submachine gun", keys)
    assert documents.text_names_gun("The rifle has a barrel, a trigger, a receiver, a bolt and a magazine; the rifle's stock and sight " * 2, set())
    assert not documents.text_names_gun("Steem whitepaper: tokens, wallets, blockchain, consensus and staking rewards " * 20, keys)


def test_one_page_per_manual_a_manual_without_a_placed_page_is_not_saved_and_the_note_is_the_title(tmp_path):
    pdf = tmp_path / "m.pdf"
    Image.new("RGB", (900, 1200), "white").save(pdf, "PDF")
    pages = []
    for k in range(3):
        p = tmp_path / f"page{k}.png"
        Image.new("RGB", (400, 560), "white").save(p)
        pages.append(p)
    manual = documents.Manual("HK MP5 Operator's Manual", "https://s.example/mp5.pdf", path=pdf)
    placed = {"https://s.example/mp5.pdf"}
    saved = documents.save_manuals([manual], tmp_path / "out", placed)
    assert [m.saved_name for m in saved] == ["HK MP5 Operator_s Manual.pdf"]
    other = documents.Manual("Other", "https://s.example/o.pdf", path=pdf)
    assert documents.save_manuals([other], tmp_path / "out2", placed) == [] and documents.save_manuals([documents.Manual("X", "u", path=pdf, relevant=False)], tmp_path / "o3") == []
    r = rec("HK MP5 Operator's Manual", page="https://s.example/mp5.pdf", source="pdf-diagram")
    note = pur.note_text(r, 300)
    assert "https://" not in note and note.count("\n") <= 1 and note.replace("\n", " ").startswith("HK MP5")
    long = rec("A very long document name " * 8, page="https://s.example/mp5.pdf", source="pdf-diagram")
    assert pur.note_text(long, 300).count("\n") <= 1 and pur.note_text(long, 300).endswith("…")


# ---- R15 patents by gun ----------------------------------------------------------------------------------------------------

INDEX = {"fn": {"names": ["fn"], "patents": [
    {"number": "US1A", "title": "Rifle", "assignee": "FN", "inventors": [], "year": 1953, "drawings": ["https://x/1.png"], "for": ["fal"]},
    {"number": "US2A", "title": "Pistol", "assignee": "FN", "inventors": [], "year": 1999, "drawings": ["https://x/2.png"], "for": ["five-seven"]},
    {"number": "US3A", "title": "Machine gun", "assignee": "FN", "inventors": [], "year": 2017, "drawings": ["https://x/3.png"]}]}}
FAMILIES = {"fal": {"term": "fn", "names": ["fal", "fn fal"]}, "five-seven": {"term": "fn", "names": ["five seven", "fn 57"]}}


def test_only_patents_tagged_for_the_searched_gun_are_shown_never_maker_only_matches():
    got = patents.candidates("FN FAL", "FN Herstal", terms=INDEX, families=FAMILIES)
    assert [c.page_url.split("/")[-2] for c in got] == ["US1A"]  # not the Five-seveN pistol patent, not the untagged machine gun
    assert patents.candidates("P90", "FN Herstal", terms=INDEX, families=FAMILIES) == []
    assert [c.page_url.split("/")[-2] for c in patents.candidates("x", terms=INDEX, families=FAMILIES, names=("Five-seveN",))] == ["US2A"]


def test_the_shipped_index_tags_glock_and_has_a_family_table():
    index = json.loads(Path(patents.INDEX).read_text(encoding="utf-8"))
    assert index["families"]["glock"]["names"] == ["glock"]
    glock = index["terms"]["glock"]["patents"]
    assert glock and all(p["for"] == ["glock"] for p in glock)
    assert all("for" in p for t in index["terms"].values() for p in t["patents"])
    assert patents.candidates("Glock 17") and patents.candidates("Colt AR-15") == []  # a maker with patents but no tagged ones for this gun


def test_only_the_first_sheet_of_a_patent_carries_the_note():
    sheets = [rec(f"US1A: Pistol", page="https://patents.google.com/patent/US1A/en", source="patent", image=f"u/{k}") for k in range(3)]
    noted: set[str] = set()
    assert [pur.wants_note("patents", r, noted) for r in sheets] == [True, False, False]
    assert all(pur.wants_note("diagrams", r, set()) for r in sheets)


def test_the_builder_tags_by_family_blocks():
    import build_patent_index as bpi

    fams = [{"key": "glock", "term": "glock", "all": True}, {"key": "fal", "term": "fn", "numbers": ["US1A"]}, {"key": "mg", "term": "fn", "title_words": ["machine gun"]}]
    assert bpi.tag({"number": "US9A", "title": "Pistol"}, "glock", fams) == ["glock"]
    assert bpi.tag({"number": "US1A", "title": "Rifle"}, "fn", fams) == ["fal"] and bpi.tag({"number": "US5A", "title": "Light Machine gun."}, "fn", fams) == ["mg"]
    assert bpi.tag({"number": "US6A", "title": "Pistol"}, "fn", fams) == []


# ---- R10 AR-15 style --------------------------------------------------------------------------------------------------------

def test_a_modern_ar15_search_ranks_the_military_look_down_and_a_vintage_search_the_modern_look():
    assert ar_style.want("AR-15") == "modern" and ar_style.want("Colt AR-15 SP1") == "vintage" and ar_style.want("AK-74") is None and ar_style.want("M16") is None
    old = rec("x", vintage_style=0.9)
    new = rec("y", vintage_style=0.1)
    old.embedding = new.embedding = np.zeros(4)
    assert ar_style.penalty(old, "modern") < 0 == ar_style.penalty(new, "modern")
    assert ar_style.penalty(new, "vintage") < 0 == ar_style.penalty(old, "vintage") and ar_style.penalty(old, None) == 0.0
    no_embedding = rec("z", vintage_style=0.9)
    assert ar_style.penalty(no_embedding, "modern") == 0.0  # a picture the CLIP did not see is never judged


# ---- R7 -----------------------------------------------------------------------------------------------------------------------

def test_the_right_gun_threshold_grows_with_the_board():
    assert sorter.right_gun_min_for(60) == config.RIGHT_GUN_MIN == sorter.right_gun_min_for(None) == sorter.right_gun_min_for(30)
    assert sorter.right_gun_min_for(260) == pytest.approx(config.RIGHT_GUN_MIN + 0.125) and sorter.right_gun_min_for(0) == pytest.approx(config.RIGHT_GUN_MIN + 0.25)
    weak = rec("AR-15 lower", right_gun=0.4, angle={"side": 0.9})
    assert len(sorter.sort_records([weak], config.SiteList(sites=[]), right_gun_min=sorter.right_gun_min_for(60))["side"]) == 1
    assert weak.placement is not None
    gone = rec("Barrett M82", right_gun=0.4, angle={"side": 0.9})
    assert sum(len(v) for v in sorter.sort_records([gone], config.SiteList(sites=[]), right_gun_min=sorter.right_gun_min_for(0)).values()) == 0


def test_accessories_and_wear_pictures_need_the_guns_name_on_their_page():
    named = lambda r: "mp5" in r.candidate.title.lower()  # noqa: E731
    acc = rec("Random holster", accessory_forced=True, right_gun=0.9)
    acc_named = rec("MP5 holster", accessory_forced=True, right_gun=0.9)
    board = sorter.sort_records([acc, acc_named], config.SiteList(sites=[]), named=named)
    assert board["accessories"] == [acc_named] and acc.placement is None


def test_a_misspelled_other_gun_is_found_in_a_title():
    assert rivals.names_other_gun("CEMTE Mars thread", "SPAS-12") == "cetme"
    assert rivals.names_other_gun("Carcanno M91 rifle", "SPAS-12") == "carcano"
    assert rivals.names_other_gun("SPAS-12 shotgun photos", "SPAS-12") is None


def test_h_and_m_is_not_h_and_k_and_g3_is_not_g36():
    keys = rivals.naming_keys("HK G3")
    assert not rivals.names_ours("H&M winter jacket", keys) and not rivals.names_ours("HK G36 rifle", keys) and rivals.names_ours("HK G3A3 rifle", keys)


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
    thumb = rec("AK-74 review", image="https://i.ytimg.com/vi/x/maxresdefault.jpg", domain="youtube.com", game=0.6)
    plain = rec("AK-74", game=0.6)
    gamey = rec("AK-74 in game", game=0.6)
    trusted = rec("Rifle", image="https://cdn.rockislandauction.com/a.jpg", page="https://www.rockislandauction.com/lot/1", domain="rockislandauction.com", game=0.99)
    assert games.is_game(thumb) and not games.is_game(plain) and games.is_game(gamey) and not games.is_game(trusted)
    assert games.limit_for(plain) == config.GAME_MAX and games.limit_for(thumb) == config.GAME_THUMB_MAX


def test_youtube_thumbnails_are_not_capped_and_go_after_other_photos_when_they_are_most_of_the_board():
    sites = config.SiteList(sites=[])
    thumbs = [Candidate(f"https://i.ytimg.com/vi/{i}/hq.jpg", None, "youtube.com", None, None, "x") for i in range(40)]
    assert gather.cap_per_host(thumbs, 25, only=lambda c: gather.low_value(c, sites))[1] == 0
    t = [rec(f"video {i}", image=f"https://i.ytimg.com/vi/{i}/hq.jpg", domain="youtube.com", right_gun=0.99, angle={"side": 0.95}) for i in range(3)]
    p = [rec("photo", right_gun=0.5, angle={"side": 0.6})]
    board = sorter.sort_records(t + p, config.SiteList(sites=[]))
    assert board["side"][0] is p[0]  # three of four are thumbnails: the other site's photo first
    few = sorter.sort_records(t[:1] + p, config.SiteList(sites=[]))
    assert few["side"][0] is t[0]  # a minority of thumbnails ranks by score as before


def test_after_eight_pictures_of_one_page_the_rest_is_ranked_last_but_not_removed():
    recs = [rec(f"p{i}", page="https://gunszip.example/g3", right_gun=0.5 + i / 100, angle={"side": 0.9}) for i in range(20)] + [rec("other", page="https://other.example/x", right_gun=0.4, angle={"side": 0.9})]
    first, surplus = gather.cap_per_page(recs)
    assert len(first) == 9 and len(surplus) == 12 and all(r.scores.right_gun < 0.62 for r in surplus) and recs[-1] in first
    assert [r.scores.page_surplus for r in recs[:3]] == [True, True, True] and not recs[-1].scores.page_surplus
    bonus = lambda r: -config.PAGE_SURPLUS_PENALTY if r.scores.page_surplus else 0.0  # noqa: E731
    board = sorter.sort_records(recs, config.SiteList(sites=[]), name_bonus=bonus)
    order = board["side"]
    assert len(order) == 21 and order[-1].scores.page_surplus and not any(r.scores.page_surplus for r in order[:9])  # a thin board is still filled by them


def test_the_gun_type_check_is_not_used_for_shotguns():
    r = rec("SPAS-12")
    r.embedding = np.ones(4)
    assert gun_type.split([r], "shotgun", "SPAS-12") == ([r], [])


def test_people_suggestive_and_illustration_pictures_are_dropped_but_technical_drawings_are_not():
    person = rec("portrait", person=0.95)
    gun_in_hand = rec("soldier with rifle", person=0.2)
    glamour = rec("model", suggestive=0.9, person=0.1)
    anime = rec("anime girl", illustration=0.95)
    drawing = rec("exploded view", illustration=0.95, drawing=0.9)
    kept, gone = subject_clip.split([person, gun_in_hand, glamour, anime, drawing])
    assert kept == [gun_in_hand, drawing] and set(gone) == {"person", "suggestive", "illustration"}
    assert gone["suggestive"] == [glamour] and gone["person"] == [person]


# ---- R39 magazines ----------------------------------------------------------------------------------------------------------

def test_magazine_queries_in_two_languages_and_the_russian_shop_trap():
    data = origin.load_regions()
    where = origin.lookup("ak-74")
    from wrf import regions

    q = magazines.queries("AK-74", where, data, regions.home_region(where, data), regions.local_name)
    assert q[0].text == "AK-74 magazine" and q[1].language == "ru" and q[1].text.startswith("магазин для ")
    de = magazines.queries("HK MP5", origin.lookup("mp5"), data, regions.home_region(origin.lookup("mp5"), data), regions.local_name)
    assert [x.text for x in de] == ["HK MP5 magazine", "HK MP5 Magazin"]
    assert len(magazines.queries("Colt M4", origin.lookup("m4"), data, None, regions.local_name)) == 1


def test_a_magazine_of_this_gun_gets_its_own_section_after_disassembled_and_one_that_does_not_name_it_is_not_placed():
    assert sorter.SECTIONS.index("magazines") == sorter.SECTIONS.index("disassembled") + 1 and pur.SECTION_LABELS["magazines"].startswith("Magazines")
    named = lambda r: "g17" in r.candidate.title.lower()  # noqa: E731
    mine = rec("Glock G17 magazine", magazine=0.95, right_gun=0.0)
    other = rec("PMAG for AR-15", magazine=0.95, right_gun=0.0)
    board = sorter.sort_records([mine, other], config.SiteList(sites=[]), named=named)
    assert board["magazines"] == [mine] and other.placement is None
    low = rec("Glock G17 side", magazine=0.2, right_gun=0.9, angle={"side": 0.9})
    assert sorter.sort_records([low], config.SiteList(sites=[]), named=named)["side"] == [low]


def test_magazine_scores_come_from_the_embeddings(monkeypatch):
    vectors = {id(magazines.MAGAZINE): np.array([1.0, 0, 0]), id(magazines.NOT_MAGAZINE): np.array([0, 1.0, 0])}
    monkeypatch.setattr(magazines, "_unit", lambda group: vectors[id(group)])
    mag, whole = rec("a"), rec("b")
    mag.embedding, whole.embedding = np.array([1.0, 0, 0], np.float32), np.array([0, 1.0, 0], np.float32)
    magazines.score([mag, whole, rec("no embedding")])
    assert mag.scores.magazine > 0.99 and whole.scores.magazine < 0.01
