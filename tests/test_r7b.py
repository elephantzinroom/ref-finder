"""R7b: the R7 leftovers: per-site surplus, thumbnail title cards, movie props, wear needs a close view, "Cold War" is a real pistol."""

from pathlib import Path

import pytest

from wrf import blocklist, config, gather, rank_bonus, sorter, title_card
from wrf.models import Candidate, ImageRecord


def rec(title="", domain="site.example", page="https://site.example/p", image="https://img.example/a.jpg", source="t", **scores):
    r = ImageRecord(Candidate(image, page, domain, None, None, source, title=title), width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_one_site_cannot_fill_more_than_its_share_of_the_board():
    recs = [rec(f"a{i}", domain="icollector.com", image=f"https://i/{i}.jpg", right_gun=0.5 + i / 1000) for i in range(40)] + [rec("other", domain="other.example")]
    surplus = gather.cap_per_domain(recs, 60)  # 30 % of 60 = 18
    assert len(surplus) == 22 and sum(1 for r in recs if r.scores.site_surplus) == 22 and not recs[-1].scores.site_surplus
    assert all(r.scores.right_gun < 0.522 for r in surplus)  # the best-scored 18 of the site stay in front
    assert len(gather.cap_per_domain(recs, 300)) == 0 and len(gather.cap_per_domain(recs[:10], 60)) == 0  # a big board / a small site: nothing
    assert len(gather.cap_per_domain(recs, 0)) == 0  # Max: 100 per site


def test_thumbnails_manual_pages_and_the_archive_are_not_counted_per_site():
    thumbs = [rec(f"t{i}", domain="youtube.com", image=f"https://i.ytimg.com/{i}.jpg") for i in range(40)]
    pages = [rec(f"p{i}", domain="s.example", source="pdf-diagram", image=f"https://s/{i}.png") for i in range(40)]
    assert gather.cap_per_domain(thumbs + pages, 60) == []


def test_a_thumbnail_with_big_coloured_overlay_letters_ranks_lower_but_stays():
    yellow = [(10, 10, 600, 200, "CZ 75 SP-01", 0.9)]
    engraved = [(10, 10, 600, 200, "CZ 75 COMPACT", 0.9)]
    small = [(10, 10, 100, 30, "uploaded", 0.9)]
    assert title_card.coloured_text_share(yellow, 400, 800, lambda b: 0.8) > 0.1
    assert title_card.coloured_text_share(engraved, 400, 800, lambda b: 0.1) == 0.0  # grey engraving on the gun is not a title
    assert title_card.coloured_text_share(small, 400, 800, lambda b: 0.9) == 0.0 and title_card.coloured_text_share(yellow, 400, 800, lambda b: 0.8) >= config.TITLE_CARD_MIN
    thumb = rec("review", domain="youtube.com", image="https://i.ytimg.com/a.jpg")
    thumb.path = Path("x.jpg")
    photo = rec("photo")
    photo.path = Path("y.jpg")
    asked = []
    title_card.score([thumb, photo], read=lambda p: asked.append(p) or 0.2)
    assert asked == [Path("x.jpg")] and thumb.scores.title_card == 0.2 and photo.scores.title_card == 0.0  # only thumbnails are read
    assert title_card.penalty(thumb) == -config.TITLE_CARD_PENALTY and title_card.penalty(photo) == 0.0


def test_movie_props_rank_low_unless_a_film_is_searched():
    prop = rec("File:AK-74 in film.jpg", domain="imfdb.org")
    photo = rec("AK-74", domain="ak-info.ru")
    bonus = rank_bonus.make(None, None, "AK-74")
    assert bonus(prop) == -config.PROP_PENALTY and bonus(photo) == 0.0
    assert rank_bonus.make(None, None, "AK-74 movie")(prop) == 0.0 and rank_bonus.asks_for_film("Rambo film AK-47") and not rank_bonus.asks_for_film("Glock 17")


def test_the_rank_down_rules_add_up_and_never_remove():
    r = rec("x", domain="imfdb.org", page_surplus=True, site_surplus=True, title_card=0.2)
    assert rank_bonus.make(lambda r: 0.15, None, "AK-74")(r) == pytest.approx(0.15 - 2 * config.PAGE_SURPLUS_PENALTY - config.PROP_PENALTY - config.TITLE_CARD_PENALTY)
    first = rec("a", right_gun=0.9, angle={"side": 0.9})
    last = rec("b", right_gun=0.9, angle={"side": 0.9}, page_surplus=True)
    board = sorter.sort_records([last, first], config.SiteList(sites=[]), name_bonus=rank_bonus.make(None, None, "AK-74"))
    assert board["side"] == [first, last]


def test_wear_needs_a_close_view_of_the_finish_not_just_an_old_gun():
    assert sorter.assign_section(rec(worn=0.97, closeup=0.1, angle={"side": 0.9}).scores) == "side"  # a whole old rifle in a museum
    assert sorter.assign_section(rec(worn=0.97, closeup=0.4).scores) == "wear"
    assert sorter.assign_section(rec(worn=0.97, closeup=0.2).scores, ("rust",)) != "closeups"  # (a condition search decides by the asked condition, not here)


def test_cold_war_the_pistol_is_not_the_game():
    def c(t):
        return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=t)

    assert blocklist.check(c("CZ 75 Cold War Commemorative Close-Up Look")) is None and blocklist.check(c("Cold War CZ-75 Pre B Overview")) is None
    assert blocklist.check(c("Call of Duty Cold War M16")) is not None and blocklist.check(c("Black Ops Cold War AK-47")) is not None
