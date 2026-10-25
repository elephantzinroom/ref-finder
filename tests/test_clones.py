"""W3.2: airsoft accessory clones (FMA, Element, WADSN, Sotac, Night Evolution) are blocked; shop listings rank last on an attachment board."""

import pytest

from wrf import blocklist, config, sites, sorter
from wrf.models import Candidate, ImageRecord, Scores


def _cand(title, domain="a.example"):
    return Candidate(f"https://{domain}/1.jpg", f"https://{domain}/p", domain, 900, 600, "t", title=title)


@pytest.mark.parametrize("title", [
    "WADSN PEQ-15 laser", "Sotac Aimpoint T1", "Night Evolution M600 light", "FMA Eotech 552 holographic sight", "Element PEQ-15 laser box",
    "Emerson vertical grip", "Trijicon ACOG replica", "Прицел ПСО-1 реплика", "ACOG Replik", "FMA rail mount",
])
def test_airsoft_accessory_clones_and_replicas_are_blocked(title):
    assert blocklist.check(_cand(title)) == blocklist.AIRSOFT_TEXT


@pytest.mark.parametrize("title", [
    "Trijicon ACOG 4x32", "Aimpoint CompM4 red dot", "SureFire M600 Scout light", "PEQ-15 laser", "Fma pistol", "Element of surprise", "ПСО-1 прицел оптический",
])
def test_real_attachments_and_a_lone_brand_word_stay(title):
    assert blocklist.check(_cand(title)) is None


def test_a_brand_with_a_deactivated_word_is_not_treated_as_a_clone():
    assert blocklist.check(_cand("FMA deactivated rail mount")) is None


def test_shop_listings_rank_below_everything_else_on_an_attachment_board_only():
    plain = config.SiteList(sites=[])

    def rec(n, domain, score):
        r = ImageRecord(_cand("PSO-1 side", domain), width=900, height=600, scores=Scores(attach="optic", attach_view={"side": 0.9, "angled": 0.1}, angle={"side": 0.8}, right_gun=score))
        r.candidate = Candidate(f"https://{domain}/{n}.jpg", f"https://{domain}/p", domain, 900, 600, "t", title="PSO-1 side")
        return r

    shop, forum = rec(1, "wildberries.ru", 0.99), rec(2, "forum.example", 0.5)
    board = sorter.sort_records([shop, forum], plain, attachments_board=True)
    assert [r.candidate.domain for r in board["side"]] == ["forum.example", "wildberries.ru"]
    for domain in ("aliexpress.com", "www.ozon.ru", "temu.com", "m.wildberries.ru"):
        assert sites.is_marketplace(domain), domain
    assert not sites.is_marketplace("forum.example")
