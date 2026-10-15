import pytest

from wrf import sorter
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Scores

SITES = SiteList(sites=[Site("forum.example", "high")], mainstream=["pinterest.com"])


def angles(**kw):
    base = {k: 0.0 for k in ("left_side", "right_side", "front", "rear", "top", "three_quarter")}
    base.update(kw)
    return base


def scores(gun=0.9, closeup=0.0, worn=0.0, blur=1000.0, **angle):
    return Scores(right_gun=gun, angle=angles(**angle), closeup=closeup, worn=worn, blur=blur)


def rec(name, sc, domain="gunsite.example"):
    return ImageRecord(candidate=Candidate(name, None, domain, None, None, "t"), scores=sc)


# ---- section assignment: SPEC order ---------------------------------------------

def test_order_closeup_beats_worn_and_angle():
    s = scores(closeup=0.8, worn=0.9, left_side=0.9)
    assert sorter.assign_section(s) == "closeups"


def test_order_worn_beats_angle():
    assert sorter.assign_section(scores(worn=0.7, left_side=0.9)) == "wear"


def test_side_uses_left_plus_right():
    assert sorter.assign_section(scores(left_side=0.3, right_side=0.3, three_quarter=0.2)) == "side"


def test_orthos_for_front_rear_top():
    assert sorter.assign_section(scores(front=0.3, rear=0.2, top=0.1, three_quarter=0.2)) == "orthos"


def test_three_quarter_and_unsure_go_to_angles():
    assert sorter.assign_section(scores(three_quarter=0.7, left_side=0.2)) == "angles"
    assert sorter.assign_section(scores(left_side=0.15, front=0.15, three_quarter=0.15)) == "angles"


def test_threshold_edges():
    assert sorter.assign_section(scores(closeup=0.5)) == "closeups"
    assert sorter.assign_section(scores(closeup=0.49, worn=0.5)) == "wear"
    assert sorter.assign_section(scores(left_side=0.4)) == "side"
    assert sorter.assign_section(scores(left_side=0.39)) == "angles"


# ---- ranking rules ----------------------------------------------------------------

def test_weights_sum_to_one():
    for section, w in sorter.WEIGHTS.items():
        assert sum(w.values()) == pytest.approx(1.0), section


def test_profile_prefers_straighter_clean_whole_sharp():
    straight = scores(left_side=0.9)
    skewed = scores(left_side=0.5, three_quarter=0.4)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(skewed, "side", 0.5)
    worn = scores(left_side=0.9, worn=0.45)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(worn, "side", 0.5)
    soft = scores(left_side=0.9, blur=50)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(soft, "side", 0.5)
    tight = scores(left_side=0.9, closeup=0.45)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(tight, "side", 0.5)


def test_closeups_prefer_more_macro_and_wear_prefers_more_worn():
    assert sorter.rank_score(scores(closeup=0.9), "closeups", 0.5) > sorter.rank_score(
        scores(closeup=0.6), "closeups", 0.5
    )
    assert sorter.rank_score(scores(worn=0.9), "wear", 0.5) > sorter.rank_score(
        scores(worn=0.6), "wear", 0.5
    )


def test_site_score_lifts_otherwise_equal_images():
    s = scores(left_side=0.8)
    assert sorter.rank_score(s, "side", 1.0) > sorter.rank_score(s, "side", 0.15)


def test_size_score_floor_ceiling_and_linear():
    from wrf import config

    assert sorter.size_score(config.MIN_LONG_SIDE, 800) == 0.0
    assert sorter.size_score(500, 600) == 0.0  # below the floor never goes negative
    assert sorter.size_score(config.SIZE_FULL_SIDE, 100) == 1.0
    assert sorter.size_score(9000, 6000) == 1.0
    mid = (config.MIN_LONG_SIDE + config.SIZE_FULL_SIDE) / 2
    assert sorter.size_score(int(mid), 100) == pytest.approx(0.5, abs=0.01)
    assert sorter.size_score(100, int(mid)) == sorter.size_score(int(mid), 100)  # long side counts


def test_bigger_original_ranks_above_otherwise_equal_smaller():
    s = scores(left_side=0.8)
    for section in ("side", "closeups", "wear", "angles"):
        assert sorter.rank_score(s, section, 0.5, size=1.0) > sorter.rank_score(s, section, 0.5, size=0.0)


def test_sort_uses_real_pixel_size():
    small = rec("small", scores(left_side=0.8))
    big = rec("big", scores(left_side=0.8))
    small.width, small.height = 1300, 900
    big.width, big.height = 3600, 2400
    board = sorter.sort_records([small, big], SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["big", "small"]


def test_rank_score_in_unit_range():
    for section in sorter.SECTIONS:
        v = sorter.rank_score(scores(left_side=1.0, closeup=1.0, worn=1.0, blur=1e9), section, 1.0)
        assert 0 <= v <= 1.0001


# ---- sort_records -----------------------------------------------------------------

def test_wrong_gun_is_dropped_not_placed():
    bad = rec("bad", scores(gun=0.1, left_side=0.9))
    board = sorter.sort_records([bad], SITES)
    assert all(not v for v in board.values())
    assert bad.placement is None


def test_sections_fixed_order_exactly_one_each_and_ranks_contiguous():
    recs = [
        rec("a", scores(left_side=0.9)),
        rec("b", scores(left_side=0.6, three_quarter=0.3)),
        rec("c", scores(front=0.8)),
        rec("d", scores(closeup=0.9)),
        rec("e", scores(worn=0.8)),
        rec("f", scores(three_quarter=0.9)),
    ]
    board = sorter.sort_records(recs, SITES)
    assert list(board) == ["side", "orthos", "angles", "closeups", "wear"]
    placed = [r for section in board.values() for r in section]
    assert len(placed) == len(recs) and len({id(r) for r in placed}) == len(recs)
    for name, section in board.items():
        assert [r.placement.rank for r in section] == list(range(1, len(section) + 1))
        assert all(r.placement.section == name for r in section)
    assert [r.candidate.image_url for r in board["side"]] == ["a", "b"]


def test_site_priority_breaks_a_near_tie():
    mainstream = rec("m", scores(left_side=0.8), domain="pinterest.com")
    forum = rec("f", scores(left_side=0.8), domain="forum.example")
    board = sorter.sort_records([mainstream, forum], SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["f", "m"]


def test_mainstream_is_ranked_down_never_blocked():
    only = rec("m", scores(left_side=0.8), domain="pinterest.com")
    assert sorter.sort_records([only], SITES)["side"] == [only]


def test_ties_keep_input_order_and_empty_input():
    a, b = rec("a", scores(left_side=0.8)), rec("b", scores(left_side=0.8))
    assert [r.candidate.image_url for r in sorter.sort_records([a, b], SITES)["side"]] == ["a", "b"]
    assert all(v == [] for v in sorter.sort_records([], SITES).values())
