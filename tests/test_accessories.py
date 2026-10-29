"""Accessories filter (4th switchable filter) and the section fixes: drawings -> Diagrams, complete guns never 'disassembled' by words alone."""

import pytest

from wrf import accessories, cache, config, disassembled, filters, funnel, sorter, stages
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
from pathlib import Path


def rec(title="", accessory=0.0, drawing=0.0, dis=0.0, worn=0.0, closeup=0.0, name="x", side=0.9, gun=0.9):
    sc = Scores(right_gun=gun, angle={"side": side, "front": 0.0, "rear": 0.0, "top": 0.0, "three_quarter": 0.0}, accessory=accessory, drawing=drawing,
                disassembled=dis, worn=worn, closeup=closeup)
    r = ImageRecord(candidate=Candidate(f"https://a.example/{name}.jpg", "https://a.example/p", "a.example", 2000, 1500, "builtin:yandex", title=title), path=None)
    r.width, r.height, r.scores = 2000, 1500, sc
    return r


@pytest.mark.parametrize("title", ["Stgw 57 leather pouch", "Bajonett Stgw 57", "подсумок для магазинов", "kabura na pistolet", "pouzdro na zbraň",
                                   "ładownica", "bagnet wz. 57", "fondina Beretta", "baïonnette", "枪套", "ホルスター", "rifle sling", "gun case", "cleaning kit"])
def test_accessory_words_in_many_languages_are_found(title):
    assert accessories.text_hit(Candidate("https://a/x.jpg", None, "a", None, None, "x", title=title)), title


@pytest.mark.parametrize("title", ["Stgw 57 magazine", "Magazin Stgw 57", "cartridge case", "case hardened receiver", "dust cover", "Sturmgewehr 57", "AK-74 side view"])
def test_magazines_and_gun_words_are_not_accessory_words(title):
    assert not accessories.text_hit(Candidate("https://a/x.jpg", None, "a", None, None, "x", title=title)), title


def test_a_word_only_raises_a_picture_clip_already_leans_towards():
    gun_with_bayonet = rec("Stgw 57 with bayonet fixed", accessory=0.05)
    leaning = rec("Bajonett", accessory=0.5, gun=0.1)
    assert accessories.apply_text([gun_with_bayonet, leaning]) == 1
    assert gun_with_bayonet.scores.accessory == 0.05 and leaning.scores.accessory == config.ACCESSORY_MIN  # a whole rifle "with bayonet" stays a rifle


def test_filter_on_drops_accessories_and_off_keeps_them_for_the_last_section():
    pouch, gun = rec("pouch", accessory=0.95, name="p", gun=0.4), rec("Stgw 57", accessory=0.1, name="g")
    r1 = RunReport(gun="x", out_dir=Path("."))
    assert stages.image_filters([pouch, gun], r1, frozenset()) == [gun] and r1.accessories_dropped == 1 and r1.drop_log[0][0] == "accessory"
    r2 = RunReport(gun="x", out_dir=Path("."))
    out = stages.image_filters([pouch, gun], r2, frozenset({"accessories"}))
    assert set(map(id, out)) == {id(pouch), id(gun)} and r2.accessories_kept == 1 and r2.accessories_dropped == 0
    board = sorter.sort_records(out, sites())
    assert [r.candidate.title for r in board["accessories"]] == ["pouch"] and list(board)[-1] == "accessories"


def sites():
    from wrf.config import SiteList

    return SiteList()


def test_the_filter_is_the_fourth_switch_and_everything_that_lists_filters_knows_it():
    assert filters.FILTERS == ("graphic", "stock", "blurry", "small", "accessories", "video", "patents", "attachments", "clean", "pdf_link") and filters.parse("accessories") == frozenset({"accessories"})
    assert "accessories" in filters.off_line({"accessories"})
    from wrf import ui_text

    assert "accessories" in ui_text.FILTER_TEXT and "magazines" not in ui_text.FILTER_TEXT["accessories"].lower().replace("accessories", "")
    report = RunReport(gun="x", out_dir=Path("."))
    report.accessories_dropped = 7
    assert any(step.label.startswith("accessories") and step.dropped == 7 for step in funnel.build(report))


def test_drawings_and_book_scans_go_to_diagrams_never_wear_or_closeups():
    s = rec(worn=0.95, drawing=0.9, closeup=0.9).scores
    assert sorter.assign_section(s) == "diagrams"
    assert sorter.assign_section(rec(worn=0.95, closeup=0.4, drawing=0.1).scores) == "wear"  # a real worn gun still goes to wear


def test_a_complete_gun_with_a_field_strip_title_is_not_disassembled_but_a_taken_apart_one_is():
    complete = rec("Stgw 57 field strip", dis=0.1)
    apart = rec("Stgw 57 field strip", dis=0.6)
    assert disassembled.apply_text([complete, apart]) == 1
    assert sorter.assign_section(complete.scores) == "side" and sorter.assign_section(apart.scores) == "disassembled"


def test_an_accessory_rejected_once_is_not_downloaded_again_unless_the_filter_is_off(tmp_path):
    from wrf import download

    images = tmp_path / "images"
    images.mkdir()
    c = Candidate("https://a.example/pouch.jpg", None, "a.example", None, None, "x")
    cache.finish_run(images, {}, {}, {download.cache_key(c.image_url): "accessory"})
    assert cache.skip_known([c], images, frozenset()) == ([], 1)
    assert cache.skip_known([c], images, frozenset({"accessories"})) == ([c], 0)


def test_the_accessories_section_has_its_own_folder_and_board_label():
    from wrf import pur

    assert "accessories" in sorter.SECTIONS and "Accessories" in pur.SECTION_LABELS["accessories"]


def test_a_complete_gun_with_a_sling_or_bayonet_is_not_an_accessory():
    """A4: the AR-15 run put 'Colt AR-15A2 HBAR Sporter Semi-Automatic Rifle with Sling' (accessory 0.60, right gun 0.46) in Accessories."""
    from wrf import accessories as acc

    def rec(title, accessory, gun):
        c = Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title)
        return ImageRecord(c, path=Path("a.jpg"), scores=Scores(accessory=accessory, right_gun=gun))

    whole = [rec("Colt AR-15A2 HBAR Sporter Semi-Automatic Rifle with Sling", 0.60, 0.46), rec("How To Disassemble An AR-15", 0.82, 0.46),
             rec("M16A1 rifle mit Bajonett", 0.55, 0.60), rec("AR-15 with sling and light", 0.7, 0.4), rec("AK 74 avec baïonnette", 0.65, 0.5)]
    keep, gone = acc.split(whole)
    assert gone == [] and len(keep) == 5
    alone = [rec("M9 bayonet and scabbard", 0.7, 0.1), rec("Leather sling for AR-15", 0.55, 0.15), rec("Rifle sling", 0.85, 0.05), rec("Bayonet across an M16", 0.95, 0.4)]
    keep, gone = acc.split(alone)
    assert len(gone) == 4 and keep == []  # the accessory is the subject (low gun score, or CLIP very sure)


def test_with_phrases_do_not_make_a_title_an_accessory_hit():
    from wrf import accessories as acc

    def hit(title):
        return acc.text_hit(Candidate("u", "p", "d", None, None, "t", title=title))

    assert hit("US M4 bayonet") and hit("Leather holster for Glock 17") and hit("Rifle sling, 2-point")
    assert not hit("AR-15 rifle with sling") and not hit("Gewehr mit Riemen") and not hit("Fusil avec bretelle") and not hit("rifle w/ bayonet")


def test_the_sorter_also_keeps_a_complete_gun_out_of_the_accessories_section():
    gun_with_sling = Scores(right_gun=0.46, accessory=0.82, oblique=0.9)
    assert sorter.assign_section(gun_with_sling) == "angles"
    assert sorter.assign_section(Scores(right_gun=0.1, accessory=0.82)) == "accessories"
    assert sorter.assign_section(Scores(right_gun=0.9, accessory=0.95)) != "accessories"  # the gun score is as high: a gun (B1 margin rule)
    assert sorter.assign_section(Scores(right_gun=0.4, accessory=0.95)) == "accessories"  # ahead of the gun score by 0.55
    assert "ahead of the gun score" in sorter.decide(Scores(right_gun=0.1, accessory=0.82))[1]


def test_an_accessory_must_beat_the_gun_score_by_a_clear_margin():
    """B1: the AK-74 run dropped a whole-AK field-strip frame (accessory 0.95, gun 0.99) and an SVD thread picture (0.92 vs 0.50)."""
    from wrf import accessories as acc

    def rec(accessory, gun, title="x"):
        c = Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title)
        return ImageRecord(c, path=Path("a.jpg"), scores=Scores(accessory=accessory, right_gun=gun))

    frame, svd, magazine, bayonet, grenade = rec(0.95, 0.99), rec(0.92, 0.50), rec(0.88, 0.16), rec(0.85, 0.10), rec(0.3, 0.6, "Stgw 57 Rifle Grenade")
    keep, gone = acc.split([frame, svd, magazine, bayonet, grenade])
    assert keep == [frame, svd] and gone == [magazine, bayonet, grenade]  # the stand-alone ones go; a rifle grenade is an accessory by its words
    assert sorter.assign_section(frame.scores) != "accessories" and sorter.assign_section(svd.scores) != "accessories"
    assert sorter.assign_section(grenade.scores) == "accessories"
