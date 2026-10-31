"""The torture files (0.21.1, item 33): bad pictures, bad PDFs and bad pages that the run must survive. `make(folder)` writes them; tests/test_torture.py runs them through the pipeline.

Not stored in git (the big ones are made on the fly): `python tests/torture_files.py [folder]` writes them to tests/data/torture/ to look at.
"""

from __future__ import annotations

import io
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

GOOD = "good_photo.jpg"


def _noise(size=(1400, 1000), seed=5) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (20, 28, 3), dtype=np.uint8)).resize(size, Image.NEAREST)


def _png_header_only(width: int, height: int) -> bytes:
    """A PNG that only CLAIMS to be width x height (IHDR + IEND, no pixels): what a decompression bomb looks like to the file check."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IEND", b"")


def make(folder: Path) -> dict[str, Path]:
    """{name: path} of every torture picture (all named like pictures: .jpg / .png / .gif / .webp)."""
    folder.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    def put(name: str, data: bytes) -> None:
        (folder / name).write_bytes(data)
        out[name] = folder / name

    def save(name: str, im: Image.Image, **kw) -> None:
        buf = io.BytesIO()
        im.save(buf, **kw)
        put(name, buf.getvalue())

    save(GOOD, _noise(), format="JPEG", quality=92)
    save("one_by_one.png", Image.new("RGB", (1, 1), "red"), format="PNG")
    save("strip_2000x1.png", Image.new("RGB", (2000, 1), "grey"), format="PNG")
    save("strip_1x2000.jpg", Image.new("RGB", (1, 2000), "grey"), format="JPEG")
    put("empty_0_bytes.jpg", b"")
    good = (folder / GOOD).read_bytes()
    put("truncated.jpg", good[: len(good) // 3])
    save("cmyk.jpg", _noise(seed=6).convert("CMYK"), format="JPEG")
    save("sixteen_bit.png", Image.fromarray(np.random.default_rng(7).integers(0, 65535, (900, 1300)).astype(np.uint16)), format="PNG")
    frames = [_noise(size=(1300, 900), seed=s) for s in (1, 2, 3)]
    save("animated.gif", frames[0], format="GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
    save("animated.webp", frames[0], format="WEBP", save_all=True, append_images=frames[1:], duration=80, loop=0)
    put("svg_named.jpg", b'<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="1000"><rect width="1400" height="1000" fill="red"/></svg>')
    put("heic_named.jpg", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 600)
    put("avif_named.jpg", b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1miaf" + b"\x00" * 600)
    put("html_named.jpg", b"<!doctype html><html><body><h1>403 Forbidden</h1></body></html>")
    put("bomb_20000x20000.png", _png_header_only(20000, 20000))
    save("\U0001F52B_Пистолет_photo.jpg", _noise(seed=8), format="JPEG", quality=90)
    return out


def make_pdfs(folder: Path) -> dict[str, Path]:
    """A password-protected PDF, a broken PDF and a 300-page PDF."""
    from pypdf import PdfWriter

    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    w = PdfWriter()
    for _ in range(2):
        w.add_blank_page(width=300, height=400)
    w.encrypt("secret")
    with open(folder / "protected.pdf", "wb") as fh:
        w.write(fh)
    (folder / "broken.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n" + b"\x00garbage" * 40)
    big = PdfWriter()
    for _ in range(300):
        big.add_blank_page(width=300, height=400)
    with open(folder / "pages_300.pdf", "wb") as fh:
        big.write(fh)
    for name in ("protected.pdf", "broken.pdf", "pages_300.pdf"):
        out[name] = folder / name
    return out


ODD_PAGES = {
    "broken_html": b"<html><head><title>Colt 1911<body><img src=a.jpg><div class='x' <p>unclosed <a href=\"b.jpg\"><img src=\"c.jpg\" alt=\"x",
    "latin1_bytes": "<html><head><title>Pistolet Mod\xe8le 1911 \xe9\xe0</title></head><body><img src='x.jpg'></body></html>".encode("latin-1"),
    "utf16_page": "<html><title>Colt 1911 قلم</title><img src='x.jpg'></html>".encode("utf-16"),
    "binary_noise": bytes(range(256)) * 20,
}


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data" / "torture"
    made = {**make(target), **make_pdfs(target)}
    print(len(made), "files in", target)
