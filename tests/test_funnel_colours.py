"""Z: the funnel is readable GitHub-style: minus counts red, plus counts green, numbers right-aligned; the plain run summary stays plain."""

import re

from wrf import funnel, runfiles
from wrf.funnel import Step

STEPS = [Step("found by the searches", 352), Step("blurry", 300, 52), Step("added: full-size originals", 340, -40), Step("duplicates", 340, 0), Step("on the board", 60, 280)]


def test_the_plain_table_is_unchanged_and_right_aligned():
    lines = funnel.format_lines(STEPS)
    assert lines == ["found by the searches         352        ", "blurry                        300     -52", "added: full-size originals    340     +40",
                     "duplicates                    340       0", "on the board                   60    -280"]
    assert len({len(l) for l in lines}) == 1  # every number sits in the same columns


def test_html_paints_minus_red_and_plus_green_and_nothing_else():
    lines = funnel.format_lines(STEPS, "html")
    assert f'<span style="color:{funnel.RED}">   -52</span>' in lines[1] and f'<span style="color:{funnel.GREEN}">   +40</span>' in lines[2]
    assert "<span" not in lines[0] and "<span" not in lines[3]  # no count or a zero: no colour
    assert [re.sub(r"<[^>]+>", "", l) for l in lines] == funnel.format_lines(STEPS)  # same text and columns without the paint


def test_ansi_paints_for_a_console():
    lines = funnel.format_lines(STEPS, "ansi")
    assert funnel.ANSI_RED + "   -52" + funnel.ANSI_OFF in lines[1] and funnel.ANSI_GREEN + "   +40" + funnel.ANSI_OFF in lines[2]
    assert [re.sub(r"\x1b\[[0-9;]*m", "", l) for l in lines] == funnel.format_lines(STEPS)


def test_a_label_with_html_characters_is_escaped_in_the_details_block():
    html = funnel.details_html([], [Step("a & b <c>", 5, 1)], ["", "Biggest losses: a & b (1)."])
    assert "A &amp; b &lt;c&gt;" in html and "<table" in html and "Biggest losses: a &amp; b (1)." in html


def test_the_details_table_has_a_header_colours_and_a_last_row():
    html = funnel.details_html([], STEPS, [])
    assert "Step</th>" in html and "Change</th>" in html and "Left</th>" in html and funnel.RED in html and funnel.GREEN in html


def test_the_details_box_shows_the_colours_after_a_run_and_the_summary_file_stays_plain(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import config, pipeline, ui
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer())
    w._on_done(report)
    html = w.details.toHtml().lower()
    assert funnel.RED in html and "found by the searches" in w.details.toPlainText().lower() and "Weapon Reference Finder" not in w.details.toPlainText()
    plain = (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "<span" not in plain and "\x1b[" not in plain and "found by the searches" in plain
