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
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from wrf import blocklist, config, runctl, runfiles
from wrf.models import Candidate

MAX_PDFS = 3  # per run
MAX_SAVED_PDFS = 8  # per run when the PDFs are linked from a page the user saved
MAX_BYTES = 50 * 1024 * 1024
from wrf.archive_docs import RIGHTS, TITLES  # noqa: E402  (the rights and names of Internet Archive documents)
VIA: dict[str, str] = {}  # document address -> how it was fetched ("archive.org" / "wayback")
FAILED: dict[str, int] = {}  # (0.26.1) PDF address -> HTTP status of this run's failed downloads (0 = no answer): the Wayback Machine is asked only about 404 / 410
MAX_PAGES = 40  # pages looked at per PDF
MAX_RENDERED = 10  # drawing pages rendered per PDF
MAX_PHOTOS = 12  # embedded photos taken per PDF
MIN_PHOTO_SIDE = 600  # smaller embedded pictures are icons, logos, thumbnails
TEXT_MAX_CHARS = 350  # a page with less text than this counts as a drawing page
RENDER_SCALE = 2.0  # 72 dpi x 2 = 144 dpi
MIN_INK = 0.01  # less than 1 % of the page inked: blank
COVER_INK = 0.30  # a first page that is this inked (a big picture with a title) is a cover


@dataclass
class Manual:
    """One source PDF of a run (manuals.html, the board's notes, the saved file)."""

    title: str
    pdf_url: str
    page_url: str = ""  # the page the PDF was found on ("" when unknown)
    path: Path | None = None  # the downloaded file (work folder)
    saved_name: str = ""  # its name in "Diagrams & manuals" once saved
    pages_kept: int = 0  # drawing / exploded-view / parts-table pages that went on the board
    pages_skipped: int = 0  # covers, text pages, blank pages
    relevant: bool = True  # False: the document's text names neither the gun nor firearms (a whitepaper, a catalogue of something else): nothing is taken from it


def title_of(pdf: Path, url: str = "") -> str:
    """The document's title: its own metadata title when it has a real one, else the file name without extension / underscores."""
    try:
        from pypdf import PdfReader

        meta = (PdfReader(str(pdf)).metadata or {}).get("/Title") or ""
        meta = " ".join(str(meta).split())
        if len(meta) >= 4 and not meta.lower().endswith((".doc", ".docx", ".indd", ".pdf")) and not meta.lower().startswith(("microsoft word", "untitled")):
            return meta[:120]
    except Exception:
        pass
    stem = Path(unquote(urlparse(url).path)).stem if url else pdf.stem
    return " ".join(re.sub(r"[_\\-]+", " ", stem or pdf.stem).split())[:120] or "document"


FIREARM_WORD = re.compile(r"(?i)(?<![^\W_])(?:rifles?|pistols?|revolvers?|carbines?|shotguns?|firearms?|handguns?|machine\s?guns?|submachine|weapons?|grenades?|launchers?|ammunition|cartridges?|"
                          r"armou?rers?|small\s+arms|muskets?|ordnance|munition\w*|gewehr\w*|pistole\w*|waffe\w*|granatwerfer\w*|fusil\w*|"
                          r"гранатомёт\w*|гранатомет\w*|оружи\w*|винтовк\w*|пистолет\w*|револьвер\w*|автомат\w*|карабин\w*|патрон\w*|затвор\w*|ствол\w*)(?![^\W_])")


def has_firearm_word(*texts: str) -> bool:
    """(0.28.6) A document is about firearms only when its title or text has a firearm / launcher word: a short model code (M203, M4, G3) alone is not enough (a concrete plant, a TV set)."""
    return any(FIREARM_WORD.search(t or "") for t in texts)


def text_fingerprint(text: str) -> str:
    """The same manual from two sources (two archive.org items): the same words. A fingerprint of the first 2500 letters and digits."""
    import hashlib

    flat = re.sub(r"[\W_]+", "", (text or "").casefold())[:2500]
    return hashlib.sha1(flat.encode("utf-8")).hexdigest() if len(flat) >= 400 else ""


def _safe_url(url: str) -> str:
    """(0.28.6) An address written into a page: anything from the first < > or quote on is cut (a search result carried a script snippet in its query string)."""
    return re.sub(r"[<>\"'].*$", "", url or "")


def file_name_for(title: str, taken: set[str]) -> str:
    """'<title>.pdf' safe for Windows, unique among `taken`."""
    base = re.sub(r"[^\w .()\-]+", "_", title, flags=re.UNICODE).strip(" ._")[:90] or "document"
    name, n = f"{base}.pdf", 2
    while name.lower() in taken:
        name, n = f"{base} ({n}).pdf", n + 1
    taken.add(name.lower())
    return name


_HASHY = re.compile(r"^(?:[0-9a-f]{5,}[\s_\-]*){1,}$", re.I)


def readable_title(title: str, item: str) -> str:
    """(0.26) A saved PDF is named "<item> - <type>.pdf", never by hash codes ("f8fed2 17d13..."): a title that is only hex groups, or that does not hold a word of the item, becomes
    "<item> - manual"."""
    words = [w for w in re.findall(r"[^\W_]+", title) if w]
    hashy = not words or all(_HASHY.match(w) or (len(w) >= 8 and any(c.isdigit() for c in w) and not re.search(r"[aeiou]{1}[^aeiou]{0,3}[aeiou]", w, re.I)) for w in words)
    if item and (hashy or not any(w.casefold() in title.casefold() for w in re.findall(r"[^\W_]{3,}", item))):
        return f"{item} - {'manual' if hashy else title}"
    return title


def page_ink(image) -> float:
    """Share of the page that is not (near) white: a blank page is ~0, a full drawing page 5-30 %, a photo cover 60 %+."""
    import numpy as np

    gray = np.asarray(image.convert("L").resize((200, 280)))
    return float((gray < 235).mean())


def skip_page(index: int, chars: int, ink: float) -> str:
    """Why a page is NOT a drawing / diagram / parts-table page ("" = keep it as a candidate): blank, a text page, or a cover (a first page that is
    mostly picture). CLIP then judges the candidates."""
    if ink < MIN_INK:
        return "blank page"
    if chars > TEXT_MAX_CHARS:
        return "text page"
    if index == 0 and ink >= COVER_INK:
        return "cover"
    return ""


FIREARM_WORDS = ("rifle", "rifles", "pistol", "pistols", "firearm", "firearms", "handgun", "carbine", "revolver", "shotgun", "ammunition", "cartridge", "barrel", "trigger",
                 "magazine", "bolt", "receiver", "sight", "safety", "muzzle", "stock", "gewehr", "pistole", "waffe", "fusil", "pistolet", "arme", "fucile", "pistola",
                 "винтовка", "пистолет", "автомат", "оружие", "карабин", "ствол", "затвор", "puška", "pistole", "zbraň", "karabin", "broń")
FIREARM_HITS_MIN = 6  # without the gun's name in the text: this many firearm words in the first pages (a crypto whitepaper has none)
TEXT_PAGES = 12


def pdf_text(pdf: Path, pages: int = TEXT_PAGES) -> str:
    """The text of the first pages (empty when the file cannot be read)."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(pdf))
        text = " ".join(doc[n].get_textpage().get_text_range() for n in range(min(len(doc), pages)))
        doc.close()
        return text
    except Exception:
        return ""


MANUAL_WORDS = re.compile(r"(?i)(?<![^\W_])(?:manuals?|instructions?|instruction\s+book|owner'?s?|operator'?s?|operating|handbook|user\s+guide|bedienungsanleitung|anleitung|manuale|istruzioni|manuel|"
                          r"notice|руководство|наставление|инструкция|návod|navod|instrukcja|parts?\s+(?:list|diagram|breakdown)|exploded|schematic|technical\s+(?:manual|data))(?![^\W_])")
PRICE_WORDS = re.compile(r"(?i)(?<![^\W_])(?:price\s*-?\s*lists?|pricelist|catalogs?|catalogues?|preisliste|listino|catalogo|catálogo|прайс|каталог|ceník|cenník|cennik)(?![^\W_])")


def looks_like_manual(title: str, url: str, text: str) -> bool:
    """0.24.1 (note Y.3): a price list or a catalogue is not a manual (the one \"manual\" of a Benelli M3 board was a Stoeger price list). A document is skipped only when its title, address
    or first pages say price list / catalogue AND nothing says manual, instructions or a parts / exploded drawing; a document that says neither stays as before."""
    head = f"{title} {unquote(urlparse(url).path)}"
    if MANUAL_WORDS.search(head) or MANUAL_WORDS.search(text[:3000]):
        return True
    return not (PRICE_WORDS.search(head) or PRICE_WORDS.search(text[:1500]))


def text_names_gun(text: str, keys: set[str], strict: bool = False) -> bool:
    """R5: the document is about this gun or about firearms: its text names the gun (whole words, any of its names) or holds enough firearm words."""
    from wrf import rivals

    if keys and rivals.names_ours(text, keys):
        return True
    if strict:
        return False  # (0.26) an attachment or an unlisted name: the document must name the item, firearm words alone are not enough
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return sum(1 for w in words if w in FIREARM_WORDS) >= FIREARM_HITS_MIN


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
                        FAILED[url] = r.status_code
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
                FAILED.setdefault(url, 0)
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


def drawing_pages(pdf: Path, dest: Path, limit: int = MAX_RENDERED, stats: dict | None = None) -> list[Path]:
    """Render pages that are mostly drawing (little text, enough ink, not a cover) to PNG. `stats` gets {"seen", "skipped": {reason: n}}."""
    import pypdfium2 as pdfium

    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    stats = stats if stats is not None else {}
    stats.update(seen=0, skipped={})
    try:
        doc = pdfium.PdfDocument(str(pdf))
        for n in range(min(len(doc), MAX_PAGES)):
            if len(out) >= limit:
                break
            page = doc[n]
            stats["seen"] += 1
            text = page.get_textpage().get_text_range()
            if not any(True for _ in page.get_objects()):  # empty page
                stats["skipped"]["blank page"] = stats["skipped"].get("blank page", 0) + 1
                continue
            image = page.render(scale=RENDER_SCALE).to_pil().convert("RGB")
            why = skip_page(n, len(text.strip()), page_ink(image))
            if why:
                stats["skipped"][why] = stats["skipped"].get(why, 0) + 1
                continue
            path = dest / f"{pdf.stem}_page{n + 1}.png"
            image.save(path)
            out.append(path)
        doc.close()
    except Exception:
        return out
    return out


def candidates_from(pdfs: list[tuple[str, Path]], work_dir: Path, sources: dict[str, str] | None = None, manuals: list[Manual] | None = None,
                    page_judge=None, gun_keys: set[str] | None = None, strict: bool = False) -> list[tuple[Candidate, Path]]:
    """(candidate, file) pairs for photos and drawing pages; the files are already on disk.

    `sources` maps a PDF address to the page it was found on; `manuals` (when given) gets one Manual per PDF with its page counts; `page_judge(paths)` may
    return one 0-1 "this is a drawing / diagram page" probability per path (CLIP): pages below config.DRAWING_PAGE_MIN (a first page: 0.3 more) are dropped.
    R5: a document whose text does not name the gun (`gun_keys`) or firearms is left out completely (no pages, not saved); of a manual ONE page goes on the board,
    the one that looks most like a drawing (a text-only page never does)."""
    out: list[tuple[Candidate, Path]] = []
    seen_text: set[str] = set()  # (0.28.6) a manual is read once, however many sources have it
    for url, pdf in pdfs:
        host = urlparse(url).hostname or ""
        title = TITLES.get(url) or title_of(pdf, url)  # (an Internet Archive document is named "<gun> - <type>")
        doc_text = pdf_text(pdf)
        finger = text_fingerprint(doc_text)
        if blocklist.banned_hit(title):
            continue  # (0.28.6) a banned word in the document's title
        scanned_no_word = len(doc_text) < 200 and gun_keys is not None and not has_firearm_word(title, unquote(urlparse(url).path), (sources or {}).get(url, "")) and not (any(any(len(w) >= 4 and w.isalpha() for w in k.split()) for k in gun_keys) and text_names_gun(f"{title} {unquote(urlparse(url).path)}", gun_keys, strict))  # (a scan has no text to read: a bare model code in its title ("M203 SM TELEFUNKEN") is not enough; a firearm word or a name with a real word in it (Compact, Garand, Glock) is)
        no_firearm = (len(doc_text) >= 200 and not has_firearm_word(title, doc_text)) or scanned_no_word
        if (finger and finger in seen_text) or no_firearm:  # a duplicate, or a document whose text has no firearm word (the concrete-plant manual)
            if manuals is not None:
                manuals.append(Manual(title, url, (sources or {}).get(url, ""), None, "", 0, 0, relevant=False))
            continue
        if finger:
            seen_text.add(finger)
        if not looks_like_manual(title, url, doc_text) or (gun_keys is not None and not text_names_gun(f"{doc_text} {title} {unquote(urlparse(url).path)} {(sources or {}).get(url, '')}", gun_keys, strict)):  # (a scanned manual has no text: its name and address decide)
            if manuals is not None:
                manuals.append(Manual(title, url, (sources or {}).get(url, ""), None, "", 0, 0, relevant=False))
            continue
        stats: dict = {}
        pages = drawing_pages(pdf, work_dir, stats=stats)
        skipped = dict(stats.get("skipped", {}))
        if page_judge is not None and pages:
            kept, best = [], {}
            for path, p in zip(pages, page_judge(pages)):
                if p >= config.DRAWING_PAGE_MIN + (0.3 if path.stem.endswith("_page1") else 0.0):
                    kept.append(path)
                    best[path] = p
                else:
                    skipped["not a drawing (CLIP)"] = skipped.get("not a drawing (CLIP)", 0) + 1
            pages = [max(kept, key=best.get)] if kept else []  # ONE page per manual: the most drawing-like
            skipped["further drawing pages (one per manual)"] = len(kept) - len(pages)
        elif pages:
            skipped["further drawing pages (one per manual)"] = len(pages) - 1
            pages = pages[:1]
        if manuals is not None:
            manuals.append(Manual(title, url, (sources or {}).get(url, ""), pdf, "", len(pages), sum(skipped.values())))
        for source, paths in (("pdf-photo", embedded_photos(pdf, work_dir)), ("pdf-diagram", pages)):
            for path in paths:
                out.append((Candidate(f"{url}#{path.name}", url, host, None, None, source, title=title, licence=RIGHTS.get(url, ""), via=VIA.get(url, "")), path))
    return out


def save_manuals(manuals: list[Manual], folder: Path, placed: set[str] | None = None, item: str = "") -> list[Manual]:
    """Copy each downloaded PDF into `folder` (named after its title); returns the manuals that were saved. Never fails the run.
    R5: only a manual of which at least one drawing page is on the board (`placed`: PDF addresses) is saved; with `placed` None every relevant one is."""
    import shutil

    saved: list[Manual] = []
    taken: set[str] = set()
    for m in manuals:
        if m.path is None or not Path(m.path).is_file() or not m.relevant or (placed is not None and m.pdf_url not in placed):
            continue
        try:
            folder.mkdir(parents=True, exist_ok=True)
            name = file_name_for(readable_title(m.title, item), taken)
            shutil.copyfile(m.path, folder / name)
        except OSError:
            continue
        m.saved_name = name
        saved.append(m)
    return saved


def write_manuals_html(manuals: list[Manual], out_dir: Path, folder_name: str, stem: str | None = None) -> Path | None:
    """<out_dir>/manuals.html: one clickable entry per manual (the PDF's own address, the page it was found on, the saved copy). None when there are none."""
    from html import escape
    from urllib.parse import quote

    if not manuals:
        return None
    rows = []
    for m in manuals:
        saved = f'<a href="{quote(folder_name)}/{quote(m.saved_name)}">{escape(m.saved_name)}</a>' if m.saved_name else "(link only, not saved)"
        found = f'<a href="{escape(_safe_url(m.page_url))}">{escape(_safe_url(m.page_url))}</a>' if m.page_url else "(not recorded)"
        rows.append(f'<li><b>{escape(m.title)}</b><br>PDF: <a href="{escape(_safe_url(m.pdf_url))}">{escape(_safe_url(m.pdf_url))}</a><br>Found on: {found}<br>'
                    f"Saved copy: {saved} &middot; {m.pages_kept} drawing pages on the board, {m.pages_skipped} pages skipped (covers, text, blank)</li>")
    html = ('<!doctype html><html><head><meta charset="utf-8"><title>Manuals and documents</title>'
            "<style>body{font-family:Segoe UI,Arial,sans-serif;max-width:60em;margin:2em auto;line-height:1.5}li{margin:1em 0}</style></head><body>"
            f"<h1>Manuals and documents ({len(manuals)})</h1><ul>{''.join(rows)}</ul></body></html>")
    path = out_dir / runfiles.name(stem, "documents")
    path.write_text(html, encoding="utf-8")
    return path
