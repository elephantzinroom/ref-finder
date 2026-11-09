"""Add-on AA (0.26.1, flag `archive_docs`): reference documents from the Internet Archive and, for dead links only, the Wayback Machine.

* archive.org advanced search (keyless JSON, mediatype:texts, the title must name our gun), the item's metadata and file list: one PDF per item at most. Technical drawings,
  blueprints, exploded / parts diagrams, owner's and armorer's manuals, ordnance drawings; they go through the normal document pipeline (name check, one drawing page on the board,
  the PDF saved in "Diagrams & manuals" as "<gun> - <type>.pdf"). The item's own rights field is kept (`RIGHTS`, Details, sources.csv licence).
* Wayback CDX only for a known manual / diagram URL that answered "gone" (404 / 410) in this run: never to get round a site that blocks us or disallows crawling (403, 429, a
  site on this run's skipped list, a host in cool-down are left alone).
* Scope: reference drawings only. 3D-print gun files, 80 % lower jigs, machining and conversion guides (full-auto, sear, suppressor builds) and price lists / catalogues are skipped.

At most MAX_QUERIES searches and MAX_ITEMS item lookups per run, one request a second, the honest User-Agent, every failure silent. No key, no account, nothing is sent but the requests."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

from wrf import api_sources, rivals

SEARCH = "https://archive.org/advancedsearch.php"
METADATA = "https://archive.org/metadata/"
DOWNLOAD = "https://archive.org/download/"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK = "https://web.archive.org/web/"
MAX_QUERIES = 6
MAX_ITEMS = 6
MAX_PDF_BYTES = 40 * 1024 * 1024
MAX_WAYBACK = 3
TAG = "archive.org"  # the source tag of its documents (sources.csv fetched_via)

# the words that say what is wanted, by the gun's usual languages (the first of each list is searched first)
WORDS = {
    "en": ["manual", "blueprint", "technical drawing", "exploded view", "parts diagram"],
    "de": ["Bedienungsanleitung", "Zeichnung", "Explosionszeichnung"],
    "cs": ["návod", "výkres"],
    "ru": ["наставление", "чертеж", "схема"],
    "pl": ["instrukcja", "schemat"],
    "it": ["manuale", "disegno"],
    "ja": ["取扱説明書", "図面"],
}
KINDS = (("blueprint|technical drawing|drawing|zeichnung|výkres|чертеж|図面|disegno|ordnance drawing", "drawings"),
         ("exploded|parts diagram|parts list|schematic|explosionszeichnung|schemat|схема", "parts diagram"),
         ("armorer|armourer|ordnance manual|technical manual", "armorer's manual"),
         ("manual|instruction|handbook|anleitung|návod|instrukcja|наставление|manuale|取扱", "manual"))
NOT_A_MANUAL = re.compile(r"(?i)catalog(?:ue)?|price\s?list|prices|pricelist|brochure|каталог|прейскурант|katalog|ceník|cennik")
OUT_OF_SCOPE = re.compile(r"(?i)3d[\s-]?print|\bstl\b|80\s?%|80\s?percent|\bjig\b|\bjigs\b|machin(?:e|ing)\s+(?:guide|instructions?|plans?)|conversion|auto[\s-]?sear|\bsear\b|"
                          r"full[\s-]?auto(?:matic)?\s+(?:conversion|kit)|suppressor\s+(?:build|plans?)|silencer\s+(?:build|plans?)|home[\s-]?made|\bdiy\b|build\s+your\s+own|how\s+to\s+make|improvised|zip\s?gun")

RIGHTS: dict[str, str] = {}  # document address -> the item's rights text (kept for Details and sources.csv)
TITLES: dict[str, str] = {}  # document address -> "<gun> - <type>"


@dataclass(frozen=True)
class Doc:
    url: str
    title: str
    item: str
    rights: str
    kind: str


def kind_of(text: str) -> str:
    for pattern, name in KINDS:
        if re.search(pattern, text, re.I):
            return name
    return "manual"


def rights_of(meta: dict, item: str) -> str:
    """The item's own rights statement: licence address, rights text or the copyright-status field; "rights not stated" when it has none."""
    for key in ("licenseurl", "rights", "possible-copyright-status", "copyright-region"):
        value = meta.get(key)
        if value:
            return f"archive.org/{item}: {' '.join(str(value).split())[:120]}"
    return f"archive.org/{item}: rights not stated"


def queries(gun: str, where) -> list[str]:
    """The advanced-search texts: the gun's names with the English words first, then the words of its home languages (at most MAX_QUERIES)."""
    names = api_sources.names_of(gun, where)[:2]
    langs = [lang for lang in (getattr(where, "labels", None) or {}) if lang in WORDS and lang != "en"][:3]
    out: list[str] = []
    for name in names[:1]:
        out += [f'title:("{name}") AND mediatype:texts AND ({w})' for w in WORDS["en"][:3]]
    for lang in langs:
        out.append(f'title:("{names[0]}") AND mediatype:texts AND ({WORDS[lang][0]})')
    if len(names) > 1:
        out.append(f'title:("{names[1]}") AND mediatype:texts AND (manual OR blueprint OR drawing)')
    return list(dict.fromkeys(out))[:MAX_QUERIES]


def find(gun: str, where, api: api_sources.Api | None = None) -> list[Doc]:
    """The documents of the Internet Archive that name `gun` in their title and are reference drawings or manuals (empty when nothing is found or anything fails)."""
    keys = rivals.naming_keys(gun)
    if not keys:
        return []
    api = api or api_sources.Api()
    items: dict[str, str] = {}
    for q in queries(gun, where):
        data = api.get(SEARCH, q=q, fl="identifier,title", rows="10", output="json")
        for doc in ((data or {}).get("response") or {}).get("docs") or []:
            title = " ".join(str(doc.get("title") or "").split())
            if doc.get("identifier") and rivals.names_ours(title, keys) and not rivals.names_other_gun(title, gun) and not NOT_A_MANUAL.search(title) and not OUT_OF_SCOPE.search(title):
                items.setdefault(doc["identifier"], title)
    docs: list[Doc] = []
    for item, title in list(items.items())[:MAX_ITEMS]:
        data = api.get(METADATA + quote(item))
        meta = (data or {}).get("metadata") or {}
        about = " ".join(str(meta.get(k) or "") for k in ("title", "description", "subject", "creator"))
        if NOT_A_MANUAL.search(about) or OUT_OF_SCOPE.search(about):
            continue
        pdfs = [f for f in (data or {}).get("files") or [] if "pdf" in str(f.get("format", "")).lower() and str(f.get("name", "")).lower().endswith(".pdf")
                and int(f.get("size") or 0) <= MAX_PDF_BYTES]
        if not pdfs:
            continue
        pdfs.sort(key=lambda f: (0 if str(f.get("format", "")).lower() == "text pdf" else 1, int(f.get("size") or 0)))
        url = f"{DOWNLOAD}{quote(item)}/{quote(str(pdfs[0]['name']))}"
        kind = kind_of(f"{title} {about}")
        rights = rights_of(meta, item)
        RIGHTS[url], TITLES[url] = rights, f"{gun} - {kind}"
        docs.append(Doc(url, title, item, rights, kind))
    return docs


def wayback_copy(url: str, api: api_sources.Api | None = None) -> str | None:
    """The newest Wayback capture (status 200) of a dead address, or None. The caller only asks for an address that answered 404 / 410."""
    api = api or api_sources.Api()
    rows = api.get_list(CDX, {"url": url, "output": "json", "limit": "-1", "filter": "statuscode:200", "fl": "timestamp,original"})
    if rows and len(rows) >= 2:
        stamp, original = rows[-1][0], rows[-1][1]
        return f"{WAYBACK}{stamp}id_/{original}"
    return None


def dead_known(failed: dict[str, int], skipped_hosts, cooling) -> list[str]:
    """The addresses among `failed` ({url: HTTP status}) that are gone (404 / 410) on a host that has not blocked us in this run: the only ones the Wayback Machine is asked about."""
    out = []
    for url, status in failed.items():
        host = urlparse(url).hostname or ""
        if status in (404, 410) and host not in skipped_hosts and host not in cooling and url.lower().split("?")[0].endswith(".pdf"):
            out.append(url)
    return out[:MAX_WAYBACK]
