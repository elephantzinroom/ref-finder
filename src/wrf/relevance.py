"""The universal gate: every picture, whatever found it, must look like something about firearms (a gun, a part, a drawing, a manual page,
an accessory, a person holding a gun) and not like an unrelated object (electronics, an appliance, clothing, a medal, a sword, a grenade ...).

CLIP scores "unrelated object" against "firearm" two ways: the mean of all unrelated prompts (`Scores.unrelated`, config.UNRELATED_MIN, loose) and each
unrelated prompt on its own (`Scores.unrelated_max`, config.UNRELATED_SURE, very sure only): the mean hid a sword and a bottle of gun oil (0.11 / 0.25).
The gate is not a user switch.
"""

from __future__ import annotations

import numpy as np

from wrf import accessories, config
from wrf.models import ImageRecord


def pair_scores(records: list[ImageRecord], gun: str, small_arms: bool = False) -> None:
    """Fill `scores.unrelated_max` for records that have an embedding (the real CLIP scorer); others keep 0. `small_arms`: also the vehicle / tool prompts."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    from wrf import classify, clip_prompts

    def unit(group):
        v = classify._encode_text(tuple(group)).mean(axis=0)
        return v / np.linalg.norm(v)

    fire = unit(clip_prompts.FIREARM_SIDE)
    scale = classify.text_bank(gun).logit_scale
    feats = np.stack([r.embedding for r in judged])
    best = np.zeros(len(judged))
    for prompt in clip_prompts.UNRELATED_SPECIFIC + (clip_prompts.VEHICLE_PROMPTS if small_arms else ()):
        p = classify.softmax(scale * feats @ np.stack([unit((prompt,)), fire]).astype(np.float32).T)[:, 0]
        best = np.maximum(best, p)
    for r, v in zip(judged, best):
        r.scores.unrelated_max = float(v)


def is_unrelated(r: ImageRecord) -> bool:
    return r.scores.unrelated >= config.UNRELATED_MIN or r.scores.unrelated_max >= config.UNRELATED_SURE


def split(records: list[ImageRecord]) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(related, unrelated)."""
    gone = [r for r in records if is_unrelated(r) and not accessories.rifle_grenade(r.candidate) and not r.scores.attach]  # (an attachment named by its text is not unrelated)
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
