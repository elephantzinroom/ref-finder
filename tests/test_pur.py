"""Check the .pur bytes with a small independent parser written from pur.hexpat's layout."""

import hashlib
import io
import struct

import pytest
from PIL import Image

from wrf import launch, pur
from wrf.models import Candidate, ImageRecord

@pytest.fixture(autouse=True)
def _launching_is_tested_here(monkeypatch):
    monkeypatch.delenv("WRF_NO_OPEN", raising=False)  # (conftest switches opening off; these tests mock what would open)



def rec(tmp_path, name, size, color=(200, 30, 30)):
    p = tmp_path / name
    Image.new("RGB", size, color).save(p, "JPEG")
    return ImageRecord(candidate=Candidate(name, None, "d", None, None, "t"), path=p)


def board(tmp_path):
    return {
        "side": [rec(tmp_path, "a.jpg", (3000, 2000)), rec(tmp_path, "b.jpg", (1600, 1000))],
        "orthos": [],
        "angles": [rec(tmp_path, "c.jpg", (900, 1200))],
        "closeups": [],
        "wear": [rec(tmp_path, "d.jpg", (1200, 1200))],
    }


def parse(data: bytes):
    """Return dict with header fields, image spans, and items [(type, id, text)]."""
    assert struct.unpack(">I", data[0:4])[0] == 8
    version = data[4:12].decode("utf-16-be")
    total, n_images = struct.unpack(">HH", data[12:16])
    refs_at = struct.unpack(">Q", data[16:24])[0]
    checksum = data[44:108].decode("utf-16-be")
    canvas = struct.unpack(">4d", data[112:144])
    # images: PNG blobs back to back, then items
    pos, spans = 224, []
    for _ in range(n_images):
        if data[pos : pos + 3] == b"\xff\xd8\xff":  # a JPEG blob (0.21.2: pictures without transparency): ends at the first FF D9 (a data byte FF is always followed by 00)
            end = data.index(b"\xff\xd9", pos) + 2
        else:
            assert data[pos : pos + 8] == b"\x89PNG\r\n\x1a\n"
            end = data.index(b"IEND\xaeB`\x82", pos) + 8
        spans.append((pos, end))
        pos = end
    items = []
    for _ in range(total):
        end_addr = struct.unpack(">Q", data[pos : pos + 8])[0]
        n = struct.unpack(">I", data[pos + 8 : pos + 12])[0]
        kind = data[pos + 12 : pos + 12 + n].decode("utf-16-be")
        body = pos + 12 + n
        if kind == "GraphicsTextItem":
            tl = struct.unpack(">I", data[body : body + 4])[0]
            text = data[body + 4 : body + 4 + tl].decode("utf-16-be")
            after = body + 4 + tl + 48 + 16 + 8  # matrix, x/y, mysterious 1.0
            item_id = struct.unpack(">I", data[after : after + 4])[0]
            items.append((kind, item_id, text))
        else:
            assert kind == "GraphicsImageItem"
            assert struct.unpack(">I", data[body : body + 4])[0] == 0  # brute-force marker
            sl = struct.unpack(">I", data[body + 4 : body + 8])[0]
            assert data[body + 8 : body + 8 + sl].decode("utf-16-be") == "BruteForceLoaded"
            after = body + 8 + sl + 8 + 48 + 16 + 8
            item_id = struct.unpack(">I", data[after : after + 4])[0]
            items.append((kind, item_id, None))
        pos = end_addr
    # after items: folder-location string, which is where refs begin
    assert pos + 4 == refs_at  # empty string = just its 4-byte length
    refs = []
    for i in range(n_images):
        refs.append(struct.unpack(">IQQ", data[refs_at + i * 20 : refs_at + (i + 1) * 20]))
    return {
        "version": version, "total": total, "n_images": n_images, "checksum": checksum,
        "canvas": canvas, "spans": spans, "items": items, "refs": refs, "refs_at": refs_at,
    }


def test_written_board_parses_and_checksums(tmp_path):
    out = tmp_path / "b.pur"
    assert pur.write_board(board(tmp_path), out) == 4
    data = out.read_bytes()
    info = parse(data)
    assert info["version"] == "1.10"
    assert info["n_images"] == 4 and info["total"] == 4 + 3 + 1  # 4 images + 3 section labels + the one-line tip at the top
    assert info["checksum"] == hashlib.md5(data[108:]).hexdigest()
    assert [r[0] for r in info["refs"]] == [0, 1, 2, 3]
    assert [(r[1], r[2]) for r in info["refs"]] == info["spans"]
    assert len(data) == info["refs_at"] + 20 * 4
    assert [i[1] for i in info["items"]] == list(range(8))


def test_labels_follow_section_order_and_skip_empty(tmp_path):
    out = tmp_path / "b.pur"
    pur.write_board(board(tmp_path), out)
    labels = [i[2] for i in parse(out.read_bytes())["items"] if i[0] == "GraphicsTextItem"]
    assert labels[0].startswith("Tip: select any picture") and labels[1:] == ["Side profiles (2)", "Other angles (1)", "Wear and finish (1)"]
    # wear label and the other-angles label come after the side band, in SPEC order


def test_embedded_pngs_decode_at_full_original_resolution(tmp_path):
    out = tmp_path / "b.pur"
    pur.write_board(board(tmp_path), out)
    data = out.read_bytes()
    sizes = [Image.open(io.BytesIO(data[s:e])).size for s, e in parse(data)["spans"]]
    assert sizes == [(3000, 2000), (1600, 1000), (900, 1200), (1200, 1200)]  # no downscaling


def test_a_cap_can_still_be_asked_for(tmp_path):
    Image.new("RGB", (3000, 2000), (10, 20, 30)).save(tmp_path / "big.jpg")
    _, w, h = pur.to_png(tmp_path / "big.jpg", max_side=1000)
    assert (w, h) == (1000, 667)
    _, w, h = pur.to_png(tmp_path / "big.jpg")
    assert (w, h) == (3000, 2000)


def test_layout_stacks_sections_and_wraps_rows(tmp_path):
    many = {
        "side": [rec(tmp_path, f"w{i}.jpg", (1500, 1000)) for i in range(12)],
        "wear": [rec(tmp_path, "x.jpg", (1000, 1000))],
    }
    images, labels, size = pur.layout(many)
    side_rows = sorted({round(im.y) for im in images[:12]})
    assert len(side_rows) == 2  # 12 images of 750 units wrap onto two rows of the 7000 limit
    assert all(im.x - im.width / 2 >= -0.01 for im in images)
    assert max(im.x + im.width / 2 for im in images) <= pur.ROW_WIDTH + 1
    assert labels[0].y == 0 and labels[1].y > max(im.y for im in images[:12])
    assert size[0] > 0 and size[1] > 0


def test_empty_board_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        pur.write_board({"side": []}, tmp_path / "x.pur")


def test_launch_missing_file_is_false(tmp_path):
    assert launch.open_board(tmp_path / "nope.pur") is False
