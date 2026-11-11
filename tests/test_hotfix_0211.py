"""Hotfix 0.21.1: rival names inside our own name, calibres, the type check, the side model deciding Side, headings that fit, the update notifier, the poster cut ..."""

import json
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image

from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores


def cand(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


# ---- 21 / 22 / 24: MCX inside MCX Spear, M7 = MCX Spear, the MCX family -------------------------------------------------------------

@pytest.mark.parametrize("title", ["SIG Sauer MCX Spear rifle review", "MCX Spear LT", "kalashnikov.ru MCX Spear", "SIG MCX Spear vs MCX Rattler.jpg", "XM7 rifle US Army", "NGSW-R .277 Fury"])
def test_the_mcx_spear_is_never_a_rival_of_itself(title):
    assert rivals.names_other_gun(title, "SIG MCX Spear") is None


@pytest.mark.parametrize("title", ["SIG MCX Virtus rifle", "SIG Sauer MCX rifle", "MCX Rattler 300 Blackout", "SIG 716G2 patrol", "SIG 522 rifle"])
def test_the_other_mcx_family_guns_are_rivals_on_the_spear_board(title):
    assert rivals.names_other_gun(title, "SIG MCX Spear")


def test_m7_and_the_mcx_spear_are_one_gun_both_ways():
    assert rivals.names_other_gun("SIG Sauer MCX Spear", "m7") is None and rivals.names_other_gun("SIG XM7 rifle", "SIG MCX Spear") is None
    assert rivals.names_ours("US Army XM7 with the MCX Spear", rivals.naming_keys("SIG MCX Spear")) and rivals.names_ours("the MCX Spear", rivals.naming_keys("m7"))


def test_a_rival_name_that_is_the_start_of_our_longer_name_is_not_a_rival():
    assert rivals.names_other_gun("Glock 17 Gen4 pistol", "Glock 17") is None and rivals.names_other_gun("AK-74M rifle", "AK-74") is None


# ---- 11 / 23: calibres are not guns ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", [".45 ACP", "9x19", "7.62x39", "5.56 NATO", ".277 Fury", "6.8x51", ".308 Winchester", "7.62x51mm"])
def test_calibres_are_never_gun_names(name):
    assert rivals.is_calibre(name)
    assert rivals.names_other_gun(f"Colt 1911 {name} review", "Colt 1911") is None


def test_gun_names_with_numbers_are_not_calibres():
    assert not rivals.is_calibre("Type 89") and not rivals.is_calibre("AK-74") and not rivals.is_calibre("MP5")
    assert rivals.names_other_gun("Howa Type 89 rifle", "Howa Type 20") and rivals.names_other_gun("Type89F howa", "Howa Type 20")


# ---- 2: alt text and captions ------------------------------------------------------------------------------------------------------

def test_alt_text_and_captions_are_kept_and_name_the_other_gun_on_a_page_that_names_two():
    html = '<html><title>PPSh-41 and the Sten</title><body><img src="/a.jpg" alt="Sten Mk II submachine gun"><figure><img src="/b.jpg"><figcaption>PPSh-41 drum</figcaption></figure></body></html>'
    stats: dict = {}
    expand_page.parse_page(html, "https://x.example/p", stats)
    assert stats["alts"]["https://x.example/a.jpg"] == "Sten Mk II submachine gun" and stats["alts"]["https://x.example/b.jpg"] == "PPSh-41 drum"
    one = cand("PPSh-41 and the Sten", img="https://x.example/a.jpg", alt="Sten Mk II submachine gun")
    two = cand("PPSh-41 and the Sten", img="https://x.example/b.jpg", alt="PPSh-41 drum")
    kept, dropped = rivals.drop_other_gun([one, two], "PPSh-41")
    assert dropped == 1 and kept[0].alt == "PPSh-41 drum"


# ---- 10 / 12: the type check and the accessory filter -------------------------------------------------------------------------------

def test_the_picture_type_check_never_drops_a_picture_whose_title_names_our_gun():
    rec = ImageRecord(cand("Colt 1911 .45 pistol"), path=None)
    rec.embedding = np.ones(512, dtype=np.float32)
    assert gun_type.text_points_elsewhere(cand("Colt 1911 submachine gun"), "pistol") is True
    assert gun_type.text_points_elsewhere(cand("Colt 1911 pistol"), "pistol") is False
    kept, gone = gun_type.split([rec], "pistol", "Colt 1911", named=lambda r: True)
    assert gone == []


def test_a_whole_gun_is_not_an_accessory_picture():
    s = Scores(accessory=0.975, right_gun=0.3, whole_gun=0.9)
    assert accessories.whole_gun(s) and not accessories.is_accessory(ImageRecord(cand("M1911A1 lot"), scores=s))
    s2 = Scores(accessory=0.975, right_gun=0.3, whole_gun=0.1)
    assert accessories.is_accessory(ImageRecord(cand("holster"), scores=s2))


# ---- 13 / 28 / 7: blank guns, figures, art ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("title,img", [("Сигнальный пистолет Kuzey 1911 gold", "https://x.example/a.jpg"), ("Schreckschuss Pistole 1911", "https://x.example/a.jpg"),
                                       ("Little Armory 1/12 Howa Type 89", "https://x.example/a.jpg"), ("Howa 89 1/12 kit", "https://x.example/a.jpg"),
                                       ("Howa", "https://x.example/howa_type_89_assault_rifle_by_fisherchanx86-d9abc12.png"), ("Howa", "https://www.deviantart.com/a.jpg")])
def test_signal_copies_figures_and_art_are_dropped(title, img):
    assert blocklist.check(cand(title, img=img))


def test_real_conversions_and_manual_figures_stay():
    assert blocklist.check(cand("Colt 1911 СХП охолощенный")) is None and blocklist.check(cand("Colt M1911 field strip Figure 2")) is None


def test_boxes_labels_and_presentation_cases_are_accessory_words():
    assert accessories.text_hit(cand("Colt 1911 presentation case with spare grips")) and accessories.text_hit(cand("Colt MK IV Series 70 factory box label"))


# ---- 14 / 15: Wikimedia thumbnails, tracking pixels ---------------------------------------------------------------------------------

def test_a_wikimedia_thumbnail_width_it_does_not_list_becomes_a_listed_thumbnail():  # (0.28) Wikimedia is asked for thumbnails only, never the original
    t = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1200px-Colt_1911.jpg"
    assert fullsize.upgrade_url(t) == "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1920px-Colt_1911.jpg"
    ok = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1280px-Colt_1911.jpg"
    assert fullsize.upgrade_url(ok) == ok


def test_tracking_pixels_and_interface_pictures_are_not_page_pictures():
    html = '<img src="https://www.facebook.com/tr?id=1&ev=PageView"><img src="/img/dropdownArrow.png"><img src="/img/colt_1911.jpg">'
    images, _, _ = expand_page.parse_page(html, "https://x.example/p")
    assert images == ["https://x.example/img/colt_1911.jpg"]


# ---- 16 / 25 / 26: search names ----------------------------------------------------------------------------------------------------

def test_search_names_never_carry_a_country_in_brackets_and_keep_the_model_number():
    assert search_name.clean_label("Howa Type 20 assault rifle (Japan)") == "Howa Type 20"
    assert search_name.clean_label("Zastava M70 rifle") == "Zastava M70 rifle" and search_name.clean_label("76 mm air defense gun M1938 (3-K)").endswith("(3-K)")
    w = origin.lookup("Howa Type 20 assault rifle (Japan)")
    assert search_name.for_origin("Howa Type 20 assault rifle (Japan)", w) == "Howa Type 20" and w.manufacturer == "Howa Machinery"
    assert search_name.lost_model("howa type", "Howa Type 20") and not search_name.lost_model("Howa Type 20 rifle", "Howa Type 20")


def test_m_1911_is_written_m1911():
    assert search_name.for_origin("M 1911", origin.lookup("M 1911")).endswith("M1911") or "M 1911" not in search_name.for_origin("M 1911", origin.lookup("M 1911"))


# ---- 8: the side model decides Side against Other angles ---------------------------------------------------------------------------

def _angled():
    return Scores(right_gun=0.9, angle={"side": 0.2, "three_quarter": 0.7}, oblique=0.2)


def test_a_profile_the_side_model_reads_clearly_goes_to_side_even_when_the_old_prompts_say_three_quarter():
    s = _angled()
    assert sorter.assign_section(s) == "angles"
    s.side_read, s.side_score = True, 1.4
    assert sorter.assign_section(s) == "side"
    s.side_score = 0.6
    assert sorter.assign_section(s) == "angles"
    s.side_score, s.oblique = 1.4, 0.95
    assert sorter.assign_section(s) == "angles"  # clearly oblique stays Other angles


def test_the_sorter_reads_the_side_model_only_for_pictures_that_would_be_angles(monkeypatch, tmp_path):
    f = tmp_path / "a.png"
    Image.new("RGB", (40, 30), "white").save(f)
    angled = ImageRecord(cand("x"), path=f, scores=_angled())
    plain = ImageRecord(cand("y"), path=f, scores=Scores(right_gun=0.9, angle={"side": 0.9}))
    calls = []
    monkeypatch.setattr(orientation, "scores_for", lambda paths: calls.append(len(paths)) or [1.5] * len(paths))
    assert sorter.read_sides([angled, plain], (), False, config.RIGHT_GUN_MIN) == 1 and calls == [1]
    assert angled.scores.side_read and angled.scores.side_score == 1.5 and not plain.scores.side_read


# ---- 5 / 9: the muzzle direction groups every section, silently ---------------------------------------------------------------------

def test_every_section_is_grouped_by_direction_without_a_heading(monkeypatch):
    scores = iter([-0.9, 0.9, -0.8, 0.8, -0.9, 0.7, 0.9, -0.9, 0.8])
    monkeypatch.setattr(orientation, "scores_for", lambda paths: [next(scores) for _ in paths])
    board = {}
    for sec in ("side", "angles", "closeups"):
        recs = []
        for i in range(3):
            r = ImageRecord(cand(f"{sec}{i}"), path=Path("x.png"))
            r.placement = Placement(sec, i + 1)
            recs.append(r)
        board[sec] = recs
    pipeline_end.orient_board(board, (), False)
    for sec, recs in board.items():
        labels = [r.scores.orient for r in recs]
        assert labels == sorted(labels, key=orientation.LABELS.index) and "left" in labels and "right" in labels, sec
        if sec != "side":
            assert not any(pur_blocks.sub_tag(sec, r)[1] for r in recs), sec  # (a heading only in Side)


# ---- 30: headings that fit ------------------------------------------------------------------------------------------------------------

def _board_with_one_picture_per_section(tmp_path):
    f = tmp_path / "a.png"
    Image.new("RGB", (300, 200), "white").save(f)
    board = {}
    for name in ("side", "angles", "closeups", "wear", "accessories", "disassembled", "magazines"):
        r = ImageRecord(cand(name), path=f, width=300, height=200)
        r.placement = Placement(name, 1)
        board[name] = [r]
    return board


@pytest.mark.parametrize("direction", ["vertical", "horizontal"])
def test_no_two_headings_or_heading_and_picture_overlap_on_a_board_with_one_picture_per_section(tmp_path, direction):
    board = _board_with_one_picture_per_section(tmp_path)
    if direction == "horizontal":
        from wrf import pur_columns

        images, labels, _ = pur_columns.layout(board, 8)
    else:
        images, labels, _ = pur.layout(board, 8)
    boxes = [(lb.x, lb.y, lb.x + pur_blocks.heading_width(lb.text), lb.y + pur.LABEL_BAND * 0.6, lb.text) for lb in labels if not lb.scale]
    boxes += [(i.x - i.width / 2, i.y - i.height / 2, i.x + i.width / 2, i.y + i.height / 2, "picture") for i in images]
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            x0, y0, x1, y1, _ = boxes[a]
            u0, v0, u1, v1, _ = boxes[b]
            assert not (x0 < u1 and u0 < x1 and y0 < v1 and v0 < y1), (boxes[a], boxes[b])


def test_headings_are_short():
    assert pur.SECTION_LABELS["accessories"] == "Accessories" and all(len(v) <= 24 for v in pur.SECTION_LABELS.values())


# ---- 17 / 18 / 19: wording ------------------------------------------------------------------------------------------------------------

def test_wording_of_the_headings_the_board_tip_and_about():
    from wrf import about, notices

    assert orientation.TEXT["left"] == "Left side" and orientation.TEXT["right"] == "Right side"
    assert "in PureRef" not in notices.BOARD_TIP and notices.BOARD_TIP.startswith("Tip: select any picture") and "in PureRef" in notices.PUREREF_TIP
    html = about.about_html()
    assert "Guide" not in html and "Coming later" not in html and "⚠" not in html and "always check references" not in html


# ---- 20: the update notifier ----------------------------------------------------------------------------------------------------------

def test_a_newer_version_is_offered_a_skipped_or_older_one_is_not():
    raw = json.dumps({"version": "0.22.0", "date": "2026-11-02", "whats_new": "better boards", "url": "https://shop.example/library"})
    u = updates.newer("", "0.21.1", raw)
    assert u and u.version == "0.22.0" and updates.message(u) == "Version 0.22.0 is available: better boards."
    assert updates.newer("0.22.0", "0.21.1", raw) is None and updates.newer("", "0.22.0", raw) is None and updates.newer("", "0.21.1", "junk") is None
    assert updates.parse(json.dumps({"version": "0.22.0", "url": "javascript:alert(1)"})).url == ""


def test_the_update_question_is_one_plain_get_and_any_failure_is_silent():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, text='{"version": "9.9.9"}')

    assert updates.fetch("https://files.example/version.json", transport=httpx.MockTransport(handler)) == '{"version": "9.9.9"}'
    r = seen[0]
    assert r.method == "GET" and not r.content and "cookie" not in r.headers and "authorization" not in r.headers and r.url.query == b""
    assert updates.fetch("https://files.example/v.json", transport=httpx.MockTransport(lambda req: httpx.Response(500))) is None

    def boom(request):
        raise httpx.ConnectError("offline")

    assert updates.fetch("https://files.example/v.json", transport=httpx.MockTransport(boom)) is None
    assert updates.fetch() is None  # (the shipped address is a placeholder: nothing is asked)


def test_the_preference_defaults_and_the_address_constant():
    from wrf import settings

    assert settings.Settings().check_updates is True and settings.Settings().skipped_version == ""
    assert config.VERSION_URL.endswith("version.json")


# ---- 3: posters cut into their views --------------------------------------------------------------------------------------------------

def test_a_poster_is_cut_at_its_background_bands_and_the_banner_is_dropped(tmp_path):
    im = Image.new("RGB", (800, 1500), (245, 245, 245))
    for y0, y1 in ((10, 100), (230, 650), (700, 800), (860, 1400)):  # a banner and three photographs
        im.paste(Image.new("RGB", (700, y1 - y0), (60, 50, 40)), (50, y0))
    f = tmp_path / "poster.png"
    im.save(f)
    files = poster.cut_file(f)
    sizes = [Image.open(p).size for p in files]
    assert len(files) == 3 and all(w == 800 for w, _ in sizes)
    rec = ImageRecord(Candidate("https://candrsenal.com/p.png", "https://candrsenal.com/arms-gallery/", "candrsenal.com", None, None, "poster", credit="C&Rsenal"), path=f)
    out, cut = poster.cut_records([rec, ImageRecord(cand("plain"), path=f)])
    assert cut == 1 and len(out) == 4 and out[0].candidate.source == "poster-view" and out[0].candidate.page_url == "https://candrsenal.com/arms-gallery/"
    assert out[0].candidate.image_url.endswith("#view1") and out[0].candidate.credit == "C&Rsenal" and out[-1].candidate.source == "t"


# ---- 32: the zero-size resize ------------------------------------------------------------------------------------------------------------

def test_a_strip_never_reaches_a_zero_size_resize(tmp_path):
    assert checks.laplacian_variance(np.zeros((1, 2000), dtype="uint8")) == 0.0 and checks.laplacian_variance(np.zeros((2000, 1), dtype="uint8")) == 0.0
    f = tmp_path / "s.png"
    Image.new("RGB", (2000, 1), "grey").save(f)
    kept, dropped = checks.basic([ImageRecord(cand("s"), path=f)], 800)
    assert not kept and dropped[0].reason == "broken"


# ---- 1: the full-size originals step has a time share per site -----------------------------------------------------------------------------

def test_a_slow_site_gets_only_the_pages_that_fit_its_share(monkeypatch):
    from wrf import originals

    thumbs = [Candidate(f"https://forum.guns.ru/i{n}.jpg", f"https://forum.guns.ru/t/{n}", "forum.guns.ru", 200, 150, "t") for n in range(40)]
    thumbs += [Candidate(f"https://fast.example/i{n}.jpg", f"https://fast.example/t/{n}", "fast.example", 200, 150, "t") for n in range(10)]
    seen = {}

    async def fake_collect(cands, delay, transport):
        seen["pages"] = cands
        return [[] for _ in cands]

    monkeypatch.setattr(originals, "_collect", fake_collect)
    originals.upgrade(thumbs, Path("."), limit=60)
    hosts = [c.page_url.split("/")[2] for c in seen["pages"]]
    assert hosts.count("forum.guns.ru") == 4 and hosts.count("fast.example") == 10  # (30 s a page, 120 s a site)


def test_a_transliterated_orbeez_toy_is_dropped():
    assert blocklist.check(cand("x", page="https://ozon.kz/product/avtomat-ak74-s-orbizami-s-avtomaticheskim-rezhimom-1219140057/"))


def test_two_photographs_that_overlap_in_height_but_do_not_touch_become_two_pictures(tmp_path):
    im = Image.new("RGB", (900, 1100), (245, 245, 245))
    for y0, y1 in ((200, 600),):
        im.paste(Image.new("RGB", (300, y1 - y0), (60, 50, 40)), (40, y0))  # a photograph in the left half ...
    im.paste(Image.new("RGB", (300, 400), (40, 60, 90)), (520, 450))  # ... and another one lower right, overlapping in height
    f = tmp_path / "poster2.png"
    im.save(f)
    files = poster.cut_file(f)
    sizes = sorted(Image.open(p).size for p in files)
    assert len(files) == 2 and all(w < 450 for w, _ in sizes)


# ---- 0.21.2 ---------------------------------------------------------------------------------------------------------------------------

def test_a_board_picture_is_stored_at_4000_px_at_most_and_the_blob_is_not_kept_twice(tmp_path):
    from wrf import pur

    Image.new("RGB", (5000, 3000), (10, 20, 30)).save(tmp_path / "big.jpg")
    png, w, h = pur.to_png(tmp_path / "big.jpg")
    assert max(w, h) == 4000 and pur.PUR_MAX_SIDE == 4000
    img = pur._Image(png, 0, 0, 100, 60, w, h)
    pur._build([img], [], (100, 60))
    assert img.png == b""  # released once it is in the file buffer


def test_the_whole_run_time_limit_is_20_minutes_and_45_for_the_deeper_search():
    from wrf import runctl

    assert runctl.budget_for(False) == 20 * 60 and runctl.budget_for(True) == 45 * 60


def test_the_sites_that_slowed_the_run_are_named_when_the_time_limit_is_hit():
    from wrf import funnel, runctl
    from wrf.report import RunReport

    ctl = runctl.RunControl(budget=5)
    ctl.waited = {"forum.guns.ru": 210.4, "fast.example": 3.0, "modernfirearms.net": 95.0}
    assert ctl.slowest() == [("forum.guns.ru", 210), ("modernfirearms.net", 95)]
    r = RunReport(gun="x", out_dir=Path("."))
    r.stopped_early, r.slow_sites = "time budget used up", ctl.slowest()
    assert "Sites that slowed the run: forum.guns.ru (210 s of waiting), modernfirearms.net (95 s of waiting)" in funnel.stopped_line(r)


def test_airsoft_inside_a_joined_domain_name_and_the_other_junk_of_the_panel_review_are_dropped():
    assert blocklist.check(cand("Amoeba M4", img="https://eshop-aresairsoft.com/a.jpg", page="https://eshop-aresairsoft.com/p"))
    assert blocklist.check(cand("slides", img="https://ppt-online.org/a.jpg", page="https://ppt-online.org/759244"))
    assert blocklist.check(cand("детский автомат"))


def test_a_gun_with_few_pictures_keeps_the_base_right_gun_minimum_even_at_max():
    assert sorter.right_gun_min_for(60) == config.RIGHT_GUN_MIN and sorter.right_gun_min_for(1000) == config.RIGHT_GUN_MIN + 0.25


def test_m7_is_also_searched_as_the_mcx_spear():
    w = origin.lookup("m7")
    assert "SIG MCX Spear" in w.variants


def test_the_panel_report_counts_moved_pictures_separately():
    import sys

    sys.path.insert(0, str(config.PROJECT_ROOT / "tools"))
    import panel_compare as pc

    a = {"image_url": "https://x/wiki/thumb/a/ab/Gun.jpg/1280px-Gun.jpg", "page_url": "https://p/1", "section": "angles"}
    b = {"image_url": "https://x/wiki/a/ab/Gun.jpg", "page_url": "https://p/1", "section": "side"}
    assert pc.same_picture(a) == pc.same_picture(b)


def test_a_worker_that_stops_answering_costs_one_wait_not_one_per_picture(tmp_path, monkeypatch):
    import concurrent.futures as cf
    import time

    from wrf import imagesafe

    class Stuck:
        def submit(self, fn, *a):
            return cf.Future()  # never finishes

        def shutdown(self, **k):
            pass

    for n in range(6):
        Image.new("RGB", (40, 30), "red").save(tmp_path / f"{n}.png")
    monkeypatch.setattr(imagesafe, "_get_pool", lambda: Stuck())
    monkeypatch.setattr(imagesafe, "JOB_SECONDS", 0.2)
    t = time.monotonic()
    verdicts, used = imagesafe.vet([str(tmp_path / f"{n}.png") for n in range(6)], clean=False)
    assert time.monotonic() - t < 2.0 and used and len(verdicts) == 6
    assert verdicts[0].reason == "took too long" and all(v.ok for v in verdicts[1:])  # (the rest was checked here)


def test_pages_of_a_known_image_cdn_host_do_not_wait_for_ever_in_the_originals_step(tmp_path, monkeypatch):
    import asyncio

    import httpx

    from wrf import download, originals

    monkeypatch.setattr(download.DomainThrottle, "is_cdn", lambda self, host: True)
    html = '<html><head><meta property="og:image" content="https://cdn.example/big.jpg"></head></html>'
    transport = httpx.MockTransport(lambda r: httpx.Response(200, text=html, headers={"content-type": "text/html"}))
    thumbs = [Candidate(f"https://cdn.example/t{n}.jpg", f"https://storage.example/page{n}", "storage.example", 200, 150, "t") for n in range(8)]  # more pages than CDN_PARALLEL
    pages = thumbs

    async def go():
        return await asyncio.wait_for(originals._collect(pages, 0.01, transport), timeout=20)

    got = asyncio.run(go())
    assert len(got) == 8 and all(g == ["https://cdn.example/big.jpg"] for g in got)


def test_the_round_badge_of_the_bottom_corner_is_cut_off_the_last_piece(tmp_path):
    import cv2

    def make_poster(badge_y, badge_overlaps=False):
        im = Image.new("RGB", (800, 1500), (245, 245, 245))
        for y0, y1 in ((10, 100), (230, 650), (700, 1250)):  # a banner and two photographs
            im.paste(Image.new("RGB", (700, y1 - y0), (60, 50, 40)), (50, y0))
        arr = np.asarray(im).copy()
        cv2.circle(arr, (720, badge_y), 60, (30, 30, 160), -1)  # the round badge, bottom right
        return Image.fromarray(arr)

    # a badge under the photographs: its own piece, which is dropped
    f = tmp_path / "a.png"
    make_poster(1400).save(f)
    files = poster.cut_file(f)
    assert len(files) == 2 and all(Image.open(p).size[1] < 700 for p in files)
    # a badge beside the last photograph (same rows): the piece is cropped to the photograph, the badge is gone
    im = Image.new("RGB", (800, 1500), (245, 245, 245))
    im.paste(Image.new("RGB", (500, 550), (60, 50, 40)), (40, 700))
    arr = np.asarray(im).copy()
    cv2.circle(arr, (700, 1180), 60, (30, 30, 160), -1)
    g = tmp_path / "b.png"
    Image.fromarray(arr).save(g)
    out = poster.cut_file(g)
    assert len(out) == 1 and Image.open(out[0]).size[0] < 600  # (cut to the photograph: the badge's columns are gone)
    # a badge that touches the photograph stays (nothing is painted over)
    im = Image.new("RGB", (800, 1500), (245, 245, 245))
    im.paste(Image.new("RGB", (500, 550), (60, 50, 40)), (40, 700))
    arr = np.asarray(im).copy()
    cv2.circle(arr, (560, 1180), 60, (30, 30, 160), -1)
    h = tmp_path / "c.png"
    Image.fromarray(arr).save(h)
    kept = poster.cut_file(h)
    assert len(kept) == 1 and Image.open(kept[0]).size[0] >= 600
