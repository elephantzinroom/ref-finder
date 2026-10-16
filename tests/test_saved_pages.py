import asyncio

import httpx
import numpy as np
from PIL import Image

from wrf import config, download, pipeline, saved_pages
from wrf.config import SiteList
from wrf.origin import Origin

URL = "https://www.swisswaffen.com/?L=DE&W=SG57"


def page(n=120, pdfs=True, header=True):
    rows = "".join(f'<li><a href="/full/bilder/sturmgewehr-57-stgw-57/a{i:04d}.jpg">Vollformat (1 MB)</a></li>' for i in range(n))
    docs = '<a href="/dateien/sturmgewehr-57-stgw-57/manual.pdf">PDF</a>' if pdfs else ""
    head = f"<!-- saved from url=({len(URL):04d}){URL} -->\n" if header else ""
    return f'{head}<html><head><title>Waffen Details Sturmgewehr 57 (Stgw 57)</title></head><body><div id="pictures">{rows}</div>{docs}</body></html>'


def test_address_comes_from_chromes_comment_canonical_og_or_base():
    assert saved_pages.page_url(page()) == URL
    assert saved_pages.page_url('<link rel="canonical" href="https://x.example/a">') == "https://x.example/a"
    assert saved_pages.page_url('<meta property="og:url" content="https://x.example/b">') == "https://x.example/b"
    assert saved_pages.page_url('<base href="https://x.example/c/">') == "https://x.example/c/"
    assert saved_pages.page_url("<html>nothing</html>") == ""


def test_a_saved_gallery_is_read_in_full_not_cut_at_the_normal_page_limit(tmp_path):
    f = tmp_path / "g.html"
    f.write_text(page(442), encoding="utf-8")
    sp = saved_pages.read(f)
    assert sp.url == URL and sp.title.startswith("Waffen Details") and len(sp.images) == 442  # expand.PER_PAGE is 60
    assert sp.images[0] == "https://www.swisswaffen.com/full/bilder/sturmgewehr-57-stgw-57/a0000.jpg"
    assert sp.pdfs == ["https://www.swisswaffen.com/dateien/sturmgewehr-57-stgw-57/manual.pdf"]
    from wrf import expand

    assert expand.PER_PAGE == 60  # the limit is put back


def test_a_page_without_an_address_is_ignored(tmp_path):
    f = tmp_path / "x.html"
    f.write_text(page(5, header=False), encoding="utf-8")
    assert saved_pages.read(f) is None and saved_pages.read(tmp_path / "missing.html") is None


def test_folder_pages_are_used_only_for_the_gun_they_name(tmp_path):
    (tmp_path / "swisswaffen-sturmgewehr-57-stgw-57.html").write_text(page(10), encoding="utf-8")
    other = tmp_path / "ak.html"
    other.write_text(page(10).replace("Sturmgewehr 57 (Stgw 57)", "AK-74").replace(URL, "https://x.example/ak"), encoding="utf-8")
    assert [p.path.name for p in saved_pages.load("Stgw 57", folder=tmp_path)] == ["swisswaffen-sturmgewehr-57-stgw-57.html"]
    o = Origin("SIG 510", "both", labels={"de": "Sturmgewehr 57"})
    assert len(saved_pages.load("SIG 510", o, folder=tmp_path)) == 1  # the gun's other names count
    assert saved_pages.load("Glock 17", folder=tmp_path) == []
    forced = saved_pages.load("Glock 17", folder=tmp_path / "none", explicit=[other])
    assert [p.path for p in forced] == [other]  # --page always uses the file


def test_candidates_credit_the_pages_site_and_drop_repeats(tmp_path):
    f = tmp_path / "g.html"
    f.write_text(page(3), encoding="utf-8")
    cands = saved_pages.candidates([saved_pages.read(f), saved_pages.read(f)])
    assert len(cands) == 3 and all(c.domain == "swisswaffen.com" and c.source == "saved-page" and c.page_url == URL for c in cands)


def test_downloads_from_a_site_with_its_own_crawl_delay_wait_longer():
    t = download.DomainThrottle(1.0)
    assert t._delay_for("swisswaffen.com") == 2.0 and t._delay_for("www.swisswaffen.com") == 2.0
    assert t._delay_for("forum.guns.ru") == 30.0 and t._delay_for("example.com") == 1.0
    assert download.DomainThrottle(0)._delay_for("swisswaffen.com") == 0.0  # tests and fixtures stay fast


def noise_jpeg(seed):
    import io

    rng = np.random.default_rng(seed)
    buf = io.BytesIO()
    Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize((1500, 1000), Image.NEAREST).save(buf, "JPEG", quality=92)
    return buf.getvalue()


def test_a_run_uses_the_saved_gallery_and_its_pdf(tmp_path):
    saved = tmp_path / "saved"
    saved.mkdir()
    (saved / "stgw.html").write_text(page(6), encoding="utf-8")

    class Nothing:
        name = "images"

        def search(self, query, site=None, limit=50):
            return []

    pdf = tmp_path / "m.pdf"
    Image.fromarray(np.random.default_rng(9).integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize((1400, 1000)).save(pdf, "PDF")
    pdf_bytes = pdf.read_bytes()

    def handler(request):
        p = request.url.path
        if p.endswith(".pdf"):
            return httpx.Response(200, content=pdf_bytes, headers={"content-type": "application/pdf"})
        n = int(p[-8:-4]) if p.endswith(".jpg") else 0
        return httpx.Response(200, content=noise_jpeg(n), headers={"content-type": "image/jpeg"})

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun, r.scores.angle = 0.9, {"side": 0.9}
        return recs

    import wrf.config as cfg

    cfg_dir = cfg.SAVED_PAGES_DIR
    cfg.SAVED_PAGES_DIR = saved
    try:
        report = pipeline.run("Stgw 57", Nothing(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                              score_fn=score, page_fetch=lambda u: None, board_size=0,
                              download_kwargs={"transport": httpx.MockTransport(handler), "delay": 0})
    finally:
        cfg.SAVED_PAGES_DIR = cfg_dir
    assert report.saved_pages == 1 and report.found == 6 and report.downloaded == 6
    assert report.pdfs == 1 and report.diagram_pages == 1
    assert report.sections["side"] >= 6  # the six gallery pictures (the PDF photo may count as a duplicate of noise)
    assert report.funnel[-1].left == report.placed


def test_saved_pages_are_developer_only_and_not_part_of_the_build():
    root = config.PROJECT_ROOT
    assert "saved_pages/" in (root / ".gitignore").read_text(encoding="utf-8").split()
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert "saved_pages" not in pyproject  # not a package, not package data
    assert not (root / "src" / "wrf" / "saved_pages").exists()
