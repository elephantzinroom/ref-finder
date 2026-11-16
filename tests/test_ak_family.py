"""(2026-11-15, dev branch) The user's AK-308 run: 225 of 370 board pictures were other Kalashnikovs (AKM, AK-205, Saiga, TR3). The thin
table entry got its names and maker; an AK-family gun's board takes only pictures that name it, and only its real names count."""

from __future__ import annotations

from types import SimpleNamespace

from wrf import origin, plan_view, rivals

LONG = "Kalashnikov AK-308 assault rifle (Russia)"


def _rec(title):
    return SimpleNamespace(candidate=SimpleNamespace(title=title, page_url="https://example.org/a", image_url="https://example.org/a.jpg",
                                                     domain="example.org"))


def test_the_ak308_entry_has_its_maker_and_russian_name():
    for typed in (LONG, "AK-308", "АК-308"):
        where = origin.lookup(typed)
        assert where.manufacturer == "Kalashnikov Concern" and where.country == "RU" and where.labels.get("ru") == "АК-308"
    plan = plan_view.text(LONG, 60, False)
    assert "search name: 'AK-308'" in plan and "магазин для АК-308" in plan


def test_the_rule_covers_the_ak_family_only():
    for gun in (LONG, "AK-308", "AK-74", "AK-47", "AKM", "RPK-16"):
        assert rivals.name_required(gun), gun
    for gun in ("Glock 17", "SPAS-12", "Colt Python", "KS-23", "RPG-7", "Malyuk", "Saiga-12"):
        assert not rivals.name_required(gun), gun


def test_an_ak_board_needs_the_name_however_many_pictures_have_it():
    records = [_rec(f"AK-308 photo {i}") for i in range(40)] + [_rec("АКМ (классика)"), _rec("Разборка и сборка автомата Калашникова"),
                                                                  _rec("Russia's new Kalashnikov assault rifle")]
    named = rivals.evidence_filter(records, LONG, SimpleNamespace(ambiguous_strict=False, named_pictures=0))
    assert named is not None and named(records[0])
    assert not any(named(r) for r in records[-3:])
    assert named(_rec("Новый автомат АК-308 на выставке"))


def test_civilian_308_aks_are_dropped_and_the_real_ak308_kept():
    from wrf import ambiguity

    entry = ambiguity.collision_for("AK-308")
    assert entry and not entry.get("strict")
    for title in ("RAK308-C - Riley Defense", "Карабин Сайга-308-1 7,62х51 исп.47", "Molot Vepr AK308 .308 Win Semi-Automatic Rifle",
                  "Zastava - PAPM77 AK 308 Win 19.7\" Barrel"):
        assert ambiguity.collision_hit(title, entry), title
    for title in ("Концерн \"Калашников\" представил новый опытный автомат АК-308", "AK-308, the new Kalashnikov in 7.62x51mm",
                  "Russia to start production of new AK-308 automatic rifle"):
        assert not ambiguity.collision_hit(title, entry), title


def test_no_look_alike_top_up_when_the_name_is_required():
    from wrf import reference_match

    named = rivals.evidence_filter([_rec("AK-308 photo")], LONG, SimpleNamespace(ambiguous_strict=False, named_pictures=0))
    assert getattr(named, "name_required", False)
    assert reference_match.extend(named, [], None) is named


def test_the_fn_509_is_in_the_table():
    # (2026-11-15, the user) the table had no FN 509
    where = origin.lookup("FN 509 Tactical")
    assert where.manufacturer == "FN Herstal" and "FN 509" in where.names
    assert "search name: 'FN 509'" in plan_view.text("FN 509", 60, False)
    assert rivals.names_other_gun("FN FNS-9 review", "FN 509") and not rivals.names_other_gun("FN 509 Tactical review", "FN 509")


def test_magpul_line_and_military_optics_are_found():
    # (2026-11-16, the user) every Magpul product line, the FDP-9 and the most famous military scopes
    from wrf import attachments

    for name, kind in (("Leupold Mark 8", "optic"), ("Magpul MBUS Pro", "optic"), ("Magpul STR stock", "stock"), ("SUSAT", "optic"),
                       ("PK-A", "optic"), ("Vortex XM157", "optic"), ("Magpul MIAD", "grip"), ("Elcan M145", "optic")):
        hit = attachments.find(name)
        assert hit and hit["type"] == kind and not str(hit.get("q", "")).startswith("?"), name
    assert attachments.find("Magpul FDP-9") is None
    assert origin.lookup("FDC-9").manufacturer == "Magpul"
