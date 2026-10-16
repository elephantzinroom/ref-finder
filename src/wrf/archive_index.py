"""Galleries of sites whose PAGES are gated, rebuilt from the Web Archive's list of their FILES (swisswaffen.com).

The pages sit behind a JavaScript access check that the app never works around, but the image and PDF files download
directly. tools/build_archive_index.py (developer-only, public Web Archive CDX index, no key) writes data/archive_index.json
with the paths the archive saw. For a gun, the rows whose path names the gun (a folder or file called "...stgw-57...") pick its
gallery folder; every file in that folder becomes a candidate: the live full-size file first, the archive copy as the fallback
(download.py). No Web Archive call is made at run time unless a live file is gone.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf.models import Candidate
from wrf.origin import Origin, normalise

INDEX = Path(__file__).parent / "data" / "archive_index.json"
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
MIN_SLUG = 5  # shorter names ("m1", "ak") would match half the archive


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8")).get("sites", {})
    except (OSError, ValueError):
        return {}


def slugs_for(gun: str, origin: Origin | None) -> list[str]:
    names = [gun] + (list(origin.labels.values()) + list(origin.variants) if origin else [])
    out = []
    for name in dict.fromkeys(normalise(n) for n in names):
        slug = name.replace(" ", "-")
        if len(slug) >= MIN_SLUG and any(ch.isdigit() for ch in slug) or len(slug) >= 8:
            out.append(slug)
    return out


def _strip_full(path: str) -> str:
    return path[5:] if path.startswith("full/") else path


def gallery(gun: str, origin: Origin | None = None, *, sites: dict | None = None) -> tuple[list[Candidate], list[str]]:
    """(candidates, pdf urls) for the gun from every indexed site."""
    sites = load() if sites is None else sites
    wanted = slugs_for(gun, origin)
    cands: list[Candidate] = []
    pdfs: list[str] = []
    if not wanted:
        return cands, pdfs
    for domain, info in sites.items():
        rows = info.get("rows", [])
        hits = [p for _, p in rows if any(s in p.lower() for s in wanted)]
        if not hits:
            continue
        # the gallery folder(s): first two path parts of the hits (pictures/assault-rifle-57, files/...)
        tops = {"/".join(_strip_full(p).split("/")[:2]) for p in hits if _strip_full(p).count("/") >= 2}
        files: dict[str, tuple[str, str]] = {}  # path without "full/" -> (timestamp, archived path); full captures win
        for ts, path in rows:
            key = _strip_full(path)
            if "/".join(key.split("/")[:2]) not in tops:
                continue
            if key not in files or path.startswith("full/"):
                files[key] = (ts, path)
        for key, (ts, path) in files.items():
            low = key.lower()
            host = f"https://www.{domain}"
            if low.endswith(".pdf"):
                pdfs.append(f"{host}/{key}")
            elif low.endswith(IMAGE_EXT):
                live = f"{host}/full/{key}"  # the big file; sites without a /full/ copy fall back to the archive
                archived = f"https://web.archive.org/web/{ts}id_/{host}/{path}"
                cands.append(Candidate(live, f"{host}/", domain, None, None, "archive-index", title=f"{gun} ({domain})",
                                       fallback_url=archived))
    return cands, pdfs
