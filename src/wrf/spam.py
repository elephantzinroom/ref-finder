"""Hijacked-domain check: a domain that changed hands and now serves spam (casino, betting, loans, a fashion shop, a pharmacy, dating) must never be queried.

mosin-nagant.net (the picked Mosin-Nagant forum) now serves French fashion posts and fort.vn.ua redirects to a betting site; neither showed in a "does it load"
survey. The check reads the title, the description and the headings of a page (the same text the other guard rules read) and counts signs:
  * strong spam words (casino, betting, slots, payday loans, pharmacy, escort, dating ...)      2 points
  * at least two weak spam words (fashion / clothing shop words)                                 2 points
  * a title that says nothing about firearms, arms, militaria, museums, auctions, forums ...     1 point
  * a page language that the domain's region does not use                                        1 point
Two points block the domain as "hijacked". A museum with a plain title ("Bonhams : Home") has 1 point and passes; a page that is only unrelated AND foreign has 2.
The word lists are in the languages of the regions (en, fr, de, es, it, pt, ru, uk, pl, cs, tr).
"""

from __future__ import annotations

from wrf import config

import re
from html.parser import HTMLParser

BLOCK_POINTS = config.SPAM_BLOCK_POINTS

STRONG = (
    "casino", "casinos", "kasino", "casinò", "cassino", "казино", "betting", "sportsbook", "sports betting", "bookmaker", "bet365", "parimatch", "1xbet", "букмекер",
    "ставки на спорт", "apuestas deportivas", "scommesse", "sportwetten", "paris sportifs", "slots", "slot machine", "slot machines", "slot gacor", "игровые автоматы",
    "spielautomaten", "tragamonedas", "caça-níqueis", "jackpot", "payday loan", "payday loans", "loans online", "instant loans", "займ", "займы", "микрозайм", "микрозаймы",
    "pożyczki", "pozyczki", "půjčka", "půjčky", "prêt rapide", "kredit ohne schufa", "viagra", "cialis", "tadalafil", "online pharmacy", "pharmacie en ligne", "аптека",
    "apotheke online", "farmacia online", "escort", "escorts", "dating", "dating site", "знакомства", "rencontres", "partnersuche", "citas online", "incontri",
)
WEAK = (
    "fashion", "clothing", "clothes", "outfit", "outfits", "dress", "dresses", "jacket", "jackets", "trousers", "handbag", "handbags", "mode femme", "mode homme", "vêtements",
    "pantalon", "pantalons", "robe", "robes", "veste", "vestes", "manteau", "manteaux", "chaussures", "camisole", "kleid", "kleider", "damenmode", "bekleidung", "одежда",
    "платья", "платье", "куртки", "куртка", "женская одежда", "sukienki", "sukienka", "oblečení", "šaty", "ropa de mujer", "vestido", "vestidos", "abiti", "abbigliamento",
    "elbise", "giyim",
)
ON_TOPIC = (
    "gun", "guns", "rifle", "rifles", "pistol", "pistols", "revolver", "firearm", "firearms", "weapon", "weapons", "arms", "armour", "armor", "militaria", "military", "ammunition",
    "shooting", "hunting", "museum", "museums", "auction", "auctions", "forum", "collection", "collections", "collector", "collectors", "antique", "antiques", "heritage", "archive",
    "waffen", "waffe", "gewehr", "pistole", "büchse", "schiesssport", "armes", "arme", "fusil", "arma", "armas", "armi", "fucile", "pistola", "оружие", "оружия", "винтовка", "пистолет",
    "музей", "аукцион", "форум", "коллекция", "охота", "зброя", "рушниця", "zbraň", "zbraně", "zbrane", "broń", "karabin", "muzeum", "sbírka", "puška", "fegyver", "silah", "müze",
    "historica", "historisch", "histórico", "historique", "militär", "militare", "sammlung", "kolekcja", "aukce", "aste", "casa d'aste", "antiquités", "cultural", "culture", "europeana",
    "bonhams", "ordnance", "shop", "store", "zbraní", "múzeum", "muzeum", "museo", "musée", "musee", "museu", "muzej", "muzeu", "muzea", "militär", "tactical", "defence", "defense",
)
FAMILY = {"cs": {"sk"}, "sk": {"cs"}, "ru": {"uk", "be"}, "uk": {"ru", "be"}, "be": {"ru", "uk"}, "sr": {"hr", "bs", "sl"}, "hr": {"sr", "bs", "sl"}, "bs": {"sr", "hr"}, "sl": {"hr", "sr"}, "no": {"da", "sv"}, "da": {"no", "sv"}, "sv": {"no", "da"}}  # close languages: a Slovak museum in the Czech region is fine


class _Head(HTMLParser):
    """Title, meta description, headings and the page language."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.description, self.headings, self.lang = "", "", [], ""
        self._tag = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"]
        elif tag == "meta" and (a.get("name") or "").lower() == "description":
            self.description += a.get("content") or ""
        elif tag == "meta" and (a.get("http-equiv") or "").lower() == "content-language" and not self.lang:
            self.lang = a.get("content") or ""
        self._tag = tag if tag in ("title", "h1", "h2", "h3") else self._tag

    def handle_endtag(self, tag):
        if tag in ("title", "h1", "h2", "h3"):
            self._tag = ""

    def handle_data(self, data):
        if self._tag == "title":
            self.title += data
        elif self._tag in ("h1", "h2", "h3") and len(self.headings) < 40 and data.strip():
            self.headings.append(data)


_PUNCT = re.compile(r"[^\w\s]+")


def _flat(text: str) -> str:
    return " " + " ".join(_PUNCT.sub(" ", text.casefold()).split()) + " "


def _hits(text: str, words: tuple[str, ...]) -> list[str]:
    flat = _flat(text)
    return [w for w in dict.fromkeys(words) if _flat(w) in flat]


def hijack_reason(html: str, langs: list[str] | None = None, domain: str = "") -> str | None:
    """Why this page looks like a hijacked domain (spam instead of the old site), or None. `langs`: the page languages the domain's region uses (None = no language check);
    `domain`: its words count as on-topic in the title."""
    parser = _Head()
    try:
        parser.feed(html or "")
    except Exception:
        pass
    title = " ".join(parser.title.split())
    head = " ".join([title, parser.description, " ".join(parser.headings)])
    if not head.strip():
        return None
    points, why = 0, []
    strong = _hits(head, STRONG)
    weak = _hits(head, WEAK)
    if strong:
        points += 2
        why.append("spam words: " + ", ".join(strong[:3]))
    if len(weak) >= 2 and not _hits(head, ON_TOPIC):  # clothes words and nothing about guns in the title, description or headings (a tactical shop that also sells jackets has both)
        points += 2
        why.append("shop words: " + ", ".join(weak[:3]))
    domain_words = [w for w in re.split(r"[^a-z0-9]+", domain.lower()) if len(w) >= 4 and w not in ("www", "com", "net", "org")]
    if title and not _hits(title, ON_TOPIC) and not any(w in title.casefold() for w in domain_words):
        points += 1
        why.append(f"title says nothing about firearms ('{title[:50]}')")
    page_lang = parser.lang.lower().replace("_", "-").split("-")[0]
    allowed = {x.lower().split("-")[0] for x in (langs or [])}
    allowed = allowed | {y for x in allowed for y in FAMILY.get(x, ())} | {"en"}
    if langs and page_lang and page_lang not in allowed:
        points += 1
        why.append(f"page language {page_lang} is not one of {', '.join(langs)}")
    return "hijacked: " + "; ".join(why) if points >= BLOCK_POINTS else None
