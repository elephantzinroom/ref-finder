"""Batch 14 (0.19.0): R38 rows of pictures in every section (both directions), R4 short wrapped notes, R6 helpers that need no CLIP."""

import math

import pytest
from PIL import Image

from wrf import config, orientation, paths, pur, pur_blocks, pur_columns, pur_notes, rivals, settings, sorter
from wrf.models import Candidate, ImageRecord, Placement


def rec(tmp_path, n, section="angles", label="", title="", source="t", page="https://p.example/x", w=700, h=500):
    f = tmp_path / f"{n}.png"
    if not f.exists():
        Image.new("RGB", (w, h), (40, 40, 40)).save(f)
    r = ImageRecord(Candidate(f"u/{n}", page, "p.example", None, None, source, title=title), width=w, height=h, path=f)
    r.placement = Placement(section, n, 0.5, label)
    return r


def board(tmp_path, n, section="angles"):
    return {section: [rec(tmp_path, i + 1, section) for i in range(n)]}


# ---- R38 ----------------------------------------------------------------------------------------------------------------

def test_a_section_wraps_into_rows_of_eight_with_the_heading_above_and_equal_heights(tmp_path):
    images, labels, size = pur.layout(board(tmp_path, 20))
    rows = sorted({round(i.y) for i in images})
    assert len(rows) == math.ceil(20 / 8) == 3
    per_row = [sum(1 for i in images if round(i.y) == y) for y in rows]
    assert per_row == [8, 8, 4] and {round(i.height) for i in images} == {round(pur.ROW_HEIGHT)}  # every picture of a row (and here of the board) has the same height
    assert labels[0].text == "Other angles (20)" and labels[0].y < min(i.y - i.height / 2 for i in images)


def test_the_number_per_row_is_the_users_choice_and_in_the_left_to_right_layout_it_is_the_number_per_column(tmp_path):
    b = board(tmp_path, 12)
    images, _, _ = pur.layout(b, 4)  # top to bottom: rows of 4
    assert sorted(sum(1 for i in images if round(i.y) == y) for y in {round(i.y) for i in images}) == [4, 4, 4]
    images, _, _ = pur_columns.layout(b, 4)  # left to right: columns of 4, filled downwards first
    xs = sorted({round(i.x) for i in images})
    assert len(xs) == 3 and [sum(1 for i in images if round(i.x) == x) for x in xs] == [4, 4, 4]
    first = sorted((i for i in images if round(i.x) == xs[0]), key=lambda i: i.y)
    assert [round(i.y) for i in first] == sorted(round(i.y) for i in first) and len({round(i.width) for i in images}) == 1  # one picture below the other; every picture of a column is as wide as the column
    h_images, h_labels, h_size = pur_columns.layout({"side": board(tmp_path, 3, "side")["side"], "angles": board(tmp_path, 3, "angles")["angles"]}, 8)
    assert len({round(l.y) for l in h_labels}) == 1 and h_labels[1].x > h_labels[0].x  # two blocks side by side, headings along the top


def test_a_max_board_in_the_left_to_right_layout_is_a_grid_of_columns(tmp_path):
    b = board(tmp_path, 200)
    _, _, (w, h) = pur_columns.layout(b, 8)
    col = pur.ROW_HEIGHT * pur_blocks.COLUMN_WIDTH_RATIO
    assert h < 8 * (pur.ROW_HEIGHT * pur_blocks.MAX_PICTURE_HEIGHT_RATIO + pur.GAP) and w == pytest.approx(25 * col + 24 * pur.GAP)  # 25 columns of 8 instead of 200 pictures stacked


def test_only_the_side_profiles_have_side_headings_left_first_and_the_rest_come_last_without_one(tmp_path):
    recs = [rec(tmp_path, 1, "side", "side:left"), rec(tmp_path, 2, "side", "side:left"), rec(tmp_path, 3, "side", "side:right"), rec(tmp_path, 4, "side", "side:other")]
    images, labels, _ = pur.layout({"side": recs}, 8)
    assert [round(i.y) for i in images].count(round(images[0].y)) == 2 and len({round(i.y) for i in images}) == 3  # left (2) / right (1) / the rest (1): three rows
    assert [l.text for l in labels][1:] == ["Left side (muzzle left) (2)", "Right side (muzzle right) (1)"]  # no heading for the rest, no "No side" anywhere
    ys = [l.y for l in labels]
    assert ys == sorted(ys)
    other = [rec(tmp_path, n, "angles", tag) for n, tag in ((11, "side:left"), (12, "side:right"), (13, "side:other"))]
    images, labels, _ = pur.layout({"angles": other}, 8)
    assert [l.text for l in labels] == ["Other angles (3)"] and len({round(i.y) for i in images}) == 1  # one block, one row, no sub-headings (the order is the sides')
    images, labels, _ = pur_columns.layout({"side": recs}, 8)
    assert [l.text for l in labels][1:] == ["Left side (muzzle left) (2)", "Right side (muzzle right) (1)"] and len({round(i.x) for i in images}) == 3  # columns: left, right, the rest


def test_the_picture_count_per_row_is_remembered_and_repaired():
    assert settings.Settings().per_row == 8 and settings.Settings(per_row=99).clamp().per_row == 30 and settings.Settings(per_row=1).clamp().per_row == 2
    paths.configure(settings.Settings(per_row=6))
    assert paths.per_row() == 6
    paths.override(per_row=10)
    assert paths.per_row() == 10
    paths.reset()
    assert paths.per_row() == 8


def test_the_preferences_dialog_has_the_number(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import ui_prefs

    app = QApplication.instance() or QApplication([])  # noqa: F841
    assert hasattr(ui_prefs, "QSpinBox") and "Pictures per row" in open(ui_prefs.__file__, encoding="utf-8").read()


# ---- R4 -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,clean", [
    ("AUTOMATIC PISTOL AND METHOD THEREOF", "Automatic pistol"),
    ("Apparatus for locking a bolt", "Locking a bolt"),
    ("Improved firearm magazine", "Firearm magazine"),
    ("Gun.", "Gun"),
    ("Method and apparatus for cooling a barrel", "Cooling a barrel"),
])
def test_patent_titles_are_cleaned(raw, clean):
    assert pur_notes.clean_patent_title(raw) == clean


def test_a_note_is_at_most_two_lines_no_wider_than_the_picture_and_centred(tmp_path):
    width = 700.0
    text = pur_notes.wrap_note("A very long name of a document that goes on and on and on and on and on", width)
    lines = text.split("\n")
    assert len(lines) == 2 and lines[-1].endswith("…") and all(len(l) <= pur_notes.chars_per_line(width) for l in lines)
    assert pur_notes.wrap_note("Short", width) == "Short" and pur_notes.wrap_note("", width) == ""
    x = pur_notes.centred_x(100.0, width, "Short")
    assert 100.0 < x < 100.0 + width / 2
    assert pur_notes.centred_x(100.0, width, "x" * 200) == 100.0  # a note as wide as the picture starts at its edge


def test_notes_of_neighbouring_pictures_cannot_overlap(tmp_path):
    recs = [rec(tmp_path, i, "patents", "", f"US{i}A: A rather long patent title about locking and unlocking parts ({i})", "patent", f"https://g/{i}") for i in range(1, 9)]
    images, labels, _ = pur.layout({"patents": recs}, 8)
    notes = sorted((l for l in labels if l.scale == pur.NOTE_SCALE), key=lambda l: l.x)
    assert len(notes) == 8
    for a, b in zip(notes, notes[1:]):
        width_a = max(len(line) for line in a.text.split("\n")) * pur_notes.CHAR_UNITS * pur_notes.NOTE_SCALE
        assert a.x + width_a <= b.x  # the estimated end of one note is before the start of the next
    assert all("US" not in l.text and "https" not in l.text for l in notes)  # number and link are not in the note


def test_the_picture_name_in_pureref_is_the_full_title(tmp_path):
    p = rec(tmp_path, 1, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent")
    m = rec(tmp_path, 2, "diagrams", "", "HK MP5 Operator's Manual", "pdf-diagram")
    s = rec(tmp_path, 3)
    assert pur_notes.picture_name(p) == "US4539889A: Automatic pistol (Gaston Glock, 1981)" and pur_notes.picture_name(m) == "HK MP5 Operator's Manual"
    assert pur_notes.picture_name(s) == "p.example"
    number, title, who = pur_notes.parse_patent(p.candidate.title)
    assert (number, title, who) == ("US4539889A", "Automatic pistol", "Gaston Glock, 1981")


def test_patents_html_lists_number_title_applicant_and_link(tmp_path):
    from wrf import patents

    recs = [rec(tmp_path, 1, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent", "https://patents.google.com/patent/US4539889A/en"),
            rec(tmp_path, 2, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent", "https://patents.google.com/patent/US4539889A/en")]
    path = patents.write_log({"patents": recs}, tmp_path)
    html = path.read_text(encoding="utf-8")
    assert html.count("<li>") == 1 and "US4539889A" in html and "Gaston Glock, 1981" in html and 'href="https://patents.google.com/patent/US4539889A/en"' in html
    assert patents.write_log({"patents": []}, tmp_path) is None


# ---- R6 -----------------------------------------------------------------------------------------------------------------

def test_a_tube_weapon_needs_a_much_surer_front_view_to_land_in_the_orthos_section():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"front": 0.7, "side": 0.1, "three_quarter": 0.1}
    assert sorter.assign_section(s) == "orthos" and sorter.assign_section(s, tube=True) != "orthos"
    s.angle["front"] = 0.9
    assert sorter.assign_section(s, tube=True) == "orthos"
    assert rivals.is_tube_weapon("RPG-7") and rivals.is_tube_weapon("Carl Gustaf M4") and not rivals.is_tube_weapon("AK-74")


def test_clean_side_views_are_no_longer_pushed_to_other_angles():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"side": 0.5, "three_quarter": 0.25, "front": 0.05}
    s.oblique = 0.8  # (0.65 was the old line)
    assert sorter.assign_section(s) == "side"
    s.oblique = 0.9
    assert sorter.assign_section(s) == "angles"
    assert config.STRAIGHT_MIN == 0.35 and config.OBLIQUE_MIN == 0.9


def test_the_old_wrong_convention_is_gone():
    text = open(orientation.__file__, encoding="utf-8").read()
    assert "muzzle RIGHT = the gun's RIGHT side" in text and "Muzzle left = the gun's RIGHT side" not in text
