"""Debug report (trace.py): debug.csv with one row per candidate, debug_log.txt, the CLI flag, the settings and the window tick."""

import csv
from pathlib import Path

from wrf import __main__ as cli, runfiles
from wrf import config, pipeline, settings, trace
from wrf.models import Candidate, ImageRecord, Scores
from wrf.providers.fixtures import FixturesProvider, fixture_scorer


def cand(url, **kw):
    return Candidate(url, "https://x.example/page", "x.example", None, None, "test", title=kw.pop("title", "t"), query=kw.pop("query", "q"), **kw)


def read(path):
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 with BOM
    return list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))


def test_a_trace_without_a_run_does_nothing():
    trace.current().drop([cand("u")], "stock", "x")  # no error, nothing recorded
    assert trace.current().scores([]) is None


def test_rows_verdicts_scores_and_final_rule_are_written(tmp_path):
    t = trace.Trace()
    a, b, c = cand("https://x.example/a.jpg", title="Stgw 57 — Gewehr"), cand("https://x.example/b.jpg"), cand("https://x.example/c.jpg")
    t.found([a, b, c])
    t.drop([b], "stock", "stock photo site")
    rec = ImageRecord(a, path=Path("a.jpg"), width=800, height=600, scores=Scores(right_gun=0.9, closeup=0.2, unrelated=0.1, angle={"front": 0.5}, condition={"rust": 0.3}))
    t.scores([rec])
    t.type_probs([rec], [[0.1, 0.8, 0.05, 0.05]], ("pistol", "rifle", "smg", "shotgun"))
    t.final(rec, "side", "board", "side 0.70 >= 0.45, not oblique (0.10)")
    t.log("hello")
    t.write(tmp_path)
    rows = {r["image_url"]: r for r in read(runfiles.find(tmp_path, "debug_csv"))}
    assert len(rows) == 3
    ra, rb, rc = rows[a.image_url], rows[b.image_url], rows[c.image_url]
    assert ra["title"] == "Stgw 57 — Gewehr" and ra["query"] == "q" and ra["provider"] == "test" and ra["page_url"] == "https://x.example/page"
    assert rb["v_stock"] == "DROP: stock photo site" and rb["v_gate"] == "" and rb["final_section"] == "" and rb["kept"] == "no"
    assert rb["deciding_rule"].startswith("stock:")
    assert ra["v_stock"] == "ok" and ra["v_gate"] == "ok" and ra["v_type"] == "ok"  # judged and passed
    assert ra["s_unrelated"] == "0.1" and ra["s_type_rifle"] == "0.8" and ra["s_angle_front"] == "0.5" and ra["s_condition_rust"] == "0.3"
    assert ra["s_view_ortho"] != "" and ra["final_section"] == "side" and ra["kept"] == "board" and "side 0.70" in ra["deciding_rule"]
    assert rc["deciding_rule"].startswith("not reached")  # nothing happened to it: the run ended first
    assert "hello" in (runfiles.find(tmp_path, "debug_log")).read_text(encoding="utf-8-sig")


def test_a_rewritten_address_stays_one_row():
    t = trace.Trace()
    original = cand("https://x.example/small.jpg")
    t.found([original])
    bigger = cand("https://x.example/big.jpg", fallback_url="https://x.example/small.jpg")
    t.drop([bigger], "download", "dead link")
    assert len(t.rows) == 1 and "download" in next(iter(t.rows.values()))["verdict"]


def test_the_first_drop_of_a_picture_counts():
    t = trace.Trace()
    c = cand("u")
    t.drop([c], "airsoft", "first")
    t.drop([c], "airsoft", "second")
    assert t.rows["u"]["verdict"]["airsoft"] == "DROP: first"


def test_a_fixtures_run_with_debug_writes_both_files_with_a_row_per_candidate(tmp_path):
    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                          score_fn=fixture_scorer(), debug=True)
    rows = read(runfiles.find(report.out_dir, "debug_csv"))
    assert len(rows) >= report.found - 3  # one per candidate the search found (a few share an address)
    by_verdict = {k: sum(1 for r in rows if r[k].startswith("DROP")) for k in ("v_stock", "v_airsoft", "v_size", "v_blur", "v_dedupe", "v_accessory")}
    assert by_verdict["v_stock"] == 1 and by_verdict["v_airsoft"] >= 1 and by_verdict["v_dedupe"] == report.duplicates
    assert sum(1 for r in rows if r["kept"] == "board") == report.placed
    assert all(r["deciding_rule"] for r in rows)  # every picture says why
    log = (runfiles.find(report.out_dir, "debug_log")).read_text(encoding="utf-8-sig")
    assert "searching" in log and "== run summary" in log and "found by the searches" in log


def test_without_debug_no_report_files_are_written(tmp_path):
    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                          score_fn=fixture_scorer())
    assert runfiles.find(report.out_dir, "debug_csv") is None and runfiles.find(report.out_dir, "debug_log") is None


def test_the_command_line_flags(tmp_path, monkeypatch):
    seen = []
    real_run = cli.run
    monkeypatch.setattr(cli, "run", lambda *a, **k: (seen.append(k.get("debug")), real_run(*a, **k))[1])
    monkeypatch.setattr(settings, "load", lambda path=None: settings.Settings(debug=False))
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "o")
    for flags, expected in (([], False), (["--debug"], True), (["--debug", "--no-debug"], False)):
        cli.main(["Glock 17", "--provider", "fixtures", "--board", "5", *flags])
        assert seen[-1] is expected, (flags, seen)


def test_settings_default_on_and_remembered(tmp_path):
    assert settings.Settings().debug is True
    path = tmp_path / "s.json"
    settings.save(settings.Settings(debug=False), path)
    assert settings.load(path).debug is False
    path.write_text("{}", encoding="utf-8")
    assert settings.load(path).debug is True  # an older settings file: on during testing


def test_the_window_has_a_debug_tick_inside_details(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import ui

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.show()
    app.processEvents()
    assert w.debug_box.isChecked() and not w.debug_box.isVisible()  # on by default, shown with Details
    w.details_button.setChecked(True)
    app.processEvents()
    assert w.debug_box.isVisible()
    w.debug_box.setChecked(False)
    assert settings.load(tmp_path / "s.json").debug is False
    w.details_button.setChecked(False)
    app.processEvents()
    assert not w.debug_box.isVisible()
    w.close()
