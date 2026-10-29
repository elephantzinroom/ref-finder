"""Wear / condition search: parsing the query in many languages, the planned queries, the sorter's wear section and the file names."""

import pytest

from wrf import condition, config, export, origin, sorter
from wrf.models import Candidate, ImageRecord, Scores


@pytest.mark.parametrize("query, gun, conds", [
    ("AR-15 oil", "AR-15", ("oil",)),
    ("AK-74 rust", "AK-74", ("rust",)),
    ("AK-74 ржавчина", "AK-74", ("rust",)),
    ("АК-74 смазка", "АК-74", ("oil",)),
    ("AK-74 нагар", "AK-74", ("carbon",)),
    ("MG 42 Öl", "MG 42", ("oil",)),
    ("MG 42 Schmauch", "MG 42", ("carbon",)),
    ("MG 42 Rost", "MG 42", ("rust",)),
    ("vz. 58 rez", "vz. 58", ("rust",)),
    ("Mauser C96 zardzewiała", "Mauser C96", ("rust",)),
    ("Beretta 92 usura", "Beretta 92", ("finish_wear",)),
    ("Luger P08 bluing worn", "Luger P08", ("bluing_worn",)),
    ("Colt 1911 holster wear", "Colt 1911", ("holster_wear",)),
    ("SIG P226 cerakote chipping", "SIG P226", ("cerakote_chip",)),
    ("AR-15 carbon fouling", "AR-15", ("carbon",)),
    ("M16 oil grease", "M16", ("oil", "grease")),
    ("Python scratches pitting", "Python", ("scratches", "pitting")),
    ("Glock 17 dirty", "Glock 17", ("dirty",)),
])
def test_condition_words_in_many_languages_are_split_off_the_gun_name(query, gun, conds):
    p = condition.parse(query)
    assert p.gun == gun and p.conditions == conds


@pytest.mark.parametrize("query", ["gun oil", "firearm rust", "rifle dirty", "oil", "枪油", "оружие ржавчина", "Waffe Rost"])
def test_a_condition_alone_means_any_gun(query):
    p = condition.parse(query)
    assert p.any_gun and p.conditions and condition.gun_label(p) == "gun"


@pytest.mark.parametrize("query", ["Glock 17", "Glock 17 Gen 4", "Stgw 57", "AK-74", "Carbon 15", "Mosin-Nagant M91/30", "Glock 17 for sale",
                                   "Heckler & Koch G3", "Sig Sauer P226", "МП-40", ""])
def test_a_query_without_condition_words_is_untouched(query):
    p = condition.parse(query)
    assert p.conditions == () and p.gun == query.strip()


def test_every_condition_has_clip_prompts_owner_phrases_and_words_in_the_main_languages():
    d = condition.data()
    for key in condition.keys():
        assert len(d["clip"][key]) >= 3 and d["owners"]["en"][key] and d["labels"][key]
        for lang in ("en", "ru", "de", "cs", "pl", "fr", "it", "es"):
            assert d["words"][lang].get(key), (lang, key)
    assert set(d["words"]) >= {"en", "ru", "de", "cs", "pl", "fr", "it", "es", "pt", "uk", "hr", "sr", "bg", "ro", "hu", "sv", "fi", "tr",
                               "zh", "ja", "ko", "he", "ka", "hy", "az"}


def _plan(query, budget=12):
    p = condition.parse(query)
    return p, condition.plan(p.gun, origin.lookup(p.gun or "gun"), config.SiteList(), budget, origin.load_regions(), p.conditions)


def test_a_condition_search_combines_the_gun_with_owner_words_and_never_exceeds_the_budget():
    p, qs = _plan("AR-15 oil")
    texts = [q.text for q in qs]
    assert len(qs) <= 12 and texts[0] == "AR-15"
    assert "AR-15 wet bolt carrier" in texts and any("range report" in t for t in texts) and any("torture test" in t for t in texts)
    assert any("used" in t for t in texts)  # surplus / used guns
    assert sum(1 for q in qs if q.kind == "condition") >= len(qs) // 2  # most queries are condition queries
    assert len({(q.text.lower(), q.site) for q in qs}) == len(qs)


def test_regional_condition_queries_use_the_languages_own_words_and_the_guns_local_name():
    p, qs = _plan("AK-74 rust", budget=30)
    ru = [q.text for q in qs if q.region == "ru"]
    assert ru and all(("ржав" in t or "отчёт" in t or "тест" in t or "чистка" in t or "б/у" in t) for t in ru)
    assert any(q.text.startswith("АК-74") for q in qs if q.region == "ru") or any(q.text.startswith("АК74") for q in qs if q.region == "ru")
    dach = [q.text for q in _plan("AR-15 oil", budget=30)[1] if q.region == "dach"]
    assert any("öl" in t for t in dach)


def test_a_condition_alone_searches_with_a_generic_noun_in_each_language():
    p, qs = _plan("gun oil", budget=30)
    assert qs[0].text.startswith("gun ") and not any(q.kind == "plain" for q in qs)
    assert any(q.text.startswith("Waffe") for q in qs) and any(q.text.startswith("оружие") for q in qs)


def _rec(domain, cond=None, worn=0.0, closeup=0.0, name="x"):
    sc = Scores(right_gun=0.9, angle={"side": 0.9, "front": 0.0, "rear": 0.0, "top": 0.0, "three_quarter": 0.0}, closeup=closeup, worn=worn)
    sc.condition = cond or {}
    r = ImageRecord(candidate=Candidate(f"https://{domain}/{name}.jpg", f"https://{domain}/", domain, 2000, 1500, "x"), path=f"{name}.jpg")
    r.width, r.height, r.scores = 2000, 1500, sc
    return r


def test_pictures_showing_a_condition_go_to_wear_with_the_asked_condition_first():
    recs = [_rec("a.example", {"rust": 0.9, "oil": 0.1}, name="rusty"), _rec("b.example", {"oil": 0.8, "rust": 0.2}, name="oily"),
            _rec("c.example", {"oil": 0.7}, closeup=0.9, name="oily-closeup"), _rec("d.example", {"oil": 0.1}, name="plain"),
            _rec("e.example", {}, name="none")]
    board = sorter.sort_records(recs, config.SiteList(), asked=("oil",))
    wear = board["wear"]
    assert [r.placement.label for r in wear] == ["oil", "oil", "rust"]  # the asked condition first, then the others
    assert wear[0].path == "oily.jpg" and wear[1].path == "oily-closeup.jpg"  # a close-up that shows oil still counts as wear
    assert {r.path for r in board["side"]} == {"plain.jpg", "none.jpg"}
    assert [r.placement.rank for r in wear] == [1, 2, 3]


def test_without_a_condition_in_the_query_the_sections_are_exactly_as_before():
    recs = [_rec("a.example", {"rust": 0.9}, name="rusty"), _rec("b.example", {}, worn=0.9, closeup=0.4, name="worn")]
    board = sorter.sort_records(recs, config.SiteList())
    assert [r.path for r in board["wear"]] == ["worn.jpg"] and all(r.placement.label == "" for r in board["wear"])
    assert [r.path for r in board["side"]] == ["rusty.jpg"]


def test_auction_pictures_rank_up_in_the_wear_section():
    plain = _rec("forum.example", {"rust": 0.80}, name="forum")
    auction = _rec("rockislandauction.com", {"rust": 0.80}, name="auction")
    board = sorter.sort_records([plain, auction], config.SiteList(), asked=("rust",))
    assert [r.path for r in board["wear"]] == ["auction.jpg", "forum.jpg"]


def test_file_names_carry_the_condition_label(tmp_path):
    from pathlib import Path

    assert export.file_name(3, "a.example", Path("x.jpg"), "rust") == "03_rust_a.example.jpg"
    assert export.file_name(3, "a.example", Path("x.jpg")) == "03_a.example.jpg"
    assert "label" in export.CSV_COLUMNS


def test_the_asked_condition_wins_the_label_when_it_clears_the_bar_even_if_another_scores_higher():
    s = Scores(right_gun=0.9)
    s.condition = {"rust": 0.7, "dirty": 0.9}
    assert sorter.condition_label(s, ("rust",)) == "rust" and sorter.condition_label(s) == "dirty"
    s.condition = {"rust": 0.3, "dirty": 0.9}
    assert sorter.condition_label(s, ("rust",)) == "dirty"  # the asked one is too weak: the picture shows something else
