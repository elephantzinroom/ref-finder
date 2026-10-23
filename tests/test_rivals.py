"""Wrong-gun rules: titles naming another gun, rival guns of other types, and the cluster check."""

import numpy as np

from wrf import config, rivals, stages
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
from pathlib import Path


def test_a_title_naming_a_different_gun_is_recognised_and_ours_wins_when_both_are_named():
    assert rivals.names_other_gun("Franchi Spas 15, кал.12/70", "SPAS-12") == "franchi spas 15"
    assert rivals.names_other_gun("Glock 19 Gen 5", "Glock 17") == "glock 19"
    assert rivals.names_other_gun("AK-47 on a table", "AK-74") == "ak 47"
    assert rivals.names_other_gun("Franchi SPAS 12 shotgun, the legend", "SPAS-12") is None
    assert rivals.names_other_gun("Glock 17 vs Glock 19", "Glock 17") is None  # ours is named too
    assert rivals.names_other_gun("AK-74M assault rifle", "AK-74") is None  # a variant of ours
    assert rivals.names_other_gun("MFP Autos's Content - Page 13", "SPAS-12") is None  # names no gun at all
    assert rivals.names_other_gun("SIG 510 Sturmgewehr", "Stgw 57") is None  # an alias-only name: nothing is dropped


def test_drop_other_gun_works_on_title_page_and_file_name():
    cands = [Candidate("https://a.example/img/glock-19-front.jpg", "https://a.example/p", "a.example", None, None, "x", title="front view"),
             Candidate("https://b.example/x.jpg", "https://b.example/glock-17-review", "b.example", None, None, "x", title="Glock 17 review"),
             Candidate("https://c.example/y.jpg", "https://c.example/p", "c.example", None, None, "x", title="a pistol")]
    kept, dropped = rivals.drop_other_gun(cands, "Glock 17")
    assert dropped == 1 and [c.domain for c in kept] == ["b.example", "c.example"]
    assert rivals.drop_other_gun(cands, "gun") == (cands, 0)  # a condition search of any gun: nothing to compare with


def test_rivals_are_guns_of_other_types_and_never_our_own_gun():
    spas = rivals.pick("SPAS-12")
    assert "AR-15 rifle" in spas and "Glock 17 pistol" in spas and not any("shotgun" in n for n in spas)
    glock = rivals.pick("Glock 17")
    assert "Remington 870 pump-action shotgun" in glock and not any(n.startswith("Glock 17") for n in glock)
    assert all("generic" not in n for n in spas + glock) and len(spas) <= rivals.MAX_RIVALS


def _rec(title, vec, source="builtin:yandex", right=0.8):
    v = np.array(vec, dtype=np.float32)
    r = ImageRecord(candidate=Candidate("https://a.example/x.jpg", "https://a.example/p", "a.example", None, None, source, title=title),
                    path=None, embedding=v / np.linalg.norm(v))
    r.scores = Scores(right_gun=right)
    return r


def test_only_expanded_pictures_with_unnamed_pages_are_judged_and_unlike_ones_are_dropped():
    keys = rivals.naming_keys("SPAS-12")
    named = [_rec(f"SPAS-12 photo {i}", [1, 0.02 * i, 0], source="expand") for i in range(10)]
    close = _rec("a shotgun", [1, 0.05, 0], source="expand")
    far = _rec("an ar rifle", [0.2, 1, 0.5], source="expand")
    far_from_search = _rec("an ar rifle", [0.2, 1, 0.5], source="builtin:yandex")  # found by a search query: never judged here
    video = _rec("some video", [0.2, 1, 0.5], source="video")
    video.candidate.timestamp = 3.0
    report = RunReport(gun="SPAS-12", out_dir=Path("."))
    kept = stages.consensus(named + [close, far, far_from_search, video], report, "SPAS-12", keys)
    assert far not in kept and close in kept and far_from_search in kept and video in kept and all(n in kept for n in named)
    assert report.cluster_lost == 1 and report.rival_lost == 0 and report.drop_log[0][0] == "cluster"


def test_the_cluster_part_is_skipped_without_enough_named_pictures_and_for_any_gun():
    keys = rivals.naming_keys("SPAS-12")
    few = [_rec(f"SPAS-12 {i}", [1, 0, 0], source="expand") for i in range(config.CLUSTER_SEEDS - 1)] + [_rec("x", [0, 1, 0], source="expand")]
    report = RunReport(gun="SPAS-12", out_dir=Path("."))
    assert stages.consensus(few, report, "SPAS-12", keys) == few and report.cluster_lost == 0
    assert stages.consensus(few, report, "gun", keys) == few


def test_an_expanded_unnamed_picture_that_clearly_looks_like_another_type_of_gun_is_dropped_but_parts_are_not():
    keys = rivals.naming_keys("SPAS-12")
    loser = _rec("a", [1, 0, 0], source="expand")
    part, strip, searched, named = (_rec("b", [1, 0, 0], source="expand"), _rec("c", [1, 0, 0], source="expand"),
                                    _rec("d", [1, 0, 0], source="builtin:yandex"), _rec("SPAS-12 e", [1, 0, 0], source="expand"))
    for r in (loser, part, strip, searched, named):
        r.scores.rival = config.RIVAL_MARGIN_MIN - 1.0
    part.scores.closeup, strip.scores.disassembled = 0.9, 0.95
    report = RunReport(gun="SPAS-12", out_dir=Path("."))
    out = stages.consensus([loser, part, strip, searched, named], report, "SPAS-12", keys)
    assert out == [part, strip, searched, named] and report.rival_lost == 1 and report.drop_log[0][0] == "rival"


def test_a_modern_ar15_search_drops_titles_naming_the_m16_m4_family():
    """B2: the civilian AR-15 is not the military M16 / M4 family; those stay searchable on their own."""
    from wrf import rivals

    for title in ["M16A2 service rifle", "US Army M4 carbine", "M4A1 with rail", "XM16E1 rifle 1964", "Colt M16 rifle", "m16a4 handguard", "M 16 pattern"]:
        assert rivals.names_other_gun(title, "AR-15"), title
    for title in ["AR-15 rifle", "AR-15 vs M16 comparison", "Anderson AR-15 lower receiver", "ar15 build parts", "Daniel Defense DDM4 V7"]:
        assert rivals.names_other_gun(title, "AR-15") is None, title  # ours is named too, or no M16 / M4 family name
    assert rivals.names_other_gun("M16A2 service rifle", "ar15")  # the spelling does not matter (A3)
    assert rivals.names_other_gun("AR-15 rifle", "AR-15 rifle") is None


def test_the_other_direction_and_the_vintage_ar15s_are_not_affected():
    from wrf import rivals

    for gun in ["M16", "M16A2", "M4", "M4A1", "Colt AR-15", "AR-15 SP1", "ArmaLite AR-15", "AR-15 1964 vintage", "AK-74", "Glock 17"]:
        assert not rivals.is_modern_ar15(gun), gun
    for gun in ["AR-15", "ar15", "AR-15 rifle", "AR 15 build", "AR-15 lower"]:
        assert rivals.is_modern_ar15(gun), gun
    assert rivals.names_other_gun("M4 carbine", "M16") != "m 4"  # an M16 search is not touched by the AR-15 rule


def test_one_word_gun_names_in_a_title_name_another_gun():
    """B1: a 'Century Arms CETME Sporter' passed on an AR-15 oil board (it is an HK G3 clone)."""
    from wrf import rivals

    assert rivals.names_other_gun("Century Arms CETME Sporter Semi-Automatic Rifle", "AR-15") == "cetme"
    assert rivals.names_other_gun("Garand rifle with clip", "AR-15") == "garand"
    assert rivals.names_other_gun("Galil ACE 5.56", "AK-74") in ("galil", "galil ace")
    assert rivals.names_other_gun("Garand rifle", "M1 Garand") is None  # the searched gun itself
    assert rivals.names_other_gun("AR-15 rifle, Colt", "AR-15") is None
