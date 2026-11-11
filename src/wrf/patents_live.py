"""Patents found at run time (0.28, item 17): the search engines find the patent PAGES, Google Patents' /patent/ pages (the only part of that site its robots.txt allows) are read, and
the drawing sheets are downloaded from patentimages.storage.googleapis.com, the files those pages show.

  * Never patents.google.com's own search (robots.txt disallows it), no scraper / proxy site that fetches Google for us, no key, no login, no API: the engines (Yandex ...) and the pages.
  * Each page is read by the polite fetcher (robots.txt, 2 s between pages, honest User-Agent); at most MAX_PAGES pages per run.
  * A patent counts only when it is about the thing: a small-arms class (F41...) for a gun, a sight / optics / accessory class (F41G, G02B, F41C27 ...) for an attachment, AND the maker
    in the applicant / inventors or the model in the title. Anything else is dropped.
The numbers and pages are remembered next to the picture cache so the same name again asks nothing. Developer index patents (patents.py, tools/build_patent_index.py) stay; this adds to them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from wrf import runctl
from wrf.origin import normalise
from wrf.patents_page import BASE, CPC_PREFIXES, Patent, mentions, parse_page

MAX_PAGES = 8  # patent pages read per run
MAX_PATENTS = 6  # patents kept per run
QUERY_LIMIT = 40
OPTIC_CPC = ("F41G", "G02B", "F41C27", "F41C23", "F41C33", "F21V", "F41A35", "F41A21")  # sights, optics, rails, lights, suppressors, muzzle devices
_NUMBER = re.compile(r"patents\.google\.com/patent/([A-Z]{2}\d{4,}[A-Z]?\d?)(?:/|\?|$)", re.IGNORECASE)
_TEXT_NUMBER = re.compile(r"\bUS[\s-]?(\d{1,2}[,.\s]?\d{3}[,.\s]?\d{3})\b", re.IGNORECASE)
_DRAWING_HOST = re.compile(r"patentimages\.storage\.googleapis\.com/.+?/([A-Z]{2}\d+[A-Z]?\d?)-(?:\d{4}|drawings)", re.IGNORECASE)


@dataclass
class Found:
    patents: list[Patent]
    looked_at: int  # pages read
    note: str  # one line for the finish block


def queries(name: str, maker: str = "", attachment: bool = False, type_word: str = "") -> list[str]:
    """Plain IMAGE queries (no site: filter, the engines ignore it): the drawing sheets of a patent are pictures, and their page is the patent page."""
    out = []
    if maker and normalise(maker) not in normalise(name):
        out.append(f"{maker} {name} patent drawing")
    out += [f"{name} patent drawing", f"{name} patent figure"]
    if maker:
        out.append(f"{maker} patent {type_word or 'drawing'}")
    if type_word:
        out.append(f"{maker} {type_word} patent drawing".strip())
    return list(dict.fromkeys(out))


def numbers_in(candidates) -> list[str]:
    """Patent numbers named by the result addresses and titles (Google Patents pages first)."""
    found: list[str] = []
    for c in candidates:
        for text in (getattr(c, "page_url", "") or "", getattr(c, "image_url", "") or ""):
            for rx in (_NUMBER, _DRAWING_HOST):
                m = rx.search(text)
                if m and m.group(1).upper() not in found:
                    found.append(m.group(1).upper())
        for m in _TEXT_NUMBER.finditer(f"{getattr(c, 'title', '') or ''}"):
            n = "US" + re.sub(r"\D", "", m.group(1))
            if n not in found:
                found.append(n)
    return found


def relevant(p: Patent, *, attachment: bool, maker_words: list[str], model_words: list[str]) -> bool:
    """The class fits (small arms for a gun; optics, sights, rails ... for an attachment) and the maker is in the applicant / inventors or the model in the title."""
    classes = OPTIC_CPC + CPC_PREFIXES if attachment else CPC_PREFIXES
    if not any(c.startswith(classes) for c in p.cpc):
        return False
    return mentions(" ".join([p.assignee, *p.inventors]), maker_words) or mentions(p.title, model_words)


def find(provider, fetch, name: str, maker: str = "", *, attachment: bool = False, progress=lambda m: None, search_limit: int = QUERY_LIMIT) -> Found:
    """The patents of `name` (a gun or an attachment): queries -> page numbers -> pages read -> the relevant ones. Never raises."""
    maker_words = [w for w in normalise(maker).split() if len(w) > 2][:2]
    model_words = [w for w in normalise(name).split() if len(w) > 2 and not w.isdigit()] + [normalise(name)]
    numbers: list[str] = []
    try:
        for q in queries(name, maker, attachment):
            if runctl.current().stop_requested():
                break
            try:
                numbers += [n for n in numbers_in(provider.search(q, limit=search_limit)) if n not in numbers]
            except Exception:
                continue
            if len(numbers) >= MAX_PAGES:
                break
    except Exception:
        pass
    kept: list[Patent] = []
    read = 0
    for n in numbers[:MAX_PAGES]:
        if runctl.current().stop_requested() or len(kept) >= MAX_PATENTS:
            break
        progress(f"reading patent {n}")
        try:
            page = fetch(BASE.format(number=n))
        except Exception:
            page = None
        if not isinstance(page, str):
            continue
        read += 1
        p = parse_page(page)
        if p is not None and p.drawings and relevant(p, attachment=attachment, maker_words=maker_words, model_words=model_words):
            kept.append(p)
    if kept:
        note = f"Patents: {len(kept)} found for {name} (read {read} patent pages)."
    elif not numbers:
        note = f"Patents: none found for {name} (the search engines named no patent page)."
    else:
        note = f"Patents: none found for {name} (read {read} patent pages; none was about it)."
    return Found(kept, read, note)
