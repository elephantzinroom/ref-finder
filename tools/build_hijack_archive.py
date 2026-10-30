"""DEVELOPER-ONLY: Web Archive copies of a hijacked domain from BEFORE it turned into spam (H3), written to src/wrf/data/hijack_archive.json.

    python tools/build_hijack_archive.py mosin-nagant.net            # find the last good capture, then index the pages and pictures before it
    python tools/build_hijack_archive.py mosinnagant.net --check     # only report the date range of good / spam captures

1. Front-page captures of the domain are sampled (the Wayback CDX index, public, no key, one request per second or slower) and each is judged by the
   app's own hijack check (wrf/spam.py): the LAST good capture before the first spam one is the cut-off.
2. Every HTML page captured up to the cut-off is read once (the archive's raw copy, `id_`): its title and the pictures it shows that the archive also saved.
3. The app never asks the archive for the list: src/wrf/data/hijack_archive.json ships with releases (like archive_index.json); a run for a matching gun
   pulls the archived copies through the usual filters, credited "Web Archive copy of <domain>".
Politeness: descriptive User-Agent with a project URL placeholder (no personal data), >= 1.2 s between requests, a page limit per run.
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import sys
import time
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wrf import spam  # noqa: E402

OUT = ROOT / "src" / "wrf" / "data" / "hijack_archive.json"
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import _ua  # noqa: E402
UA = _ua.ua("WeaponReferenceFinder-archive-index/0.21", "developer script")
DELAY = 1.2
CDX = "https://web.archive.org/cdx/search/cdx"
IMAGE_MIME = ("image/jpeg", "image/png", "image/jpg")
MIN_IMAGE_BYTES = 8000  # icons, bullets and spacer pictures are smaller


def _get(client: httpx.Client, url: str, **kw):
    time.sleep(DELAY)
    return client.get(url, timeout=120, follow_redirects=True, **kw)


def cdx(client, domain: str, **extra) -> list[list[str]]:
    params = {"url": domain, "matchType": "domain", "output": "json", "fl": "timestamp,original,mimetype,statuscode,length", "limit": "100000", **extra}
    for attempt in range(4):  # the index answers "504 Gateway Time-out" to a big question now and then: wait and ask again (slower each time)
        r = _get(client, CDX, params=params)
        if r.status_code < 500:
            break
        time.sleep(30 * (attempt + 1))
    r.raise_for_status()
    return r.json()[1:]


def front_pages(client, domain: str) -> list[tuple[str, str]]:
    """(timestamp, address) of the domain's front page, about one capture per half year."""
    rows = []
    for host in (domain, "www." + domain):
        r = _get(client, CDX, params={"url": host + "/", "output": "json", "fl": "timestamp,original,statuscode", "filter": "statuscode:200", "collapse": "timestamp:6"})
        if r.status_code == 200:
            rows += [(ts, orig) for ts, orig, _ in r.json()[1:]]
    seen, out = set(), []
    for ts, orig in sorted(rows):
        if ts[:6] not in seen:  # one per month first, thinned below
            seen.add(ts[:6])
            out.append((ts, orig))
    return out[:: max(1, len(out) // 40)] if len(out) > 40 else out


def raw(client, ts: str, url: str) -> str:
    r = _get(client, f"https://web.archive.org/web/{ts}id_/{url}")
    return r.text if r.status_code == 200 else ""


REPLACED = ("just another wordpress site", "domain is for sale", "buy this domain", "this domain may be for sale", "domain parking", "parked free", "under construction")


def bad_reason(html: str, langs, domain: str) -> str | None:
    """Why an archived front page is NOT the original site: shop spam (wrf.spam), or a page that was emptied / replaced by a blank or parked page."""
    why = spam.hijack_reason(html, langs or ["en"], domain)
    if why:
        return why
    text = " ".join(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", html).split())
    low = html.lower()
    if len(text) < 200:
        return f"emptied: only {len(text)} characters of text"
    hit = next((w for w in REPLACED if w in low), None)
    return f"replaced by a blank or parked page ({hit})" if hit else None


def last_good_capture(domain: str, client=None, langs=None, log=print) -> dict:
    """{"first_good", "last_good", "first_bad"} (timestamps, "" when none): judged by wrf.spam on archived front pages. Newly hijacked seeds get this from check_seeds.py."""
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": UA})
    try:
        verdicts = []
        for ts, orig in front_pages(client, domain):
            html = raw(client, ts, orig)
            why = bad_reason(html, langs, domain) if html else None
            verdicts.append((ts, "unreadable" if not html else (why or "ok")))
            log(f"  {ts[:8]} {verdicts[-1][1]}")
        good = [ts for ts, v in verdicts if v == "ok"]
        bad_after = [ts for ts, v in verdicts if v not in ("ok", "unreadable") and (not good or ts > good[0])]
        first_bad = min(bad_after, default="")
        last_good = max((ts for ts in good if not first_bad or ts < first_bad), default="")
        if last_good and first_bad:
            last_good, first_bad = refine(client, domain, last_good, first_bad, langs, log)
        return {"first_good": min(good, default=""), "last_good": last_good, "first_bad": first_bad}
    finally:
        if own:
            client.close()


def refine(client, domain: str, good: str, bad: str, langs, log=print) -> tuple[str, str]:
    """Bisect the captures between a good and a spam one (one capture per day) to the last good capture and the first bad one."""
    caps = []
    for host in (domain, "www." + domain):
        r = _get(client, CDX, params={"url": host + "/", "output": "json", "fl": "timestamp,original", "filter": "statuscode:200", "collapse": "timestamp:8", "from": good[:8], "to": bad[:8]})
        if r.status_code == 200:
            caps += [(ts, orig) for ts, orig in r.json()[1:]]
    caps = sorted(set(caps))
    lo, hi = good, bad
    inside = [c for c in caps if good < c[0] < bad]
    while inside:
        mid = inside[len(inside) // 2]
        html = raw(client, *mid)
        why = bad_reason(html, langs, domain) if html else None
        log(f"  refine {mid[0][:8]} {why or ('ok' if html else 'unreadable')}")
        if not html:
            inside.remove(mid)
            continue
        if why:
            hi, inside = mid[0], [c for c in inside if c[0] < mid[0]]
        else:
            lo, inside = mid[0], [c for c in inside if c[0] > mid[0]]
    return lo, hi


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.imgs, self._in_title = "", [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "img" and a.get("src"):
            self.imgs.append(a["src"])
        elif tag == "a" and (a.get("href") or "").lower().split("?")[0].endswith((".jpg", ".jpeg", ".png")):
            self.imgs.append(a["href"])  # a link to the big picture

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def page_row(ts: str, url: str, html: str, saved_images: set[str]) -> list | None:
    """[timestamp, path, title, [picture paths]] of one archived page, None when it shows no picture the archive saved."""
    p = _Page()
    try:
        p.feed(html)
    except Exception:
        return None
    base = re.sub(r"^https?://web\.archive\.org/web/\d+(?:id_)?/", "", url)
    imgs = []
    for src in p.imgs:
        src = re.sub(r"^(?:https?:)?//web\.archive\.org/web/\d+(?:im_|id_)?/", "", src)
        absolute = urljoin(base if base.startswith("http") else "http://" + base, src)
        key = _key(absolute)
        if key in saved_images and key not in imgs:
            imgs.append(key)
    if not imgs:
        return None
    return [ts, _key(base), " ".join(htmllib.unescape(p.title).split())[:120], imgs]


def _key(url: str) -> str:
    """host-less path of an address (the domain's pages and pictures; www. and :80 forms are the same site)."""
    u = urlparse(url if "//" in url else "http://" + url)
    return (u.path.lstrip("/") + ("?" + u.query if u.query else ""))


def build(domain: str, cutoff: str, limit_pages: int, log=print) -> dict:
    client = httpx.Client(headers={"User-Agent": UA})
    rows = cdx(client, domain, filter=["statuscode:200", "mimetype:text/html"], to=cutoff, collapse="urlkey")  # two smaller questions instead of one big one
    rows += cdx(client, domain, filter=["statuscode:200", "mimetype:image/jpeg"], to=cutoff, collapse="urlkey")
    rows += cdx(client, domain, filter=["statuscode:200", "mimetype:image/png"], to=cutoff, collapse="urlkey")
    html_pages = [(ts, orig) for ts, orig, mime, _, _ in rows if mime.startswith("text/html") and not orig.endswith(("robots.txt",)) and "/.well-known/" not in orig]
    images = {_key(orig): (ts, orig) for ts, orig, mime, _, length in rows if mime in IMAGE_MIME and int(length or 0) >= MIN_IMAGE_BYTES}
    log(f"{domain}: {len(html_pages)} pages and {len(images)} pictures captured up to {cutoff}")
    out = []
    for i, (ts, orig) in enumerate(html_pages[:limit_pages], 1):
        row = page_row(ts, orig, raw(client, ts, orig), set(images))
        if row:
            row[3] = [[k, images[k][0]] for k in row[3]]  # picture path + the timestamp of ITS capture (it may differ from the page's)
            out.append(row)
        if i % 50 == 0:
            log(f"  {i} pages read, {len(out)} with pictures")
    client.close()
    return {"pages": out, "images": sum(len(r[3]) for r in out)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("domain")
    ap.add_argument("--check", action="store_true", help="only find the good / spam date range")
    ap.add_argument("--pages", type=int, default=1200, help="page limit of this run")
    args = ap.parse_args(argv)
    domain = args.domain.lower()
    verdict = last_good_capture(domain)
    print(domain, verdict)
    if args.check or not verdict["last_good"]:
        return 0 if verdict["last_good"] else 1
    result = build(domain, verdict["last_good"], args.pages)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"version": 1, "sites": {}}
    data["sites"][domain] = {"built": date.today().isoformat(), "last_good": verdict["last_good"], "first_bad": verdict["first_bad"], **result}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{domain}: {len(result['pages'])} pages with {result['images']} pictures -> {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
