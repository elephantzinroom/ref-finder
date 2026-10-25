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
