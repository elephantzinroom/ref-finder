"""AR-15 style (R10): a modern AR-15 search should show modern rifles (flat-top, rail, free-float handguard), not the military M16 look (carry handle,
triangular handguard, A2 sights); a vintage search (Colt AR-15 SP1, M16, A1 / A2) the other way round. One CLIP comparison from the embeddings the run already has;
the picture that looks like the other style is ranked down (so a board that is cut keeps the right ones; they go to the extra folder first)."""

from __future__ import annotations

import numpy as np

from wrf import config, rivals
from wrf.origin import normalise

MODERN = ("a modern AR-15 rifle with a flat-top upper receiver and a rail", "an AR-15 with a free-float handguard and an optic on the rail",
          "a modern sporting rifle with an M-LOK handguard and a collapsible stock")
VINTAGE = ("an M16 rifle with a carry handle and a triangular handguard", "a vintage Colt AR-15 with a fixed carry handle and a fixed stock",
           "an old military M16A1 with a triangular handguard and a short flash hider")
VINTAGE_WORDS = {"colt", "sp1", "sp 1", "armalite", "vintage", "m16", "xm16", "a1", "a2", "sporter", "1960s", "1964", "1950s", "military"}


def want(gun: str) -> str | None:
    """"modern" for the civilian AR-15 search, "vintage" for an AR-15 / M16 search that names an older variant, None for every other gun."""
    text = normalise(gun)
    if rivals.is_modern_ar15(gun):
        return "modern"
    toks = text.split()
    if "ar 15" in text and any(w in toks or w in text for w in VINTAGE_WORDS):
        return "vintage"
    return None


def _unit(group):
    from wrf import classify

    v = classify._encode_text(tuple(group)).mean(axis=0)
    return v / np.linalg.norm(v)


def score(records: list, gun: str) -> None:
    """`scores.vintage_style`: how much more the picture looks like the military / vintage rifle than the modern one (0..1). Only for AR-15 searches."""
    judged = [r for r in records if r.embedding is not None]
    if not judged or want(gun) is None:
        return
    from wrf import classify

    scale = classify.text_bank(gun).logit_scale
    feats = np.stack([r.embedding for r in judged])
    p = classify.softmax(scale * feats @ np.stack([_unit(MODERN), _unit(VINTAGE)]).astype(np.float32).T)[:, 1]
    for r, v in zip(judged, p):
        r.scores.vintage_style = float(v)


def penalty(rec, which: str | None) -> float:
    """Rank score added (negative) to a picture that looks like the wrong style for the search."""
    if which is None or rec.embedding is None:
        return 0.0
    v = rec.scores.vintage_style
    wrong = v >= config.STYLE_MIN if which == "modern" else (1.0 - v) >= config.STYLE_MIN
    return -config.STYLE_PENALTY if wrong else 0.0
