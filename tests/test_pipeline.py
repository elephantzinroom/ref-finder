import csv

import pytest

from wrf import __main__ as cli, runfiles
from wrf import config, download, pipeline
from wrf.config import Site, SiteList
from wrf.models import Candidate
from wrf.regions import Query
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

SITES = SiteList(
    sites=[Site("low.example", "low"), Site("high.example", "high"), Site("mid.example", "medium")]
)


def test_gather_pauses_between_queries_only():
    class Slow:
        name = "slow"
        query_delay = 0.7

        def search(self, query, site=None, limit=50):
            return []

    pauses = []
    pipeline.gather(Slow(), [Query("a"), Query("b"), Query("c")], sleep=pauses.append)
    assert pauses == [0.7, 0.7]  # between queries, never before the first
    pauses.clear()
    pipeline.gather(FixturesProvider(), [Query("a"), Query("b")], sleep=pauses.append)
    assert pauses == []  # providers without a delay are not slowed down


def test_gather_merges_and_dedupes_by_image_url():
    class Fake:
        name = "fake"

        def search(self, query, site=None, limit=50):
            urls = ["u1", "u2"] if site is None else ["u2", "u3"]
            return [Candidate(u, None, "d", None, None, "fake") for u in urls]

    got = pipeline.gather(Fake(), [Query("q"), Query("q", site="s.example")])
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
    assert report.queries >= 8  # plain + 2 sites + details + regional queries
    assert report.candidates == 9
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
    assert report.found == 21 and report.skipped_small == 2  # small_a/b: size known up front
    # hard filters run before download: stock site + airsoft title never leave the search stage
    assert report.blocked_stock == 1 and report.blocked_text == 1 and report.fake_image == 1
    assert report.candidates == 17 and report.downloaded == 17 and report.download_failed == 0
    assert report.dropped == {"blurry": 2, "broken": 1}
    assert report.duplicates == 3
    assert report.unsafe == 1  # flagged.jpg: content filter
    assert report.collages == 1  # collage.jpg: layout filter
    assert report.wrong_gun == 1
    # the one fixture that scores "worn" 0.5-0.85 is no longer wear (WORN_MIN is 0.85 since 2026-10-19): it is an ordinary angle shot
    assert report.sections == {"side": 2, "orthos": 2, "angles": 2, "closeups": 1, "wear": 0, "disassembled": 0, "magazines": 0, "diagrams": 0, "accessories": 0}
    out = tmp_path / "output" / "glock-17"
    assert report.out_dir == out
    for section, n in report.sections.items():
        assert len(list((out / section).glob("*.jpg"))) == n
    with open(runfiles.find(out, "sources"), newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == report.placed == 7
    # the flagged image is never saved anywhere: not in cache, folders, csv or board
    flagged_uri = (FixturesProvider().dir / "flagged.jpg").resolve().as_uri()
    assert download.cached_path(flagged_uri, tmp_path / "cache") is None
    for blocked in ("stock_site.jpg", "airsoft_titled.jpg"):  # text layer: never even downloaded
        uri = (FixturesProvider().dir / blocked).resolve().as_uri()
        assert download.cached_path(uri, tmp_path / "cache") is None
        assert all(r["image_url"] != uri for r in rows)
    assert not any("flagged" in p.name for p in (tmp_path / "output").rglob("*"))
    assert all(r["image_url"] != flagged_uri for r in rows)
    assert not any(p.stat().st_size == (FixturesProvider().dir / "flagged.jpg").stat().st_size
                   for p in (tmp_path / "output").rglob("*.jpg"))
    assert report.pur_path == runfiles.find(out, "board") and report.pur_path.name.startswith("glock-17_20") and report.pur_path.suffix == ".pur" and report.pur_path.stat().st_size > 10_000
    assert report.pur_error is None
    # offline fixtures never follow (made-up) source pages
    assert report.upgrade_tried == 0 and report.upgraded == 0
    # per-section long-side pixel sizes: (min, median, max)
    assert report.section_sizes["side"] == (1500, 1600, 1600)
    assert set(report.section_sizes) == {"side", "orthos", "angles", "closeups"}
    # listed high-priority sites outrank unlisted ones in the same section
    side = [r for r in rows if r["section"] == "side"]
    assert side[0]["domain"] == "smugmug.com"


def test_thumbnail_is_replaced_by_the_source_pages_original(tmp_path):
    import io

    import httpx
    from PIL import Image

    class Engine:
        name = "engine"

        def search(self, query, site=None, limit=50):
            if query != "X":
                return []
            return [
                # engine says 400x300: a thumbnail, never downloaded; page has the original
                Candidate("http://t.test/thumb1.jpg", "http://page.test/one", "page.test", 400, 300, "e"),
                # no size reported, downloads small, page has the original too
                Candidate("http://t.test/thumb2.jpg", "http://page.test/two", "page.test", None, None, "e"),
            ]

    def jpeg(size):
        buf = io.BytesIO()
        Image.new("RGB", size, (90, 40, 40)).save(buf, "JPEG")
        return buf.getvalue()

    def handler(req):
        if req.url.host == "page.test":
            n = req.url.path.strip("/")
            return httpx.Response(
                200, text=f'<meta property="og:image" content="http://big.test/{n}.jpg">',
                headers={"content-type": "text/html"},
            )
        if req.url.path.startswith("/thumb"):
            return httpx.Response(200, content=jpeg((400, 300)), headers={"content-type": "image/jpeg"})
        # two different originals so dedupe keeps both
        from PIL import ImageDraw

        im = Image.new("RGB", (1800, 1200), (20, 20, 20))
        d = ImageDraw.Draw(im)
        for k in range(60):
            x = (k * 53 + (0 if req.url.path == "/one.jpg" else 400)) % 1700
            d.rectangle([x, k * 15 % 1100, x + 90, k * 15 % 1100 + 70], fill=(255 - k * 3, k * 4, 128))
        buf = io.BytesIO()
        im.save(buf, "JPEG")
        return httpx.Response(200, content=buf.getvalue(), headers={"content-type": "image/jpeg"})

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun = 0.9
            r.scores.angle = {"three_quarter": 0.7}
        return recs

    report = pipeline.run(
        "X", Engine(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
        score_fn=score, upgrade_originals=True,
        download_kwargs={"delay": 0, "transport": httpx.MockTransport(handler)},
    )
    assert report.skipped_small == 1 and report.dropped == {"small": 1}
    assert report.upgrade_tried == 2 and report.upgraded == 2
    assert report.placed == 2
    sizes = [v for v in report.section_sizes.values()]
    assert all(s[2] == 1800 for s in sizes)  # real pixel size of the originals, not thumbnails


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
    assert report.skipped_small == 0 and report.candidates == 19  # 21 minus 2 blocked by text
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
    assert "removed by content filter: 1" in text and "collages/text: 1" in text
    assert "stock/watermark 1 | airsoft/replica by text 1, by image 1" in text
    assert (runfiles.find(tmp_path / "output" / "glock-17", "sources")).is_file()
    assert opened == [runfiles.find(tmp_path / "output" / "glock-17", "board")]


def test_board_failure_keeps_folders(tmp_path, monkeypatch):
    def boom(board, path, *direction):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline.pur, "write_board", boom)
    report = pipeline.run(
        "Glock 17", FixturesProvider(), sites=SiteList(),
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(),
    )
    assert report.pur_path is None and "disk full" in report.pur_error
    assert (runfiles.find(tmp_path / "o" / "glock-17", "sources")).is_file()


def test_cli_reports_errors_plainly(monkeypatch, capsys):
    def boom(name):
        raise RuntimeError("SearXNG is not running")

    monkeypatch.setattr(cli, "make_provider", boom)
    assert cli.main(["Glock 17"]) == 1
    assert "SearXNG is not running" in capsys.readouterr().err


def test_cli_rejects_unknown_provider():
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["Glock 17", "--provider", "nonsense"])


def test_run_report_records_the_routing_decision(tmp_path):
    report = pipeline.run(
        "AK-74 rifle", FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
        output_root=tmp_path / "o", score_fn=fixture_scorer(),
    )
    assert (report.bloc, report.origin_source) == ("eastern", "table")
    assert report.queries == sum(report.queries_by_region.values())
    assert report.queries_by_region.get("ru", 0) >= 2  # eastern gun: most budget goes east


def test_gather_passes_regional_hints_only_to_providers_that_take_them():
    class Takes:
        name = "takes"
        seen = []

        def search(self, query, site=None, limit=50, *, engines=None, language=None):
            Takes.seen.append((query, site, engines, language))
            return []

    class Old:  # the pre-planner signature must keep working
        name = "old"
        seen = []

        def search(self, query, site=None, limit=50):
            Old.seen.append((query, site))
            return []

    qs = [Query("x", engines="yandex images", language="ru"), Query("y", site="a.example")]
    pipeline.gather(Takes(), qs)
    pipeline.gather(Old(), qs)
    assert Takes.seen == [("x", None, "yandex images", "ru"), ("y", "a.example", None, None)]
    assert Old.seen == [("x", None), ("y", "a.example")]


# ---- mainstream group: duplicate preference and ranking, end to end ------------------------

def _noise_png(path, seed, size):
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)
    Image.fromarray(arr).resize(size, Image.NEAREST).save(path, "JPEG", quality=92)


def _image_provider(items):
    """items: [(file Path, domain)]. Page URLs and titles are plain; sizes unknown."""

    class P:
        name = "images"

        def search(self, query, site=None, limit=50):
            if query != "Glock 17":
                return []
            return [Candidate(f.resolve().as_uri(), f"https://{d}/{f.stem}", d, None, None, "t")
                    for f, d in items]

    return P()


def _score(recs, gun):
    for r in recs:
        r.scores.right_gun = 0.9
        r.scores.angle = {"side": 0.9}
    return recs


def test_pinterest_copy_loses_to_the_other_sites_copy_end_to_end(tmp_path):
    big_pin = tmp_path / "pin_big.jpg"
    small_shop = tmp_path / "shop_small.jpg"
    _noise_png(big_pin, 3, (1800, 1200))  # same picture, larger, and from Pinterest
    _noise_png(small_shop, 3, (1300, 867))
    report = pipeline.run(
        "Glock 17", _image_provider([(big_pin, "pinterest.com"), (small_shop, "shop.example")]),
        sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=_score,
    )
    assert report.duplicates == 1 and report.placed == 1
    rows = list(csv.DictReader(open(runfiles.find(report.out_dir, "sources"), encoding="utf-8")))
    assert [r["domain"] for r in rows] == ["shop.example"]


def test_mainstream_group_is_not_capped_end_to_end(tmp_path):
    items = []
    for i in range(20):
        f = tmp_path / f"shop{i}.jpg"
        _noise_png(f, 100 + i, (1500, 1000))
        items.append((f, f"shop{i}.example"))
    mains = ["pinterest.com", "i.imgur.com", "wallpapercave.com", "upload.wikimedia.org"]
    for j, dom in enumerate(mains):
        f = tmp_path / f"main{j}.jpg"
        _noise_png(f, 500 + j, (1500, 1000))
        items.insert(0, (f, dom))  # found first, still ranked last
    report = pipeline.run(
        "Glock 17", _image_provider(items), sites=config.load_sites(),
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=_score,
    )
    assert report.placed == 24 and report.wrong_gun == 0
    rows = list(csv.DictReader(open(runfiles.find(report.out_dir, "sources"), encoding="utf-8")))
    assert [r["domain"] for r in rows[-4:]] == [r["domain"] for r in rows if r["domain"] in mains]
    assert {r["domain"] for r in rows[-4:]} == set(mains)


# ---- T35: board size, extra folder, funnel ---------------------------------------------------

def test_board_size_limits_the_board_and_saves_the_rest_in_extra(tmp_path):
    report = pipeline.run(
        "Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c",
        output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=4,
    )
    assert report.placed == 4 and report.board_cut == 3 and report.board_size == 4
    out = tmp_path / "o" / "glock-17"
    assert len(list(out.glob("extra/*/*.jpg"))) == 3
    assert sum(len(list((out / s).glob("*.jpg"))) for s in ("side", "orthos", "angles", "closeups", "wear")) == 4
    rows = list(csv.DictReader(open(runfiles.find(out, "sources"), encoding="utf-8")))
    assert sum(r["section"].startswith("extra:") for r in rows) == 3 and len(rows) == 7
    # the board (PureRef) holds only the 4: check the labels count via the file size shrinking
    full = pipeline.run(
        "Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c2",
        output_root=tmp_path / "o2", score_fn=fixture_scorer(),
    )
    assert full.board_cut == 0 and full.pur_path.stat().st_size > report.pur_path.stat().st_size
    assert not (tmp_path / "o2" / "glock-17" / "extra").exists()


def test_funnel_ends_on_the_board_count_and_is_written_next_to_it(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EARLY_MARGIN", 100.0)  # this test counts the extra folder: no early stop
    report = pipeline.run(
        "Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c",
        output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=5,
    )
    steps = report.funnel
    assert steps[0].left == report.found == 21 and steps[-1].left == report.placed == 5
    left = steps[0].left
    for step in steps[1:-1]:
        left -= step.dropped
        assert step.left == left >= 0
    cut = next(s for s in steps if s.label.startswith("over the board size"))
    assert cut.dropped == report.board_cut == 2
    text = (runfiles.find(tmp_path / "o" / "glock-17", "summary")).read_text(encoding="utf-8")
    assert "on the board" in text and "Biggest losses:" in text


def test_funnel_has_no_mainstream_cap_row_and_adds_up(tmp_path):
    items = []
    for i in range(5):
        f = tmp_path / f"shop{i}.jpg"
        _noise_png(f, 100 + i, (1500, 1000))
        items.append((f, f"shop{i}.example"))
    for j in range(3):
        f = tmp_path / f"main{j}.jpg"
        _noise_png(f, 500 + j, (1500, 1000))
        items.append((f, "pinterest.com"))
    report = pipeline.run(
        "Glock 17", _image_provider(items), sites=config.load_sites(),
        cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=_score,
    )
    assert report.wrong_gun == 0 and report.funnel[-1].left == report.placed == 8
    assert not any("mainstream" in s.label for s in report.funnel)


def test_cli_board_flag_and_funnel_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "EARLY_MARGIN", 100.0)  # this test counts the extra folder: no early stop
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    assert cli.main(["Glock 17", "--provider", "fixtures", "--board", "3"]) == 0
    text = capsys.readouterr().out
    assert "board size 3: 4 more good images saved in" in text
    assert "funnel (images left after each step):" in text and "Biggest losses:" in text
    assert cli.main(["Glock 17", "--provider", "fixtures", "--board", "0"]) == 0
    assert "more good images saved in" not in capsys.readouterr().out  # 0 = no limit, nothing cut
    from wrf import settings

    monkeypatch.setattr(settings, "MIN_BOARD_SIZE", 1)  # the real minimum (10) would not cut 7
    settings.save(settings.Settings(5), tmp_path / "settings.json")  # window setting is the CLI default
    assert cli.main(["Glock 17", "--provider", "fixtures"]) == 0
    assert "board size 5:" in capsys.readouterr().out


def _fixture_run(tmp_path, **kw):
    return pipeline.run(
        "Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c",
        output_root=tmp_path / "o", score_fn=fixture_scorer(), **kw,
    )


def test_graphic_filter_off_keeps_the_flagged_image_and_says_so(tmp_path):
    report = _fixture_run(tmp_path, allow=["graphic"])
    assert report.unsafe == 0 and report.graphic_kept == 1 and report.placed == 8
    assert report.filters_off == ["graphic"]
    text = (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "Filters switched off: sensitive content filter" in text and "Results may include graphic content." in text


def test_stock_filter_off_lets_stock_sites_through(tmp_path):
    report = _fixture_run(tmp_path, allow=["stock"])
    assert report.blocked_stock == 0 and report.candidates == 18


def test_blurry_filter_off_keeps_blurry_images_ranked_last(tmp_path):
    report = _fixture_run(tmp_path, allow=["blurry"])
    assert "blurry" not in report.dropped and report.blurry_kept >= 1
    assert report.placed > 7
    rows = list(csv.DictReader(open(runfiles.find(report.out_dir, "sources"), encoding="utf-8")))
    assert rows  # board still written


def test_all_filters_on_by_default_and_no_note_in_the_summary(tmp_path):
    report = _fixture_run(tmp_path)
    assert report.filters_off == [] and report.placed == 7
    assert "switched off" not in (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")


def test_cli_allow_flag(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    assert cli.main(["Glock 17", "--provider", "fixtures", "--allow", "graphic,blurry"]) == 0
    out = capsys.readouterr().out
    assert "Filters switched off: sensitive content filter, blurry image filter" in out and "Results may include graphic content." in out
    with pytest.raises(SystemExit):
        cli.main(["Glock 17", "--provider", "fixtures", "--allow", "airsoft"])
    from wrf import settings

    settings.save(settings.Settings(60, ["stock"]), tmp_path / "settings.json")  # the window's choice
    assert cli.main(["Glock 17", "--provider", "fixtures"]) == 0
    assert "Filters switched off: stock photo filter" in capsys.readouterr().out
    assert cli.main(["Glock 17", "--provider", "fixtures", "--allow", "none"]) == 0  # CLI wins for the run
    assert "switched off" not in capsys.readouterr().out


def test_game_results_are_dropped_before_download_and_counted(tmp_path):
    class Games:
        name = "games"

        def search(self, query, site=None, limit=50):
            if site is not None:
                return []
            return [
                Candidate("file:///nowhere/a.jpg", "https://sketchfab.com/m", "sketchfab.com", None, None, "t"),
                Candidate("file:///nowhere/b.jpg", "https://x.example/b", "x.example", None, None, "t",
                          title="PM Makarov Escape from Tarkov"),
                Candidate("file:///nowhere/c.jpg", "https://x.example/c", "x.example", None, None, "t",
                          title="PM Makarov museum"),
            ]

    report = pipeline.run(
        "PM Makarov", Games(), sites=SiteList(sites=[]), cache_dir=tmp_path / "c",
        output_root=tmp_path / "o", score_fn=lambda r, g: r,
    )
    assert report.blocked_games >= 2
    assert report.candidates == 1  # only the museum photo is attempted


def test_only_low_value_hosts_are_capped_never_a_gallery_seed_or_museum():
    from wrf.config import SiteList
    from wrf.models import Candidate

    sites = SiteList(mainstream=["pinimg.com", "wikimedia.org"])
    thumbs = [Candidate(f"https://i.ytimg.com/vi/{i}/hq.jpg", None, "youtube.com", None, None, "x") for i in range(40)]
    pins = [Candidate(f"https://i.pinimg.com/{i}.jpg", None, "pinterest.com", None, None, "x") for i in range(40)]
    gallery = [Candidate(f"https://www.swisswaffen.com/full/bilder/stgw57/a{i:04d}.jpg", None, "swisswaffen.com", None, None, "archive") for i in range(200)]
    commons = [Candidate(f"https://upload.wikimedia.org/x/{i}.jpg", None, "commons.wikimedia.org", None, None, "x") for i in range(40)]
    museum = [Candidate(f"https://www.rijksmuseum.nl/m/{i}.jpg", None, "rijksmuseum.nl", None, None, "x") for i in range(40)]
    allc = thumbs + pins + gallery + commons + museum
    kept, dropped = pipeline.cap_per_host(allc, 25, only=lambda c: pipeline.low_value(c, sites))
    assert dropped == 15 and len(kept) == len(allc) - 15  # 15 pins over the cap, nothing else touched (R7: YouTube thumbnails are not capped any more)
    assert sum("swisswaffen" in c.image_url for c in kept) == 200 and sum("wikimedia" in c.image_url for c in kept) == 40
    assert sum("rijksmuseum" in c.image_url for c in kept) == 40 and sum("ytimg" in c.image_url for c in kept) == 40
    assert [c.image_url for c in kept if "ytimg" in c.image_url] == [c.image_url for c in thumbs]  # all of them stay
    plain, n = pipeline.cap_per_host(thumbs, 25)  # without a filter every host is capped (the old behaviour)
    assert n == 15 and len(plain) == 25
    assert pipeline.host_cap_for(60) == 25 and pipeline.host_cap_for(200) == 80 and pipeline.host_cap_for(0) == 75
