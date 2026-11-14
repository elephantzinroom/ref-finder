"""Tests of downloads and file checks: recovery of dead links, full-size versions, file safety, page expansion.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import html
import json
import httpx
from wrf import config, fullsize, origin, recover, regions
from wrf.models import Candidate
from wrf.providers import builtin
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from wrf import (ar_style, attachments, blocklist, checks, config, documents, filters, gather, games, gun_type, magazines, origin, patents, plan_view, precheck, pur,
                 relevance, rivals, search_name, sorter, subject_clip)
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import asyncio
import re
from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch4.py ------------------------------------------------------------


VK = "https://sun9-12.userapi.com/impg/abc/photo.jpg?size=640x480&sign=1"


def vk(i):
    return f"https://sun9-12.userapi.com/impg/abc{i}/photo.jpg?size=640x480&sign=1"


OTHER = "https://collector.example/ak74_big.jpg"


def page(entities):
    return "<html><body><script>" + html.escape(json.dumps({"entities": entities}), quote=True) + "</script></body></html>"


def entity(url, w, h, dups=(), tag=""):
    return {"origUrl": url, "origWidth": w, "origHeight": h, "snippet": {"url": "https://vk.com/wall-1_2", "title": "АК-74 фото"},
            "viewerData": {"dups": [{"url": f"//avatars.mds.yandex.net/i?id={tag}{i}", "w": dw, "h": dh, "origin": {"url": o}} for i, (dw, dh, o) in enumerate(dups)]}}


def cand_b4(url, w=640, h=480):
    return Candidate(url, "https://vk.com/wall-1_2", "vk.com", w, h, "builtin:yandex", title="АК-74 фото")


def test_a_vk_picture_gets_the_biggest_copy_from_another_site_that_the_results_page_lists():
    p = page({"a": entity(VK, 640, 480, [(1000, 750, OTHER), (2400, 1800, OTHER + "2"), (3000, 2000, "https://vk.com/photo_big.jpg")])})
    items, n = recover.use_bigger_copies([cand_b4(VK)], p, 10)
    c = items[0]
    assert n == 1 and c.image_url == "https://avatars.mds.yandex.net/i?id=1" and (c.width, c.height) == (2400, 1800)  # not the VK copy, not the 1000 px one
    assert c.original_url == VK and c.fallback_url == VK and c.page_url == "https://vk.com/wall-1_2"  # both are named; the VK picture is the fallback
    assert c.via == f"yandex other size ({OTHER}2)"


def test_nothing_is_swapped_for_a_small_gain_a_non_vk_picture_or_when_the_budget_is_used():
    small = page({"a": entity(VK, 640, 480, [(900, 700, OTHER)])})  # under the 1200 px floor
    assert recover.use_bigger_copies([cand_b4(VK)], small, 10) == ([cand_b4(VK)], 0)
    near = page({"a": entity(VK, 1600, 1200, [(1800, 1300, OTHER)])})  # not 1.5 times the pixels
    assert recover.use_bigger_copies([cand_b4(VK, 1600, 1200)], near, 10)[1] == 0
    big = page({"a": entity("https://example.com/a.jpg", 640, 480, [(2400, 1800, OTHER)])})
    assert recover.use_bigger_copies([cand_b4("https://example.com/a.jpg")], big, 10)[1] == 0  # only VK pictures
    vk_big = page({"a": entity(VK, 640, 480, [(2400, 1800, OTHER)])})
    assert recover.use_bigger_copies([cand_b4(VK)], vk_big, 0)[1] == 0
    two = page({"a": entity(VK, 640, 480, [(2400, 1800, OTHER)]), "b": entity(vk(2), 640, 480, [(2400, 1800, OTHER + "b")])})
    items, n = recover.use_bigger_copies([cand_b4(VK), cand_b4(vk(2))], two, 1)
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


def test_x_pictures_are_asked_for_in_full_size():
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC?format=jpg&name=small") == "https://pbs.twimg.com/media/ABC?format=jpg&name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC.jpg:large") == "https://pbs.twimg.com/media/ABC.jpg:orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC.jpg") == "https://pbs.twimg.com/media/ABC.jpg?name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/media/ABC?format=jpg&name=orig") == "https://pbs.twimg.com/media/ABC?format=jpg&name=orig"
    assert fullsize.upgrade_url("https://pbs.twimg.com/profile_images/1/me.jpg") == "https://pbs.twimg.com/profile_images/1/me.jpg"  # avatars are not media


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def test_a_baked_in_checkerboard_picture_is_dropped_by_the_basic_checks(tmp_path):
    yy, xx = np.indices((700, 1300))
    img = np.where(((yy // 12) + (xx // 12)) % 2 == 0, 255, 204).astype(np.uint8)
    img[250:450, 200:1100] = 40
    path = tmp_path / "cut_out.png"
    Image.fromarray(img).save(path)
    photo = tmp_path / "photo.jpg"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (700, 1300, 3), dtype=np.uint8)).save(photo)
    records = [ImageRecord(Candidate("u1", "p", "d", None, None, "t"), path=path), ImageRecord(Candidate("u2", "p", "d", None, None, "t"), path=photo)]
    kept, dropped = checks.basic(records, 800, keep_blurry=True)
    assert [d.reason for d in dropped] == ["checkerboard"] and kept == [records[1]]


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


def make_jpeg(path, exif=True, size=(200, 100)):
    im = Image.new("RGB", size, (120, 80, 40))
    if exif:
        e = Image.Exif()
        e[0x010F] = "SecretCamera"
        im.save(path, "JPEG", exif=e)
    else:
        im.save(path, "JPEG")


def test_the_file_type_is_read_from_the_first_bytes():
    assert imagesafe.sniff(bytes([0xFF, 0xD8, 0xFF, 0xE0])) == "jpeg" and imagesafe.sniff(b"\x89PNG\r\n\x1a\nxxxx") == "png"
    assert imagesafe.sniff(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp" and imagesafe.sniff(b"GIF89a") == "gif"
    for hostile in (b"<svg xmlns=", b"<!DOCTYPE html>", b"PK\x03\x04", b"MZ\x90\x00", b""):
        assert imagesafe.sniff(hostile) is None


def test_a_clean_copy_has_no_metadata_and_a_fake_picture_is_refused(tmp_path):
    good, fake, svg = tmp_path / "a.jpg", tmp_path / "b.jpg", tmp_path / "c.jpg"
    make_jpeg(good)
    fake.write_bytes(b"<html>not a picture</html>")
    svg.write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    assert b"SecretCamera" in good.read_bytes()
    verdicts, used = imagesafe.vet([str(good), str(fake), str(svg)], clean=True)
    assert [v.ok for v in verdicts] == [True, False, False] and verdicts[1].reason == "not a real picture (file type)" and used is False
    assert b"SecretCamera" not in good.read_bytes() and Image.open(good).size == (200, 100)
    only_check, _ = imagesafe.vet([str(good)], clean=False)
    assert only_check[0].ok and only_check[0].width == 200


def test_a_png_stays_a_lossless_png_and_other_formats_become_png_or_jpeg(tmp_path):
    png, webp = tmp_path / "a.png", tmp_path / "b.webp"
    Image.new("RGBA", (50, 50), (1, 2, 3, 100)).save(png)
    Image.new("RGB", (50, 50), (9, 9, 9)).save(webp, "WEBP")
    verdicts, _ = imagesafe.vet([str(png), str(webp)], True)
    assert Path(verdicts[0].path).suffix == ".png" and Image.open(verdicts[0].path).getpixel((0, 0)) == (1, 2, 3, 100)
    assert Path(verdicts[1].path).suffix == ".png" and not webp.exists()


def test_a_picture_with_too_many_pixels_is_refused_before_it_is_decoded(tmp_path, monkeypatch):
    big = tmp_path / "big.png"
    Image.new("L", (100, 100)).save(big)
    monkeypatch.setattr(imagesafe, "MAX_PIXELS", 5000)
    assert imagesafe.vet([str(big)], True)[0][0].reason == "too many pixels"
    monkeypatch.setattr(imagesafe, "MAX_PIXELS", 100_000_000)
    huge = tmp_path / "huge.png"
    Image.new("1", (20_000, 20_000)).save(huge)  # 400 Mpx, a few KB on disk: a decompression bomb
    assert imagesafe.vet([str(huge)], True)[0][0].ok is False


def test_the_pictures_really_are_checked_in_a_worker_process(tmp_path, monkeypatch):
    monkeypatch.delenv("WRF_IN_PROCESS", raising=False)
    good, fake = tmp_path / "a.jpg", tmp_path / "b.jpg"
    make_jpeg(good)
    fake.write_bytes(b"MZ\x90\x00" + b"x" * 100)
    try:
        verdicts, used = imagesafe.vet([str(good), str(fake)], True)
    finally:
        imagesafe._reset_pool()
    assert used is True and [v.ok for v in verdicts] == [True, False] and b"SecretCamera" not in good.read_bytes()


# ---- moved, unchanged, from the former tests/test_batch16.py ------------------------------------------------------------


def test_a_host_remembered_from_a_run_before_is_not_downloaded_from():
    cooldown.remember("cooled.example")
    assert "cooled.example" in download.DomainThrottle(1.0).dead
    assert "cooled.example" not in download.DomainThrottle(0).dead  # (delays switched off: developer test runs)


def test_a_download_answered_503_twice_gives_the_host_up(tmp_path, monkeypatch):
    calls = []

    async def fake_http(client, url, cache_dir, max_bytes, floor=None):
        calls.append(url)
        raise httpx.HTTPStatusError("slow", request=httpx.Request("GET", url), response=httpx.Response(503, headers={"retry-after": "1"}))

    async def no_sleep(self, seconds, why=""):
        return True

    monkeypatch.setattr(download, "_fetch_http", fake_http)
    monkeypatch.setattr(runctl.RunControl, "asleep", no_sleep, raising=False)
    throttle = download.DomainThrottle(1.0)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(download._get_polite(None, "https://slow.example/p.jpg", tmp_path, 1000, throttle))
    assert len(calls) == 2 and "slow.example" in throttle.dead and "slow.example" in cooldown.active()


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def test_page_expansion_takes_the_article_body_only():
    from wrf.expand_page import parse_page

    html = ('<html><title>Review</title><div class="sidebar"><img src="/ad-canik.jpg"></div><div class="ad-box"><img src="/ad2.jpg"></div>'
            '<article><img src="/body1.jpg"><img src="/body2.jpg"></article><footer><img src="/f.jpg"></footer></html>')
    urls, _, _ = parse_page(html, "https://x.example/p")
    assert [u.rsplit("/", 1)[1] for u in urls] == ["body1.jpg", "body2.jpg"]
    plain, _, _ = parse_page('<html><img src="/a.jpg"><img src="/b.jpg"></html>', "https://x.example/p")
    assert len(plain) == 2  # a page without an article is read as before


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def cand_h0211(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


def test_a_wikimedia_thumbnail_width_it_does_not_list_becomes_a_listed_thumbnail():  # (0.28) Wikimedia is asked for thumbnails only, never the original
    t = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1200px-Colt_1911.jpg"
    assert fullsize.upgrade_url(t) == "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1920px-Colt_1911.jpg"
    ok = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Colt_1911.jpg/1280px-Colt_1911.jpg"
    assert fullsize.upgrade_url(ok) == ok


def test_tracking_pixels_and_interface_pictures_are_not_page_pictures():
    html = '<img src="https://www.facebook.com/tr?id=1&ev=PageView"><img src="/img/dropdownArrow.png"><img src="/img/colt_1911.jpg">'
    images, _, _ = expand_page.parse_page(html, "https://x.example/p")
    assert images == ["https://x.example/img/colt_1911.jpg"]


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
    out, cut = poster.cut_records([rec, ImageRecord(cand_h0211("plain"), path=f)])
    assert cut == 1 and len(out) == 4 and out[0].candidate.source == "poster-view" and out[0].candidate.page_url == "https://candrsenal.com/arms-gallery/"
    assert out[0].candidate.image_url.endswith("#view1") and out[0].candidate.credit == "C&Rsenal" and out[-1].candidate.source == "t"


def test_a_strip_never_reaches_a_zero_size_resize(tmp_path):
    assert checks.laplacian_variance(np.zeros((1, 2000), dtype="uint8")) == 0.0 and checks.laplacian_variance(np.zeros((2000, 1), dtype="uint8")) == 0.0
    f = tmp_path / "s.png"
    Image.new("RGB", (2000, 1), "grey").save(f)
    kept, dropped = checks.basic([ImageRecord(cand_h0211("s"), path=f)], 800)
    assert not kept and dropped[0].reason == "broken"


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
