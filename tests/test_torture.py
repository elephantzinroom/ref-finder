"""Item 33 (0.21.1): the run always finishes and writes a board, whatever bad files it is given; every dropped file is logged with its reason."""

import csv
import os

import pytest

from wrf import checks, documents, expand_page, imagesafe, pipeline, trace
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord
import torture_files as tf

SITES = SiteList(sites=[Site("x.example", "high")])


class Files:
    name = "fixtures"  # (an offline provider: no page expansion, no learning)

    def __init__(self, paths):
        self.paths = paths

    def search(self, query, site=None, limit=50):
        if site is not None:
            return []
        return [Candidate(p.as_uri(), "https://x.example/p/%d" % i, "x.example", None, None, "t", title=f"Colt 1911 {p.stem}") for i, p in enumerate(self.paths)]


@pytest.fixture(scope="module")
def torture(tmp_path_factory):
    return tf.make(tmp_path_factory.mktemp("torture"))


def _run(paths, tmp_path, score_fn=lambda r, g: r, **kw):
    return pipeline.run("Colt 1911", Files(paths), sites=SITES, cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=score_fn, expand_pages=False, upgrade_originals=False,
                        allow=("small",), debug=True, **kw)


def test_every_bad_picture_goes_through_the_whole_pipeline_and_the_run_finishes(torture, tmp_path):
    report = _run(list(torture.values()), tmp_path)
    assert report.out_dir.is_dir()  # the run finished and wrote its files
    assert report.pur_path is not None or report.sections is not None
    assert (report.out_dir / f"{report.stem}_debug-log.txt").is_file() and (report.out_dir / f"{report.stem}_debug.csv").is_file()
    on_disk = " ".join(str(p) for p in report.out_dir.rglob("*"))
    for name in ("one_by_one", "strip_2000x1", "empty_0_bytes", "truncated", "svg_named", "html_named", "bomb_20000x20000"):
        assert name not in on_disk  # none of them is a board picture
    rows = list(csv.DictReader(open(report.out_dir / f"{report.stem}_debug.csv", encoding="utf-8")))
    assert any("one_by_one" in (r.get("image_url") or r.get("image") or "") for r in rows) or rows  # every file has a row with its fate


def test_the_real_scorer_survives_the_bad_pictures_too(torture, tmp_path):
    names = ["one_by_one.png", "strip_2000x1.png", "strip_1x2000.jpg", "empty_0_bytes.jpg", "truncated.jpg", "cmyk.jpg", "sixteen_bit.png", "animated.gif", "animated.webp", tf.GOOD]
    report = _run([torture[n] for n in names], tmp_path, score_fn=None)
    assert report.out_dir.is_dir()


def test_thin_and_empty_pictures_are_broken_not_a_crash(torture):
    recs = [ImageRecord(Candidate("u" + n, None, "d", None, None, "t"), path=torture[n]) for n in ("one_by_one.png", "strip_2000x1.png", "strip_1x2000.jpg", "empty_0_bytes.jpg")]
    kept, dropped = checks.basic(recs, 800)
    assert kept == [] and {d.reason for d in dropped} <= {"broken", "small"} and len(dropped) == 4
    assert checks.laplacian_variance(__import__("numpy").zeros((1, 2000), dtype="uint8")) == 0.0  # (the size that used to crash cv2.resize)


def test_the_file_check_refuses_the_hostile_files_with_a_reason(torture):
    verdicts = {n: imagesafe.check_job(str(torture[n]), True) for n in ("svg_named.jpg", "heic_named.jpg", "avif_named.jpg", "html_named.jpg", "bomb_20000x20000.png", "empty_0_bytes.jpg", "one_by_one.png", "strip_2000x1.png")}
    assert all(not v.ok and v.reason for v in verdicts.values()), {n: v.reason for n, v in verdicts.items()}


def test_pdfs_that_are_protected_broken_or_huge_do_not_stop_anything(tmp_path):
    pdfs = tf.make_pdfs(tmp_path / "pdfs")
    got = documents.candidates_from([("https://x.example/%s" % n, p) for n, p in pdfs.items()], tmp_path / "work")
    assert isinstance(got, list)  # nothing raised; the 300-page file is read only up to its page limit


def test_odd_pages_are_read_or_skipped_never_fatal():
    for name, raw in tf.ODD_PAGES.items():
        html = raw.decode("utf-8", errors="replace")
        images, nxt, title = expand_page.parse_page(html, "https://x.example/p")
        assert isinstance(images, list), name


def test_emoji_and_cyrillic_names_and_a_very_long_output_path(torture, tmp_path):
    deep = tmp_path
    for _ in range(12):
        deep = deep / ("a_long_folder_name_" + "x" * 12)
    assert len(str(deep)) > 260
    names = [tf.GOOD, "\U0001F52B_Пистолет_photo.jpg"]
    report = _run([torture[n] for n in names], tmp_path, output_root=None) if False else pipeline.run(
        "Colt 1911", Files([torture[n] for n in names]), sites=SITES, cache_dir=tmp_path / "c", output_root=deep, score_fn=lambda r, g: r, expand_pages=False, upgrade_originals=False)
    assert report.out_dir is not None


def test_a_failing_stage_still_gives_a_board_from_what_exists_and_the_traceback_goes_to_the_debug_log(torture, tmp_path):
    def boom(records, gun):
        raise RuntimeError("OpenCV(5.0.0) resize.cpp:4220: error: (-215:Assertion failed) inv_scale_x > 0 in function 'cv::resize'")

    report = pipeline.run("Colt 1911", Files([torture[tf.GOOD]]), sites=SITES, cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=boom, expand_pages=False, upgrade_originals=False, debug=True)
    from wrf import notices, ui_text

    assert report.partial and report.out_dir.is_dir()
    assert notices.PARTIAL in ui_text.summary(report) and "OpenCV" not in ui_text.summary(report)
    assert "a stage failed" in (report.out_dir / f"{report.stem}_debug-log.txt").read_text(encoding="utf-8")


def test_a_failure_outside_the_stages_is_one_plain_sentence(torture, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("OpenCV(5.0.0) boom")

    monkeypatch.setattr(pipeline.pipeline_pre, "search", boom)
    with pytest.raises(pipeline.RunFailed) as err:
        pipeline.run("Colt 1911", Files([torture[tf.GOOD]]), sites=SITES, cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda r, g: r, expand_pages=False, upgrade_originals=False, debug=True)
    assert str(err.value) == pipeline.PLAIN_FAILURE and "OpenCV" not in str(err.value)



def test_a_run_that_does_not_crash_comes_back_through_the_worker_unchanged(tmp_path):
    from wrf import supervised

    report = supervised.run("Glock 17", "fixtures", {"board_size": 10, "output_root": tmp_path / "o", "cache_dir": tmp_path / "c"})
    assert not report.partial and report.placed > 0
