import csv

from wrf import __main__ as cli
from wrf import config, download, pipeline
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
    # one list per query; u2 appears only in the first query that returned it
    assert [[c.image_url for c in lst] for lst in got] == [["u1", "u2"], ["u3"]]


def _cands(prefix, n):
    return [Candidate(f"{prefix}{i}", None, "d", None, None, "t") for i in range(n)]


def test_interleave_splits_cap_evenly_and_hands_back_unused_share():
    plain, site_a, site_b = _cands("p", 10), _cands("a", 3), _cands("b", 1)
    even = pipeline.interleave([plain, site_a, site_b], cap=6)
    assert [c.image_url for c in even] == ["p0", "a0", "b0", "p1", "a1", "p2"]
    # site_b ran dry after one image: its share went to the others, order stays fair
    everything = pipeline.interleave([plain, site_a, site_b])
    assert len(everything) == 14
    assert [c.image_url for c in everything[:3]] == ["p0", "a0", "b0"]
    assert pipeline.interleave([], cap=5) == []
    assert pipeline.interleave([[], []], cap=5) == []


def test_plain_query_cannot_crowd_out_site_queries(tmp_path):
    class Skewed:
        name = "skewed"

        def search(self, query, site=None, limit=50):
            n = 30 if site is None else 3
            return [
                Candidate(f"file:///nowhere/{site}_{i}.jpg", None, site or "plain.example", None, None, "t")
                for i in range(n)
            ]

    sites = SiteList(sites=[Site("a.example", "high"), Site("b.example", "high")])
    report = pipeline.run(
        "X", Skewed(), sites=sites, max_images=9,
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda r, g: r,
    )
    assert report.queries == 3 and report.candidates == 9
    # all 9 were attempted (and failed to download: files do not exist), 3 from each query
    assert report.download_failed == 9


def test_default_query_budget_is_twelve():
    assert config.MAX_QUERIES == 12


def test_fixtures_run_end_to_end(tmp_path):
    report = pipeline.run(
        "Glock 17",
        FixturesProvider(),
        sites=config.load_sites(),
        cache_dir=tmp_path / "cache",
        output_root=tmp_path / "output",
        score_fn=fixture_scorer(),
    )
    assert report.found == 17 and report.skipped_small == 2  # small_a/b: size known up front
    assert report.candidates == 15 and report.downloaded == 15 and report.download_failed == 0
    assert report.dropped == {"blurry": 2, "broken": 1}
    assert report.duplicates == 3
    assert report.unsafe == 1  # flagged.jpg: content filter
    assert report.wrong_gun == 1
    assert report.sections == {"side": 2, "orthos": 2, "angles": 1, "closeups": 1, "wear": 1}
    out = tmp_path / "output" / "glock-17"
    assert report.out_dir == out
    for section, n in report.sections.items():
        assert len(list((out / section).glob("*.jpg"))) == n
    with open(out / "sources.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == report.placed == 7
    # the flagged image is never saved anywhere: not in cache, folders, csv or board
    flagged_uri = (FixturesProvider().dir / "flagged.jpg").resolve().as_uri()
    assert download.cached_path(flagged_uri, tmp_path / "cache") is None
    assert not any("flagged" in p.name for p in (tmp_path / "output").rglob("*"))
    assert all(r["image_url"] != flagged_uri for r in rows)
    assert not any(p.stat().st_size == (FixturesProvider().dir / "flagged.jpg").stat().st_size
                   for p in (tmp_path / "output").rglob("*.jpg"))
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
    assert report.skipped_small == 0 and report.candidates == 17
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
    assert "removed by content filter: 1" in text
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
