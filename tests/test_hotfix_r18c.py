"""R18c: a site-query result must NAME the gun (on the asked site or off it); CJK shop titles with spaces; the E&L airsoft brand."""

from wrf import blocklist, funnel, gather, rivals, site_misses
from wrf.models import Candidate
from wrf.regions import Query
from wrf.report import RunReport

KEYS = rivals.naming_keys("Walther P99")


def cand(title, page, image="https://cdn.example.net/a.jpg"):
    return Candidate(image_url=image, page_url=page, domain=image.split("/")[2], width=None, height=None, source="t", title=title)


class Fake:
    def __init__(self, results):
        self.results = results

    def search(self, query, site=None, **kw):
        return list(self.results)


def run(results, site="rockislandauction.com", kind="site", names=KEYS):
    other, unnamed = [], []
    out = gather.gather(Fake(results), [Query("Walther P99", site=site, kind=kind)], names=names,
                        on_other_site=lambda c, q: other.append(c), on_unnamed=lambda c, q: unnamed.append(c))
    return out[0], other, unnamed


def test_an_off_site_page_that_names_the_gun_is_kept_and_one_that_does_not_is_dropped():
    review = cand("Walther P99 review - forum", "https://www.gunforum.example/threads/p99-review.5/", "https://img.example/p99.jpg")
    mars = cand("CETME Mars rifle", "https://www.falfiles.com/threads/cetme.123/", "https://cdn.rockislandauction.com/images/cetme.jpg")  # the real case
    czerny = cand("Vincenz Czerny, surgeon", "https://en.wikipedia.example/wiki/Vincenz_Czerny", "https://img.example/czerny.jpg")
    kept, other, unnamed = run([review, mars, czerny])
    assert kept == [review] and other == [mars, czerny] and unnamed == []
    assert run([review, review])[0] == [review]  # the same picture twice: once


def test_an_on_site_lot_that_does_not_name_the_gun_is_dropped_too():
    lightning = cand("Colt Lightning Small Frame Slide Action Rifle", "https://www.rockislandauction.com/detail/4711", "https://cdn.rockislandauction.com/l.jpg")
    lot = cand("Walther P99 9mm semi-auto pistol", "https://www.rockislandauction.com/detail/4712", "https://cdn.rockislandauction.com/p99.jpg")
    kept, other, unnamed = run([lightning, lot])
    assert kept == [lot] and unnamed == [lightning] and other == []


def test_the_page_address_can_name_the_gun_when_the_title_is_empty():
    page = cand("", "https://www.rockislandauction.com/walther-p99-pistol/123")
    assert run([page])[0] == [page]


def test_other_names_of_the_gun_count_and_look_alikes_do_not():
    assert rivals.names_ours("Walther P99 AS", KEYS) and not rivals.names_ours("Walther P990", KEYS) and not rivals.names_ours("Walther PPQ", KEYS)


def test_without_names_the_old_rule_holds_and_other_kinds_are_not_judged_by_name():
    lightning = cand("Colt Lightning", "https://www.rockislandauction.com/detail/1", "https://cdn.example.net/1.jpg")
    off = cand("Walther P99", "https://elsewhere.example/p99", "https://cdn.example.net/2.jpg")
    kept, other, _ = run([lightning, off], names=None)
    assert kept == [lightning] and other == [off]
    vk = cand("", "https://vk.com/photo-1_2", "https://sun9-1.userapi.com/x.jpg")
    assert run([vk], site="vk.com", kind="vk")[0] == [vk]  # a VK query is not judged by a title (the pictures have none)


def test_the_mute_counter_counts_only_dropped_results():
    review = cand("Walther P99 review", "https://elsewhere.example/p99", "https://img.example/p99.jpg")
    mars = cand("CETME Mars", "https://www.falfiles.com/t/1", "https://img.example/mars.jpg")
    q = Query("Walther P99", site="rockislandauction.com", kind="site")
    kept, other, unnamed = run([review, mars])
    m = site_misses.record({}, {"rockislandauction.com": len(kept)}, {"rockislandauction.com": len(other) + len(unnamed)}, 1.0)
    assert m == {}  # a useful result (even from another site) means the query is not a miss
    kept, other, unnamed = run([mars])
    m = site_misses.record({}, {"rockislandauction.com": len(kept)}, {"rockislandauction.com": len(other) + len(unnamed)}, 1.0)
    assert m["rockislandauction.com"]["n"] == 1 and q.site == "rockislandauction.com"


def test_the_funnel_has_both_site_rows():
    r = RunReport(gun="x", out_dir=None)
    r.found, r.site_other, r.site_unnamed = 30, 4, 2
    steps = funnel.build(r)
    assert [s.label for s in steps[1:3]] == ["site query: other site, gun not named", "site query: on the site, gun not named"]
    assert steps[1].dropped == 4 and steps[2].dropped == 2 and steps[2].left == 24


# ---- airsoft text ------------------------------------------------------------------------------------------------------

def c(title):
    return cand(title, "https://shop.example/item")


def test_spaced_out_japanese_titles_match_the_airsoft_words():
    assert blocklist.tidy("ガ ス ブ ロ-バ ッ ク") == "ガスブローバック" and blocklist.tidy("エ ア ガ ン") == "エアガン"
    assert blocklist.tidy("QBZ-191 CO2 rifle") == "QBZ-191 CO2 rifle"  # Latin text is not touched
    assert blocklist.check(c("QBZ-191 CO2 ガ ス ブ ロ-バ ッ ク … エ ア ガ ン")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(c("エ ア ガ ン QBZ-191")) == blocklist.AIRSOFT_TEXT


def test_the_e_and_l_airsoft_brand_is_blocked():
    assert blocklist.check(c("E&L T-191 電動ガン")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(c("E&L T-191")) == blocklist.AIRSOFT_TEXT


def test_umarex_alone_is_a_real_walther_but_with_an_air_word_it_is_airsoft():
    assert blocklist.check(c("Umarex Walther P99")) is None and blocklist.check(c("Walther P99 review")) is None
    for word in ("CO2", "BB", "4.5 mm", ".177", "airgun", "airsoft"):
        assert blocklist.check(c(f"Umarex Walther P99 {word}")) == blocklist.AIRSOFT_TEXT, word
