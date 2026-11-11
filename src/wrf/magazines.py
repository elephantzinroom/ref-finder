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


_TITLE = re.compile(r"(?<![^\W_])(?:магазин(?:ы|а)?\s+(?:для|к|на|от)|запасн\w+\s+магазин\w*|magazines?|chargeurs?|zásobník\w*|magazyn\w*)(?![^\W_])", re.IGNORECASE)
_NOT_MAG = re.compile(r"(?i)(?:magazine\s+(?:article|review|cover|issue|rack)|gun\s+magazine|firearms?\s+magazine\s+(?:review|test)|купить\s+в\s+магазине)")


def title_hit(cand) -> bool:
    """(0.28) The listing's own title says it is a magazine ("магазин для ТТ", "TT-33 magazine"): it goes to the Magazines section, not Closeups."""
    text = f"{getattr(cand, 'title', '') or ''}"
    return bool(_TITLE.search(text)) and not _NOT_MAG.search(text)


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
    z = SCALE * feats @ np.stack([_unit(LAUNCHER_AMMO if launcher else MAGAZINE), _unit(NOT_LAUNCHER_AMMO if launcher else NOT_MAGAZINE)]).astype(np.float32).T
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
