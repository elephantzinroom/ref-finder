"""Hijacked-domain check for the seeds (and any domain a run is about to query): once per release.

A seed's front page is read once (guard.PageFetcher: robots.txt, 1 s per host, size cap) and run through spam.hijack_reason. The answer is kept in
cache/seed_check.json with the program version, so the first run after a release re-checks every seed it uses and later runs of that release do not.
A hijacked domain is never queried (the run drops its queries and search pages, the blocklist drops its pictures). A page that cannot be read leaves
the domain unchecked: it is tried again next run and never blocked for a network error. tools/check_seeds.py checks ALL seeds and the installer build
runs it, so a hijacked seed stops a release.
"""

from __future__ import annotations

import json
from pathlib import Path

from wrf import guard, spam, version


def region_langs(domain: str, regions: dict) -> list[str] | None:
    """The page languages the domain's region uses (regional seeds only; a global museum or auction house can be in any language)."""
    d = domain.lower()
    for r in regions.get("regions", {}).values():
        if any(s.get("domain", "").lower() == d for s in r.get("seeds", [])):
            return list(r.get("langs") or []) or None
    return None


def _load(path: Path, ver: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") == ver and isinstance(data.get("checked"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": ver, "checked": {}}


def vet(domains, regions: dict, path: Path, fetch=None, *, force: bool = False, ver: str | None = None) -> dict[str, str]:
    """{domain: reason} of the hijacked ones among `domains`. Domains already checked for this release come from the cache (unless `force`)."""
    ver = ver or version.version()
    data = _load(path, ver)
    todo = [d for d in dict.fromkeys(domains) if force or d not in data["checked"]]
    fetch = fetch or guard.PageFetcher()

    def check(domain: str) -> tuple[str, str | None]:
        html = fetch(f"https://{domain}/")
        if html is guard.DISALLOWED:
            return domain, "ok"  # robots.txt forbids the front page: nothing to read, nothing to doubt
        if html is None:
            return domain, None  # unreadable: tried again next run
        return domain, spam.hijack_reason(html, region_langs(domain, regions), domain) or "ok"

    if len(todo) > 1:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(6, len(todo))) as pool:
            results = list(pool.map(check, todo))
    else:
        results = [check(d) for d in todo]
    for domain, verdict in results:
        if verdict is not None:
            data["checked"][domain] = verdict
    if results:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
        except OSError:
            pass
    return {d: data["checked"][d] for d in dict.fromkeys(domains) if data["checked"].get(d, "ok").startswith("hijacked")}


def all_seed_domains(regions: dict) -> list[str]:
    """Every verified seed of every region and every global seed (the first address of each)."""
    out = [s["domain"] for r in regions.get("regions", {}).values() for s in r.get("seeds", []) if s.get("verified")]
    out += [g["domain"] for g in regions.get("global_seeds", []) if g.get("verified")]
    from wrf import extra_sites, site_index  # the sites of Batches 16 / 17 (extra_sites.toml, site_indexes.json) are checked like the others

    out += extra_sites.domains() + site_index.domains()
    from wrf import source_sites  # (2026-11-16) the readable source sites (the SearXNG-only ones answer "blocked" to programs: nothing to read)

    out += source_sites.domains("main")
    return list(dict.fromkeys(out))
