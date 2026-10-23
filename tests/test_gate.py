"""2026-10-22: the universal gate, name collisions, militaria, replica makers, partial big-site download."""

from pathlib import Path

from wrf import accessories, blocklist, config, download, download_plan, origin, regions, relevance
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
    got = download_plan.best_first(cands, 10)
    assert len(got) == 10 and got[0].image_url.endswith("huge.jpg")
    assert len({c.page_url for c in got}) >= 5  # not ten pictures of one page


def test_rifle_grenades_are_accessories_not_unrelated_and_not_militaria():
    grenade = rec("SWISS FLYING CARROTS: Stgw. 57 Rifle Grenades", unrelated=0.99, accessory=0.4)
    plain = rec("WW2 US Mk II pineapple grenade inert", unrelated=0.99, accessory=0.4)
    keep, gone = relevance.split([grenade, plain])
    assert keep == [grenade] and gone == [plain]  # the gate leaves the rifle grenade alone
    kept, dropped = accessories.drop_militaria([grenade, rec("Stgw 57 Gewehrgranate", accessory=0.4)])
    assert not dropped
    kept, acc = accessories.split([grenade])
    assert acc == [grenade] and grenade.scores.accessory >= config.ACCESSORY_MIN


def test_gun_type_comes_from_the_name_and_machine_guns_are_never_checked():
    from wrf import gun_type, rivals

    assert rivals.gun_type("Glock 17") == "pistol" and rivals.gun_type("Walther PPK") == "pistol"
    assert rivals.gun_type("Stgw 57") == "rifle" and rivals.gun_type("AK-74") == "rifle"
    assert rivals.gun_type("MG 42 machine gun") is None and rivals.gun_type("Some Unknown Thing") is None
    records = [rec(unrelated=0.0)]
    assert gun_type.split(records, None, "x") == (records, [])  # no own type: nothing dropped
    assert gun_type.split(records, "pistol", "x") == (records, [])  # no embeddings (offline scorer): nothing dropped


def test_a_long_crawl_delay_limits_a_site_instead_of_skipping_it(monkeypatch):
    from wrf import runctl

    thr = download.DomainThrottle(1.0, skip_over=config.LONG_CRAWL_DELAY)
    monkeypatch.setattr(download.DomainThrottle, "_delay_for", lambda self, host: 30.0)
    cands = [Candidate(f"https://forum.example/{n}.jpg", f"https://forum.example/p{n}", "forum.example", 800 + n, 600, "t") for n in range(40)]
    with runctl.running(lambda m: None, 1200) as ctl:
        download_plan.skip_long_waits(cands, thr)
    assert len(cands) - len(thr.dropped) == int(config.LONG_SITE_SECONDS // 30)  # 5 pictures of 40
    assert "forum.example" not in thr.dead and ctl.skipped_sites["forum.example"].startswith("partial")
    deep = download.DomainThrottle(1.0, skip_over=None)
    with runctl.running(lambda m: None, 1200) as ctl:
        download_plan.skip_long_waits(cands, deep)
    assert len(cands) - len(deep.dropped) == int(1200 * 0.4 // 30)  # the Deeper search: its whole share


def test_page_fetcher_reads_a_few_pages_of_a_slow_site():
    import httpx

    from wrf import guard, runctl

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 30\n")
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})

    with runctl.running(lambda m: None, 1200) as ctl:
        fetch = guard.PageFetcher(delay=1.0, transport=httpx.MockTransport(handler))
        fetch._wait = lambda host: True  # no real 30 s waits in a test
        got = [fetch(f"https://slow.example/{n}") for n in range(8)]
    assert got.count("<html></html>") == 5 and got[5] is None  # 150 s / 30 s = 5 pages
    assert ctl.skipped_sites["slow.example"].startswith("partial: 5 pages")


def test_game_titles_match_without_punctuation_and_with_subtitles_studios_and_local_names():
    bl = blocklist.load()

    def reason(title, url="https://x.example/a.jpg", page="https://x.example/p"):
        return blocklist.check(Candidate(url, page, "x.example", None, None, "t", title=title), bl)

    for title in ["S.T.A.L.K.E.R. 2 AKS-74U", "STALKER2 Heart of Chornobyl weapons", "S T A L K E R 2 guns", "AKS-74U | Heart of Chornobyl", "GSC Game World AKS-74U",
                  "Сердце Чернобыля - АКС-74У", "Escape from Tarkov / Battlestate Games AK-74", "ESCAPE-FROM-TARKOV ak74", "Mundfish Atomic Heart weapons",
                  "Infinity Ward Modern Warfare 3 AK-74"]:
        assert reason(title) == blocklist.GAME_TEXT, title
    for title in ["AKS-74U carbine, Tula Arms Plant", "Stalker (1979 film) camera", "AK-74 field strip", "Tarkovsky film still"]:
        assert reason(title) is None, title


def test_text_read_out_of_a_render_drops_it_but_ordinary_photos_are_never_read():
    from wrf import ocr_games

    shot = rec(game=0.6)
    photo = rec(game=0.05)
    reads = []

    def fake_read(path):
        reads.append(path)
        return "S.T.ALKER 2 HEARTOFCHORNOBYL GSC GAMEWORLD"

    kept, gone = ocr_games.split([shot, photo], read=fake_read)
    assert gone == [shot] and kept == [photo] and len(reads) == 1  # only the render-like picture was read
    assert shot.scores.game_text
    kept, gone = ocr_games.split([rec(game=0.6)], read=lambda p: "Colt AR-15 A2 serial 12345 made in Hartford")
    assert gone == [] and len(kept) == 1
    assert ocr_games.game_word("GSC Game World") and ocr_games.game_word("Heart of Chornobyl") and ocr_games.game_word("hello") is None


def test_the_ocr_reader_is_optional_and_a_missing_one_drops_nothing(monkeypatch, tmp_path):
    from wrf import ocr_games

    monkeypatch.setattr(ocr_games, "_engine", lambda: None)
    ocr_games._CACHE.clear()
    r = rec(game=0.9)
    r.path = tmp_path / "a.jpg"
    assert ocr_games.read_text(r.path) == "" and ocr_games.split([r])[1] == []
