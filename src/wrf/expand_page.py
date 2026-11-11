"""Reading one web page for page expansion: the picture addresses on it, the next page of a thread, its title. Pictures inside related /
similar / recommended / sidebar blocks are left out. Used by expand.py, which re-exports every name here."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from wrf import config, fullsize

PER_PAGE = 60  # candidates taken from one page

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")

_LAZY = ("data-src", "data-original", "data-lazy-src", "data-url", "data-full", "data-large",
         "data-zoom-image", "data-lb-src", "data-image", "data-full-url", "data-hi-res-src")

_JUNK = re.compile(
    r"avatar|emoji|emoticon|smilie|icon|logo|sprite|banner|badge|favicon|spacer|blank\.|loader|"
    r"placeholder|gravatar|captcha|/ads?/|advert|/flags?/|/rank|/badges?/|pixel|tracking|1x1|"
    r"facebook\.com/tr(?:[/?]|$)|doubleclick|google-analytics|googletagmanager|dropdown|chevron|caret|hamburger|spinner|(?<![a-z])arrow[-_]?(?:down|up|left|right)",
    re.IGNORECASE,
)

# Blocks that are not the page's own gallery: related / similar / recommended / other listings, sidebars, menus, footers, comments ...
# Pictures inside them belong to OTHER guns (an auction lot page lists a dozen unrelated lots), so they are not collected.
_SKIP_BLOCK = re.compile(
    r"related|similar|recommend|also[-_ ]?(viewed|bought|like|seen)|you[-_ ]?(may|might)|more[-_ ]?(from|like|items|products)|"
    r"other[-_ ]?(listings|items|products|lots|guns|offers|auctions)|suggest|upsell|cross[-_ ]?sell|sidebar|widget|footer|"
    r"navigation|(^|[-_ ])nav([-_ ]|$)|menu|comment|advert|promo|recently|popular|trending|latest[-_ ]|top[-_ ]?(sellers|rated)|"
    r"you[-_ ]?viewed|history|newsletter|breadcrumb|(^|[-_ ])ads?([-_ ]|$)|adsbygoogle|sponsor|banner|partner|(^|[-_ ])ad[-_ ]?(box|unit|slot|container|wrap)",
    re.IGNORECASE,
)

# 0.20.6: when a page has an article (an <article> element or a content-body class), only pictures INSIDE it are taken: never the sidebar, the ad boxes or the other
# items around it (the Canik ad on tacretailer.com). A page without such a block is read as before.
_BODY_BLOCK = re.compile(r"entry[-_]content|post[-_]content|article[-_]?(body|content|text)|post[-_]body|single[-_]content|content[-_]body|story[-_]body|td-post-content|node__content", re.I)
_HAS_BODY = re.compile(r"<article\b|(?:class|id)\s*=\s*[\"'][^\"']*(?:entry[-_]content|post[-_]content|article[-_]?(?:body|content|text)|post[-_]body|single[-_]content|content[-_]body|story[-_]body|td-post-content|node__content)", re.I)

_SKIP_TAGS = {"aside", "nav", "footer", "header"}

_VOID_TAGS = {"img", "br", "hr", "input", "meta", "link", "source", "area", "base", "col", "embed", "param", "track", "wbr"}

_NEXT_TEXT = {"next", "next page", "next »", "›", "»", "→", ">", "следующая", "далее", "вперед", "weiter",
              "další", "dalsi", "dalej", "następna", "nastepna"}

_HALF_SCHEME = re.compile(r"^https?:/(?!/)", re.I)


def join_url(base_url: str, raw: str) -> str:
    """(0.26) urljoin, but a link written "http:/images/a.jpg" (one slash: gunszip.org) is the site's own path /images/a.jpg, and a base without a scheme gets https."""
    raw = raw.strip()
    if _HALF_SCHEME.match(raw):
        raw = raw.split(":", 1)[1]
    if base_url and "://" not in base_url:
        base_url = "https://" + base_url.lstrip("/")
    return urljoin(base_url, raw)


def is_image_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(IMAGE_EXT)

def largest_srcset(value: str) -> str:
    """The URL with the biggest width/density descriptor in a srcset attribute ("" if none)."""
    best, best_size = "", -1.0
    for part in value.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        size = 1.0
        if len(bits) > 1:
            try:
                size = float(bits[1].rstrip("wx"))
            except ValueError:
                pass
        if size > best_size:
            best, best_size = bits[0], size
    return best

class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.base = ""  # <base href>: every relative address of the page is read against it (0.28)
        self.images: list[str] = []
        self.next: str | None = None
        self._in_title = False
        self._a_href = ""  # href of the enclosing <a> when it points to an image file
        self._a_next = ""
        self._a_any = ""  # href of the enclosing <a>, whatever it points to
        self._a_text = ""
        self._stack: list[tuple[str, bool, bool]] = []  # open elements: (tag, a skipped block, the article body)
        self.body_only = False  # the page has an article body: only its pictures count (set by parse_page)
        self._in_body = 0
        self._skip = 0  # how many skipped blocks we are inside
        self.skipped = 0  # pictures left out because they sat inside such a block
        self.alts: dict[str, str] = {}  # picture address as found -> its alt / title attribute and its <figcaption>
        self._cap = False
        self._cap_text = ""

    def _add(self, url: str, meta: bool = False, alt: str = "") -> None:
        if url and not url.startswith("data:"):
            if self._skip or (self.body_only and not meta and not self._in_body):
                self.skipped += 1
            else:
                self.images.append(url.strip())
                if alt.strip():
                    self.alts[url.strip()] = " ".join(alt.split())

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag not in _VOID_TAGS:
            bad = config.GUN_RULES and tag in _SKIP_TAGS or config.GUN_RULES and bool(_SKIP_BLOCK.search(" ".join((a.get("class", ""), a.get("id", ""), a.get("aria-label", "")))))
            body = bool(config.GUN_RULES) and (tag == "article" or bool(_BODY_BLOCK.search(" ".join((a.get("class", ""), a.get("id", ""))))))
            self._stack.append((tag, bad, body))
            self._skip += bad
            self._in_body += body
        if tag == "base" and a.get("href") and not self.base:
            self.base = a["href"].strip()
        if tag == "figcaption":
            self._cap, self._cap_text = True, ""
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "og:image:url"):
            self._add(a.get("content", ""), meta=True)
        elif tag == "link" and "next" in a.get("rel", "").lower().split() and a.get("href"):
            self.next = self.next or a["href"]
        elif tag == "a":
            href = a.get("href", "")
            self._a_href = href if is_image_url(href) else ""
            self._a_next = href if "next" in a.get("rel", "").lower().split() else ""
            self._a_any = href
            self._a_text = ""
            if self._a_href:
                self._add(href)
            if self._a_next:
                self.next = self.next or self._a_next
        elif tag == "img":
            if self._a_href:  # a link to the full-size file is already taken; the <img> is its thumbnail
                return
            big = largest_srcset(a.get("srcset", "") or a.get("data-srcset", ""))
            self._add(big or next((a[k] for k in _LAZY if a.get(k)), "") or a.get("src", ""), alt=(a.get("alt", "") + " " + a.get("title", "")))
        elif tag in ("source",):
            self._add(largest_srcset(a.get("srcset", "")))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):  # close the matching element (and any element left unclosed inside it)
            if self._stack[i][0] == tag:
                self._skip -= sum(1 for _, bad, _ in self._stack[i:] if bad)
                self._in_body -= sum(1 for _, _, body in self._stack[i:] if body)
                del self._stack[i:]
                break
        if tag == "figcaption":
            self._cap = False
            if self.images and self._cap_text.strip():  # the caption belongs to the picture just before it
                last = self.images[-1]
                self.alts[last] = " ".join((self.alts.get(last, "") + " " + self._cap_text).split())
        if tag == "title":
            self._in_title = False
        elif tag == "a":
            text = self._a_text.strip().lower()
            if self._a_any and not is_image_url(self._a_any) and fullsize.FULL_TEXT.match(text):
                self._add(self._a_any)  # "Full size", "Original", "Vollbild" ... may point to a viewer URL
            if not self.next and text in _NEXT_TEXT and self._a_any:
                self.next = self._a_any
            self._a_href = self._a_next = self._a_any = ""

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._cap:
            self._cap_text += data
        self._a_text += data

_WIX = re.compile(r"(?:static\.wixstatic\.com/media/|/quality_auto/)([0-9a-f]{6}_[0-9a-f]{32}(?:~mv2)?(?:_d_\d+_\d+_s_\d+_\d+)?\.(?:jpe?g|png|webp))", re.I)


def wix_original(url: str) -> str:
    """A Wix picture address (a resized /v1/fill/w_288... copy, or the half address "/quality_auto/<id>~mv2.jpg" left by its lazy-loading markup) -> the original file
    https://static.wixstatic.com/media/<id>~mv2.jpg. spas-12.com: 16 addresses on one page, 13 of them 404 or thumbnails before this."""
    m = _WIX.search(url.replace("%7E", "~"))
    return f"https://static.wixstatic.com/media/{m.group(1)}" if m else url


def parse_page(html: str, base_url: str, stats: dict | None = None) -> tuple[list[str], str | None, str]:
    """(absolute image URLs in page order, next-page URL or None, page title). Pictures inside related / similar / recommended /
    sidebar blocks are left out; `stats["skipped"]` counts them when a dict is given."""
    parser = _Page()
    parser.body_only = bool(config.GUN_RULES) and bool(_HAS_BODY.search(html))  # the page has an article: only its pictures
    try:
        parser.feed(html)
    except Exception:  # broken markup: keep what was read
        pass
    if stats is not None:
        stats["skipped"] = stats.get("skipped", 0) + parser.skipped
    if parser.base:  # (0.28) for-gun.ru: "public/images/a.jpg" with <base href="/"> is /public/images/a.jpg, not a path under the page's folder
        base_url = join_url(base_url, parser.base)
    out: list[str] = []
    for raw in parser.images:
        url = wix_original(join_url(base_url, raw))
        if urlparse(url).scheme in ("http", "https") and url not in out and not _JUNK.search(url):
            out.append(url)
            if stats is not None and parser.alts.get(raw.strip()):
                stats.setdefault("alts", {})[url] = parser.alts[raw.strip()]
    nxt = join_url(base_url, parser.next) if parser.next else None
    return out[:PER_PAGE], nxt, parser.title.strip()
