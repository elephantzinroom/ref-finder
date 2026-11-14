"""Tests of what a run writes: the PureRef board and its notes, the summary, documents and patents.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from wrf import (ar_style, attachments, blocklist, checks, config, documents, filters, gather, games, gun_type, magazines, origin, patents, plan_view, precheck, pur,
                 relevance, rivals, search_name, sorter, subject_clip)
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
import math
from wrf import config, orientation, paths, pur, pur_blocks, pur_columns, pur_notes, rivals, settings, sorter
from wrf.models import Candidate, ImageRecord, Placement
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
import httpx
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import blocklist, funnel, gather, rivals, site_misses
from wrf.models import Candidate
from wrf.regions import Query
from wrf import blocklist, listings, reference_match, rivals, search_name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def rec_b13(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


INDEX = {"fn": {"names": ["fn"], "patents": [
    {"number": "US1A", "title": "Rifle", "assignee": "FN", "inventors": [], "year": 1953, "drawings": ["https://x/1.png"], "for": ["fal"]},
    {"number": "US2A", "title": "Pistol", "assignee": "FN", "inventors": [], "year": 1999, "drawings": ["https://x/2.png"], "for": ["five-seven"]},
    {"number": "US3A", "title": "Machine gun", "assignee": "FN", "inventors": [], "year": 2017, "drawings": ["https://x/3.png"]}]}}


FAMILIES = {"fal": {"term": "fn", "names": ["fal", "fn fal"]}, "five-seven": {"term": "fn", "names": ["five seven", "fn 57"]}}


def test_page_judge_has_a_class_for_drawings_that_are_not_about_a_gun():
    from wrf import documents_clip

    assert any("trench" in p for p in documents_clip.NOT_A_GUN_DRAWING)


def test_a_document_must_name_the_gun_or_be_about_firearms():
    keys = rivals.naming_keys("HK MP5")
    assert documents.text_names_gun("Operator's manual HK MP5 submachine gun", keys)
    assert documents.text_names_gun("The rifle has a barrel, a trigger, a receiver, a bolt and a magazine; the rifle's stock and sight " * 2, set())
    assert not documents.text_names_gun("Steem whitepaper: tokens, wallets, blockchain, consensus and staking rewards " * 20, keys)


def test_one_page_per_manual_a_manual_without_a_placed_page_is_not_saved_and_the_note_is_the_title(tmp_path):
    pdf = tmp_path / "m.pdf"
    Image.new("RGB", (900, 1200), "white").save(pdf, "PDF")
    pages = []
    for k in range(3):
        p = tmp_path / f"page{k}.png"
        Image.new("RGB", (400, 560), "white").save(p)
        pages.append(p)
    manual = documents.Manual("HK MP5 Operator's Manual", "https://s.example/mp5.pdf", path=pdf)
    placed = {"https://s.example/mp5.pdf"}
    saved = documents.save_manuals([manual], tmp_path / "out", placed)
    assert [m.saved_name for m in saved] == ["HK MP5 Operator_s Manual.pdf"]
    other = documents.Manual("Other", "https://s.example/o.pdf", path=pdf)
    assert documents.save_manuals([other], tmp_path / "out2", placed) == [] and documents.save_manuals([documents.Manual("X", "u", path=pdf, relevant=False)], tmp_path / "o3") == []
    r = rec_b13("HK MP5 Operator's Manual", page="https://s.example/mp5.pdf", source="pdf-diagram")
    note = pur.note_text(r, 300)
    assert "https://" not in note and note.count("\n") <= 1 and note.replace("\n", " ").startswith("HK MP5")
    long = rec_b13("A very long document name " * 8, page="https://s.example/mp5.pdf", source="pdf-diagram")
    assert pur.note_text(long, 300).count("\n") <= 1 and pur.note_text(long, 300).endswith("…")


def test_only_patents_tagged_for_the_searched_gun_are_shown_never_maker_only_matches():
    got = patents.candidates("FN FAL", "FN Herstal", terms=INDEX, families=FAMILIES)
    assert [c.page_url.split("/")[-2] for c in got] == ["US1A"]  # not the Five-seveN pistol patent, not the untagged machine gun
    assert patents.candidates("P90", "FN Herstal", terms=INDEX, families=FAMILIES) == []
    assert [c.page_url.split("/")[-2] for c in patents.candidates("x", terms=INDEX, families=FAMILIES, names=("Five-seveN",))] == ["US2A"]


def test_the_shipped_index_tags_glock_and_has_a_family_table():
    index = json.loads(Path(patents.INDEX).read_text(encoding="utf-8"))
    assert index["families"]["glock"]["names"] == ["glock"]
    glock = index["terms"]["glock"]["patents"]
    assert glock and all(p["for"] == ["glock"] for p in glock)
    assert all("for" in p for t in index["terms"].values() for p in t["patents"])
    assert patents.candidates("Glock 17") and patents.candidates("Colt AR-15") == []  # a maker with patents but no tagged ones for this gun


def test_only_the_first_sheet_of_a_patent_carries_the_note():
    sheets = [rec_b13(f"US1A: Pistol", page="https://patents.google.com/patent/US1A/en", source="patent", image=f"u/{k}") for k in range(3)]
    noted: set[str] = set()
    assert [pur.wants_note("patents", r, noted) for r in sheets] == [True, False, False]
    assert all(pur.wants_note("diagrams", r, set()) for r in sheets)


# ---- moved, unchanged, from the former tests/test_batch14.py ------------------------------------------------------------


def rec_b14(tmp_path, n, section="angles", label="", title="", source="t", page="https://p.example/x", w=700, h=500):
    f = tmp_path / f"{n}.png"
    if not f.exists():
        Image.new("RGB", (w, h), (40, 40, 40)).save(f)
    r = ImageRecord(Candidate(f"u/{n}", page, "p.example", None, None, source, title=title), width=w, height=h, path=f)
    r.placement = Placement(section, n, 0.5, label)
    return r


def board(tmp_path, n, section="angles"):
    return {section: [rec_b14(tmp_path, i + 1, section) for i in range(n)]}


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
    recs = [rec_b14(tmp_path, 1, "side", "side:left"), rec_b14(tmp_path, 2, "side", "side:left"), rec_b14(tmp_path, 3, "side", "side:right"), rec_b14(tmp_path, 4, "side", "side:other")]
    images, labels, _ = pur.layout({"side": recs}, 8)
    assert [round(i.y) for i in images].count(round(images[0].y)) == 2 and len({round(i.y) for i in images}) == 3  # left (2) / right (1) / the rest (1): three rows
    assert [l.text for l in labels][1:] == ["Left side (2)", "Right side (1)", "Side (direction unclear) (1)"]  # (0.26) the third group says so
    ys = [l.y for l in labels]
    assert ys == sorted(ys)
    other = [rec_b14(tmp_path, n, "angles", tag) for n, tag in ((11, "side:left"), (12, "side:right"), (13, "side:other"))]
    images, labels, _ = pur.layout({"angles": other}, 8)
    assert [l.text for l in labels] == ["Other angles (3)"] and len({round(i.y) for i in images}) == 1  # one block, one row, no sub-headings (the order is the sides')
    images, labels, _ = pur_columns.layout({"side": recs}, 8)
    assert [l.text for l in labels][1:] == ["Left side (2)", "Right side (1)", "Side (direction unclear) (1)"] and len({round(i.x) for i in images}) == 3  # columns: left, right, the rest


def test_the_picture_count_per_row_is_remembered_and_repaired():
    assert settings.Settings().per_row == 8 and settings.Settings(per_row=99).clamp().per_row == 30 and settings.Settings(per_row=1).clamp().per_row == 2
    paths.configure(settings.Settings(per_row=6))
    assert paths.per_row() == 6
    paths.override(per_row=10)
    assert paths.per_row() == 10
    paths.reset()
    assert paths.per_row() == 8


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
    recs = [rec_b14(tmp_path, i, "patents", "", f"US{i}A: A rather long patent title about locking and unlocking parts ({i})", "patent", f"https://g/{i}") for i in range(1, 9)]
    images, labels, _ = pur.layout({"patents": recs}, 8)
    notes = sorted((l for l in labels if l.scale == pur.NOTE_SCALE), key=lambda l: l.x)
    assert len(notes) == 8
    for a, b in zip(notes, notes[1:]):
        width_a = max(len(line) for line in a.text.split("\n")) * pur_notes.CHAR_UNITS * pur_notes.NOTE_SCALE
        assert a.x + width_a <= b.x  # the estimated end of one note is before the start of the next
    assert all("US" not in l.text and "https" not in l.text for l in notes)  # number and link are not in the note


def test_the_picture_name_in_pureref_is_the_full_title(tmp_path):
    p = rec_b14(tmp_path, 1, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent")
    m = rec_b14(tmp_path, 2, "diagrams", "", "HK MP5 Operator's Manual", "pdf-diagram")
    s = rec_b14(tmp_path, 3)
    assert pur_notes.picture_name(p) == "US4539889A: Automatic pistol (Gaston Glock, 1981)" and pur_notes.picture_name(m) == "HK MP5 Operator's Manual"
    assert pur_notes.picture_name(s) == "p.example"
    number, title, who = pur_notes.parse_patent(p.candidate.title)
    assert (number, title, who) == ("US4539889A", "Automatic pistol", "Gaston Glock, 1981")


def test_patents_html_lists_number_title_applicant_and_link(tmp_path):
    from wrf import patents

    recs = [rec_b14(tmp_path, 1, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent", "https://patents.google.com/patent/US4539889A/en"),
            rec_b14(tmp_path, 2, "patents", "", "US4539889A: Automatic pistol (Gaston Glock, 1981)", "patent", "https://patents.google.com/patent/US4539889A/en")]
    path = patents.write_log({"patents": recs}, tmp_path)
    html = path.read_text(encoding="utf-8")
    assert html.count("<li>") == 1 and "US4539889A" in html and "Gaston Glock, 1981" in html and 'href="https://patents.google.com/patent/US4539889A/en"' in html
    assert patents.write_log({"patents": []}, tmp_path) is None


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def window(tmp_path, runner=lambda *a: None):
    from wrf import ui

    return ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")


def test_the_newest_run_is_found_in_the_output_folder(tmp_path):
    old, new = tmp_path / "ak-74", tmp_path / "glock-17"
    for d in (old, new):
        d.mkdir()
    (old / "run_summary.txt").write_text("x")
    time.sleep(0.05)
    (new / "glock-17_2026-10-29_summary.txt").write_text("x")
    assert runfiles.newest_run(tmp_path) == new
    assert runfiles.log_files(None) == {"documents": None, "patents": None, "failed": None}


def test_the_funnel_is_a_table_with_the_agreed_columns_and_the_version_line_is_gone(app, tmp_path):
    from wrf.funnel import Step

    html = funnel.details_html([], [Step("found by the searches", 352), Step("blurry", 300, 52), Step("on the board", 60, 240)], [])
    assert html.count("<th") == 3 and "Step</th>" in html and "Change</th>" in html and "Left</th>" in html and "On the board" in html and funnel.RED in html
    src = Path(__file__).resolve().parents[1] / "src" / "wrf" / "ui.py"
    assert "details.setPlainText(version.line())" not in src.read_text(encoding="utf-8")


def test_engine_warnings_are_one_line(app):
    got = notices.engine_notices({"brave": "skipped for this run: captcha", "bing": "skipped for this run: HTTP 429"})
    assert got[1:] == ["Brave and Bing are limiting searches from your connection. Results may be thinner for a while, so try again later."] and got[0] == notices.NO_ENGINE  # (both are out: every engine of this health list)
    got = notices.engine_notices({"yandex": "ok (3 requests, 80 results)", "brave": "skipped for this run: captcha", "bing": "skipped for this run: HTTP 429"})
    assert got == ["Brave and Bing are limiting searches from your connection. Results may be thinner for a while, so try again later."]


def test_new_runs_name_their_files_gun_date_kind(tmp_path):
    now = datetime(2026, 10, 29, 23, 10)
    stem = runfiles.new_stem(tmp_path, "glock-17", now)
    assert stem == "glock-17_2026-10-29"
    assert [runfiles.name(stem, k) for k in runfiles.SUFFIX] == ["glock-17_2026-10-29.pur", "glock-17_2026-10-29_documents.html", "glock-17_2026-10-29_patents.html",
                                                                 "glock-17_2026-10-29_failed-sites.txt", "glock-17_2026-10-29_summary.txt", "glock-17_2026-10-29_debug.csv",
                                                                 "glock-17_2026-10-29_debug-log.txt", "glock-17_2026-10-29_sources.csv"]
    (tmp_path / "glock-17_2026-10-29_summary.txt").write_text("x")
    assert runfiles.new_stem(tmp_path, "glock-17", now) == "glock-17_2026-10-29_2310"  # a second run the same day adds the time
    assert runfiles.name(None, "documents") == "manuals.html" and runfiles.name(None, "failed") == "failed_downloads.txt"  # old runs keep their names


def test_find_knows_old_and_new_names_and_the_newest_wins(tmp_path):
    (tmp_path / "manuals.html").write_text("old")
    assert runfiles.find(tmp_path, "documents").name == "manuals.html"
    time.sleep(0.05)
    (tmp_path / "glock-17_2026-10-29_documents.html").write_text("new")
    assert runfiles.find(tmp_path, "documents").name == "glock-17_2026-10-29_documents.html" and runfiles.find(tmp_path, "patents") is None


def test_the_eta_is_a_range_from_history_or_a_default_and_follows_the_run():
    first = eta.Eta(60, False, [], 0.0)
    assert first.total == eta.effort.estimate_minutes(60, False) * 60 and first.text(0.0).startswith("about ")
    history = [{"board": 60, "deep": False, "seconds": 600, "stage_start": {"downloading": 180, "classifying": 350, "writing": 560}}] * 3
    e = eta.Eta(60, False, history, 100.0)
    assert e.total == 600 and e.text(100.0) == "about 8–12 min left"  # 480-750 s
    e.message("searching (20 queries)", 100.0)
    e.message("downloading 80 images", 100.0 + 360)  # twice as late as usual: the rest takes twice as long
    low, high = e.remaining(100.0 + 360)
    assert low > 600 and eta.range_text(30, 40) == "less than a minute left" and eta.range_text(170, 190) == "about 3 min left"
    assert eta.similar(history, 300, True) == [] and eta.keep([{"x": i} for i in range(20)], {"x": 99})[-1] == {"x": 99} and len(eta.keep([{}] * 20, {})) == eta.HISTORY_MAX
    assert e.record(100.0 + 700)["seconds"] == 700


def test_link_only_keeps_the_links_and_saves_no_pdf(tmp_path):
    from wrf import documents, pipeline_end
    from wrf.report import RunReport

    pdf = tmp_path / "m.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    m = documents.Manual(title="Manual", pdf_url="https://x/m.pdf", page_url="https://x/", path=pdf, relevant=True) if hasattr(documents, "Manual") else None
    report = RunReport(gun="g", out_dir=tmp_path / "o")
    report.out_dir.mkdir()
    report.manuals = [m]
    report.pdf_link_only = True
    report.stem = "g_2026-10-29"
    pipeline_end.save_manuals(report, report.out_dir, None)
    assert not (report.out_dir / "Diagrams & manuals").exists() and "link only" in (report.out_dir / "g_2026-10-29_documents.html").read_text(encoding="utf-8")
    assert funnel.manuals_line(report).startswith("Manuals: 1 linked, not saved;")  # the run summary says the same as the documents page (it said "1 saved")
    report.pdf_link_only = False
    assert funnel.manuals_line(report).startswith("Manuals: 1 saved;")  # the normal mode keeps its wording


def test_sizes_are_shown_in_the_chosen_unit(tmp_path):
    paths.configure(settings.Settings(cache_unit="MB"))
    assert paths.size_text(75.4) == "75 MB" and paths.size_text(9300) == "9300 MB"
    paths.configure(settings.Settings(cache_unit="GB"))
    assert paths.size_text(9523) == "9.3 GB" and paths.size_text(75.4) == "0.1 GB" and paths.size_text(2048) == "2.0 GB"
    paths.reset()
    from wrf.report import RunReport

    report = RunReport(gun="x", out_dir=tmp_path)
    report.cache_mb = 1500
    paths.configure(settings.Settings(cache_unit="MB"))
    assert funnel.cache_line(report).startswith("Cache: 1500 MB")
    paths.reset()


def test_the_boards_are_counted(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.txt").write_text("x")
    (tmp_path / "empty").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "y.txt").write_text("y")
    assert paths.board_count(tmp_path) == 2 and paths.board_count(tmp_path / "missing") == 0


def test_the_percentage_and_the_time_left_are_a_label_right_of_the_bar(app, tmp_path):
    from PySide6.QtCore import QRectF

    w = window(tmp_path)
    w.show()
    app.processEvents()
    assert not w.bar.isTextVisible() and w.bar_text.text() == "0%"
    assert w.bar.geometry().right() < w.bar_text.geometry().left() and w.bar.height() == w.bar_text.height() or abs(w.bar.geometry().center().y() - w.bar_text.geometry().center().y()) <= 2
    import time

    from wrf import eta

    w._eta = eta.Eta(60, False, [], time.monotonic())
    w.bar.setValue(5)
    assert w.bar_text.text().startswith("5%  about ") and w.bar_text.text().endswith("min left")
    w._eta = eta.Eta(60, False, [{"board": 60, "deep": False, "seconds": 9999999, "stage_start": {}}], time.monotonic())
    w.bar.setValue(6)
    assert w.bar_text.fontMetrics().horizontalAdvance(w.bar_text.text()) <= w.bar_text.width() and w.bar.width() > 150  # a long text is cut, the bar keeps its room
    w._eta = None
    w.close()


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def test_the_pureref_tip_is_in_the_finish_message_the_summary_and_at_the_top_of_the_board(tmp_path):
    from PIL import Image

    from wrf import pur, ui_text
    from wrf.models import Placement
    from wrf.report import RunReport

    assert notices.PUREREF_TIP == "Tip: in PureRef, select any picture and press Ctrl+Shift+O to open the page it came from."
    done = RunReport(gun="Glock 17", out_dir=tmp_path, sections={"side": 1})
    done.pur_path = tmp_path / "x.pur"
    assert ui_text.summary(done).endswith(notices.PUREREF_TIP)
    f = tmp_path / "a.png"
    Image.new("RGB", (60, 40), "white").save(f)
    r = ImageRecord(Candidate("u", "https://p.example/page", "p.example", None, None, "t"), width=60, height=40, path=f)
    r.placement = Placement("side", 1, 0.5)
    out = tmp_path / "b.pur"
    pur.write_board({"side": [r]}, out)
    data = out.read_bytes()
    assert notices.BOARD_TIP.encode("utf-16-be") in data and "in PureRef" not in notices.BOARD_TIP  # (on the board itself: already inside PureRef)
    assert pur.source_of(r) == "https://p.example/page"  # the picture stores the page it came from: what Ctrl+Shift+O opens


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def cand_h0211(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


def _board_with_one_picture_per_section(tmp_path):
    f = tmp_path / "a.png"
    Image.new("RGB", (300, 200), "white").save(f)
    board = {}
    for name in ("side", "angles", "closeups", "wear", "accessories", "disassembled", "magazines"):
        r = ImageRecord(cand_h0211(name), path=f, width=300, height=200)
        r.placement = Placement(name, 1)
        board[name] = [r]
    return board


@pytest.mark.parametrize("direction", ["vertical", "horizontal"])
def test_no_two_headings_or_heading_and_picture_overlap_on_a_board_with_one_picture_per_section(tmp_path, direction):
    board = _board_with_one_picture_per_section(tmp_path)
    if direction == "horizontal":
        from wrf import pur_columns

        images, labels, _ = pur_columns.layout(board, 8)
    else:
        images, labels, _ = pur.layout(board, 8)
    boxes = [(lb.x, lb.y, lb.x + pur_blocks.heading_width(lb.text), lb.y + pur.LABEL_BAND * 0.6, lb.text) for lb in labels if not lb.scale]
    boxes += [(i.x - i.width / 2, i.y - i.height / 2, i.x + i.width / 2, i.y + i.height / 2, "picture") for i in images]
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            x0, y0, x1, y1, _ = boxes[a]
            u0, v0, u1, v1, _ = boxes[b]
            assert not (x0 < u1 and u0 < x1 and y0 < v1 and v0 < y1), (boxes[a], boxes[b])


def test_headings_are_short():
    assert pur.SECTION_LABELS["accessories"] == "Accessories" and all(len(v) <= 24 for v in pur.SECTION_LABELS.values())


def test_a_board_picture_is_stored_at_4000_px_at_most_and_the_blob_is_not_kept_twice(tmp_path):
    from wrf import pur

    Image.new("RGB", (5000, 3000), (10, 20, 30)).save(tmp_path / "big.jpg")
    png, w, h = pur.to_png(tmp_path / "big.jpg")
    assert max(w, h) == 4000 and pur.PUR_MAX_SIDE == 4000
    img = pur._Image(png, 0, 0, 100, 60, w, h)
    pur._build([img], [], (100, 60))
    assert img.png == b""  # released once it is in the file buffer


# ---- moved, unchanged, from the former tests/test_hotfix_r18c.py ------------------------------------------------------------


def test_the_funnel_has_both_site_rows():
    r = RunReport(gun="x", out_dir=None)
    r.found, r.site_other, r.site_unnamed = 30, 4, 2
    steps = funnel.build(r)
    assert [s.label for s in steps[1:3]] == ["site query: other site, gun not named", "site query: on the site, gun not named"]
    assert steps[1].dropped == 4 and steps[2].dropped == 2 and steps[2].left == 24


# ---- moved, unchanged, from the former tests/test_addons_vz.py ------------------------------------------------------------


def test_a_price_list_or_catalogue_is_not_a_manual_but_a_parts_drawing_and_an_unlabelled_document_stay():
    from wrf import documents

    assert not documents.looks_like_manual("Stoeger Canada 2026 PRICE LIST", "https://x.example/price-list.pdf", "Benelli M3 $999")
    assert not documents.looks_like_manual("Catalogue 2025", "https://x.example/c.pdf", "")
    assert documents.looks_like_manual("Benelli M3 owner's manual", "https://x.example/m3.pdf", "")
    assert documents.looks_like_manual("Benelli M3 parts list", "https://x.example/parts.pdf", "price list at the end")  # says parts list: stays
    assert documents.looks_like_manual("Bedienungsanleitung M3", "https://x.example/a.pdf", "")
    assert documents.looks_like_manual("m3", "https://x.example/m3.pdf", "")  # says neither: as before
