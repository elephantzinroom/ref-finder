import httpx
import pytest

from wrf import blocklist, config, guard, learned, pipeline
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Placement
from wrf.origin import load_regions

SITES = SiteList(sites=[Site("listed.example", "high")], mainstream=["pinterest.*"])
SEEDS = learned.all_seeds(load_regions())


def html(title="", desc="", h1="", body=""):
    return (f"<html><head><title>{title}</title><meta name='description' content='{desc}'></head>"
            f"<body><h1>{h1}</h1><p>{body}</p></body></html>")


# ---- strikeplanet.ru: verified airsoft shop ------------------------------------------------------

def test_strikeplanet_is_on_the_airsoft_block_list_and_never_learned():
    probe = Candidate("https://strikeplanet.ru/a.jpg", "https://strikeplanet.ru/p", "strikeplanet.ru", None, None, "t")
    assert blocklist.check(probe) == blocklist.AIRSOFT_DOMAIN
    assert not learned.eligible("shop.strikeplanet.ru", SITES, SEEDS)


# ---- page text rules ------------------------------------------------------------------------------

@pytest.mark.parametrize("page", [
    html(title="Planeta strajkbola | airsoft shop"),
    html(title="Gun shop", desc="Best airsoft and replica rifles"),
    html(title="Shop", h1="Страйкбольные автоматы"),
    html(title="Shop", body="airsoft AEG, airsoft pistol, airsoft BBs"),
    html(title="Shop", body="Replika AK-74 Replika Glock Replika M4"),
])
def test_airsoft_pages_trip(page):
    assert guard.page_trips(page)


@pytest.mark.parametrize("page", [
    html(title="Collector rifles", body="Mosin Nagant, Mauser 98, Colt 1911 photos"),
    html(title="Gun shop", body="we also have one airsoft category link in the footer"),
    html(title="Gun shop", body="airsoft replica"),  # two hits: under the body threshold
    html(title="Deactivated AK-74 replica cutaway", desc="training weapon"),  # allow-list words
    html(title="Охолощенное оружие СХП", h1="ММГ автоматы", body="реплика"),
    "",
])
def test_real_gun_pages_pass(page):
    assert guard.page_trips(page) is None


def test_body_hits_are_cleared_by_deactivated_words():
    body = "replica replica replica replica deactivated"
    assert guard.page_trips(html(title="Militaria", body=body)) is None


def test_image_titles_and_urls_are_checked_too():
    assert guard.images_trip([("https://x.example/airsoft-m4.jpg", "https://x.example/p", "M4")])
    assert guard.images_trip([("https://x.example/a.jpg", "https://x.example/p", "Glock 17 replica toy")])
    assert guard.images_trip([("https://x.example/a.jpg", "https://x.example/p", "Glock 17 field strip")]) is None


# ---- the polite fetcher -----------------------------------------------------------------------------

def fetcher(handler):
    return guard.PageFetcher(delay=0, transport=httpx.MockTransport(handler))


def test_fetcher_reads_robots_first_and_respects_it():
    seen = []

    def handler(req):
        seen.append(req.url.path)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        return httpx.Response(200, text="<html>ok</html>", headers={"content-type": "text/html"})

    f = fetcher(handler)
    assert f("https://shop.example/catalog") == "<html>ok</html>"
    assert f("https://shop.example/private/x") is guard.DISALLOWED
    assert seen[0] == "/robots.txt" and "/private/x" not in seen
    assert seen.count("/robots.txt") == 1  # asked once per host


def test_fetcher_failures_are_none_not_errors():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path == "/gone":
            return httpx.Response(404)
        if req.url.path == "/pdf":
            return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
        raise httpx.ConnectError("down")

    f = fetcher(handler)
    assert f("https://s.example/gone") is None and f("https://s.example/pdf") is None
    assert f("https://s.example/dead") is None and f("ftp://s.example/x") is None


def test_fetcher_caps_the_page_size():
    big = "x" * (guard.PAGE_BYTES * 3)
    f = fetcher(lambda req: httpx.Response(404) if req.url.path == "/robots.txt" else
                httpx.Response(200, text=big, headers={"content-type": "text/html"}))
    assert len(f("https://s.example/")) <= guard.PAGE_BYTES


# ---- vetting ---------------------------------------------------------------------------------------

def store_with(domain, score=0.7, pages=()):
    s = learned.Store({"us": {domain: {"score": score, "runs": 2, **({"pages": list(pages)} if pages else {})}}})
    return s


def test_clean_domain_is_marked_checked_and_airsoft_domain_is_blocked():
    store = learned.Store({"us": {
        "gunshop.example": {"score": 0.7, "runs": 2, "pages": ["https://gunshop.example/a"]},
        "sneaky.example": {"score": 0.6, "runs": 2, "pages": ["https://sneaky.example/a"]},
    }})
    pages = {
        "https://gunshop.example/a": html(title="Mauser 98 photos"),
        "https://gunshop.example/": html(title="Gun shop"),
        "https://sneaky.example/a": html(title="Rifle photo"),
        "https://sneaky.example/": html(title="Airsoft megastore", h1="AEG rifles"),
    }
    out, blocked = guard.vet(store, SITES, SEEDS, fetch=lambda u: pages[u])
    assert out["us"]["gunshop.example"]["checked"] is True
    assert "sneaky.example" not in out.get("us", {}) and "airsoft" in blocked["sneaky.example"]
    assert out.blocked["sneaky.example"] == blocked["sneaky.example"]
    assert learned.suggestions(out, SITES, SEEDS) == {"us": ["gunshop.example"]}  # blocked one is gone


def test_unreachable_pages_leave_the_domain_unchecked_for_next_time():
    store = store_with("flaky.example", pages=["https://flaky.example/a"])
    out, blocked = guard.vet(store, SITES, SEEDS, fetch=lambda u: None)
    assert blocked == {} and not out["us"]["flaky.example"].get("checked")
    assert learned.suggestions(out, SITES, SEEDS) == {}  # not usable until vetted


def test_robots_disallowed_pages_are_not_read_the_image_text_decides():
    store = store_with("closed.example", pages=["https://closed.example/a"])
    out, blocked = guard.vet(store, SITES, SEEDS, fetch=lambda u: guard.DISALLOWED)
    assert blocked == {} and out["us"]["closed.example"]["checked"] is True
    bad = ImageRecord(candidate=Candidate("https://closed.example/airsoft.jpg", "https://closed.example/a",
                                          "closed.example", None, None, "t", title="M4"))
    bad.placement = Placement("side", 1, 0.8)
    out2, blocked2 = guard.vet(store_with("closed.example"), SITES, SEEDS, fetch=lambda u: guard.DISALLOWED,
                               placed=[bad])
    assert "closed.example" in blocked2  # its own image URL already says airsoft


def test_only_domains_over_the_use_threshold_are_fetched_and_at_most_max_domains():
    fetched = []
    store = learned.Store({"us": {
        "low.example": {"score": 0.2, "runs": 1},
        **{f"d{i}.example": {"score": 0.9 - i * 0.01, "runs": 2} for i in range(5)},
    }})
    guard.vet(store, SITES, SEEDS, fetch=lambda u: fetched.append(u) or html(title="fine"), max_domains=2)
    domains = {u.split("/")[2] for u in fetched}
    assert domains == {"d0.example", "d1.example"}  # best two only; low.example never fetched


def test_store_round_trip_keeps_blocked_checked_and_pages(tmp_path):
    store = learned.Store({"ru": {"a.ru": {"score": 0.7, "runs": 3, "checked": True, "pages": ["https://a.ru/x"]}}},
                          {"bad.ru": "airsoft/replica words in the page title or headings"})
    path = tmp_path / "learned_sites.json"
    learned.save(store, path)
    got = learned.load(path)
    assert got == store and got.blocked == store.blocked
    assert got["ru"]["a.ru"]["checked"] is True and got["ru"]["a.ru"]["pages"] == ["https://a.ru/x"]
    assert learned.load(tmp_path / "none.json").blocked == {}


def test_blocked_domains_are_not_learned_again_and_pages_are_remembered():
    store = learned.Store(blocked={"bad.example": "x"})
    recs = []
    for dom in ("bad.example", "good.example"):
        for i in range(3):
            c = Candidate(f"https://{dom}/{i}.jpg", f"https://{dom}/p{i}", dom, None, None, "t")
            r = ImageRecord(candidate=c)
            r.placement = Placement("side", i + 1, 0.8)
            recs.append(r)
    out = learned.observe(store, recs, SITES, SEEDS)
    assert set(out["us"]) == {"good.example"} and out.blocked == {"bad.example": "x"}
    assert out["us"]["good.example"]["pages"] == ["https://good.example/p0", "https://good.example/p1",
                                                 "https://good.example/p2"]


# ---- end to end: images look innocent, the site is an airsoft shop --------------------------------

def test_shop_with_innocent_image_titles_is_blocked_then_dropped_next_run(tmp_path):
    # (the test name must not contain a filtered word: pytest puts it into the temp path = image URLs)
    import numpy as np
    from PIL import Image

    files = []
    for i in range(4):
        f = tmp_path / f"p{i}.jpg"
        rng = np.random.default_rng(900 + i)
        Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize((1500, 1000), Image.NEAREST).save(f)
        files.append(f)

    class Provider:
        name = "p"

        def search(self, query, site=None, limit=50):
            if query != "Glock 17":
                return []
            return [Candidate(f.resolve().as_uri(), f"https://sneaky.example/gallery/{f.stem}", "sneaky.example",
                              None, None, "t", title="Glock 17 side view") for f in files]

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun = 0.9
            r.scores.angle = {"side": 0.9}
        return recs

    path = tmp_path / "learned_sites.json"
    common = dict(sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                  score_fn=score, learned_path=path)
    fetch = lambda u: html(title="Airsoft megastore", h1="Airsoft rifles")  # noqa: E731
    first = pipeline.run("Glock 17", Provider(), page_fetch=fetch, **common)
    assert first.placed == 4 and "sneaky.example" in first.learned_blocked
    stored = learned.load(path)
    assert "sneaky.example" in stored.blocked and not stored.get("us", {}).get("sneaky.example")

    second = pipeline.run("Glock 17", Provider(), page_fetch=fetch, **common)
    assert second.placed == 0 and second.blocked_text == 4  # its images are dropped from now on


# ---- T32: museums are seeds, game words need two hits -------------------------------------------

def test_one_stray_3d_model_mention_does_not_condemn_a_page_but_two_game_words_do():
    museum = "<title>DigitaltMuseum</title><meta name='description' content='Photographs, objects and 3D models.'>"
    assert guard.page_trips(museum) is None
    gamey = "<title>Pistol 3D model for Unity</title><h1>Download the game asset</h1>"
    assert "video game" in guard.page_trips(gamey)


def test_global_seed_domains_are_seeds_and_their_stored_blocks_are_ignored():
    from wrf import learned
    from wrf.origin import load_regions

    seeds = learned.all_seeds(load_regions())
    assert {"digitaltmuseum.org", "digitaltmuseum.se", "digitaltmuseum.no", "osob.store"} <= seeds
    assert learned.is_seed("www.digitaltmuseum.se", seeds) and not learned.is_seed("example.com", seeds)
    assert not learned.eligible("digitaltmuseum.se", SITES, seeds)  # never learned, so never vetted or blocked


def test_slow_sites_get_a_few_pages_in_a_normal_run_and_more_in_the_deep_search(monkeypatch):
    import httpx

    monkeypatch.setattr(guard.runctl.time, "sleep", lambda s: None)  # the 20 s Crawl-delay waits are not really waited

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 20\n")
        return httpx.Response(200, text="<html>ok</html>", headers={"content-type": "text/html"})

    slow = guard.PageFetcher(delay=1.0, transport=httpx.MockTransport(handler))
    assert slow("https://slow.example/a") == "<html>ok</html>"  # asks 20 s: a normal run reads a few pages (150 s / 20 s = 7), not none
    assert slow._quota["slow.example"] == 6 and "slow.example" not in slow._too_slow
    deep = guard.PageFetcher(delay=0.001, transport=httpx.MockTransport(handler), skip_over=None)
    assert deep("https://slow.example/a") == "<html>ok</html>"  # the real wait is the Crawl-delay, capped at 30 s
    assert "slow.example" not in deep._too_slow and "slow.example" not in deep._quota
