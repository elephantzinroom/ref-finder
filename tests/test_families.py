"""(0.28) Rival / variant families: EOTech XPS2 vs XPS3, Glock models, CZ 75 versions, TOZ family, Molot Vintorez; blank-firer makers."""

import pytest

from wrf import blocklist, rivals
from wrf.models import Candidate


def c(title):
    return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title)


@pytest.mark.parametrize("gun,title", [
    ("EOTech XPS3", "EOTech XPS2-300 holographic"), ("EOTech XPS3", "EXPS2-0 EOTech"), ("EOTech XPS3", "EOTech 512 sight"),
    ("Glock 19", "Glock 48 slim"), ("Glock 19", "Glock 43X"), ("TOZ-34", "Запчасти от ТОЗ-БМ"), ("TOZ-34", "ТОЗ-106 карабин"),
    ("VSS Vintorez", "Molot Armz Vintorez 9x39"), ("VSS Vintorez", "Винторез СХ"),
    ("CZ 75 Compact", "CZ 75 Champion"), ("CZ 75 Compact", "CZ 75 Tactical Sports"), ("CZ 75 Compact", "Bedienungsanleitung CZ 75 P-07"),
])
def test_another_member_of_the_family_is_dropped(gun, title):
    assert not rivals.drop_other_gun([c(title)], gun)[0]


@pytest.mark.parametrize("gun,title", [("EOTech XPS3", "EOTech XPS3-0 holographic"), ("Glock 19", "Glock 19 Gen 5"), ("Glock 19", "Glock 19X"), ("TOZ-34", "ТОЗ-34 охотничье"),
                                       ("VSS Vintorez", "VSS Vintorez Tula"), ("CZ 75 Compact", "CZ 75 Compact Tactical"), ("CZ 75", "CZ 75 Champion")])
def test_our_own_names_and_the_whole_family_stay(gun, title):
    assert rivals.drop_other_gun([c(title)], gun)[0]


@pytest.mark.parametrize("title", ["Retay G19C Glock 19", "Blow TR 92 pistol", "Stalker M906 blank", "Kuzey 1911 blank", "Zoraki 925"])
def test_blank_firer_makers_are_blocked(title):
    assert blocklist.check(c(title)) is not None


@pytest.mark.parametrize("title", ["Mossberg 500 Stalker", "Retay Gordion 12 gauge", "Mosin Nagant СХП охолощенный"])
def test_real_guns_with_similar_words_stay(title):
    assert blocklist.check(c(title)) is None


def test_hosts_of_one_site_share_the_cap_and_the_waiting_budget():
    from wrf import gather

    assert gather.site_key("i3.guns.ru") == gather.site_key("forum.guns.ru") == "guns.ru" and gather.site_key("www.example.com") == "example.com"
