import pytest

from wrf import config, sorter
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Scores

SITES = SiteList(sites=[Site("forum.example", "high")], mainstream=["pinterest.com"])


def angles(**kw):
    base = {k: 0.0 for k in ("side", "front", "rear", "top", "three_quarter")}
    base.update(kw)
    return base


def scores(gun=0.9, closeup=0.0, worn=0.0, blur=1000.0, **angle):
    return Scores(right_gun=gun, angle=angles(**angle), closeup=closeup, worn=worn, blur=blur)


def rec(name, sc, domain="gunsite.example"):
    return ImageRecord(candidate=Candidate(name, None, domain, None, None, "t"), scores=sc)


# ---- section assignment: SPEC order ---------------------------------------------

def test_order_closeup_beats_worn_and_angle():
    s = scores(closeup=0.8, worn=0.9, side=0.9)
    assert sorter.assign_section(s) == "closeups"


def test_order_worn_beats_angle():
    assert sorter.assign_section(scores(worn=0.9, closeup=0.4, side=0.9)) == "wear"  # (a worn whole gun with no close view is a side picture, R7b)


def test_side_wins_when_it_is_the_best_and_clear_enough():
    assert sorter.assign_section(scores(side=0.5, front=0.2, three_quarter=0.2)) == "side"


def test_orthos_use_the_best_single_direction_not_a_sum():
    """front+rear+top used to be summed, which let three weak guesses beat one real view."""
    assert sorter.assign_section(scores(front=0.3, rear=0.3, top=0.3, three_quarter=0.1)) == "angles"
    assert sorter.assign_section(scores(front=0.7, rear=0.1, top=0.1, three_quarter=0.1)) == "orthos"


def test_orthos_for_front_rear_top():
    assert sorter.assign_section(scores(front=0.7, rear=0.2, top=0.1, three_quarter=0.1)) == "orthos"
    assert sorter.assign_section(scores(rear=0.65, three_quarter=0.1)) == "orthos"
    assert sorter.assign_section(scores(top=0.65, three_quarter=0.1)) == "orthos"
    # "front" fires on any foreshortened shot, so a middling front score is an other-angle
    assert sorter.assign_section(scores(front=0.5, rear=0.2, top=0.1, three_quarter=0.1)) == "angles"


def test_clear_three_quarter_shots_land_in_angles_not_side():
    # a decent side score does not keep a clearly three-quarter shot out of `angles`
    assert sorter.assign_section(scores(side=0.40, three_quarter=0.45)) == "angles"
    assert sorter.assign_section(scores(side=0.50, three_quarter=0.50)) == "angles"  # equal: R6 ratio 1.0
    assert sorter.assign_section(scores(side=0.50, three_quarter=0.35)) == "side"  # (R6: a clearly weaker three-quarter signal no longer decides)
    # ...but a weak three-quarter signal next to a strong side profile stays a side profile
    assert sorter.assign_section(scores(side=0.70, three_quarter=0.15)) == "side"


def test_oblique_shots_are_never_side_profiles():
    s = scores(side=0.80, three_quarter=0.05)
    s.oblique = 0.89
    assert sorter.assign_section(s) == "side"  # just below the line: still a profile
    s.oblique = 0.9
    assert sorter.assign_section(s) == "angles"
    # confident orthos are not taken over by the oblique rule
    o = scores(front=0.8, three_quarter=0.05)
    o.oblique = 0.9
    assert sorter.assign_section(o) == "orthos"


def test_flat_profiles_rank_above_less_flat_in_side_and_more_oblique_in_angles():
    flat, tilted = scores(side=0.8), scores(side=0.8)
    tilted.oblique = 0.6
    assert sorter.rank_score(flat, "side", 0.5) > sorter.rank_score(tilted, "side", 0.5)
    assert sorter.rank_score(tilted, "angles", 0.5) > sorter.rank_score(flat, "angles", 0.5)


def test_three_quarter_and_unsure_go_to_angles():
    assert sorter.assign_section(scores(three_quarter=0.7, side=0.2)) == "angles"
    assert sorter.assign_section(scores(side=0.15, front=0.15, three_quarter=0.15)) == "angles"


def test_threshold_edges():
    assert sorter.assign_section(scores(closeup=0.7)) == "closeups"  # R7: the part must fill most of the frame
    assert sorter.assign_section(scores(closeup=0.69, worn=0.9)) == "wear"
    assert sorter.assign_section(scores(side=0.45)) == "side"
    assert sorter.assign_section(scores(side=0.34)) == "angles"
    assert sorter.assign_section(scores(side=0.35)) == "side"
    assert sorter.assign_section(scores(front=0.6, side=0.1, three_quarter=0.1)) == "orthos"
    assert sorter.assign_section(scores(front=0.59, side=0.1, three_quarter=0.1)) == "angles"


# ---- ranking rules ----------------------------------------------------------------

def test_weights_sum_to_one():
    for section, w in sorter.WEIGHTS.items():
        assert sum(w.values()) == pytest.approx(1.0), section


def test_profile_prefers_straighter_clean_whole_sharp():
    straight = scores(side=0.9)
    skewed = scores(side=0.5, three_quarter=0.4)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(skewed, "side", 0.5)
    worn = scores(side=0.9, worn=0.45)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(worn, "side", 0.5)
    soft = scores(side=0.9, blur=50)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(soft, "side", 0.5)
    tight = scores(side=0.9, closeup=0.45)
    assert sorter.rank_score(straight, "side", 0.5) > sorter.rank_score(tight, "side", 0.5)


def test_closeups_prefer_more_macro_and_wear_prefers_more_worn():
    assert sorter.rank_score(scores(closeup=0.9), "closeups", 0.5) > sorter.rank_score(
        scores(closeup=0.6), "closeups", 0.5
    )
    assert sorter.rank_score(scores(worn=0.9), "wear", 0.5) > sorter.rank_score(
        scores(worn=0.6), "wear", 0.5
    )


def test_site_score_lifts_otherwise_equal_images():
    s = scores(side=0.8)
    assert sorter.rank_score(s, "side", 1.0) > sorter.rank_score(s, "side", 0.15)


def test_clean_shot_ranks_above_cluttered_in_profile_sections_only():
    clean = scores(side=0.8)
    cluttered = scores(side=0.8)
    cluttered.clutter = 0.9
    for section in ("side", "orthos"):
        assert sorter.rank_score(clean, section, 0.5) > sorter.rank_score(cluttered, section, 0.5)
    # the other sections do not care about clutter
    for section in ("closeups", "wear", "angles"):
        assert sorter.rank_score(clean, section, 0.5) == sorter.rank_score(cluttered, section, 0.5)


def test_cluttered_ranks_below_clean_through_sort_records():
    clean = rec("clean", scores(side=0.8))
    messy = rec("messy", scores(side=0.85))  # slightly straighter, but cluttered
    messy.scores.clutter = 0.95
    board = sorter.sort_records([messy, clean], SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["clean", "messy"]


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
    s = scores(side=0.8)
    for section in ("side", "closeups", "wear", "angles"):
        assert sorter.rank_score(s, section, 0.5, size=1.0) > sorter.rank_score(s, section, 0.5, size=0.0)


def test_sort_uses_real_pixel_size():
    small = rec("small", scores(side=0.8))
    big = rec("big", scores(side=0.8))
    small.width, small.height = 1300, 900
    big.width, big.height = 3600, 2400
    board = sorter.sort_records([small, big], SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["big", "small"]


def test_rank_score_in_unit_range():
    for section in sorter.SECTIONS:
        v = sorter.rank_score(scores(side=1.0, closeup=1.0, worn=1.0, blur=1e9), section, 1.0)
        assert 0 <= v <= 1.0001


# ---- sort_records -----------------------------------------------------------------

def test_wrong_gun_is_dropped_not_placed():
    bad = rec("bad", scores(gun=0.1, side=0.9))
    board = sorter.sort_records([bad], SITES)
    assert all(not v for v in board.values())
    assert bad.placement is None


def test_sections_fixed_order_exactly_one_each_and_ranks_contiguous():
    recs = [
        rec("a", scores(side=0.9)),
        rec("b", scores(side=0.6, three_quarter=0.3)),
        rec("c", scores(front=0.8)),
        rec("d", scores(closeup=0.9)),
        rec("e", scores(worn=0.9)),
        rec("f", scores(three_quarter=0.9)),
    ]
    board = sorter.sort_records(recs, SITES)
    assert list(board) == ["side", "top", "ends", "orthos", "angles", "mounts", "markings", "disassembled", "magazines", "closeups", "wear", "mounted", "diagrams", "patents", "attachments", "accessories"]  # (D4 added the attachment sections, E3 the patents)
    placed = [r for section in board.values() for r in section]
    assert len(placed) == len(recs) and len({id(r) for r in placed}) == len(recs)
    for name, section in board.items():
        assert [r.placement.rank for r in section] == list(range(1, len(section) + 1))
        assert all(r.placement.section == name for r in section)
    assert [r.candidate.image_url for r in board["side"]] == ["a", "b"]


def test_site_priority_breaks_a_near_tie():
    mainstream = rec("m", scores(side=0.8), domain="pinterest.com")
    forum = rec("f", scores(side=0.8), domain="forum.example")
    board = sorter.sort_records([mainstream, forum], SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["f", "m"]


def test_mainstream_is_ranked_down_never_blocked():
    only = rec("m", scores(side=0.8), domain="pinterest.com")
    assert sorter.sort_records([only], SITES)["side"] == [only]


def test_ties_keep_input_order_and_empty_input():
    a, b = rec("a", scores(side=0.8)), rec("b", scores(side=0.8))
    assert [r.candidate.image_url for r in sorter.sort_records([a, b], SITES)["side"]] == ["a", "b"]
    assert all(v == [] for v in sorter.sort_records([], SITES).values())


# ---- mainstream group: no cap, always last in every section ---------------------------------

MAIN_SITES = SiteList(sites=[Site("forum.example", "high")], mainstream=["pinterest.*", "pinimg.com", "imgur.com"])


def board_of(n_other, n_main, main_score_step=0.0):
    recs = []
    for i in range(n_other):
        recs.append(rec(f"shop{i}", scores(side=0.5), domain=f"shop{i}.example"))
    for j in range(n_main):
        recs.append(rec(f"pin{j}", scores(side=0.9 - main_score_step * j), domain="pinterest.com"))
    return recs


def test_nothing_is_removed_and_mainstream_ranks_below_every_other_site():
    recs = board_of(40, 10, main_score_step=0.01)  # the Pinterest images score far higher
    board = sorter.sort_records(recs, MAIN_SITES)
    side = board["side"]
    assert len(side) == 50  # no cap: all 10 mainstream images stay
    assert all(r.candidate.domain != "pinterest.com" for r in side[:40])
    assert [r.candidate.image_url for r in side[40:]] == [f"pin{j}" for j in range(10)]  # best first inside
    assert [r.placement.rank for r in side] == list(range(1, 51))


def test_mainstream_goes_last_in_every_section():
    recs = [rec("pin", scores(side=0.9), domain="pinterest.com"), rec("shop", scores(side=0.5), domain="s.example"),
            rec("pin_c", scores(closeup=0.95, side=0.1), domain="pinterest.com"),
            rec("shop_c", scores(closeup=0.9, side=0.1), domain="s.example")]
    board = sorter.sort_records(recs, MAIN_SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["shop", "pin"]
    assert [r.candidate.image_url for r in board["closeups"]] == ["shop_c", "pin_c"]


def test_listed_site_does_not_count_as_mainstream():
    recs = [rec("imgur", scores(side=0.8), domain="imgur.com"), rec("shop", scores(side=0.5), domain="s.example")]
    listed = SiteList(sites=[Site("imgur.com", "high")], mainstream=["imgur.com"])
    assert [r.candidate.image_url for r in sorter.sort_records(recs, listed)["side"]] == ["imgur", "shop"]


def test_image_host_alone_makes_a_candidate_mainstream():
    shop = rec("shop", scores(side=0.4), domain="s.example")
    c = Candidate("https://i.pinimg.com/1.jpg", "https://blog.example/p", "blog.example", None, None, "t")
    pin = ImageRecord(candidate=c, scores=scores(side=0.9))
    assert [r.candidate.image_url for r in sorter.sort_records([pin, shop], MAIN_SITES)["side"]][-1] == c.image_url


def test_blurry_images_rank_below_every_sharp_one_even_mainstream():
    soft = rec("soft", scores(side=0.95), domain="forum.example")
    soft.scores.blurry = True
    sharp = rec("sharp", scores(side=0.5), domain="s.example")
    pin = rec("pin", scores(side=0.9), domain="pinterest.com")
    board = sorter.sort_records([soft, pin, sharp], MAIN_SITES)
    assert [r.candidate.image_url for r in board["side"]] == ["sharp", "pin", "soft"]


# ---- board size: select_board ---------------------------------------------------------------

def sections_board(**counts):
    board = {name: [] for name in sorter.SECTIONS}
    for name, n in counts.items():
        for i in range(n):
            r = rec(f"{name}{i}", scores(side=0.9), domain=f"{name}{i}.example")
            r.placement = sorter.Placement(name, i + 1, round(0.9 - i * 0.01, 3))
            board[name].append(r)
    return board


def test_select_board_is_round_robin_over_sections_best_first():
    board = sections_board(side=10, orthos=2, angles=6, closeups=4, wear=0)
    kept, extra = sorter.select_board(board, 10)
    counts = {k: len(v) for k, v in kept.items()}
    assert sum(counts.values()) == 10
    assert counts["orthos"] == 2 and counts["wear"] == 0  # small sections are kept whole
    assert counts["side"] >= 3 and counts["angles"] >= 3  # big ones are trimmed evenly
    assert sum(len(v) for v in extra.values()) == 12
    for name in sorter.SECTIONS:  # nothing lost, nothing twice, best ones stay
        assert [r.candidate.image_url for r in kept[name] + extra[name]] == [
            r.candidate.image_url for r in board[name]]


def test_extras_are_reranked_and_keep_their_section():
    kept, extra = sorter.select_board(sections_board(side=8), 3)
    assert [r.placement.rank for r in extra["side"]] == [1, 2, 3, 4, 5]
    assert all(r.placement.section == "side" for r in extra["side"])
    assert [r.placement.rank for r in kept["side"]] == [1, 2, 3]


def test_select_board_no_limit_or_big_enough_keeps_everything():
    board = sections_board(side=4, angles=2)
    for size in (None, 0, -5, 6, 100):
        kept, extra = sorter.select_board(board, size)
        assert kept is board and all(not v for v in extra.values())


def test_a_clean_front_or_top_view_goes_to_orthos_even_when_the_worn_score_is_middling():
    top = scores(worn=0.79, top=0.89, side=0.01)  # a Savage top view that scored 0.79 on "worn" went to wear before
    assert sorter.assign_section(top) == "orthos"
    assert sorter.assign_section(scores(worn=0.6, side=0.9)) == "side"  # a clean side profile that CLIP calls 0.6 worn stays a side profile
    assert sorter.assign_section(scores(worn=0.9, closeup=0.4, top=0.9)) == "wear"  # clearly worn (and a close view) still goes to wear
    assert config.WORN_MIN >= 0.8
