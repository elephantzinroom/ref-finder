"""PDFs linked from gun pages (NEXT_TASKS_2 section 18): manuals, data sheets, catalogues.

Page expansion finds `.pdf` links. Each PDF (at most MAX_PDFS per run, MAX_BYTES each, polite: robots.txt via the
page fetcher's rules is not needed for a single linked file, 1 s delay, timeout) is saved to
<output>/documents/. Two kinds of pictures come out of it:
  * photos embedded in the PDF (pypdf, BSD) become normal candidates (source "pdf-photo"): they go through
    every filter and are sorted into the usual sections;
  * pages that are mostly drawing (very little text) are rendered with pypdfium2 (Apache/BSD; never PyMuPDF,
    which is AGPL) and go to the "Diagrams & manuals" section (source "pdf-diagram").
"""

from __future__ import annotations

import hashlib
import io
import re
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from wrf import config, runctl
from wrf.models import Candidate

MAX_PDFS = 3  # per run
MAX_SAVED_PDFS = 8  # per run when the PDFs are linked from a page the user saved
MAX_BYTES = 50 * 1024 * 1024
MAX_PAGES = 40  # pages looked at per PDF
MAX_RENDERED = 10  # drawing pages rendered per PDF
MAX_PHOTOS = 12  # embedded photos taken per PDF
MIN_PHOTO_SIDE = 600  # smaller embedded pictures are icons, logos, thumbnails
TEXT_MAX_CHARS = 350  # a page with less text than this counts as a drawing page
RENDER_SCALE = 2.0  # 72 dpi x 2 = 144 dpi


def is_pdf_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")


def download_pdfs(urls: list[str], out_dir: Path, *, delay: float = config.DOMAIN_DELAY,
                  transport: httpx.BaseTransport | None = None, limit: int = MAX_PDFS) -> list[tuple[str, Path]]:
    """Download up to `limit` PDFs into out_dir/documents. Returns [(url, path)] of the ones that worked."""
    docs = out_dir / "documents"
    done: list[tuple[str, Path]] = []
    last: dict[str, float] = {}
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=httpx.Timeout(config.REQUEST_TIMEOUT),
                      follow_redirects=True, transport=transport) as client:
        for url in dict.fromkeys(urls):
            if len(done) >= limit or runctl.current().stop_requested():
                break
            host = urlparse(url).hostname or ""
            gap = last.get(host, 0.0) + delay - time.monotonic()
            if gap > 0 and delay:
                if not runctl.current().sleep(gap, f"site {host}"):
                    break
            last[host] = time.monotonic()
            try:
                with client.stream("GET", url) as r:
                    if r.status_code >= 400 or "pdf" not in r.headers.get("content-type", "pdf").lower():
                        continue
                    size = int(r.headers.get("content-length") or 0)
                    if size > MAX_BYTES:
                        continue
                    body = bytearray()
                    for chunk in r.iter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise ValueError("pdf too large")
            except (httpx.HTTPError, ValueError):
                continue
            if not bytes(body[:5]).startswith(b"%PDF"):
                continue
            docs.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[^\w.\-]+", "_", Path(unquote(urlparse(url).path)).name)[:80] or "document.pdf"
            path = docs / name
            if path.exists():
                path = docs / f"{hashlib.sha1(url.encode()).hexdigest()[:8]}_{name}"
            path.write_bytes(bytes(body))
            done.append((url, path))
    return done


def embedded_photos(pdf: Path, dest: Path, limit: int = MAX_PHOTOS) -> list[Path]:
    """Pictures inside the PDF at least MIN_PHOTO_SIDE px on the long side, saved as PNG/JPEG into dest."""
    from PIL import Image
    from pypdf import PdfReader

    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    try:
        reader = PdfReader(str(pdf))
        for n, page in enumerate(reader.pages[:MAX_PAGES]):
            for k, img in enumerate(page.images):
                if len(out) >= limit:
                    return out
                try:
                    pic = Image.open(io.BytesIO(img.data))
                    pic.load()
                except Exception:
                    continue
                if max(pic.size) < MIN_PHOTO_SIDE:
                    continue
                path = dest / f"{pdf.stem}_p{n + 1}_{k}.png"
                pic.convert("RGB").save(path)
                out.append(path)
    except Exception:  # a damaged PDF just gives nothing
        return out
    return out


def drawing_pages(pdf: Path, dest: Path, limit: int = MAX_RENDERED) -> list[Path]:
    """Render pages with little text (drawings, exploded views) to PNG."""
    import pypdfium2 as pdfium

    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    try:
        doc = pdfium.PdfDocument(str(pdf))
        for n in range(min(len(doc), MAX_PAGES)):
            if len(out) >= limit:
                break
            page = doc[n]
            text = page.get_textpage().get_text_range()
            if len(text.strip()) > TEXT_MAX_CHARS:
                continue
            if not any(True for _ in page.get_objects()):  # empty page
                continue
            bitmap = page.render(scale=RENDER_SCALE)
            path = dest / f"{pdf.stem}_page{n + 1}.png"
            bitmap.to_pil().convert("RGB").save(path)
            out.append(path)
        doc.close()
    except Exception:
        return out
    return out


def candidates_from(pdfs: list[tuple[str, Path]], work_dir: Path) -> list[tuple[Candidate, Path]]:
    """(candidate, file) pairs for photos and drawing pages; the files are already on disk."""
    out: list[tuple[Candidate, Path]] = []
    for url, pdf in pdfs:
        host = urlparse(url).hostname or ""
        for source, paths in (("pdf-photo", embedded_photos(pdf, work_dir)), ("pdf-diagram", drawing_pages(pdf, work_dir))):
            for path in paths:
                cand = Candidate(f"{url}#{path.name}", url, host, None, None, source, title=pdf.stem.replace("_", " "))
                out.append((cand, path))
    return out
