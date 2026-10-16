from wrf import credits, museums, sorter
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord, Scores

FILE = "https://commons.wikimedia.org/wiki/File:RPK-16_machine_gun_at_ARMY-2016_04.jpg"


def rec(name, page, domain, **angle):
    c = Candidate(f"https://upload.wikimedia.org/{name}.jpg", page, domain, None, None, "t")
    return ImageRecord(candidate=c, scores=Scores(right_gun=0.9, angle=angle or {"side": 0.9}))


def test_scan_finds_the_name_in_page_text_only():
    html = '<td id="fileinfotpl_aut">Author</td><td><a href="/wiki/User:X">Vitaly V. Kuzmin</a></td>'
    assert credits.scan(html) == "Vitaly V. Kuzmin"
    assert credits.scan("<p>photo by someone else</p>") == "" and credits.scan("") == ""
    assert credits.scan("Виталий Кузьмин") == "Виталий Кузьмин"


def test_only_commons_file_pages_are_read_and_marked():
    asked = []

    def fetch(url):
        asked.append(url)
        return "Author: Vitaly V. Kuzmin"

    a = rec("a", FILE, "commons.wikimedia.org")
    b = rec("b", "https://shop.example/p", "shop.example")
    c = rec("c", "https://commons.wikimedia.org/wiki/Category:Guns", "commons.wikimedia.org")
    assert credits.mark([a, b, c], fetch) == 1 and asked == [FILE]
    assert a.candidate.credit == "Vitaly V. Kuzmin" and not b.candidate.credit and not c.candidate.credit
    assert credits.mark([a], fetch) == 0 and asked == [FILE]  # already marked: not read twice


def test_page_limit_and_unreadable_pages():
    recs = [rec(f"x{i}", f"https://commons.wikimedia.org/wiki/File:{i}.jpg", "commons.wikimedia.org") for i in range(5)]
    assert credits.mark(recs, lambda u: None, limit=3) == 0
    seen = []
    credits.mark(recs, lambda u: seen.append(u) or "", limit=3)
    assert len(seen) == 3


def test_priority_photographer_beats_a_shop_even_on_wikimedia():
    sites = SiteList(mainstream=["wikimedia.org"])
    shop = rec("shop", "https://shop.example/p", "shop.example")
    wiki = rec("wiki", FILE, "upload.wikimedia.org")
    plain = rec("plain", "https://commons.wikimedia.org/wiki/File:o.jpg", "upload.wikimedia.org")
    wiki.candidate.credit = "Vitaly V. Kuzmin"
    for r in (shop, wiki, plain):
        r.scores.angle = {"side": 0.9}
    board = sorter.sort_records([shop, plain, wiki], sites)
    names = [r.candidate.image_url.rsplit("/", 1)[1] for r in board["side"]]
    assert names[0] == "wiki.jpg" and names[-1] == "plain.jpg"  # shop in the middle, other Wikimedia last


def test_credit_goes_into_the_licence_columns():
    c = Candidate("https://upload.wikimedia.org/x.jpg", FILE, "upload.wikimedia.org", None, None, "t",
                  title="RPK-16", credit="Vitaly V. Kuzmin")
    lic, credit = museums.attribution(c)
    assert "Commons" in lic and credit.startswith("Photo: Vitaly V. Kuzmin;")
