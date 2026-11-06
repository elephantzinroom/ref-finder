"""E1: the "Small pictures" filter (ON by default, 1200 px minimum; OFF: sharp pictures down to 800 px, ranked below every full-size one)."""

import pytest
from PIL import Image, ImageDraw

from wrf import cache, checks, config, filters, sorter, runfiles
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Scores
from wrf.providers.fixtures import FixturesProvider, fixture_scorer


def _picture(tmp_path, name, size, sharp=True):
    """A picture with hard edges (sharp) or a smooth gradient (soft)."""
    img = Image.new("RGB", size, (200, 200, 200))
    if sharp:
        d = ImageDraw.Draw(img)
        for x in range(0, size[0], 12):
            d.rectangle([x, 0, x + 5, size[1]], fill=(20, 20, 20))
    else:
        img = Image.linear_gradient("L").resize(size).convert("RGB")
    path = tmp_path / f"{name}.png"
    img.save(path)
    return ImageRecord(Candidate(f"u/{name}", None, "a.example", None, None, "t"), path=path)


def test_the_floor_is_1200_unless_the_filter_is_off():
    assert checks.floor_for(frozenset()) == 1200 and checks.floor_for(frozenset({"blurry"})) == 1200
    assert checks.floor_for(frozenset({"small"})) == 800 == config.SMALL_MIN_LONG_SIDE


def test_default_run_drops_pictures_under_1200(tmp_path):
    kept, dropped = checks.basic([_picture(tmp_path, "a", (1000, 700))])
    assert kept == [] and [d.reason for d in dropped] == ["small"]


def test_with_the_filter_off_sharp_pictures_down_to_800_are_kept_and_marked(tmp_path):
    recs = [_picture(tmp_path, "big", (1300, 800)), _picture(tmp_path, "mid", (1000, 700)), _picture(tmp_path, "edge", (800, 500)), _picture(tmp_path, "tiny", (799, 500))]
    kept, dropped = checks.basic(recs, 800)
    assert [r.candidate.image_url for r in kept] == ["u/big", "u/mid", "u/edge"] and [d.reason for d in dropped] == ["small"]
    assert [r.scores.small for r in kept] == [False, True, True]


def test_a_soft_small_picture_is_dropped_even_when_the_blurry_filter_is_off(tmp_path):
    soft_small, soft_big = _picture(tmp_path, "ss", (1000, 700), sharp=False), _picture(tmp_path, "sb", (1500, 900), sharp=False)
    kept, dropped = checks.basic([soft_small, soft_big], 800, keep_blurry=True)
    assert [r.candidate.image_url for r in kept] == ["u/sb"] and kept[0].scores.blurry and not kept[0].scores.small
    assert [d.reason for d in dropped] == ["blurry"]


def test_small_pictures_rank_below_full_size_ones_in_every_section_whatever_their_score():
    sites = SiteList(sites=[Site("forum.example", "high")])

    def rec(name, small, gun):
        r = ImageRecord(Candidate(name, None, "forum.example", None, None, "t"), width=1000 if small else 2000, height=700, scores=Scores(right_gun=gun, angle={"side": 0.9}, blur=1000.0))
        r.scores.small = small
        return r

    board = sorter.sort_records([rec("small-best", True, 0.99), rec("full", False, 0.6), rec("full2", False, 0.5)], sites)
    assert [r.candidate.image_url for r in board["side"]] == ["full", "full2", "small-best"]
    blurry = rec("blurry-full", False, 0.99)
    blurry.scores.blurry = True
    board = sorter.sort_records([blurry, rec("small", True, 0.5), rec("full", False, 0.5)], sites)
    assert [r.candidate.image_url for r in board["side"]] == ["full", "small", "blurry-full"]  # sharp full, sharp small, then the blurry ones


def test_a_picture_rejected_as_small_is_tried_again_when_the_filter_is_off():
    assert cache.active("small", frozenset()) and not cache.active("small", frozenset({"small"}))
    assert cache.active("broken", frozenset({"small"}))


def test_the_filter_is_known_everywhere():
    assert "small" in filters.FILTERS and filters.parse("small,blurry") == {"small", "blurry"}
    assert filters.off_line(["small"]).startswith("Filters switched off: small pictures and action shots filter (sharp pictures down to 800 px")
    from wrf import ui_text

    assert set(ui_text.FILTER_TEXT) == set(ui_text.FILTER_HELP) == set(filters.FILTERS) - {"patents", "pdf_link"}  # (the search mode and the PDF dropdown are not tick boxes)
    assert ui_text.FILTER_TEXT["small"] == "Hide small pictures and action shots"


def _run(tmp_path, **kw):
    from wrf import pipeline

    return pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), **kw)


def test_fixtures_run_with_the_filter_off_lets_the_800_px_picture_in_and_says_so(tmp_path):
    base = _run(tmp_path / "a")
    report = _run(tmp_path / "b", allow=["small"])
    assert base.skipped_small == 2 and report.skipped_small == 1  # small_a (640 px) is still too small; small_b (800 px) is no longer
    assert report.filters_off == ["small"] and report.placed >= base.placed
    assert report.small_kept >= 1  # the 800 px picture is on the board, and the mark survived the scoring
    text = (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "small pictures and action shots filter" in text and "Small pictures:" in text and "ranked below the full-size ones" in text
    assert "Small pictures:" not in (runfiles.find(base.out_dir, "summary")).read_text(encoding="utf-8")


def test_cli_allow_small(tmp_path, monkeypatch, capsys):
    from wrf import __main__ as cli

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    assert cli.main(["Glock 17", "--provider", "fixtures", "--allow", "small"]) == 0
    assert "small pictures and action shots filter" in capsys.readouterr().out


def test_the_window_has_the_checkbox_ticked_by_default_and_remembers_it(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import ui

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    assert w.filter_checks["small"].isChecked() and w.filter_checks["small"].text() == "Hide small pictures and action shots"
    w.filter_checks["small"].setChecked(False)
    assert w.prefs.allow == ["small"]
    w2 = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    assert not w2.filter_checks["small"].isChecked()
