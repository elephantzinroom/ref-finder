"""Pages saved from the user's own browser (saved_pages/ folder or `--page FILE`).

Some sites show plain programs a JavaScript "access check" instead of the page (swisswaffen.com). The app does not try to
pass such checks. A person with a real browser can open the page and save it (Ctrl+S, "Webpage, HTML only") into
saved_pages/; the app then reads that file like an expanded page: every picture and full-size link in it becomes a
candidate (the images themselves download normally), PDF links are collected for the documents step. A saved page is used
for a gun when its title, URL or file name names the gun (or one of the gun's other names); `--page` forces a file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from wrf import config, expand
from wrf.models import Candidate
from wrf.origin import Origin, normalise

SAVED_FROM = re.compile(r"<!--\s*saved from url=\(\d+\)(\S+?)\s*-->", re.IGNORECASE)
MAX_PER_PAGE = 600  # a saved page may be a whole gallery
_CANONICAL = (
    re.compile(r"""<link[^>]+rel=["']canonical["'][^>]*href=["']([^"']+)["']""", re.IGNORECASE),
    re.compile(r"""<meta[^>]+property=["']og:url["'][^>]*content=["']([^"']+)["']""", re.IGNORECASE),
    re.compile(r"""<base[^>]+href=["']([^"']+)["']""", re.IGNORECASE),
)


@dataclass
class SavedPage:
    path: Path
    url: str
    title: str
    images: list[str] = field(default_factory=list)
    pdfs: list[str] = field(default_factory=list)


def page_url(html: str) -> str:
    """The address the page was saved from (Chrome's comment, canonical, og:url or base), "" if unknown."""
    head = html[:200_000]
    m = SAVED_FROM.search(head)
    if m:
        return m.group(1)
    for pattern in _CANONICAL:
        m = pattern.search(head)
        if m and urlparse(m.group(1)).scheme in ("http", "https"):
            return m.group(1)
    return ""


def read(path: Path) -> SavedPage | None:
    try:
        html = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    url = page_url(html)
    if not url:
        return None  # without an address relative links cannot be resolved
    images, _, title = expand.parse_page(html, url)
    # parse_page caps one page at expand_page.PER_PAGE; a saved gallery is read in full
    images = _all_images(html, url, images)
    return SavedPage(path, url, title, images[:MAX_PER_PAGE], expand.parse_pdfs(html, url))


def _all_images(html: str, url: str, first: list[str]) -> list[str]:
    from wrf import expand_page  # PER_PAGE lives where parse_page reads it

    old = expand_page.PER_PAGE
    expand_page.PER_PAGE = MAX_PER_PAGE
    try:
        return expand.parse_page(html, url)[0]
    finally:
        expand_page.PER_PAGE = old


def names_for(gun: str, origin: Origin | None) -> list[str]:
    out = [gun]
    if origin:
        out += list(origin.labels.values()) + list(origin.variants)
    return [n for n in dict.fromkeys(normalise(n) for n in out) if len(n) >= 3]


def matches(page: SavedPage, names: list[str]) -> bool:
    text = normalise(f"{page.title} {page.url} {page.path.stem}")
    return any(n in text for n in names)


def load(gun: str, origin: Origin | None = None, *, folder: Path | None = None, explicit: list[Path] | None = None) -> list[SavedPage]:
    """The saved pages to use for this gun: the explicit files, plus the folder's pages that name the gun."""
    pages: list[SavedPage] = []
    for path in explicit or []:
        page = read(Path(path))
        if page:
            pages.append(page)
    folder = folder if folder is not None else config.SAVED_PAGES_DIR
    names = names_for(gun, origin)
    if folder.is_dir():
        done = {p.path.resolve() for p in pages}
        for path in sorted(folder.glob("*.htm*")):
            if path.resolve() in done:
                continue
            page = read(path)
            if page and matches(page, names):
                pages.append(page)
    return pages


def candidates(pages: list[SavedPage]) -> list[Candidate]:
    out: list[Candidate] = []
    seen: set[str] = set()
    for page in pages:
        host = urlparse(page.url).hostname or ""
        for image in page.images:
            if image not in seen:
                seen.add(image)
                out.append(Candidate(image, page.url, host.removeprefix("www."), None, None, "saved-page", title=page.title))
    return out
