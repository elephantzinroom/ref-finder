import httpx

from pathlib import Path

from wrf import archive_index, download
from wrf.models import Candidate
from wrf.origin import Origin

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0])  # the first bytes of a real JPEG: the file type is checked by content (R27)

ROWS = [
    ["20240101000000", "pictures/assault-rifle-57/a111111111aa.jpg"],
    ["20240101000001", "full/pictures/assault-rifle-57/a111111111aa.jpg"],
    ["20240101000002", "pictures/assault-rifle-57/a222222222bb.jpg"],
    ["20240101000003", "full/pictures/assault-rifle-57/sturmgewehr-57-stgw-57-cut-away-model/a333333333cc.jpg"],
    ["20240101000004", "pictures/assault-rifle-57/sturmgewehr-57-stgw-57-cut-away-model/a333333333cc.jpg"],
    ["20240101000005", "pictures/pistol-210/p0000000000aa.jpg"],
    ["20240101000006", "files/assault-rifle-57/stgw-57-reglement.pdf"],
    ["20240101000007", "bilder/diopter-karabiner-31/k111111111aa.jpg"],
]
REAL = archive_index.INDEX  # the shipped index (the autouse fixture points INDEX elsewhere in other tests)
SITES = {"swisswaffen.com": {"rows": ROWS}}


def test_the_gun_name_in_a_subfolder_picks_the_whole_gallery_folder_full_size_first():
    cands, pdfs = archive_index.gallery("Stgw 57", None, sites=SITES)
    urls = sorted(c.image_url for c in cands)
    assert urls == [
        "https://www.swisswaffen.com/full/pictures/assault-rifle-57/a111111111aa.jpg",
        "https://www.swisswaffen.com/full/pictures/assault-rifle-57/a222222222bb.jpg",
        "https://www.swisswaffen.com/full/pictures/assault-rifle-57/sturmgewehr-57-stgw-57-cut-away-model/a333333333cc.jpg",
    ]  # the other gun's folder is not taken; each picture once
    big = next(c for c in cands if c.image_url.endswith("a111111111aa.jpg"))
    assert big.fallback_url == "https://web.archive.org/web/20240101000001id_/https://www.swisswaffen.com/full/pictures/assault-rifle-57/a111111111aa.jpg"
    only_small = next(c for c in cands if c.image_url.endswith("a222222222bb.jpg"))
    assert only_small.fallback_url.endswith("id_/https://www.swisswaffen.com/pictures/assault-rifle-57/a222222222bb.jpg")  # no full capture: the archived normal one
    assert all(c.source == "archive-index" and c.domain == "swisswaffen.com" for c in cands)
    assert pdfs == ["https://www.swisswaffen.com/files/assault-rifle-57/stgw-57-reglement.pdf"]


def test_other_names_of_the_gun_work_and_short_or_unknown_names_do_not():
    o = Origin("SIG 510", "both", labels={"de": "Sturmgewehr 57"})
    assert len(archive_index.gallery("SIG 510", o, sites=SITES)[0]) == 3
    assert archive_index.gallery("Glock 17", None, sites=SITES) == ([], [])
    assert archive_index.gallery("M1", None, sites=SITES) == ([], [])  # too short to match anything safely
    assert archive_index.gallery("Karabiner 31", None, sites=SITES)[0][0].image_url.endswith("bilder/diopter-karabiner-31/k111111111aa.jpg")


def test_the_shipped_index_gives_a_big_stgw_57_gallery(monkeypatch):
    monkeypatch.setattr(archive_index, "INDEX", REAL)
    archive_index.load.cache_clear()
    cands, pdfs = archive_index.gallery("Stgw 57", Origin("Stgw 57", "both"))
    assert len(cands) > 150 and len({c.image_url for c in cands}) == len(cands)
    assert all(c.image_url.startswith("https://www.swisswaffen.com/full/") for c in cands)
    assert pdfs and all(p.endswith(".pdf") for p in pdfs)


def test_a_live_file_that_is_gone_falls_back_to_the_archive_copy_and_says_so(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "web.archive.org":
            return httpx.Response(200, content=JPEG + b"archived-bytes", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)

    c = Candidate("https://www.swisswaffen.com/full/pictures/x/a.jpg", None, "swisswaffen.com", None, None, "archive-index",
                  fallback_url="https://web.archive.org/web/2024id_/https://www.swisswaffen.com/full/pictures/x/a.jpg")
    res = download.fetch_all([c], tmp_path, delay=0, transport=httpx.MockTransport(handler))
    assert res[0].ok and seen == ["www.swisswaffen.com", "web.archive.org"]
    assert res[0].candidate.via == "archive" and res[0].candidate.original_url == "https://www.swisswaffen.com/full/pictures/x/a.jpg"
