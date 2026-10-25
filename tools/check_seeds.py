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

from wrf import config, origin, paths, seedcheck  # noqa: E402


def main() -> int:
    regions = origin.load_regions()
    domains = seedcheck.all_seed_domains(regions)
    path = paths.cache_dir() / "seed_check.json"
    bad = seedcheck.vet(domains, regions, path, force=True)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"checked": {}}
    for d in domains:
        print(f"{d:34} {data['checked'].get(d, 'unreadable (tried again next run)')}")
    print(f"\n{len(domains)} seeds, {len(bad)} hijacked")
    return 1 if bad and "--fail" in sys.argv else 0


if __name__ == "__main__":
    raise SystemExit(main())
