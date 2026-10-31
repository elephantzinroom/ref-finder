"""Gun TYPE check for search results: pistol, rifle, submachine gun or shotgun. Never by model.

A picture is dropped only when CLIP clearly sees a different TYPE than the searched gun's (probability of another type at or above
config.OTHER_TYPE_MIN while the searched type stays below config.OWN_TYPE_MAX). Close-ups, field-strips, drawings and accessories are
exempt (a close-up of a receiver tells little about the type), and a searched gun whose type is unknown or unusual (machine gun, revolver
rifle ...) is never checked. Models of the same type (M14 on a Stgw 57 board) are not told apart: that stays with the name rules.
"""

from __future__ import annotations

import re

import numpy as np

from wrf import config, trace
from wrf.models import ImageRecord

KINDS = ("pistol", "rifle", "smg", "shotgun")
PROMPTS = {
    "pistol": ("a photo of a pistol", "a photo of a handgun", "a photo of a revolver"),
    "rifle": ("a photo of a rifle", "a photo of an assault rifle", "a photo of a long gun with a wooden stock"),
    "smg": ("a photo of a submachine gun", "a photo of a compact machine pistol with a folding stock"),
    "shotgun": ("a photo of a shotgun", "a photo of a pump-action shotgun"),
}


LONG_GUNS = {"rifle", "smg", "shotgun"}


def _differs(own: str, other: str) -> bool:
    """A rifle and a submachine gun are never told apart (AKS-74U, folded stocks, carbines look like SMGs): only pistol vs long gun, and
    shotgun vs rifle / SMG with a much bigger margin, count as 'another type'."""
    return {own, other} != {"rifle", "smg"}


def kind_probs(feats: np.ndarray, scale: float) -> np.ndarray:
    """(n, 4) probabilities over KINDS for unit image embeddings."""
    from wrf import classify

    rows = []
    for k in KINDS:
        v = classify._encode_text(PROMPTS[k]).mean(axis=0)
        rows.append(v / np.linalg.norm(v))
    return classify.softmax(scale * feats @ np.stack(rows).astype(np.float32).T)


TYPE_WORDS = {  # words in a title that name a TYPE of gun (0.21.1: the picture check alone never drops a picture whose title names our gun)
    "pistol": re.compile(r"(?<![^\W_])(?:pistol\w*|handgun\w*|revolver\w*|pistole\w*|pistolet\w*|пистолет\w*|револьвер\w*|手枪)(?![^\W_])", re.I),
    "rifle": re.compile(r"(?<![^\W_])(?:rifle\w*|carbine\w*|gewehr\w*|fusil\w*|karabin\w*|винтовк\w*|автомат(?!ическ)\w*|карабин\w*|步枪)(?![^\W_])", re.I),
    "smg": re.compile(r"(?<![^\W_])(?:submachine\w*|sub-machine\w*|smg|machine\s+pistol\w*|maschinenpistole\w*|пистолет-пулем\w*|пистолет-пулём\w*|冲锋枪)(?![^\W_])", re.I),
    "shotgun": re.compile(r"(?<![^\W_])(?:shotgun\w*|flinte\w*|fusil\s+de\s+chasse|ружь\w*|дробовик\w*|霰弹枪)(?![^\W_])", re.I),
}


def text_points_elsewhere(cand, own: str) -> bool:
    """The title / addresses carry a word for ANOTHER type than ours (a rifle word on a pistol board). A rifle and a submachine gun are not told apart."""
    from wrf import rivals

    text = rivals.candidate_text(cand)
    return any(rx.search(text) for k, rx in TYPE_WORDS.items() if k != own and _differs(own, k))


def split(records: list[ImageRecord], own: str | None, gun: str, named=None) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(kept, other-type). Without an own type or without embeddings nothing is dropped. `named(record)`: the title names our gun - then the picture is kept
    unless the text also points to another type."""
    if own not in KINDS or own == "shotgun" or not config.GUN_RULES:  # (R7: real SPAS-12s score "rifle" above "shotgun": the check is not trusted for shotguns until it is fixed)
        return records, []
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return records, []
    from wrf import classify

    probs = kind_probs(np.stack([r.embedding for r in judged]), classify.text_bank(gun).logit_scale)
    trace.current().type_probs(judged, probs, KINDS)
    j = KINDS.index(own)
    gone: list[ImageRecord] = []
    for r, p in zip(judged, probs):
        s = r.scores
        exempt = (s.magazine >= config.MAGAZINE_MIN or s.closeup >= config.CLOSEUP_MIN or s.disassembled >= config.DISASSEMBLED_MIN or s.drawing >= config.DRAWING_MIN
                  or s.accessory >= config.ACCESSORY_MIN or s.attach)  # (s.attach: an attachment named by its text)
        if exempt or (named is not None and named(r) and not text_points_elsewhere(r.candidate, own)):
            continue
        for k, name in enumerate(KINDS):
            if name == own or not _differs(own, name):
                continue
            strict = LONG_GUNS.issuperset({own, name})  # shotgun vs rifle: SPAS / Saiga / folded AKs fool a small CLIP model, so a much bigger margin
            if p[k] >= (config.OTHER_TYPE_STRICT if strict else config.OTHER_TYPE_MIN) and p[j] < (config.OWN_TYPE_STRICT if strict else config.OWN_TYPE_MAX):
                gone.append(r)
                break
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
