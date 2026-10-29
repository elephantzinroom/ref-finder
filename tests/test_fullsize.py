import httpx
import pytest

from wrf import download, expand, fullsize, funnel
from wrf.models import Candidate

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0])  # the first bytes of a real JPEG: the file type is checked by content (R27)


def cand(url, **kw):
    return Candidate(url, "https://www.swisswaffen.com/?L=DE&W=SG57", "swisswaffen.com", 1024, 635, "t", **kw)


def test_swisswaffen_thumbnails_get_the_full_path_and_serbian_i_prefix_is_dropped():
    assert fullsize.upgrade_url("https://www.swisswaffen.com/bilder/sturmgewehr-57/a.jpg") == \
        "https://www.swisswaffen.com/full/bilder/sturmgewehr-57/a.jpg"
    assert fullsize.upgrade_url("https://swisswaffen.com/bilder/x/a.jpg").endswith("/full/bilder/x/a.jpg")
    assert fullsize.upgrade_url("https://www.swisswaffen.com/full/bilder/x/a.jpg").count("full") == 1  # already big
    assert fullsize.upgrade_url("https://www.mod.gov.rs/galerija/2024/i_foto1.jpg") == \
        "https://www.mod.gov.rs/galerija/2024/foto1.jpg"
    assert fullsize.upgrade_url("https://example.com/bilder/a.jpg") == "https://example.com/bilder/a.jpg"


def test_upgrade_keeps_the_original_as_fallback_forgets_size_and_drops_repeats():
    a = cand("https://www.swisswaffen.com/bilder/x/a.jpg")
    b = cand("https://www.swisswaffen.com/full/bilder/x/a.jpg")  # same picture, already big
    c = cand("https://shop.example/a.jpg")
    got = fullsize.upgrade([a, b, c])
    assert [g.image_url for g in got] == ["https://www.swisswaffen.com/full/bilder/x/a.jpg", "https://shop.example/a.jpg"]
    assert got[0].fallback_url == a.image_url and got[0].width is None and got[1].fallback_url == ""
    assert fullsize.is_original(got[0]) and not fullsize.is_original(got[1])
    assert fullsize.is_original(Candidate("u", None, "d", None, None, "expand"))


def test_download_falls_back_to_the_small_url_when_the_big_one_fails(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if "/full/" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=JPEG + b"small-jpeg", headers={"content-type": "image/jpeg"})

    big = fullsize.upgrade([cand("https://www.swisswaffen.com/bilder/x/a.jpg")])[0]
    res = download.fetch_all([big], tmp_path, delay=0, transport=httpx.MockTransport(handler))
    assert res[0].ok and seen == ["/full/bilder/x/a.jpg", "/bilder/x/a.jpg"]
    assert res[0].candidate.image_url.endswith("/bilder/x/a.jpg") and not res[0].candidate.fallback_url


@pytest.mark.parametrize("text", ["Full size (1-2 MB)", "Original", "Vollbild", "Originalgrösse", "Grösseres Bild", "Plein écran",
                                  "полный размер", "оригинал", "plná velikost", "originál", "查看大图", "Zoom", "Download"])
def test_full_size_link_texts_in_many_languages(text):
    assert fullsize.FULL_TEXT.match(text)


def test_not_full_size_texts():
    for text in ("Next", "Download the manual of the whole range", "Home", ""):
        assert not fullsize.FULL_TEXT.match(text)


def test_page_links_with_full_size_text_become_candidates_even_without_a_file_extension():
    html = ('<img src="/t/1.jpg"><a href="/viewer?id=7">Full size (1-2 MB)</a>'
            '<a href="/viewer?id=8">Impressum</a><a href="/p/9.jpg">x</a>')
    images, _, _ = expand.parse_page(html, "https://s.example/page")
    assert "https://s.example/viewer?id=7" in images and "https://s.example/viewer?id=8" not in images


def test_originals_line():
    class R:
        placed = 20
        board_originals = 5

    assert funnel.originals_line(R()) == "Full-size originals: 5 of 20 (25%)."

    class Empty:
        placed = 0

    assert funnel.originals_line(Empty()) == ""
