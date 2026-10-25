"""DEVELOPER-ONLY: build src/wrf/data/patent_index.json, the offline index the app's "Include patent drawings" option reads (E3). Never shipped as code.

    python tools/build_patent_index.py --term glock --minutes 20        # one term from tools/patent_seeds.toml (resumable)
    python tools/build_patent_index.py --all --minutes 90               # every term, the ones with the most guns first
    python tools/build_patent_index.py --discover US4539889A            # who cites / is cited by a patent: maker names and numbers for the seed file

What it may use (checked 2026-10-25, docs/DECISIONS.md E3): ONLY Google Patents pages by number (patents.google.com/patent/<number>/en): robots.txt
allows /patent/ and disallows the search pages, and Google's terms forbid automated access only against a site's robots.txt. Not used: USPTO PPUBS
(its terms say the site is not for bulk downloads), DEPATISnet (robots.txt Disallow: /), Espacenet (needs a key for automated use).
Politeness: the app's page fetcher (robots.txt first, descriptive User-Agent without any personal data), 2 s between requests, a time limit per run,
every page parsed once and kept in cache/patents/ so a stopped run continues where it stopped.

How a term is built: start at its seed patents; a patent is RELEVANT when it has a small-arms class (F41A / F41C / F41B) AND the term shows in its
assignee or inventors, or a model name in its title; from relevant patents the cited and citing patents are followed (depth 3, 200 patents per term),
but only rows whose assignee already shows the term are fetched (the "same applicant" step: the site's own search cannot be used).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import tomllib
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wrf import config, guard, patents_page as pp  # noqa: E402

SEEDS = ROOT / "tools" / "patent_seeds.toml"
INDEX = ROOT / "src" / "wrf" / "data" / "patent_index.json"
CACHE = ROOT / "cache" / "patents"
DELAY = 2.0  # seconds between two requests to Google Patents (the plan asks for at least 2)
MAX_DEPTH, MAX_PER_TERM = 3, 200
MAX_PAGE = 4_000_000  # a patent page is 0.5-1 MB of HTML


def fetcher() -> guard.PageFetcher:
    return guard.PageFetcher(delay=DELAY, max_bytes=MAX_PAGE, skip_over=None)


def load_page(number: str, fetch, deadline: float) -> pp.Patent | None:
    """The parsed patent: from the cache, else one polite request (None when the page is not usable or the time is up)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{number}.json"
    if path.is_file():
        try:
            return pp.Patent.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, TypeError, KeyError):
            pass
    if time.time() > deadline:
        return None
    html = fetch(pp.BASE.format(number=number))
    patent = pp.parse_page(html) if isinstance(html, str) else None
    if patent is not None:
        path.write_text(json.dumps(patent.as_dict(), ensure_ascii=False), encoding="utf-8")
    return patent


def build_term(term: dict, fetch, deadline: float, log=print) -> dict:
    match, models = term["match"], term.get("models", [])
    queue = deque((n, 0) for n in term["seeds"])
    seen, found = set(term["seeds"]), []
    fetched = 0
    while queue and len(found) < MAX_PER_TERM and time.time() < deadline:
        number, depth = queue.popleft()
        p = load_page(number, fetch, deadline)
        fetched += 1
        if p is None:
            log(f"  {number}: not read")
            continue
        if not pp.is_relevant(p, match, models):
            log(f"  {number}: not relevant ({p.assignee or '-'}; {', '.join(p.inventors[:2])}; {p.cpc[:2]})")
            continue
        found.append(p)
        if depth < MAX_DEPTH:
            for ref in p.cited + p.citing:
                if ref.number not in seen and pp.mentions(ref.assignee, match):
                    seen.add(ref.number)
                    queue.append((ref.number, depth + 1))
    log(f"{term['key']}: {len(found)} relevant of {fetched} patents looked at ({len(queue)} left in the queue)")
    return {"names": term["names"], "patents": [slim(p) for p in sorted(found, key=lambda p: (p.year, p.number))]}


def slim(p: pp.Patent) -> dict:
    return {"number": p.number, "title": p.title, "assignee": p.assignee, "inventors": p.inventors, "year": p.year, "cpc": p.cpc[:8], "drawings": p.drawings}


def discover(number: str, fetch) -> None:
    p = load_page(number, fetch, time.time() + 120)
    if p is None:
        print("page not read")
        return
    groups: dict[str, list[str]] = {}
    for ref in p.cited + p.citing:
        groups.setdefault(ref.assignee or "?", []).append(ref.number)
    for name, nums in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:60]:
        print(f"{len(nums):3d}  {name}  {nums[:4]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--term")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--minutes", type=float, default=30.0, help="time limit of this run (the next run continues from the cache)")
    ap.add_argument("--discover", metavar="NUMBER")
    args = ap.parse_args(argv)
    fetch = fetcher()
    if args.discover:
        discover(args.discover, fetch)
        return 0
    terms = tomllib.loads(SEEDS.read_text(encoding="utf-8"))["term"]
    chosen = terms if args.all else [t for t in terms if t["key"] == args.term]
    if not chosen:
        print("no such term; use --term KEY or --all")
        return 2
    index = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.is_file() else {"about": "", "terms": {}}
    deadline = time.time() + args.minutes * 60
    for term in chosen:
        if time.time() > deadline:
            print("time limit reached; run again to continue (the cache keeps every page already read)")
            break
        index["terms"][term["key"]] = build_term(term, fetch, deadline)
        index["about"] = "patent index (E3): small-arms patents per maker / gun, from Google Patents pages by number; built by tools/build_patent_index.py on " + time.strftime("%Y-%m-%d")
        INDEX.parent.mkdir(parents=True, exist_ok=True)
        INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: len(v["patents"]) for k, v in index["terms"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
