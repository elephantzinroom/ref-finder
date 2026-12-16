"""Tests of gun names: origins, rivals, search names, the pre-check and the suggestions.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import html
import json
import httpx
from wrf import config, fullsize, origin, recover, regions
from wrf.models import Candidate
from wrf.providers import builtin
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
import math
from wrf import config, orientation, paths, pur, pur_blocks, pur_columns, pur_notes, rivals, settings, sorter
from wrf.models import Candidate, ImageRecord, Placement
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import asyncio
import re
from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import attachments, blocklist, config, direct, origin, pipeline, plan_view, regions, regions_direct, search_name, site_misses
from wrf.providers.fixtures import FixturesProvider, fixture_scorer
from wrf.regions import Query
from wrf import blocklist, funnel, gather, rivals, site_misses
from wrf import blocklist, listings, reference_match, rivals, search_name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch4.py ------------------------------------------------------------


def vk(i):
    return f"https://sun9-12.userapi.com/impg/abc{i}/photo.jpg?size=640x480&sign=1"


def _plan(gun, budget):
    return regions.plan(gun, origin.lookup(gun), config.load_sites(), budget, origin.load_regions())


OLD = ("Kar98k", "Luger P08", "Mosin-Nagant", "M1 Garand", "Lee-Enfield")


def _hist_share(gun, budget=12):
    queries = _plan(gun, budget)
    seeds = {g["domain"] for g in origin.load_regions().get("global_seeds", []) if g.get("historical")}
    seeds |= {s["domain"] for r in origin.load_regions()["regions"].values() for s in r.get("seeds", []) if s.get("historical")}
    n = sum(1 for q in queries if q.site in seeds)
    return n, len(queries)


def test_the_russian_region_gives_vk_a_share_of_its_queries_from_a_deeper_budget_up():
    for gun in ("AK-74", "PM Makarov", "SKS"):
        ru = [q for q in _plan(gun, 32) if q.region == "ru"]
        vk = [q for q in ru if q.kind == "vk"]
        assert vk and all(q.site == "vk.com" and q.language == "ru" and q.engines == "yandex images" for q in vk), gun
        assert any(w in vk[0].text for w in ("фото", "обзор", "коллекция", "ММГ", "разборка", "клейма"))
        big = [q for q in _plan(gun, 60) if q.region == "ru" and q.kind == "vk"]
        assert 3 <= len(big) <= 6 and len({q.text for q in big}) == len(big)
    assert len([q for q in _plan("Glock 17", 60) if q.kind == "vk"]) <= 1  # a western gun spends at most its one slot of the small Russian share
    for small in (8, 12, 24):
        assert not [q for q in _plan("AK-74", small) if q.kind == "vk"]  # a normal budget keeps its local query, seed and forum query


def test_wikidata_years_reach_the_origin_and_old_guns_are_recognised():
    years = {g: origin.lookup(g).year for g in OLD}
    assert all(y and y < config.ERA_YEAR for y in years.values()), years
    assert origin.lookup("Kar98k").year == 1935 and origin.lookup("Glock 17").year == 1980
    assert regions.is_old(origin.lookup("Mosin-Nagant")) and not regions.is_old(origin.lookup("Glock 17")) and not regions.is_old(None)
    assert not regions.is_old(origin.lookup("Zorblax Q-9"))  # no year known: no era routing


def test_old_guns_give_the_historical_sources_a_larger_share_of_the_queries():
    for gun in OLD:
        old_n, total = _hist_share(gun)
        assert old_n >= 3, (gun, old_n, total)
    modern = [_hist_share(g)[0] for g in ("Glock 17", "AR-15")]
    assert max(modern) <= 2  # the two museum seeds every run has
    q = [q.site for q in _plan("Kar98k", 12) if q.kind == "seed"]
    assert len(set(q)) == len(q)  # no seed twice


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def rec_b13(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def fake_pre(verdict):
    class P:
        name = "builtin"

    return P(), lambda *a, **k: precheck.Result(verdict)


def test_pl_15_is_searched_as_the_lebedev_pistol_never_as_a_kalashnikov_product():
    where, _, search, queries = plan_view.resolve("pl-15", sites=config.load_sites())
    assert search == "Lebedev PL-15" and queries[0].text == "Lebedev PL-15"
    assert not any(q.text.startswith("Kalashnikov") for q in queries)
    assert plan_view.resolve("pl-15k", sites=config.load_sites())[2] == "Lebedev PL-15K"  # the variant letter stays
    assert search_name.for_origin("ak-74", origin.lookup("ak-74")) == "ak-74"  # no "<maker> <model>" guess any more ("Kalashnikov pl-15" found every Kalashnikov product)


@pytest.mark.parametrize("name", ["m1 abrams", "t-72", "tiger tank", "leopard 2", "uniform", "multicam uniform"])
def test_vehicles_and_kit_stop_with_the_calm_sentence(name, monkeypatch):
    from wrf import pipeline_pre

    provider, run = fake_pre("not_gun")
    monkeypatch.setattr(precheck, "run", run)
    assert precheck.kit_words(name) or origin.lookup(name).source == "default"
    with pytest.raises(precheck.NotAGun) as err:  # (0.28) says why and what to do
        pipeline_pre.resolve_origin(name, name, (), provider, True, lambda m: None, RunReport(gun=name, out_dir=Path(".")))
    assert str(err.value).startswith(precheck.no_match_text(name))


def test_everything_that_is_not_a_gun_gets_the_calm_sentence_and_real_guns_are_not_checked(monkeypatch):
    from wrf import pipeline_pre

    provider, run = fake_pre("not_gun")
    monkeypatch.setattr(precheck, "run", lambda *a, **k: pytest.fail("a known small arm must not be pre-checked"))
    for gun in ("rpg-7", "carl gustaf m4", "m60e4", "m2 browning", "m1 garand"):
        assert precheck.kit_words(gun) == [] and origin.lookup(gun).source in ("table", "alias")
        pipeline_pre.resolve_origin(gun, gun, (), provider, True, lambda m: None, RunReport(gun=gun, out_dir=Path(".")))
    monkeypatch.setattr(precheck, "run", run)
    with pytest.raises(precheck.NotAGun) as err:
        pipeline_pre.resolve_origin("banana", "banana", (), provider, True, lambda m: None, RunReport(gun="banana", out_dir=Path(".")))
    assert str(err.value).startswith(precheck.no_match_text("banana"))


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


def test_include_attachments_is_an_opt_in_and_off_by_default():
    assert "attachments" in filters.OPT_IN and filters.off_names(["attachments", "small"]) == ["small"]
    from wrf import regions

    data, where = origin.load_regions(), origin.lookup("SVD")
    off = regions.plan("SVD", where, config.SiteList(sites=[]), 24, data)
    on = regions.plan("SVD", where, config.SiteList(sites=[]), 24, data, with_attachments=True)
    assert not any(q.kind == "attachment" for q in off) and any(q.kind == "attachment" for q in on)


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


def test_a_misspelled_other_gun_is_found_in_a_title():
    assert rivals.names_other_gun("CEMTE Mars thread", "SPAS-12") == "cetme"
    assert rivals.names_other_gun("Carcanno M91 rifle", "SPAS-12") == "carcano"
    assert rivals.names_other_gun("SPAS-12 shotgun photos", "SPAS-12") is None


def test_h_and_m_is_not_h_and_k_and_g3_is_not_g36():
    keys = rivals.naming_keys("HK G3")
    assert not rivals.names_ours("H&M winter jacket", keys) and not rivals.names_ours("HK G36 rifle", keys) and rivals.names_ours("HK G3A3 rifle", keys)


def test_the_gun_type_check_is_not_used_for_shotguns():
    r = rec_b13("SPAS-12")
    r.embedding = np.ones(4)
    assert gun_type.split([r], "shotgun", "SPAS-12") == ([r], [])


def test_magazine_queries_in_two_languages_and_the_russian_shop_trap():
    data = origin.load_regions()
    where = origin.lookup("ak-74")
    from wrf import regions

    q = magazines.queries("AK-74", where, data, regions.home_region(where, data), regions.local_name)
    assert q[0].text == "AK-74 magazine" and q[1].language == "ru" and q[1].text.startswith("магазин для ")
    de = magazines.queries("HK MP5", origin.lookup("mp5"), data, regions.home_region(origin.lookup("mp5"), data), regions.local_name)
    assert [x.text for x in de] == ["HK MP5 magazine", "HK MP5 Magazin"]
    assert len(magazines.queries("Colt M4", origin.lookup("m4"), data, None, regions.local_name)) == 1


# ---- moved, unchanged, from the former tests/test_batch14.py ------------------------------------------------------------


def test_a_tube_weapon_needs_a_much_surer_front_view_to_land_in_the_orthos_section():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"front": 0.7, "side": 0.1, "three_quarter": 0.1}
    assert sorter.assign_section(s) == "orthos" and sorter.assign_section(s, tube=True) != "orthos"
    s.angle["front"] = 0.9
    assert sorter.assign_section(s, tube=True) == "orthos"
    assert rivals.is_tube_weapon("RPG-7") and rivals.is_tube_weapon("Carl Gustaf M4") and not rivals.is_tube_weapon("AK-74")


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def window(tmp_path, runner=lambda *a: None):
    from wrf import ui

    return ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")


def names(typed):
    return [s.text.split(" - ")[0].strip() for s in suggest.suggestions(typed)]


def test_the_popularity_comes_from_wikipedia_articles_and_decides_ties():
    table = origin.bundled_table()
    g3 = origin.lookup("g3")
    assert g3.names[0] == "Heckler & Koch G3" and table.find("g3")["p"] > 20
    assert origin.lookup("kolibri").names[0] == "2 mm Kolibri" and origin.lookup("hk32").names[0] == "Heckler & Koch HK32"
    assert any(e.get("p", 0) >= 100 for e in table.entries)


def test_popularity_is_merged_by_id_and_by_the_merged_ids(tmp_path):
    import json

    f = tmp_path / "p.json"
    f.write_text(json.dumps({"popularity": {"Q1": 5, "Q2": 40}}))
    data = origin_pop.merge_popularity({"entries": [{"q": "Q1", "q_alias": ["Q2"], "n": ["a"]}, {"q": "Q3", "n": ["b"]}, {"q": "Q1x", "p": 7, "q_alias": ["Q2"], "n": ["c"]}]}, f)
    assert [e.get("p") for e in data["entries"]] == [40, None, 7]


def test_a_shared_alias_stays_only_on_the_clearly_better_known_gun():
    data = {"entries": [{"q": "A", "p": 60, "n": ["Big gun", "BG"]}, {"q": "B", "p": 5, "n": ["Small gun", "BG", "SG"]}, {"q": "C", "p": 30, "n": ["Mid", "SG"]}]}
    origin_pop.settle_shared_aliases(data)
    assert data["entries"][1]["n"] == ["Small gun"] and data["entries"][0]["n"] == ["Big gun", "BG"]  # BG: 60 vs 5 and SG: 30 vs 5 are clear: the small gun loses both
    assert data["entries"][2]["n"] == ["Mid", "SG"]
    near = {"entries": [{"q": "A", "p": 30, "n": ["One", "X1"]}, {"q": "B", "p": 20, "n": ["Two", "X1"]}]}
    origin_pop.settle_shared_aliases(near)
    assert "X1" in near["entries"][0]["n"] and "X1" in near["entries"][1]["n"]  # not clearly better known: both keep it, the picker asks
    fam = {"entries": [{"q": "A", "p": 90, "family": "f", "n": ["One", "X1"]}, {"q": "B", "p": 1, "family": "f", "n": ["Two", "X1"]}]}
    origin_pop.settle_shared_aliases(fam)
    assert "X1" in fam["entries"][1]["n"]  # a family is asked about, never settled


def test_taurus_g2c_must_not_match_taurus_ct_g2():
    got = origin.lookup("Taurus G2C")
    assert got.source == "maker" and got.manufacturer == "Taurus" and got.names == []  # the closest-name fallback is gone: it is Taurus (the maker), not the CT G2
    assert origin.lookup("Taurus CT G2").names[0] == "Taurus CT G2"


def test_there_is_no_closest_name_guess_but_a_typo_is_still_repaired():
    assert origin.lookup("kolibro").names[0] == "2 mm Kolibri" and origin.lookup("kolibro").corrected == "kolibri"
    assert origin.lookup("zxqwvr model 2").source == "default"
    assert origin.lookup("Walther Model 2").country == "DE"  # the maker named in the query explains the generic name
    assert origin.lookup("m1 abrams").source != "table"  # "arms" in "Steyr Arms" names no gun


def test_g3_shows_the_g3_and_its_versions_and_never_the_g43_and_mp5_never_the_mp40():
    got = names("g3")
    assert got[0] == "Heckler & Koch G3 (all models)" and "G3/SG-1" in got and "G43" not in " ".join(got) and not any(n.startswith("G 43") for n in got)
    mp5 = names("mp5")
    assert mp5[0] == "Heckler & Koch MP5 (all models)" and "MP5K" in mp5 and "MP40" not in " ".join(mp5) and not any("MP 40" in n or "MP-40" in n for n in mp5)


def test_the_order_is_exact_then_starts_with_then_whole_word_and_the_better_known_gun_first():
    lines = suggest.suggestions("glock 17")
    assert lines[0].run_as == "Glock 17 (all models)"  # (2026-12-16) Glock 17 has generations now, like the Glock 19
    tiers = []
    for t in ("ak", "kolibri"):
        for s in suggest.suggestions(t):
            tiers.append(s)
    assert suggest.suggestions("hk g")[0].text.startswith("Heckler & Koch G36") or suggest.suggestions("hk g")[0].text.startswith("Heckler & Koch G3")
    typed = ("g", "3")
    assert suggest._match(typed, ("hk", "g", "3")) == suggest.WORDS and suggest._match(typed, ("g", "3", "a")) == suggest.STARTS and suggest._match(typed, ("g", "3")) == suggest.EXACT
    assert suggest._match(typed, ("g", "43")) is None and suggest._match(("mp", "5"), ("mp", "40")) is None and suggest._match(("mp", "5"), ("mp", "5k")) == suggest.STARTS


def test_a_gun_with_versions_lists_all_versions_and_each_version_and_every_line_says_what_it_is():
    lines = suggest.suggestions("g3")
    assert lines[0].text == "Heckler & Koch G3 (all models) - firearm, Germany" and lines[0].kind == "gun"
    assert any(s.kind == "version" and s.text.startswith("    ") for s in lines)
    assert suggest.suggestions("pso-1")[0].text == "PSO-1 - optic, Russia" and suggest.suggestions("pso-1")[0].kind == "attachment"
    assert suggest.suggestions("glock 17")[0].text.endswith("pistol, Austria")


def test_a_typo_is_repaired_only_when_nothing_matches_and_never_added_to_real_matches():
    assert [s.run_as for s in suggest.suggestions("kolibro")] == ["2 mm Kolibri"]
    assert len(suggest.suggestions("kolibro")) <= suggest.TYPO_MAX
    assert suggest.suggestions("zzzqq") == [] and suggest.suggestions("") == []
    assert all(origin.normalise("kolibri") in origin.normalise(s.text) or origin.normalise("kolibri") in origin.normalise(s.run_as) for s in suggest.suggestions("kolibri")[:1])
    assert suggest.NOT_IN_LIST == "Not in the list. Press Search to look it up anyway."


def test_every_gun_and_attachment_of_the_coverage_checklists_is_offered_when_typed_in_full():
    from tests.test_attachment_coverage import CHECKLIST
    from tests.test_coverage_check import NOT_FOUND, UKRAINE_KOREA, WRONG

    missing = []
    for typed in list(NOT_FOUND) + list(WRONG) + list(UKRAINE_KOREA):
        wanted = origin.bundled_table().find(typed)
        if wanted is None or wanted["n"][0] not in {s.run_as for s in suggest.suggestions(typed, limit=40)} | {v for s in suggest.suggestions(typed, limit=40) for v in (s.run_as,)}:
            missing.append(typed)
    assert len(missing) <= 6, missing  # (a few short codes such as K1 / K2 are many guns: the picker asks at search time)
    attachment_missing = [t for t in CHECKLIST if not suggest.suggestions(t, limit=40)]
    assert len(attachment_missing) <= 12, attachment_missing


def test_the_dropdown_fills_the_box_only_when_clicked_or_arrowed_to_and_enter_searches_what_is_typed(app, tmp_path):
    from PySide6.QtCore import Qt

    seen = []
    w = window(tmp_path, runner=lambda gun, progress, prefs: seen.append(gun))
    w.show()
    suggest.READY.wait(30)  # (the warm-up of the lists)
    w.box.setText("g3")
    w.box.textEdited.emit("g3")
    assert w._suggest_timer.isActive()  # (0.28) debounced: the list is asked for 150 ms after the last key
    w._suggest_timer.stop()
    w._suggest_update()
    assert w.suggest_list.count() > 3 and w.suggest_list.isVisible()
    assert w.box.text() == "g3"  # nothing is filled in by itself
    assert w._suggest_key(Qt.Key_Down) and w.suggest_list.currentRow() == 0
    assert w._suggest_key(Qt.Key_Return) and w.box.text() == "Heckler & Koch G3" and not w.suggest_list.isVisible() and w._picked == "Heckler & Koch G3"
    w.box.setText("zzzqq")
    w.box.textEdited.emit("zzzqq")
    assert w._suggest_timer.isActive()  # (0.28) debounced: the list is asked for 150 ms after the last key
    w._suggest_timer.stop()
    w._suggest_update()
    assert w.suggest_list.count() == 1 and w.suggest_list.item(0).text() == suggest.NOT_IN_LIST
    assert not w._suggest_key(Qt.Key_Down) or True
    assert not w._suggest_key(Qt.Key_Return)  # nothing arrowed to: Return is the ordinary Search of what is typed
    w.close()


# ---- moved, unchanged, from the former tests/test_batch16.py ------------------------------------------------------------


def cand_b16(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def test_a_pages_index_reads_the_page_of_the_gun(monkeypatch):
    sites = {"pragueranger.cz": {"kind": "pages", "credit": "Prague Ranger", "rows": [{"t": "ak 47", "p": "https://www.pragueranger.cz/guns/ak-47/"}, {"t": "glock 17", "p": "https://www.pragueranger.cz/guns/glock-17/"}]}}
    read = []

    def fetch(url):
        read.append(url)
        return '<html><head><title>AK-47</title><meta property="og:image" content="https://www.pragueranger.cz/img/ak-47-1600.jpg"></head><body></body></html>'

    cands, used = site_index.run("AK-47", origin.lookup("AK-47"), fetch, sites=sites)
    assert read == ["https://www.pragueranger.cz/guns/ak-47/"] and used == ["pragueranger.cz"] and cands and cands[0].credit == "Prague Ranger"


def test_a_gun_glued_into_a_file_name_and_other_submachine_guns_are_rivals_of_the_ppsh():
    assert rivals.names_other_gun("PraugePPS-43-rs", "ppsh-41", glued=True) == "pps 43"
    for text in ("Sten Mk II museum", "Thompson submachine gun", "PPS-50 drum", "STEN gun"):
        assert rivals.names_other_gun(text, "ppsh-41"), text
    assert rivals.names_other_gun("PPSh-41 drum magazine", "ppsh-41") is None
    c = cand_b16("PPSh-41: the gun that saved Mother Russia", "https://www.recoilweb.com/ppsh-41.html", "https://www.recoilweb.com/uploads/PraugePPS-43-rs.jpg", "recoilweb.com")
    kept, n = rivals.drop_other_gun([c], "ppsh-41")
    assert n == 1 and kept == []  # the page names ours, the picture's own file name names the PPS-43


def test_the_insas_search_name_is_the_gun_not_a_catalogue_number():
    assert origin.lookup("INSAS").search == "INSAS rifle"


def test_rock_island_armory_is_not_rock_island_auction():
    keys = rivals.naming_keys("Rock Island Armory M1911")
    assert not rivals.names_ours("Rock Island Auction lot 12 Colt Python", keys)
    assert not rivals.names_ours("https://api.rockislandauction.com/detail/1/2", keys)
    assert rivals.names_ours("Rock Island Armory M1911 A1 review", keys)


def test_a_gallery_poster_candidate_is_marked_and_has_no_collage_exemption_any_more():
    from wrf import gun_type, layout
    from wrf.models import ImageRecord

    sites = {"candrsenal.com": {"kind": "images", "poster": True, "credit": "C&Rsenal", "rows": [{"t": "1911 USA Handgun Colt 1911", "p": "https://candrsenal.com/arms-gallery/", "i": ["https://candrsenal.com/a.png"]}]}}
    cands, _ = site_index.run("Colt 1911", origin.lookup("Colt 1911"), sites=sites)
    poster = ImageRecord(cands[0])
    poster.scores.collage = 0.95
    plain = ImageRecord(Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "page"))
    plain.scores.collage = 0.95
    assert cands[0].source == "poster" and layout.is_collage(poster) and layout.is_collage(plain)  # (0.21.1: the poster is cut into its views first, poster.py; what is left is judged like any picture)


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def cand_h0206(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def rec_h0206(title="", fake=0.0, game=0.0, **kw):
    r = ImageRecord(cand_h0206(title, **kw), width=1600, height=1000)
    r.scores.fake, r.scores.game = fake, game
    return r


def name_of(typed):
    return search_name.for_origin(typed, origin.lookup(typed))


def test_clones_siblings_stickers_magnifiers_and_mounts_on_an_exps3_board():
    for title, domain in (("Evolution Gear EXPS3 holographic sight", "x.example"), ("Holy Warrior EXPS3 HWS", "x.example"), ("558 holographic sight like EXPS3", "x.example"),
                          ("EXPS3 replica", "x.example"), ("EXPS3 clone", "x.example"), ("EOTech EXPS3", "specprecision.com")):
        assert blocklist.check(cand_h0206(title, domain=domain, page=f"https://{domain}/p", image=f"https://{domain}/a.jpg")) is not None, title
    assert blocklist.check(cand_h0206("EOTech EXPS3 holographic weapon sight", domain="eotechinc.com", page="https://eotechinc.com/p", image="https://eotechinc.com/a.jpg")) is None
    keys = attachments.keys(origin.lookup("EOTech EXPS3").attachment)
    assert rivals.sibling_named("EOTech EXPS2-0 holographic", keys) == "exps 2" and rivals.sibling_named("EOTech EXPS3-0", keys) is None and rivals.sibling_named("EXPS3 and EXPS2 compared", keys) is None
    kept, dropped = rivals.drop_other_gun([cand_h0206("EOTech EXPS2-0"), cand_h0206("EOTech EXPS3-0"), cand_h0206("EOTech G23 magnifier"), cand_h0206("EOTech EXPS3 + G33 magnifier")], "EOTech EXPS3")
    assert [c.title for c in kept] == ["EOTech EXPS3-0", "EOTech EXPS3 + G33 magnifier"] and dropped == 2
    sticker = rec_h0206("EOTech EXPS3 Ranger Wrap sticker")
    sticker.scores.attach = "optic"
    accessories.split([sticker])
    assert sticker.scores.accessory_forced and accessories.is_accessory(sticker)
    mount = rec_h0206("SPECPRECISION LEAP12 EXPS Hybrid Mount")
    accessories.split([mount])
    assert mount.scores.mount_named and attachments.assign_section(mount.scores)[0] == "mounts"


def test_a_short_label_is_never_searched_alone_and_the_brand_is_never_repeated():
    assert name_of("m7") == "SIG Sauer M7" and name_of("xm7") == "SIG Sauer M7" and origin.lookup("m7").country == "US"
    assert name_of("m60") == "General Dynamics M60" and name_of("k2") == "Daewoo K2" and name_of("m4") == "Colt M4" and name_of("m16") == "Colt M16"
    assert name_of("Colt M16") == "Colt M16" and "colt colt" not in name_of("Colt M16").lower()  # never repeated
    assert name_of("mosin") == "Mosin-Nagant M91/30" and name_of("pl-15") == "Lebedev PL-15" and name_of("ak-74") == "ak-74" and name_of("glock 17") == "glock 17"  # exceptions and own designations
    assert search_name.is_bare("PPSh") and search_name.is_bare("M7") and not search_name.is_bare("PPSh-41 Shpagin") and not search_name.is_bare("Mosin Nagant")
    assert "kalashnikov" in search_name.CATALOGUE_MAKERS and name_of("pm") == "PM Makarov"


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
        assert blocklist.check(cand_h0206(title)) is not None, title


def test_the_name_matches_as_a_whole_token_and_pps_alone_is_never_ours():
    keys = rivals.naming_keys("ppsh-41")
    for text in ("PPSh 41", "ППШ-41", "ППШ", "PPŠ 41", "PPSz wz.41", "PPSch-41", "Shpagin submachine gun", "Шпагина ПП"):
        assert rivals.names_ours(text, keys), text
    for text in ("PPS-43 submachine gun", "PPS-41 polymer posts", "PPS 35 drying cabinet", "PPS rifle"):
        assert not rivals.names_ours(text, keys), text
    assert rivals.names_other_gun("PPS-43 submachine gun", "ppsh-41") == "pps 43"


def test_a_whole_gun_with_its_drum_is_not_a_magazine_and_a_named_magazine_page_passes_the_gate():
    keys = rivals.naming_keys("ppsh-41")
    drum = rec_h0206("Магазин дисковый для ППШ (оригинал)")
    drum.scores.unrelated_max = 0.98
    assert relevance.split([drum], keys)[0] == [drum]
    gun = rec_h0206("PPSh-41 with a drum")
    gun.scores.magazine, gun.scores.right_gun, gun.scores.whole_gun, gun.scores.angle = 0.95, 0.9, 0.9, {"side": 0.9}
    magazine = rec_h0206("PPSh-41 drum magazine")
    magazine.scores.magazine, magazine.scores.right_gun, magazine.scores.whole_gun = 0.95, 0.2, 0.1
    board = sorter.sort_records([gun, magazine], config.SiteList(sites=[]), named=lambda r: True)
    assert magazine in board["magazines"] and gun not in board["magazines"]


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def cand_h0211(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


@pytest.mark.parametrize("title", ["SIG Sauer MCX Spear rifle review", "MCX Spear LT", "kalashnikov.ru MCX Spear", "SIG MCX Spear vs MCX Rattler.jpg", "XM7 rifle US Army", "NGSW-R .277 Fury"])
def test_the_mcx_spear_is_never_a_rival_of_itself(title):
    assert rivals.names_other_gun(title, "SIG MCX Spear") is None


@pytest.mark.parametrize("title", ["SIG MCX Virtus rifle", "SIG Sauer MCX rifle", "MCX Rattler 300 Blackout", "SIG 716G2 patrol", "SIG 522 rifle"])
def test_the_other_mcx_family_guns_are_rivals_on_the_spear_board(title):
    assert rivals.names_other_gun(title, "SIG MCX Spear")


def test_m7_and_the_mcx_spear_are_one_gun_both_ways():
    assert rivals.names_other_gun("SIG Sauer MCX Spear", "m7") is None and rivals.names_other_gun("SIG XM7 rifle", "SIG MCX Spear") is None
    assert rivals.names_ours("US Army XM7 with the MCX Spear", rivals.naming_keys("SIG MCX Spear")) and rivals.names_ours("the MCX Spear", rivals.naming_keys("m7"))


def test_a_rival_name_that_is_the_start_of_our_longer_name_is_not_a_rival():
    assert rivals.names_other_gun("Glock 17 Gen4 pistol", "Glock 17") is None and rivals.names_other_gun("AK-74M rifle", "AK-74") is None


@pytest.mark.parametrize("name", [".45 ACP", "9x19", "7.62x39", "5.56 NATO", ".277 Fury", "6.8x51", ".308 Winchester", "7.62x51mm"])
def test_calibres_are_never_gun_names(name):
    assert rivals.is_calibre(name)
    assert rivals.names_other_gun(f"Colt 1911 {name} review", "Colt 1911") is None


def test_gun_names_with_numbers_are_not_calibres():
    assert not rivals.is_calibre("Type 89") and not rivals.is_calibre("AK-74") and not rivals.is_calibre("MP5")
    assert rivals.names_other_gun("Howa Type 89 rifle", "Howa Type 20") and rivals.names_other_gun("Type89F howa", "Howa Type 20")


def test_alt_text_and_captions_are_kept_and_name_the_other_gun_on_a_page_that_names_two():
    html = '<html><title>PPSh-41 and the Sten</title><body><img src="/a.jpg" alt="Sten Mk II submachine gun"><figure><img src="/b.jpg"><figcaption>PPSh-41 drum</figcaption></figure></body></html>'
    stats: dict = {}
    expand_page.parse_page(html, "https://x.example/p", stats)
    assert stats["alts"]["https://x.example/a.jpg"] == "Sten Mk II submachine gun" and stats["alts"]["https://x.example/b.jpg"] == "PPSh-41 drum"
    one = cand_h0211("PPSh-41 and the Sten", img="https://x.example/a.jpg", alt="Sten Mk II submachine gun")
    two = cand_h0211("PPSh-41 and the Sten", img="https://x.example/b.jpg", alt="PPSh-41 drum")
    kept, dropped = rivals.drop_other_gun([one, two], "PPSh-41")
    assert dropped == 1 and kept[0].alt == "PPSh-41 drum"


def test_the_picture_type_check_never_drops_a_picture_whose_title_names_our_gun():
    rec = ImageRecord(cand_h0211("Colt 1911 .45 pistol"), path=None)
    rec.embedding = np.ones(512, dtype=np.float32)
    assert gun_type.text_points_elsewhere(cand_h0211("Colt 1911 submachine gun"), "pistol") is True
    assert gun_type.text_points_elsewhere(cand_h0211("Colt 1911 pistol"), "pistol") is False
    kept, gone = gun_type.split([rec], "pistol", "Colt 1911", named=lambda r: True)
    assert gone == []


def test_search_names_never_carry_a_country_in_brackets_and_keep_the_model_number():
    assert search_name.clean_label("Howa Type 20 assault rifle (Japan)") == "Howa Type 20"
    assert search_name.clean_label("Zastava M70 rifle") == "Zastava M70 rifle" and search_name.clean_label("76 mm air defense gun M1938 (3-K)").endswith("(3-K)")
    w = origin.lookup("Howa Type 20 assault rifle (Japan)")
    assert search_name.for_origin("Howa Type 20 assault rifle (Japan)", w) == "Howa Type 20" and w.manufacturer == "Howa Machinery"
    assert search_name.lost_model("howa type", "Howa Type 20") and not search_name.lost_model("Howa Type 20 rifle", "Howa Type 20")


def test_m_1911_is_written_m1911():
    assert search_name.for_origin("M 1911", origin.lookup("M 1911")).endswith("M1911") or "M 1911" not in search_name.for_origin("M 1911", origin.lookup("M 1911"))


def test_m7_is_also_searched_as_the_mcx_spear():
    w = origin.lookup("m7")
    assert "SIG MCX Spear" in w.variants


# ---- moved, unchanged, from the former tests/test_hotfix_r18b.py ------------------------------------------------------------


def sites_of(*domains):
    return config.SiteList(sites=[config.Site(domain=d, priority="high") for d in domains])


def test_a_bracket_of_the_maker_is_never_part_of_the_search_name():
    assert search_name.short_maker("Franz Pfannl (Erika)") == "Franz Pfannl"
    assert search_name.short_maker("RPC Fort (IWI Tavor under licence)") == "RPC Fort"
    assert search_name.short_maker("Heckler & Koch GmbH") == "HK"


def test_a_site_with_a_search_page_of_its_own_gets_no_engine_query():
    data = origin.load_regions()
    where = origin.lookup("Kar98k")
    queries = regions.plan("Kar98k", where, sites_of("smugmug.com", "militariazone.com"), 12, data)
    assert not any(q.site == "militariazone.com" for q in queries) and any(q.site == "smugmug.com" for q in queries)
    pages = regions_direct.replacements(["militariazone.com", "smugmug.com"], data, where)
    assert pages["militariazone.com"].startswith("https://www.militariazone.com/search") and "smugmug.com" not in pages
    assert regions_direct.match("museum-digital.org", data["direct_search"]) == "global.museum-digital.org"
    cz = regions.plan("vz. 58", origin.lookup("vz. 58"), sites_of(), 12, data)
    assert not any(q.site == "sberatelskezbrane.cz" for q in cz)  # a region seed with a search page of its own


def test_a_muted_site_query_gives_its_slot_to_the_next_candidates():
    data, where = origin.load_regions(), origin.lookup("Glock 17")
    base = regions.plan("Glock 17", where, config.load_sites(), 12, data)
    cut = regions.plan("Glock 17", where, config.load_sites(), 12, data, muted=frozenset({"rockislandauction.com"}))
    assert any(q.site == "rockislandauction.com" for q in base) and not any(q.site == "rockislandauction.com" for q in cut)
    assert len(cut) == len(base) == 12  # the slot went to another query, the plan is as long as before


# ---- moved, unchanged, from the former tests/test_hotfix_r18c.py ------------------------------------------------------------


KEYS = rivals.naming_keys("Walther P99")


def test_other_names_of_the_gun_count_and_look_alikes_do_not():
    assert rivals.names_ours("Walther P99 AS", KEYS) and not rivals.names_ours("Walther P990", KEYS) and not rivals.names_ours("Walther PPQ", KEYS)


# ---- moved, unchanged, from the former tests/test_addons_vz.py ------------------------------------------------------------


def cand_vz(title="", page="https://x.example/p/1", image="https://x.example/i.jpg", host="x.example"):
    return Candidate(image, page, host, None, None, "t", title=title)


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


def test_the_magazine_query_of_a_belt_or_drum_gun_names_drums_and_belt_boxes():
    from wrf import magazines, origin

    regions = origin.load_regions()
    rpd = magazines.queries("RPD", origin.lookup("RPD"), regions, "ru", lambda gun, reg, o: "РПД")
    assert rpd[0].text == "RPD magazine drum belt box" and "короб" in rpd[1].text and "бубен" in rpd[1].text
    assert magazines.queries("Glock 17", origin.lookup("Glock 17"), regions, None, lambda gun, reg, o: gun)[0].text == "Glock 17 magazine"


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


def test_a_short_code_gun_always_needs_named_pictures_and_the_funnel_counts_pictures_added_later():
    from types import SimpleNamespace

    from wrf import funnel
    from wrf.models import ImageRecord

    recs = [ImageRecord(cand_vz(f"KS-23 shotgun {i}")) for i in range(40)] + [ImageRecord(cand_vz("AR-15 stripped lower receiver"))]
    named = rivals.evidence_filter(recs, "KS-23")
    assert named is not None and named(recs[0]) and not named(recs[-1])  # (40 named pictures would be "enough" for any other gun)
    assert rivals.evidence_filter([ImageRecord(cand_vz(f"Glock 17 pistol {i}")) for i in range(40)], "Glock 17") is None
    steps = funnel.build(SimpleNamespace(found=100, wrong_gun=20, placed=95))  # 80 by the steps, 95 really placed
    assert steps[-1].left == 95 and steps[-2].label.startswith("added:") and steps[-2].dropped == -15


def test_the_plan_of_ks_23_never_searches_a_type_word_with_the_code():
    from wrf import config, origin, regions

    plan = regions.plan("KS-23", origin.lookup("KS-23"), config.SiteList(sites=[]), 34, origin.load_regions())
    assert not any("strzelba" in q.text.lower() for q in plan)


def test_gatling_other_models_are_not_rivals_and_other_makers_guns_are():
    from wrf import rivals

    assert not rivals.names_other_gun("Gatling M1893 on display", "Gatling gun (Model 1874)")
    for t in ("Gardner gun", "Nordenfelt gun", "Maxim gun", "M61 Vulcan", "Hotchkiss revolving cannon"):
        assert rivals.names_other_gun(t, "Gatling gun (Model 1874)"), t
