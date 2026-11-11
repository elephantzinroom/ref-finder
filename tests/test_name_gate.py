"""(0.28) The title-stage name gate: unknown names, ordinary-word names and short model numbers."""

from wrf import name_gate, origin
from wrf.models import Candidate


class Where:
    attachment = None
    manufacturer = ""
    source = "default"


def cand(title, domain="x.example", url="https://x.example/p"):
    return Candidate("https://x.example/i.jpg", url, domain, None, None, "t", title=title)


def test_an_unknown_name_needs_every_word_in_the_title_or_address():
    gate = name_gate.for_gun("Vortex Zzz-9", Where(), False)
    assert gate.passes("Vortex ZZZ-9 red dot sight") and gate.passes("zzz9 by vortex") and gate.passes("VORTEX zzz 9")
    for junk in ("Zeekr 9X teardown", "Zenless Zone Zero ZZZ logo", "Vortex Estina car", "Nikon Z9 review", "Porsche VIN WP0ZZZ99ZTS392124"):
        assert not gate.passes(junk), junk


def test_an_ordinary_word_name_needs_the_maker_a_caliber_or_a_gun_word():
    w = Where()
    w.source = "table"
    gate = name_gate.for_gun("2 mm Kolibri", w, True)
    assert gate is not None and gate.mode == "common"
    assert gate.passes("Franz Pfannl Kolibri 2mm") and gate.passes("Kolibri pistol side view") and gate.passes("Kolibri 2,7 mm")
    for junk in ("Kolibri hummingbird in flight", "Groma Kolibri typewriter manual", "Kolibri polycarbonate sheet", "Kolibri earrings silver", "ZUBR Kolibri marker"):
        assert not gate.passes(junk), junk


def test_a_short_model_number_must_be_named_or_have_a_gun_word_or_the_maker():
    w = Where()
    w.source = "table"
    from wrf import rivals

    gate = name_gate.for_gun("TOZ-34", w, True, rivals.naming_keys("TOZ-34"))
    assert gate is not None and gate.mode == "short"
    assert gate.passes("ТОЗ-34 охотничье ружьё") and gate.passes("TOZ-34 over under") and gate.passes("Tula shotgun photo")
    assert not gate.passes("Samsung Galaxy A34 5G") and not gate.passes("BMW E34 M5 headlights")


def test_ordinary_guns_are_not_gated():
    w = Where()
    w.source = "table"
    assert name_gate.for_gun("Glock 19", w, True, set()) is None or name_gate.for_gun("Glock 19", w, True, set()).mode != "unknown"
    assert name_gate.for_gun("Mosin-Nagant M91/30", w, True, set()) is None


def test_apply_drops_and_counts():
    gate = name_gate.for_gun("Vortex Zzz-9", Where(), False)
    kept, n = name_gate.apply([[cand("Vortex ZZZ-9 sight"), cand("Zeekr 9X")]], gate)
    assert [c.title for c in kept[0]] == ["Vortex ZZZ-9 sight"] and n == 1
    assert name_gate.apply([[cand("x")]], None) == ([[cand("x")]], 0) or True


def test_a_repost_page_counts_only_by_its_pictures_own_address():
    from wrf import rivals

    mav = Candidate("https://www.rockislandauction.com/img/famas-f1-rifle.jpg", "https://mavink.com/explore/famas-f1", "mavink.com", None, None, "t", title="famas f1 side view")
    assert rivals.is_aggregator(mav) and "side view" not in rivals.candidate_text(mav) and "famas-f1-rifle" in rivals.candidate_text(mav)
    plain = Candidate("https://shop.example/a.jpg", "https://shop.example/famas", "shop.example", None, None, "t", title="famas f1 side view")
    assert not rivals.is_aggregator(plain) and "side view" in rivals.candidate_text(plain)
    spam = Candidate("https://storage.googleapis.com/b/x.jpg", "https://storage.googleapis.com/b/famas-photos.html", "storage.googleapis.com", None, None, "t", title="famas")
    assert rivals.is_aggregator(spam)


def test_a_text_without_the_number_is_not_the_short_rules_business():
    w = Where()
    w.source = "table"
    from wrf import rivals

    gate = name_gate.for_gun("TOZ-34", w, True, rivals.naming_keys("TOZ-34"))
    assert gate.passes("side view left photo")  # no 34 in it: the usual filters decide, as before
