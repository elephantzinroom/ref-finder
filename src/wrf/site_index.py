"""Offline name indexes of single sites (R22 C&Rsenal Arms Gallery, R23 Prague Ranger gun pages): matched to the gun by NAME at run time, no search page involved.

`data/site_indexes.json` is built by tools/build_site_index.py (developer-only, polite: robots.txt, 2 s per request, every page by its address from the site's own
sitemap or gallery page). Two kinds: `images` (the picture files are listed: a poster per gun) and `pages` (one page per gun: its pictures are read when the gun is
searched). Every row's `t` holds the gun's name words. A gun matches a row when ALL the words of one of its names are in `t` (whole words). Pure apart from reading the file.
"""

from __future__ import annotations

from wrf import config

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf import direct, expand, guard
from wrf.models import Candidate
from wrf.origin import Origin, normalise

INDEX = Path(__file__).parent / "data" / "site_indexes.json"
MAX_ROWS = config.SITE_INDEX_MAX_ROWS
# rows read per site and gun
TYPE_WORDS = {"rifle", "pistol", "handgun", "shotgun", "carbine", "revolver", "gun", "smg", "machine", "submachine", "semiautomatic", "firearm", "model", "type", "mark", "mod"}


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8")).get("sites", {})
    except (OSError, ValueError):
        return {}


def domains() -> list[str]:
    return list(load())


def _wanted(names: list[str]) -> list[set[str]]:
    """The word sets a row must contain, one per name: the name as written, and without one-letter words ("Colt M 1911" -> colt 1911) and with a one-two letter
    prefix cut off a model number ("m1911" -> 1911). A set that is only numbers ("1911": a YEAR on every poster of that year) or a single short word ("m1") is too loose and is left out."""
    out: list[set[str]] = []
    for name in names:
        toks = [t for t in normalise(name).split() if t]
        for cand in ({t for t in toks}, {re.sub(r"^[a-z]{1,2}(?=\d)", "", t) for t in toks if len(t) > 1 or t.isdigit()}):
            cand = {t for t in cand if t}
            # a name or maker word, not "rifle 1"
            named = any(t.isalpha() and len(t) >= 2 and t not in TYPE_WORDS for t in cand) or any(len(t) >= 5 and not t.isdigit() and t not in TYPE_WORDS for t in cand)
            if cand and named and not all(t.isdigit() for t in cand) and (len(cand) >= 2 or len(next(iter(cand))) >= 5) and cand not in out:
                out.append(cand)
    return sorted(out, key=len, reverse=True)


def match(rows: list[dict], names: list[str]) -> list[dict]:
    """The rows whose title holds every word of one of the names (see _wanted)."""
    wanted = _wanted(names)
    return [row for row in rows if any(w <= set(normalise(row["t"]).split()) for w in wanted)]


def run(gun: str, origin: Origin | None, fetch=None, bl=None, *, sites: dict | None = None) -> tuple[list[Candidate], list[str]]:
    """(candidates, domains that gave something)."""
    sites = load() if sites is None else sites
    # the table entry's own names too (Mosin Nagant for the search name Mosin-Nagant M91/30)
    names = direct.search_names(gun, origin) + [n for n in (origin.names[:10] if origin else []) if n]
    cands: list[Candidate] = []
    used: list[str] = []
    for domain, info in sites.items():
        rows = match(info.get("rows", []), names)[:MAX_ROWS]
        before = len(cands)
        for row in rows:
            if info.get("kind") == "images":
                cands += [Candidate(u, row["p"], domain, None, None, "poster" if info.get("poster") else "index", title=row["t"], credit=info.get("credit", "")) for u in row.get("i", [])]
            elif fetch is not None:
                page = fetch(row["p"])
                if not isinstance(page, str) or (bl is not None and guard.page_trips(page, bl)):
                    continue
                images, _, title = expand.parse_page(page, row["p"])
                # only the site's own picture folder (Prague Ranger: /upload/), not its logos and flags
                images = [u for u in images if info.get("image_path", "") in u]
                cands += [Candidate(u, row["p"], domain, None, None, "index", title=title or row["t"], credit=info.get("credit", "")) for u in images]
        if len(cands) > before:
            used.append(domain)
    return cands, used
