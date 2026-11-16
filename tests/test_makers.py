"""D1: the makers table: an unknown model of a known maker still gets the maker's country; blank / air makers are blocked correctly."""

import json

from wrf import blocklist, makers, origin
from wrf.models import Candidate
from wrf import funnel
from wrf.report import RunReport
from wrf.ui_text import summary


def test_a_model_the_table_does_not_know_is_routed_by_its_maker():
    for typed, country in [("Taurus G2C", "BR"), ("Canik TP9", "TR"), ("Sarsılmaz SAR9", "TR"), ("Tisaş Zigana", "TR"), ("Glock 43X", "AT"), ("FN 503", "BE"),
                           ("Zastava M70", "RS"), ("IWI Tavor X95", "IL"), ("Denel NTW-20", "ZA"), ("POF Wah rifle", "PK"), ("HS Produkt XD", "HR")]:
        got = origin.lookup(typed)
        assert got.country == country, (typed, got.country)
    got = origin.lookup("Taurus G2C")
    assert got.source == "maker" and got.manufacturer == "Taurus"  # not in the gun table: the maker decided


def test_maker_matching_rules():
    assert makers.find("Canik TP9")[0].name == "Canik" and makers.find("Canik TP9")[1]
    assert makers.find("my Canik TP9") is None  # the maker must be the START of the query
    assert makers.find("FN") is None and makers.find("FN 509")[0].country == "BE"  # a short code needs a model after it
    assert makers.find("MKE") is None and makers.find("MKE MPT-76")[0].country == "TR"
    assert makers.find("Arsenal SLR") is None  # ambiguous (Bulgaria / Italy): never a maker match
    assert makers.find("Ekol Voltran") is None  # a replica-only maker is not a source of real-gun pictures


def test_replica_only_makers_are_blocked_by_name_and_mixed_makers_only_with_blank_or_air_words():
    bl = blocklist.load()

    def reason(title):
        return blocklist.check(Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title), bl)

    for title in ["Ekol Voltran", "Zoraki 917 blank pistol", "Kuzey Arms 911", "Kimar Beretta 92 blank"]:
        assert reason(title) is not None, title
    for title in ["Hatsan Escort shotgun", "Retay Gordion 12 gauge", "Girsan MC 28 SA pistol", "Canik TP9 SF", "Tisas Zigana F"]:
        assert reason(title) is None, title  # real guns of makers that also sell air or blank guns
    for title in ["Hatsan Escort air rifle", "Hatsan 125 .177 pellet", "Retay Mod. 17 blank firing pistol", "Retay kurusıkı tabanca", "Hatsan havalı tüfek"]:
        assert reason(title) is not None, title


def test_turkish_models_are_recognised_and_the_origin_is_explained():
    turkish = [e for e in origin.bundled_table().entries if "TR" in (e.get("c") or []) or "TR" in (e.get("mc") or [])]
    assert len(turkish) >= 40  # 27 from Wikidata + 13 added by hand
    r = RunReport(gun="Taurus G2C", out_dir=__import__("pathlib").Path("."), sections={"side": 3}, origin_source="maker", origin_note="from maker Taurus (BR)", bloc="western")
    assert "Origin from maker Taurus (BR)." in summary(r) and "from maker Taurus" in funnel.origin_line(r)
    assert funnel.origin_line(RunReport(gun="x", out_dir=__import__("pathlib").Path("."))) == ""


def test_the_table_is_built_from_the_origins_and_every_hand_entry_has_a_note():
    data = json.load(open(makers.DATA, encoding="utf-8"))["makers"]
    assert len(data) > 300 and all(m["country"] and m["name"] for m in data)
    hand = json.load(open(makers.DATA.with_name("makers_hand.json"), encoding="utf-8"))["makers"]
    assert all(m["v"] for m in hand) and {m["kind"] for m in hand} == {"firearms", "mixed", "replica"}
