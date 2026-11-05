"""0.21.2: the search runs in a worker process; a confirmed native crash is survived by a new worker that CONTINUES, and only confirmed crashes ever count against a picture."""

import json
import threading
import time

import pytest
from PIL import Image

from wrf import breadcrumb, checks, download, supervised
from wrf.models import Candidate
from wrf.pipeline import RunFailed
from wrf.resume import ResumeProvider, file_for


def test_a_decode_notes_its_picture_before_it_happens_and_parallel_decodes_are_all_noted(tmp_path):
    cache = tmp_path / "cache"
    breadcrumb.start(cache)
    f = tmp_path / "x.png"
    Image.new("RGB", (40, 30), "red").save(f)
    checks.load_gray(f)
    assert breadcrumb.inflight(cache) == [str(f)]
    gate, noted = threading.Event(), []

    def work(n):
        breadcrumb.mark(tmp_path / f"p{n}.jpg")  # one slot per thread
        noted.append(n)
        gate.wait(2)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(3)]
    [t.start() for t in threads]
    while len(noted) < 3:
        time.sleep(0.01)
    assert len(breadcrumb.inflight(cache)) == 4  # the main thread's picture and the three parallel ones
    gate.set()
    [t.join() for t in threads]
    breadcrumb.clear()
    assert breadcrumb.inflight(cache) == []
    breadcrumb.finish()
    assert not (cache / "inflight.json").exists()
    breadcrumb.start(None)


def test_only_a_confirmed_crash_counts_and_a_picture_is_skipped_after_two_of_them(tmp_path):
    cache = tmp_path / "cache"
    breadcrumb.start(cache)
    breadcrumb.mark(tmp_path / "left_behind.jpg")  # a run that is stopped, a closed app, a power cut: the note stays behind ...
    breadcrumb.start(cache)  # ... and the next run only removes it
    assert breadcrumb.inflight(cache) == [] and not (cache / "poison.json").exists()
    bad = cache / "images" / (download.cache_key("https://x.example/bad.jpg") + ".jpg")
    assert not supervised.looks_like_crash(1) and not supervised.looks_like_crash(0) and not supervised.looks_like_crash(None)
    assert supervised.looks_like_crash(-1073741819) and supervised.looks_like_crash(3221225477)
    assert not supervised.confirmed_crash(-1073741819, cache)  # an abnormal code alone is not enough: the worker's crash trace must say so
    breadcrumb.trace_file(cache).write_text("Windows fatal exception: access violation\n", encoding="utf-8")
    assert supervised.confirmed_crash(-1073741819, cache) and not supervised.confirmed_crash(1, cache)
    assert breadcrumb.record_crash(cache, [str(bad)]) == {bad.stem: 1}
    breadcrumb.reload(cache)
    assert not breadcrumb.is_poisoned("https://x.example/bad.jpg")  # one crash: only counted
    assert breadcrumb.record_crash(cache, [str(bad)]) == {bad.stem: 2}
    breadcrumb.reload(cache)
    assert breadcrumb.is_poisoned("https://x.example/bad.jpg") and not breadcrumb.is_poisoned("https://x.example/good.jpg")
    assert download.fetch_all([Candidate("https://x.example/bad.jpg", None, "x.example", None, None, "t")], tmp_path / "imgs") == []
    assert "SKIPPED" in breadcrumb.describe() and bad.stem in breadcrumb.describe()
    data = json.loads((cache / "poison.json").read_text(encoding="utf-8"))  # entries expire after 30 days
    data[bad.stem]["last"] -= 31 * 86400
    (cache / "poison.json").write_text(json.dumps(data), encoding="utf-8")
    breadcrumb.reload(cache)
    assert not breadcrumb.is_poisoned("https://x.example/bad.jpg")
    breadcrumb.start(None)


def test_a_native_crash_of_the_worker_is_survived_by_a_new_worker_that_continues(tmp_path):
    seen = []
    opts = {"board_size": 10, "output_root": tmp_path / "o", "cache_dir": tmp_path / "c", "_test_crash": True}
    report = supervised.run("Glock 17", "fixtures", opts, seen.append)
    assert report.partial and report.crash_recovered and report.out_dir.is_dir() and report.restart_seconds is not None
    assert any("continuing in a new worker" in m for m in seen)
    stem = "0" * 40
    assert json.loads((tmp_path / "c" / "poison.json").read_text(encoding="utf-8"))[stem]["crashes"] == 1  # counted once, not skipped yet
    breadcrumb.reload(tmp_path / "c")
    assert not breadcrumb.is_poisoned("x") and not list((tmp_path / "c").glob("resume_*.json"))  # (the resume file goes with the run)


def test_a_worker_that_is_killed_is_not_a_crash_and_poisons_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("WRF_TEST_KILL", "1")  # exit code 1 and no crash trace: what taskkill, the end of the session or a power cut look like
    with pytest.raises(RunFailed):
        supervised.run("Glock 17", "fixtures", {"board_size": 10, "output_root": tmp_path / "o", "cache_dir": tmp_path / "c"})
    assert not (tmp_path / "c" / "poison.json").exists()


def test_a_run_that_does_not_crash_comes_back_through_the_worker_unchanged(tmp_path):
    report = supervised.run("Glock 17", "fixtures", {"board_size": 10, "output_root": tmp_path / "o", "cache_dir": tmp_path / "c"})
    assert not report.partial and report.placed > 0 and not getattr(report, "crash_recovered", False)


def test_a_restarted_worker_is_answered_from_the_file_not_from_the_network(tmp_path):
    class Counting:
        name = "builtin"
        query_delay = 1.0

        def __init__(self):
            self.calls = 0

        def search(self, query, site=None, limit=50, **kw):
            self.calls += 1
            return [Candidate(f"https://x.example/{query}.jpg", None, "x.example", None, None, "t", title=query)]

    first = ResumeProvider(Counting(), file_for(tmp_path, "r1"))
    assert [c.image_url for c in first.search("a", engines="yandex")] == ["https://x.example/a.jpg"] and first._provider.calls == 1
    second = ResumeProvider(Counting(), file_for(tmp_path, "r1"))  # the restarted worker
    assert [c.image_url for c in second.search("a", engines="yandex")] == ["https://x.example/a.jpg"] and second._provider.calls == 0
    assert second.replayed == 1 and second.query_delay == 0.0 and second.name == "builtin"
    assert second.search("b")[0].title == "b" and second._provider.calls == 1  # a query it has not seen is asked


def test_save_debug_files_carries_the_last_crash_note_and_the_poison_list(tmp_path):
    from wrf import debug_zip
    import zipfile

    cache = tmp_path / "cache"
    cache.mkdir()
    assert debug_zip.make(None, tmp_path / "z", cache_dir=cache) is None  # nothing to save
    breadcrumb.start(cache)
    breadcrumb.mark(cache / "images" / "ab12.jpg")
    breadcrumb.trace_file(cache).write_text("Windows fatal exception: access violation\n  File x.py, line 3 in decode\n", encoding="utf-8")
    breadcrumb.save_crash_note(cache, -1073741819)
    breadcrumb.record_crash(cache, breadcrumb.inflight(cache))
    zip_path = debug_zip.make(None, tmp_path / "z", cache_dir=cache)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        note = z.read("last_crash.txt").decode()
    assert "last_crash.txt" in names and "picture_poison_list.txt" in names
    assert "0xC0000005" in note and "ab12.jpg" in note and "access violation" in note and "line 3 in decode" in note
    breadcrumb.start(None)
