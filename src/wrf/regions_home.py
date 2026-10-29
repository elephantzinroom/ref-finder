"""The home-language minimum of a plan (R18a): a gun from Italy is searched in Italian at least with its name, one view query and one detail query."""

from __future__ import annotations

from wrf.regions_base import Query

NEEDED = ("local", "view", "forum")  # the name in the home language (with a detail word), a view query, a detail query


def ensure(queries: list[Query], cands: dict[str, list[Query]], home: str | None, regions: dict, budget: int) -> list[Query]:
    """`queries` with the missing kinds of the home region added from its candidates. Room is made by dropping the last English detail queries
    (one of them stays); other regions are not touched. Nothing happens for an English home (US, GB ...) or a small budget."""
    if not home or budget < 10:
        return queries
    lang = ((regions.get("regions", {}).get(home) or {}).get("langs") or ["en"])[0]
    if lang == "en":
        return queries
    out = list(queries)
    alias = {"magazine": "forum", "seed": "local"}  # a magazine query in the home language is a detail query there; a seed-site query is the plain name there
    have = {alias.get(q.kind, q.kind) for q in out if q.region == home}
    for kind in NEEDED:
        if kind in have:
            continue
        pick = next((c for c in cands.get(home, []) if c.kind == kind and c not in out), None)
        if pick is None:
            continue
        if len(out) >= budget:
            details = [i for i, q in enumerate(out) if q.kind == "detail" and not q.region]
            if len(details) <= 1:  # (one English detail query stays; the magazine queries took part of their share already, R39)
                continue
            del out[details[-1]]
        out.append(pick)
    return out
