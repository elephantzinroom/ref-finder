"""The "Include patent drawings" option (E3): drawing sheets of patents of the gun's maker, in their own board section "Patents".

src/wrf/data/patent_index.json is built offline by tools/build_patent_index.py (developer-only; Google Patents pages by number). At run time nothing
is searched: the typed gun and its maker are matched against the index's names, a few patents spread over the years are chosen and ONLY their drawing
sheets are downloaded (patentimages.storage.googleapis.com, the files the patent pages themselves show), politely like any other picture. Each sheet
carries the patent's number, title, applicant, year and address as its note on the board and in sources.csv.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf import checks, download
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


def candidates(gun: str, maker: str = "", *, terms: dict | None = None) -> list[Candidate]:
    """The drawing sheets to download for this gun (empty when its maker is not in the index)."""
    terms = load() if terms is None else terms
    pool: list[dict] = []
    for key in terms_for(gun, maker, terms):
        pool += terms[key]["patents"]
    out = []
    for p in choose(list({q["number"]: q for q in pool}.values())):
        who = p.get("assignee") if p.get("assignee") and p["assignee"] != "Individual" else ", ".join(p.get("inventors", [])[:2])
        title = f"{p['number']}: {p.get('title', '')} ({who}{', ' if who else ''}{p.get('year') or ''})".replace(" ()", "")
        for url in p["drawings"][:MAX_SHEETS]:
            out.append(Candidate(url, f"https://patents.google.com/patent/{p['number']}/en", "patents.google.com", None, None, SOURCE,
                                 title=title, licence=licence_of(p["number"])))
    return out


def drawing_records(gun: str, maker: str, images_dir: Path, report, download_kwargs: dict | None = None, progress=lambda m: None) -> list[ImageRecord]:
    """Download the drawing sheets and check them (a size floor of MIN_SIDE; line drawings are never 'blurry'). Sets the report's patent line."""
    cands = candidates(gun, maker)
    if not cands:
        report.patent_note = "Patent drawings: no patents of this maker are in the app's index."
        return []
    progress(f"downloading {len(cands)} patent drawings")
    results = download.fetch_all(cands, images_dir, **(download_kwargs or {}))
    records = download.to_records(results)
    kept, _ = checks.basic(records, MIN_SIDE, keep_blurry=True)
    for r in kept:
        r.scores.blurry = False
    count = len({r.candidate.page_url for r in kept})
    report.patent_note = f"Patent drawings: {len(kept)} sheets of {count} patents (Google Patents, from the app's index)." if kept else "Patent drawings: none could be downloaded."
    return kept
