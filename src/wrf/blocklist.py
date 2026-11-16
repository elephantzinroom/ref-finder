"""Hard text/domain filters: stock photo sites, watermark markers, airsoft/replica/toy terms.

The lists live in src/wrf/data/regions.toml under [blocked] (internal, not user-facing).
This is the "text layer"; the image layer (CLIP `fake` score) is in classify.py/safety rules.
Everything here is pure and cheap, so it runs before anything is downloaded.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse

from wrf.models import Candidate

DATA_FILE = Path(__file__).parent / "data" / "regions.toml"

# Verdict reasons
STOCK = "stock"  # stock photo site (domain) or CDN
WATERMARK = "watermark"  # watermark / preview marker in a URL
AIRSOFT_DOMAIN = "airsoft_domain"
AIRSOFT_TEXT = "airsoft_text"  # airsoft/replica/toy/prop term in title, URL or domain
UNLAWFUL = "unlawful"  # sells/trades weapons outside the law, or homemade guns (safety rule)
GAME_DOMAIN = "game_domain"  # 3D-model / game-mod / game-wiki site
NOT_GUN = "not_gun"  # electronics / appliance words or an electronics part number in title, URL or domain (a name collision: Stgw 57 vs STGW30NC60WD)
HIJACKED = "hijacked"  # the domain changed hands and now serves spam (regions.toml [blocked.hijacked], spam.py, seedcheck.py): never queried, its pictures dropped
BANNED = "banned_word"  # a word of data/banned_words.json in the title, address, file name, alt text or caption (0.28.6)
GAME_TEXT = "game_text"  # render / game title / game words in title, URL or domain


@dataclass(frozen=True)
class Blocklist:
    stock_domains: tuple[str, ...]
    airsoft_domains: tuple[str, ...]
    domain_stems: tuple[str, ...]
    watermark: tuple[re.Pattern, ...]
    terms: tuple[re.Pattern, ...]
    allow: tuple[re.Pattern, ...] = ()  # deactivated/training/cutaway: overrides `terms` only
    game_domains: tuple[str, ...] = ()
    game_partial: tuple[str, ...] = ()  # real-gun site with game sections (imfdb.org)
    unlawful: tuple[re.Pattern, ...] = ()
    game_terms: tuple[re.Pattern, ...] = ()  # render/game words and game titles
    game_partial_terms: tuple[re.Pattern, ...] = ()  # only checked on partial domains
    always: tuple = ()  # terms the allow-list never overrides (paper mock-ups, 3D prints, airsoft, suggestive words: [blocked.always])
    air_brands: tuple[re.Pattern, ...] = ()  # air-gun makers that also sit on real firearms (Umarex / Walther): block only together with air_hints
    air_hints: tuple[re.Pattern, ...] = ()
    clone_brands: tuple[re.Pattern, ...] = ()  # airsoft accessory brands (FMA, Element ...): block only together with an attachment word
    clone_hints: tuple[re.Pattern, ...] = ()
    game_squashed: tuple[str, ...] = ()  # game titles / studios without spaces or punctuation ("stalker2", "heartofchornobyl"): found in a squashed title / address
    ocr_words: tuple[str, ...] = ()  # words that count only when read out of the picture (ocr_games.py)
    not_gun: tuple[re.Pattern, ...] = ()  # electronics / appliance words and part-number patterns
    hijacked_domains: tuple[str, ...] = ()  # domains that now serve spam (static list + found at run time)
    market_domains: tuple[str, ...] = ()  # big general shops: a model / toy / souvenir word in the title there is a toy ([blocked.marketplace])
    market_terms: tuple[re.Pattern, ...] = ()
    market_block: tuple[str, ...] = ()  # (0.26) big marketplaces: blocked on every board, language subdomains too
    brand_blank: tuple[re.Pattern, ...] = ()  # (0.28) a mixed maker (Retay) ...
    blank_words: tuple[re.Pattern, ...] = ()  # ... together with one of these is a blank-firing copy, whatever allow word is in the text
    genuine_ok: bool = False  # an attachment board (0.23, note O.3): a Yahoo! Auctions Japan title with 実物 ("genuine") and no airsoft word is let through

    def for_attachments(self) -> "Blocklist":
        """A copy for optics / attachment boards: in Japan only airsoft guns are sold, but a real scope or light is listed with 実物 (genuine) in the title."""
        return replace(self, genuine_ok=True)

    def without_stock(self) -> "Blocklist":
        """A copy that lets stock-photo sites and watermark URLs through (user switched the filter off)."""
        return replace(self, stock_domains=(), watermark=())

    def with_hijacked(self, domains) -> "Blocklist":
        """A copy that also blocks these hijacked domains."""
        return replace(self, hijacked_domains=self.hijacked_domains + tuple(d.lower() for d in domains))

    def with_blocked(self, domains) -> "Blocklist":
        """A copy that also blocks these domains (learned, run-time: see guard.py)."""
        return replace(self, airsoft_domains=self.airsoft_domains + tuple(d.lower() for d in domains))


# Denix replica article numbers ("артикул DE-130", "article DE 1021", "art. DE-1011"): never rescued by an ММГ word (0.20.6)
SPAM_PAGE = re.compile(r"^storage\.googleapis\.com/[^/]+/[^/]+\.html?$", re.I)
GENUINE_HOSTS = re.compile(r"(?:^|\.)(?:auctions\.yahoo\.co\.jp|buyee\.jp)$")
DENIX_ARTICLE = re.compile(r"(?:артикул|article|art\.?|арт\.?|ref\.?|item)\s*[:#№-]?\s*de[-\s]?1\d{2,3}", re.I)
# an imfdb.org "File:" page whose name starts with a game code (File:BO6 PPSh-41, BO3, BOCW, BF4 ...): a game picture
GAME_CODE_FILE = re.compile(r"\bfile:\s*(?:bo\d|bocw|bf\d|cod|mw\d|cs ?go|gta|r6s|pubg|tarkov|eft|ghost recon)\b", re.I)
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯豈-﫿]")  # kana, Han, Hangul


def _term_pattern(term: str) -> re.Pattern:
    """Whole word/phrase, case-insensitive. Letters/digits are word characters; everything
    else (space, "-", "_", ".", "/") separates, and inside a phrase they are interchangeable.
    Chinese/Japanese/Korean terms have no spaces between words, so they match as plain substrings."""
    if _CJK.search(term):
        return re.compile(re.escape(term.casefold()), re.IGNORECASE)
    words = [re.escape(w) for w in re.split(r"[\s\-_]+", term.casefold()) if w]
    body = r"[\s\-_.]+".join(words)
    return re.compile(rf"(?<![^\W_]){body}(?![^\W_])", re.IGNORECASE)


_KANA = "ァ-ヿ"  # katakana (with the long-vowel mark)
_CJK_GAP = re.compile("(?<=[" + _CJK.pattern[1:-1] + r"])\s+(?=[" + _CJK.pattern[1:-1] + "])")
_KANA_DASH = re.compile("(?<=[" + _KANA + "])-(?=[" + _KANA + "])")


def tidy(text: str) -> str:
    """Titles of some shops put a space between every Japanese / Chinese / Korean character and a hyphen for the long-vowel mark
    ("ガ ス ブ ロ-バ ッ ク", "エ ア ガ ン"): the spaces between such characters go and a hyphen between katakana becomes ー, so the airsoft terms match (R18c)."""
    return _KANA_DASH.sub("ー", _CJK_GAP.sub("", text)) if _CJK.search(text) else text


def squash(text: str) -> str:
    """Lower-case letters and digits only: 'S.T.A.L.K.E.R. 2' -> 'stalker2', 'Heart-of-Chornobyl' -> 'heartofchornobyl'."""
    return re.sub(r"[\W_]+", "", text.casefold())


def learned_blocks() -> list[str]:
    """The domains of the user's learned block list that were chosen for shipping (tools/promote_learned.py: airsoft, game and spam sites; data/learned_blocks.json)."""
    try:
        return [str(d).lower() for d in json.loads((DATA_FILE.parent / "learned_blocks.json").read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        return []


def build(data: dict) -> Blocklist:
    blocked = data.get("blocked", {})
    stock = tuple(d.lower() for d in blocked.get("stock_domains", []) + blocked.get("stock_cdn_domains", []))
    terms: list[str] = []
    for key, words in blocked.get("terms", {}).items():
        terms += words
    v26 = blocked.get("v26", {})
    terms += v26.get("terms", [])
    v28 = blocked.get("v28", {})
    terms += v28.get("terms", [])
    patterns = tuple(_term_pattern(t) for t in dict.fromkeys(t.casefold() for t in terms))
    allowed: list[str] = []
    for words in blocked.get("allow", {}).values():
        allowed += words
    allow = tuple(_term_pattern(t) for t in dict.fromkeys(t.casefold() for t in allowed))
    games = blocked.get("games", {})
    game_words = games.get("terms", []) + games.get("titles", []) + games.get("ai_art", []) + v28.get("game_terms", [])
    game_terms = tuple(_term_pattern(t) for t in dict.fromkeys(t.casefold() for t in game_words))
    game_domains = tuple(d.lower() for d in games.get("domains", [])) + tuple(d.lower() for d in v26.get("game_domains", []))
    game_terms += tuple(re.compile(r, re.IGNORECASE) for r in games.get("regex", []))
    unlawful = tuple(_term_pattern(t) for t in dict.fromkeys(t.casefold() for t in blocked.get("unlawful", {}).get("terms", [])))
    return Blocklist(
        unlawful=unlawful,
        hijacked_domains=tuple(d.lower() for d in blocked.get("hijacked", {}).get("domains", [])),
        game_domains=game_domains,
        market_block=tuple(d.lower() for d in v26.get("market_block", [])),
        game_partial=tuple(d.lower() for d in games.get("partial", [])),
        game_terms=game_terms,
        game_partial_terms=tuple(_term_pattern(t) for t in games.get("partial_terms", [])),
        game_squashed=tuple(dict.fromkeys(q for q in (squash(t) for t in games.get("titles", [])) if len(q) >= 8)),
        ocr_words=tuple(squash(w) for w in games.get("ocr_words", [])),
        always=tuple(_term_pattern(t) for t in dict.fromkeys(t.casefold() for t in blocked.get("always", {}).get("terms", []) + v28.get("always", []))),
        stock_domains=stock,
        airsoft_domains=tuple(d.lower() for d in blocked.get("airsoft_domains", [])) + tuple(d.lower() for d in v26.get("airsoft_domains", [])) + tuple(learned_blocks()),
        domain_stems=tuple(s.lower() for s in blocked.get("airsoft_domain_stems", [])),
        watermark=tuple(re.compile(p, re.IGNORECASE) for p in blocked.get("watermark_patterns", [])),
        terms=patterns,
        allow=allow,
        air_brands=tuple(_term_pattern(t) for t in blocked.get("air", {}).get("brands", []) + v26.get("air_brands", [])),
        air_hints=tuple(_term_pattern(t) for t in blocked.get("air", {}).get("hints", []) + v26.get("air_hints", [])),
        clone_brands=tuple(_term_pattern(t) for t in blocked.get("clones", {}).get("brands", []) + v28.get("clone_brands", [])),
        brand_blank=tuple(_term_pattern(t) for t in v28.get("brand_blank", [])),
        blank_words=tuple(_term_pattern(t) for t in v28.get("blank_words", [])),
        clone_hints=tuple(_term_pattern(t) for t in blocked.get("clones", {}).get("hints", [])),
        market_domains=tuple(d.lower() for d in blocked.get("marketplace", {}).get("domains", [])),
        market_terms=tuple(_term_pattern(t) for t in blocked.get("marketplace", {}).get("terms", [])),
        not_gun=tuple(_term_pattern(t) for t in blocked.get("not_gun", {}).get("terms", []) + v26.get("not_gun_terms", []))
        + tuple(re.compile(r, re.IGNORECASE) for r in blocked.get("not_gun", {}).get("regex", [])),
    )


def merge_banned_sections(data: dict) -> dict:
    """(0.28.7) The airsoft / replica / toy / game / blank-firer / marketplace lists live in data/banned_words.json ("sections"): put them back into data["blocked"] where build() reads them."""
    try:
        sections = json.loads(BANNED_FILE.read_text(encoding="utf-8")).get("sections", {})
    except (OSError, ValueError):
        return data
    blocked = data.setdefault("blocked", {})
    for key, value in sections.items():
        blocked[key] = value
    return data


@lru_cache(maxsize=1)
def load(path: Path | None = None) -> Blocklist:
    with open(path or DATA_FILE, "rb") as fh:
        return build(merge_banned_sections(tomllib.load(fh)))


def domain_matches(domain: str, listed: str) -> bool:
    """The domain itself or any subdomain of it (cdn.shutterstock.com ~ shutterstock.com)."""
    d = domain.lower().strip(".")
    return d == listed or d.endswith("." + listed)


def host_of(url: str | None) -> str:
    return (urlparse(url or "").hostname or "").lower()


def _flat(url: str | None) -> str:
    """Decoded URL ready for term matching."""
    return unquote(url or "").casefold()


BANNED_FILE = Path(__file__).parent / "data" / "banned_words.json"


@lru_cache(maxsize=1)
def _banned() -> tuple[tuple[tuple[str, re.Pattern], ...], tuple[re.Pattern, ...]]:
    """((category word, pattern) ..., allow patterns) from data/banned_words.json; empty when the file is missing or broken."""
    try:
        data = json.loads(BANNED_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return (), ()
    words = [w for lst in (data.get("categories") or {}).values() for w in lst]
    return (tuple((w, _term_pattern(w)) for w in dict.fromkeys(w.casefold() for w in words)), tuple(_term_pattern(a) for a in data.get("allow", [])))


def banned_hit(text: str) -> str | None:
    """The banned word found in `text` (whole word, any case, any script), or None. A listed real name that contains a banned word is let through."""
    words, allow = _banned()
    low = tidy(text or "").casefold()
    for w, pat in words:
        if pat.search(low):
            if any(a.search(low) for a in allow):
                continue
            return w
    return None


def candidate_banned_text(cand: Candidate) -> str:
    return " ".join([cand.title or "", getattr(cand, "alt", "") or "", _flat(cand.image_url), _flat(cand.page_url), cand.domain or ""])


def check(cand: Candidate, bl: Blocklist | None = None) -> str | None:
    """Reason this candidate must be dropped, or None. First matching rule wins; the banned-words list (0.28.6) is the last word: whatever else says, a banned word drops it."""
    reason = _check_rules(cand, bl)
    if reason is None and banned_hit(candidate_banned_text(cand)):
        return BANNED
    return reason


def _check_rules(cand: Candidate, bl: Blocklist | None = None) -> str | None:
    bl = bl or load()
    hosts = {h for h in (host_of(cand.image_url), host_of(cand.page_url), cand.domain.lower()) if h}
    text0 = tidy(" ".join([cand.title or "", _flat(cand.image_url), _flat(cand.page_url), " ".join(hosts)])).casefold()
    if any(p.search(text0) for p in bl.unlawful):
        return UNLAWFUL  # safety rule: first, whatever else matches
    if SPAM_PAGE.search(host_of(cand.page_url) + (urlparse(cand.page_url or "").path or "")):
        return HIJACKED  # (0.26, A7) storage.googleapis.com/<random>/<keyword>.html: a spam page; the host stays allowed as an IMAGE host
    for host in hosts:
        if any(domain_matches(host, d) for d in bl.market_block):
            return AIRSOFT_DOMAIN
        if any(domain_matches(host, d) for d in bl.hijacked_domains):
            return HIJACKED
        if any(domain_matches(host, d) for d in bl.stock_domains):
            return STOCK
    for url in (cand.image_url, cand.page_url):
        # (2026-11-16) Reddit's own picture host is called "preview": not a stock site's preview (the live FDP-9 run lost 20 owner photos)
        if host_of(url).endswith("preview.redd.it"):
            continue
        flat = _flat(url)
        if any(p.search(flat) for p in bl.watermark):
            return WATERMARK
    for host in hosts:
        if any(domain_matches(host, d) for d in bl.airsoft_domains):
            if bl.genuine_ok and GENUINE_HOSTS.search(host) and "実物" in (cand.title or "") and not any(p.search(tidy(cand.title or "").casefold()) for p in bl.terms):
                continue
            return AIRSOFT_DOMAIN
        if any((stem in label if len(stem) >= 6 else label.startswith(stem)) for label in host.split(".") for stem in bl.domain_stems):  # (0.21.2: "eshop-aresairsoft" holds the word inside the name)
            return AIRSOFT_DOMAIN
    text = tidy(" ".join([cand.title or "", _flat(cand.image_url), _flat(cand.page_url), " ".join(hosts)])).casefold()
    if DENIX_ARTICLE.search(text0):
        return AIRSOFT_TEXT  # a Denix replica, whatever the title says (ММГ models of Denix are replicas)
    if bl.market_terms and any(domain_matches(h, d) for h in hosts for d in bl.market_domains) and any(p.search(tidy(cand.title or "").casefold()) for p in bl.market_terms):
        return AIRSOFT_TEXT  # a toy / model / souvenir on a general marketplace: the TITLE decides (the address of a big shop says little), no allow word saves it
    if bl.brand_blank and any(p.search(text) for p in bl.brand_blank) and any(p.search(text) for p in bl.blank_words):
        return AIRSOFT_TEXT  # (0.28) "охолощенный Retay G19C": a blank-firing copy, no allow word saves it
    if any(p.search(text) for p in bl.always):
        return AIRSOFT_TEXT  # paper / wooden mock-ups, 3D prints, airsoft, suggestive words: no allow-word saves them (R7)
    if any(p.search(text) for p in bl.terms):
        # Deactivated / training / cutaway guns are real guns: the allow-list wins over the
        # text terms (but never over stock sites, watermarks or airsoft shop domains).
        if any(p.search(text) for p in bl.allow):
            return None
        return AIRSOFT_TEXT
    if bl.air_brands and any(p.search(text) for p in bl.air_brands) and any(p.search(text) for p in bl.air_hints):
        # "Umarex" alone owns real Walthers and "blowback" alone is a real firearm action; the maker together with an air-gun word is a replica
        return None if any(p.search(text) for p in bl.allow) else AIRSOFT_TEXT
    if bl.clone_brands and any(p.search(text) for p in bl.clone_brands) and any(p.search(text) for p in bl.clone_hints):
        return None if any(p.search(text) for p in bl.allow) else AIRSOFT_TEXT  # "FMA" / "Element" with "scope", "laser" ...: an airsoft copy of an attachment
    if any(p.search(text) for p in bl.not_gun):
        return NOT_GUN
    return game_reason(hosts, text, bl)


def game_reason(hosts, text: str, bl: Blocklist) -> str | None:
    """Video game / 3D render / promo art: by domain, or by words in title, URL and domain."""
    for host in hosts:
        if any(domain_matches(host, d) for d in bl.game_domains):
            return GAME_DOMAIN
    partial = any(domain_matches(h, d) for h in hosts for d in bl.game_partial)
    if any(p.search(text) for p in bl.game_terms):
        return GAME_TEXT
    flat = squash(text)
    if any(t in flat for t in bl.game_squashed):
        return GAME_TEXT  # the title written with other punctuation or none at all
    if partial and (any(p.search(text) for p in bl.game_partial_terms) or GAME_CODE_FILE.search(text)):
        return GAME_TEXT
    return None


def unlawful_text(text: str, bl: Blocklist | None = None) -> bool:
    """True if free text (a page's title or headings) names unlawful trade or homemade guns."""
    bl = bl or load()
    flat = text.casefold()
    return any(p.search(flat) for p in bl.unlawful)


def game_hits(text: str, bl: Blocklist | None = None) -> int:
    """How many game / render words free text (e.g. a page's title and headings) contains."""
    bl = bl or load()
    flat = text.casefold()
    return sum(len(p.findall(flat)) for p in bl.game_terms)


def game_text_reason(text: str, bl: Blocklist | None = None, min_hits: int = 1) -> str | None:
    """GAME_TEXT if free text is about games/renders (at least `min_hits` words), else None."""
    return GAME_TEXT if game_hits(text, bl) >= min_hits else None


def term_hits(text: str, bl: Blocklist | None = None) -> tuple[int, int]:
    """(airsoft/replica/toy term hits, allow-list hits) in free text, e.g. a page's visible text."""
    bl = bl or load()
    flat = tidy(text).casefold()
    return (sum(len(p.findall(flat)) for p in bl.terms), sum(len(p.findall(flat)) for p in bl.allow))


def text_blocked(text: str, bl: Blocklist | None = None) -> bool:
    """True if the text has an airsoft/replica/toy term and no deactivated/training word."""
    hits, allowed = term_hits(text, bl)
    return hits > 0 and allowed == 0


def filter_candidates(
    cands: list[Candidate], bl: Blocklist | None = None, on_drop=None
) -> tuple[list[Candidate], dict[str, int]]:
    """Split off blocked candidates. Returns (kept in input order, {reason: count})."""
    bl = bl or load()
    kept: list[Candidate] = []
    counts: dict[str, int] = {}
    for c in cands:
        reason = check(c, bl)
        if reason is None:
            kept.append(c)
        else:
            counts[reason] = counts.get(reason, 0) + 1
            if on_drop is not None:
                on_drop(c, reason)
    return kept, counts
