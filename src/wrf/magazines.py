"""Magazines (R39): one or two magazine queries per gun, and the board section "Magazines" (box and drum magazines).

"<search name> magazine" in English plus the home language ("Magazin", "chargeur", "zásobník" ...). In Russian / Ukrainian "магазин" also means "shop": the query is
"магазин для <gun>" there, and a picture only counts as a magazine when CLIP sees a magazine as its subject (against a whole gun, a person with a gun, a shop front,
a printed magazine cover, ammunition only). The picture's page must name the gun (the same name check as Accessories and Wear), airsoft magazines go with the
airsoft words (blocklist). Thresholds: config.MAGAZINE_MIN.
"""

from __future__ import annotations

import re

import numpy as np

from wrf import config
from wrf.models import ImageRecord
from wrf.regions_base import Query

# Calibrated on real boards of 0.18.0: 29 whole-pistol pictures (PL-15), 20 pictures of an AK-74 "magazines" section and the 4 of a Glock 17 one, 9 of them real magazines.
# The first prompt sets called half of the whole pistols magazines (median 0.80); this pair at 0.85: all 9 magazines found, 4 of 75 other pictures (stocks, a
# muzzle, a rifle with its magazine) wrongly above 0.8. A first calibration on one afternoon of pictures: look at the Magazines section of a new board.
MAGAZINE = ("a photo of a single detached gun magazine", "a close-up of a drum magazine", "an empty pistol magazine lying alone",
            "a banana-shaped rifle magazine on a plain background", "a rifle magazine lying next to cartridges")
NOT_MAGAZINE = ("a photo of a pistol", "a photo of a rifle", "a photo of a handgun with a silencer", "a hand holding a pistol", "a pistol and cartridges lying on grass",
                "a disassembled pistol", "a photo of a gun with its magazine inserted", "a holster", "a printed magazine cover", "a shop front or a store",
                "a whole submachine gun with a drum magazine", "a complete machine pistol lying on a table", "a soldier with a submachine gun", "a close-up of the stock of a rifle", "a close-up of a muzzle or a barrel", "a close-up of a part of a rifle such as a handguard or a receiver", "a folding stock")
SCALE = 100.0
BELT_FED = re.compile(r"(?i)(?<![a-z0-9])(?:machine\s*gun|lmg|mg\s?-?(?:34|42|3|08)|pkm?s?|pk|rpd|rpk|dp-?(?:27|28)|dpm|m60|m249|minimi|negev|bren|ксм|пулемет|пулемёт|пулемет\w*)(?![a-z0-9])")


def _unit(group):
    from wrf import classify

    v = classify._encode_text(tuple(group)).mean(axis=0)
    return v / np.linalg.norm(v)


LAUNCHER_AMMO = ("a photo of a single rocket or grenade round lying alone", "a rocket-propelled grenade with its warhead", "a 40 mm grenade cartridge", "an inert training rocket on a plain background",
                 "a cutaway of a rocket round", "a rocket for a launcher on display in a museum")
NOT_LAUNCHER_AMMO = ("a soldier firing a grenade launcher", "a photo of a rifle", "a photo of a pistol", "a photo of a rocket launcher tube", "a printed magazine cover", "a shop front or a store",
                     "a hand holding a launcher", "a person in a uniform", "a vehicle or a tank")


# (0.26, A9) Words that make a text a magazine's: drums and boxes too, in the languages of the boards.
MAGAZINE_WORDS = re.compile(r"(?i)(?<![^\W_])(?:magazines?|mags?|drums?|trommel\w*|box\s+mag\w*|clips?|магазин\w*|бубен\w*|диск\w*|короб\w*|рожок\w*|zásobník\w*|magazyn\w*|ładownik\w*|tár\w*|şarjör\w*|cargador\w*|caricatore|chargeur\w*)(?![^\W_])")
# ... and words of parts that are NOT magazines (a tube-fed shotgun has stocks, forends and heat shields, not magazines).
NOT_MAGAZINE_PARTS = re.compile(r"(?i)(?<![^\W_])(?:stocks?|butt\s?stocks?|fore-?ends?|fore-?arms?|handguards?|heat\s+shields?|grips?|приклад\w*|цевь\w*|накладк\w*|schaft|vorderschaft|kolba|předpažbí)(?![^\W_])")


def magazine_text(text: str) -> bool:
    return bool(MAGAZINE_WORDS.search(text))


SUPPRESS = False  # (0.28.7) set for a second sorting pass: no picture goes to Magazines (a revolver with fewer than MIN_REVOLVER_PICTURES cylinder / speedloader pictures has no such section)
MIN_REVOLVER_PICTURES = 3
KIND = "box"  # (0.28.5) the feed of this run's gun: "box" (a magazine), "revolver" (cylinders, speedloaders, moon clips, loading gates), "none" (a break-action: no section)


REVOLVER_WORDS = re.compile(r"(?i)(?<![^\W_])(?:revolvers?|rewolwer\w*|револьвер\w*|наган\w*|nagant|single\s+action\s+army|saa|peacemaker|python|anaconda|king\s+cobra|detective\s+special|new\s+service|"
                            r"webley|lemat|schofield|dragoon|walker\s+colt|colt\s+(?:navy|1851|1860|army\s+1860)|remington\s+(?:1858|new\s+model\s+army)|vaquero|blackhawk|redhawk|gp100|sp101|"
                            r"smith\s*&\s*wesson\s+model\s+(?:10|15|19|27|29|36|60|66|586|629|686)|taurus\s+judge|mateba|chief\s+special|police\s+positive|cattleman|1873\s+colt)(?![^\W_])")


def feed_kind(gun: str, where=None) -> str:
    """none | revolver | box: the section's meaning for this gun (the Magazines label stays for every gun). Cylinders, speedloaders, moon clips and loading gates for a revolver."""
    from wrf.origin import bundled_table

    if not has_magazine(gun, where):
        return "none"
    entry = bundled_table().find(gun) or {}
    names = " ".join([gun, *(entry.get("n") or [])[:12], *(getattr(where, "names", None) or [])[:8]])
    return "revolver" if REVOLVER_WORDS.search(names) else "box"


def set_kind(gun: str, where=None) -> str:
    global KIND
    KIND = feed_kind(gun, where)
    return KIND


REVOLVER_PARTS = ("a photo of a single revolver speedloader", "a revolver moon clip loaded with cartridges", "a revolver cylinder taken out of the frame", "a close-up of the loading gate of a revolver",
                  "a speed loader lying next to cartridges", "an empty revolver cylinder with chambers")
NOT_REVOLVER_PARTS = ("a photo of a whole revolver", "a hand holding a revolver", "a revolver in a holster", "a cowboy with a revolver", "a printed magazine cover", "an article about guns",
                      "a shop front or a store", "a rifle", "a pistol", "a close-up of a revolver grip", "a revolver on a table with cartridges", "an engraved revolver on display")

_BOX_TITLE = re.compile(r"(?<![^\W_])(?:magazines?\s+(?:for|fits?|fit)\b|\d+\s*(?:rd|rds|round|rounds|rnd|shot)\w*\s+(?:[\w.\-]+\s+)?(?:magazines?|mags?)\b|(?:magazines?|mags?)\s+\d+\s*(?:rd|rds|round|rnd)|"
                        r"(?:[\w.\-/]+\s+){0,5}(?:magazines?|mags?)\s*(?:\d+\s*(?:rd|rds|round)|in\s+\w|[-|\u2013]|$)|магазин(?:ы|а)?\s+(?:для|к|на|от)|запасн\w+\s+магазин\w*|"
                        r"magazin\s+(?:für|fur|for)|magazin\b|chargeurs?\b|zásobník\w*|magazyn\w*)", re.IGNORECASE)
_PUBLICATION = re.compile(r"(?i)(?:handloader|on\s+target|american\s+rifleman|rifleman|shooting\s+times|gun\s+world|guns|gunsmith\w*|small\s+arms|soldier\s+of\s+fortune|tactical|recoil|firearms\s+news|"
                          r"shotgun\s+news|american\s+handgunner|handguns|shooter\w*|outdoor\s+life|field\s*&\s*stream|ammoland|nra\s+\w+|gun\s+digest|guns\s*&\s*ammo|man\s+at\s+arms|wheelgun|survival\s+\w+)\s+magazines?\b")
_NOT_MAG = re.compile(r"(?i)(?:magazines?\s+(?:article|review|cover|issue|rack|pouch|subscription|archive|ad\b)|купить\s+в\s+магазине|"
                      r"\bwith\s+(?:a\s+|an\s+|the\s+|its\s+|one\s+|two\s+|three\s+|\d+\s+)?(?:matching\s+|spare\s+|extra\s+|original\s+|detachable\s+|loaded\s+)?(?:magazines?|mags?)\b|"
                      r"\band\s+(?:a\s+|\d+\s+)?(?:matching\s+|spare\s+)?magazines?\b|\bincl(?:uding|udes?)?\s+(?:a\s+|\d+\s+)?magazines?\b)")
_STRICT = re.compile(r"(?i)(?:magazines?\s+for\b|magazines?\s+\d+\s*(?:rd|rds|round|rounds)\b|\d+\s*(?:rd|rds|round|rounds)\s+(?:[\w.\-]+\s+)?magazine|магазин(?:ы|а)?\s+(?:для|к|на|от)|speed\s?loaders?|moon\s?clips?)")
_REVOLVER_TITLE = re.compile(r"(?i)(?<![^\W_])(?:speed\s?loaders?|moon\s?clips?|full\s?moon\s+clips?|loading\s+gate|cylinders?\b|скорозаряд\w*|барабан\w*\s+(?:для|к)|zasilacz\w*|walce?\b)")


def title_hit(cand) -> bool:
    """(0.28.5) The listing's own title is about a MAGAZINE (or, for a revolver, a cylinder / speedloader / moon clip / loading gate): "magazine for X", "X magazine 30 rd", "магазин для X",
    "TT33 MAGAZINE in Firearm accessories". NOT a publication ("Handloader Magazine"), "with a matching magazine", "with 2 magazines", an article, and a video only when its title says so strictly.
    The caller also needs the picture to look like one (scores.magazine)."""
    text = f"{getattr(cand, 'title', '') or ''}"
    if _NOT_MAG.search(text) or _PUBLICATION.search(text):
        return False
    if KIND == "revolver":
        return bool(_REVOLVER_TITLE.search(text)) and not re.search(r"(?i)\bmagazines?\b", text.replace("Magazine", "") if False else "")
    domain = (getattr(cand, "domain", "") or "").lower()
    video = domain.endswith(("youtube.com", "youtu.be", "ytimg.com", "vimeo.com", "dailymotion.com"))
    return bool((_STRICT if video else _BOX_TITLE).search(text))


NO_MAGAZINE_WORDS = ("over/under", "over and under", "over-under", "side by side", "side-by-side", "double barrel", "double-barrel", "double-barreled", "double barreled", "break action", "break-action", "derringer",
                     "двуствол", "горизонталк", "вертикалк", "toz-34", "тоз-34", "toz 34", "тоз 34", "иж-27", "иж 27", "ij-27", "ij 27", "мр-27", "mp-27", "иж-43", "ij-43", "тоз-106")


def has_magazine(gun: str, where=None) -> bool:
    """(0.28) False for a gun that has no magazine (a break-action double like the TOZ-34, a derringer): no magazine queries, no Magazines section (a picture that fits no section goes to Other angles)."""
    from wrf.origin import bundled_table, normalise

    entry = bundled_table().find(gun) or {}
    text = " ".join([gun, *(entry.get("n") or [])[:12], *(getattr(where, "names", None) or [])[:12]]).casefold()
    flat = normalise(text)
    return not any(w in text or normalise(w) in flat for w in NO_MAGAZINE_WORDS)


def score(records: list[ImageRecord], launcher: bool = False) -> None:
    """`scores.magazine`: a magazine is the subject of the picture (0..1), for the records that have an embedding. `launcher`: the rocket / grenade / round of a launcher is."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    feats = np.stack([r.embedding for r in judged])
    yes, no = (LAUNCHER_AMMO, NOT_LAUNCHER_AMMO) if launcher else (REVOLVER_PARTS, NOT_REVOLVER_PARTS) if KIND == "revolver" else (MAGAZINE, NOT_MAGAZINE)
    z = SCALE * feats @ np.stack([_unit(yes), _unit(no)]).astype(np.float32).T
    z -= z.max(axis=1, keepdims=True)
    e = np.exp(z)
    for r, p in zip(judged, (e / e.sum(axis=1, keepdims=True))[:, 0]):
        r.scores.magazine = float(p)
        if not launcher:
            text = f"{r.candidate.title or ''} {r.candidate.page_url or ''}"
            if NOT_MAGAZINE_PARTS.search(text) and not MAGAZINE_WORDS.search(text):
                r.scores.magazine = 0.0  # (0.26, A9) a stock, a forend or a heat shield is not a magazine


def is_magazine(r: ImageRecord) -> bool:
    return r.scores.magazine >= config.MAGAZINE_MIN


def queries(gun: str, origin, regions: dict, home: str | None, local_name) -> list[Query]:
    """The English query and, when the gun's home language is not English, its equivalent (at most two)."""
    from wrf import launchers

    if launchers.find(gun, list(getattr(origin, "names", None) or [])) is not None:  # a launcher: the "magazines" are its rockets, grenades and rounds (0.24.1, note W.4)
        lang_ru = (home or "") == "ru" or bool(launchers.find(gun, list(getattr(origin, "names", None) or [])).get("ru"))  # (0.24.4: RPG-7's home region came out as "us"; a launcher with a Russian name gets the Russian ammunition queries)
        return [Query(text, language=lang, region="ru" if lang == "ru" else "", kind="magazine") for text, lang in launchers.queries(gun, None, lang_ru)]
    belt = bool(BELT_FED.search(" ".join([gun, *(getattr(origin, "names", None) or [])[:12]])))
    if belt and re.search(r"(?i)(?:m249|minimi|saw|mk\s?46|mk\s?48)", gun + " " + " ".join(getattr(origin, "names", None) or [])[:200]):  # (0.28.6) the broad "magazine drum belt box" query found little: ammunition boxes, pouches, link belts and the STANAG magazine in the magwell
        return [Query(f"{gun} 200 round ammo box", kind="magazine"), Query(f"{gun} soft pouch link belt", kind="magazine"), Query(f"{gun} STANAG magazine magwell", kind="magazine")]
    if feed_kind(gun, origin) == "revolver":  # (0.28.5) a revolver's "magazines": speedloaders, moon clips, cylinders
        return [Query(f"{gun} speedloader moon clip cylinder", kind="magazine")]
    out = [Query(f"{gun} magazine drum belt box" if belt else f"{gun} magazine", kind="magazine")]  # (0.24.1, note X.4: drums and belt boxes are the magazines of belt-fed and drum-fed guns)
    words = regions.get("magazine_terms", {})
    reg = regions.get("regions", {}).get(home or "", {})
    lang = (reg.get("langs") or ["en"])[0]
    word = words.get(lang)
    if word and lang != "en":
        name = local_name(gun, reg, origin)
        text = word.replace("{gun}", name) if "{gun}" in word else f"{name} {word}"
        if belt and lang == "ru":
            text = f"магазин короб бубен лента {name}"
        out.append(Query(text, language=lang, region=home or "", kind="magazine"))
    return out
