"""Pages and pictures of a HIJACKED domain as the Web Archive saved them before it turned into spam (H3).

A domain such as mosin-nagant.net is blocked at run time (regions.toml [blocked.hijacked]: it now serves fashion spam). Its old pages were good
reference material, and the archive still has them. tools/build_hijack_archive.py (developer-only, public Web Archive CDX index, no key) finds the last
good capture with the app's own hijack check and writes data/hijack_archive.json: for every archived page up to that date its title and the pictures
it shows that the archive saved too. At run time nothing is asked of the archive's index: the typed gun's names are matched against the page titles and
paths, and the pictures of the matching pages become candidates that go through the usual filters. Credit in sources.csv: "Web Archive copy of <domain>".
"""

from __future__ import annotations

from wrf import config

import json
import re
from functools import lru_cache
from pathlib import Path

from wrf.models import Candidate
from wrf.origin import Origin, normalise

INDEX = Path(__file__).parent / "data" / "hijack_archive.json"
MIN_NAME = config.HIJACK_ARCHIVE_MIN_NAME
MAX_PICTURES = config.HIJACK_ARCHIVE_MAX_PICTURES


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8")).get("sites", {})
    except (OSError, ValueError):
        return {}


def names_for(gun: str, origin: Origin | None) -> list[list[str]]:
    """The words of every name the gun is known by (typed name, local names, variants), each as a list of normalised tokens."""
    raw = [gun] + (list(origin.labels.values()) + list(origin.variants) if origin else [])
    out = []
    for name in dict.fromkeys(normalise(n) for n in raw):
        tokens = name.split()
        if tokens and (len(name) >= MIN_NAME and (len(tokens) > 1 or len(name) >= 8) or any(ch.isdigit() for ch in name) and len(name) >= MIN_NAME):
            out.append(tokens)
    return out


def page_matches(title: str, path: str, names: list[list[str]]) -> bool:
    hay = f" {normalise(title)} {normalise(re.sub(r'[/._?=&-]+', ' ', path))} "
    return any(all(f" {t} " in hay for t in tokens) for tokens in names)


def gallery(gun: str, origin: Origin | None = None, *, sites: dict | None = None, limit: int = MAX_PICTURES) -> list[Candidate]:
    """Candidates (archived copies of pictures of matching pages) for the gun from every indexed hijacked site; empty when nothing matches."""
    sites = load() if sites is None else sites
    names = names_for(gun, origin)
    out: list[Candidate] = []
    if not names:
        return out
    seen: set[str] = set()
    for domain, info in sites.items():
        for ts, path, title, images in info.get("pages", []):
            if len(out) >= limit:
                return out
            if not page_matches(title, path, names):
                continue
            page = f"https://web.archive.org/web/{ts}/http://www.{domain}/{path}"
            for key, image_ts in images:
                if key in seen:
                    continue
                seen.add(key)
                live = f"https://web.archive.org/web/{image_ts}id_/http://www.{domain}/{key}"
                bare = f"https://web.archive.org/web/{image_ts}id_/http://{domain}/{key}"  # the site was also reached without www.
                out.append(Candidate(live, page, "web.archive.org", None, None, "hijack-archive", title=title or gun, fallback_url=bare,
                                     licence=f"Web Archive copy of {domain} (captured {ts[:4]}-{ts[4:6]}-{ts[6:8]}, before the domain was taken over); the picture belongs to its owner"))
                if len(out) >= limit:
                    break
    return out
