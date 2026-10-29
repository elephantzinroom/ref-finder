"""Magazines (R39): one or two magazine queries per gun, and the board section "Magazines" (box and drum magazines).

"<search name> magazine" in English plus the home language ("Magazin", "chargeur", "zásobník" ...). In Russian / Ukrainian "магазин" also means "shop": the query is
"магазин для <gun>" there, and a picture only counts as a magazine when CLIP sees a magazine as its subject (against a whole gun, a person with a gun, a shop front,
a printed magazine cover, ammunition only). The picture's page must name the gun (the same name check as Accessories and Wear), airsoft magazines go with the
airsoft words (blocklist). Thresholds: config.MAGAZINE_MIN.
"""

from __future__ import annotations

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


def _unit(group):
    from wrf import classify

    v = classify._encode_text(tuple(group)).mean(axis=0)
    return v / np.linalg.norm(v)


def score(records: list[ImageRecord]) -> None:
    """`scores.magazine`: a magazine is the subject of the picture (0..1), for the records that have an embedding."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    feats = np.stack([r.embedding for r in judged])
    z = SCALE * feats @ np.stack([_unit(MAGAZINE), _unit(NOT_MAGAZINE)]).astype(np.float32).T
    z -= z.max(axis=1, keepdims=True)
    e = np.exp(z)
    for r, p in zip(judged, (e / e.sum(axis=1, keepdims=True))[:, 0]):
        r.scores.magazine = float(p)


def is_magazine(r: ImageRecord) -> bool:
    return r.scores.magazine >= config.MAGAZINE_MIN


def queries(gun: str, origin, regions: dict, home: str | None, local_name) -> list[Query]:
    """The English query and, when the gun's home language is not English, its equivalent (at most two)."""
    out = [Query(f"{gun} magazine", kind="magazine")]
    words = regions.get("magazine_terms", {})
    reg = regions.get("regions", {}).get(home or "", {})
    lang = (reg.get("langs") or ["en"])[0]
    word = words.get(lang)
    if word and lang != "en":
        name = local_name(gun, reg, origin)
        text = word.replace("{gun}", name) if "{gun}" in word else f"{name} {word}"
        out.append(Query(text, language=lang, region=home or "", kind="magazine"))
    return out
