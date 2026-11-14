"""Add-on AA (0.26.1, widened in 0.27, flag `archive_docs`): reference documents from the Internet Archive and, for dead links only, the Wayback Machine.

* archive.org advanced search (keyless JSON, mediatype:texts). The gun's names are one clause (every name of the table and the synonyms, not two), searched in title AND subject
  (and, for the first names, description); the words say what is wanted (manual, technical manual, field manual, parts list, blueprint, drawing, exploded view ... and the same
  in the gun's home languages: Bedienungsanleitung, наставление, чертеж ...). A gun's official manual numbers (`manuals` in the table: "TM 9-1005-222", "FM 23-35") are searched
  on their own. The item's metadata and file list: one PDF per item at most. The documents go through the normal document pipeline (name check, drawing pages on the board, the
  PDF saved in "Diagrams & manuals" as "<gun> - <type>.pdf"). The item's own rights field is kept (`RIGHTS`, Details, sources.csv licence); a US government manual is marked
  public domain, everything else says what the item says or "rights not stated".
* Wayback CDX only for a known manual / diagram URL that answered "gone" (404 / 410) in this run: never to get round a site that blocks us or disallows crawling (403, 429, a
  site on this run's skipped list, a host in cool-down are left alone).
* Scope: reference drawings only. 3D-print gun files, 80 % lower jigs, machining and conversion guides (full-auto, sear, suppressor builds) and price lists / catalogues are skipped.

At most MAX_QUERIES searches and MAX_ITEMS item lookups per run, one request a second, the honest User-Agent, every failure silent. No key, no account, nothing is sent but the requests."""

from __future__ import annotations

from wrf import config

import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

from wrf import api_sources, blocklist, makers, name_gate, rivals
from wrf.origin import normalise

SEARCH = "https://archive.org/advancedsearch.php"
METADATA = "https://archive.org/metadata/"
DOWNLOAD = "https://archive.org/download/"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK = "https://web.archive.org/web/"
MAX_QUERIES = config.ARCHIVE_DOCS_MAX_QUERIES
MAX_ITEMS = config.ARCHIVE_DOCS_MAX_ITEMS
MAX_NAMES = config.ARCHIVE_DOCS_MAX_NAMES
GRACE = config.ARCHIVE_DOCS_GRACE
GRACE_DOCS = config.ARCHIVE_DOCS_GRACE_DOCS
MAX_PDF_BYTES = config.ARCHIVE_DOCS_MAX_PDF_BYTES
MAX_WAYBACK = config.ARCHIVE_DOCS_MAX_WAYBACK
TAG = "archive.org"  # the source tag of its documents (sources.csv fetched_via)

# the words that say what is wanted, by the gun's usual languages (the first of each list is searched first)
EN_MANUAL = ["manual", "technical manual", "field manual", "parts list", "handbook", "instructions"]
EN_DRAWING = ["blueprint", "drawing", "exploded view", "parts diagram", "schematic"]
WORDS = {
    "en": EN_MANUAL + EN_DRAWING,
    "de": ["Bedienungsanleitung", "Zeichnung", "Explosionszeichnung", "Merkblatt"],
    "cs": ["návod", "výkres"],
    "ru": ["наставление", "руководство", "чертеж", "схема"],
    "pl": ["instrukcja", "schemat"],
    "it": ["manuale", "disegno"],
    "ja": ["取扱説明書", "図面"],
}
KINDS = (("blueprint|technical drawing|drawing|zeichnung|výkres|чертеж|図面|disegno|ordnance drawing", "drawings"),
         ("exploded|parts diagram|parts list|schematic|explosionszeichnung|schemat|схема", "parts diagram"),
         (r"armorer|armourer|ordnance manual|technical manual|\bTM\s?\d|\bFM\s?\d", "armorer's manual"),
         ("manual|instruction|handbook|anleitung|návod|instrukcja|наставление|руководство|manuale|merkblatt|取扱", "manual"))
NOT_A_MANUAL = re.compile(r"(?i)catalog(?:ue)?|price\s?list|prices|pricelist|brochure|каталог|прейскурант|katalog|ceník|cennik")
OUT_OF_SCOPE = re.compile(r"(?i)3d[\s-]?print|\bstl\b|80\s?%|80\s?percent|\bjig\b|\bjigs\b|machin(?:e|ing)\s+(?:guide|instructions?|plans?)|conversion|auto[\s-]?sear|\bsear\b|"
                          r"full[\s-]?auto(?:matic)?\s+(?:conversion|kit)|suppressor\s+(?:build|plans?)|silencer\s+(?:build|plans?)|home[\s-]?made|\bdiy\b|build\s+your\s+own|how\s+to\s+make|improvised|zip\s?gun|reproduction\s+(?:pistol|rifle|revolver)|replica")
GOVERNMENT = re.compile(r"(?i)\b(?:department of the (?:army|navy|air force)|war department|headquarters,? department|u\.?s\.? army|united states\.? (?:army|department of (?:the )?(?:army|navy|air force|defense))|"
                        r"ordnance department|marine corps|u\.?s\.? government printing office)\b")
MANUAL_SERIES = re.compile(r"\b(?:TM|FM|TB|SNL|TO|OP|MCRP)\s?\d[\d-]*")  # US government manual numbers (TM 9-1005-222-12, FM 23-35)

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


def is_us_government(meta: dict, title: str) -> bool:
    """A US government publication (an Army / Navy / Air Force manual): public domain by law (17 U.S.C. 105). Creator or publisher says so, or the title is a US manual number."""
    who = " ".join(str(meta.get(k) or "") for k in ("creator", "publisher", "contributor"))
    subject = meta.get("subject") or ""
    subject = " ".join(map(str, subject)) if isinstance(subject, list) else str(subject)
    return bool(GOVERNMENT.search(who) or (MANUAL_SERIES.match(title.strip()) and "united states" in f"{who} {subject}".lower()))


def rights_of(meta: dict, item: str, title: str = "") -> str:
    """The item's own rights statement: licence address, rights text or the copyright-status field; "rights not stated" when it has none.
    A US government publication is marked public domain (the item's own statement follows it)."""
    said = ""
    for key in ("licenseurl", "rights", "possible-copyright-status", "copyright-region"):
        value = meta.get(key)
        if value:
            said = " ".join(str(value).split())[:120]
            break
    if is_us_government(meta, title or str(meta.get("title") or "")):
        return f"archive.org/{item}: US government publication, public domain" + (f" (item says: {said})" if said else "")
    return f"archive.org/{item}: {said or 'rights not stated'}"


def search_names(gun: str, where) -> list[str]:
    """Every name the gun goes by (the search name, the table's names, the synonyms), Latin names first, none short or duplicate: the whole list is searched, not two names."""
    seen: set[str] = set()
    latin: list[str] = []
    other: list[str] = []
    for n in [gun, *(getattr(where, "names", None) or [])]:
        key = normalise(n)
        if len(key) < 4 or key in seen or len(n) > 60:
            continue
        seen.add(key)
        (latin if n.isascii() else other).append(n.replace('"', ""))
    return latin[:MAX_NAMES] + other[:3]


def languages(names: list[str], where) -> list[str]:
    """The languages whose search words are used: the table's labels (the gun's home languages) and the scripts of its names."""
    langs = [lang for lang in (getattr(where, "labels", None) or {}) if lang in WORDS and lang != "en"]
    if any(re.search("[Ѐ-ӿ]", n) for n in names):
        langs.append("ru")
    if any(re.search("[぀-ヿ]", n) for n in names):
        langs.append("ja")
    return list(dict.fromkeys(langs))[:3]


def _or(terms: list[str]) -> str:
    return " OR ".join(f'"{t}"' if " " in t or "-" in t else t for t in terms)


def queries(gun: str, where, manuals: list[str] | None = None) -> list[str]:
    """The advanced-search texts: the names are one clause (title or subject names any of them, description for the first three); then the English manual words, the drawing words,
    the official manual numbers (no name needed), and the words of the gun's home languages. At most MAX_QUERIES."""
    names = search_names(gun, where)
    manuals = manuals if manuals is not None else list(getattr(where, "manuals", None) or [])
    if not names:
        return []
    clause = " OR ".join(f'{f}:("{n}")' for n in names[:MAX_NAMES] for f in ("title", "subject"))
    desc = " OR ".join(f'description:("{n}")' for n in names[:3])
    base = f"({clause} OR {desc}) AND mediatype:texts"
    out = [f"{base} AND ({_or(EN_MANUAL)})", f"{base} AND ({_or(EN_DRAWING)})"]
    if manuals:
        out.append("(" + " OR ".join(f'title:("{m}") OR description:("{m}")' for m in manuals[:6]) + ") AND mediatype:texts")
    for lang in languages(names, where):
        out.append(f"{base} AND ({_or(WORDS[lang])})")
    return list(dict.fromkeys(out))[:MAX_QUERIES]


def _has(text: str, words: list[str]) -> bool:
    return any(w.lower() in text.lower() for w in words)


def is_slug(title: str) -> bool:
    """A file-name title ("hitachi_cm2098m-chassis-c96"): no spaces, underscores or hyphens between words. Not a document that names a gun."""
    return " " not in title.strip() and bool(re.search(r"[_-]", title)) and len(title) > 12


def other_maker(title: str, own: str) -> bool:
    """The title starts with the name of a gun maker that is not the gun's own ("User's Manual: Dan Wesson 1911" for a Colt): another make's manual."""
    found = makers.find(re.sub(r"(?i)^(?:user'?s?\s+)?(?:manual|guide)\s*[:\-]\s*", "", title.strip()))
    return bool(found) and not ({w for w in normalise(found[0].name).split() if len(w) >= 3} & set(own.split()))


def accepted(doc: dict, gun: str, keys: set[str], manuals: list[str], own: str = "") -> str | None:
    """The title of a search hit that is wanted, else None: it names our gun in its title (or its subject, when the title names no other gun) or carries one of the gun's
    official manual numbers, is a manual / drawing / parts book, and is not a catalogue or out of scope."""
    title = " ".join(str(doc.get("title") or "").split())
    if blocklist.banned_hit(title):  # (0.28.6) the banned-words list applies to documents too
        return None
    subject = " ".join(map(str, doc["subject"])) if isinstance(doc.get("subject"), list) else str(doc.get("subject") or "")
    about = f"{title} {subject}"
    numbered = _has(title, manuals) or _has(str(doc.get("identifier") or ""), [m.replace(" ", "") for m in manuals])
    other = bool(rivals.names_other_gun(title, gun))
    named = numbered or rivals.names_ours(title, keys) or (rivals.names_ours(subject, keys) and not other)
    wanted = numbered or bool(MANUAL_SERIES.search(title)) or any(re.search(p, about, re.I) for p, _ in KINDS)
    if not (doc.get("identifier") and named and wanted) or (other and not numbered):
        return None
    if not numbered and (is_slug(title) or (own and other_maker(title, own))):
        return None
    return None if NOT_A_MANUAL.search(about) or OUT_OF_SCOPE.search(about) else title


def find(gun: str, where, api: api_sources.Api | None = None) -> list[Doc]:
    """The documents of the Internet Archive that name `gun` and are reference drawings or manuals (empty when nothing is found or anything fails)."""
    keys = rivals.naming_keys(gun)
    if not keys:
        return []
    api = api or api_sources.Api()
    manuals = list(getattr(where, "manuals", None) or [])
    # (0.28) "Kolibri" typewriter manuals: an ordinary-word name needs the maker, a caliber or a gun word
    gate = name_gate.for_gun(gun, where, getattr(where, "source", "") in ("table", "alias", "attachment"), keys)
    own = normalise(" ".join([gun, str(getattr(where, "manufacturer", None) or ""), *(getattr(where, "names", None) or [])[:12]]))
    items: dict[str, str] = {}
    for q in queries(gun, where, manuals):
        data = api.get(SEARCH, q=q, **{"fl[]": ["identifier", "title", "subject"]}, rows="15", output="json")
        for doc in ((data or {}).get("response") or {}).get("docs") or []:
            title = accepted(doc, gun, keys, manuals, own)
            if title is not None and name_gate.title_passes(gate, f"{title} {doc.get('subject') or ''}") or (title is not None and _has(title, manuals)):
                items.setdefault(doc["identifier"], title)
    docs: list[Doc] = []
    for item, title in list(items.items())[:MAX_ITEMS]:
        data = api.get(METADATA + quote(item))
        meta = (data or {}).get("metadata") or {}
        about = " ".join(str(meta.get(k) or "") for k in ("title", "description", "creator"))
        if NOT_A_MANUAL.search(about) or OUT_OF_SCOPE.search(about):
            continue
        from wrf import documents as _docs

        # (0.28.8) a bare code (RG-6, M203) in a title is not enough: "Philips RG-6 user manual"
        real_keys = {k for k in keys if any(len(w) >= 4 and w.isalpha() for w in k.split())}
        # (0.28.6) "TM 5-1050 Batching Plant": the item's title / description has no firearm word
        if not _docs.has_firearm_word(title, about) and not rivals.names_ours(title, real_keys):
            continue
        pdfs = [f for f in (data or {}).get("files") or [] if "pdf" in str(f.get("format", "")).lower() and str(f.get("name", "")).lower().endswith(".pdf")
                and int(f.get("size") or 0) <= MAX_PDF_BYTES]
        if not pdfs:
            continue
        pdfs.sort(key=lambda f: (0 if str(f.get("format", "")).lower() == "text pdf" else 1, int(f.get("size") or 0)))
        url = f"{DOWNLOAD}{quote(item)}/{quote(str(pdfs[0]['name']))}"
        kind = kind_of(f"{title} {about}")
        rights = rights_of(meta, item, title)
        # (0.28.6) the document's OWN title, nothing prefixed, no invented type  # (0.28) the document keeps its OWN title ("CZ 75 Tactical
        # Sport - manual"), not the typed gun's
        RIGHTS[url], TITLES[url] = rights, (' '.join(title.split())[:100] or gun)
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
