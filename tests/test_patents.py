"""E3: patent pages parsed, the crawler's relevance and expansion rules, the app option and its board section."""

import csv
import json
import time
from pathlib import Path

import pytest

from wrf import config, filters, notices, patents, patents_page as pp, pipeline, pur, sorter, ui_text, runfiles
from wrf.models import Candidate, ImageRecord, Placement
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

URL = "https://patentimages.storage.googleapis.com/aa/bb/cc/hash/{n}-drawings-page-{p}.png"


def page(number="US123A", title="Automatic pistol", inventor="Gaston Glock", assignee="Individual", prio="1981-04-30", cpc=("F", "F41", "F41A", "F41A9/00", "F41A17/00"),
         cited=(), citing=(), sheets=2):
    codes = "".join(f'<li itemprop="classifications" itemscope repeat><span itemprop="Code">{c}</span>&mdash;<span itemprop="Description">x</span></li>' for c in cpc)
    imgs = "".join(f'<li itemprop="images"><meta itemprop="full" content="{URL.format(n=number[:-1], p=i + 2)}"></li>' for i in range(sheets))
    def rows(kind, items):
        return "".join(f'<tr itemprop="{kind}" itemscope repeat><td><a href="/patent/{n}/en"><span itemprop="publicationNumber">{n}</span></a></td>'
                       f'<td itemprop="priorityDate">{y}-01-01</td><td itemprop="publicationDate">{y}-06-01</td><td><span itemprop="assigneeOriginal">{a}</span></td>'
                       f'<td itemprop="title">{t}</td></tr>' for n, a, t, y in items)
    return (f'<html><head><meta name="DC.title" content="{title}  "></head><body><span itemprop="publicationNumber">{number}</span>'
            f'<dd itemprop="inventor" repeat>{inventor}</dd><dd itemprop="assigneeOriginal" repeat>{assignee}</dd><time itemprop="priorityDate" datetime="{prio}">{prio}</time>'
            f'{imgs}<section><h2>Classifications</h2><ul>{codes}</ul></section><table>{rows("backwardReferences", cited)}</table>'
            f'<table>{rows("forwardReferences", citing)}</table></body></html>')


def test_a_patent_page_is_parsed_into_its_fields():
    p = pp.parse_page(page(cited=[("US1A", "Colt", "Old pistol", 1911)], citing=[("US9B", "Glock Technology GmbH", "Newer pistol", 2005), ("US8C", "Somebody", "Holster", 2010)]))
    assert (p.number, p.title, p.assignee, p.inventors, p.year) == ("US123A", "Automatic pistol", "Individual", ["Gaston Glock"], 1981)
    assert p.cpc == ["F41A9/00", "F41A17/00"]  # the leaf classes, not F / F41 / F41A
    assert len(p.drawings) == 2 and all("drawings-page" in u for u in p.drawings) and p.url == "https://patents.google.com/patent/US123A/en"
    assert [(r.number, r.assignee, r.year) for r in p.cited] == [("US1A", "Colt", 1911)] and [r.number for r in p.citing] == ["US9B", "US8C"]
    assert pp.Patent.from_dict(json.loads(json.dumps(p.as_dict()))) == p
    assert pp.parse_page("<html>not a patent</html>") is None


def test_relevant_means_a_small_arms_class_and_the_term_in_assignee_inventor_or_title():
    glock = pp.parse_page(page())
    assert pp.is_relevant(glock, ["glock"]) and not pp.is_relevant(glock, ["colt"])
    assert pp.is_relevant(glock, ["colt"], models=["automatic pistol"])  # a model name in the title counts
    holster = pp.parse_page(page(number="US5A", title="Holster", cpc=("F", "F41", "F41C", "F41C33/02")))  # a small-arms leaf class (a holster is F41C33) ...
    assert pp.is_relevant(holster, ["glock"])
    not_arms = pp.parse_page(page(number="US6A", cpc=("A", "A45", "A45F5/00", "B65D1/00")))  # ... but none here: not relevant
    assert not pp.is_relevant(not_arms, ["glock"])


def test_the_crawler_follows_only_rows_that_show_the_term_and_stops_at_the_limits(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import build_patent_index as bpi

    monkeypatch.setattr(bpi, "CACHE", tmp_path / "cache")
    pages = {
        "US1A": page("US1A", cited=[("US2A", "Glock Technology GmbH", "x", 1990), ("US3A", "Colt", "x", 1911)], citing=[("US4A", "Gaston Glock", "x", 2001)]),
        "US2A": page("US2A", inventor="Glock Technology", cited=[("US5A", "Glock Technology GmbH", "x", 1999)]),
        "US4A": page("US4A", cpc=("A", "A45", "A45F5/00")),  # follows by assignee but has no small-arms class: not relevant
        "US5A": page("US5A", inventor="Gaston Glock"),
    }
    asked = []

    def fetch(url):
        number = url.split("/patent/")[1].split("/")[0]
        asked.append(number)
        return pages.get(number)

    term = {"key": "glock", "names": ["glock"], "match": ["glock"], "seeds": ["US1A"]}
    out = bpi.build_term(term, fetch, time.time() + 60, log=lambda m: None)
    assert [p["number"] for p in out["patents"]] == ["US1A", "US2A", "US5A"] and "US3A" not in asked  # Colt's row was never fetched
    assert "US4A" in asked and len(out["patents"][0]["drawings"]) == 2
    before = len(asked)
    bpi.build_term(term, fetch, time.time() + 60, log=lambda m: None)
    assert len(asked) == before  # a second run reads everything from the cache: no request
    monkeypatch.setattr(bpi, "MAX_PER_TERM", 2)
    assert len(bpi.build_term(term, fetch, time.time() + 60, log=lambda m: None)["patents"]) == 2


INDEX = {"glock": {"names": ["glock"], "patents": [
    {"number": f"US{1000 + i}A", "title": f"Pistol {i}", "assignee": "Individual", "inventors": ["Gaston Glock"], "year": 1980 + i, "cpc": ["F41A9/00"], "for": ["glock"],
     "drawings": [URL.format(n=f"US{1000 + i}", p=k) for k in range(2, 8)]} for i in range(12)]
}, "fn": {"names": ["fn", "fn herstal"], "patents": [{"number": "EP5B1", "title": "Magazine", "assignee": "FN Herstal", "inventors": [], "year": 1999, "cpc": ["F41A9/65"], "for": ["fn"], "drawings": [URL.format(n="EP5", p=2)]}]}}
FAM = {"glock": {"term": "glock", "names": ["glock"]}, "fn": {"term": "fn", "names": ["fn", "fn herstal"]}}


def test_the_typed_gun_or_its_maker_finds_the_index_terms_as_whole_words():
    assert patents.terms_for("Glock 17 Gen 4", "", INDEX) == ["glock"]
    assert patents.terms_for("P90", "FN Herstal", INDEX) == ["fn"] and patents.terms_for("FN P90", "", INDEX) == ["fn"]
    assert patents.terms_for("Fnar", "", INDEX) == [] and patents.terms_for("AK-74", "Kalashnikov", INDEX) == []


def test_a_few_patents_spread_over_the_years_and_only_their_first_sheets_are_chosen():
    cands = patents.candidates("Glock 17", terms=INDEX, families=FAM)
    numbers = list(dict.fromkeys(c.page_url for c in cands))
    assert len(numbers) == patents.MAX_PATENTS == 8 and len(cands) == 8 * patents.MAX_SHEETS
    assert numbers[0].endswith("US1000A/en") and numbers[-1].endswith("US1011A/en")  # first and last year are both in
    c = cands[0]
    assert c.source == "patent" and c.domain == "patents.google.com" and c.title.startswith("US1000A: Pistol 0 (Gaston Glock, 1980)") and "US patent drawing" in c.licence
    eu = patents.candidates("FN P90", terms=INDEX, families=FAM)[0]
    assert "EP patent drawing" in eu.licence and eu.title == "EP5B1: Magazine (FN Herstal, 1999)"


def test_a_patent_without_drawings_is_never_chosen_and_an_unknown_maker_gives_nothing():
    assert patents.choose([{"number": "X1", "drawings": []}]) == [] and patents.candidates("Kalashnikov AK-74", terms=INDEX, families=FAM) == []


# ---- the board ---------------------------------------------------------------------------------------------------------

def test_patent_sheets_have_their_own_section_in_index_order_with_a_note(tmp_path):
    from PIL import Image

    def rec(n, source="patent"):
        png = tmp_path / f"{n}.png"
        Image.new("RGB", (400, 560), (255, 255, 255)).save(png)
        c = Candidate(f"u/{n}", "https://patents.google.com/patent/US1A/en", "patents.google.com", None, None, source, title=f"US1A: Pistol ({n})")
        return ImageRecord(c, width=1000, height=1400, path=png)

    board = sorter.sort_records([rec(3), rec(1), rec(2)], config.SiteList(sites=[]))
    assert [r.candidate.image_url for r in board["patents"]] == ["u/3", "u/1", "u/2"] and not board["diagrams"]
    assert sorter.SECTIONS.index("patents") == sorter.SECTIONS.index("diagrams") + 1 and pur.SECTION_LABELS["patents"] == "Patents"
    for recs in board.values():
        for r in recs:
            r.placement = r.placement or Placement("patents", 1, 0.5)
    from wrf import pur_columns

    _, labels, _ = pur.layout({"patents": board["patents"]})
    assert [l.text for l in labels if l.scale == pur.NOTE_SCALE] == ["Pistol"]  # R4: the first sheet of the patent carries the cleaned title only (number and link are in patents.html)
    _, labels2, _ = pur_columns.layout({"patents": board["patents"]})
    assert len(labels2) == len(labels)


def test_the_option_is_an_opt_in_with_its_own_texts():
    assert "patents" in filters.FILTERS and "patents" in filters.OPT_IN and filters.off_names(["patents", "small"]) == ["small"]
    assert ui_text.PATENT_TEXT == ("Photos + patents", "Photos only", "Patents only") and "patents" not in ui_text.FILTER_TEXT  # R21: the dropdown replaced the tick box


def test_a_run_with_the_option_on_puts_the_drawing_sheets_in_the_patents_section(tmp_path, monkeypatch):
    fixture_dir = FixturesProvider().dir
    sheets = [(fixture_dir / n).resolve().as_uri() for n in ("a.jpg", "b.jpg")] if (fixture_dir / "a.jpg").exists() else [p.resolve().as_uri() for p in sorted(fixture_dir.glob("*.jpg"))[:2]]
    index = {"glock": {"names": ["glock"], "patents": [{"number": "US7A", "title": "Pistol", "assignee": "Individual", "inventors": ["Gaston Glock"], "year": 1985, "cpc": ["F41A9/00"], "for": ["glock"], "drawings": sheets}]}}
    monkeypatch.setattr(patents, "load", lambda: index)
    monkeypatch.setattr(patents, "load_families", lambda: FAM)
    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), allow=["patents"])
    assert report.sections.get("patents") == 2 and "patents" not in report.filters_off and "diagrams" not in {k for k, v in report.sections.items() if v and k == "diagrams" and v > 2}
    assert report.patent_note == "Patents: 1 found (2 drawing sheets; 1 from the app's list; Google Patents)."
    rows = [r for r in csv.DictReader(open(runfiles.find(report.out_dir, "sources"), encoding="utf-8")) if r["section"] == "patents"]
    assert len(rows) == 2 and all(r["page_url"] == "https://patents.google.com/patent/US7A/en" and "US patent drawing" in r["license"] and r["file"].startswith("Patents/") for r in rows)
    assert "patents.google.com" not in json.dumps(report.learned_blocked)
    off = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c2", output_root=tmp_path / "o2", score_fn=fixture_scorer())
    assert off.sections.get("patents", 0) == 0 and off.patent_note == ""


def test_a_maker_that_is_not_in_the_index_says_so_and_costs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(patents, "load", lambda: {})
    monkeypatch.setattr(patents, "load_families", lambda: {})
    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), allow=["patents"])
    assert report.patent_note.startswith("Patents: none for this gun in the app's list") and report.sections.get("patents", 0) == 0


def test_newer_patents_name_their_sheets_differently_and_the_cover_figure_is_left_out():
    base = "https://patentimages.storage.googleapis.com/aa/bb/cc/hash/US09933222-20180403-D0000{n}.png"
    html = page("US9933222B2", sheets=0).replace("</body>", "").replace("<section>", "".join(f'<meta itemprop="full" content="{base.format(n=n)}">' for n in (0, 1, 2, 3)) + "<section>", 1) + "</body>"
    p = pp.parse_page(html)
    assert [u[-10:] for u in p.drawings] == ["D00001.png", "D00002.png", "D00003.png"]
    only_cover = pp.parse_page(page("US1A", sheets=0).replace("<section>", f'<meta itemprop="full" content="{base.format(n=0)}"><section>', 1))
    assert [u[-10:] for u in only_cover.drawings] == ["D00000.png"]  # a patent with nothing else keeps it


def test_the_seed_file_is_well_formed_so_a_number_added_by_hand_just_works():
    import re
    import tomllib

    terms = tomllib.loads((Path(__file__).resolve().parents[1] / "tools" / "patent_seeds.toml").read_text(encoding="utf-8"))["term"]
    keys = [t["key"] for t in terms]
    assert len(keys) == len(set(keys)) and len(keys) >= 19
    for t in terms:
        assert t["names"] and t["match"] and t["seeds"], t["key"]
        assert all(n == n.casefold() for n in t["names"] + t["match"]), t["key"]  # lower case, as the matching expects
        assert all(re.fullmatch(r"[A-Z]{2}\d+[A-Z]\d?", n) for n in t["seeds"]), (t["key"], [n for n in t["seeds"] if not re.fullmatch(r"[A-Z]{2}\d+[A-Z]\d?", n)])
    index = json.loads((Path(patents.INDEX)).read_text(encoding="utf-8"))["terms"]
    assert set(index) == set(keys)  # every term of the seed file is in the shipped index


# ---- (0.28, item 17) patents found at run time -----------------------------------------------------------------------------------------------------

GOOGLE_PAGE = """<html><meta name="DC.title" content="Holographic weapon sight"><span itemprop="publicationNumber">US5483362A</span><span itemprop="title">Holographic weapon sight</span>
<dd itemprop="inventor">Jim Cook</dd><dd itemprop="assigneeOriginal">Eotech Inc</dd><time itemprop="priorityDate" datetime="1994-05-02"></time>
<span itemprop="Code">F41G1/30</span><span itemprop="Code">G02B5/32</span>
<meta itemprop="full" content="https://patentimages.storage.googleapis.com/aa/bb/US5483362A-drawings-page-1.png">
<meta itemprop="full" content="https://patentimages.storage.googleapis.com/aa/bb/US5483362A-drawings-page-2.png"></html>"""


class Engines:
    name = "builtin"

    def __init__(self):
        self.asked = []

    def search(self, query, site=None, limit=50, **_):
        from wrf.models import Candidate

        self.asked.append(query)
        return [Candidate("https://patentimages.storage.googleapis.com/aa/bb/US5483362A-drawings-page-1.png", "https://patents.google.com/patent/US5483362A/en", "patents.google.com", None, None, "t", title="Holographic weapon sight - Google Patents"),
                Candidate("https://x.example/i.jpg", "https://x.example/p", "x.example", None, None, "t", title="EOTech XPS3 photo")]


def test_the_engines_find_the_patent_pages_which_are_read_and_checked():
    from wrf import patents_live

    engines, fetched = Engines(), []

    def fetch(url):
        fetched.append(url)
        return GOOGLE_PAGE

    got = patents_live.find(engines, fetch, "EOTech XPS3", "EOTech", attachment=True)
    assert [p.number for p in got.patents] == ["US5483362A"] and got.note.startswith("Patents: 1 found")
    assert fetched == ["https://patents.google.com/patent/US5483362A/en"]  # the patent page only: never the site's own search
    assert all("patents.google.com/?" not in q for q in engines.asked) and engines.asked[0] == "EOTech XPS3 patent drawing"
    # a gun needs a small-arms class: the same sight page is not a patent of a pistol
    assert patents_live.find(Engines(), fetch, "Glock 19", "Glock").patents == []


def test_no_patent_page_named_says_why():
    from wrf import patents_live

    class Nothing(Engines):
        def search(self, *a, **k):
            return []

    got = patents_live.find(Nothing(), lambda u: None, "Vortex Zzz-9")
    assert got.patents == [] and "none found" in got.note and "named no patent page" in got.note
