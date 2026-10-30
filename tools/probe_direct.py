"""DEVELOPER-ONLY: test one site's own search page the way the app would read it (the same code: wrf.direct.run, robots.txt and delays honoured).

    python tools/probe_direct.py <domain> "<search template with {q}>" "<gun name>" [--sizes N]

Prints: robots.txt answer for the search page, the hijack check of the front page, the item pages followed, the pictures found and (first N pictures, the
first 300 KB each) their pixel sizes. A site passes only when it returns real gun pictures of about 1200 px or more with no login / script wall.
Nothing here is part of the app. Polite: one fetch per second per host or the site's Crawl-delay; the User-Agent is config.USER_AGENT.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from urllib.parse import quote_plus

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import blocklist, config, direct, expand, guard, origin, spam  # noqa: E402


def sizes(urls: list[str], n: int) -> list[tuple[int, int]]:
    from PIL import Image

    out = []
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=20, follow_redirects=True) as c:
        for u in urls[:n]:
            try:
                with c.stream("GET", u) as r:
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > 300_000:
                            break
                out.append(Image.open(io.BytesIO(data)).size)
            except Exception as e:  # a picture that cannot be read is a finding too
                out.append((0, 0))
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(sys.argv[sys.argv.index("--sizes") + 1]) if "--sizes" in sys.argv else 6
    if "--sizes" in sys.argv:
        args = [a for a in args if a != str(n)]
    domain, template, gun = args[0], args[1], args[2]
    fetch = guard.PageFetcher(max_bytes=expand.PAGE_BYTES)
    print("search page allowed by robots.txt:", fetch.allowed(template.format(q=quote_plus(gun))))
    front = fetch(f"https://{domain}/")
    print("front page:", "unreadable" if not isinstance(front, str) else f"{len(front)} bytes, hijack check: {spam.hijack_reason(front, None, domain)}")
    bl = blocklist.load()
    o = origin.lookup(gun)
    cands, used = direct.run(gun, o, fetch, bl, sites={domain: template}, max_items=6)
    pages = sorted({c.page_url for c in cands})
    print(f"{len(pages)} item pages, {len(cands)} pictures, used={used}")
    for p in pages[:8]:
        print("  page", p)
    imgs = [c.image_url for c in cands]
    for u, s in zip(imgs[:n], sizes(imgs, n)):
        print("  pic", s, u[:110])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
