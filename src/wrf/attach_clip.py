"""CLIP scores for attachment pictures (D4), computed from the embeddings the run already has (no second pass).

  * `attach_mounted`: a gun is in the picture (the attachment is mounted on it) against the attachment on its own. Prompts chosen on 13 PSO-1 shop
    photos (on their own) and 49 gun pictures: 2 of 13 wrongly "mounted" and 23 of 49 found at 0.5, the old prompts scored 12 of 13 wrongly.
    W3.4 (5 real boards, PSO-1 / ACOG / PEQ-15 / Leupold Mark 4 / SureFire M600, 25 pictures with a gun by eye, 15 unsure ones left out): at 0.6 the
    first prompts found 6 of 25 with 4 wrong, the four rifle-body phrases added below found 11 of 25 with 3 wrong. The pair "<attachment> mounted on a
    rifle / pistol" against "<attachment> alone" found more (10 of 10 on the SureFire board) but called most plain product photos "mounted" (30 of 43),
    because a picture of the attachment itself matches the attachment's name in both prompts: not used.
  * `attach_view`: one 6-way softmax over the views an attachment board is sorted by (side, top, ends, mounts, markings, angled). One competition
    instead of six independent yes / no scores: a scope lying on a table scored 0.9 "mount close-up" on its own in every picture.
They only place pictures inside an ATTACHMENT board (attachments.assign_section) and tell an attachment on its own from one shown on a gun (gun boards).
"""

from __future__ import annotations

import numpy as np

MOUNTED = ("a whole rifle with a scope on top", "a rifle with a suppressor on the muzzle", "a person holding a rifle",
           "a rifle with a scope attached, seen from the side", "a soldier aiming a rifle", "an assault rifle with an optic on it", "a sniper rifle lying on the ground")
ALONE = ("a scope on its own", "a single gun accessory without a gun", "a product photo of an optic")
VIEWS = {
    "side": ("a side profile photo of a scope, suppressor or gun accessory", "a sideways photo of a single accessory on a plain background", "a flat profile view of an optic"),
    "top": ("a top-down photo of a scope or accessory lying flat", "a bird's eye view of an optic", "an overhead photo of an accessory on a table"),
    "ends": ("a photo looking straight into the lens end of a scope", "a photo of the front end of a suppressor showing the bore", "a head-on view of the end of an accessory"),
    "mounts": ("a close-up of the mounting bracket and clamp of a scope", "a close-up of the rail interface of an accessory", "the underside mount of an optic"),
    "markings": ("a close-up of engraved text and numbers on a metal part", "a close-up of a serial number and a stamp", "a close-up of the turret markings"),
    "angled": ("a three-quarter angled photo of a scope", "an accessory photographed from an oblique angle", "a perspective product photo of an optic"),
}


def _unit(group):
    from wrf import classify

    v = classify._encode_text(tuple(group)).mean(axis=0)
    return v / np.linalg.norm(v)


def score(records: list, gun: str) -> None:
    """Fill `attach_mounted` and `attach_view` for records that have an embedding; the others keep 0 / empty."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    from wrf import classify

    scale = classify.text_bank(gun).logit_scale
    feats = np.stack([r.embedding for r in judged])
    mounted = classify.softmax(scale * feats @ np.stack([_unit(MOUNTED), _unit(ALONE)]).astype(np.float32).T)[:, 0]
    names = list(VIEWS)
    views = classify.softmax(scale * feats @ np.stack([_unit(VIEWS[k]) for k in names]).astype(np.float32).T)
    for r, m, v in zip(judged, mounted, views):
        r.scores.attach_mounted = float(m)
        r.scores.attach_view = {k: float(x) for k, x in zip(names, v)}
