"""(2026-11-16, dev branch) The user's Magpul FDP-9 run: 254 of 285 board pictures were Magpul stocks, sights and magazines. The word
"magpul" alone counted as naming the gun, so the board looked well covered and CLIP, which does not know the gun, filled it."""

from __future__ import annotations

from types import SimpleNamespace

from wrf import config, rivals


def _rec(title):
    return SimpleNamespace(candidate=SimpleNamespace(title=title, page_url="https://example.org/a", image_url="https://example.org/a.jpg",
                                                     domain="example.org"))


def _report():
    return SimpleNamespace(ambiguous_strict=False, named_pictures=0)


def test_a_makers_name_alone_does_not_name_a_gun_of_the_table():
    assert rivals._name_words("Magpul FDP-9") == []
    assert rivals._name_words("Heckler & Koch G36") == []
    report = _report()
    records = [_rec("Magpul MBUS Pro sight front"), _rec("Magpul CTR stock review"), _rec("ZEV FDP-9 first look")]
    named = rivals.evidence_filter(records, "Magpul FDP-9", report)
    assert report.named_pictures == 1
    assert named is not None and [named(r) for r in records] == [False, False, True]


def test_an_unknown_name_keeps_its_own_words_but_not_a_maker():
    assert rivals._name_words("Zorgon Blaster") == ["zorgon", "blaster"]
    assert rivals._name_words("Walther Zorgon") == ["zorgon"]
    # nothing but the maker is left: the word stays (there is nothing else to go by)
    assert rivals._name_words("Magpul") == ["magpul"]


def test_plenty_of_named_pictures_that_are_a_small_share_still_need_the_name():
    named_ones = [_rec(f"Magpul FDP-9 photo {i}") for i in range(40)]
    others = [_rec(f"folding stock for a carbine {i}") for i in range(400)]
    assert 40 >= config.NAMED_ENOUGH and 40 < config.NAMED_SHARE * 440
    named = rivals.evidence_filter(named_ones + others, "Magpul FDP-9", _report())
    assert named is not None and named(named_ones[0]) and not named(others[0])
    assert named.name_required  # no look-alike top-up either
    # the same 40 among 100: a well covered gun, the normal rules
    assert rivals.evidence_filter(named_ones + others[:60], "Magpul FDP-9", _report()) is None
