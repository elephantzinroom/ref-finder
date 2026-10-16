import io

import httpx
from PIL import Image

from wrf import originals
from wrf.models import Candidate


def jpeg(size, color=(30, 120, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def thumb(name, page, domain="site.test", w=300, h=200):
    return Candidate(f"http://img.test/{name}_thumb.jpg", page, domain, w, h, "t")


def test_find_original_urls_reads_head_tags():
    html = """
    <html><head>
      <meta property="og:image" content="/media/full.jpg">
      <meta name="twitter:image" content="https://cdn.test/t.jpg">
      <meta property="og:image" content="/media/full.jpg">
      <meta property="og:image" content="data:image/png;base64,AAAA">
      <meta property="og:title" content="not an image">
      <link rel="image_src" href="http://other.test/i.png">
    </head><body><img src="/body.jpg"></body></html>
    """
    assert originals.find_original_urls(html, "https://page.test/a/b") == [
        "https://page.test/media/full.jpg",
        "https://cdn.test/t.jpg",
        "http://other.test/i.png",
    ]
    assert originals.find_original_urls("<<<not html", "https://x.test/") == []
    assert originals.find_original_urls("", "https://x.test/") == []


def test_upgrade_fetches_page_then_original(tmp_path):
    seen = []

    def handler(req):
        seen.append(str(req.url))
        if req.url.host == "page.test":
            html = '<meta property="og:image" content="http://img.test/full_big.jpg">'
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        return httpx.Response(200, content=jpeg((1600, 1000)), headers={"content-type": "image/jpeg"})

    recs = originals.upgrade(
        [thumb("a", "http://page.test/a")], tmp_path, delay=0, transport=httpx.MockTransport(handler)
    )
    assert len(recs) == 1
    r = recs[0]
    assert r.candidate.image_url == "http://img.test/full_big.jpg"
    assert r.candidate.page_url == "http://page.test/a" and r.candidate.domain == "site.test"
    assert r.candidate.source == "page"
    assert Image.open(r.path).size == (1600, 1000)
    assert seen == ["http://page.test/a", "http://img.test/full_big.jpg"]


def test_upgrade_limit_dedupes_pages_and_skips_missing_page(tmp_path):
    pages = []

    def handler(req):
        if req.url.host == "page.test":
            pages.append(req.url.path)
            return httpx.Response(
                200, text=f'<meta property="og:image" content="http://img.test{req.url.path}.jpg">',
                headers={"content-type": "text/html"},
            )
        return httpx.Response(200, content=jpeg((1300, 900)), headers={"content-type": "image/jpeg"})

    cands = [
        thumb("a", "http://page.test/1"),
        thumb("b", "http://page.test/1"),  # same page: fetched once
        thumb("c", None),  # no source page: nothing to follow
        thumb("d", "http://page.test/2"),
        thumb("e", "http://page.test/3"),  # beyond limit
    ]
    recs = originals.upgrade(cands, tmp_path, limit=2, delay=0, transport=httpx.MockTransport(handler))
    assert sorted(pages) == ["/1", "/2"]
    assert len(recs) == 2


def test_upgrade_survives_dead_pages_and_non_html(tmp_path):
    def handler(req):
        if req.url.path == "/gone":
            return httpx.Response(404)
        if req.url.path == "/pdf":
            return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
        raise httpx.ConnectError("down")

    cands = [thumb("a", "http://page.test/gone"), thumb("b", "http://page.test/pdf"),
             thumb("c", "http://page.test/dns")]
    assert originals.upgrade(cands, tmp_path, delay=0, transport=httpx.MockTransport(handler)) == []
    assert originals.upgrade([], tmp_path) == []


def test_upgrade_ignores_non_http_pages(tmp_path):
    called = []

    def handler(req):
        called.append(req)
        return httpx.Response(200)

    recs = originals.upgrade(
        [thumb("a", "file:///etc/passwd"), thumb("b", "ftp://x/y")], tmp_path,
        delay=0, transport=httpx.MockTransport(handler),
    )
    assert recs == [] and called == []


def test_platform_pages_are_never_fetched_for_originals(tmp_path):
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, text="<meta property='og:image' content='http://img.test/x.jpg'>",
                              headers={"content-type": "text/html"})

    recs = originals.upgrade(
        [thumb("a", "https://vk.com/wall-1_2"), thumb("b", "https://www.facebook.com/p/1"),
         thumb("c", "https://m.vk.ru/photo-1_2")],
        tmp_path, delay=0, transport=httpx.MockTransport(handler),
    )
    assert recs == [] and seen == []
