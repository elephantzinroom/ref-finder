"""Reference-image matching for rare guns (the batch 3.2 follow-up).

When few pictures name the gun (rivals.evidence_filter is active), the pictures whose title / address names it are the only ones placed. Many good
photos of the same gun have a title without the name (a shop's "Травмат 9 мм", a forum post). Here the named pictures that passed every filter
(gate, game / render, airsoft, accessories, safety, size) are the REFERENCES, and an unnamed picture counts as named when it looks clearly like them:
the mean cosine to its 3 nearest references (the same measure and bar as stages.consensus: config.SIMILAR_MIN). Needs config.SIMILAR_SEEDS references;
at most config.SIMILAR_MAX pictures are added, the most similar first. Nothing is downloaded or searched here: it only reads the CLIP embeddings
that the run already has.
"""

from __future__ import annotations

import numpy as np
from urllib.parse import unquote

from wrf import config, trace
from wrf.listings import _SEARCHY


def find_similar(records: list, is_named, *, seeds: int | None = None, minimum: float | None = None, limit: int | None = None, reject=None) -> tuple[list[tuple[object, float]], int]:
    """([(record, similarity)] best first, number of references). Empty when there are too few references."""
    seeds = config.SIMILAR_SEEDS if seeds is None else seeds
    minimum = config.SIMILAR_MIN if minimum is None else minimum
    limit = config.SIMILAR_MAX if limit is None else limit
    refs = [r for r in records if r.embedding is not None and r.candidate.source != "pdf-diagram" and is_named(r)]
    if len(refs) < seeds:
        return [], len(refs)
    bank = np.stack([r.embedding for r in refs])
    found = []
    for r in records:
        if r.embedding is None or r.candidate.source == "pdf-diagram" or is_named(r):
            continue
        if reject is not None and reject(r):
            continue  # (0.26, A6) the same name / rival / airsoft / listing checks as for a search result: look alone never decides
        if _SEARCHY.search(unquote((r.candidate.page_url or "") + " " + (r.candidate.title or ""))):
            continue  # 0.24.1 (note W.5): a shop's search page ("Поиск ... СтрайкАрт") is never "a picture of the same gun"
        s = float(np.sort(bank @ r.embedding)[::-1][:3].mean())
        if s >= minimum:
            found.append((r, s))
    found.sort(key=lambda t: -t[1])
    return found[:limit], len(refs)


def extend(is_named, records: list, report=None, reject=None):
    """`is_named` plus the pictures that look clearly like the named ones. Returns `is_named` itself when nothing is added."""
    # (2026-11-15) the name is required (an AK-family gun, a strict ambiguous name): a look-alike is exactly what must stay out
    # (the user's AK-308 run: every other AK looks like the AK-308)
    if getattr(is_named, "name_required", False):
        return is_named
    found, refs = find_similar(records, is_named, reject=reject)
    tr = trace.current()
    tr.log(f"reference match: {refs} named pictures as references, {len(found)} similar pictures added")
    for r, s in found:
        tr.log(f"  + {s:.3f} {(r.candidate.title or '')[:70]} | {r.candidate.page_url}")
    if report is not None:
        report.similar_added = len(found)
    if not found:
        return is_named
    ids = {id(r) for r, _ in found}
    return lambda r: is_named(r) or id(r) in ids
