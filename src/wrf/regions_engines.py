"""Engine rotation for the plain queries and the per-region count (regions.py re-exports them)."""

from __future__ import annotations

from dataclasses import replace


YANDEX = "yandex images"
GOOGLE = "google images,startpage images"
# Engine rotation for the non-regional queries (None = all default engines, which also covers Bing, Brave ...).
# Yandex and Google/Startpage are used for EVERY gun; the bloc decides who gets the larger share.
ENGINE_ROTATION = {
    "eastern": (YANDEX, YANDEX, GOOGLE, None),
    "western": (GOOGLE, GOOGLE, YANDEX, None),
    "both": (YANDEX, GOOGLE, None),
    "ukrainian": (GOOGLE, YANDEX, GOOGLE, None),  # the Ukrainian web is mostly on Google; Yandex still has the Russian-language one
}


def assign_engines(queries: list[Query], bloc: str) -> list[Query]:
    """Give the plain-name queries (detail, site, global seed) an engine group in rotation. The first plain query
    and every regional query keep their own choice."""
    rotation = ENGINE_ROTATION.get(bloc, ENGINE_ROTATION["both"])
    out, n = [], 0
    for q in queries:
        if q.engines is None and not q.region and q.kind in ("site", "detail", "seed", "condition"):
            q = replace(q, engines=rotation[n % len(rotation)])
            n += 1
        out.append(q)
    return out


def summary(queries: list[Query]) -> dict[str, int]:
    """Queries per region ('' = global), for the run report."""
    out: dict[str, int] = {}
    for q in queries:
        out[q.region or "global"] = out.get(q.region or "global", 0) + 1
    return out
