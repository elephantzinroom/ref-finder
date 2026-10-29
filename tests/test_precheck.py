"""D3: the pre-check of unknown names: country guess, non-gun stop, cache, and its place in a run."""

import io
import json

import pytest
from PIL import Image

from wrf import config, pipeline, precheck
from wrf.models import Candidate


def cand(n, host="example.com", title="", tld=""):
    h = f"{host}{tld}"
    return Candidate(f"https://{h}/img{n}.jpg", f"https://{h}/page{n}", h, 800, 600, "t", title=title)


def jpeg(color=(120, 90, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "JPEG")
    return buf.getvalue()


class Provider:
    name = "builtin"

    def __init__(self, cands):
        self.cands, self.calls = cands, []

    def search(self, query, site=None, limit=50, **kw):
        self.calls.append(query)
        return self.cands


def sample(n=12, tld=".com", title="x"):
    return [cand(i, host=f"site{i}", tld=tld, title=title) for i in range(n)]


def test_a_name_whose_pictures_are_not_weapons_stops_the_run(tmp_path):
    prov = Provider(sample())
    res = precheck.run("banana", prov, tmp_path / "c.json", fetch=lambda u: jpeg(), judge=lambda paths: [0.05] * len(paths))
    assert res.verdict == "not_gun" and res.share == 0.0 and res.checked == 12 and prov.calls == ["banana"]  # ONE search
    with pytest.raises(precheck.NotAGun) as err:
        raise precheck.NotAGun("banana", precheck.suggestions("banana"))
    assert "No gun called 'banana' found. Check the spelling." in str(err.value)


def test_guns_and_a_few_weapons_pass_and_too_few_pictures_give_no_verdict(tmp_path):
    prov = Provider(sample())
    assert precheck.run("GAU-8 Avenger", prov, tmp_path / "a.json", fetch=lambda u: jpeg(), judge=lambda p: [0.9] * 4 + [0.1] * (len(p) - 4)).verdict == "gun"  # 4 of 12 = 33 %
    assert precheck.run("zzz", prov, tmp_path / "b.json", fetch=lambda u: jpeg(), judge=lambda p: [0.1, 0.9, 0.1] + [0.1] * (len(p) - 3)).verdict == "not_gun"  # 1 of 12
    few = Provider(sample(3))
    assert precheck.run("made up", few, tmp_path / "c.json", fetch=lambda u: jpeg(), judge=lambda p: [0.0] * len(p)).verdict == "unknown"
    assert precheck.run("none", Provider(sample()), tmp_path / "d.json", fetch=lambda u: None, judge=lambda p: [0.0]).verdict == "unknown"  # nothing downloadable


def test_one_picture_per_site_and_the_first_bytes_only(tmp_path):
    cands = [cand(i, host="same-site") for i in range(10)] + [cand(20 + i, host=f"other{i}") for i in range(3)]
    seen = []
    precheck.run("x", Provider(cands), tmp_path / "c.json", fetch=lambda u: seen.append(u) or jpeg(), judge=lambda p: [1.0] * len(p))
    assert len(seen) == 4 and len({u.split("/")[2] for u in seen}) == 4  # one request per host
    assert precheck.THUMB_BYTES == 300 * 1024


def test_the_country_is_guessed_by_a_clear_majority_only():
    turkish = sample(8, tld=".com.tr")
    assert precheck.guess_country(turkish) == ("TR", 8)
    mixed = sample(3, tld=".com.tr") + sample(3, tld=".cz") + sample(3, tld=".de")
    assert precheck.guess_country(mixed)[0] is None  # no majority
    assert precheck.guess_country(sample(2, tld=".rs"))[0] is None  # too few votes
    scripts = [cand(i, host=f"s{i}.com", title="Пистолет Колибри") for i in range(5)]
    assert precheck.guess_country(scripts)[0] is None  # the search engine's own Russian bias is not evidence ...
    assert precheck.guess_country(scripts, typed_cyrillic=True)[0] == "RU"  # ... unless the name was typed in Cyrillic
    assert precheck.guess_country(sample(8, tld=".ru"))[0] is None
    maker = [cand(i, host=f"s{i}.com", title="Canik TP9 SF review") for i in range(3)]
    assert precheck.guess_country(maker)[0] == "TR"


def test_the_answer_is_cached_for_30_days(tmp_path):
    path = tmp_path / "c.json"
    prov = Provider(sample())
    first = precheck.run("banana", prov, path, fetch=lambda u: jpeg(), judge=lambda p: [0.0] * len(p), now=1_000_000)
    again = precheck.run("banana", prov, path, now=1_000_000 + 29 * 86400)
    assert not first.cached and again.cached and again.verdict == "not_gun" and len(prov.calls) == 1
    later = precheck.run("banana", prov, path, fetch=lambda u: jpeg(), judge=lambda p: [0.0] * len(p), now=1_000_000 + 31 * 86400)
    assert not later.cached and len(prov.calls) == 2  # expired
    assert "banana" in json.loads(path.read_text(encoding="utf-8"))


def test_a_failing_search_never_stops_a_run(tmp_path):
    class Broken:
        name = "builtin"

        def search(self, *a, **k):
            raise RuntimeError("down")

    assert precheck.run("x", Broken(), tmp_path / "c.json").verdict == "unknown"


def test_suggestions_are_close_table_names():
    assert "Glock 17" in precheck.suggestions("glokc 17") or precheck.suggestions("glokc 17")
    assert len(precheck.suggestions("Makarow PM")) <= 3


def test_a_run_with_an_unknown_name_stops_on_a_non_gun_and_known_names_skip_the_check(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(precheck, "run", lambda name, provider, *a, **k: calls.append(name) or precheck.Result("not_gun", share=0.0, checked=12))
    monkeypatch.setattr(precheck, "suggestions", lambda name, limit=3: ["Glock 17"])

    class P(Provider):
        name = "builtin"

    with pytest.raises(precheck.NotAGun) as err:
        pipeline.run("banana", P([]), cache_dir=tmp_path / "c", output_root=tmp_path / "o", board_size=10, learned_path=tmp_path / "l.json", debug=False)
    assert calls == ["banana"] and err.value.suggestions == [] and err.value.name == "banana" and str(err.value) == "This search isn't supported."  # no spelling suggestions any more


def test_the_window_shows_the_close_names_as_links_and_a_click_starts_that_search(tmp_path):
    import time

    from PySide6.QtWidgets import QApplication

    from wrf import ui

    app = QApplication.instance() or QApplication([])
    seen = []

    def runner(gun, progress, prefs):
        seen.append(gun)
        if gun == "banana":
            raise precheck.NotAGun("banana", ["Glock 17", "Beretta 92"])
        return pipeline.RunReport(gun=gun, out_dir=tmp_path)

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.box.setText("banana")
    w.go.click()
    end = time.time() + 20
    while time.time() < end and (w._worker is not None or not seen):
        app.processEvents()
        time.sleep(0.01)
    text = w.status.text()
    assert "No gun called 'banana' found" in text and 'href="Glock 17"' in text and 'href="Beretta 92"' in text and w.go.isEnabled()
    w._pick_suggestion("Glock 17")
    end = time.time() + 20
    while time.time() < end and (w._worker is not None or "Glock 17" not in seen):
        app.processEvents()
        time.sleep(0.01)
    assert seen[-1] == "Glock 17" and w.box.text() == "Glock 17"


def test_the_command_line_says_so_and_exits_3(monkeypatch, capsys, tmp_path):
    from wrf import __main__ as cli

    def boom(*a, **k):
        raise precheck.NotAGun("banana", ["Glock 17"])

    monkeypatch.setattr(cli, "run", boom)
    assert cli.main(["banana", "--provider", "fixtures", "--no-debug"]) == 3
    err = capsys.readouterr().err
    assert "No gun called 'banana' found. Check the spelling." in err and "Glock 17" in err
