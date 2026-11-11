"""The query record and the slot allocator of the regional planner (regions.py re-exports them)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Query:
    text: str
    site: str | None = None
    engines: str | None = None  # SearXNG engine list for this query (None = provider default)
    language: str | None = None
    region: str = ""  # "" for the global (non-regional) queries
    kind: str = "plain"  # plain | site | detail | local | seed


_NAME_WORDS: set[str] = set()


def set_name_words(names) -> None:
    """(0.28) Every word of every name of the run's gun (Latin and Cyrillic, typed, searched, the table's own): query patterns drop them all, so \"Винторез фото подробно\" and \"VSS Vintorez close up\" are the same kind of query across guns."""
    from wrf.origin import normalise

    _NAME_WORDS.clear()
    _NAME_WORDS.update(w for n in names if n for w in normalise(n, False).split() if len(w) > 1)


def query_pattern(q: "Query", base: str) -> str:
    """The kind of a query, free of the gun's name (0.22): 'kind|region|language|words added to the name', e.g. 'detail|-|-|close up', 'view|cs|cz|zbraň pohled zepředu',
    'site|-|-|site:livebid.cz'. `base` is the plain query (the search name). The same pattern in two runs is the same kind of query, whatever the gun."""
    from wrf.origin import normalise

    base_n, words = normalise(base, False).split(), q.text.split()
    k = len(base_n)
    if k and normalise(" ".join(words[:k]), False).split() == base_n:
        rest = words[k:]  # the name first, then what the query adds
    elif k and normalise(" ".join(words[-k:]), False).split() == base_n:
        rest = words[:-k]
    else:
        rest = [w for w in words if normalise(w, False) not in set(base_n) and normalise(w, False) not in _NAME_WORDS] or ["(local name)"]  # a local name for the gun, the words around it
    rest = [w for w in rest if any(ch.isalnum() for ch in w)]  # (0.28.6) a bare "&" (Smith & Wesson) is part of the name, not of the kind of query
    if q.site:
        rest.append(f"site:{q.site}")
    return f"{q.kind}|{q.region or '-'}|{q.language or '-'}|{' '.join(rest)}"


def coarse_pattern(pattern: str) -> str:
    """A pattern free of the words that belong to one gun (0.22): a local, variant or forum query asks for 'the gun in that language', not for its words, so its group is 'kind|region|language|*';
    the generic ones (detail / magazine / view words in English, the seed sites) keep their words. This is the key the query plan (query_plan.json) cuts by."""
    kind, region, lang, words = (pattern.split("|", 3) + ["", "", "", ""])[:4]
    if kind in ("variant", "local", "forum") or (kind in ("view", "magazine") and region not in ("-", "")):
        return f"{kind}|{region}|{lang}|*"
    return pattern


def allocate(total: int, shares: list[tuple[str, float]]) -> dict[str, int]:
    """Split `total` slots by share with the largest-remainder method (sum is exactly total)."""
    if total <= 0 or not shares:
        return {name: 0 for name, _ in shares}
    weight = sum(s for _, s in shares) or 1.0
    exact = {name: total * s / weight for name, s in shares}
    out = {name: int(v) for name, v in exact.items()}
    leftover = total - sum(out.values())
    # biggest fractional part first; ties keep routing order (earlier = more important)
    order = sorted(exact, key=lambda n: (-(exact[n] - out[n]), [x for x, _ in shares].index(n)))
    for name in order[:leftover]:
        out[name] += 1
    return out
