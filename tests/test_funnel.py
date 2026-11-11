from types import SimpleNamespace

from wrf import funnel


def report(**kw):
    base = dict(found=200, blocked_stock=20, blocked_text=30, blocked_games=0, game_image=0, skipped_small=40,
                candidates=110,
                download_failed=10, dropped={"small": 5, "blurry": 5, "broken": 2}, upgraded=3, duplicates=8,
                unsafe=2, collages=6, fake_image=1, wrong_gun=7, board_cut=0)
    base.update(kw)
    return SimpleNamespace(**base)


def test_every_step_is_listed_and_the_running_total_adds_up():
    steps = funnel.build(report())
    assert steps[0].label == "found by the searches" and steps[0].left == 200
    assert steps[-1].label == "on the board"
    left = 200
    for s in steps[1:-1]:
        left -= s.dropped
        assert s.left == left
    # 200 -20 -30 -40 = 110 (=candidates) -10 download -12 checks +3 originals -8 dups -2 -6 -1 -7 = 67
    assert steps[-1].left == left == 67
    labels = [s.label for s in steps]
    for needed in ("stock photo sites / watermark URLs", "airsoft / replica words (title, URL, domain)",
                   "duplicates", "graphic content", "collage / infographic / text-heavy",
                   "blurry", "not the right gun", "over the board size (saved in the extra folder)"):
        assert needed in labels


def test_max_cut_is_what_is_left_between_filters_and_candidates():
    # 200 - 20 - 30 - 40 = 110 left; candidates 110 -> no cut; candidates 60 -> 50 cut by --max
    assert next(s for s in funnel.build(report()) if "max" in s.label).dropped == 0
    assert next(s for s in funnel.build(report(candidates=60)) if "max" in s.label).dropped == 50


def test_originals_are_shown_as_added_images():
    step = next(s for s in funnel.build(report()) if s.label.startswith("added: full-size"))
    assert step.dropped == -3
    lines = funnel.format_lines(funnel.build(report()))
    assert any("+3" in line for line in lines)


def test_board_cut_step_and_missing_counters_are_tolerated():
    steps = funnel.build(report(board_cut=17))
    cut = next(s for s in steps if s.label.startswith("over the board size"))
    assert cut.dropped == 17
    assert funnel.build(SimpleNamespace(found=5))[-1].left == 5  # a bare report still works


def test_explain_names_the_biggest_losses_first():
    text = funnel.explain(funnel.build(report()))
    assert text.startswith("Biggest losses:")
    assert text.index("search result says it is too small") < text.index("airsoft") or "airsoft" not in text
    assert funnel.explain(funnel.build(SimpleNamespace(found=3))) == "Nothing was removed."


def test_lines_are_aligned_plain_text():
    lines = funnel.format_lines(funnel.build(report()))
    assert len({len(l) for l in lines}) == 1  # one width: a clean table


def test_game_rows_count_into_the_total():
    steps = funnel.build(report(found=220, blocked_games=20, game_image=3))
    labels = {s.label: s for s in steps}
    assert labels["video game / 3D render sites and words"].dropped == 20
    assert labels["video game or 3D render look (image)"].dropped == 3
    assert steps[-1].left == 67 - 3


def test_expansion_and_web_archive_rows_add_images_and_the_line_names_the_kept_count():
    steps = funnel.build(report(found=220, wayback=2, expanded_added=18, expanded_pages=5, expanded_kept=11))
    labels = {s.label: s for s in steps}
    assert labels["added: Web Archive copies of dead image links"].dropped == -2
    assert labels["added: other images from expanded pages"].dropped == -18
    assert steps[-1].left == 67 + 20 + 2 + 18 - 20  # 20 more found, then 2 + 18 added
    assert funnel.expansion_line(SimpleNamespace(expanded_pages=5, expanded_kept=11, expanded_added=14)) == "Expanded 5 pages: +14 pictures passed the checks, 11 of them are on the board or in the extra folder."
    assert funnel.expansion_line(SimpleNamespace()) == ""


def test_the_last_funnel_line_is_what_is_really_placed_and_the_difference_has_a_line_of_its_own():
    from types import SimpleNamespace

    from wrf import funnel

    steps = funnel.build(SimpleNamespace(found=100, wrong_gun=20, placed=9))
    assert steps[-1].label == "on the board" and steps[-1].left == 9
    assert steps[-2].label.startswith("not placed") and steps[-2].dropped == 71  # (100 found - 20 wrong gun = 80 "left" by the steps; 9 are placed)
