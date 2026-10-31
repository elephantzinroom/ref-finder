"""C3: every picture on the .pur board carries the page it was found on as its source (PureRef: Open source / Ctrl+Shift+O)."""

import struct
from pathlib import Path

from PIL import Image

from wrf import pur
from wrf.models import Candidate, ImageRecord, Placement


def record(tmp_path, n, page, image="https://img.example/a.jpg", domain="site.example"):
    path = tmp_path / f"{n}.png"
    Image.new("RGB", (40, 30), (n * 20, 10, 10)).save(path)
    rec = ImageRecord(Candidate(image, page, domain, None, None, "t"), path=path, width=40, height=30)
    rec.placement = Placement("side", n)
    return rec


def read_image_items(data: bytes, n_images: int) -> list[tuple[str, str | None]]:
    """A reader for the image items, following FyorDev/PureRef-format (purformat/read.py): marker, source, name."""
    pos = pur.HEADER_SIZE
    # the PNG blobs come first; the items start after the last one (find the end of the n-th PNG)
    for _ in range(n_images):
        pos = data.index(b"\xff\xd9", pos) + 2 if data[pos:pos + 3] == b"\xff\xd8\xff" else data.index(b"IEND\xaeB`\x82", pos) + 8  # (a JPEG blob since 0.21.2, or a PNG one)
    out = []
    for _ in range(n_images):
        end = struct.unpack(">Q", data[pos:pos + 8])[0]
        (tlen,) = struct.unpack(">I", data[pos + 8:pos + 12])
        assert data[pos + 12:pos + 12 + tlen].decode("utf-16-be") == "GraphicsImageItem"
        p = pos + 12 + tlen
        brute = struct.unpack(">I", data[p:p + 4])[0] == 0
        if brute:
            p += 4
        (n,) = struct.unpack(">i", data[p:p + 4])
        source = None
        if n != -1:
            source = data[p + 4:p + 4 + n].decode("utf-16-be")
            p += 4 + n
        else:
            p += 4
        name = None
        if not brute:
            (m,) = struct.unpack(">i", data[p:p + 4])
            if m != -1:
                name = data[p + 4:p + 4 + m].decode("utf-16-be")
                p += 4 + m
            else:
                p += 4
        assert data[p:p + 8] == struct.pack(">d", 1.0)  # the "unknown permanent 1.0" the reader skips: the layout is still in step
        out.append((source, name))
        pos = end
    return out


def test_each_picture_stores_its_page_address_and_site_name(tmp_path):
    recs = [record(tmp_path, 1, "https://forum.example/thread/1", domain="forum.example"), record(tmp_path, 2, None, image="https://img.example/b.jpg", domain="img.example")]
    images, labels, size = pur.layout({"side": recs})
    data = pur._build(images, labels, size)
    items = read_image_items(data, 2)
    assert items[0] == ("https://forum.example/thread/1", "forum.example")  # the PAGE the picture was found on
    assert items[1] == ("https://img.example/b.jpg", "img.example")  # no page: the image address
    assert b"BruteForceLoaded".decode() not in data.decode("latin-1").replace("\x00", "")


def test_a_picture_without_a_web_address_keeps_the_old_layout(tmp_path):
    rec = record(tmp_path, 1, "file:///C:/x/page.html", image="file:///C:/cache/a.jpg")
    images, labels, size = pur.layout({"side": [rec]})
    assert images[0].source == ""
    assert read_image_items(pur._build(images, labels, size), 1) == [("BruteForceLoaded", None)]


def test_source_of_prefers_the_page_and_never_a_local_path():
    c = lambda page, orig, img: ImageRecord(Candidate(img, page, "d", None, None, "t", original_url=orig))  # noqa: E731
    assert pur.source_of(c("https://p.example/x", "https://o.example/y.jpg", "https://i.example/z.jpg")) == "https://p.example/x"
    assert pur.source_of(c(None, "https://o.example/y.jpg", "file:///cache/z.jpg")) == "https://o.example/y.jpg"
    assert pur.source_of(c("ftp://x", "", "file:///cache/z.jpg")) == ""


def test_a_whole_board_still_writes_and_every_picture_has_a_source(tmp_path):
    recs = [record(tmp_path, n, f"https://s{n}.example/page") for n in range(1, 6)]
    out = tmp_path / "b.pur"
    assert pur.write_board({"side": recs}, out) == 5
    items = read_image_items(out.read_bytes(), 5)
    assert [s for s, _ in items] == [f"https://s{n}.example/page" for n in range(1, 6)]


def test_a_manual_page_gets_a_note_with_the_document_title_and_address(tmp_path):
    page = record(tmp_path, 1, "https://s.example/docs/book.pdf", image="https://s.example/docs/book.pdf#p2.png")
    page.candidate.title = "AK-74 parts catalogue"
    page.candidate.source = "pdf-diagram"
    side = record(tmp_path, 2, "https://s.example/p")
    images, labels, size = pur.layout({"side": [side], "diagrams": [page]})
    notes = [lb for lb in labels if lb.scale == pur.NOTE_SCALE]
    assert [n.text for n in notes] == ["AK-74 parts catalogue"]  # R5: the readable name only; the address is in manuals.html
    assert len(labels) == 2 + 1  # two section headings + the one note; ordinary pictures get none
    diagram_image = images[1]
    assert notes[0].y > diagram_image.y  # right under the picture
    assert size[1] > 0
    data = pur._build(images, labels, size)
    assert "AK-74 parts catalogue".encode("utf-16-be") in data
