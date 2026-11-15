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
