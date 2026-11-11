"""The "Include patent drawings" option (E3): drawing sheets of patents of the gun's maker, in their own board section "Patents".

src/wrf/data/patent_index.json is built offline by tools/build_patent_index.py (developer-only; Google Patents pages by number). At run time nothing
is searched: the typed gun's names are matched against the GUN FAMILIES of the index (R15: every patent carries the families it is for, "for": ["glock"]; a
maker alone is never enough: Colt patents are not shown on an AR-15 board unless they are tagged AR-15), a few patents spread over the years are chosen and ONLY their drawing
sheets are downloaded (patentimages.storage.googleapis.com, the files the patent pages themselves show), politely like any other picture. Each sheet
carries the patent's number, title, applicant, year and address as its note on the board and in sources.csv.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf import checks, download, runfiles, source_flags
from wrf.models import Candidate, ImageRecord
from wrf.origin import normalise

INDEX = Path(__file__).parent / "data" / "patent_index.json"
MAX_PATENTS = 8  # patents per board
MAX_SHEETS = 4  # drawing sheets per patent (the first ones show the whole gun)
MIN_SIDE = 600  # a drawing sheet is smaller than a photo: the usual 1200 px floor does not apply
SOURCE = "patent"


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8")).get("terms", {})
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def load_families() -> dict:
    """{family key: {"term": maker term, "names": [names of the gun that count]}} of the index (R15)."""
    try:
        return json.loads(INDEX.read_text(encoding="utf-8")).get("families", {})
    except (OSError, ValueError):
        return {}


def families_for(names: list[str], families: dict | None = None) -> list[str]:
    """The families whose names are whole words of one of the gun's names (the typed text, the search name, the table's names)."""
    families = load_families() if families is None else families
    hay = " " + " | ".join(normalise(n) for n in names if n) + " "
    return [key for key, f in families.items() if any(f" {normalise(n)} " in hay for n in f.get("names", []) if normalise(n))]


def terms_for(gun: str, maker: str = "", terms: dict | None = None) -> list[str]:
    """The index terms (makers / gun families) whose names are whole words of the typed gun or of its maker."""
    terms = load() if terms is None else terms
    hay = f" {normalise(gun)} {normalise(maker)} "
    return [key for key, t in terms.items() if any(f" {normalise(n)} " in hay for n in t.get("names", []) if normalise(n))]


def _kind(number: str) -> str:
    return re.match(r"[A-Z]{2}", number).group(0) if re.match(r"[A-Z]{2}", number) else ""


def licence_of(number: str) -> str:
    if _kind(number) == "US":
        return "US patent drawing (patent documents are not copyright-restricted, USPTO terms); via Google Patents"
    return f"{_kind(number) or 'Patent'} patent drawing, published by the patent office; via Google Patents"


def choose(patents: list[dict], limit: int = MAX_PATENTS) -> list[dict]:
    """Patents spread over the years (first, last and evenly between), only those that have drawing sheets."""
    have = sorted((p for p in patents if p.get("drawings")), key=lambda p: (p.get("year") or 0, p["number"]))
    if len(have) <= limit:
        return have
    step = (len(have) - 1) / (limit - 1)
    return [have[round(i * step)] for i in range(limit)]


def candidates(gun: str, maker: str = "", *, terms: dict | None = None, families: dict | None = None, names: tuple[str, ...] = ()) -> list[Candidate]:
    """The drawing sheets to download for this gun: only patents tagged for one of its families (empty when none is: `maker` is not used any more, R15)."""
    terms = load() if terms is None else terms
    keys = set(families_for([gun, *names], families))
    pool: list[dict] = [p for t in terms.values() for p in t.get("patents", []) if keys & set(p.get("for", []))]
    out = []
    for p in choose(list({q["number"]: q for q in pool}.values())):
        who = p.get("assignee") if p.get("assignee") and p["assignee"] != "Individual" else ", ".join(p.get("inventors", [])[:2])
        title = f"{p['number']}: {p.get('title', '')} ({who}{', ' if who else ''}{p.get('year') or ''})".replace(" ()", "")
        for url in p["drawings"][:MAX_SHEETS]:
            out.append(Candidate(url, f"https://patents.google.com/patent/{p['number']}/en", "patents.google.com", None, None, SOURCE,
                                 title=title, licence=licence_of(p["number"])))
    return out


def write_log(board: dict, out_dir: Path, stem: str | None = None) -> Path | None:
    """patents.html (R4): one entry per patent on the board: number, full title, applicant, year and the link. The board's notes carry only the cleaned title. None when there is none."""
    from html import escape

    from wrf.pur_notes import parse_patent

    seen: dict[str, tuple] = {}
    for rec in board.get("patents", []):
        c = rec.candidate
        if c.page_url and c.page_url not in seen:
            seen[c.page_url] = parse_patent(c.title)
    if not seen:
        return None
    items = "".join(f'<li><b>{escape(num)}</b> {escape(title)}<br>{escape(who)}<br><a href="{escape(url)}">{escape(url)}</a></li>' for url, (num, title, who) in seen.items())
    html = ('<!doctype html><html><head><meta charset="utf-8"><title>Patents</title><style>body{font-family:Segoe UI,Arial,sans-serif;max-width:60em;margin:2em auto;line-height:1.5}li{margin:1em 0}</style></head>'
            f"<body><h1>Patents ({len(seen)})</h1><p>Patent drawings from Google Patents; the board shows only the cleaned title under the first sheet of each patent.</p><ul>{items}</ul></body></html>")
    path = out_dir / runfiles.name(stem, "patents")
    path.write_text(html, encoding="utf-8")
    return path


def live_candidates(found) -> list[Candidate]:
    """The drawing sheets of the patents found at run time (patents_live.find)."""
    out = []
    for p in found.patents:
        who = p.assignee if p.assignee and p.assignee != "Individual" else ", ".join(p.inventors[:2])
        title = f"{p.number}: {p.title} ({who}{', ' if who else ''}{p.year or ''})".replace(" ()", "")
        for url in p.drawings[:MAX_SHEETS]:
            out.append(Candidate(url, p.url, "patents.google.com", None, None, SOURCE, title=title, licence=licence_of(p.number)))
    return out


def drawing_records(gun: str, maker: str, images_dir: Path, report, download_kwargs: dict | None = None, progress=lambda m: None, names: tuple[str, ...] = (),
                    provider=None, fetch=None, attachment: bool = False, live_name: str = "") -> list[ImageRecord]:
    """Download the drawing sheets and check them (a size floor of MIN_SIDE; line drawings are never 'blurry'). Sets the report's patent line: always one line, how many were found or why none.
    The app's index (developer-built) and, when a provider and a page fetcher are given and the flag `patents_live` is on, the patent pages the search engines name (patents_live.py)."""
    cands = candidates(gun, maker, names=names)
    index_patents = len({c.page_url for c in cands})
    live = None
    if provider is not None and fetch is not None and source_flags.enabled("patents_live") and getattr(provider, "name", "") != "fixtures":
        from wrf import patents_live

        live = patents_live.find(provider, fetch, live_name or gun, maker, attachment=attachment, progress=progress)
        have = {c.page_url for c in cands}
        cands += [c for c in live_candidates(live) if c.page_url not in have]
    if not cands:
        report.patent_note = live.note if live is not None else "Patents: none for this gun in the app's list (the live patent search runs only with the web search)."
        return []
    progress(f"downloading {len(cands)} patent drawings")
    results = download.fetch_all(cands, images_dir, **(download_kwargs or {}))
    records = download.to_records(results)
    kept, _ = checks.basic(records, MIN_SIDE, keep_blurry=True)
    for r in kept:
        r.scores.blurry = False
    count = len({r.candidate.page_url for r in kept})
    if kept:
        live_n = max(0, len({c.page_url for c in cands}) - index_patents)
        report.patent_note = (f"Patents: {count} found ({len(kept)} drawing sheets" + (f"; {index_patents} from the app's list" if index_patents else "")
                              + (f"; {live_n} found by search" if live is not None and live_n else "") + "; Google Patents).")
    else:
        report.patent_note = "Patents: found, but no drawing could be downloaded."
    return kept
