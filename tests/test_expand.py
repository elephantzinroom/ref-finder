"""Page expansion (T30): parse pages, choose pages, follow threads, Web Archive repair, end to end."""

import csv
import io

import httpx
import numpy as np
from PIL import Image

from wrf import blocklist, config, download, expand, guard, pipeline, runfiles
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Placement, Scores

SITES = SiteList(sites=[Site("listed.example", "high")], mainstream=["pinterest.*", "imgur.com"])
BASE = "https://forum.example/thread/1"


# ---- parsing ----------------------------------------------------------------------------

def test_largest_srcset_entry_wins():
    assert expand.largest_srcset("a.jpg 480w, b.jpg 1600w, c.jpg 800w") == "b.jpg"
    assert expand.largest_srcset("a.jpg 1x, b.jpg 2x") == "b.jpg"
    assert expand.largest_srcset("only.jpg") == "only.jpg" and expand.largest_srcset("") == ""


def test_page_images_links_lazy_srcset_og_and_junk():
    html = """<html><head><title> Thread: photos </title>
      <meta property="og:image" content="/og/main.jpg"><link rel="next" href="?page=2"></head><body>
      <a href="/full/one.jpg"><img src="/thumb/one_small.jpg"></a>
      <img data-src="https://cdn.example/lazy.jpg" src="data:image/gif;base64,AAAA">
      <img srcset="s.jpg 300w, big.jpg 2000w" src="s.jpg">
      <img src="/images/avatar_12.png"><img src="/img/smilies/smile.gif"><img src="/logo.png">
      <a href="/attachments/two.png"><img src="x"></a><a href="/page.html">not an image</a>
      </body></html>"""
    images, nxt, title = expand.parse_page(html, BASE)
    assert title == "Thread: photos" and nxt == "https://forum.example/thread/1?page=2"
    assert images == [
        "https://forum.example/og/main.jpg", "https://forum.example/full/one.jpg",
        "https://cdn.example/lazy.jpg", "https://forum.example/thread/big.jpg",
        "https://forum.example/attachments/two.png",
    ]  # the thumbnail inside a link to the file is not taken; avatars, smilies, logos are junk


def test_next_page_by_rel_or_by_text_only():
    html = '<a href="/t/2">1</a> <a href="/t/3">Next</a>'
    assert expand.parse_page(html, BASE)[1] == "https://forum.example/t/3"
    assert expand.parse_page('<a rel="next" href="/n">Weiter</a>', BASE)[1] == "https://forum.example/n"
    assert expand.parse_page('<a href="/related">next article about guns</a>', BASE)[1] is None


# ---- choosing pages ---------------------------------------------------------------------

def rec(name, page, rank=1, domain="forum.example", **kw):
    c = Candidate(f"https://img.example/{name}.jpg", page, domain, None, None, "t", **kw)
    r = ImageRecord(candidate=c, scores=Scores())
    r.placement = Placement("side", rank, 0.5)
    return r


def test_choose_pages_skips_mainstream_platforms_images_blocked_and_limits_per_domain():
    bl = blocklist.load()
    board = {"side": [
        rec("a", "https://forum.example/t/1"),
        rec("b", "https://forum.example/t/1"),            # same page twice
        rec("c", "https://forum.example/t/2"),
        rec("d", "https://forum.example/t/3"),            # third page of the same domain
        rec("e", "https://www.pinterest.de/pin/1", domain="pinterest.de"),
        rec("f", "https://www.youtube.com/watch?v=1", domain="youtube.com"),
        rec("g", "https://shop.example/pic.jpg", domain="shop.example"),
        rec("h", "https://airsoft-shop.example/item", domain="airsoft-shop.example"),
        rec("i", None, domain="x.example"),
        rec("j", "file:///local/page.html", domain="local"),
        rec("k", "https://museum.example/object/9", domain="museum.example"),
    ], "closeups": [rec("z", "https://auction.example/lot/5", domain="auction.example")]}
    got = [c.page_url for c in expand.choose_pages(board, SITES, bl, limit=10, per_domain=2)]
    assert got == ["https://forum.example/t/1", "https://auction.example/lot/5", "https://forum.example/t/2",
                   "https://museum.example/object/9"]  # round-robin over sections, best ranks first


def test_choose_pages_limit():
    board = {"side": [rec(f"p{i}", f"https://s{i}.example/p", domain=f"s{i}.example") for i in range(5)]}
    assert len(expand.choose_pages(board, SITES, blocklist.load(), limit=3)) == 3


# ---- collecting -------------------------------------------------------------------------

PAGES = {
    "https://forum.example/t/1": '<title>Photos</title><a href="/a1.jpg">x</a><a href="/t/1?p=2">Next</a>',
    "https://forum.example/t/1?p=2": '<a href="/a2.jpg">x</a><a rel="next" href="/t/1?p=3">next</a>',
    "https://forum.example/t/1?p=3": '<a href="/a3.jpg">x</a><a rel="next" href="/t/1?p=4">next</a>',
    "https://forum.example/t/1?p=4": '<a href="/a4.jpg">x</a>',
}


def cand_page(url="https://forum.example/t/1"):
    return Candidate("https://img.example/x.jpg", url, "forum.example", None, None, "t")


def test_thread_is_followed_up_to_three_pages():
    asked = []

    def fetch(url):
        asked.append(url)
        return PAGES.get(url)

    read, found = expand.collect([cand_page()], fetch, blocklist.load())
    assert read == 3 and len(asked) == 3
    assert [c.image_url for c in found] == [f"https://forum.example/a{i}.jpg" for i in (1, 2, 3)]
    assert all(c.source == "expand" and c.domain == "forum.example" for c in found)
    assert found[0].title == "Photos"


def test_robots_unreadable_and_airsoft_pages_end_a_thread_and_budget_stops_everything():
    bl = blocklist.load()
    assert expand.collect([cand_page()], lambda u: guard.DISALLOWED, bl) == (0, [])
    assert expand.collect([cand_page()], lambda u: None, bl) == (0, [])
    airsoft = '<title>Airsoft AEG photos</title><a href="/a.jpg">x</a>'
    assert expand.collect([cand_page()], lambda u: airsoft, bl) == (0, [])
    ticks = iter([0.0, 1.0, 999.0, 999.0, 999.0])  # the budget runs out after the first page
    read, found = expand.collect(
        [cand_page(), cand_page("https://forum.example/t/9")], lambda u: "<a href='/z.jpg'>x</a>",
        bl, budget=10, clock=lambda: next(ticks),
    )
    assert read == 1


def test_max_new_caps_candidates():
    html = "".join(f'<a href="/i{i}.jpg">x</a>' for i in range(40))
    assert len(expand.collect([cand_page()], lambda u: html, blocklist.load(), max_new=7)[1]) == 7


# ---- Web Archive repair -------------------------------------------------------------------

def jpeg_bytes(seed=1, size=(1500, 1000)):
    rng = np.random.default_rng(seed)
    img = Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize(size, Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def test_dead_links_get_one_web_archive_try(tmp_path):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "web.archive.org":
            return httpx.Response(200, content=jpeg_bytes(), headers={"content-type": "image/jpeg"})
        return httpx.Response(500)

    dead = [Candidate(f"https://old.example/{n}.jpg", "https://old.example/p", "old.example", None, None, "t")
            for n in ("a", "b")]
    other = Candidate("https://ok.example/c.jpg", None, "ok.example", None, None, "t")
    results = [
        download.FetchResult(dead[0], error="HTTPStatusError: Client error '404 Not Found' for url"),
        download.FetchResult(dead[1], error="ConnectError: [Errno 11001] getaddrinfo failed"),
        download.FetchResult(other, error="ValueError: file too large"),  # not dead: no retry
    ]
    records = expand.repair(results, tmp_path, delay=0, transport=httpx.MockTransport(handler))
    assert len(records) == 2 and all("web.archive.org/web/2id_/https://old.example/" in s for s in seen)
    assert all(r.candidate.domain == "old.example" for r in records)  # credited to the original site
    assert expand.repair(results[2:], tmp_path, delay=0, transport=httpx.MockTransport(handler)) == []


def test_wayback_limit(tmp_path):
    results = [download.FetchResult(Candidate(f"https://old.example/{i}.jpg", None, "old.example", None, None, "t"),
                                    error="HTTPStatusError: 404") for i in range(5)]
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(404)

    assert expand.repair(results, tmp_path, limit=2, delay=0, transport=httpx.MockTransport(handler)) == []
    assert len(seen) == 2  # two tries, none usable


# ---- end to end ---------------------------------------------------------------------------

def test_expansion_end_to_end(tmp_path):
    first = tmp_path / "first.jpg"
    first.write_bytes(jpeg_bytes(seed=1))

    class P:
        name = "images"

        def search(self, query, site=None, limit=50):
            if query != "Glock 17":
                return []
            return [Candidate(first.resolve().as_uri(), "https://forum.example/t/1", "forum.example", None, None, "t")]

    served = {"/a1.jpg": jpeg_bytes(seed=2), "/a2.jpg": jpeg_bytes(seed=3)}

    def handler(request):
        if request.url.host == "web.archive.org":
            return httpx.Response(200, content=jpeg_bytes(seed=4), headers={"content-type": "image/jpeg"})
        body = served.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, content=body, headers={"content-type": "image/jpeg"})

    html = '<title>Glock 17 photos</title><a href="/a1.jpg">x</a><a href="/a2.jpg">y</a><a href="/dead.jpg">z</a>'

    def fetch(url):
        return html if "forum.example/t/1" in url else "<title>shop</title>"

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun, r.scores.angle = 0.9, {"side": 0.9}
        return recs

    report = pipeline.run(
        "Glock 17", P(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=score,
        page_fetch=fetch, download_kwargs={"transport": httpx.MockTransport(handler), "delay": 0},
    )
    assert report.expanded_pages == 1
    assert report.expanded_added == 3  # a1, a2 and the Web Archive copy of dead.jpg
    assert report.expanded_kept == 3 and report.placed == 4
    assert report.funnel[-1].left == report.placed == 4
    assert any(s.label == "added: other images from expanded pages" and s.dropped == -3 for s in report.funnel)
    text = (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "Expanded 1 pages:" in text and "3 of them are on the board or in the extra folder." in text
    rows = list(csv.DictReader(open(runfiles.find(report.out_dir, "sources"), encoding="utf-8")))
    assert len(rows) == 4 and {r["domain"] for r in rows} == {"forum.example"}


def test_offline_fixtures_never_expand(tmp_path):
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    def boom(url):
        raise AssertionError("must not fetch pages offline")

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c",
                          output_root=tmp_path / "o", score_fn=fixture_scorer(), page_fetch=boom)
    assert report.expanded_pages == 0 and report.wayback == 0


def _good(recs, gun):
    for r in recs:
        r.scores.right_gun, r.scores.angle = 0.9, {"side": 0.9}
    return recs


def test_museum_photos_found_on_expanded_pages_are_taken_at_full_size(tmp_path):
    first = tmp_path / "first.jpg"
    first.write_bytes(jpeg_bytes(seed=1))
    asked = []

    class P:
        name = "images"

        def search(self, query, site=None, limit=50):
            if query != "Luger P08":
                return []
            return [Candidate(first.resolve().as_uri(), "https://digitaltmuseum.se/0110/luger-p08", "digitaltmuseum.se",
                              None, None, "t")]

    def handler(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=jpeg_bytes(seed=2), headers={"content-type": "image/jpeg"})

    html = '<title>Luger P08</title><img src="https://ems.dimu.org/image/AAA?dimension=1200x1200">'
    pipeline.run("Luger P08", P(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                 score_fn=_good, page_fetch=lambda url: html,
                 download_kwargs={"transport": httpx.MockTransport(handler), "delay": 0})
    assert asked == ["https://ems.dimu.org/image/AAA?dimension=4000x4000"]


def test_pages_of_different_sites_are_read_together_but_one_site_never_twice_at_once():
    import threading
    import time as _t

    from wrf import blocklist as bl_mod

    busy, overlap, peak, seen_order = {}, [], [0], []
    lock = threading.Lock()
    running = [0]

    def fetch(url):
        host = bl_mod.host_of(url)
        with lock:
            busy[host] = busy.get(host, 0) + 1
            if busy[host] > 1:
                overlap.append(host)
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        _t.sleep(0.05)
        with lock:
            busy[host] -= 1
            running[0] -= 1
            seen_order.append(url)
        return f'<html><body><img src="{url}/p.jpg"></body></html>'

    pages = [Candidate(f"https://{h}/page{i}", f"https://{h}/page{i}", h, None, None, "x")
             for i in range(2) for h in ("a.example", "b.example", "c.example", "d.example")]
    read, found = expand.collect(pages, fetch, blocklist.load(), thread_pages=1)
    assert read == 8 and not overlap and peak[0] >= 2  # sites overlapped, a single site did not
    assert [c.image_url for c in found] == [f"{p.page_url}/p.jpg" for p in pages]  # result keeps the order of the chosen pages


def test_pictures_in_related_and_sidebar_blocks_are_not_collected():
    html = """<html><head><title>SPAS-12 lot</title><meta property="og:image" content="https://a.example/main.jpg"></head><body>
    <div class="lot-gallery"><img src="https://a.example/g1.jpg"><p>unclosed paragraph<img data-src="https://a.example/g2.jpg"></div>
    <div class="related-products"><ul><li><img src="https://a.example/ar15-pistol.jpg"><li><img src="https://a.example/other-gun.jpg"></ul></div>
    <section id="similar_items"><div><img src="https://a.example/trapdoor.jpg"></div></section>
    <aside><img src="https://a.example/aside.jpg"></aside>
    <div class="content"><img src="https://a.example/g3.jpg"></div>
    <footer><img src="https://a.example/footer.jpg"></footer>
    </body></html>"""
    stats: dict = {}
    images, _, title = expand.parse_page(html, "https://a.example/lot/1", stats)
    names = [i.rsplit("/", 1)[1] for i in images]
    assert names == ["main.jpg", "g1.jpg", "g2.jpg", "g3.jpg"] and title == "SPAS-12 lot"
    assert stats["skipped"] == 5


def test_an_unclosed_tag_inside_a_skipped_block_does_not_hide_the_rest_of_the_page():
    html = '<div class="recommended"><p>text<img src="https://a.example/x.jpg"></div><div class="gallery"><img src="https://a.example/ok.jpg"></div>'
    images, _, _ = expand.parse_page(html, "https://a.example/")
    assert [i.rsplit("/", 1)[1] for i in images] == ["ok.jpg"]


def test_profile_and_feed_pages_are_not_expanded():
    for url in ("https://www.sturmgewehr.com/forums/index.php?/profile/11151-mfp-autos/content/page/14/&type=forums_topic_post",
                "https://example.com/tag/spas-12/", "https://example.com/members/joe.12/", "https://example.com/search/?q=spas"):
        assert expand.is_feed_page(url), url
    for url in ("https://forum.guns.ru/forummessage/359/2825732.html", "https://www.all4shooters.com/en/shooting/shotguns/franchi-spas-12/",
                "https://forum.example/threads/spas-12-pics.123/page-2", "https://x.example/gallery/page/2/"):
        assert not expand.is_feed_page(url), url


def test_pages_of_pictures_that_name_the_gun_are_dug_into_first():
    """(2026-11-16) The FDP-9 run dug into 80 pages of Magpul stocks and sights and never opened a page about the gun."""
    board = {"side": [rec("a", "https://stocks.example/ctr", domain="stocks.example"), rec("b", "https://sights.example/mbus", domain="sights.example"),
                      rec("c", "https://review.example/zev-fdp", domain="review.example")]}
    plain = [c.page_url for c in expand.choose_pages(board, SITES, blocklist.load(), limit=2)]
    assert plain == ["https://stocks.example/ctr", "https://sights.example/mbus"]
    named = [c.page_url for c in expand.choose_pages(board, SITES, blocklist.load(), limit=2, named=lambda r: "fdp" in r.candidate.page_url)]
    assert named == ["https://review.example/zev-fdp", "https://stocks.example/ctr"]
