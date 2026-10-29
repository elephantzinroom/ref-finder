"""CLIP judge for rendered PDF pages: a technical drawing / exploded view / parts table against a page of text or a cover."""

from __future__ import annotations

from pathlib import Path

import numpy as np

DRAWING = (
    "an exploded view drawing of a gun with part numbers",
    "a technical line drawing of a firearm",
    "a parts diagram or a parts table of a gun",
    "a blueprint with dimensions",
)
NOT_A_GUN_DRAWING = (  # a drawing that is not about a gun (R2: a trench diagram "Окоп для стрельбы лежа" got in)
    "a drawing of a trench or a fortification",
    "a map, a floor plan or a diagram of a building",
    "a technical drawing of a vehicle, an aircraft or a machine that is not a gun",
    "a flowchart, a graph or a chart",
)
TEXT_OR_COVER = (
    "a page of printed text with paragraphs",
    "a book cover or title page with a photo and a title",
    "a table of contents or an index page",
    "a page of an advertisement or a price list",
)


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
