"""PureRef .pur board writer: one labelled band of images per section.

The binary layout (header, PNG blobs, GraphicsImageItem/GraphicsTextItem records, id
reference table, MD5 checksum) follows the reverse-engineered PureRef 1.10 format from
FyorDev/PureRef-format (MIT License, Copyright (c) 2023 Fyor, https://github.com/FyorDev/PureRef-format).
This is a reduced re-implementation: one transform per image, text labels, no reader.
PureRef 2.x compatibility is unverified; the sorted folders are the fallback (DECISIONS).
"""

from __future__ import annotations

import hashlib
import io
import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from wrf.models import ImageRecord
from wrf.sorter import SECTIONS

SECTION_LABELS = {
    "side": "Side profiles",
    "orthos": "Front, rear, top",
    "angles": "Other angles",
    "disassembled": "Disassembled (field strip, parts laid out)",
    "magazines": "Magazines (box and drum)",
    "closeups": "Close-ups",
    "wear": "Wear and finish",
    "diagrams": "Diagrams and manuals",
    "patents": "Patents (drawings)",
    "accessories": "Accessories (pouches, holsters, bayonets, slings, cases ...)",
    "top": "Top views",
    "ends": "Ends (lens, bore, emitter)",
    "mounts": "Mounts and interfaces",
    "markings": "Markings",
    "mounted": "Mounted on a gun",
    "attachments": "Attachments (optics, suppressors, lights, grips ...)",
}

PUR_MAX_SIDE = None  # px; None = embed every picture at its full original resolution (set a number to downscale to that long side)
ROW_HEIGHT = 500.0  # canvas units per image row
ROW_WIDTH = 7000.0  # rows wrap beyond this width
GAP = 40.0  # between images
LABEL_SCALE = 8.0  # text item scale
LABEL_BAND = 260.0  # vertical space reserved for a section label
SECTION_GAP = 300.0
NOTE_SCALE = 4.0  # the note under a manual page: document title + where it came from
NOTE_BAND = 90.0  # vertical space for that note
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
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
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

    if section == "attachments":
        return tag  # Optics / Suppressors & muzzle devices / Lights & lasers / Grips, bipods & stocks
    return orientation.TEXT.get(tag, tag) if section == "side" else condition.label(tag)


def source_of(rec: ImageRecord) -> str:
    """The address stored as the picture's source: the PAGE it was found on, else the image address (never a local cache path)."""
    cand = rec.candidate
    for url in (cand.page_url, cand.original_url, cand.image_url):
        if url and url.lower().startswith(("http://", "https://")):
            return url
    return ""


NOTE_CHARS_PER_PX = 1 / 9.0  # about how many note characters fit per pixel of picture width at NOTE_SCALE (PureRef text wraps at the picture's width)


def wrap_note(text: str, width_px: float, lines: int = 2) -> str:
    """The note on at most `lines` lines of about the picture's width, cut with an ellipsis when it is longer."""
    import textwrap

    wrapped = textwrap.wrap(" ".join(text.split()), width=max(14, int(width_px * NOTE_CHARS_PER_PX)))
    if len(wrapped) > lines:
        wrapped = wrapped[:lines]
        wrapped[-1] = wrapped[-1][: max(1, len(wrapped[-1]) - 1)].rstrip() + "…"
    return "\n".join(wrapped)


def note_text(rec: ImageRecord, width_px: float = 0.0) -> str:
    """The note under a manual page (R5): the readable document name only ("HK MP5 Operator's Manual"), at most 2 lines wrapped to the picture's width;
    the full PDF address is in manuals.html (and is the picture's source link). Patent sheets keep their own longer note (patents.py)."""
    cand = rec.candidate
    if cand.source == "pdf-diagram":
        title = " ".join((cand.title or cand.domain or "").split())
        return wrap_note(title, width_px) if width_px else title[:70]
    title = " ".join((cand.title or cand.domain or "").split())[:70]
    return f"{title} - {cand.page_url or cand.image_url}".strip(" -")[:200]


def wants_note(section: str, rec: ImageRecord, noted: set[str]) -> bool:
    """A manual page always has its note; of a patent only the first sheet (the others of the same patent follow it without one)."""
    if section != "patents":
        return True
    key = rec.candidate.page_url or rec.candidate.image_url
    if key in noted:
        return False
    noted.add(key)
    return True


def layout(board: dict[str, list[ImageRecord]]) -> tuple[list[_Image], list[_Label], tuple[float, float]]:
    """Stack the non-empty sections top to bottom; wrap images into rows inside each band.

    Coordinates start at (0, 0) top-left; returns items plus the (width, height) used.
    """
    images: list[_Image] = []
    labels: list[_Label] = []
    pngs = encode_all(board)
    y = 0.0
    max_w = 0.0
    for name in SECTIONS:
        recs = board.get(name, [])
        if not recs:
            continue
        labels.append(_Label(f"{SECTION_LABELS[name]} ({len(recs)})", 0.0, y))
        y += LABEL_BAND
        x = 0.0
        sub = ""
        note = NOTE_BAND if name in ("diagrams", "patents") else 0.0
        noted: set[str] = set()  # patents: only the first sheet of a patent carries the note (R15)
        for rec in recs:
            tag = rec.placement.label if rec.placement else ""
            if tag and tag != sub:  # a new sub-label (wear condition): its own small heading and a fresh row
                if x > 0:
                    x = 0.0
                    y += ROW_HEIGHT + GAP
                n = sum(1 for r in recs if r.placement and r.placement.label == tag)
                labels.append(_Label(f"{heading(name, tag)} ({n})", 0.0, y))
                y += LABEL_BAND / 2
                sub = tag
            png, pw, ph = pngs[id(rec)]
            w = ROW_HEIGHT * pw / ph
            if x > 0 and x + w > ROW_WIDTH:  # wrap
                x = 0.0
                y += ROW_HEIGHT + GAP + note
            if note and wants_note(name, rec, noted):  # a manual page: its document title as a text note right under it
                labels.append(_Label(note_text(rec, w), x, y + ROW_HEIGHT + 8, NOTE_SCALE))
            images.append(_Image(png, x + w / 2, y + ROW_HEIGHT / 2, w, ROW_HEIGHT, pw, ph, source_of(rec), rec.candidate.domain or ""))
            x += w + GAP
            max_w = max(max_w, x - GAP)
        y += ROW_HEIGHT + SECTION_GAP + note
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


def write_board(board: dict[str, list[ImageRecord]], path: Path, direction: str = "vertical") -> int:
    """Write the board to `path`. Returns the number of images embedded. `direction`: "vertical" (sections top to bottom) or "horizontal" (sections as
    columns, left to right: pur_columns.py)."""
    if direction == "horizontal":
        from wrf import pur_columns

        images, labels, size = pur_columns.layout(board)
    else:
        images, labels, size = layout(board)
    if not images:
        raise ValueError("no images to put on the board")
    data = _build(images, labels, size)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(images)
