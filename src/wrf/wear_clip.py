"""CLIP scores for the wear conditions (data/conditions.toml [clip]): one "this condition vs a clean gun" probability per condition.

Only used when the query names a condition; a normal run never loads these prompts. Each condition is asked on its own against the
same clean-gun contrast (like the game / disassembled questions in classify.py), so several can be high on one picture.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from wrf import condition


@lru_cache(maxsize=1)
def bank() -> tuple[list[str], np.ndarray, float]:
    """(condition keys, (n, 2, dim) unit vectors: [mean of the condition prompts, mean of the clean prompts], logit scale)."""
    from wrf import classify

    clip = condition.data()["clip"]
    neg = classify._encode_text(tuple(clip["negative"])).mean(axis=0)
    neg /= np.linalg.norm(neg)
    rows, keys = [], []
    for key in condition.keys():
        pos = classify._encode_text(tuple(clip[key])).mean(axis=0)
        rows.append(np.stack([pos / np.linalg.norm(pos), neg]))
        keys.append(key)
    scale = classify._onnx().logit_scale if classify._onnx() is not None else classify.text_bank("video").logit_scale
    return keys, np.stack(rows).astype(np.float32), float(scale)


def condition_scores(feats: np.ndarray) -> list[dict[str, float]]:
    """Image embeddings (N, dim) -> per image {condition: probability of that condition against a clean gun}."""
    from wrf import classify

    keys, rows, scale = bank()
    out: list[dict[str, float]] = [{} for _ in range(len(feats))]
    for k, key in enumerate(keys):
        p = classify.softmax(scale * feats @ rows[k].T)[:, 0]
        for i in range(len(feats)):
            out[i][key] = float(p[i])
    return out
