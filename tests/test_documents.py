import io

import httpx
import numpy as np
from PIL import Image

from wrf import config, documents, expand, pipeline, sorter
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord, Scores


def make_pdf(path, size=(1400, 1000), seed=1):
    """A one-page PDF holding one noisy picture and no text: reads as a photo AND as a drawing page."""
    rng = np.random.default_rng(seed)
    Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize(size, Image.NEAREST).save(path, "PDF")
    return path.read_bytes()


def test_pdf_links_are_found_and_resolved():
    html = ('<a href="/docs/manual.pdf">Manual</a> <a HREF=\'sheet.PDF?v=2\'>x</a> <a href="/a.html">no</a>'
            '<a href="https://cdn.example/cat.pdf#page=3">c</a>')
    got = expand.parse_pdfs(html, "https://s.example/gun/x")
    assert got == ["https://s.example/docs/manual.pdf", "https://s.example/gun/sheet.PDF?v=2", "https://cdn.example/cat.pdf"]
    assert documents.is_pdf_url(got[1].split("?")[0])


def test_download_keeps_real_pdfs_only_and_respects_the_cap(tmp_path):
    data = make_pdf(tmp_path / "src.pdf")

    def handler(request):
        p = request.url.path
        if p.endswith("good.pdf") or p.endswith("good2.pdf") or p.endswith("good3.pdf") or p.endswith("good4.pdf"):
            return httpx.Response(200, content=data, headers={"content-type": "application/pdf"})
        if p.endswith("fake.pdf"):
            return httpx.Response(200, content=b"<html>not a pdf</html>", headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    urls = ["https://s.example/gone.pdf", "https://s.example/fake.pdf"] + [f"https://s.example/good{n}.pdf" for n in ("", "2", "3", "4")]
    got = documents.download_pdfs(urls, tmp_path / "out", delay=0, transport=httpx.MockTransport(handler))
    assert [u.rsplit("/", 1)[1] for u, _ in got] == ["good.pdf", "good2.pdf", "good3.pdf"]  # MAX_PDFS = 3
    assert all(p.parent == tmp_path / "out" / "documents" and p.read_bytes()[:5] == b"%PDF-" for _, p in got)


def test_too_big_pdf_is_skipped(tmp_path):
    transport = httpx.MockTransport(lambda r: httpx.Response(
        200, content=b"%PDF-1.4", headers={"content-type": "application/pdf",
                                          "content-length": str(documents.MAX_BYTES + 1)}))
    assert documents.download_pdfs(["https://s.example/huge.pdf"], tmp_path, delay=0, transport=transport) == []


def test_photos_and_drawing_pages_come_out_of_a_pdf(tmp_path):
    make_pdf(tmp_path / "manual.pdf")
    photos = documents.embedded_photos(tmp_path / "manual.pdf", tmp_path / "w")
    pages = documents.drawing_pages(tmp_path / "manual.pdf", tmp_path / "w")
    assert len(photos) == 1 and max(Image.open(photos[0]).size) >= documents.MIN_PHOTO_SIDE
    assert len(pages) == 1 and max(Image.open(pages[0]).size) >= 1000
    pairs = documents.candidates_from([("https://s.example/manual.pdf", tmp_path / "manual.pdf")], tmp_path / "w2")
    assert sorted(c.source for c, _ in pairs) == ["pdf-diagram", "pdf-photo"]
    assert all(c.page_url == "https://s.example/manual.pdf" and c.domain == "s.example" for c, _ in pairs)


def test_a_broken_pdf_gives_nothing(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.4 garbage")
    assert documents.embedded_photos(tmp_path / "bad.pdf", tmp_path / "w") == []
    assert documents.drawing_pages(tmp_path / "bad.pdf", tmp_path / "w") == []


def test_diagram_records_get_their_own_section_without_a_gun_check():
    diag = ImageRecord(candidate=Candidate("u#p1", "https://s.example/m.pdf", "s.example", None, None, "pdf-diagram"),
                       scores=Scores(right_gun=0.0), width=1200, height=1700)
    photo = ImageRecord(candidate=Candidate("p", None, "s.example", None, None, "t"),
                        scores=Scores(right_gun=0.9, angle={"side": 0.9}))
    board = sorter.sort_records([diag, photo], SiteList())
    assert board["diagrams"] == [diag] and board["side"] == [photo] and diag.placement.section == "diagrams"


def test_pdf_on_an_expanded_page_end_to_end(tmp_path):
    first = tmp_path / "first.jpg"
    rng = np.random.default_rng(5)
    Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize((1500, 1000), Image.NEAREST).save(first, "JPEG")
    pdf_bytes = make_pdf(tmp_path / "m.pdf", seed=9)

    class P:
        name = "images"

        def search(self, query, site=None, limit=50):
            return [Candidate(first.resolve().as_uri(), "https://forum.example/t/1", "forum.example", None, None, "t")] \
                if query == "Stgw 57" else []

    def handler(request):
        if request.url.path.endswith(".pdf"):
            return httpx.Response(200, content=pdf_bytes, headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun, r.scores.angle = 0.9, {"side": 0.9}
        return recs

    report = pipeline.run("Stgw 57", P(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                          score_fn=score, page_fetch=lambda u: '<title>Stgw 57</title><a href="/docs/manual.pdf">Manual</a>',
                          download_kwargs={"transport": httpx.MockTransport(handler), "delay": 0})
    assert report.pdfs == 1 and report.diagram_pages == 1
    assert report.sections["diagrams"] == 1
    assert list((report.out_dir / "documents").glob("*.pdf")) and list((report.out_dir / "diagrams").glob("*.png"))
    assert report.funnel[-1].left == report.placed
