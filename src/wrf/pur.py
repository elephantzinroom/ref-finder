"""PureRef .pur board writer: one labelled band of images per section.

The binary layout (header, PNG blobs, GraphicsImageItem/GraphicsTextItem records, id
reference table, MD5 checksum) follows the reverse-engineered PureRef 1.10 format from
FyorDev/PureRef-format (MIT License, Copyright (c) 2023 Fyor, https://github.com/FyorDev/PureRef-format).
This is a reduced re-implementation: one transform per image, text labels, no reader.
PureRef 2.1.3 opens these boards (the user, 2026-11-15); the sorted folders are the fallback (DECISIONS).
"""

from __future__ import annotations

import hashlib
import io
import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from wrf.models import ImageRecord
from wrf.pur_notes import NOTE_BAND, NOTE_SCALE, centred_x, note_text, picture_name, wants_note, wrap_note  # noqa: F401  (the note code: pur_notes.py)
from wrf.sorter import SECTIONS

SECTION_LABELS = {
    "side": "Side profiles",
    "orthos": "Front, rear, top",
    "angles": "Other angles",
    "disassembled": "Disassembled",
    "magazines": "Magazines",
    "closeups": "Close-ups",
    "wear": "Wear and finish",
    "diagrams": "Diagrams and manuals",
    "patents": "Patents",
    "accessories": "Accessories",
    "top": "Top views",
    "ends": "Ends",
    "mounts": "Mounts and interfaces",
    "markings": "Markings",
    "mounted": "Mounted on a gun",
    "attachments": "Attachments",
}

PUR_JPEG = True  # 0.21.2: pictures without transparency are stored as JPEG blobs (about 5x smaller; the user opened a test board in PureRef: it shows them correctly). Pictures with transparency stay PNG
JPEG_QUALITY = 93
PUR_MAX_SIDE = 4000  # px: a picture longer than this is stored at this long side (0.21.2: the Colt 1911 board was 944 MB with every picture at full size); None = full size
ROW_HEIGHT = 500.0  # canvas units per image row
ROW_WIDTH = 7000.0  # rows wrap beyond this width
GAP = 40.0  # between images
LABEL_SCALE = 8.0  # text item scale
LABEL_BAND = 260.0  # vertical space reserved for a section label
SECTION_GAP = 300.0
HEADER_SIZE = 224


@dataclass
class _Image:
    png: bytes
    x: float  # canvas position of the image centre
    y: float
    width: float  # displayed size in canvas units
    height: float
    px_w: int  # embedded pixel size
    px_h: int
    source: str = ""  # web address PureRef opens with "Open source" (Ctrl+Shift+O): the page the picture was found on
    name: str = ""  # shown by PureRef as the picture's name (the site it came from)


@dataclass
class _Label:
    text: str
    x: float
    y: float
    scale: float = 0.0  # 0 = LABEL_SCALE (section headings); notes under manual pages are smaller


def to_png(path: Path, max_side: int | None = PUR_MAX_SIDE) -> tuple[bytes, int, int]:
    """Re-encode any image as PNG (the only embedded format), at full resolution unless `max_side` caps the long side."""
    with Image.open(path) as im:
        im.load()
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        if max_side and max(im.size) > max_side:
            scale = max_side / max(im.size)
            im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
        buf = io.BytesIO()
        if PUR_JPEG and "A" not in im.getbands():
            im.save(buf, "JPEG", quality=JPEG_QUALITY, subsampling=0)
        else:
            im.save(buf, "PNG", compress_level=3)
        return buf.getvalue(), im.width, im.height


def encode_all(board: dict[str, list[ImageRecord]]) -> dict[int, tuple[bytes, int, int]]:
    """{id(record): (png, width, height)} for every picture of the board, encoded 4 at a time (the encoder lets other threads run; same bytes as one by one)."""
    from concurrent.futures import ThreadPoolExecutor

    recs = [r for name in SECTIONS for r in board.get(name, [])]
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip((id(r) for r in recs), pool.map(lambda r: to_png(Path(r.path)), recs)))


def heading(section: str, tag: str) -> str:
    """Sub-heading inside a section: the wear condition, or the side-view group (Left side / Right side / Other)."""
    from wrf import condition, orientation

    if tag.startswith("side:"):
        return orientation.TEXT.get(tag[5:], tag[5:])  # the side rows (R6): Right side / Left side / No side
    if section == "attachments":
        return tag  # Optics / Suppressors & muzzle devices / Lights & lasers / Grips, bipods & stocks
    return condition.label(tag)


def source_of(rec: ImageRecord) -> str:
    """The address stored as the picture's source: the PAGE it was found on, else the image address (never a local cache path)."""
    cand = rec.candidate
    for url in (cand.page_url, cand.original_url, cand.image_url):
        if url and url.lower().startswith(("http://", "https://")):
            return url
    return ""


def layout(board: dict[str, list[ImageRecord]], per_row: int = 8) -> tuple[list[_Image], list[_Label], tuple[float, float]]:
    """Stack the non-empty sections top to bottom; every section wraps into rows of `per_row` pictures (pur_blocks.py).

    Coordinates start at (0, 0) top-left; returns items plus the (width, height) used.
    """
    from wrf import pur_blocks

    images: list[_Image] = []
    labels: list[_Label] = []
    pngs = encode_all(board)
    y, max_w = 0.0, 0.0
    for name in SECTIONS:
        recs = board.get(name, [])
        if not recs:
            continue
        im, lb, w, h = pur_blocks.section_block(name, recs, pngs, per_row, 0.0, y)
        images += im
        labels += lb
        max_w = max(max_w, w)
        y += h + SECTION_GAP
    return images, labels, (max_w, max(0.0, y - SECTION_GAP))


def _build(images: list[_Image], labels: list[_Label], size: tuple[float, float]) -> bytes:
    out = bytearray(HEADER_SIZE)
    total = len(images) + len(labels)

    def add(fmt: str, *args) -> None:
        out.extend(struct.pack(fmt, *args))

    def add_string(text: str) -> None:
        raw = text.encode("utf-16-be")
        add(">I", len(raw))
        out.extend(raw)

    def add_matrix(m: list[float]) -> None:
        add(">6d", m[0], m[1], 0.0, m[2], m[3], 0.0)

    # Centre the board on the origin so PureRef opens looking at it.
    ox, oy = -size[0] / 2, -size[1] / 2
    half_w, half_h = size[0] / 2 + 1000, size[1] / 2 + 1000
    canvas = (min(-10000.0, -half_w), min(-10000.0, -half_h), max(10000.0, half_w), max(10000.0, half_h))
    zoom = min(1.0, 1800.0 / size[0]) if size[0] > 0 else 1.0

    # ---- header
    out[0:4] = struct.pack(">I", 8)
    out[4:12] = "1.10".encode("utf-16-be")
    out[12:14] = struct.pack(">H", total)
    out[14:16] = struct.pack(">H", len(images))
    out[24:28] = struct.pack(">I", 12)
    out[40:44] = struct.pack(">I", 64)
    out[108:112] = struct.pack(">I", total)
    out[112:144] = struct.pack(">4d", *canvas)
    out[144:152] = struct.pack(">d", zoom)
    out[176:184] = struct.pack(">d", zoom)
    out[208:216] = struct.pack(">d", 1.0)
    out[216:224] = struct.pack(">ii", 0, 0)

    # ---- PNG blobs
    spans: list[tuple[int, int]] = []
    for img in images:
        start = len(out)
        out.extend(img.png)
        spans.append((start, len(out)))
        img.png = b""  # (0.21.2: the blob is in the file buffer now: not kept twice, the peak memory of a big board is about halved)

    # ---- items: images get ids 0..n-1, labels follow
    def image_item(item_id: int, im: _Image) -> None:
        at = len(out)
        add(">Q", 0)
        add(">I", 34)
        out.extend("GraphicsImageItem".encode("utf-16-be"))
        if im.source:  # a real source: the address PureRef opens, then the picture's name (format: FyorDev/PureRef-format, MIT)
            add_string(im.source)
            add_string(im.name or "image")
        else:  # "BruteForceLoaded": no source (PureRef then says "Source not found" on Open source)
            add(">I", 0)
            add_string("BruteForceLoaded")
        add(">d", 1.0)
        scale = im.width / im.px_w
        add_matrix([scale, 0.0, 0.0, scale])
        add(">2d", ox + im.x, oy + im.y)
        add(">d", 1.0)
        add(">I", item_id)
        add(">d", 1.0)  # z layer
        add_matrix([1.0, 0.0, 0.0, 1.0])  # matrix before crop
        hw, hh = im.px_w / 2, im.px_h / 2
        add(">3d", -hw, -hh, 1.0)  # crop origin + crop scale
        pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh), (-hw, -hh)]
        add(">I", len(pts))
        for i, (px, py) in enumerate(pts):
            add(">I", 0 if i == 0 else 1)
            add(">2d", px, py)
        add(">d", 0.0)
        add(">I", 1)
        add(">b", 0)
        add(">q", -1)
        add(">I", 0)  # no text children
        out[at : at + 8] = struct.pack(">Q", len(out))

    def text_item(item_id: int, lb: _Label) -> None:
        at = len(out)
        add(">Q", 0)
        add(">I", 32)
        out.extend("GraphicsTextItem".encode("utf-16-be"))
        add_string(lb.text)
        add_matrix([lb.scale or LABEL_SCALE, 0.0, 0.0, lb.scale or LABEL_SCALE])
        add(">2d", ox + lb.x, oy + lb.y)
        add(">d", 1.0)
        add(">I", item_id)
        add(">d", 1.0)
        add(">b", 1)
        add(">H", 65535)  # foreground opacity
        add(">3H", 65535, 65535, 65535)  # white
        add(">H", 0)
        add(">b", 1)
        add(">H", 5000)  # background opacity
        add(">3H", 0, 0, 0)
        add(">H", 0)
        add(">I", 0)  # no children
        out[at : at + 8] = struct.pack(">Q", len(out))

    for i, im in enumerate(images):
        image_item(i, im)
    for j, lb in enumerate(labels):
        text_item(len(images) + j, lb)

    add_string("")  # folder location (unused)
    out[16:24] = struct.pack(">Q", len(out))  # where the reference table begins

    # ---- reference table: id -> PNG byte range
    for i, (start, end) in enumerate(spans):
        add(">IQQ", i, start, end)

    out[44:108] = hashlib.md5(bytes(out[108:])).hexdigest().encode("utf-16-be")
    return bytes(out)


def write_board(board: dict[str, list[ImageRecord]], path: Path, direction: str = "vertical", per_row: int = 8) -> int:
    """Write the board to `path`. Returns the number of images embedded. `direction`: "vertical" (sections top to bottom) or "horizontal" (sections as
    columns, left to right: pur_columns.py)."""
    if direction == "horizontal":
        from wrf import pur_columns

        images, labels, size = pur_columns.layout(board, per_row)
    else:
        images, labels, size = layout(board, per_row)
    if not images:
        raise ValueError("no images to put on the board")
    from wrf import notices

    labels = [_Label(notices.BOARD_TIP, 0.0, -LABEL_BAND, NOTE_SCALE * 1.6)] + labels  # one line at the top of the board (0.20.6)
    data = _build(images, labels, size)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(images)
