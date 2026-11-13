"""CLIP judge for rendered PDF pages: a technical drawing / exploded view / parts table against a page of text or a cover."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from wrf import words

_WORDS = words.load("documents_clip")  # this module's word lists: data/words_documents_clip.toml

DRAWING = tuple(_WORDS["drawing"])
NOT_A_GUN_DRAWING = tuple(_WORDS["not_a_gun_drawing"])
TEXT_OR_COVER = tuple(_WORDS["text_or_cover"])


def drawing_probability(paths: list[Path]) -> list[float]:
    """For each rendered page: the probability that it is a drawing / diagram / parts-table page (0-1)."""
    from wrf import classify

    if not paths:
        return []
    rows = []
    for group in (DRAWING, TEXT_OR_COVER, NOT_A_GUN_DRAWING):
        v = classify._encode_text(group).mean(axis=0)
        rows.append(v / np.linalg.norm(v))
    feats = classify.encode_images(list(paths))
    scale = classify.text_bank("gun").logit_scale
    return [float(x) for x in classify.softmax(scale * feats @ np.stack(rows).astype(np.float32).T)[:, 0]]
