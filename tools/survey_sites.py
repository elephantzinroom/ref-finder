"""DEVELOPER-ONLY: one polite attempt per site, for the source surveys (G1, G3, G4 in docs/SOURCE_CANDIDATES.md).

    python tools/survey_sites.py <list.json> <out.json>

list.json: [{"name": "forum.guns.ru", "url": "https://forum.guns.ru/", "group": "forums"}, ...]
Per site: robots.txt first (our User-Agent decides; a Disallow for the page stops the visit), then ONE page (timeout 15 s, at most 1.5 MB) and at
most 3 of its pictures (the first 300 KB each, enough for the size), 5 s between sites. An honest User-Agent with a project URL placeholder, no
cookies, no login, no workaround: a 403 / 429 / timeout / captcha page is the answer and is written down as such. Nothing here is part of the app.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
from html import unescape
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import config  # noqa: E402

UA = config.USER_AGENT
GAP = 5.0
PAGE_BYTES = 1_500_000
IMG_BYTES = 300_000
SKIP = re.compile(r"(logo|icon|sprite|avatar|banner|pixel|blank|spacer|\.svg|\.gif|1x1|button|emoji|flag)", re.IGNORECASE)
IMG = re.compile(r'(?:<img[^>]+?(?:data-src|src)=["\']([^"\']+)["\']|<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\'])', re.IGNORECASE)
CAPTCHA = re.compile(r"(captcha|are you a robot|access denied|enable javascript|checking your browser|cf-browser-verification|just a moment)", re.IGNORECASE)


def robots(client: httpx.Client, url: str) -> tuple[str, bool | None, float | None]:
    """(status text, may we fetch `url`, crawl-delay)."""
    root = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    try:
        r = client.get(root + "/robots.txt", timeout=15)
    except httpx.HTTPError as exc:
        return f"robots.txt: {type(exc).__name__}", None, None
    if r.status_code != 200:
        return f"robots.txt: HTTP {r.status_code}", True if r.status_code in (404, 410) else None, None
    rp = robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    delay = rp.crawl_delay(UA) or rp.crawl_delay("*")
    return "robots.txt: ok", rp.can_fetch(UA, url), float(delay) if delay else None


def image_size(client: httpx.Client, url: str) -> tuple[int, int] | None:
    from PIL import Image, ImageFile

    ImageFile.LOAD_TRUNCATED_IMAGES = True
    try:
        with client.stream("GET", url, timeout=15) as r:
            if r.status_code != 200:
                return None
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) >= IMG_BYTES:
                    break
        with Image.open(io.BytesIO(bytes(body))) as im:
            return im.size
    except Exception:
        return None


def visit(client: httpx.Client, site: dict) -> dict:
    url = site["url"]
    row = {"name": site["name"], "group": site.get("group", ""), "url": url, "status": "", "robots": "", "delay": None, "images": [], "note": ""}
    row["robots"], allowed, row["delay"] = robots(client, url)
    if allowed is False:
        row["status"] = "robots.txt disallows the page"
        return row
    try:
        with client.stream("GET", url, timeout=15) as r:
            code = r.status_code
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) >= PAGE_BYTES:
                    break
            final = str(r.url)
    except httpx.TimeoutException:
        row["status"] = "timeout"
        return row
    except httpx.HTTPError as exc:
        row["status"] = f"error {type(exc).__name__}"
        return row
    text = body.decode("utf-8", errors="replace")
    if code in (403, 429, 503) or (code == 200 and CAPTCHA.search(text[:6000]) and len(text) < 20000):
        row["status"] = f"refused HTTP {code}" if code != 200 else "bot-check page"
        return row
    if code != 200:
        row["status"] = f"HTTP {code}"
        return row
    row["status"] = "works"
    row["note"] = (re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL) or [None, ""])[1].strip()[:90]
    row["note"] = " ".join(unescape(row["note"]).split())
    urls = []
    for m in IMG.finditer(text):
        u = urljoin(final, unescape(m.group(1) or m.group(2) or ""))
        if u.startswith("http") and not SKIP.search(u) and u not in urls:
            urls.append(u)
    if not urls:
        row["note"] += " | no <img> in the HTML (likely built by JavaScript)"
    for u in urls[:3]:
        time.sleep(1.0)
        row["images"].append({"url": u[:140], "size": image_size(client, u)})
    return row


def main() -> int:
    sites = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = []
    with httpx.Client(headers={"User-Agent": UA, "Accept-Language": "en"}, follow_redirects=True) as client:
        for i, site in enumerate(sites):
            if i:
                time.sleep(GAP)
            row = visit(client, site)
            out.append(row)
            sizes = [f"{w}x{h}" for im in row["images"] if im["size"] for w, h in [im["size"]]]
            print(f"{row['name']:<34} {row['status']:<28} {row['robots']:<22} {','.join(sizes)}", flush=True)
            Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
