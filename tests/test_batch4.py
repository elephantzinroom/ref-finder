"""Batch 4: VK queries and bigger copies (G2), X full-size rule (G2.4), era routing (G3.2)."""

import html
import json

import httpx

from wrf import config, fullsize, origin, recover, regions
from wrf.models import Candidate
from wrf.providers import builtin

VK = "https://sun9-12.userapi.com/impg/abc/photo.jpg?size=640x480&sign=1"


def vk(i):
    return f"https://sun9-12.userapi.com/impg/abc{i}/photo.jpg?size=640x480&sign=1"
OTHER = "https://collector.example/ak74_big.jpg"


def page(entities):
    return "<html><body><script>" + html.escape(json.dumps({"entities": entities}), quote=True) + "</script></body></html>"


def entity(url, w, h, dups=(), tag=""):
    return {"origUrl": url, "origWidth": w, "origHeight": h, "snippet": {"url": "https://vk.com/wall-1_2", "title": "АК-74 фото"},
            "viewerData": {"dups": [{"url": f"//avatars.mds.yandex.net/i?id={tag}{i}", "w": dw, "h": dh, "origin": {"url": o}} for i, (dw, dh, o) in enumerate(dups)]}}


def cand(url, w=640, h=480):
    return Candidate(url, "https://vk.com/wall-1_2", "vk.com", w, h, "builtin:yandex", title="АК-74 фото")


# ---- G2.2: bigger copies of VK pictures ------------------------------------------------------------------------------------------------------

def test_a_vk_picture_gets_the_biggest_copy_from_another_site_that_the_results_page_lists():
    p = page({"a": entity(VK, 640, 480, [(1000, 750, OTHER), (2400, 1800, OTHER + "2"), (3000, 2000, "https://vk.com/photo_big.jpg")])})
    items, n = recover.use_bigger_copies([cand(VK)], p, 10)
    c = items[0]
    assert n == 1 and c.image_url == "https://avatars.mds.yandex.net/i?id=1" and (c.width, c.height) == (2400, 1800)  # not the VK copy, not the 1000 px one
    assert c.original_url == VK and c.fallback_url == VK and c.page_url == "https://vk.com/wall-1_2"  # both are named; the VK picture is the fallback
    assert c.via == f"yandex other size ({OTHER}2)"


def test_nothing_is_swapped_for_a_small_gain_a_non_vk_picture_or_when_the_budget_is_used():
    small = page({"a": entity(VK, 640, 480, [(900, 700, OTHER)])})  # under the 1200 px floor
    assert recover.use_bigger_copies([cand(VK)], small, 10) == ([cand(VK)], 0)
    near = page({"a": entity(VK, 1600, 1200, [(1800, 1300, OTHER)])})  # not 1.5 times the pixels
    assert recover.use_bigger_copies([cand(VK, 1600, 1200)], near, 10)[1] == 0
    big = page({"a": entity("https://example.com/a.jpg", 640, 480, [(2400, 1800, OTHER)])})
    assert recover.use_bigger_copies([cand("https://example.com/a.jpg")], big, 10)[1] == 0  # only VK pictures
    vk_big = page({"a": entity(VK, 640, 480, [(2400, 1800, OTHER)])})
    assert recover.use_bigger_copies([cand(VK)], vk_big, 0)[1] == 0
    two = page({"a": entity(VK, 640, 480, [(2400, 1800, OTHER)]), "b": entity(vk(2), 640, 480, [(2400, 1800, OTHER + "b")])})
    items, n = recover.use_bigger_copies([cand(VK), cand(vk(2))], two, 1)
    assert n == 1 and items[1].image_url == vk(2)  # at most `left` per call


def test_the_search_provider_applies_the_swap_and_stops_after_ten_per_run():
    entities = {str(i): entity(vk(i), 640, 480, [(2400, 1800, OTHER + str(i))], tag=f"{i}-") for i in range(12)}

    def handler(request):
        return httpx.Response(200, text=page(entities))

    p = builtin.BuiltinProvider(transport=httpx.MockTransport(handler), delay=0, engines=("yandex",))
    found = p.search("АК-74 фото vk.com", pages=1)
    swapped = [c for c in found if c.via.startswith("yandex other size")]
    assert len(swapped) == recover.MAX_BIGGER == p.bigger_used and recover.MAX_BIGGER == 10
    assert p.search("АК-74 коллекция vk.com", pages=1) is not None and p.bigger_left == 0  # the budget is per run


# ---- G2.4: X pictures -------------------------------------------------------------------------------------------------------------------------

def test_x_pictures_are_asked_for_in_full_size():
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC?format=jpg&name=small") == "https://pbs.twimg.com/media/ABC?format=jpg&name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC.jpg:large") == "https://pbs.twimg.com/media/ABC.jpg:orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC.jpg") == "https://pbs.twimg.com/media/ABC.jpg?name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC?format=jpg&name=orig") == "https://pbs.twimg.com/media/ABC?format=jpg&name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/profile_images/1/me.jpg") == "https://pbs.twimg.com/profile_images/1/me.jpg"  # avatars are not media


# ---- G2.1: VK queries ------------------------------------------------------------------------------------------------------------------------

def _plan(gun, budget):
    return regions.plan(gun, origin.lookup(gun), config.load_sites(), budget, origin.load_regions())


def test_the_russian_region_gives_vk_a_share_of_its_queries_from_a_deeper_budget_up():
    for gun in ("AK-74", "PM Makarov", "SKS"):
        ru = [q for q in _plan(gun, 32) if q.region == "ru"]
        vk = [q for q in ru if q.kind == "vk"]
        assert vk and all(q.site == "vk.com" and q.language == "ru" and q.engines == "yandex images" for q in vk), gun
        assert any(w in vk[0].text for w in ("фото", "обзор", "коллекция", "ММГ", "разборка", "клейма"))
        big = [q for q in _plan(gun, 60) if q.region == "ru" and q.kind == "vk"]
        assert 3 <= len(big) <= 6 and len({q.text for q in big}) == len(big)
    assert len([q for q in _plan("Glock 17", 60) if q.kind == "vk"]) <= 1  # a western gun spends at most its one slot of the small Russian share
    for small in (8, 12, 24):
        assert not [q for q in _plan("AK-74", small) if q.kind == "vk"]  # a normal budget keeps its local query, seed and forum query


# ---- G3.2: era routing -----------------------------------------------------------------------------------------------------------------------

OLD = ("Kar98k", "Luger P08", "Mosin-Nagant", "M1 Garand", "Lee-Enfield")


def test_wikidata_years_reach_the_origin_and_old_guns_are_recognised():
    years = {g: origin.lookup(g).year for g in OLD}
    assert all(y and y < config.ERA_YEAR for y in years.values()), years
    assert origin.lookup("Kar98k").year == 1935 and origin.lookup("Glock 17").year == 1980
    assert regions.is_old(origin.lookup("Mosin-Nagant")) and not regions.is_old(origin.lookup("Glock 17")) and not regions.is_old(None)
    assert not regions.is_old(origin.lookup("Zorblax Q-9"))  # no year known: no era routing


def _hist_share(gun, budget=12):
    queries = _plan(gun, budget)
    seeds = {g["domain"] for g in origin.load_regions().get("global_seeds", []) if g.get("historical")}
    seeds |= {s["domain"] for r in origin.load_regions()["regions"].values() for s in r.get("seeds", []) if s.get("historical")}
    n = sum(1 for q in queries if q.site in seeds)
    return n, len(queries)


def test_old_guns_give_the_historical_sources_a_larger_share_of_the_queries():
    for gun in OLD:
        old_n, total = _hist_share(gun)
        assert old_n >= 3, (gun, old_n, total)
    modern = [_hist_share(g)[0] for g in ("Glock 17", "AR-15")]
    assert max(modern) <= 2  # the two museum seeds every run has
    q = [q.site for q in _plan("Kar98k", 12) if q.kind == "seed"]
    assert len(set(q)) == len(q)  # no seed twice
