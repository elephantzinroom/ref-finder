"""View-targeted queries for the Orthos section (regions.view_queries) and the gun-type margin rules."""

from wrf import config, gun_type, origin, regions

REGIONS = origin.load_regions()


def views(gun, budget):
    return [q for q in regions.plan(gun, origin.lookup(gun), config.load_sites(), budget, REGIONS) if q.kind == "view"]


def test_a_normal_run_asks_one_english_and_one_local_view_query():
    got = views("Glock 17", 12)
    assert [q.text for q in got] == ["Glock 17 front view", "Glock 17 Waffe Ansicht von vorne"]  # the home language (German, Austria) first; the local query says WHAT is seen (0.20.6)
    assert got[1].language == "de" and got[1].region == "dach"


def test_bigger_searches_ask_more_views_in_more_languages():
    texts = [q.text for q in views("Stgw 57", 40)]
    assert "Stgw 57 top view" in texts and "Stgw 57 muzzle view" in texts
    assert any("pohled zepředu" in t for t in texts) and any("Ansicht von vorne" in t for t in texts)
    assert len(views("Stgw 57", 12)) < len(views("Stgw 57", 40))


def test_tiny_budgets_have_no_view_queries_and_the_plan_never_grows():
    assert views("Glock 17", 6) == []
    for b in (8, 12, 16, 24, 40):
        assert len(regions.plan("Glock 17", origin.lookup("Glock 17"), config.load_sites(), b, REGIONS)) <= b


def test_rifle_and_smg_are_never_told_apart_but_pistol_vs_long_gun_is():
    assert not gun_type._differs("rifle", "smg") and not gun_type._differs("smg", "rifle")
    assert gun_type._differs("pistol", "rifle") and gun_type._differs("rifle", "shotgun") and gun_type._differs("pistol", "smg")
    assert gun_type.LONG_GUNS.issuperset({"rifle", "shotgun"})  # shotgun vs rifle needs the strict margin
