"""2026-10-22: the universal gate, name collisions, militaria, replica makers, partial big-site download."""

from pathlib import Path

from wrf import accessories, blocklist, config, download, origin, regions, relevance
from wrf.models import Candidate, ImageRecord, Scores


def rec(title="", url="https://x.example/a.jpg", page="https://x.example/p", **scores):
    c = Candidate(url, page, "x.example", None, None, "t", title=title)
    return ImageRecord(c, path=Path("a.jpg"), scores=Scores(**scores))


def test_gate_drops_only_clearly_unrelated_pictures():
    keep, gone = relevance.split([rec(unrelated=0.1), rec(unrelated=config.UNRELATED_MIN - 0.01), rec(unrelated=0.97)])
    assert len(keep) == 2 and len(gone) == 1
    assert 0.5 <= config.UNRELATED_MIN <= 0.9  # loose: the good close-ups and field-strips are not lost


def test_electronics_and_appliance_titles_are_dropped_before_download():
    bl = blocklist.load()
    def reason(title, url="https://shop.example/x.jpg", page="https://shop.example/p"):
        return blocklist.check(Candidate(url, page, "shop.example", None, None, "t", title=title), bl)
    assert reason("STGW30NC60WD IGBT transistor 600V") == blocklist.NOT_GUN
    assert reason("", page="https://ozon.ru/product/stgw45hf60wd-45a-600v-tranzistor-2575401858/") == blocklist.NOT_GUN
    assert reason("Electric oven Maunfeld MCMO5016 duhovoy shkaf") == blocklist.NOT_GUN
    assert reason("Духовой шкаф Stgw") == blocklist.NOT_GUN
    assert reason("SIG Stgw 57 Sturmgewehr 57 rifle") is None
    assert reason("Stgw 90 assault rifle, Swiss army") is None
    assert reason("SG 550 Sturmgewehr 90") is None


def test_short_names_are_asked_with_a_gun_word_and_full_names_are_left_alone():
    assert regions.is_ambiguous("Stgw 57") and regions.is_ambiguous("AK-74") and regions.is_ambiguous("SKS") and not regions.is_ambiguous("Walther PPK")
    assert not regions.is_ambiguous("Glock 17 Gen 4") and not regions.is_ambiguous("Sturmgewehr 57 rifle")
    qs = regions.plan("Stgw 57", origin.lookup("Stgw 57"), config.load_sites(), 12, origin.load_regions())
    texts = [q.text for q in qs]
    assert "Stgw 57 firearm" in texts and "Stgw 57 Gewehr" in texts
    assert "Stgw 57 firearm" not in [q.text for q in regions.plan("Glock 17 Gen 4", origin.lookup("Glock 17"), config.load_sites(), 12, origin.load_regions())]


def test_replica_makers_are_blocked_by_name():
    bl = blocklist.load()
    for title, page in [("Denix Colt Peacemaker", "https://x.example/p"), ("", "https://popadiv10.ru/image/catalog/sertifikat/denix/denix_all.pdf"),
                        ("Kolser Winchester 1873", "https://x.example/p"), ("Marushin Mauser C96", "https://x.example/p"),
                        ("Replica Arms Colt Walker", "https://x.example/p"), ("", "https://www.denix.es/en/colt")]:
        c = Candidate("https://x.example/a.jpg", page, "x.example", None, None, "t", title=title)
        assert blocklist.check(c, bl) in (blocklist.AIRSOFT_TEXT, blocklist.AIRSOFT_DOMAIN), (title, page)
    ok = Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title="Pedersoli Kentucky rifle")
    assert blocklist.check(ok, bl) is None  # a maker whose guns fire is not a replica maker


def test_general_militaria_is_dropped_but_gun_accessories_stay():
    medal = rec("British WW2 naval medals", page="https://militariazone.com/general-medals/ww2-medals/itm1", accessory=0.9)
    sword = rec("Spanish broadsword 17th c", accessory=0.85)
    grenade = rec("WW2 US Mk II pineapple grenade inert", accessory=0.85)
    bayonet = rec("M4 bayonet for the M1 carbine", accessory=0.95)
    holster = rec("WW1 British officers Webley leather holster", accessory=0.95)
    rifle_page = rec("Soldier in uniform with a Stgw 57", accessory=0.05)  # CLIP sees a gun: words do not matter
    kept, gone = accessories.drop_militaria([medal, sword, grenade, bayonet, holster, rifle_page])
    assert {r.candidate.title for r in gone} == {medal.candidate.title, sword.candidate.title, grenade.candidate.title}
    assert bayonet in kept and holster in kept and rifle_page in kept


def test_best_first_takes_the_largest_and_keeps_views_varied():
    cands = [Candidate(f"https://s.example/{n}.jpg", f"https://s.example/page{n % 5}", "s.example", 100 + n, 100 + n, "t") for n in range(40)]
    cands.append(Candidate("https://s.example/huge.jpg", "https://s.example/page-huge", "s.example", 6000, 4000, "t"))
    got = download.best_first(cands, 10)
    assert len(got) == 10 and got[0].image_url.endswith("huge.jpg")
    assert len({c.page_url for c in got}) >= 5  # not ten pictures of one page
