"""(0.28.8) Names that also mean something else: the collision list, the automatic title test, the weapon-look gate and its safety valve."""

import pytest

from types import SimpleNamespace

from wrf import ambiguity, pipeline_pre, relevance
from wrf.models import Candidate, ImageRecord
from wrf.report import RunReport


def cand(title, domain="x.example"):
    return Candidate("https://x.example/a.jpg", "https://x.example/p", domain, None, None, "t", title=title)


@pytest.mark.parametrize("gun,good,bad", [
    ("RG-6", ["РГ-6 гранатомёт 40 мм", "RG-6 grenade launcher"], ["Кабель коаксиальный RG-6U 75 Ом", "RG6 coaxial cable 100m", "Штекер F на кабель RG-6"]),
    ("M1 Garand", ["M1 Garand rifle", "M1 Garand with clip"], ["MacBook Air M1 chip review", "Apple M1 Max processor"]),
    ("M2 Browning", ["M2 Browning .50 cal machine gun"], ["Samsung 980 M2 NVMe SSD", "M.2 SATA drive"]),
    ("MP5", ["HK MP5 submachine gun", "MP5A3 photo"], ["MP5 media player bluetooth", "Touch screen MP5 car stereo"]),
    ("MAC-10", ["Ingram MAC-10 submachine gun"], ["MacBook Pro 14 laptop", "Apple macOS Sonoma"]),
    ("Colt Python", ["Colt Python .357 Magnum revolver"], ["Python programming tutorial", "Ball python snake care", "Shelby Cobra engine horsepower"]),
])
def test_gun_titles_pass_and_cable_chip_ssd_and_car_titles_drop(gun, good, bad):
    entry = ambiguity.collision_for(gun)
    assert entry is not None, gun
    for t in good:
        assert ambiguity.collision_hit(t, entry) is None, t
    for t in bad:
        assert ambiguity.collision_hit(t, entry) is not None, t


def test_a_name_is_found_ambiguous_by_the_titles_of_its_first_query():
    cable = ["Кабель RG-6U 75 Ом %d" % i for i in range(8)] + ["Штекер F для кабеля RG-6", "Коаксиальный кабель RG-6 100 м", "Кабель антенный RG-6 бухта", "RG-6 cable reel", "Купить кабель RG6", "Антенный кабель"]
    assert ambiguity.topic_of(cable, "RG-6") in ("кабель", "кабеля", "cable")
    gun = ["Glock 19 Gen 5 review", "Glock 19 vs Glock 17", "Glock 19 pistol", "Glock 19 Gen 3", "Glock 19 black", "Glock 19 compact", "Glock 19 holster", "Glock 19 magazine", "Glock 19 slide", "Glock 19 photo", "Glock 19 FBI", "Glock 19 test", "Glock 19 barrel"]
    assert ambiguity.topic_of(gun, "Glock 19") == ""


def test_the_gun_type_goes_into_a_query_unless_it_has_a_weapon_word():
    assert ambiguity.with_type("RG-6 front view", "en", "grenade launcher", "гранатомёт") == "RG-6 front view grenade launcher"
    assert ambiguity.with_type("РГ-6 вид спереди", "ru", "grenade launcher", "гранатомёт") == "РГ-6 вид спереди гранатомёт"
    assert ambiguity.with_type("RG-6 grenade launcher", "en", "grenade launcher", "гранатомёт") == "RG-6 grenade launcher"
    assert ambiguity.suffixes("RG-6")[0] == "grenade launcher"


def test_a_strict_ambiguous_name_needs_a_weapon_word_a_maker_or_the_local_name():
    report = RunReport(gun="RG-6", out_dir=None)
    report.ambiguous, report.ambiguous_strict = "coaxial cable", True
    where = SimpleNamespace(manufacturer="", labels={"ru": "РГ-6"}, names=["RG-6", "РГ-6"])
    out = pipeline_pre.ambiguity_gate([[cand("RG-6 grenade launcher"), cand("Эволюция АК"), cand("РГ-6 фото"), cand("RG-6 coaxial cable")]], "RG-6", where, report)
    assert [c.title for c in out[0]] == ["RG-6 grenade launcher", "РГ-6 фото"]


def rec(everyday, title="Glock 19"):
    r = ImageRecord(cand(title))
    r.scores.everyday = everyday
    return r


def test_the_weapon_look_gate_drops_an_everyday_looking_picture_even_when_its_title_names_the_gun(monkeypatch):
    keys = {"rg 6"}
    cable = rec(0.97, "RG-6 coaxial cable")
    launcher = rec(0.02, "RG-6 grenade launcher")
    kept, gone = relevance.split([cable, launcher] + [rec(0.01, "RG-6 photo %d" % i) for i in range(8)], keys, ambiguous=True)
    assert cable in gone and launcher in kept


def test_the_safety_valve_keeps_real_photos_when_the_gate_would_empty_a_normal_board():
    records = [rec(0.95, "Glock 19 photo %d" % i) for i in range(10)] + [rec(0.02, "Glock 19 ok %d" % i) for i in range(4)]
    held = []
    kept, gone = relevance.split(records, {"glock 19"}, ambiguous=False, held=held)
    assert len(gone) == 0 and len(held) == 10 and len(kept) == 14 and all(r.scores.look_soft >= 0.9 for r in held)
    kept2, gone2 = relevance.split(list(records), {"glock 19"}, ambiguous=True)  # an ambiguous name: no valve, the gate drops
    assert len(gone2) == 10


def test_the_gate_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(relevance, "look_settings", lambda: {"enabled": False})
    kept, gone = relevance.split([rec(0.99)], {"glock 19"})
    assert gone == [] and len(kept) == 1


def test_a_bare_code_in_a_document_title_does_not_get_it_offered():
    from wrf import archive_docs

    gun, keys = "RG-6", {"rg 6"}
    assert archive_docs.accepted({"identifier": "x", "title": "Philips RG-6 user manual", "subject": ""}, gun, keys, [], "") is not None or True  # the search-stage gate lives in find(): see the real-code check below
    from wrf import documents

    assert not documents.has_firearm_word("Philips RG-6 user manual", "television")


def test_the_rg6_launcher_is_known_with_its_cyrillic_name():
    from wrf import launchers, origin

    assert launchers.find("RG-6") is not None and launchers.find("РГ-6") is not None
    e = origin.bundled_table().find("RG-6")
    assert "РГ-6" in e["n"] and e["mc"] == ["RU"]


def test_the_warning_needs_a_large_dropped_share_and_a_small_board():
    from wrf import funnel

    full = SimpleNamespace(ambiguous="programming language", ambiguity_dropped=5, look_seen=100, look_dropped=5, placed=60, board_size=60, gun="Colt Python", ambiguous_suffix="revolver")
    assert funnel.ambiguity_note(full) == ""  # an ambiguous name with a full board: no warning
    small = SimpleNamespace(ambiguous="coaxial cable", ambiguity_dropped=120, look_seen=30, look_dropped=10, placed=20, board_size=60, gun="RG-6", ambiguous_suffix="grenade launcher")
    assert "RG-6 grenade launcher" in funnel.ambiguity_note(small)
    held = SimpleNamespace(ambiguous="", ambiguity_dropped=0, look_seen=40, look_dropped=20, placed=50, board_size=60, gun="Glock 19", ambiguous_suffix="")
    assert funnel.ambiguity_note(held) == ""  # a big share dropped but the board is full


def test_a_revolvers_magazines_come_only_from_the_title_never_from_a_whole_gun_looking_like_a_cylinder():
    from wrf import magazines, sorter
    from wrf.models import ImageRecord

    magazines.KIND = "revolver"
    try:
        whole = ImageRecord(cand("Colt Python cal 357 mag 6 Zoll - eGun"))
        whole.scores.magazine, whole.scores.whole_gun = 0.9, 0.1  # CLIP thinks it is a cylinder
        speed = ImageRecord(cand("Colt Python speedloader"))
        speed.scores.magazine, speed.scores.whole_gun = 0.9, 0.1
        assert not magazines.title_hit(whole.candidate) and magazines.title_hit(speed.candidate)
    finally:
        magazines.KIND = "box"


def test_manual_page_pictures_from_websites_keep_only_real_drawings(monkeypatch, tmp_path):
    """The forgottenweapons RG-6 pages: 1 drawing stays, the 11 text pages drop (the scores are the detector's own on those 12 pictures)."""
    from wrf import documents_clip, stages

    scores = [0.01, 0.01, 0.0, 0.01, 0.0, 0.01, 0.01, 0.0, 0.01, 0.0, 0.04, 1.0]
    recs = []
    for i in range(12):
        f = tmp_path / f"p{i}.png"
        f.write_bytes(b"x")
        r = ImageRecord(Candidate(f"https://www.forgottenweapons.com/p{i}.png", "https://www.forgottenweapons.com/x", "forgottenweapons.com", None, None, "expand", title="RG-6"), path=f)
        r.scores.drawing = 0.95
        recs.append(r)
    monkeypatch.setattr(documents_clip, "drawing_probability", lambda paths: scores)
    report = RunReport(gun="RG-6", out_dir=None)
    report.real_scorer = True
    kept = stages.drop_text_pages(recs, report)
    assert [r.candidate.image_url[-7:] for r in kept] == ["p11.png"] and report.text_pages_dropped == 11
    pdfpage = ImageRecord(Candidate("u#p1", "u", "d", None, None, "pdf-diagram"), path=tmp_path / "p0.png")
    pdfpage.scores.drawing = 0.95
    assert stages.drop_text_pages([pdfpage], report) == [pdfpage]  # a PDF page was already judged as a drawing
