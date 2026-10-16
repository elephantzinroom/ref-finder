"""Source discovery, part 2 (T32): museums, galleries, Telegram channels, VK photos.

Developer tool (not part of the app), same method and politeness as tools/discover_sources.py
(which it reuses): SearXNG searches in the region languages, domains collected and filtered, then a
polite check per candidate (robots.txt first, 1 s per host, at most a few pages and images).
Results go to cache/discovery/more/. Nothing is downloaded outside that folder.

    python tools/discover_more.py search museums|galleries|telegram|vk
    python tools/discover_more.py verify museums|galleries [N]
    python tools/discover_more.py telegram          # logged-out preview t.me/s/<channel> only
    python tools/discover_more.py vk                # numbers only, from search results; vk.com is never fetched
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover_sources as ds  # noqa: E402
from wrf import blocklist  # noqa: E402

OUT = ds.ROOT / "cache" / "discovery" / "more"

TERMS = {
    "museums": {
        "en": ["museum collection online firearms", "museum online collection pistols rifles photographs",
               "military museum digital collection weapons"],
        "sv": ["museum samling online vapen gevär", "digitalt museum pistol"],
        "no": ["museum samling vapen gevær nett"],
        "cs": ["sbírky online zbraně muzeum", "muzeum sbírka palné zbraně online"],
        "sk": ["zbierky online zbrane múzeum"],
        "de": ["Sammlung online Waffen Museum", "Museum digital Gewehr Pistole Sammlung"],
        "ru": ["коллекция онлайн оружие музей", "музей оружия каталог коллекции онлайн"],
        "pl": ["kolekcja online broń muzeum", "zbiory muzeum broń palna online"],
        "zh": ["博物馆 藏品 枪械", "博物馆 数字藏品 步枪"],
        "uk": ["музей зброї колекція онлайн"],
        "hu": ["múzeum gyűjtemény online fegyverek"],
        "it": ["museo collezione online armi da fuoco"],
        "fr": ["musée collection en ligne armes à feu"],
        "es": ["museo colección en línea armas de fuego"],
        "fi": ["museo kokoelma verkossa aseet"],
    },
    "galleries": {
        "en": ["firearms photo gallery high resolution", "gun collection photo archive detail photos",
               "military rifles photo gallery collector", "antique firearms photo database"],
        "de": ["Waffen Fotogalerie Sammler Detailfotos", "Waffensammlung Bildarchiv"],
        "ru": ["галерея оружия фото коллекционеров подробно", "фотоархив оружия коллекция"],
        "cs": ["galerie zbraní fotografie sběratelé"],
        "pl": ["galeria broni kolekcjonerskiej zdjęcia"],
    },
    "telegram": {
        "ru": ["t.me оружие фото коллекционное", "t.me ММГ охолощенное оружие", "t.me коллекционное оружие",
               "t.me militaria фото", "t.me оружейник", "телеграм канал коллекционное оружие фото",
               "tgstat оружие коллекция", "список телеграм каналов оружие история фото",
               "телеграм канал охолощенное оружие СХП ММГ"],
        "cs": ["t.me zbraně sběratelské", "t.me militaria"],
        "de": ["t.me Waffen Sammler", "t.me Militaria Sammler"],
        "pl": ["t.me militaria kolekcjonerska", "t.me broń kolekcjonerska"],
        "en": ["t.me militaria collectors", "t.me firearms collectors photos", "t.me gunsmith",
               "telegram channel antique firearms collection photos",
               "telegram channels military history weapons photos"],
        "uk": ["t.me колекційна зброя"],
    },
    "photographers": {
        "en": ["military photographer portfolio weapons high resolution", "war photography gallery firearms photos",
               "defense photographer gallery rifles pistols", "military photo archive small arms"],
        "ru": ["военный фотограф портфолио оружие фото", "фотогалерея военная техника стрелковое оружие"],
        "cs": ["vojenský fotograf galerie zbraně"], "de": ["Militärfotograf Galerie Waffen Bilder"],
        "pl": ["fotograf wojskowy galeria broń zdjęcia"], "zh": ["军事摄影师 作品 枪械"],
        "uk": ["військовий фотограф галерея зброя"], "fr": ["photographe militaire galerie armes"],
    },
    "manufacturers": {
        "en": ["firearms manufacturer official product gallery press kit photos", "rifle manufacturer media kit high resolution images",
               "pistol maker press room photos download"],
        "de": ["Waffenhersteller Pressebereich Bilder Download", "Hersteller Gewehr Produktgalerie"],
        "ru": ["производитель оружия пресс-центр фото галерея", "завод оружие каталог продукции фото"],
        "cs": ["výrobce zbraní tiskové zprávy fotogalerie"], "pl": ["producent broni galeria produktów zdjęcia prasa"],
        "it": ["produttore armi galleria foto stampa"], "fr": ["fabricant armes galerie photos presse"],
        "zh": ["枪械 制造商 产品 图库"],
    },
    "artist_refs": {
        "en": ["weapon reference photos for 3D artists", "gun reference library for artists photos", "firearms reference images artists free",
               "gun reference photos concept artists collection", "weapon texture reference photos real guns"],
        "ru": ["референсы оружия для 3D художников", "фото оружия референс для моделирования"],
        "de": ["Waffen Referenzfotos für 3D Künstler"], "zh": ["枪械 参考图 3D 美术"],
    },
    "videos": {
        "en": ["history documentary rifle", "disassembly field strip pistol", "forgotten weapons", "gunsmith disassembly video",
               "firearms history documentary channel", "rare rifle review in detail"],
        "ru": ["история оружия документальный", "неполная разборка видео оружие", "обзор оружия детально коллекционное"],
        "de": ["Waffen Geschichte Dokumentation", "Zerlegen Waffe Video"], "cs": ["historie zbraní dokument", "rozebrání zbraně video"],
        "pl": ["historia broni film dokumentalny", "rozbieranie broni film"],
    },
    "forums_news": {
        "en": ["gun forum photo thread detail pictures rifle", "firearms news review magazine photo gallery", "gunsmith blog disassembly photos",
               "collector blog historic rifle photos detail"],
        "ru": ["форум оружие фото подробно коллекционеры", "обзор оружия фотогалерея журнал", "блог оружейника разборка фото"],
        "cs": ["fórum zbraně sběratelé fotky", "recenze zbraní fotogalerie magazín"], "sk": ["fórum zbrane zberatelia fotky"],
        "de": ["Waffenforum Fotos Sammler Detailbilder", "Waffen Magazin Test Fotogalerie"],
        "pl": ["forum broń kolekcjonerska zdjęcia szczegóły", "magazyn broń test galeria zdjęć"],
        "fr": ["forum armes collection photos détail", "revue armes test galerie photos"],
        "it": ["forum armi collezionismo foto dettaglio"], "es": ["foro armas coleccionismo fotos detalle"],
        "hu": ["fegyver fórum gyűjtők fotók"], "uk": ["форум зброя колекціонери фото"], "zh": ["枪械 论坛 图集 细节"],
    },
    "swiss_czech": {
        "de": ["Waffenforum Schweiz Sammler", "Schützenverein Galerie Waffen Schweiz", "Schweizer Waffen Sammlerbörse Aussteller",
               "Ordonnanzwaffen Sammler Forum"],
        "fr": ["forum armes suisses collection", "armes d'ordonnance suisses collectionneurs"],
        "it": ["forum armi svizzere collezionisti"],
        "cs": ["fórum zbraně sběratelé střelecký klub galerie", "sběratelé zbraní klub fotogalerie"],
        "sk": ["zbrane fórum zberatelia strelecký klub galéria"],
        "en": ["Swiss Stgw 57 Karabiner 31 collector photos", "Schussfreude"],
    },
    "hebrew": {
        "he": ["חנות נשק מטווח", "יריחו 941 תמונות", "טבור גליל IWI תמונות", "מטווח נשק חם צילומים"],
        "en": ["IWI Tavor Galil Negev Jericho press photos", "Israeli firearms collectors photo gallery", "IDF Spokesperson photos weapons"],
    },
    "caucasus": {
        "ka": ["იარაღი ფოტო კოლექცია", "STC Delta იარაღი"], "hy": ["զենք լուսանկար հավաքածու"], "az": ["silah foto kolleksiya", "Azərbaycan müdafiə sənayesi silah"],
        "ru": ["оружие Грузия Армения Азербайджан фото производитель", "Армения оружейный магазин Ереван фото"],
        "en": ["Georgian STC Delta G13 Satevari photos", "Armenian K-3 rifle photos", "ADEX Baku defence exhibition gallery", "Azerbaijan defence industry small arms photos"],
    },
    "serbia": {
        "sr": ["Застава М70 фото", "Zastava M70 fotografije", "лов оружје продавница фото", "Војни музеј Београд збирка оружја"],
        "hr": ["Zastava M70 fotogalerija", "vojni muzej oružje zbirka online"],
        "en": ["Zastava ZPAP M70 photo gallery", "Partner arms fair Belgrade exhibitors", "Jugoimport SDPR small arms gallery"],
    },
    "vk": {
        "ru": ["vk.com охолощенное оружие фото", "vk.com ММГ фото", "vk.com коллекционное оружие фото",
               "vk.com оружие фото подробно", "vk.com неполная разборка фото", "vk.com клейма оружие"],
        "uk": ["vk.com колекційна зброя фото"],
        "en": ["vk.com militaria photos", "vk.com deactivated weapons photos"],
    },
}
MUSEUM_WORDS = re.compile(r"museum|muzeum|müzeum|museo|musée|musee|muzej|музей|博物馆|museu|múzeum|muzeul|museet",
                          re.IGNORECASE)
LICENCE_WORDS = re.compile(r"creative commons|cc[- ]by(?:[- ]sa)?|cc0|public domain|open licen[cs]e|"
                           r"licen[cs]e|free to use|кс|лиценз", re.IGNORECASE)
REAL_GUN = ds.GUNS
BAD_SKIP = ds.SKIP_DOMAINS + ("t.me", "digitaltmuseum.", "dimu.org")


def searx(client: httpx.Client, q: str, category: str, lang: str) -> list[dict]:
    try:
        r = client.get(ds.SEARX, params={"q": q, "categories": category, "format": "json",
                                         "language": lang, "pageno": 1})
        return r.json().get("results", [])
    except Exception as exc:
        print(f"    failed ({type(exc).__name__})")
        time.sleep(3)
        return []


def search_videos() -> None:
    """Channels behind video results (search metadata only; no video page is opened)."""
    OUT.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=40, headers={"User-Agent": ds.UA})
    chans: dict[str, dict] = defaultdict(lambda: {"videos": 0, "titles": [], "langs": set(), "urls": []})
    for lang, terms in TERMS["videos"].items():
        for term in terms:
            results = searx(client, term, "videos", lang)
            print(f"  {lang} {term!r}: {len(results)}")
            for item in results:
                who = (item.get("author") or "").strip() or ds.host(item.get("url") or "")
                rec = chans[who]
                rec["videos"] += 1
                rec["langs"].add(lang)
                if len(rec["titles"]) < 3:
                    rec["titles"].append((item.get("title") or "")[:90])
                if len(rec["urls"]) < 2:
                    rec["urls"].append(item.get("url"))
            time.sleep(2.0)
    out = {k: {**v, "langs": sorted(v["langs"])} for k, v in chans.items()}
    (OUT / "videos_channels.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(out), "channels")


def search(topic: str) -> None:
    if topic == "videos":
        return search_videos()
    OUT.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=40, headers={"User-Agent": ds.UA})
    found: dict[str, dict] = defaultdict(lambda: {"hits": 0, "langs": set(), "terms": set(), "urls": [],
                                                    "titles": [], "images": []})
    n = 0
    for lang, terms in TERMS[topic].items():
        for term in terms:
            for category in ("general", "images"):
                n += 1
                results = searx(client, term, category, lang)
                print(f"  [{n}] {lang} {category:7} {term!r}: {len(results)}")
                for item in results:
                    page = item.get("url") or ""
                    d = ds.host(page)
                    if not d:
                        continue
                    rec = found[d]
                    rec["hits"] += 1
                    rec["langs"].add(lang)
                    rec["terms"].add(term)
                    if page not in rec["urls"] and len(rec["urls"]) < 6:
                        rec["urls"].append(page)
                    title = (item.get("title") or "").strip()
                    if title and len(rec["titles"]) < 4:
                        rec["titles"].append(title[:110])
                    if item.get("img_src") and len(rec["images"]) < 12:
                        rec["images"].append({"src": item["img_src"], "res": item.get("resolution"), "page": page})
                time.sleep(2.0)
    out = {d: {**v, "langs": sorted(v["langs"]), "terms": sorted(v["terms"])} for d, v in found.items()}
    (OUT / f"{topic}_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} domains from {n} searches")


def candidates(topic: str) -> list[tuple[str, dict]]:
    raw = json.loads((OUT / f"{topic}_raw.json").read_text(encoding="utf-8"))
    keep = []
    for d, rec in raw.items():
        if any(s in d for s in BAD_SKIP):
            continue
        probe = ds.Candidate("", rec["urls"][0], d, None, None, "web", title=" ".join(rec["titles"][:1]))
        if blocklist.check(probe) in (blocklist.STOCK, blocklist.WATERMARK, blocklist.AIRSOFT_DOMAIN):
            continue
        keep.append((d, rec))
    keep.sort(key=lambda kv: (-len(kv[1]["langs"]), -kv[1]["hits"]))
    return keep


def signals(d: str, rec: dict) -> dict:
    """Museum / licence / gun words on up to two pages of the domain (robots first)."""
    client = httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": ds.UA})
    robots = RobotFileParser()
    ds.THROTTLE.wait(d)
    try:
        r = client.get(f"https://{d}/robots.txt")
        robots.parse(r.text.splitlines() if r.status_code == 200 and "text" in r.headers.get("content-type", "") else [])
    except Exception:
        return {"error": "robots unreachable"}
    delay = robots.crawl_delay(ds.UA)
    blob, pages = "", 0
    for url in rec["urls"][:2]:
        got, err = ds.fetch(client, url, robots)
        if got is None:
            continue
        pages += 1
        blob += " " + got[0].decode("utf-8", errors="replace")[:400_000]
    return {
        "pages": pages, "crawl_delay": delay,
        "museum": len(MUSEUM_WORDS.findall(blob)), "licence": sorted({m.lower() for m in LICENCE_WORDS.findall(blob)})[:5],
        "guns": len(REAL_GUN.findall(blob)),
        "game_words": blocklist.game_hits(blob), "airsoft_words": blocklist.term_hits(blob)[0],
    }


def check_one(d: str, rec: dict) -> dict:
    base = ds.verify_domain(d, rec)
    base["more"] = signals(d, rec)
    # sizes the search index reports for this domain's images
    sizes = []
    for im in rec.get("images", []):
        m = re.match(r"(\d+)\s*[x×]\s*(\d+)", str(im.get("res") or ""))
        if m:
            sizes.append(max(int(m.group(1)), int(m.group(2))))
    if sizes:
        sizes.sort()
        base["index_sizes"] = {"n": len(sizes), "median": sizes[len(sizes) // 2], "max": sizes[-1],
                               "share_1200": round(sum(s >= 1200 for s in sizes) / len(sizes), 2)}
    return base


def verify(topic: str, limit: int = 40, only: list[str] | None = None) -> None:
    cands = candidates(topic)
    cands = [(d, r) for d, r in cands if d in only] if only else cands[:limit]
    print(f"verifying {len(cands)} {topic} domains")
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(check_one, d, rec): d for d, rec in cands}
        for fut, d in futs.items():
            try:
                res = fut.result(timeout=300)
            except Exception as exc:
                res = {"domain": d, "error": type(exc).__name__}
            results.append(res)
            print("  done", d, "| accessible:", res.get("accessible"), "| more:", res.get("more"))
    (OUT / f"{topic}_verified.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


# ---- Telegram: only the logged-out preview t.me/s/<channel> --------------------------------------

CHANNEL = re.compile(r"^/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,31})/?(?:\d+)?$")


def channels_from_search() -> dict[str, dict]:
    raw = json.loads((OUT / "telegram_raw.json").read_text(encoding="utf-8"))
    chans: dict[str, dict] = {}
    junk = {"s", "joinchat", "addstickers", "share", "iv", "posts", "channel", "telegram", "contact"}
    for d, rec in raw.items():
        if d in ("t.me", "telegram.me"):
            for url in rec["urls"]:
                m = CHANNEL.match(urlparse(url).path)
                if m and m.group(1).lower() not in junk:
                    chans.setdefault(m.group(1), {"urls": [], "titles": rec["titles"]})["urls"].append(url)
        else:  # directories (tgstat ...) and posts that name channels as @name or t.me/name
            for text in rec["urls"] + rec["titles"]:
                for m in re.finditer(r"(?:t\.me/(?:s/)?|channel/@?|@)([A-Za-z][A-Za-z0-9_]{4,31})", text):
                    name = m.group(1)
                    if name.lower() not in junk and not name.startswith("guest") and "AAAA" not in name:
                        chans.setdefault(name, {"urls": [], "titles": rec["titles"]})["urls"].append(text)
    return chans


class Preview(ds.HTMLParser):
    """Posts of one t.me/s/<channel> page: text blocks and photo URLs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.posts, self.photos, self.texts = "", 0, [], []
        self._text = 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        cls = a.get("class", "")
        if tag == "meta" and a.get("property") == "og:title":
            self.title = a.get("content", "")
        if "tgme_widget_message_wrap" in cls:
            self.posts += 1
        if "tgme_widget_message_photo_wrap" in cls:
            m = re.search(r"url\('([^']+)'\)", a.get("style", ""))
            if m:
                self.photos.append(m.group(1))
        if "tgme_widget_message_text" in cls:
            self._text += 1
            self.texts.append("")

    def handle_data(self, data):
        if self._text and self.texts:
            self.texts[-1] += data


def check_channel(name: str) -> dict:
    client = httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": ds.UA})
    robots = RobotFileParser()
    ds.THROTTLE.wait("t.me")
    try:
        r = client.get("https://t.me/robots.txt")
        robots.parse(r.text.splitlines() if r.status_code == 200 else [])
    except Exception:
        robots = None
    got, err = ds.fetch(client, f"https://t.me/s/{name}", robots)
    out: dict = {"channel": name}
    if got is None:
        return {**out, "error": err}
    html = got[0].decode("utf-8", errors="replace")
    p = Preview()
    p.feed(html)
    blob = " ".join(p.texts)
    out.update({"title": p.title[:80], "posts": p.posts, "photos": len(p.photos),
                "guns": len(REAL_GUN.findall(blob + " " + p.title)),
                "airsoft_words": blocklist.term_hits(blob)[0], "game_words": blocklist.game_hits(blob),
                "sample": " | ".join(t.strip()[:70] for t in p.texts[:3])})
    sizes = []
    for u in p.photos[:3]:
        s = ds.image_stats(client, u, "t.me")
        if s:
            sizes.append(s["w"] if s["w"] >= s["h"] else s["h"])
    out["photo_long_sides"] = sizes
    return out


def telegram() -> None:
    chans = channels_from_search()
    print(f"{len(chans)} channels found in search results: {sorted(chans)[:40]}")
    results = [check_channel(c) for c in sorted(chans)[:40]]
    for r in results:
        print("  ", {k: v for k, v in r.items() if k != "sample"})
    (OUT / "telegram_verified.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


# ---- VK: numbers from search results only ------------------------------------------------------------

def vk() -> None:
    raw = json.loads((OUT / "vk_raw.json").read_text(encoding="utf-8"))
    rows = []
    for d, rec in raw.items():
        for im in rec.get("images", []):
            host = ds.host(im["src"])
            if host.endswith("userapi.com") or host.endswith("vk.com") or "vkuser" in host:
                m = re.match(r"(\d+)\s*[x×]\s*(\d+)", str(im.get("res") or ""))
                rows.append({"src": im["src"][:100], "page": im["page"], "host": host,
                             "long_side": max(int(m.group(1)), int(m.group(2))) if m else 0})
    sizes = sorted(r["long_side"] for r in rows if r["long_side"])
    summary = {"vk_images_in_results": len(rows),
               "with_known_size": len(sizes),
               "median_long_side": sizes[len(sizes) // 2] if sizes else None,
               "share_ge_1200": round(sum(s >= 1200 for s in sizes) / len(sizes), 2) if sizes else None,
               "hosts": sorted({r["host"] for r in rows})[:8],
               "vk_pages": sorted({r["page"] for r in rows})[:12]}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    (OUT / "vk_summary.json").write_text(json.dumps({"summary": summary, "rows": rows[:60]}, ensure_ascii=False,
                                                    indent=1), encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "search" and len(sys.argv) > 2:
        search(sys.argv[2])
    elif cmd == "verify" and len(sys.argv) > 2:
        arg = sys.argv[3] if len(sys.argv) > 3 else ""
        if arg and not arg.isdigit():  # a comma-separated list of domains
            verify(sys.argv[2], only=arg.split(","))
        else:
            verify(sys.argv[2], int(arg) if arg else 40)
    elif cmd == "telegram":
        telegram()
    elif cmd == "vk":
        vk()
    else:
        print(__doc__)
