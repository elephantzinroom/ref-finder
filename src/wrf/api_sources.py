"""Keyless public APIs as picture sources (0.23, note D). Each one sits behind its own internal flag (data/sources.json, source_flags.py) and gives its pictures its own source tag
("commons-api", "met-api"), so its effect can be measured and one edit switches it off. No key, no account, no login: only APIs whose own terms say so. The honest User-Agent, one
request a second per host, short timeouts, and any failure is silent (the run goes on without the source).

* Wikimedia Commons (MediaWiki API): the gun's own category and a few subcategories, the ORIGINAL files with their licence and author.
* The Metropolitan Museum of Art (Open Access API, v1.1 search): public-domain objects of the Arms and Armor department that name the gun, their original images.
  0.24.1: only asked for guns designed before config.ERA_YEAR (1950: antique and WW2 arms) or of unknown year; for modern guns it gave nothing (docs/COMMONS_ON_OFF.md).

Tried and not used (docs/SOURCE_CANDIDATES.md): Openverse (HTTP 504 / time-outs), Finna (bot check), Science Museum Group (HTTP 403), Art Institute of Chicago (its search ignores
the words), Cleveland Museum (no arms), Internet Archive (a handful of scanned pictures per gun).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from urllib.parse import urlparse

import httpx

from wrf import config, disassembled, paths, regions_seeds, rivals, runctl, source_flags, wikimedia
from wrf.models import Candidate
from wrf.origin import normalise

COMMONS = "https://commons.wikimedia.org/w/api.php"
THUMB_WIDTH = 2560  # one of the standard thumbnail widths of Wikimedia (0.26, A8)
MET = "https://collectionapi.metmuseum.org/public/collection/v1.1"
TAGS = {"commons_categories": "commons-api", "met_api": "met-api"}
GAP = 1.0  # seconds between two requests to one host
MAX_COMMONS_FILES = 120
MAX_MET_OBJECTS = 12
_TAG = re.compile(r"<[^>]+>")
_PICTURE = ("image/jpeg", "image/png", "image/webp", "image/tiff")


class Api:
    """One polite JSON client: a gap per host, Stop honoured, every failure answers None."""

    def __init__(self, transport: httpx.BaseTransport | None = None, gap: float = GAP, cache: bool | None = None):
        self.cache = (transport is None) if cache is None else cache  # (0.28) Commons answers are kept between runs, but only in a real run
        self.client = httpx.Client(headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"}, timeout=httpx.Timeout(20.0, connect=8.0), follow_redirects=True, transport=transport)
        self.gap, self._last = gap, {}
        self.requests = 0

    def get_list(self, endpoint: str, params: dict) -> list | None:
        """Like get, for an answer that is a JSON list and a query that has a parameter called "url" (the Wayback CDX)."""
        host = urlparse(endpoint).hostname or ""
        if runctl.current().stop_requested():
            return None
        wait = self._last.get(host, 0.0) + self.gap - time.monotonic()
        if wait > 0 and self.gap and not runctl.current().sleep(wait, f"site {host}"):
            return None
        self._last[host] = time.monotonic()
        self.requests += 1
        try:
            r = self.client.get(endpoint, params=params)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else None
        except (httpx.HTTPError, ValueError):
            return None

    def get(self, url: str, **params) -> dict | None:
        host = urlparse(url).hostname or ""
        if runctl.current().stop_requested():
            return None
        wait = self._last.get(host, 0.0) + self.gap - time.monotonic()
        if wait > 0 and self.gap and not runctl.current().sleep(wait, f"site {host}"):
            return None
        self._last[host] = time.monotonic()
        wiki = wikimedia.is_wikimedia(host)
        if wiki:  # (0.28) Wikimedia: answers are remembered between runs, the budget and the back-off after a 429 are honoured
            cached = _cache_read(url, params) if self.cache else None
            if cached is not None:
                return cached
            if not wikimedia.allowed():
                return None
            wikimedia.count_request()
        self.requests += 1
        try:
            r = self.client.get(url, params=params)
            if wiki and r.status_code == 429:
                wikimedia.note_429(float(r.headers.get("retry-after", "") or 0))
                return None
            r.raise_for_status()
            data = r.json()
            if wiki and self.cache and isinstance(data, dict):
                _cache_write(url, params, data)
            return data if isinstance(data, dict) else None
        except (httpx.HTTPError, ValueError):
            return None

    def close(self) -> None:
        self.client.close()


CACHE_DAYS = 7  # a Commons answer (file lists, picture addresses) is kept this long: the same gun again asks Wikimedia nothing


def _cache_file(url: str, params: dict):
    key = hashlib.sha1((url + json.dumps(params, sort_keys=True, default=str)).encode("utf-8")).hexdigest()
    return paths.cache_dir() / "api" / f"{key}.json"


def _cache_read(url: str, params: dict) -> dict | None:
    f = _cache_file(url, params)
    try:
        if time.time() - f.stat().st_mtime > CACHE_DAYS * 86400:
            return None
        data = json.loads(f.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _cache_write(url: str, params: dict, data: dict) -> None:
    f = _cache_file(url, params)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def names_of(gun: str, where) -> list[str]:
    """The names a category or object may carry: the search name, then the table's names for the gun (Latin script, not too long)."""
    out = [gun]
    for n in getattr(where, "names", []) or []:
        if n.isascii() and len(n) <= 40 and n not in out:
            out.append(n)
    return out[:10]


def _plain(text: str) -> str:
    return " ".join(_TAG.sub(" ", text or "").replace("&amp;", "&").split())


def _same(a: str, b: str) -> bool:
    """Two names are the same gun's name: equal after normalising, the plural 's' ignored ("Gatling guns" / "Gatling gun")."""
    x, y = normalise(a), normalise(b)
    return bool(x) and (x == y or x.rstrip("s") == y.rstrip("s"))


def commons_categories(api: Api, names: list[str]) -> list[str]:
    """The Commons categories whose title is one of the gun's names (at most 2)."""
    found: list[str] = []
    for name in names[:3]:
        data = api.get(COMMONS, action="query", list="search", srsearch=name, srnamespace=14, srlimit=6, format="json")
        for hit in ((data or {}).get("query") or {}).get("search", []):
            title = hit.get("title", "")
            if any(_same(title.removeprefix("Category:"), n) for n in names) and title not in found:
                found.append(title)
        if len(found) >= 2:
            break
    return found[:2]


FILE_CATEGORY: dict[str, str] = {}  # file title -> the Commons category it was listed in (0.24.2: a category called "... disassembled" is evidence for the Disassembled section)


def commons_files(api: Api, category: str, depth: int = 1) -> list[str]:
    """File titles in a category and, one level down, in its first few subcategories."""
    titles: list[str] = []
    data = api.get(COMMONS, action="query", list="categorymembers", cmtitle=category, cmtype="file|subcat", cmlimit=60, format="json")
    members = ((data or {}).get("query") or {}).get("categorymembers", [])
    titles += [m["title"] for m in members if m.get("ns") == 6]
    for m in members:
        if m.get("ns") == 6:
            FILE_CATEGORY.setdefault(m["title"], category)
    if depth:
        for sub in [m["title"] for m in members if m.get("ns") == 14][:4]:
            titles += commons_files(api, sub, depth - 1)[:40]
    return list(dict.fromkeys(titles))[:MAX_COMMONS_FILES]


def commons_candidates(api: Api, titles: list[str]) -> list[Candidate]:
    out: list[Candidate] = []
    for i in range(0, len(titles), 25):
        data = api.get(COMMONS, action="query", titles="|".join(titles[i:i + 25]), prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=THUMB_WIDTH, format="json")
        for page in (((data or {}).get("query") or {}).get("pages") or {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            if info.get("mime") not in _PICTURE or not info.get("url"):
                continue
            meta = info.get("extmetadata") or {}
            file_title = page.get("title", "")
            title = file_title.removeprefix("File:").rsplit(".", 1)[0].replace("_", " ")
            category = FILE_CATEGORY.get(file_title, "").removeprefix("Category:")
            if category and disassembled.text_hit(Candidate("", None, "", None, None, "", title=category)):
                title = f"{title} ({category})"  # the category says "field strip" / "disassembled": the words lift a picture CLIP already finds somewhat taken apart (disassembled.apply_text)
            big = (info.get("width") or 0) > THUMB_WIDTH and info.get("thumburl")  # (0.26, A8: Wikimedia asks for a standard thumbnail width, not the huge original)
            out.append(Candidate((info["thumburl"] if big else info["url"]).split("?")[0], info.get("descriptionurl"), "commons.wikimedia.org", min(info.get("width") or THUMB_WIDTH, THUMB_WIDTH) if big else info.get("width"), info.get("thumbheight") if big else info.get("height"), TAGS["commons_categories"], title=title,
                                 credit=_plain((meta.get("Artist") or {}).get("value", ""))[:80], licence=_plain((meta.get("LicenseShortName") or {}).get("value", ""))[:40]))
    return out


def met_candidates(api: Api, names: list[str]) -> list[Candidate]:
    """Public-domain Arms and Armor objects of the Met whose title names the gun: their original images (the first plus up to 2 more)."""
    out: list[Candidate] = []
    ids: list[int] = []
    for name in names[:2]:
        data = api.get(f"{MET}/search", q=name, hasImages="true", departmentId=4)
        ids += [i for i in ((data or {}).get("objectIDs") or [])[:30] if i not in ids]  # (the Met answers "objectIDs": null when nothing matches)
    for oid in ids[: MAX_MET_OBJECTS * 2]:
        if len(out) >= MAX_MET_OBJECTS * 3:
            break
        obj = api.get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}")
        if not obj or not obj.get("isPublicDomain") or not obj.get("primaryImage"):
            continue
        title = " ".join(x for x in (obj.get("objectName"), obj.get("title")) if x)
        if not any(rivals.names_ours(title, {normalise(n)}) for n in names if len(normalise(n)) >= 4):
            continue
        for url in [obj["primaryImage"], *(obj.get("additionalImages") or [])[:2]]:
            out.append(Candidate(url, obj.get("objectURL"), "metmuseum.org", None, None, TAGS["met_api"], title=title, credit="The Metropolitan Museum of Art", licence="Public domain (Met Open Access)"))
    return out


def run(gun: str, where, transport: httpx.BaseTransport | None = None, gap: float = GAP) -> tuple[list[Candidate], dict[str, int]]:
    """(candidates of every enabled API source, {source tag: how many}). Nothing is asked when no flag is on."""
    on = [flag for flag in TAGS if source_flags.enabled(flag)]
    if not on:
        return [], {}
    names = names_of(gun, where)
    api = Api(transport, gap)
    cands: list[Candidate] = []
    counts: dict[str, int] = {}
    try:
        for flag, job in (("commons_categories", lambda: commons_candidates(api, list(dict.fromkeys(t for c in commons_categories(api, names) for t in commons_files(api, c)))[:MAX_COMMONS_FILES])),
                          ("met_api", lambda: met_candidates(api, names))):
            if flag not in on:
                continue
            if flag == "met_api" and getattr(where, "year", None) and not regions_seeds.is_old(where):  # (a gun with a known modern year: the Met has nothing, so it is not asked; an unknown year is asked)
                continue
            try:
                got = job()
            except Exception:  # a source never stops a run: it is left out (0.23: the Met's "objectIDs": null took every Deeper run down)
                got = []
            cands += got
            counts[TAGS[flag]] = len(got)
    finally:
        api.close()
    return cands, counts
