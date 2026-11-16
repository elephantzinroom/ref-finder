import io

import httpx
import numpy as np
from PIL import Image

from wrf import config, documents, expand, pipeline, sorter, runfiles
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord, Scores


def make_pdf(path, size=(1400, 1000), seed=1):
    """A one-page PDF holding one noisy picture and no text: reads as a photo AND as a drawing page."""
    rng = np.random.default_rng(seed)
    Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize(size, Image.NEAREST).save(path, "PDF")
    return path.read_bytes()


def make_manual(path):
    """A three-page PDF: a cover (a big noisy picture), a drawing page (thin black lines on white, no text) and a blank page."""
    rng = np.random.default_rng(3)
    cover = Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize((1400, 1000), Image.NEAREST)
    drawing = Image.new("RGB", (1400, 1000), "white")
    from PIL import ImageDraw

    d = ImageDraw.Draw(drawing)
    for k in range(12):
        d.line((100 + k * 90, 150, 300 + k * 80, 850), fill="black", width=9)
        d.rectangle((150 + k * 70, 300 + k * 20, 330 + k * 70, 380 + k * 20), outline="black", width=7)
    blank = Image.new("RGB", (1400, 1000), "white")
    cover.save(path, "PDF", save_all=True, append_images=[drawing, blank])
    return path.read_bytes()


def test_pdf_links_are_found_and_resolved():
    html = ('<a href="/docs/manual.pdf">Manual</a> <a HREF=\'sheet.PDF?v=2\'>x</a> <a href="/a.html">no</a>'
            '<a href="https://cdn.example/cat.pdf#page=3">c</a>')
    got = expand.parse_pdfs(html, "https://s.example/gun/x")
    assert got == ["https://s.example/docs/manual.pdf", "https://s.example/gun/sheet.PDF?v=2", "https://cdn.example/cat.pdf"]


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
    assert pages == []  # a one-page PDF that is all picture is a cover, not a drawing page (C1)
    make_manual(tmp_path / "book.pdf")
    stats = {}
    pages = documents.drawing_pages(tmp_path / "book.pdf", tmp_path / "w", stats=stats)
    assert len(pages) == 1 and pages[0].name.endswith("_page2.png") and max(Image.open(pages[0]).size) >= 1000
    assert stats["seen"] == 3 and stats["skipped"] == {"cover": 1, "blank page": 1}
    manuals = []
    pairs = documents.candidates_from([("https://s.example/book.pdf", tmp_path / "book.pdf")], tmp_path / "w2", {"https://s.example/book.pdf": "https://s.example/page"}, manuals)
    assert sum(c.source == "pdf-diagram" for c, _ in pairs) == 1 and any(c.source == "pdf-photo" for c, _ in pairs)
    assert all(c.page_url == "https://s.example/book.pdf" and c.domain == "s.example" for c, _ in pairs)
    assert [(m.pdf_url, m.page_url, m.pages_kept, m.pages_skipped) for m in manuals] == [("https://s.example/book.pdf", "https://s.example/page", 1, 2)]
    judged = documents.candidates_from([("https://s.example/book.pdf", tmp_path / "book.pdf")], tmp_path / "w3", page_judge=lambda paths: [0.2] * len(paths))
    assert "pdf-diagram" not in {c.source for c, _ in judged}  # CLIP says the page is not a drawing: dropped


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
    pdf_bytes = make_manual(tmp_path / "m.pdf")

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
                          score_fn=score, page_fetch=lambda u: '<title>Stgw 57</title><a href="/docs/stgw57-manual.pdf">Manual</a>',
                          download_kwargs={"transport": httpx.MockTransport(handler), "delay": 0})
    assert report.pdfs == 1 and report.diagram_pages == 1
    assert report.sections["diagrams"] == 1
    folder = report.out_dir / "Diagrams & manuals"
    assert [p.name for p in folder.glob("*.pdf")] == ["stgw57 manual.pdf"] and list(folder.glob("*.png"))  # the PDF next to its page images, named after the title
    assert not (report.out_dir / "documents").exists() and not (report.out_dir / "diagrams").exists()
    html = (runfiles.find(report.out_dir, "documents")).read_text(encoding="utf-8")
    assert "https://s.example" not in html and "/docs/stgw57-manual.pdf" in html and "Diagrams%20%26%20manuals/stgw57%20manual.pdf" in html and "1 drawing pages" in html
    assert report.manuals_html == runfiles.find(report.out_dir, "documents") and report.manuals[0].saved_name == "stgw57 manual.pdf"
    assert report.funnel[-1].left == report.placed


def test_a_manual_link_without_pdf_in_its_address_is_found_by_its_words(tmp_path):
    """(2026-11-16) The FDP-9 manual is at a file store address with no ending (cdn.example/54455fe8-...): the link's own words say what it is."""
    html = ('<a href="https://cdn.example/54455fe8-a0f5-421b"><span>Owner\'s Manual</span></a> <a href="/support/instructions">Instructions</a>'
            '<a href="/manuals.html">Manuals</a> <a href="/legal">Legal notice</a> <a href="/third">Parts list</a> <a href="/x.pdf">Catalog</a>')
    got = expand.parse_pdfs(html, "https://maker.example/fdp")
    # the .pdf address first; then at most two links by their words; never a web page, a legal notice or a third one
    assert got == ["https://maker.example/x.pdf", "https://cdn.example/54455fe8-a0f5-421b", "https://maker.example/support/instructions"]
    data = make_pdf(tmp_path / "src.pdf")

    def handler(request):
        if request.url.host == "cdn.example":
            return httpx.Response(200, content=data, headers={"content-type": "application/pdf"})
        return httpx.Response(200, text="<html>a page</html>", headers={"content-type": "text/html"})

    done = documents.download_pdfs(got[1:], tmp_path, delay=0, transport=httpx.MockTransport(handler))
    assert [u for u, _ in done] == ["https://cdn.example/54455fe8-a0f5-421b"] and done[0][1].name.endswith(".pdf")


def test_a_search_pages_address_does_not_make_a_document_name_the_gun(tmp_path):
    """(2026-11-16) The live Kolibri run: egun.de's EU export form (found on egun.de/search?query=Kolibri) "named" the gun through the search
    page's address, and its picture went on the board as a diagram."""
    make_manual(tmp_path / "manual.pdf")
    url = "https://shop.example/downloads/operating-manual.pdf"
    keys = {"kolibri", "pfannl kolibri"}
    from_search = documents.candidates_from([(url, tmp_path / "manual.pdf")], tmp_path / "w1", {url: "https://shop.example/search?query=Kolibri"}, gun_keys=keys)
    assert from_search == []
    # found on the gun's own page (its path names the gun): the document counts, as before
    from_item = documents.candidates_from([(url, tmp_path / "manual.pdf")], tmp_path / "w2", {url: "https://shop.example/pistols/pfannl-kolibri"}, gun_keys=keys)
    assert from_item
