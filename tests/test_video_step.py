"""V1: the "Include video frames" filter: free archives that allow downloading (Internet Archive, open licences only) + the user's own video files."""

import csv
import json
from pathlib import Path

import pytest

pytest.importorskip("scenedetect")

from wrf import config, filters, notices, pipeline, ui_text, video, video_archive, video_step, runfiles  # noqa: E402
from wrf.config import SiteList  # noqa: E402
from wrf.models import Scores  # noqa: E402
from tests.test_video import make_video  # noqa: E402

SEARCH = json.dumps({"response": {"docs": [
    {"identifier": "mosin-clip", "title": "Mosin Nagant at the range", "licenseurl": "https://creativecommons.org/licenses/by/4.0/", "creator": "A. Shooter"},
    {"identifier": "youtube-HR7cUFO", "title": "Mosin Nagant M44 Chapter 2", "licenseurl": "https://creativecommons.org/licenses/by/4.0/"},  # a copy of a YouTube video
    {"identifier": "no-licence", "title": "Mosin film"},  # no licence of its own: not used
    {"identifier": "old-film", "title": "Rifle drill 1943", "licenseurl": "http://creativecommons.org/publicdomain/mark/1.0/"},
    {"identifier": "closed", "title": "All rights", "licenseurl": "https://example.com/terms"},
]}})
META = json.dumps({"files": [
    {"name": "small.ogv", "format": "Ogg Video", "size": "1000000", "length": "200"},
    {"name": "big file.mp4", "format": "MPEG4", "size": "9000000", "length": "200"},
    {"name": "huge.mp4", "format": "MPEG4", "size": str(config.VIDEO_MAX_BYTES + 1), "length": "200"},
    {"name": "thumb.jpg", "format": "Thumbnail", "size": "5000"},
]})


def test_licence_urls_become_short_texts_and_closed_ones_are_not_used():
    assert video_archive.licence_text("https://creativecommons.org/licenses/by-sa/4.0/") == "CC BY-SA 4.0"
    assert video_archive.licence_text("http://creativecommons.org/publicdomain/mark/1.0/") == "Public Domain Mark 1.0"
    assert video_archive.licence_text("https://creativecommons.org/publicdomain/zero/1.0/") == "CC0 1.0"
    assert video_archive.licence_text("https://example.com/terms") == "" and video_archive.licence_text("") == ""


def test_the_search_keeps_open_licences_and_drops_platform_copies():
    hits = video_archive.parse_search(SEARCH)
    assert [h.url for h in hits] == ["https://archive.org/details/mosin-clip", "https://archive.org/details/old-film"]
    assert hits[0].licence == "CC BY 4.0" and hits[0].author == "A. Shooter" and hits[1].licence == "Public Domain Mark 1.0"
    assert video_archive.parse_search("not json") == [] and video_archive.parse_search("{}") == []


def test_the_file_picked_is_the_biggest_readable_one_under_the_cap():
    assert video_archive.pick_file(META) == ("big file.mp4", 9000000)
    too_long = json.dumps({"files": [{"name": "a.mp4", "format": "MPEG4", "size": "1000", "length": str(config.VIDEO_MAX_SECONDS + 1)}]})
    assert video_archive.pick_file(too_long) is None and video_archive.pick_file("oops") is None


def test_search_and_resolve_ask_the_site_politely_for_json():
    asked = []

    def fetch(url, kinds=("html",)):
        asked.append((url, kinds))
        return SEARCH if "advancedsearch" in url else META

    hits = video_archive.search("Mosin Nagant", fetch)
    assert asked[0][1] == ("json",) and "mediatype%3A%28movies%29" in asked[0][0] and "licenseurl" in asked[0][0]
    hit = video_archive.resolve(hits[0], fetch)
    assert hit.download == "https://archive.org/download/mosin-clip/big%20file.mp4"
    assert video_archive.search("x", lambda url, kinds=None: None) == []


class FakeFetcher:
    def __init__(self, allowed=True):
        self.ok, self.waits = allowed, []

    def allowed(self, url):
        return self.ok

    def wait(self, host):
        self.waits.append(host)
        return True


class FakeResponse:
    def __init__(self, chunks, status=200):
        self.chunks, self.status_code = chunks, status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_bytes(self, n=0):
        return iter(self.chunks)


def test_download_respects_robots_the_size_cap_and_leaves_no_part_file(tmp_path, monkeypatch):
    hit = video_archive.Hit("https://archive.org/details/x", "X", "archive.org", "CC BY 4.0", download="https://archive.org/download/x/a.mp4")
    monkeypatch.setattr(video_archive.httpx, "stream", lambda *a, **k: FakeResponse([b"abc", b"def"]))
    fetcher = FakeFetcher()
    path = video_archive.download(hit, tmp_path, fetcher)
    assert path.read_bytes() == b"abcdef" and fetcher.waits == ["archive.org"] and not list(tmp_path.glob("*.part"))
    assert video_archive.download(hit, tmp_path, FakeFetcher(allowed=False)) == path  # already there: no second download
    path.unlink()
    with pytest.raises(PermissionError):
        video_archive.download(hit, tmp_path, FakeFetcher(allowed=False))
    monkeypatch.setattr(config, "VIDEO_MAX_BYTES", 4)
    monkeypatch.setattr(video_archive.httpx, "stream", lambda *a, **k: FakeResponse([b"abc", b"def"]))
    with pytest.raises(ValueError):
        video_archive.download(hit, tmp_path, fetcher)
    assert not list(tmp_path.glob("*.part")) and not (tmp_path / "a.mp4").exists()
    monkeypatch.setattr(video_archive.httpx, "stream", lambda *a, **k: FakeResponse([], status=503))
    with pytest.raises(RuntimeError):
        video_archive.download(hit, tmp_path, fetcher)


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("vstep") / "own.mp4")


def _fill(paths):
    return [0.9] * len(paths)


def test_the_users_own_files_give_frames_without_any_download(clip, tmp_path):
    said = []
    res = video_step.run("Glock 17", use_archives=False, files=[str(clip)], work_dir=tmp_path, progress=said.append, fill_fn=_fill)
    assert res.own_files == 1 and res.frames == len(res.candidates) == 3 and res.downloaded == 0 and not res.errors
    c = res.candidates[0]
    assert c.page_url == clip.resolve().as_uri() and c.title == "own.mp4" and c.licence == "" and c.timestamp is not None
    assert "1 of your video files" in res.note() and "3 frames" in res.note()


def test_a_broken_file_never_stops_the_step_and_nothing_asked_does_nothing(clip, tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    res = video_step.run("Glock 17", use_archives=False, files=[str(bad), str(clip)], work_dir=tmp_path, progress=lambda m: None, fill_fn=_fill)
    assert res.frames == 3 and res.own_files == 1
    nothing = video_step.run("Glock 17", use_archives=False, files=[], work_dir=tmp_path, progress=lambda m: None)
    assert nothing.note().startswith("Video frames: none of your video files") and not nothing.candidates


def test_archive_videos_carry_their_licence_to_the_frames(clip, tmp_path, monkeypatch):
    hit = video_archive.Hit("https://archive.org/details/mosin-clip", "Mosin Nagant at the range", "archive.org", "CC BY 4.0", author="A. Shooter")
    bad = video_archive.Hit("https://archive.org/details/gone", "Gone", "archive.org", "CC BY 4.0")
    monkeypatch.setattr(video_archive, "search", lambda gun, fetch: [bad, hit])

    def resolve(h, fetch):
        if h is bad:
            return None
        h.download = "https://archive.org/download/mosin-clip/a.mp4"
        return h

    monkeypatch.setattr(video_archive, "resolve", resolve)
    monkeypatch.setattr(video_archive, "download", lambda h, d, f: clip)
    res = video_step.run("Mosin Nagant", use_archives=True, files=[], work_dir=tmp_path, progress=lambda m: None, fetcher=object(), fill_fn=_fill)
    assert res.found == 1 and res.downloaded == 1 and res.frames == 3
    c = res.candidates[0]
    assert c.licence == "CC BY 4.0 (Internet Archive)" and c.page_url == hit.url and c.title == "Mosin Nagant at the range (A. Shooter)"
    assert "1 of 1 open-licence videos from archive.org" in res.note()


def test_the_licence_and_video_page_reach_sources_csv_and_the_video_has_its_own_time(clip, tmp_path):
    class Nothing:
        name = "nothing"

        def search(self, query, site=None, limit=50):
            return []

    def score(recs, gun):
        return [_set(r) for r in recs]

    cands = video.frames_from_video(clip, "https://archive.org/details/mosin-clip", tmp_path / "fr", fill_fn=_fill, title="Glock 17 range video", licence="CC BY 4.0 (Internet Archive)")
    report = pipeline.run("Glock 17", Nothing(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=score, extra_candidates=cands)
    rows = list(csv.DictReader(open(runfiles.find(tmp_path / "o" / "glock-17", "sources"), newline="", encoding="utf-8")))
    assert rows and all(r["license"] == "CC BY 4.0 (Internet Archive)" and r["video_url"] == "https://archive.org/details/mosin-clip" for r in rows)
    assert "Glock 17 range video" in rows[0]["credit"]


def test_a_run_with_the_option_on_says_so_and_times_the_video_step_separately(clip, tmp_path, monkeypatch):
    class Nothing:
        name = "fixtures"  # offline: the archives are not asked

        def search(self, query, site=None, limit=50):
            return []

    monkeypatch.setattr(video, "clip_fill", _fill)
    monkeypatch.setattr(video_step.video, "clip_fill", _fill)
    said = []
    report = pipeline.run("Glock 17", Nothing(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda recs, gun: [_set(r) for r in recs],
                          allow=["video"], video_files=[str(clip)], progress=said.append)
    assert notices.VIDEO_ON in said and "video" in report.timings
    assert report.video_note.startswith("Video frames:") and "1 of your video files" in report.video_note
    assert "video" not in report.filters_off  # an opt-in, not a filter that is off
    assert "Video frames:" in (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "Video frames:" in ui_text.summary(report) and "Time:" in (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")


def _set(r):
    r.scores.right_gun, r.scores.angle = 0.9, {"three_quarter": 0.8}
    return r


def test_without_the_option_the_step_does_not_run(tmp_path):
    class Nothing:
        name = "nothing"

        def search(self, query, site=None, limit=50):
            return []

    said = []
    report = pipeline.run("Glock 17", Nothing(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda recs, gun: recs, progress=said.append)
    assert notices.VIDEO_ON not in said and report.video_note == "" and "video" not in report.timings


def test_the_filter_lists_know_the_video_option_is_an_opt_in():
    assert "video" in filters.FILTERS and filters.OPT_IN == ("video", "patents", "attachments", "pdf_link")
    assert filters.off_names(["video", "small"]) == ["small"] and filters.off_line(["video"]) == ""
    assert ui_text.FILTER_TEXT["video"] == "Include video frames"
    assert ui_text.FILTER_HELP["video"] == "Adds still frames from free video archives and any video files you add."
    assert notices.VIDEO_WARNING == "⚠ Makes each search considerably slower (often 10-15 extra minutes)."
    assert notices.warnings(False, 60, video=True) == [notices.VIDEO_WARNING]


def test_settings_remember_the_option_but_never_the_files(tmp_path):
    from wrf import settings

    path = tmp_path / "s.json"
    settings.save(settings.Settings(60, ["video", "small"], False, True, ["C:/clip.mp4"]), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["allow"] == ["small", "video"] and "video_files" not in data
    assert settings.load(path).allow == ["small", "video"] and settings.load(path).video_files == []


def test_the_window_has_the_option_off_by_default_with_its_warning_and_the_add_file_button(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

    from wrf import ui

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    box = w.filter_checks["video"]
    assert box.text() == "Include video frames" and not box.isChecked() and w.prefs.allow == []
    assert any(isinstance(x, QLabel) and x.text() == notices.VIDEO_WARNING for x in w.filters_box.findChildren(QLabel))
    box.setChecked(True)
    assert w.prefs.allow == ["video"]
    w.filter_checks["small"].setChecked(False)
    assert w.prefs.allow == ["small", "video"]
    w2 = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    assert w2.filter_checks["video"].isChecked() and not w2.filter_checks["small"].isChecked()
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: (["C:/a.mp4", "C:/b.mp4"], "")))
    assert w.video_label.text() == "" and w.video_clear.isHidden()
    w.video_button.click()
    assert w.video_files == ["C:/a.mp4", "C:/b.mp4"] and w.video_label.text() == "2 video files added" and not w.video_clear.isHidden()
    w.video_clear.click()
    assert w.video_files == [] and w.video_label.text() == ""


def test_cli_video_flags(tmp_path, monkeypatch, capsys, clip):
    from wrf import __main__ as cli

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    monkeypatch.setattr(video_step.video, "clip_fill", _fill)
    assert cli.main(["Glock 17", "--provider", "fixtures", "--video", "--video-file", str(clip)]) == 0
    out = capsys.readouterr().out
    assert notices.VIDEO_WARNING in out and "Video frames:" in out and "1 of your video files" in out
    assert "--video-source" not in cli.build_parser().format_help()  # developer option: not in --help


def test_the_selftest_reports_where_the_video_frames_landed(tmp_path):
    from wrf import ui_selftest

    (tmp_path / "sources.csv").write_text("file,section,video_url\na,side,\nb,angles,https://x/v\nc,extra:angles,https://x/v\nd,angles,file:///v.mp4\n", encoding="utf-8")
    assert ui_selftest.video_rows(tmp_path) == {"angles": 2, "extra:angles": 1} and ui_selftest.video_rows(tmp_path / "nope") == {}


def test_a_video_file_works_on_its_own_and_never_pulls_archive_videos(clip, tmp_path, monkeypatch):
    class Real:
        name = "builtin"  # a real provider: the archives WOULD be asked if the option were on

        def search(self, query, site=None, limit=50):
            return []

    def forbidden(*a, **k):
        raise AssertionError("the archive was asked although \"Include video frames\" is off")

    monkeypatch.setattr(video_archive, "search", forbidden)
    monkeypatch.setattr(video_step.video, "clip_fill", _fill)
    said = []
    report = pipeline.run("Glock 17", Real(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda recs, gun: [_set(r) for r in recs],
                          upgrade_originals=False, expand_pages=False, allow=[], video_files=[str(clip)], progress=said.append)
    assert notices.VIDEO_ON not in said and "1 of your video files" in report.video_note and "archive.org" not in report.video_note
    assert report.extra == 3 and "video" in report.timings


def test_the_selftest_ticks_the_video_option_only_when_asked(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from wrf import ui, ui_selftest

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.filter_checks["video"].setChecked(True)  # remembered from an earlier run
    monkeypatch.setattr(w.go, "click", lambda: None)
    monkeypatch.setattr("sys.argv", ["x", "--selftest", "AK-74", "--selftest-video-file", "C:/a.mp4"])
    ui_selftest.attach(app, w, "AK-74", None)
    assert not w.filter_checks["video"].isChecked() and w.video_files == ["C:/a.mp4"]
    monkeypatch.setattr("sys.argv", ["x", "--selftest", "AK-74", "--selftest-video"])
    ui_selftest.attach(app, w, "AK-74", None)
    assert w.filter_checks["video"].isChecked()
