"""One Google Patents page (patents.google.com/patent/<number>/en) -> a Patent record. Pure text parsing, no network (E3).

Used by the developer-only crawler tools/build_patent_index.py. Only /patent/ pages are ever asked for: that is what the site's robots.txt allows
(Disallow: /*, Allow: /patent/); its search pages are not. The page carries what is needed: title, inventors, original assignee, priority date, CPC
classes, the drawing sheets (patentimages.storage.googleapis.com ...-drawings-page-N.png) and the lists of cited / citing patents with their assignee.
"""

from __future__ import annotations

import html as htmllib
import re
from dataclasses import asdict, dataclass, field

BASE = "https://patents.google.com/patent/{number}/en"
CPC_PREFIXES = ("F41A", "F41C", "F41B")  # small arms: mechanisms, rifles / pistols / revolvers, weapons for projecting projectiles
_TAG = re.compile(r"<[^>]+>")


@dataclass
class Ref:
    number: str
    assignee: str = ""
    title: str = ""
    year: int = 0


@dataclass
class Patent:
    number: str  # US4539889A
    title: str = ""
    assignee: str = ""
    inventors: list[str] = field(default_factory=list)
    year: int = 0  # priority year
    cpc: list[str] = field(default_factory=list)  # the leaf classes (F41A9/61 ...), as listed on the page
    drawings: list[str] = field(default_factory=list)  # drawing sheet image addresses, in page order
    cited: list[Ref] = field(default_factory=list)  # backward references
    citing: list[Ref] = field(default_factory=list)  # forward references (cited by)

    @property
    def url(self) -> str:
        return BASE.format(number=self.number)

    def as_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Patent":
        d = dict(d)
        d["cited"] = [Ref(**r) for r in d.get("cited", [])]
        d["citing"] = [Ref(**r) for r in d.get("citing", [])]
        return Patent(**d)


def _text(raw: str) -> str:
    return " ".join(htmllib.unescape(_TAG.sub("", raw)).split())


def _year(text: str) -> int:
    m = re.search(r"(1[5-9]\d\d|20\d\d)", text or "")
    return int(m.group(1)) if m else 0


def refs(page: str, kind: str) -> list[Ref]:
    """The rows of the cited (`backwardReferences`) or citing (`forwardReferences`) table."""
    out = []
    for m in re.finditer(r'<tr itemprop="%s"[^>]*>(.*?)</tr>' % kind, page, re.S):
        row = m.group(1)
        num = re.search(r'itemprop="publicationNumber">([^<]+)<', row)
        if not num:
            continue
        assignee = re.search(r'itemprop="assigneeOriginal">([^<]*)<', row)
        title = re.search(r'<td itemprop="title">(.*?)</td>', row, re.S)
        date = re.search(r'<td itemprop="priorityDate">([^<]*)<', row)
        out.append(Ref(num.group(1).strip(), _text(assignee.group(1)) if assignee else "", _text(title.group(1)) if title else "", _year(date.group(1)) if date else 0))
    return out


def parse_page(page: str) -> Patent | None:
    """The Patent of a page, or None when it is not a patent page."""
    number = re.search(r'itemprop="publicationNumber">([^<]+)<', page)
    if not number or 'itemprop="title"' not in page and '<meta name="DC.title"' not in page:
        return None
    cut = page.find('itemprop="backwardReferences"')
    head = page if cut < 0 else page[:cut]  # everything before the citation tables belongs to the patent itself
    title = re.search(r'<meta name="DC\.title" content="([^"]*)"', head)
    inventors = [_text(x) for x in re.findall(r'itemprop="inventor"[^>]*>([^<]*)<', head)]
    assignee = re.search(r'itemprop="assigneeOriginal"[^>]*>([^<]*)<', head)
    prio = re.search(r'itemprop="priorityDate" datetime="([^"]*)"', head)
    cpc = []
    for m in re.finditer(r'<span itemprop="Code">([^<]+)</span>', head):
        code = m.group(1).strip()
        if len(code) >= 6 and code not in cpc:  # F, F41, F41A are the parents: only the leaf classes
            cpc.append(code)
    drawings = []
    for url in re.findall(r'itemprop="full" content="(https://patentimages[^"]+)"', head):  # every full-size image of the page is a sheet of the patent's drawings
        if url not in drawings:  # (old patents: ...-drawings-page-N.png; newer ones: ...-D00001.png)
            drawings.append(url)
    if len(drawings) > 1:  # -D00000.png is the cover-page figure, a copy of one of the sheets: left out when the sheets themselves are there
        drawings = [u for u in drawings if not u.endswith("-D00000.png")] or drawings
    return Patent(number.group(1).strip(), _text(title.group(1)) if title else "", _text(assignee.group(1)) if assignee else "", list(dict.fromkeys(inventors)),
                  _year(prio.group(1)) if prio else 0, cpc, drawings, refs(page, "backwardReferences"), refs(page, "forwardReferences"))


def is_small_arms(p: Patent) -> bool:
    """A class of F41A / F41C / F41B (small-arms mechanisms, rifles and pistols, weapons for projecting)."""
    return any(c.startswith(CPC_PREFIXES) for c in p.cpc)


def mentions(text: str, words) -> bool:
    flat = " " + " ".join(text.casefold().replace("&amp;", "&").split()) + " "
    return any(w.casefold() in flat for w in words)


def is_relevant(p: Patent, match: list[str], models: list[str] = ()) -> bool:
    """Small-arms class AND the term: a match word in the assignee or an inventor, or a model name in the title."""
    return is_small_arms(p) and (mentions(" ".join([p.assignee, *p.inventors]), match) or mentions(p.title, models))
