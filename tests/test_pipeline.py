import csv

from wrf import __main__ as cli
from wrf import config, pipeline
from wrf.config import Site, SiteList
from wrf.models import Candidate
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

SITES = SiteList(
    sites=[Site("low.example", "low"), Site("high.example", "high"), Site("mid.example", "medium")]
)


def test_build_queries_order_and_cap():
    q = pipeline.build_queries("Glock 17", SITES, 10)
    assert q == [
        ("Glock 17", None),
        ("Glock 17", "high.example"),
        ("Glock 17", "mid.example"),
        ("Glock 17", "low.example"),
    ]
    assert pipeline.build_queries("Glock 17", SITES, 2) == q[:2]
    assert pipeline.build_queries("Glock 17", SITES, 0) == q[:1]  # always at least the plain query
    assert pipeline.build_queries("x", SiteList(), 6) == [("x", None)]


def test_gather_merges_and_dedupes_by_image_url():
    class Fake:
        name = "fake"

        def search(self, query, site=None, limit=50):
            urls = ["u1", "u2"] if site is None else ["u2", "u3"]
            return [Candidate(u, None, "d", None, None, "fake") for u in urls]

    got = pipeline.gather(Fake(), [("q", None), ("q", "s.example")])
    assert [c.image_url for c in got] == ["u1", "u2", "u3"]


def test_fixtures_run_end_to_end(tmp_path):
    report = pipeline.run(
        "Glock 17",
        FixturesProvider(),
        sites=config.load_sites(),
        cache_dir=tmp_path / "cache",
        output_root=tmp_path / "output",
        score_fn=fixture_scorer(),
    )
    assert report.found == 16 and report.skipped_small == 2  # small_a/b: size known up front
    assert report.candidates == 14 and report.downloaded == 14 and report.download_failed == 0
    assert report.dropped == {"blurry": 2, "broken": 1}
    assert report.duplicates == 3
    assert report.wrong_gun == 1
    assert report.sections == {"side": 2, "orthos": 2, "angles": 1, "closeups": 1, "wear": 1}
    out = tmp_path / "output" / "glock-17"
    assert report.out_dir == out
    for section, n in report.sections.items():
        assert len(list((out / section).glob("*.jpg"))) == n
    with open(out / "sources.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == report.placed == 7
    assert report.pur_path == out / "glock-17.pur" and report.pur_path.stat().st_size > 10_000
    assert report.pur_error is None
    # listed high-priority sites outrank unlisted ones in the same section
    side = [r for r in rows if r["section"] == "side"]
    assert side[0]["domain"] == "smugmug.com"


def test_unknown_size_is_still_downloaded_and_checked(tmp_path):
    class NoSizes(FixturesProvider):
        def search(self, query, site=None, limit=50):
            out = super().search(query, site, limit)
            for c in out:
                c.width = c.height = None
            return out

    report = pipeline.run(
        "Glock 17", NoSizes(), sites=SiteList(),
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(),
    )
    assert report.skipped_small == 0 and report.candidates == 16
    assert report.dropped == {"small": 2, "blurry": 2, "broken": 1}  # caught after download


def test_max_images_caps_candidates(tmp_path):
    report = pipeline.run(
        "Glock 17",
        FixturesProvider(),
        sites=SiteList(),
        max_images=4,
        cache_dir=tmp_path / "c",
        output_root=tmp_path / "o",
        score_fn=fixture_scorer(),
    )
    assert report.candidates == 4 and report.downloaded == 4


def test_cli_fixtures_prints_report_and_writes_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    opened = []
    monkeypatch.setattr(cli.launch, "open_board", lambda p: opened.append(p) or True)
    assert cli.main(["Glock 17", "--provider", "fixtures"]) == 0
    text = capsys.readouterr().out
    assert "7 images placed" in text and "sections: side 2, orthos 2" in text
    assert (tmp_path / "output" / "glock-17" / "sources.csv").is_file()
    assert opened == [tmp_path / "output" / "glock-17" / "glock-17.pur"]


def test_board_failure_keeps_folders(tmp_path, monkeypatch):
    def boom(board, path):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline.pur, "write_board", boom)
    report = pipeline.run(
        "Glock 17", FixturesProvider(), sites=SiteList(),
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(),
    )
    assert report.pur_path is None and "disk full" in report.pur_error
    assert (tmp_path / "o" / "glock-17" / "sources.csv").is_file()


def test_cli_reports_errors_plainly(monkeypatch, capsys):
    def boom(name):
        raise RuntimeError("SearXNG is not running")

    monkeypatch.setattr(cli, "make_provider", boom)
    assert cli.main(["Glock 17"]) == 1
    assert "SearXNG is not running" in capsys.readouterr().err


def test_cli_rejects_unknown_provider():
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["Glock 17", "--provider", "serpapi"])
