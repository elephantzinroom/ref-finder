"""(0.28) The word lists of the fix round: copies, blank-firers, air guns, game lay-outs and the ArtStation host are left off a board; real guns with similar words stay."""

import pytest

from wrf import blocklist
from wrf.models import Candidate

BL = blocklist.load()


def reason(title, domain="x.example", image="https://x.example/i.jpg", page="https://x.example/p"):
    return blocklist.check(Candidate(image, page, domain, None, None, "t", title=title), BL)


@pytest.mark.parametrize("title,domain", [
    ("пистолет охолощенный Retay G19C Глок 19", "ordvor.ru"),
    ("Пистолет Глок19 охолощенный Retay G19C", "ozon.kz"),
    ("I made a layout of TOZ-34 'Vertical' from the game Stalker", "gollum.space"),
    ("pcp Винторез Крюгера 4.5", "forum.guns.ru"),
    ("Магазин бункерный АК 200 шаров", "sima-land.ru"),
    ("Famas G2 Felin - Модели оружия для CS 1.6 - скачать бесплатно", "cs-exe.ucoz.com"),
    ("Коллиматорный прицел EOTech XPS 3 Marcool", "megamarket.ru"),
    ("EOTech XPS3 (Китай)", "ishooter.ru"),
    ("VSS experienced stalker", "gollum.space"),
])
def test_copies_air_guns_and_game_pages_are_dropped(title, domain):
    assert reason(title, domain) is not None


def test_artstation_is_blocked_as_page_image_host_and_word():
    assert reason("famas", "artstation.com", page="https://www.artstation.com/artwork/x") is not None
    assert reason("famas", "mavink.com", image="https://cdna.artstation.com/p/assets/x.jpg", page="https://mavink.com/p/famas") is not None
    assert reason("FAMAS F1 artstation") is not None


@pytest.mark.parametrize("title", ["Mossberg 500 Stalker 12 gauge", "FAMAS F1 side view", "Glock 19 Gen 4 field strip", "Mosin Nagant 91/30 deactivated"])
def test_real_guns_stay(title):
    assert reason(title) is None
