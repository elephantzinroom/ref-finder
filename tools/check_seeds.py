"""DEVELOPER-ONLY: check every seed (regional and global) for a hijacked domain and print a table; run before each release (the installer build runs it).

    python tools/check_seeds.py                # the table
    python tools/check_seeds.py --fail         # exit code 1 when a seed is hijacked (the installer build uses this)

One front page per seed, polite (robots.txt, 1 s per host), the same rules as the app (wrf/spam.py). Writes nothing but the cache of this release
(cache/seed_check.json), so the app's first run does not repeat the work.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wrf import config, origin, paths, seedcheck  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # (2026-12-16) a hijack reason in Cyrillic crashed the table on a Windows console
    regions = origin.load_regions()
    domains = seedcheck.all_seed_domains(regions)
    path = paths.cache_dir() / "seed_check.json"
    bad = seedcheck.vet(domains, regions, path, force=True)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"checked": {}}
    for d in domains:
        print(f"{d:34} {data['checked'].get(d, 'unreadable (tried again next run)')}")
    print(f"\n{len(domains)} seeds, {len(bad)} hijacked")
    if bad:  # H3: when did each one turn bad? (Web Archive captures judged by the same check; its old pages can be indexed with tools/build_hijack_archive.py)
        from build_hijack_archive import last_good_capture

        for domain in bad:
            when = last_good_capture(domain, log=lambda m: None)
            print(f"  {domain}: last good capture {when['last_good'] or 'none found'}, first spam capture {when['first_bad'] or 'none found'}"
                  + (f"  -> python tools/build_hijack_archive.py {domain}" if when["last_good"] else ""))
    return 1 if bad and "--fail" in sys.argv else 0


if __name__ == "__main__":
    raise SystemExit(main())
